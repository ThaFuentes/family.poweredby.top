# passenger_wsgi.py — family.poweredby.top
# Loads .env WITHOUT requiring python-dotenv (avoids blank 500 if dotenv missing)
import os
import sys

# HARD RULE: never encode logs as ASCII. UTF-8 only. See AGENTS.md.
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream_name in ("stdout", "stderr"):
    _stream = getattr(sys, _stream_name, None)
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _load_env_file(path):
    """Minimal KEY=VALUE loader. No pip package needed."""
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
                if key in ("MASTER_KEY", "SECRET_KEY", "MYSQL_PASSWORD") and val:
                    os.environ[key] = val
    except Exception:
        pass


_load_env_file(os.path.join(ROOT, ".env"))

try:
    from app import create_app

    # create_app() already calls init_security once. Do not call it again —
    # duplicate before_request hooks double DB/rate-limit work per request.
    app = create_app()
    application = app
    print("Passenger WSGI loaded successfully - family.poweredby.top ready")
except Exception:
    err_path = os.path.join(ROOT, "tmp", "wsgi_error.log")
    try:
        os.makedirs(os.path.dirname(err_path), exist_ok=True)
        with open(err_path, "a") as f:
            f.write("\n===== WSGI BOOT FAILURE =====\n")
            traceback.print_exc(file=f)
            f.write(
                "\nMASTER_KEY set: %s\nSECRET_KEY set: %s\nMYSQL_DATABASE: %s\n"
                % (
                    "yes" if os.environ.get("MASTER_KEY") else "NO",
                    "yes" if os.environ.get("SECRET_KEY") else "NO",
                    os.environ.get("MYSQL_DATABASE", ""),
                )
            )
    except Exception:
        pass
    traceback.print_exc()
    raise


# DOMAIN_FRONT_WRAP (President 2026-11-20): requests relayed by the central
# PHP domain front carry a server-side token. For those only, restore the
# visitor's real IP, the public host and https so bans, rate limits, tenant
# gating and cookies behave exactly as a direct visit. Without the token
# nothing changes. The token header is always removed before the app sees it.
import hmac as _dfw_hmac
import ipaddress as _dfw_ip
import os as _dfw_os
import re as _dfw_re

_dfw_inner = globals().get("application")
try:
    with open(_dfw_os.path.expanduser("~/.aegisx_front_token")) as _dfw_f:
        _DFW_TOKEN = _dfw_f.read().strip()
except Exception:
    _DFW_TOKEN = ""
_DFW_HOST_RE = _dfw_re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def _dfw_application(environ, start_response):
    tok = environ.pop("HTTP_X_AEGISX_FRONT", None)
    if _DFW_TOKEN and tok and _dfw_hmac.compare_digest(str(tok), _DFW_TOKEN):
        cip = (environ.get("HTTP_CF_CONNECTING_IP") or "").strip()
        try:
            _dfw_ip.ip_address(cip)
            environ["REMOTE_ADDR"] = cip
        except ValueError:
            pass
        host = (environ.get("HTTP_X_FORWARDED_HOST") or "").split(",")[0].strip().lower()
        if host and len(host) <= 253 and _DFW_HOST_RE.match(host):
            environ["HTTP_HOST"] = host
            environ["SERVER_NAME"] = host
        environ["SERVER_PORT"] = "443"
        environ["wsgi.url_scheme"] = "https"
        environ["HTTPS"] = "on"
    return _dfw_inner(environ, start_response)


if _dfw_inner is not None:
    application = _dfw_application
