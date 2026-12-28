"""Shopping-list adds must keep the words people typed.

"add big black trash bags to the list" is a basket add. It is not a discard of
whatever inventory row happens to contain "bags".
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.utils.ask import _local_command_say, _match_groceries, _parse_stock_jobs, _stock_local_say
from app.utils.ask_basket_language import basket_add_args

LIPTON = "Lipton Iced Black Tea Gallon Size Tea Bags 24 Count"
TRASH_BAGS = "big black trash bags"

SHOPPING_PHRASES = (
    "add big black trash bags to the list",
    "put big black trash bags on the list",
    "I need big black trash bags on the list",
    "add big black trash bags to my list",
    "put big black trash bags on our list",
    "throw big black trash bags on the list",
    "add big black trash bags to the shopping list",
    "put big black trash bags on the grocery list",
    "can you add big black trash bags",
    "can you add big black trash bags to the list",
    "could you put big black trash bags on the list",
    "I need big black trash bags",
    "we need big black trash bags",
    "we need big black trash bags on the list",
    "don't forget big black trash bags",
    "don't forget to get big black trash bags",
    "pick up big black trash bags",
    "grab big black trash bags",
    "buy big black trash bags",
    "we need to pick up big black trash bags",
    "please add big black trash bags to the list",
)


def _grocery(name, item_id=1):
    return SimpleNamespace(id=item_id, name=name, grocery=SimpleNamespace(default_location="pantry"))


class ShoppingPhraseTests(unittest.TestCase):
    def test_everyday_phrasings_keep_the_requested_item(self):
        for phrase in SHOPPING_PHRASES:
            with self.subTest(phrase=phrase):
                args = basket_add_args(phrase)
                self.assertIsNotNone(args, phrase)
                self.assertEqual(args["names"], [TRASH_BAGS], phrase)
                self.assertEqual(_parse_stock_jobs(phrase), [], phrase)

    def test_existing_basket_phrasings_still_parse(self):
        cases = {
            "add chips to my basket": ["chips"],
            "put chips on the shopping list": ["chips"],
            "add chips to my list": ["chips"],
            "grab chips and salsa for the basket": ["chips", "salsa"],
            "add chips and salsa to the basket from Costco": ["chips", "salsa"],
            "add kitchen trash bags to the list": ["kitchen trash bags"],
        }
        for phrase, names in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(basket_add_args(phrase)["names"], names, phrase)
        self.assertEqual(
            basket_add_args("add chips and salsa to the basket from Costco")["store"],
            "Costco",
        )

    def test_other_commands_are_not_shopping_adds(self):
        for phrase in (
            "we need to change the oil",
            "can you put the milk in the fridge",
            "put the milk in the fridge",
            "don't let me forget to pick up the kids tomorrow",
            "can you add a reminder for water",
            "add a reminder for water",
            "trash the yogurt",
            "toss the yogurt",
            "we're out of trash bags",
        ):
            self.assertIsNone(basket_add_args(phrase), phrase)


class DiscardAndMatchTests(unittest.TestCase):
    def test_trash_in_a_product_name_is_not_a_discard_verb(self):
        self.assertEqual(_parse_stock_jobs("add big black trash bags to the list"), [])
        self.assertEqual(_parse_stock_jobs("big black trash bags"), [])

    def test_legitimate_discards_still_parse(self):
        cases = {
            "toss the yogurt": "yogurt",
            "trash the yogurt": "yogurt",
            "throw out the expired bread": "expired bread",
            "get rid of the old mustard": "old mustard",
            "we're out of trash bags": "trash bags",
            "we finished the OJ": "OJ",
        }
        for phrase, name in cases.items():
            jobs = _parse_stock_jobs(phrase)
            self.assertTrue(jobs, phrase)
            self.assertEqual(jobs[0]["action"], "used", phrase)
            self.assertEqual(jobs[0]["q"], name, phrase)

    def test_generic_bags_does_not_match_tea_bags(self):
        lipton = _grocery(LIPTON, 9)
        creamer = _grocery("International Delight French Vanilla Coffee Creamer", 4)
        burritos = _grocery("El Monterey Beef & Bean Burritos", 3)

        def fake_find(q, item_type=None, limit=8):
            rows = [lipton, creamer, burritos]
            if item_type and item_type != "grocery":
                return []
            if not q:
                return rows[:limit]
            needle = q.lower()
            return [row for row in rows if needle in row.name.lower()][:limit]

        with patch("app.utils.ask._find_items", side_effect=fake_find):
            self.assertEqual(_match_groceries("trash bags"), [])
            self.assertEqual(_match_groceries("big black trash bags"), [])
            self.assertEqual(_match_groceries("bags to the list"), [])
            hits = _match_groceries("french vanilla creamer")
            self.assertEqual([row.name for row in hits], [creamer.name])
            fried = _match_groceries("fried burritos")
            self.assertEqual([row.name for row in fried], [burritos.name])
            # The full words they typed can still find the tea when that is the item.
            tea = _match_groceries("tea bags")
            self.assertEqual([row.name for row in tea], [LIPTON])


class AskShoppingHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.chdir(ROOT)
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"))
        from app import create_app

        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()
        cls.suffix = os.urandom(3).hex()
        with cls.app.app_context():
            from app.utils.access import mint_service_pass

            cls.service_key = mint_service_pass(max_uses=40, days=30, label="ask-shopping").code

    def _csrf(self, html):
        import re

        text = html.decode("utf-8", "replace") if isinstance(html, (bytes, bytearray)) else html
        match = re.search(r'name="csrf-token"\s+content="([^"]+)"', text)
        return match.group(1) if match else ""

    def _register(self, username):
        self.client.get("/auth/logout", follow_redirects=True)
        data = {
            "name": "Pat",
            "username": username,
            "email": f"{username}@family.test",
            "password": "FamilyTest1!",
            "household_name": f"Shop {self.suffix}",
            "family_key": "",
            "invite_code": "",
            "service_key": self.service_key,
        }
        return self.client.post("/auth/register", data=data, follow_redirects=True)

    def _grocery(self, name, quantity=2):
        with self.app.app_context():
            from app.builddb.builddb import db
            from app.builddb.table_grocery_items import GroceryItem
            from app.builddb.table_items import Item
            from app.builddb.table_users import User

            user = User.query.filter_by(username=self.admin).first()
            item = Item(
                household_id=user.household_id,
                name=name,
                item_type="grocery",
                created_by=user.id,
            )
            db.session.add(item)
            db.session.flush()
            db.session.add(
                GroceryItem(
                    item_id=item.id,
                    household_id=user.household_id,
                    quantity=quantity,
                    is_in_stock=True,
                    default_location="pantry",
                )
            )
            db.session.commit()
            return item.id

    def _ask(self, token, message):
        resp = self.client.post(
            "/ask/message",
            json={"message": message},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.get_json() or {}

    def _pending(self):
        with self.client.session_transaction() as sess:
            return (sess.get("family_ask_write_pending") or {}).get("items") or []

    def _cancel(self, token):
        self.client.post(
            "/ask/message",
            json={"message": "no"},
            headers={"X-CSRF-Token": token},
        )

    def test_trash_bags_go_on_the_list_not_onto_tea_bags(self):
        self.admin = f"shop_{self.suffix}"
        self._register(self.admin)
        self._grocery(LIPTON)
        token = self._csrf(self.client.get("/").data)

        def no_model(*_a, **_k):
            raise AssertionError("shopping-list trash bags should stay local")

        with patch("app.utils.ask.complete", side_effect=no_model):
            for phrase in (
                "add big black trash bags to the list",
                "put big black trash bags on the list",
                "I need big black trash bags on the list",
                "don't forget big black trash bags",
                "we need to pick up big black trash bags",
                "can you add big black trash bags to the list",
                "buy big black trash bags",
            ):
                with self.subTest(phrase=phrase):
                    data = self._ask(token, phrase)
                    say = (data.get("say") or "").lower()
                    self.assertTrue(data.get("ok"), (phrase, data))
                    self.assertTrue(data.get("confirm"), (phrase, data))
                    self.assertIn(TRASH_BAGS, say, (phrase, say))
                    self.assertNotIn("lipton", say, (phrase, say))
                    self.assertNotIn("tea bags", say, (phrase, say))
                    pending = self._pending()
                    self.assertEqual(pending[0]["tool"], "basket_add", (phrase, pending))
                    self.assertEqual(pending[0]["args"]["names"], [TRASH_BAGS], (phrase, pending))
                    self._cancel(token)

    def test_legitimate_discard_and_missing_trash_bags_do_not_use_tea(self):
        self.admin = f"stock_{self.suffix}"
        self._register(self.admin)
        self._grocery(LIPTON)
        self._grocery("yogurt")
        token = self._csrf(self.client.get("/").data)

        def no_model(*_a, **_k):
            raise AssertionError("stock discard should stay local")

        with patch("app.utils.ask.complete", side_effect=no_model):
            data = self._ask(token, "toss the yogurt")
            say = (data.get("say") or "").lower()
            self.assertTrue(data.get("confirm"), data)
            self.assertIn("yogurt", say)
            self.assertNotIn("lipton", say)
            pending = self._pending()
            self.assertEqual(pending[0]["tool"], "inventory")
            self.assertEqual(pending[0]["args"]["action"], "used")
            self.assertIn("yogurt", pending[0]["args"]["q"].lower())
            self._cancel(token)

            data = self._ask(token, "we're out of trash bags")
            say = (data.get("say") or data.get("error") or "").lower()
            self.assertNotIn("lipton", say, say)
            self.assertNotIn("tea bags", say, say)
            pending = self._pending()
            if pending:
                self.assertNotEqual(pending[0]["tool"], "basket_add")
                self.assertNotIn("lipton", str(pending).lower())
                self._cancel(token)

            data = self._ask(token, "put chips on the shopping list")
            say = (data.get("say") or "").lower()
            self.assertIn("chips", say)
            pending = self._pending()
            self.assertEqual(pending[0]["tool"], "basket_add")
            self.assertEqual(pending[0]["args"]["names"], ["chips"])
            self._cancel(token)


class LocalAnswerTests(unittest.TestCase):
    def test_local_answer_does_not_decrement_tea_for_a_list_request(self):
        lipton = _grocery(LIPTON, 9)

        def fake_match(q, in_place=""):
            return [lipton]

        with patch("app.utils.ask._match_groceries", side_effect=fake_match), patch(
            "app.utils.ask._local_write",
            side_effect=lambda tool, args: {"ok": True, "tool": tool, "args": args, "say": tool},
        ) as write:
            self.assertIsNone(_stock_local_say("add big black trash bags to the list"))
            found = _local_command_say("add big black trash bags to the list")
        self.assertIsNotNone(found)
        self.assertEqual(write.call_args.args[0], "basket_add")
        self.assertEqual(write.call_args.args[1]["names"], [TRASH_BAGS])


if __name__ == "__main__":
    unittest.main()
