"""Plans: Free, Starter and Pro, a licence key from Gumroad, and how many clips may be exported each month.

How it works, with no server of ours:
  * Someone subscribes on Gumroad and gets a licence key by email. They paste it in Settings.
  * The app asks Gumroad's public key-check address whether the key is real and the subscription still runs (nothing secret is needed for that:
    only the product's ID, which is in PRODUCT_ID below). The answer is remembered on this computer and asked again every few days. If the
    internet is away, the last good answer keeps working for a few more days.
  * A valid key takes the WantedClip mark off the clips and sets how many clips can be exported each month: Starter 40, Pro unlimited.
    Without one (Free) it is 10 a month with the mark. The owner's own free code (watermark.py) is a "friend" pass: no mark, no limit.
This is the honest-people kind of lock: someone who edits the program's files can get round it, like any small program."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PRODUCT_ID = "GyMnOj0rW9jTG5jGDFRacg=="
BUY_URL = "https://ethasermon.gumroad.com/l/sbzqwl"
MANAGE_URL = "https://app.gumroad.com/library"
VERIFY_URL = "https://api.gumroad.com/v2/licenses/verify"

LIMITS = {"free": 10, "starter": 40, "pro": None, "friend": None}       # clip exports a month (None: no limit)
NAMES = {"free": "Free", "starter": "Starter", "pro": "Pro", "friend": "Friend pass"}
RECHECK = 3 * 86400          # ask Gumroad again after this long
GRACE = 7 * 86400            # and keep trusting the last good answer this much longer when the internet is away
CANCEL_GRACE = 31 * 86400     # a cancelled subscription is paid up to a month after the cancelling at most

SELLING = False              # False while nothing can be bought yet: then the Free plan has no limit and the page does not push a subscription (turn on when the Gumroad product is live)
ENFORCE = False              # the real app switches the limit on when it starts (tests and the website version leave it off)
_lock = threading.RLock()


class LicenceError(Exception):
    """Said to the person in plain words."""


# ------------------------------------------------------------------------------------------------ files
def folder() -> Path:
    from . import watermark as wm
    return wm.key_files()[0].parent


def _read(name: str) -> dict:
    try:
        d = json.loads((folder() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(name: str, data: dict) -> None:
    try:
        f = folder() / name
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


def clean_key(key) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "", str(key or ""))[:80]


# ------------------------------------------------------------------------------------------------ the answer of Gumroad
def _ts(value) -> float | None:
    """A timestamp of the answer ("2026-11-02T10:11:12Z", or 0/None for none) as seconds, or None."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def interpret(answer: dict, now: float | None = None) -> tuple[bool, str, str]:
    """(is the subscription running, which plan ("starter" or "pro"), why not in words) from Gumroad's answer."""
    now = time.time() if now is None else now
    if not isinstance(answer, dict) or not answer.get("success"):
        return False, "", "That key is not right. Copy it again from your receipt email."
    p = answer.get("purchase") or {}
    if p.get("refunded") or p.get("chargebacked") or p.get("disputed"):
        return False, "", "That payment was refunded, so the key no longer works."
    if _ts(p.get("subscription_ended_at")) or _ts(p.get("subscription_failed_at")):
        return False, "", "That subscription has ended. Subscribe again to keep going."
    cancelled = _ts(p.get("subscription_cancelled_at"))
    if cancelled and now > cancelled + CANCEL_GRACE:
        return False, "", "That subscription was cancelled. Subscribe again to keep going."
    names = f"{p.get('variants') or ''} {p.get('product_name') or ''}".lower()
    return True, ("pro" if re.search(r"\bpro\b", names) else "starter"), ""


def post(url: str, fields: dict) -> dict:
    """One call to Gumroad's check. Raises LicenceError("offline") when it can't be reached; a wrong key is an answer, not an error."""
    from .net import relaxed_context
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "WantedClip"})
    try:
        with urllib.request.urlopen(req, timeout=15, context=relaxed_context()) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:                              # 404 with {"success": false, ...} is how Gumroad says "no such key"
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except ValueError:
            return {"success": False}
    except (OSError, ValueError) as e:
        raise LicenceError("offline") from e


def verify(key: str, send=None, now: float | None = None) -> tuple[bool, str, str]:
    answer = (send or post)(VERIFY_URL, {"product_id": PRODUCT_ID, "license_key": key, "increment_uses_count": "false"})
    return interpret(answer, now)


# ------------------------------------------------------------------------------------------------ the key on this computer
def activate(key, send=None, now: float | None = None) -> dict:
    """Check a key typed in Settings and keep it when it is good. Raises LicenceError with what to tell the person."""
    key = clean_key(key)
    if len(key) < 8:
        raise LicenceError("Paste the whole key from your receipt email.")
    try:
        ok, tier, why = verify(key, send, now)
    except LicenceError:
        raise LicenceError("Could not reach the licence check. Check your internet connection and try again.")
    if not ok:
        raise LicenceError(why)
    with _lock:
        _write("licence.json", {"key": key, "tier": tier, "valid": True, "checked": time.time() if now is None else now})
    return plan()


def remove() -> dict:
    with _lock:
        try:
            (folder() / "licence.json").unlink(missing_ok=True)
        except OSError:
            pass
    return plan()


def recheck_if_due(send=None, now: float | None = None) -> bool:
    """Ask again when the last answer is old. True when something was asked. A key that is no longer good stops working at once; with no internet the old answer stays for a while."""
    now = time.time() if now is None else now
    with _lock:
        d = _read("licence.json")
        if not d.get("key") or now - float(d.get("checked") or 0) < RECHECK:
            return False
    try:
        ok, tier, _why = verify(d["key"], send, now)
    except LicenceError:
        return True                                                   # offline: keep what we know (see paid())
    with _lock:
        _write("licence.json", {**d, "valid": ok, "tier": tier or d.get("tier", "starter"), "checked": now})
    return True


def paid(now: float | None = None) -> str:
    """"starter" or "pro" when a good key is in and was confirmed recently enough, else ""."""
    now = time.time() if now is None else now
    d = _read("licence.json")
    if d.get("valid") is True and d.get("tier") in ("starter", "pro") and now - float(d.get("checked") or 0) <= RECHECK + GRACE:
        return d["tier"]
    return ""


def current(now: float | None = None) -> str:
    """The plan in use: friend (the owner's free code), pro, starter or free."""
    from . import watermark as wm
    if wm.has_friend_code():
        return "friend"
    return paid(now) or "free"


# ------------------------------------------------------------------------------------------------ the monthly count
def _month(now: float | None = None) -> str:
    return time.strftime("%Y-%m", time.gmtime(time.time() if now is None else now))


def used(now: float | None = None) -> int:
    d = _read("quota.json")
    return int(d.get("used") or 0) if d.get("month") == _month(now) else 0


def add_export(n: int = 1, now: float | None = None) -> None:
    with _lock:
        _write("quota.json", {"month": _month(now), "used": used(now) + max(0, int(n))})
    from . import account
    a = account.current()
    if a is not None:
        a.note("clips", n)                                          # counted for the owner's dashboard (only the number, see account.py)


def allowed(now: float | None = None) -> bool:
    """May one more clip be exported this month?"""
    from . import account
    a = account.current()
    if a is not None and a.export_block():                          # an account that is switched off, not checked for days, or over the limit the owner set
        return False
    if not ENFORCE:
        return True
    limit = limit_for(current(now))
    return limit is None or used(now) < limit


def limit_for(name: str) -> int | None:
    """Clip exports a month for a plan (None: no limit). Free is only limited once there is something to subscribe to."""
    if name == "free" and not SELLING:
        return None
    return LIMITS[name]


def limit_message(now: float | None = None) -> str:
    from . import account
    a = account.current()
    if a is not None and (why := a.export_block()):
        return why
    plan_ = current(now)
    return (f"You have used all {limit_for(plan_)} clip exports of this month on the {NAMES[plan_]} plan. "
            "Open Settings, then Plan, to subscribe or move up. The clips you already made stay yours, and the count starts again next month.")


def plan(now: float | None = None) -> dict:
    """What the page shows. Never holds the key itself (only its last four characters)."""
    now = time.time() if now is None else now
    name = current(now)
    limit = limit_for(name)
    d = _read("licence.json")
    key = d.get("key") or ""
    return {"plan": name, "name": NAMES[name], "limit": limit, "used": used(now), "left": None if limit is None else max(0, limit - used(now)),
            "has_key": bool(key), "key_hint": key[-4:] if key else "", "key_ok": bool(paid(now)), "enforced": ENFORCE, "selling": SELLING, "buy_url": BUY_URL, "manage_url": MANAGE_URL,
            "stale": bool(key) and d.get("valid") is True and not paid(now)}


def start(send=None) -> None:
    """Look every six hours whether the key needs asking again (and once now). Does nothing without a key."""
    def loop():
        while True:
            try:
                recheck_if_due(send)
            except Exception:  # noqa: BLE001 - never a problem for the person using the app
                pass
            time.sleep(6 * 3600)
    threading.Thread(target=loop, name="licence-recheck", daemon=True).start()
