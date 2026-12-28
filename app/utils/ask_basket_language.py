"""Natural-language basket phrases kept separate from the large Ask router."""
from __future__ import annotations

import re

# Bare "list" counts. People say "the list" for the shopping list.
_LIST_NOUN = r"(?:shopping\s+(?:list|basket)|grocery\s+list|basket|list)"
_ON_LIST = r"(?:to|on|onto|in|for)\s+(?:my\s+|our\s+|the\s+)?" + _LIST_NOUN
_TAIL = r"(?:[, ]+(?:please|thanks|thank you))?[.!?]*$"
_LEAD = (
    r"^(?:please\s+)?"
    r"(?:(?:can|could|would)\s+you\s+)?"
    r"(?:please\s+)?"
    r"(?:i\s+need\s+you\s+to\s+)?"
    r"(?:i(?:'d| would)?\s+like\s+you\s+to\s+)?"
)
_STORE = r"(?:\s+from\s+(?P<store>.+?))?"

# A shopping add names food or household goods, not another Ask command.
_NOT_GROCERY = re.compile(
    r"\b(?:reminder|reminders|note|notes|person|member|user|password|vault|"
    r"vin|oil\s+change|oil\s+spec)\b",
    re.I,
)
_CHORE_OBJECT = re.compile(
    r"\b(?:kids?|children|child|mom|dad|school|dentist|doctor)\b",
    re.I,
)
_STOCK_ROOM = re.compile(
    r"\b(?:fridge|refrigerator|freezer|pantry|bathroom|garage|laundry|closet|kitchen|inventory)\b",
    re.I,
)


def _split_names(names_text: str) -> tuple[list[str], str]:
    store = ""
    from_store = re.search(r"\s+from\s+(.+)$", names_text, re.I)
    if from_store:
        store = from_store.group(1).strip(" .,!?:;")
        names_text = names_text[: from_store.start()]
    names = [
        re.sub(r"\s+", " ", part).strip(" .,!?:;")
        for part in re.split(r"\s*(?:,|;|\band\b|\balso\b)\s*", names_text, flags=re.I)
    ]
    names = [re.sub(r"^(?:the|my|our|a|an|some)\s+", "", name, flags=re.I) for name in names if name]
    names = [re.sub(r"\s+(?:please|thanks|thank you)$", "", name, flags=re.I).strip() for name in names]
    names = [name[:200] for name in names if name]
    return names, store


def _basket_args(names_text: str, store: str = "", *, loose: bool = False) -> dict | None:
    names, inner_store = _split_names(names_text or "")
    store = (store or inner_store or "").strip(" .,!?:;")
    if not names:
        return None
    joined = " ".join(names)
    if _NOT_GROCERY.search(joined) or _CHORE_OBJECT.search(joined):
        return None
    # "can you put the milk in the fridge" is a stock move, not a shopping add.
    if loose and re.search(
        r"\b(?:in|into|to|on)\s+(?:the\s+|my\s+|our\s+)?" + _STOCK_ROOM.pattern,
        joined,
        re.I,
    ):
        return None
    # "we need to change the oil" is not a shopping item.
    if re.match(r"^(?:to|you\s+to)\b", joined, re.I):
        return None
    args = {"names": names}
    if store:
        args["store"] = store[:120]
    return args


def basket_add_args(text: str) -> dict | None:
    """Return basket_add args for explicit, conversational add requests only."""
    raw = (text or "").strip()
    if not raw:
        return None

    patterns = (
        # "add/put/throw X on the list", including bare "the list".
        (
            False,
            _LEAD
            + r"(?:add|put|throw|toss|stick|chuck)\s+(?P<items>.+?)\s+"
            + _ON_LIST
            + _STORE
            + _TAIL,
        ),
        # "need X on the list" / "I need X" / "we need to pick up X".
        (
            True,
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
            r"(?:(?:i|we)\s+)?need\s+(?:to\s+(?:pick\s+up|grab|buy|get)\s+)?"
            r"(?P<items>.+?)(?:\s+" + _ON_LIST + r")?"
            + _STORE
            + _TAIL,
        ),
        # "don't forget X" / "don't forget to get X".
        (
            True,
            r"^(?:please\s+)?(?:don'?t|do not)\s+forget\s+"
            r"(?:to\s+(?:get|buy|grab|pick\s+up)\s+)?"
            r"(?P<items>.+?)(?:\s+" + _ON_LIST + r")?"
            + _STORE
            + _TAIL,
        ),
        # "pick up X" / "grab X" / "buy X" / "we need to pick up X".
        (
            True,
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
            r"(?:(?:we|i)\s+need\s+to\s+)?"
            r"(?:pick\s+up|grab|buy)\s+(?P<items>.+?)(?:\s+" + _ON_LIST + r")?"
            + _STORE
            + _TAIL,
        ),
        # "can you add X" even when they leave the list unsaid.
        (
            True,
            r"^(?:please\s+)?(?:can|could|would)\s+you\s+(?:please\s+)?"
            r"(?:add|put)\s+(?P<items>.+?)(?:\s+" + _ON_LIST + r")?"
            + _STORE
            + _TAIL,
        ),
    )
    for loose, pattern in patterns:
        match = re.match(pattern, raw, re.I)
        if not match:
            continue
        args = _basket_args(
            match.group("items"),
            match.groupdict().get("store") or "",
            loose=loose,
        )
        if args:
            return args
    return None


def basket_remove_args(text: str) -> dict | None:
    raw = (text or "").strip()
    match = re.match(
        r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
        r"(?:remove|delete|take\s+off|cross\s+off|cross\s+out)\s+(?P<name>.+?)\s+"
        r"(?:from|off)\s+(?:my\s+|our\s+|the\s+)?"
        r"(?:shopping\s+(?:list|basket)|basket|grocery\s+list|list)"
        r"(?:[, ]+(?:please|thanks|thank you))?[.!?]*$",
        raw,
        re.I,
    )
    if not match:
        # "cross the oat milk off the list" / "take paper towels off the list"
        match = re.match(
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
            r"(?:cross|take|scratch)\s+(?P<name>.+?)\s+off\s+(?:of\s+)?(?:my\s+|our\s+|the\s+)?"
            r"(?:shopping\s+(?:list|basket)|basket|grocery\s+list|list)"
            r"(?:[, ]+(?:please|thanks|thank you))?[.!?]*$",
            raw,
            re.I,
        )
    if not match:
        return None
    name = re.sub(r"\s+", " ", match.group("name")).strip(" .,!?:;")
    name = re.sub(r"^(?:the|my|our|a|an)\s+", "", name, flags=re.I)
    name = re.sub(r"\s+(?:please|thanks|thank you)$", "", name, flags=re.I).strip()
    return {"q": name[:200]} if name else None


def basket_remove_reply(args: dict) -> dict | None:
    """When the name is not on the open list, say so. None means it is there."""
    q = str((args or {}).get("q") or "").strip()
    if not q:
        return None
    try:
        from app.builddb.table_grocery_list import GroceryListEntry
        from app.utils.household import household_id, scoped

        matches = [
            row
            for row in scoped(GroceryListEntry)
            .filter_by(household_id=household_id(), status="open")
            .order_by(GroceryListEntry.id.desc())
            .limit(60)
            .all()
            if q.lower() in (row.name or "").lower()
        ]
    except Exception:
        return None
    if matches:
        return None
    return {
        "ok": True,
        "say": f"{q} isn’t on the list.",
        "did": [],
        "confirm": False,
        "vault_locked": False,
    }


def basket_list_request(text: str) -> bool:
    raw = (text or "").strip()
    patterns = (
        r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?"
        r"(?:show(?:\s+me)?|list|tell\s+me)\s+(?:what(?:'s|\s+is)\s+)?"
        r"(?:(?:on|in)\s+)?(?:(?:my|our|the)\s+)?"
        r"(?:basket|shopping\s+list|grocery\s+list|list)"
        r"(?:[, ]+(?:please|thanks|thank you))?[?!.]*$",
        r"^what(?:'s|\s+is)\s+(?:on|in)\s+(?:(?:my|our|the)\s+)?"
        r"(?:shopping\s+list|basket|grocery\s+list|list)[?!.]*$",
    )
    return any(re.match(pattern, raw, re.I) for pattern in patterns)
