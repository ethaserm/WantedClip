"""Accounts: sign in, one account for each computer, the owner's switches, limits and usage (the app's side; the database rules are in supabase/schema.sql).

What happens:
* Everyone signs in before using the app (when the owner has set up accounts, see cloud.py). The sign-in is Supabase's: the password goes to Supabase, never
  to this app's files. Only the login tokens are kept on this computer (account.json in the app's folder).
* The app checks in when it starts, after signing in and every 20 minutes: it sends what was done since the last time (how many projects were started and clips
  exported, never what they were), a few facts for the owner's rule checks (credit line on, channel connected, watermark on) and a one-way code of this computer.
  The answer says whether this account may be used, its monthly limit and what it used.
* One account for each computer: a computer that already has an account cannot sign in to a second one, and an account cannot be used on a second computer
  (the owner can reset that when someone really changed computer).
* The owner can switch an account off or limit it from the Dashboard page of the app. A switched-off account stops working at the next check, even offline.
* No internet: the app keeps working for 3 days after the last good check, then asks to connect.
The owner's own account has no device rule and sees the Dashboard. This stops friends and casual users; someone who edits the app's files can still get round it."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import cloud

GRACE = 3 * 86400.0              # how long the app keeps working after the last good check when there is no internet
CHECK_EVERY = 20 * 60.0
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,200}\.[^@\s]{2,30}")
MESSAGES = {
    "not_signed_in": "Sign in to use WantedClip.",
    "offline_expired": "WantedClip has not been able to check your account for a few days. Connect to the internet and it carries on.",
}


class AccountError(Exception):
    """Something to tell the person in plain words."""


class Offline(Exception):
    """The database could not be reached."""


def device_code() -> str:
    """A one-way code of this computer (the same every time, never the computer's real id): what "one account for each computer" is judged by."""
    raw = ""
    try:
        if sys.platform.startswith("win"):
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                raw = str(winreg.QueryValueEx(k, "MachineGuid")[0])
        else:
            for f in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
                if Path(f).is_file():
                    raw = Path(f).read_text(encoding="utf-8").strip()
                    break
    except Exception:  # noqa: BLE001 - fall back to what can always be read
        raw = ""
    if not raw:
        raw = f"{uuid.getnode()}-{platform.node()}"
    return hashlib.sha256(("wantedclip-device-v1|" + raw).encode("utf-8")).hexdigest()[:32]


def _default_http(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
    from .net import relaxed_context
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20, context=relaxed_context()) as r:
            return r.status, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(200_000)
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise Offline(str(e)) from e


class Account:
    def __init__(self, home, *, url: str | None = None, key: str | None = None, http=None, now=time.time, device=device_code, status=None, version: str = "") -> None:
        cfg = cloud.config() if url is None else (url, key or "")
        self.url, self.key = cfg
        self.home = Path(home)
        self.http, self.now, self.device, self.version = http or _default_http, now, device, version
        self.status_provider = status or (lambda: {})
        self.lock = threading.RLock()
        self.last_error = ""

    # ------------------------------------------------------------------ the files
    @property
    def configured(self) -> bool:
        return bool(self.url and self.key)

    def _file(self) -> Path:
        return self.home / "account.json"

    def _usage_file(self) -> Path:
        return self.home / "account_usage.json"

    def _read(self, path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, path: Path, data: dict) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)

    def _session(self) -> dict:
        return self._read(self._file())

    # ------------------------------------------------------------------ talking to Supabase
    def _call(self, method: str, path: str, body=None, token: str | None = None) -> tuple[int, object]:
        headers = {"apikey": self.key, "Content-Type": "application/json", "User-Agent": "WantedClip"}
        bearer = token or (self.key if self.key.startswith("eyJ") else "")           # the older "anon" key is a login token; the newer "publishable" key is not and goes in apikey only
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        status, raw = self.http(method, self.url + path, headers, json.dumps(body).encode("utf-8") if body is not None else None)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            data = None
        return status, data

    @staticmethod
    def _why(data) -> str:
        if isinstance(data, dict):
            return str(data.get("error_description") or data.get("msg") or data.get("message") or data.get("error") or "")
        return ""

    def _rpc(self, name: str, args: dict | None = None):
        token = self._token()
        status, data = self._call("POST", "/rest/v1/rpc/" + name, args or {}, token)
        if status >= 400:
            why = self._why(data)
            if status in (401, 403) and "not allowed" not in why:
                raise AccountError("Please sign in again.")
            raise AccountError("Not allowed." if "not allowed" in why else (why or "That did not work."))
        return data

    def _take(self, data: dict) -> None:
        """Keep the login the database gave."""
        user = data.get("user") or {}
        s = self._session()
        s.update(access=data["access_token"], refresh=data.get("refresh_token") or s.get("refresh", ""), expires_at=self.now() + int(data.get("expires_in") or 3600),
                 uid=user.get("id") or s.get("uid", ""), email=user.get("email") or s.get("email", ""))
        self._write(self._file(), s)

    def _token(self) -> str:
        """A login that is still good (refreshed when it is about to run out)."""
        with self.lock:
            s = self._session()
            if not s.get("access"):
                raise AccountError(MESSAGES["not_signed_in"])
            if s.get("expires_at", 0) - self.now() > 120:
                return s["access"]
            try:
                status, data = self._call("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": s.get("refresh", "")})
            except Offline:
                return s["access"]                                          # the old one may still be accepted; if not, the call fails and says why
            if status >= 400 or not isinstance(data, dict) or "access_token" not in data:
                self._write(self._file(), {})                               # the login was ended (password changed, account deleted): sign in again
                raise AccountError(MESSAGES["not_signed_in"])
            self._take(data)
            return self._session()["access"]

    # ------------------------------------------------------------------ signing in and out
    def sign_up(self, email: str, password: str, consent: bool) -> dict:
        email = (email or "").strip().lower()
        if not EMAIL.fullmatch(email):
            raise AccountError("That does not look like an email address.")
        if len(password or "") < 8:
            raise AccountError("Use a password of at least 8 characters.")
        if not consent:
            raise AccountError("Tick the box to say you read what is kept, then try again.")
        try:
            status, data = self._call("POST", "/auth/v1/signup", {"email": email, "password": password})
        except Offline:
            raise AccountError("Could not reach the account service. Check your internet and try again.")
        if status >= 400:
            why = self._why(data).lower()
            raise AccountError("That email already has an account. Sign in instead." if "already" in why else (self._why(data) or "The account could not be made."))
        if not isinstance(data, dict) or "access_token" not in data:
            raise AccountError("Almost there: check your email and press the link in it, then sign in here.")
        self._take(data)
        return self.check_in(consent=True)

    def sign_in(self, email: str, password: str) -> dict:
        email = (email or "").strip().lower()
        if not EMAIL.fullmatch(email) or not password:
            raise AccountError("Type your email and password.")
        try:
            status, data = self._call("POST", "/auth/v1/token?grant_type=password", {"email": email, "password": password})
        except Offline:
            raise AccountError("Could not reach the account service. Check your internet and try again.")
        if status >= 400 or not isinstance(data, dict) or "access_token" not in data:
            raise AccountError("Wrong email or password.")
        self._take(data)
        return self.check_in(consent=True)

    def sign_out(self) -> dict:
        s = self._session()
        if s.get("access"):
            try:
                self._call("POST", "/auth/v1/logout", {}, s["access"])
            except Offline:
                pass
        self._write(self._file(), {})
        return self.state()

    def delete_account(self) -> dict:
        self._rpc("wc_delete_me")
        self._write(self._file(), {})
        self._write(self._usage_file(), {})
        return self.state()

    # ------------------------------------------------------------------ usage and the check
    def note(self, kind: str, n: int = 1) -> None:
        """Count something done (kind: "projects" or "clips"). Only numbers are kept, and only until they are sent."""
        if kind not in ("projects", "clips") or not self.configured:
            return
        with self.lock:
            u = self._read(self._usage_file())
            u[kind] = int(u.get(kind, 0)) + max(0, int(n))
            self._write(self._usage_file(), u)

    def _pending(self) -> dict:
        u = self._read(self._usage_file())
        return {"projects": int(u.get("projects", 0)), "clips": int(u.get("clips", 0))}

    def check_in(self, consent: bool = False) -> dict:
        """Send the waiting usage, check the account. Returns the state. No internet: nothing changes (the 3 days of grace run)."""
        if not self.configured:
            return self.state()
        with self.lock:
            s = self._session()
            if not s.get("access"):
                return self.state()
            sent = self._pending()
            try:
                facts = self.status_provider() or {}
            except Exception:  # noqa: BLE001 - a failing fact is left out, the check still happens
                facts = {}
            try:
                data = self._rpc("wc_check_in", {"p_device": self.device(), "p_version": self.version, "p_status": facts, "p_projects": sent["projects"], "p_clips": sent["clips"], "p_consent": bool(consent)})
            except Offline:
                self.last_error = "offline"
                return self.state()
            except AccountError as e:
                self.last_error = str(e)
                return self.state()
            self.last_error = ""
            if isinstance(data, dict):
                now = self.pending_after(sent)
                s = self._session()
                s.update(result=data, checked_at=self.now())
                if data.get("ok"):
                    s["last_ok"] = self.now()
                self._write(self._file(), s)
                if data.get("ok") or data.get("code") == "disabled":
                    self._write(self._usage_file(), now)            # it was counted (a switched-off account is not counted, and its numbers are dropped)
            return self.state()

    def pending_after(self, sent: dict) -> dict:
        """What is still waiting after `sent` was handed over (more may have been counted meanwhile)."""
        now = self._pending()
        return {k: max(0, now[k] - sent.get(k, 0)) for k in now}

    # ------------------------------------------------------------------ what the app and the page need to know
    def state(self) -> dict:
        s = self._session()
        out = {"configured": self.configured, "required": self.configured, "signed_in": bool(s.get("access")), "email": s.get("email", ""), "ok": True, "code": "", "message": "",
               "disabled": False, "limit": None, "used_month": 0, "is_admin": False, "offline": self.last_error == "offline"}
        if not self.configured:
            return out
        if not s.get("access"):
            return {**out, "ok": False, "code": "not_signed_in", "message": MESSAGES["not_signed_in"]}
        r = s.get("result") or {}
        out.update(limit=r.get("limit"), used_month=int(r.get("used_month") or 0) + self._pending()["clips"], is_admin=bool(r.get("is_admin")), disabled=r.get("code") == "disabled")
        if not r:
            return {**out, "ok": False, "code": "offline_expired" if self.last_error == "offline" else "checking", "message": MESSAGES["offline_expired"] if self.last_error == "offline" else "Checking your account..."}
        if not r.get("ok"):
            return {**out, "ok": False, "code": r.get("code", "refused"), "message": str(r.get("message") or "This account cannot be used."), "reason": str(r.get("reason") or "")}
        if self.now() - float(s.get("last_ok") or 0) > GRACE:
            return {**out, "ok": False, "code": "offline_expired", "message": MESSAGES["offline_expired"]}
        return out

    def export_block(self) -> str:
        """"" when a clip may be exported, else the reason (a switched-off account, a gate that is shut, or the monthly limit reached)."""
        st = self.state()
        if not st["ok"]:
            return st["message"]
        if st["limit"] is not None and st["used_month"] >= st["limit"]:
            return f"You have used your {st['limit']} clips for this month. Ask the owner if you need more."
        return ""

    # ------------------------------------------------------------------ the owner's dashboard
    def _admin_only(self) -> None:
        if not self.state().get("is_admin"):
            raise AccountError("Only the owner can do that.")

    def admin_users(self, search: str = "") -> list:
        self._admin_only()
        return self._rpc("wc_admin_users", {"p_search": (search or "")[:80]}) or []

    def admin_summary(self) -> dict:
        self._admin_only()
        return self._rpc("wc_admin_summary") or {}

    def admin_disable(self, user: str, disabled: bool, reason: str = "") -> None:
        self._admin_only()
        self._rpc("wc_admin_set_disabled", {"p_user": _uuid(user), "p_disabled": bool(disabled), "p_reason": (reason or "")[:200]})

    def admin_limit(self, user: str, limit) -> None:
        self._admin_only()
        n = None if limit in (None, "") else int(limit)
        self._rpc("wc_admin_set_limit", {"p_user": _uuid(user), "p_limit": n})

    def admin_reset_device(self, user: str) -> None:
        self._admin_only()
        self._rpc("wc_admin_reset_device", {"p_user": _uuid(user)})

    # ------------------------------------------------------------------ in the background
    def run_forever(self, first_delay: float = 5.0) -> None:
        def loop():
            time.sleep(first_delay)
            while True:
                try:
                    self.check_in()
                except Exception:  # noqa: BLE001 - a check must never take the app down
                    pass
                time.sleep(CHECK_EVERY)
        threading.Thread(target=loop, daemon=True, name="account-check").start()


def _uuid(value) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise AccountError("That is not a valid account.")


_current: Account | None = None


def current() -> Account | None:
    """The account of the running app (set when it starts), for the parts that count exports and ask whether one may be made."""
    return _current


def set_current(account: Account | None) -> None:
    global _current
    _current = account
