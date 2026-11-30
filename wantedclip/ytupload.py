"""Connect a YouTube channel and upload finished clips to it, with their title, description, hashtags and tags.

Standard library only. The app talks straight to Google (the YouTube Data API v3) using a sign-in key that belongs to
the person running the app (see "Upload straight to YouTube" in the README), so nothing goes through anyone else's
server and nothing secret is ever part of the app's zip: the key and the login live in <your WantedClip folder>/youtube.

How it works
* Sign in: Google's "desktop app" flow. The app opens Google's page in your browser, Google sends you back to a tiny page
  the app serves on 127.0.0.1 for a minute, and the app swaps the code (with PKCE) for a long-lived login.
* Upload: YouTube's resumable upload. The video goes in pieces, so a dropped connection carries on where it stopped.
* Everything Google says is turned into a plain-words message (quota used up, login expired, ...).
"""
from __future__ import annotations

import base64
import functools
import hashlib
import http.client
import json
import os
import re
import secrets
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .net import relaxed_context
from .posttext import clean_description, clean_hashtags, clean_tags, clean_title

SCOPES = ("https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly")
UPLOAD_SCOPE = SCOPES[0]
PRIVACIES = ("private", "unlisted", "public")
CATEGORIES = {"20": "Gaming", "24": "Entertainment", "25": "News & Politics", "22": "People & Blogs", "1": "Film & Animation",
              "10": "Music", "17": "Sports", "23": "Comedy", "28": "Science & Technology"}
DEFAULT_PREFS = {"privacy": "private", "category": "20"}
CHUNK = 8 * 1024 * 1024                 # YouTube wants a multiple of 256 KiB for every piece except the last
SHORTS_MAX_SECONDS = 180                # a vertical video up to 3 minutes is a Short
CONNECT_SECONDS = 300                   # how long the sign-in page waits for you to finish in the browser
RANK = {"private": 0, "unlisted": 1, "public": 2}


@dataclass
class Endpoints:
    """Google's addresses. Tests point these at a fake server."""
    auth: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token: str = "https://oauth2.googleapis.com/token"
    revoke: str = "https://oauth2.googleapis.com/revoke"
    channels: str = "https://www.googleapis.com/youtube/v3/channels"
    upload: str = "https://www.googleapis.com/upload/youtube/v3/videos"


class YouTubeError(Exception):
    """A problem with a plain-words message. code: quota, limit, reconnect, setup, nochannel, bad, network, cancelled, other."""

    def __init__(self, message: str, code: str = "other"):
        super().__init__(message)
        self.code = code


# ----------------------------------------------------------------------------------------- talking to Google

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):            # YouTube answers 308 "keep going" with no address: never follow it
        return None


@functools.lru_cache(maxsize=1)
def _opener():
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=relaxed_context()))


def _call(method: str, url: str, headers: dict | None = None, data: bytes | None = None, timeout: float = 60):
    """(status, headers with lowercase names, body). A network problem raises OSError; an error status is just returned."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with _opener().open(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except OSError:
            body = b""
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, body
    except urllib.error.URLError as e:
        raise OSError(str(e.reason)) from e
    except http.client.HTTPException as e:
        raise OSError(str(e)) from e


def _google_error(body: bytes) -> tuple[str, str]:
    """(reason, message) out of Google's error JSON, for either its API errors or its sign-in errors."""
    try:
        d = json.loads(body or b"{}")
    except ValueError:
        return "", ""
    err = d.get("error") if isinstance(d, dict) else None
    if isinstance(err, dict):
        first = (err.get("errors") or [{}])[0]
        reason = (first.get("reason") if isinstance(first, dict) else "") or err.get("status") or ""
        return str(reason), str(err.get("message") or "")
    if isinstance(err, str):
        return err, str(d.get("error_description") or "")
    return "", ""


def explain(status: int, body: bytes) -> YouTubeError:
    """What went wrong, in words a person can act on."""
    reason, message = _google_error(body)
    low = f"{reason} {message}".lower()
    if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded") or "quota" in low:
        return YouTubeError("YouTube's daily upload allowance for this app is used up (a new Google project gets about 6 uploads a "
                            "day). It resets at midnight Pacific Time, so upload the rest tomorrow. The README explains how to ask "
                            "Google for more.", "quota")
    if reason == "uploadLimitExceeded" or "exceeded the number of videos" in low:
        return YouTubeError("This channel has reached YouTube's upload limit for the day. Try again tomorrow.", "limit")
    if reason == "invalid_grant" or status == 401 or reason in ("authError", "unauthorized"):
        return YouTubeError("Google no longer accepts the saved sign-in (it stops working after 7 days while your Google project is "
                            "still in \"Testing\" mode, or if you removed the app's access). Press \"Connect channel\" again.", "reconnect")
    if reason in ("accessNotConfigured", "SERVICE_DISABLED") or "has not been used in project" in low or "is disabled" in low:
        return YouTubeError("The YouTube Data API is switched off in your Google project. In Google Cloud open \"APIs & Services\", "
                            "then \"Library\", search for \"YouTube Data API v3\", press Enable, wait a minute and try again.", "setup")
    if reason in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT") or "insufficient authentication scopes" in low:
        return YouTubeError("Google didn't give the app permission to upload. Disconnect, press \"Connect channel\" again and tick "
                            "every box on Google's permission screen.", "reconnect")
    if reason in ("youtubeSignupRequired", "channelNotFound", "noLinkedYouTubeAccount"):
        return YouTubeError("This Google account has no YouTube channel. Sign in with the account that owns your channel.", "nochannel")
    if reason == "invalid_client" or reason == "unauthorized_client":
        return YouTubeError("Google doesn't recognise the key file. Make sure it is the \"Desktop app\" kind, then add it again.", "setup")
    if reason == "access_denied":
        return YouTubeError("Google said no to the sign-in. If your Google project is in \"Testing\" mode, add your own Google address "
                            "under OAuth consent screen, Test users, then try again.", "setup")
    if reason.startswith("invalid") and status == 400:
        return YouTubeError(f"YouTube didn't accept the video's details ({message or reason}). Change the title, description or tags "
                            "and try again.", "bad")
    return YouTubeError(f"YouTube said no ({status}): {message[:200] or reason or 'no details'}", "other")


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ----------------------------------------------------------------------------------------- the sign-in page

_DONE_PAGE = ("<!doctype html><meta charset=utf-8><title>WantedClip</title>"
              "<body style=\"font-family:system-ui,sans-serif;max-width:480px;margin:12vh auto;padding:0 20px;color:#1c1b19\">"
              "<h1 style=\"font-size:22px\">{title}</h1><p style=\"color:#6b665e\">{text}</p>")


class _Attempt:
    """One sign-in in progress."""

    def __init__(self, state: str, verifier: str, redirect: str):
        self.state, self.verifier, self.redirect = state, verifier, redirect
        self.done = False
        self.error = ""
        self.cancelled = False


class _Callback(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _page(self, code: int, title: str, text: str) -> None:
        body = _DONE_PAGE.format(title=title, text=text).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        srv = self.server
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        attempt: _Attempt = srv.attempt
        if (q.get("state") or [""])[0] != attempt.state or not (q.get("code") or q.get("error")):
            return self._page(404, "Not for WantedClip", "You can close this tab.")     # favicon requests and strangers
        if q.get("error"):
            what = q["error"][0]
            attempt.error = (explain(400, json.dumps({"error": what}).encode()).args[0] if what == "access_denied"
                             else f"Google stopped the sign-in ({what}). Press \"Connect channel\" to try again.")
            attempt.done = True
            return self._page(200, "Not connected", "Google said no, so nothing was connected. Go back to WantedClip to see why.")
        try:
            srv.account._finish_connect(q["code"][0], attempt)
        except YouTubeError as e:
            attempt.error = str(e)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            attempt.error = "Something went wrong while connecting. Check the black window for details."
        attempt.done = True
        if attempt.error:
            return self._page(200, "Not connected", "Go back to WantedClip to see what to fix.")
        self._page(200, "Connected", "WantedClip can now upload to your channel. You can close this tab.")


# ----------------------------------------------------------------------------------------- the account

class Account:
    """The Google sign-in key, the saved login, the channel it belongs to, and the upload settings."""

    def __init__(self, folder: Path | str, endpoints: Endpoints | None = None, clock=time.time):
        self.dir = Path(folder)
        self.endpoints = endpoints or Endpoints()
        self.clock = clock
        self.lock = threading.RLock()
        self.attempt: _Attempt | None = None
        self.last_error = ""

    # -- files (never inside the app's folder, never in a zip)
    def _read(self, name: str):
        try:
            return json.loads((self.dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write(self, name: str, data) -> None:
        with self.lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / (name + ".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)            # a login: only you may read it (no effect on Windows, which is fine)
            except OSError:
                pass
            os.replace(tmp, self.dir / name)

    def _delete(self, name: str) -> None:
        try:
            (self.dir / name).unlink()
        except OSError:
            pass

    # -- the Google key file
    def save_client(self, text: str) -> None:
        bad = ("That isn't a Google key file. Choose the .json file you downloaded from Google Cloud "
               "(it is called client_secret_....json).")
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            raise YouTubeError(bad, "setup")
        if not isinstance(data, dict):
            raise YouTubeError(bad, "setup")
        if data.get("type") == "service_account":
            raise YouTubeError("That is a service-account key, which cannot upload to a YouTube channel. Create an \"OAuth client ID\" "
                               "of type \"Desktop app\" and download that file.", "setup")
        if "installed" not in data and "web" in data:
            raise YouTubeError("That key is for a \"Web application\". Create a new OAuth client ID, choose \"Desktop app\" as the "
                               "type, and download that one.", "setup")
        inst = data.get("installed")
        cid = str((inst or {}).get("client_id") or "").strip() if isinstance(inst, dict) else ""
        secret = str((inst or {}).get("client_secret") or "").strip() if isinstance(inst, dict) else ""
        if not cid or not secret:
            raise YouTubeError(bad, "setup")
        with self.lock:
            self.cancel_connect()
            self._write("client.json", {"client_id": cid, "client_secret": secret})
            self._delete("token.json")          # a login belongs to the key it was made with
            self.last_error = ""

    def forget_client(self) -> None:
        self.disconnect()
        self._delete("client.json")

    # -- settings for uploads (privacy and category you used last)
    def prefs(self) -> dict:
        saved = self._read("prefs.json") or {}
        out = dict(DEFAULT_PREFS)
        if saved.get("privacy") in PRIVACIES:
            out["privacy"] = saved["privacy"]
        if saved.get("category") in CATEGORIES:
            out["category"] = saved["category"]
        return out

    def save_prefs(self, privacy=None, category=None) -> dict:
        p = self.prefs()
        if privacy in PRIVACIES:
            p["privacy"] = privacy
        if category in CATEGORIES:
            p["category"] = category
        self._write("prefs.json", p)
        return p

    # -- what the page shows
    def status(self) -> dict:
        tok = self._read("token.json") or {}
        a = self.attempt
        return {"client": bool(self._read("client.json")), "connected": bool(tok.get("refresh_token")),
                "channel": tok.get("channel") if tok.get("refresh_token") else None,
                "connecting": bool(a and not a.done and not a.cancelled), "error": a.error if a and a.done else self.last_error,
                "prefs": self.prefs()}

    # -- signing in
    def connect(self, open_browser: bool = True, timeout: float = CONNECT_SECONDS) -> str:
        """Start the sign-in; returns the Google address to open. The result shows up in status()."""
        client = self._read("client.json")
        if not client:
            raise YouTubeError("Add the Google key file first (step 1).", "setup")
        with self.lock:
            self.cancel_connect()
            self.last_error = ""
            verifier, challenge = _pkce()
            srv = HTTPServer(("127.0.0.1", 0), _Callback)
            srv.timeout = 0.5
            attempt = _Attempt(secrets.token_urlsafe(24), verifier, f"http://127.0.0.1:{srv.server_address[1]}/")
            srv.attempt, srv.account = attempt, self
            self.attempt = attempt
            url = self.endpoints.auth + "?" + urllib.parse.urlencode({
                "client_id": client["client_id"], "redirect_uri": attempt.redirect, "response_type": "code",
                "scope": " ".join(SCOPES), "state": attempt.state, "code_challenge": challenge, "code_challenge_method": "S256",
                "access_type": "offline", "prompt": "consent select_account"})
        threading.Thread(target=self._serve, args=(srv, attempt, time.time() + timeout), daemon=True, name="youtube-signin").start()
        if open_browser:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass                            # the page also shows the link
        return url

    def _serve(self, srv: HTTPServer, attempt: _Attempt, deadline: float) -> None:
        try:
            while not attempt.done and not attempt.cancelled and time.time() < deadline:
                srv.handle_request()
            if not attempt.done and not attempt.cancelled:
                attempt.error = "Google never sent you back (the sign-in waited 5 minutes). Press \"Connect channel\" to try again."
                attempt.done = True
        finally:
            srv.server_close()

    def finish_from_url(self, url: str) -> None:
        """Finish a sign-in from the address Google sent the browser back to. For when the browser is not on the same machine as the app (a phone
        signing in to the app on a server): the page it lands on cannot open, but its address holds the code, so you copy it and paste it here."""
        a = self.attempt
        if a is None or a.done or a.cancelled:
            raise YouTubeError("Press \"Connect channel\" first, sign in with Google, then paste the address here.", "setup")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(str(url).strip()).query)
        if (q.get("state") or [""])[0] != a.state:
            raise YouTubeError("That address belongs to a different sign-in. Press \"Connect channel\" and try again, then paste the new address.", "reconnect")
        if q.get("error"):
            what = q["error"][0]
            a.error = (explain(400, json.dumps({"error": what}).encode()).args[0] if what == "access_denied"
                       else f"Google stopped the sign-in ({what}). Press \"Connect channel\" to try again.")
            a.done = True
            raise YouTubeError(a.error, "reconnect")
        code = (q.get("code") or [""])[0]
        if not code:
            raise YouTubeError("There is no code in that address. Copy the WHOLE address from the page's address bar (it starts with http://127.0.0.1).", "setup")
        try:
            self._finish_connect(code, a)
        except YouTubeError as e:
            a.error, a.done = str(e), True
            raise
        a.done = True

    def cancel_connect(self) -> None:
        if self.attempt and not self.attempt.done:
            self.attempt.cancelled = True

    def _token_request(self, fields: dict) -> dict:
        client = self._read("client.json")
        if not client:
            raise YouTubeError("Add the Google key file first.", "setup")
        data = urllib.parse.urlencode({**fields, "client_id": client["client_id"], "client_secret": client["client_secret"]}).encode()
        try:
            status, _, body = _call("POST", self.endpoints.token, {"Content-Type": "application/x-www-form-urlencoded"}, data)
        except OSError as e:
            raise YouTubeError(f"Couldn't reach Google ({e}). Check the internet connection.", "network")
        if status != 200:
            raise explain(status, body)
        try:
            return json.loads(body)
        except ValueError:
            raise YouTubeError("Google sent something the app couldn't read.", "other")

    def _finish_connect(self, code: str, attempt: _Attempt) -> None:
        r = self._token_request({"grant_type": "authorization_code", "code": code, "redirect_uri": attempt.redirect,
                                 "code_verifier": attempt.verifier})
        if UPLOAD_SCOPE not in str(r.get("scope") or ""):
            raise YouTubeError("The permission to upload videos wasn't ticked on Google's screen. Press \"Connect channel\" again and "
                               "tick every box.", "reconnect")
        if not r.get("refresh_token"):
            raise YouTubeError("Google didn't give a lasting login. Remove WantedClip at myaccount.google.com/permissions, then press "
                               "\"Connect channel\" again.", "reconnect")
        access = str(r.get("access_token") or "")
        channel = self._fetch_channel(access)
        self._write("token.json", {"refresh_token": r["refresh_token"], "access_token": access,
                                   "expires_at": self.clock() + int(r.get("expires_in") or 3600), "scope": r.get("scope", ""),
                                   "channel": channel, "connected": self.clock()})

    def _fetch_channel(self, access: str) -> dict:
        url = self.endpoints.channels + "?" + urllib.parse.urlencode({"part": "snippet", "mine": "true"})
        try:
            status, _, body = _call("GET", url, {"Authorization": f"Bearer {access}"})
        except OSError as e:
            raise YouTubeError(f"Couldn't reach YouTube ({e}). Check the internet connection.", "network")
        if status != 200:
            raise explain(status, body)
        try:
            items = json.loads(body).get("items") or []
        except ValueError:
            items = []
        if not items:
            raise YouTubeError("This Google account has no YouTube channel. Sign in with the account (or pick the brand channel) that "
                               "owns your channel.", "nochannel")
        sn = items[0].get("snippet") or {}
        return {"id": items[0].get("id", ""), "title": sn.get("title", ""), "handle": sn.get("customUrl", "")}

    def access_token(self, force: bool = False) -> str:
        """A working access token, refreshed when it is about to run out."""
        with self.lock:
            tok = self._read("token.json")
            if not tok or not tok.get("refresh_token"):
                raise YouTubeError("Connect your YouTube channel first.", "reconnect")
            if not force and tok.get("access_token") and float(tok.get("expires_at") or 0) - 60 > self.clock():
                return tok["access_token"]
            r = self._token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
            tok["access_token"] = str(r.get("access_token") or "")
            tok["expires_at"] = self.clock() + int(r.get("expires_in") or 3600)
            self._write("token.json", tok)
            return tok["access_token"]

    def disconnect(self) -> None:
        with self.lock:
            self.cancel_connect()
            tok = self._read("token.json") or {}
            self._delete("token.json")
            self.last_error = ""
        if tok.get("refresh_token"):                # tell Google too, so the app's access really is gone
            try:
                _call("POST", self.endpoints.revoke, {"Content-Type": "application/x-www-form-urlencoded"},
                      urllib.parse.urlencode({"token": tok["refresh_token"]}).encode(), timeout=10)
            except OSError:
                pass


# ----------------------------------------------------------------------------------------- what to send

def parse_publish_at(text, now: datetime | None = None) -> str:
    """A time in the future as YouTube wants it (UTC, 2026-11-17T18:00:00Z)."""
    now = now or datetime.now(timezone.utc)
    try:
        t = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        raise YouTubeError("That publish time isn't a date and time.", "bad")
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    t = t.astimezone(timezone.utc)
    if t < now + timedelta(minutes=2):
        raise YouTubeError("That publish time has already passed. Pick a time in the future.", "bad")
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def clip_fields(clip: dict, project_title: str = "", words: list[dict] | None = None, base_tags="", streamer: str = "", credit: str = "") -> dict:
    """The title, description, hashtags and tags that will go with a clip: its Post text, with a basic version made on the
    spot for anything missing. 'basic' says some of it came from that basic version (no AI wrote it)."""
    from .posttext import rule_based_post
    from .titles import clip_text
    post = clip.get("post") or {}
    basic = None

    def fallback() -> dict:
        nonlocal basic
        if basic is None:
            text = clip_text(words, float(clip["start"]), float(clip["end"])) if words else ""
            basic = rule_based_post(clip.get("title", ""), clip.get("hook", ""), text, "shorts", project_title, base_tags)
        return basic

    # a title written for the post is used while it still belongs to this clip (or you typed it); renaming the clip wins otherwise
    own = post.get("title") if post.get("title") and (post.get("title_locked") or post.get("for_title") in (None, clip.get("title"))) else ""
    title = own or (clip.get("title") if post.get("title") else "") or fallback().get("title") or clip.get("title") or clip.get("hook") or "Clip"
    description = post.get("description") or fallback().get("description", "")
    if streamer and streamer.lower() not in description.lower().replace("'s live stream", ""):
        description = (description + "\n\n" if description else "") + f"Clip from {streamer}'s live stream. Go and watch them live."      # credit where the clip came from
    elif streamer and "live stream" not in description.lower():
        description += f"\n\nClip from {streamer}'s live stream. Go and watch them live."
    if credit and credit.lower() not in description.lower():              # the line about the channel behind the app (a switch in Settings; none for campaign clips)
        description = (description + "\n\n" if description else "") + credit
    hashtags = post.get("hashtags") or fallback().get("hashtags", [])
    tags = post.get("tags") or fallback().get("tags", [])
    return {"title": title, "description": description, "hashtags": list(hashtags), "tags": list(tags),
            "basic": basic is not None and not (post.get("ai") or post.get("edited"))}


MAX_HASHTAGS = 3          # a title or description stuffed with hashtags (#viral #new ...) is read as spam and gets little reach


def _no_brackets(text: str) -> str:
    return text.replace("<", "").replace(">", "")           # YouTube rejects angle brackets in titles and descriptions


def video_metadata(fields: dict, *, category: str = "20", privacy: str = "private", publish_at: str | None = None,
                   seconds: float = 0) -> dict:
    """The JSON YouTube wants for videos.insert: {"snippet": ..., "status": ...}."""
    title = _no_brackets(re.sub(r"\s*#\w+", "", clean_title(fields.get("title")))).strip(" -|:,") or "Clip"      # hashtags belong in the description, not the title
    required = clean_hashtags(fields.get("required_hashtags"), 10)             # a campaign's hashtags: always sent, even if that makes more than the usual few
    tags = [*required, *[t for t in clean_hashtags(fields.get("hashtags"), MAX_HASHTAGS) if t not in required]]
    keep = max(MAX_HASHTAGS, len(required))
    if seconds and seconds <= SHORTS_MAX_SECONDS and "#shorts" not in tags:
        tags = [*required, "#shorts", *tags[len(required):]]
    tags = tags[:keep]
    desc = _no_brackets(clean_description(fields.get("description"), 3500))
    description = "\n\n".join(p for p in (desc, " ".join(tags)) if p)
    snippet = {"title": title, "description": description, "categoryId": category if category in CATEGORIES else "20"}
    kw = [_no_brackets(t) for t in clean_tags(fields.get("tags"))]
    if kw:
        snippet["tags"] = kw
    status = {"privacyStatus": privacy if privacy in PRIVACIES else "private", "selfDeclaredMadeForKids": False, "embeddable": True}
    if publish_at:
        status["privacyStatus"], status["publishAt"] = "private", publish_at       # YouTube makes it public at that time
    return {"snippet": snippet, "status": status}


# ----------------------------------------------------------------------------------------- the upload

def upload_video(account: Account, path: Path | str, meta: dict, progress=None, cancelled=None, chunk: int = CHUNK,
                 sleep=time.sleep, retries: int = 6) -> dict:
    """Send one video to the connected channel in pieces and return YouTube's video record.

    progress(sent, total) is called as pieces arrive; cancelled() -> True stops it. A dropped connection or a 5xx answer
    is retried (asking YouTube how much it already has), so a bad minute doesn't lose the whole upload."""
    path = Path(path)
    size = path.stat().st_size
    if size <= 0:
        raise YouTubeError("This clip's video file is empty. Export it again first.", "bad")
    token = account.access_token()
    session = _start_session(account, token, meta, size, sleep)
    sent, failures, need_query = 0, 0, False        # failures: problems in a row without one piece getting through
    if progress:
        progress(0, size)
    with open(path, "rb") as f:
        while True:
            if cancelled and cancelled():
                raise YouTubeError("Cancelled.", "cancelled")
            try:
                if need_query:                                  # after a problem, ask how much YouTube really has
                    status, headers, body = _call("PUT", session, {"Content-Range": f"bytes */{size}", "Content-Length": "0"}, b"")
                else:
                    f.seek(sent)
                    data = f.read(chunk)
                    end = sent + len(data) - 1
                    status, headers, body = _call("PUT", session, {"Authorization": f"Bearer {token}", "Content-Type": "video/mp4",
                                                                   "Content-Range": f"bytes {sent}-{end}/{size}"}, data, timeout=180)
            except OSError as e:
                failures, need_query = failures + 1, True
                if failures > retries:
                    raise YouTubeError(f"The connection to YouTube kept dropping ({e}). Try again when the internet is steadier.", "network")
                sleep(min(30, 2 ** failures))
                continue
            if status in (200, 201):
                try:
                    return json.loads(body)
                except ValueError:
                    raise YouTubeError("YouTube accepted the video but sent something the app couldn't read. Check YouTube Studio.", "other")
            if status == 308:
                got = re.fullmatch(r"bytes=0-(\d+)", headers.get("range", "").strip())
                sent = int(got.group(1)) + 1 if got else 0
                if not need_query:
                    failures = 0                                # a real piece got through
                need_query = False
                if progress:
                    progress(min(sent, size), size)
                continue
            if status == 404:
                raise YouTubeError("YouTube forgot this upload (it waits about a week). Start it again.", "other")
            failures, need_query = failures + 1, True
            if status in (500, 502, 503, 504):
                if failures > retries:
                    raise explain(status, body)
                sleep(min(30, 2 ** failures))
                continue
            if status == 401 and failures <= 2:
                token = account.access_token(force=True)
                continue
            raise explain(status, body)


def _start_session(account: Account, token: str, meta: dict, size: int, sleep) -> str:
    url = account.endpoints.upload + "?" + urllib.parse.urlencode({"uploadType": "resumable", "part": "snippet,status"})
    data = json.dumps(meta).encode("utf-8")
    refreshed = False
    for attempt in range(3):
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                   "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}
        try:
            status, hdrs, body = _call("POST", url, headers, data)
        except OSError as e:
            if attempt == 2:
                raise YouTubeError(f"Couldn't reach YouTube ({e}). Check the internet connection.", "network")
            sleep(2 ** attempt)
            continue
        if status == 200 and hdrs.get("location"):
            return hdrs["location"]
        if status == 401 and not refreshed:
            token, refreshed = account.access_token(force=True), True
            continue
        if status in (500, 502, 503, 504) and attempt < 2:
            sleep(2 ** attempt)
            continue
        raise explain(status, body)
    raise YouTubeError("Couldn't start the upload. Try again.", "other")


# ----------------------------------------------------------------------------------------- the queue

STOP_ALL = ("quota", "limit", "reconnect", "setup", "nochannel")        # problems that would hit every clip in the batch


class UploadQueue:
    """Uploads run one after another in the background, so you can close the dialog (but not the app) while they go."""

    def __init__(self, account: Account, on_done=None):
        self.account = account
        self.on_done = on_done                  # on_done(job_state, video) after a success
        self.sleep = time.sleep
        self.chunk = CHUNK
        self.lock = threading.Lock()
        self.jobs: dict[tuple, dict] = {}
        self.order: list[tuple] = []
        self.worker: threading.Thread | None = None

    @staticmethod
    def _key(pid: str, uid) -> tuple:
        return (pid, int(uid))

    def busy(self, pid: str, uid) -> bool:
        j = self.jobs.get(self._key(pid, uid))
        return bool(j and j["state"] in ("queued", "uploading"))

    def submit(self, pid: str, uid, path, meta: dict, title: str = "") -> None:
        key = self._key(pid, uid)
        job = {"pid": pid, "uid": int(uid), "title": title or meta["snippet"]["title"], "state": "queued", "sent": 0, "total": 0,
               "error": "", "error_code": "", "video_id": "", "restricted": False, "asked": meta["status"]["privacyStatus"],
               "privacy": "", "publish_at": meta["status"].get("publishAt", ""), "updated": time.time(),
               "sent_text": {"title": meta["snippet"]["title"], "description": meta["snippet"].get("description", "")[:1200]},         # exactly what was sent, so it can be compared with what YouTube shows
               "_path": str(path), "_meta": meta, "_cancel": False}
        with self.lock:
            self.jobs[key] = job
            self.order = [k for k in self.order if k != key] + [key]
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self._run, daemon=True, name="youtube-uploads")
                self.worker.start()

    def states(self, pid: str | None = None) -> list[dict]:
        with self.lock:
            return [{k: v for k, v in self.jobs[key].items() if not k.startswith("_")}
                    for key in self.order if key in self.jobs and (pid is None or key[0] == pid)]

    def cancel(self, pid: str | None = None, uid=None) -> int:
        n = 0
        with self.lock:
            for key, j in self.jobs.items():
                if j["state"] in ("queued", "uploading") and (pid is None or key[0] == pid) and (uid is None or key[1] == int(uid)):
                    j["_cancel"] = True
                    if j["state"] == "queued":
                        j["state"], j["error"], j["error_code"] = "error", "Cancelled.", "cancelled"
                    n += 1
        return n

    def wait(self, timeout: float = 30) -> bool:
        """Block until the queue is empty (for tests and the command line)."""
        end = time.time() + timeout
        while time.time() < end:
            w = self.worker
            if not w or not w.is_alive():
                return True
            w.join(0.05)
        return False

    def _next(self):
        with self.lock:
            for key in self.order:
                j = self.jobs.get(key)
                if j and j["state"] == "queued":
                    j["state"] = "uploading"
                    return j
            self.worker = None
            return None

    def _fail_rest(self, message: str, code: str) -> None:
        with self.lock:
            for j in self.jobs.values():
                if j["state"] == "queued":
                    j["state"], j["error"], j["error_code"] = "error", "Not tried: " + message, code

    def _run(self) -> None:
        while True:
            j = self._next()
            if j is None:
                return
            try:
                def progress(sent, total, j=j):
                    j["sent"], j["total"], j["updated"] = sent, total, time.time()
                video = upload_video(self.account, j["_path"], j["_meta"], progress=progress, cancelled=lambda j=j: j["_cancel"],
                                     chunk=self.chunk, sleep=self.sleep)
            except YouTubeError as e:
                j["state"], j["error"], j["error_code"], j["updated"] = "error", str(e), e.code, time.time()
                if e.code in STOP_ALL:
                    self._fail_rest(str(e), e.code)
                continue
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                j["state"], j["error"], j["error_code"], j["updated"] = "error", "Something went wrong inside the app. Check the black window for details.", "other", time.time()
                continue
            vid = str(video.get("id") or "")
            got = str((video.get("status") or {}).get("privacyStatus") or j["asked"])
            j["video_id"], j["privacy"] = vid, got
            j["restricted"] = RANK.get(got, 0) < RANK.get(j["asked"], 0)      # YouTube made it more private than asked
            j["sent"] = j["total"] = j["total"] or 1
            j["state"], j["updated"] = "done", time.time()
            if self.on_done:
                try:
                    self.on_done({k: v for k, v in j.items() if not k.startswith("_")}, video)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
