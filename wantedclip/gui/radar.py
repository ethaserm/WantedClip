"""Stream radar: look for BIG live streams (a game, a tag, a streamer you name, or any big stream), tell you about them, and start watching them by itself.

Every few minutes it asks YouTube (through yt-dlp, no key needed) and, if you gave it a free Twitch key, Twitch which streams are live
and how many people are watching. A stream that matches your words and has enough viewers is a "find": you get an alert (in the app,
a notification, and on your phone if you set that up) and, when "start watching by itself" is on, the app starts a normal stream watch
on it. That watch records it, finds the moments, cuts the clips and exports them, exactly as if you had pasted the link yourself.

The parts that touch the network are attributes of Radar, so tests can swap them for fakes."""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .. import streamclip as sc
from ..net import relaxed_context
from .streams import ACTIVE

DEFAULTS = {"on": False, "keywords": "gta 6, gta vi, grand theft auto vi", "streamers": "", "anything": False, "min_viewers": 500, "auto_watch": False, "auto_choice": False, "alert_clips": True, "alert_problems": True, "max_auto": 4,
            "every": 2, "every_v": 0, "max_hours": 0, "youtube": True, "twitch_id": "", "twitch_secret": "", "ntfy": "", "sensitivity": 75, "autoclip": 60,
            "lookback": 1000}                     # when you are late: 0 off, 15 / 60 / 180 minutes, 1000 the whole stream
EXTRA_WORDS = ("live", "early access", "gameplay", "launch")      # added to the first search word of a big new game: what big streams put in their titles
GENERIC_EXTRA_WORDS = ("live", "gameplay")                         # the same for any other word or tag
MIN_FREE_BYTES = 15 * 1024 ** 3             # the radar never starts a recording when the disk has less than this free
SYNONYMS = ("gta 6", "gta vi", "gta6", "gtavi", "grand theft auto vi", "grand theft auto 6")      # one game, many spellings
TWITCH_API = "https://api.twitch.tv/helix"
TWITCH_AUTH = "https://id.twitch.tv/oauth2/token"
NTFY = "https://ntfy.sh"
MAX_EVENTS = 60


class RadarError(Exception):
    """A problem looking for streams, in plain words."""


# ------------------------------------------------------------------------------------------- words

def split_keywords(text) -> list[str]:
    out: list[str] = []
    for part in re.split(r"[,\n]+", str(text or "")):
        w = re.sub(r"\s+", " ", part).strip().lower()[:40]
        if w and w not in out:
            out.append(w)
    return out[:8]


def expand_terms(keywords) -> list[str]:
    """Every spelling that counts as a match: "gta 6" also matches "GTA VI", "gta6", "Grand Theft Auto VI" and so on."""
    terms = list(keywords) if isinstance(keywords, (list, tuple)) else split_keywords(keywords)
    for t in list(terms):
        if t in SYNONYMS:
            terms += [s for s in SYNONYMS if s not in terms]
    return list(dict.fromkeys(terms + [t.replace(" ", "") for t in terms if " " in t]))


def matches(text: str, terms: list[str]) -> bool:
    """True when one of the terms is in the text as whole words (so "gta vi" does not match "gta vice city")."""
    low = re.sub(r"\s+", " ", re.sub(r"[-_.:/|]+", " ", str(text or "").lower()))        # "GTA-VI" and "gta_vi" read as "gta vi"
    return any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", low) for t in terms)


def split_streamers(text) -> list[str]:
    """The streamers you typed (names, @names or channel links) split at commas and lines: at most 20, no repeats."""
    out: list[str] = []
    for part in re.split(r"[,\n]+", str(text or "")):
        w = re.sub(r"\s+", " ", part).strip()[:120]
        if w and w.lower() not in [o.lower() for o in out]:
            out.append(w)
    return out[:20]


LOGIN = re.compile(r"[a-z0-9_]{3,25}")
HANDLE = re.compile(r"[\w.\-]{3,40}")


def parse_streamer(text: str) -> dict:
    """What a typed streamer means: {"name": the words that must be in a channel's name, "twitch": a Twitch login or "", "youtube": the address that shows
    a YouTube channel's stream or ""}. A plain name is tried as a Twitch login and searched for on YouTube. Raises ValueError, in plain words, for a link
    that is not a Twitch or YouTube channel."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        raise ValueError("A streamer needs a name.")
    if re.match(r"(https?://|www\.|(m\.)?(twitch\.tv|youtube\.com|youtu\.be)/)", t, re.I):
        u = urllib.parse.urlsplit(t if "://" in t else "https://" + t)
        host = (u.hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host[2:] if host.startswith("m.") else host
        parts = [urllib.parse.unquote(p) for p in u.path.split("/") if p]
        if host == "twitch.tv" and parts and LOGIN.fullmatch(parts[0].lower()) and parts[0].lower() not in ("videos", "directory", "downloads"):
            return {"name": parts[0].lower(), "twitch": parts[0].lower(), "youtube": ""}
        if host == "youtube.com" and parts and parts[0].startswith("@") and HANDLE.fullmatch(parts[0][1:]):
            return {"name": parts[0][1:].lower(), "twitch": "", "youtube": f"https://www.youtube.com/{parts[0]}/live"}
        if host == "youtube.com" and len(parts) > 1 and parts[0] in ("channel", "c", "user") and HANDLE.fullmatch(parts[1]):
            return {"name": "" if parts[0] == "channel" else parts[1].lower(), "twitch": "", "youtube": f"https://www.youtube.com/{parts[0]}/{parts[1]}/live"}
        if host in ("youtube.com", "youtu.be", "twitch.tv"):
            raise ValueError("That link is one video, not a streamer. Type the streamer's name, or paste the link of their channel.")
        raise ValueError("Use the streamer's name, or the link of their Twitch or YouTube channel.")
    name = t.lstrip("@").strip()
    if not name or len(name) > 60:
        raise ValueError("A streamer's name is 1 to 60 letters.")
    flat = re.sub(r"\s+", "", name.lower())
    handle = f"https://www.youtube.com/@{re.sub(chr(32), '', name)}/live" if t.startswith("@") and HANDLE.fullmatch(re.sub(r"\s+", "", name)) else ""
    return {"name": name.lower(), "twitch": flat if LOGIN.fullmatch(flat) else "", "youtube": handle}


def same_channel(name: str, channel: str) -> bool:
    """Is this channel the streamer? Spaces, capitals and signs do not count ("kai cenat" is "Kai Cenat" and "KaiCenat Live"); a very short name must be exact."""
    n, c = re.sub(r"[\W_]+", "", str(name or "").lower()), re.sub(r"[\W_]+", "", str(channel or "").lower())
    if not n or not c:
        return False
    return n == c or (len(n) >= 4 and len(c) >= 4 and (n in c or c in n))


# ------------------------------------------------------------------------------------------- settings

def clean_settings(body: dict, old: dict) -> dict:
    """The saved settings with the valid parts of `body` applied. Raises ValueError with a plain message for a bad phone topic."""
    s = {**DEFAULTS, **old}

    def num(key, lo, hi):
        v = body.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            s[key] = int(max(lo, min(hi, v)))

    for key in ("on", "auto_watch", "youtube", "alert_clips", "alert_problems", "anything"):
        if isinstance(body.get(key), bool):
            s[key] = body[key]
    if isinstance(body.get("auto_watch"), bool):
        s["auto_choice"] = True                       # you chose it yourself: from now on it is kept as you set it
    num("min_viewers", 0, 1_000_000)
    num("max_auto", 1, 12)
    num("every", 2, 60)
    s["every_v"] = 2                              # from now on the number is yours (see settings())
    num("max_hours", 0, 12)                       # 0 = never: a watch stops only when you stop it (or the stream ends)
    num("sensitivity", 50, 95)
    num("autoclip", 0, 100)
    if not isinstance(body.get("lookback"), bool) and body.get("lookback") in (0, 15, 60, 180, 1000):
        s["lookback"] = int(body["lookback"])
    if isinstance(body.get("keywords"), str):
        s["keywords"] = ", ".join(split_keywords(body["keywords"]))
    if isinstance(body.get("streamers"), str):
        names = split_streamers(body["streamers"])
        for n in names:
            parse_streamer(n)                         # a link that is not a streamer's channel is refused here, in plain words
        s["streamers"] = ", ".join(names)
    if not split_keywords(s["keywords"]) and not split_streamers(s["streamers"]) and not s["anything"]:
        raise ValueError("Write at least one word or tag to look for (like gta 6 or valorant), or a streamer's name, or switch on \"Any big stream\".")
    if isinstance(body.get("ntfy"), str):
        topic = body["ntfy"].strip()
        if topic and not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", topic):
            raise ValueError("The phone name must be 6 to 64 letters, numbers, - or _ (make up something nobody could guess).")
        s["ntfy"] = topic
    if isinstance(body.get("twitch_id"), str):
        value = body["twitch_id"].strip()[:100]
        if value and not re.fullmatch(r"[A-Za-z0-9]+", value):
            raise ValueError("A Twitch key only has letters and numbers. Copy it again from the Twitch page.")
        s["twitch_id"] = value
    if isinstance(body.get("twitch_secret"), str) and body["twitch_secret"].strip():       # an empty box keeps the secret you saved
        value = body["twitch_secret"].strip()[:100]
        if not re.fullmatch(r"[A-Za-z0-9]+", value):
            raise ValueError("A Twitch key only has letters and numbers. Copy it again from the Twitch page.")
        s["twitch_secret"] = value
    if body.get("clear_twitch") is True:
        s["twitch_id"] = s["twitch_secret"] = ""
    return s


# ------------------------------------------------------------------------------------------- the network parts

def _friendly(raw) -> str:
    """The reason in plain words, followed by what yt-dlp itself said (so a wrong guess can be corrected from a screenshot)."""
    from .ytauth import plain_error
    said = plain_error(raw)
    if re.search(r"not a bot|confirm you.re not a (bot|robot)", said, re.I):
        msg = ("YouTube is asking this computer to prove it is not a robot. Open Settings, choose the browser you are signed in to "
               "YouTube with (YouTube login), and look again in a few minutes.")
    else:
        try:
            from .ytauth import download_message
            msg = download_message(raw, "")[:260]
        except Exception:  # noqa: BLE001
            msg = said[:260]
    return f"{msg} [yt-dlp said: {said[:200]}]"


LIVE_FILTER = "EgJAAQ=="            # YouTube's "Live" filter
LIVE_MOST_VIEWED = "CAMSAkAB"       # the same filter, with the results sorted by view count (the biggest streams first)


def yt_search(query: str, extra: dict, limit: int = 15, sort: str = "relevance") -> list[dict]:
    """YouTube's search, filtered to streams that are live now: [{id, url, title, channel, viewers or None}].
    sort "views" puts the streams with the most viewers first (a plain search lists them by relevance, so a huge stream can be far down)."""
    try:
        import yt_dlp
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query, "sp": LIVE_MOST_VIEWED if sort == "views" else LIVE_FILTER})
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True, "playlistend": limit,
                "socket_timeout": 20, "logger": sc._QuietLog(), **(extra or {})}
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False) or {}
    except Exception as e:  # noqa: BLE001
        raise RadarError(_friendly(e))
    out = []
    for e in info.get("entries") or []:
        vid = str((e or {}).get("id") or "")
        if not vid or (e.get("live_status") in ("is_upcoming", "was_live", "post_live", "not_live")):
            continue
        count = e.get("view_count")
        out.append({"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": str(e.get("title") or ""),
                    "channel": str(e.get("channel") or e.get("uploader") or ""), "viewers": int(count) if isinstance(count, (int, float)) else None})
    return out


def yt_details(url: str, extra: dict, strict: bool = False) -> dict | None:
    """Is this video (or channel) live right now, and how many are watching: {live, viewers or None, id, url, title, channel}, or None when it cannot be read."""
    try:
        import yt_dlp
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 20, "logger": sc._QuietLog(),
                "ignore_no_formats_error": True, **(extra or {})}
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False) or {}
    except Exception:  # noqa: BLE001
        if strict:
            raise                                          # the caller wants to know why (offline, missing, no connection ...)
        return None
    live = bool(info.get("is_live") or info.get("live_status") == "is_live")
    count = info.get("concurrent_view_count")
    if count is None and live:
        count = info.get("view_count")                       # a Twitch channel says its audience this way
    when, length = info.get("release_timestamp") or info.get("timestamp"), info.get("duration")
    return {"live": live, "viewers": int(count) if isinstance(count, (int, float)) else None, "id": str(info.get("id") or ""), "url": str(info.get("webpage_url") or url),
            "title": str(info.get("title") or ""), "channel": str(info.get("channel") or info.get("uploader") or ""),
            "timestamp": float(when) if isinstance(when, (int, float)) and not isinstance(when, bool) else None,
            "duration": float(length) if isinstance(length, (int, float)) and not isinstance(length, bool) else None}


def _http_json(method: str, url: str, headers: dict | None = None, data: bytes | None = None, timeout: float = 20):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=relaxed_context()) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b"{}").get("message", "")
        except (ValueError, OSError):
            msg = ""
        raise RadarError(f"Twitch said no ({e.code}){': ' + msg if msg else ''}. Check the Client ID and Secret.")
    except OSError as e:
        raise RadarError(f"Couldn't reach Twitch ({getattr(e, 'reason', e)}).")
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise RadarError("Twitch sent something the app couldn't read.")


class Twitch:
    """Twitch's official API with the free key you make at dev.twitch.tv (an app token, no login needed)."""

    def __init__(self, api: str = TWITCH_API, auth: str = TWITCH_AUTH, clock=time.time):
        self.api, self.auth, self.clock = api, auth, clock
        self._token: tuple[str, str, float] | None = None            # (client id, token, expires)

    def token(self, client_id: str, secret: str) -> str:
        if self._token and self._token[0] == client_id and self._token[2] - 60 > self.clock():
            return self._token[1]
        data = urllib.parse.urlencode({"client_id": client_id, "client_secret": secret, "grant_type": "client_credentials"}).encode()
        r = _http_json("POST", self.auth, {"Content-Type": "application/x-www-form-urlencoded"}, data)
        if not r.get("access_token"):
            raise RadarError("Twitch did not give a token. Check the Client ID and Secret.")
        self._token = (client_id, r["access_token"], self.clock() + int(r.get("expires_in") or 3600))
        return r["access_token"]

    def live(self, client_id: str, secret: str, terms: list[str], logins=(), anything: bool = False) -> list[dict]:
        """Live streams that fit what you asked for: the streamers you named (Twitch lists only the ones live now), the streams of a game or category
        that matches your words, streams with your words in their title, game or tags, and, when asked, the biggest streams of all."""
        headers = {"Client-Id": client_id, "Authorization": "Bearer " + self.token(client_id, secret)}
        out: list[dict] = []
        seen: set[str] = set()

        def streams(params):
            return _http_json("GET", f"{self.api}/streams?" + urllib.parse.urlencode(params), headers).get("data") or []

        def fits(s):
            return matches(" ".join([str(s.get("title", "")), str(s.get("game_name", "")), *map(str, s.get("tags") or [])]), terms)

        def take(rows, keep=lambda s: True):
            for s in rows:
                login = str(s.get("user_login") or "")
                sid = str(s.get("id") or login)
                if s.get("type", "live") != "live" or sid in seen or not keep(s):
                    continue
                seen.add(sid)
                out.append({"id": sid, "url": f"https://www.twitch.tv/{login}", "title": str(s.get("title") or ""),
                            "channel": str(s.get("user_name") or login), "viewers": int(s.get("viewer_count") or 0)})

        names = list(dict.fromkeys(str(x).lower() for x in logins if x))[:100]
        if names:
            take(streams([("user_login", n) for n in names] + [("first", 100)]))
        if terms:
            gta = any(t in SYNONYMS for t in terms)
            ids: dict[str, str] = {}
            for q in dict.fromkeys([*terms[:3], *(["grand theft auto"] if gta else [])]):
                r = _http_json("GET", f"{self.api}/search/categories?" + urllib.parse.urlencode({"query": q, "first": 20}), headers)
                for c in r.get("data") or []:
                    name = str(c.get("name", ""))
                    if matches(name, terms) or (gta and re.search(r"grand theft auto|gta", name, re.I)):
                        ids[str(c.get("id"))] = name
            if ids:
                take(streams([("game_id", i) for i in list(ids)[:8]] + [("first", 100)]), fits)
        if terms or anything:
            take(streams([("first", 100)]), (lambda s: True) if anything else fits)         # the biggest streams (Twitch lists them biggest first)
        return out

    def top(self, client_id: str, secret: str, limit: int = 30) -> list[dict]:
        """The biggest live streams on Twitch right now (the official list, biggest first)."""
        headers = {"Client-Id": client_id, "Authorization": "Bearer " + self.token(client_id, secret)}
        rows = _http_json("GET", f"{self.api}/streams?" + urllib.parse.urlencode({"first": max(1, min(100, limit))}), headers).get("data") or []
        return [{"id": str(s.get("id") or s.get("user_login")), "url": f"https://www.twitch.tv/{s.get('user_login')}", "title": str(s.get("title") or ""),
                 "channel": str(s.get("user_name") or s.get("user_login") or ""), "viewers": int(s.get("viewer_count") or 0), "game": str(s.get("game_name") or "")}
                for s in rows if s.get("user_login") and s.get("type", "live") == "live"]


TWITCH_GQL = "https://gql.twitch.tv/gql"
TWITCH_WEB_CLIENT = "kimne78kx3ncx6brgo4mv6wki5h1ko"      # the public id Twitch's own website uses (yt-dlp uses it too): reads public lists, no login, no key
_NOT_A_SHOW = re.compile(r"24\s*/\s*7|24hr|\blofi\b|lo-fi|\bradio\b|\bnews\b|live ?cam|webcam|\bcctv\b|music (to|for)|beats to|relaxing|sleep|study with me|"
                         r"\bslots?\b|casino|gambling|\bbet\b", re.I)


def twitch_top_public(limit: int = 30, post=None) -> list[dict]:
    """The biggest live streams on Twitch right now (any game, any streamer), without a key: the same public list Twitch's own front page shows."""
    query = "query { streams(first: %d) { edges { node { id title viewersCount broadcaster { login displayName } game { displayName } } } } }" % max(1, min(100, limit))
    body = json.dumps({"query": query}).encode()
    headers = {"Client-Id": TWITCH_WEB_CLIENT, "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    try:
        r = (post or (lambda u, h, b: _http_json("POST", u, h, b)))(TWITCH_GQL, headers, body)
    except RadarError:
        raise RadarError("Couldn't get the Twitch list right now. Adding the free Twitch key (Radar settings) makes this reliable.")
    out = []
    for e in ((((r or {}).get("data") or {}).get("streams") or {}).get("edges") or []):
        n = (e or {}).get("node") or {}
        b = n.get("broadcaster") or {}
        login = str(b.get("login") or "")
        if not login:
            continue
        out.append({"id": str(n.get("id") or login), "url": f"https://www.twitch.tv/{login}", "title": str(n.get("title") or ""),
                    "channel": str(b.get("displayName") or login), "viewers": int(n.get("viewersCount") or 0), "game": str((n.get("game") or {}).get("displayName") or "")})
    if not out:
        raise RadarError("Twitch sent an empty list. Adding the free Twitch key (Radar settings) makes this reliable.")
    return out


def send_ntfy(topic: str, title: str, message: str, click: str = "") -> None:
    """A push message to your phone through ntfy.sh (a free service: install its app and subscribe to the same name)."""
    headers = {"Title": title.encode("ascii", "ignore").decode() or "Stream radar", "Priority": "high", "Tags": "movie_camera"}
    if click.startswith("http"):
        headers["Click"] = click
    req = urllib.request.Request(f"{NTFY}/{urllib.parse.quote(topic)}", data=message.encode("utf-8"), method="POST", headers=headers)
    urllib.request.urlopen(req, timeout=10, context=relaxed_context()).read()


# ------------------------------------------------------------------------------------------- the radar

class Radar:
    def __init__(self, store, streams, *, clock=time.time):
        self.store, self.streams, self.clock = store, streams, clock
        self.lock = threading.RLock()
        self.events: list[dict] = []
        self._next_id = 1
        self.found: dict[str, dict] = {}                    # what was live at the last look: key -> item
        self.alerted: set[str] = self._load_alerted()       # streams already announced (never twice, not even after the app is restarted)
        self.status = {"last": 0.0, "youtube": "", "twitch": "", "phone": "", "checking": False}
        self._thread: threading.Thread | None = None
        self._halt = threading.Event()
        self.twitch = Twitch(clock=clock)
        # the parts that touch the network or the disk (tests swap them)
        self.search_youtube = self._search_both
        self.details_youtube = lambda url: yt_details(url, self._ytdlp_extra())
        self.fetch_twitch = lambda cid, secret, terms, logins=(), anything=False: self.twitch.live(cid, secret, terms, logins, anything)
        self.details_twitch = lambda url: yt_details(url, self._net_extra())                    # a Twitch channel through yt-dlp: no key needed
        self.search_streamer = lambda q: yt_search(q, self._ytdlp_extra(), 15, "relevance")   # one search is enough to find a streamer
        self.send_phone = send_ntfy
        self.top_twitch_public = lambda limit: twitch_top_public(limit)
        self.top_twitch_key = lambda cid, secret, limit: self.twitch.top(cid, secret, limit)
        self.top_youtube_search = lambda q, limit: yt_search(q, self._ytdlp_extra(), limit, "views")
        self._top_cache: tuple[float, dict] | None = None
        self.free_bytes = lambda: shutil.disk_usage(self.store.root).free

    def _net_extra(self) -> dict:
        try:
            from .ytauth import network_options
            return network_options(self.store)
        except Exception:  # noqa: BLE001
            return {"compat_opts": ["no-certifi"]}

    def _ytdlp_extra(self) -> dict:
        try:
            from .ytauth import auth_options
            return auth_options(self.store)[0]
        except Exception:  # noqa: BLE001
            return {}

    # -- settings
    @property
    def path(self) -> Path:
        return self.store.root / "radar.json"

    def _load_alerted(self) -> set[str]:
        try:
            return set(json.loads((self.store.root / "radar_seen.json").read_text(encoding="utf-8"))[-400:])
        except (OSError, ValueError, TypeError):
            return set()

    def _save_alerted(self) -> None:
        try:
            (self.store.root / "radar_seen.json").write_text(json.dumps(sorted(self.alerted)[-400:]), encoding="utf-8")
        except OSError:
            pass

    def settings(self) -> dict:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        s = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        if s["every_v"] < 2 and s["every"] > 2:
            s["every"] = 2                            # it used to look every 5 minutes; it is 2 now, once, until you choose again
        if not s["auto_choice"]:
            s["auto_watch"] = False                   # earlier versions started watching by themselves; now only a stream you press Watch it on is recorded, until you switch this on
        return s

    def public_settings(self) -> dict:
        s = self.settings()
        s["twitch_secret_set"] = bool(s.pop("twitch_secret"))
        return s

    def save(self, body: dict) -> dict:
        with self.lock:
            s = clean_settings(body, self.settings())
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        self.resume()
        return self.state()

    # -- the loop
    def resume(self) -> None:
        """Start or stop the background looking, to match the "on" setting."""
        on = self.settings()["on"]
        with self.lock:
            if not on:
                self._halt.set()
            elif self._thread is None or not self._thread.is_alive() or self._halt.is_set():
                halt = threading.Event()                          # each loop has its own stop signal, so an old one can never restart
                self._halt = halt
                self._thread = threading.Thread(target=self._loop, args=(halt,), daemon=True, name="stream-radar")
                self._thread.start()

    def _loop(self, halt: threading.Event) -> None:
        while not halt.is_set():
            try:
                self.check()
            except Exception as e:  # noqa: BLE001 - the radar must never take the app down
                self._event("error", f"The radar had a problem: {str(e)[:160]}")
            if halt.wait(max(2, self.settings()["every"]) * 60):
                break

    def check_async(self) -> None:
        threading.Thread(target=self._safe_check, daemon=True, name="radar-check").start()

    def _safe_check(self) -> None:
        try:
            self.check()
        except Exception as e:  # noqa: BLE001
            self._event("error", f"The radar had a problem: {str(e)[:160]}")

    # -- one look
    def check(self) -> list[dict]:
        """Look now (even when the radar is off: that is the "Look now" button). Returns what is live and big enough."""
        with self.lock:
            if self.status["checking"]:
                return list(self.found.values())
            self.status["checking"] = True
        try:
            s = self.settings()
            words = split_keywords(s["keywords"])
            terms = expand_terms(words)
            streamers = self._streamers(s)
            items: list[dict] = []
            if s["youtube"]:
                got, problem = [], ""
                try:
                    got += self._look_youtube(words, terms) if words else []
                except RadarError as e:
                    problem = str(e)
                try:
                    got += self._look_streamers_youtube(streamers)
                except RadarError as e:
                    problem = problem or str(e)
                self.status["youtube"] = f"{len(got)} live" if got else (f"couldn't look: {problem}" if problem else "none live right now")
                items += got
            else:
                self.status["youtube"] = "off"
            logins = [x["twitch"] for x in streamers if x["twitch"]]
            if s["twitch_id"] and s["twitch_secret"]:
                try:
                    got = [{**i, "platform": "twitch", "key": "tw:" + i["id"]} for i in self.fetch_twitch(s["twitch_id"], s["twitch_secret"], terms, logins, s["anything"])]
                    self.status["twitch"] = f"{len(got)} live" if got else "none live right now"
                    items += got
                except RadarError as e:
                    self.status["twitch"] = f"couldn't look: {e}"
            elif logins:
                got = self._look_twitch_by_name(logins)                      # without a key a streamer is looked up by name, one by one
                self.status["twitch"] = (f"{len(got)} live" if got else "none live right now") + " (by name, no key)"
                items += got
            elif s["anything"]:
                self.status["twitch"] = "add a free Twitch key to look at the biggest streams"
            else:
                self.status["twitch"] = "no key (add a free Twitch key to look there too)"
            items.sort(key=lambda i: -(i["viewers"] or 0))
            for i in items:
                i["big"] = (i["viewers"] or 0) >= s["min_viewers"]
            with self.lock:
                self.found = {i["key"]: i for i in items}
            try:
                self._follow_up(s)
            finally:
                self.status["last"] = self.clock()                  # "looked" means the alerts are in the list too (the page waits for this)
            return items
        finally:
            self.status["checking"] = False

    TOP_QUERIES = ("live", "live stream", "gaming live")        # YouTube has no "most watched now" list, so: very broad searches, sorted by viewers

    def top_live(self, limit: int = 40, fresh: bool = False) -> dict:
        """The most watched live streams right now on Twitch and YouTube, any game, any streamer, no words needed:
        {"items": [{platform, url, title, channel, viewers, game}], "problems": [...], "time"}. Kept for 2 minutes (the lists change slowly)."""
        with self.lock:
            if not fresh and self._top_cache and self.clock() - self._top_cache[0] < 120:
                return self._top_cache[1]
        s = self.settings()
        items, problems = [], []
        try:
            got = (self.top_twitch_key(s["twitch_id"], s["twitch_secret"], 40) if s.get("twitch_id") and s.get("twitch_secret")
                   else self.top_twitch_public(40))
            items += [{**i, "platform": "twitch"} for i in got]
        except RadarError as e:
            problems.append("Twitch: " + str(e))
        yt: dict[str, dict] = {}
        yt_error = None
        for q in self.TOP_QUERIES:
            try:
                for e in self.top_youtube_search(q, 30):
                    if e.get("viewers") and e["id"] not in yt and not _NOT_A_SHOW.search(f"{e.get('title', '')} {e.get('channel', '')}"):
                        yt[e["id"]] = {**e, "platform": "youtube", "game": ""}
            except RadarError as e:
                yt_error = yt_error or e
        if not yt and yt_error:
            problems.append("YouTube: " + str(yt_error))
        items += list(yt.values())
        watching = {w.get("url") for w in self.streams.list() if w.get("status") not in ("stopped", "error")} if self.streams else set()
        items = sorted(items, key=lambda i: -(i.get("viewers") or 0))[:limit]
        for i in items:
            i["watching"] = i["url"] in watching
        out = {"items": items, "problems": problems, "time": self.clock()}
        with self.lock:
            if items:
                self._top_cache = (self.clock(), out)
        return out

    def _search_both(self, q: str) -> list[dict]:
        """One search two ways: the streams with the most viewers first, then the ones YouTube thinks fit best. Either one failing is not a problem."""
        got, failure = [], None
        for limit, sort in ((40, "views"), (25, "relevance")):
            try:
                got += yt_search(q, self._ytdlp_extra(), limit, sort)
            except RadarError as e:
                failure = failure or e
        if not got and failure:
            raise failure
        return got

    def _queries(self, words: list[str]) -> list[str]:
        """What to ask YouTube: your words, and the first one with the words big streams put in their titles (early access, gameplay, launch ...)."""
        queries = list(words[:3])
        for extra in (EXTRA_WORDS if words and words[0] in SYNONYMS else GENERIC_EXTRA_WORDS):
            if words and f"{words[0]} {extra}" not in queries:
                queries.append(f"{words[0]} {extra}")
        return queries

    def _look_youtube(self, words: list[str], terms: list[str]) -> list[dict]:
        from concurrent.futures import ThreadPoolExecutor
        queries = self._queries(words)

        def one(q):
            try:
                return self.search_youtube(q), None
            except RadarError as e:
                return [], e
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(one, queries))
        if all(err for _, err in answers):
            raise answers[0][1]                                  # every search failed: say why
        seen: dict[str, dict] = {}
        for found, _ in answers:
            for e in found:
                if e["id"] not in seen and matches(e["title"], terms):
                    seen[e["id"]] = e
        return self._with_audience(list(seen.values()))

    def _with_audience(self, entries: list[dict]) -> list[dict]:
        """The streams with their audience: a search that gave no count is asked about that one video (a few at most), and one that is not live is dropped."""
        out, lookups = [], 0
        for e in sorted(entries, key=lambda e: -(e["viewers"] or 0)):
            viewers = e["viewers"]
            if viewers is None and lookups < 12:                 # the search gave no audience count: ask about this one video
                lookups += 1
                d = self.details_youtube(e["url"])
                if d is None or not d["live"]:
                    continue
                viewers, e = d["viewers"], {**e, "channel": e["channel"] or d["channel"]}
            if viewers is None:
                continue
            out.append({"key": "yt:" + e["id"], "id": e["id"], "platform": "youtube", "url": e["url"], "title": e["title"], "channel": e["channel"], "viewers": viewers})
        return out

    def _streamers(self, s: dict) -> list[dict]:
        """The streamers you named, understood (a name that cannot be read is skipped)."""
        out = []
        for x in split_streamers(s["streamers"]):
            try:
                out.append(parse_streamer(x))
            except ValueError:
                continue
        return out

    def _look_streamers_youtube(self, streamers: list[dict]) -> list[dict]:
        """The named streamers on YouTube: a channel link is asked directly, a name is searched for and kept when the channel is that streamer."""
        from concurrent.futures import ThreadPoolExecutor
        jobs = [x for x in streamers if x["youtube"] or x["name"]]
        if not jobs:
            return []

        def one(x):
            try:
                if x["youtube"]:
                    d = self.details_youtube(x["youtube"])
                    if not d or not d.get("live") or d.get("viewers") is None:
                        return [], None
                    vid = str(d.get("id") or "")
                    return [{"id": vid, "url": d.get("url") or x["youtube"], "title": d.get("title", ""), "channel": d.get("channel") or x["name"], "viewers": d["viewers"]}] if vid else [], None
                return [e for e in self.search_streamer(x["name"]) if same_channel(x["name"], e["channel"])], None
            except RadarError as e:
                return [], e
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(one, jobs))
        if all(err for _, err in answers):
            raise answers[0][1]
        seen: dict[str, dict] = {}
        for found, _ in answers:
            for e in found:
                seen.setdefault(e["id"], e)
        return self._with_audience(list(seen.values()))

    def _look_twitch_by_name(self, logins: list[str]) -> list[dict]:
        """Twitch channels asked about one by one through yt-dlp (no key needed): the ones live now."""
        from concurrent.futures import ThreadPoolExecutor

        def one(login):
            try:
                d = self.details_twitch(f"https://www.twitch.tv/{login}")
            except Exception:  # noqa: BLE001
                return None
            if not d or not d.get("live"):
                return None
            return {"id": str(d.get("id") or login), "key": "tw:" + str(d.get("id") or login), "platform": "twitch", "url": f"https://www.twitch.tv/{login}", "title": d.get("title", ""),
                    "channel": d.get("channel") or login, "viewers": int(d.get("viewers") or 0)}
        with ThreadPoolExecutor(max_workers=4) as pool:
            return [i for i in pool.map(one, list(dict.fromkeys(logins))[:20]) if i]

    def _follow_up(self, s: dict) -> None:
        self._enforce_limits(s)
        for item in [i for i in self.found.values() if i["big"]]:
            if item["key"] in self.alerted:
                continue
            self.alerted.add(item["key"])
            self._save_alerted()
            text = f"{item['channel'] or 'A streamer'} is live with {item['viewers']:,} watching: {item['title'][:90]}"
            self._event("live", text, item["url"])
            self._phone(s, "Stream is live", text, item["url"])
            if s["auto_watch"]:
                self._auto_watch(item, s)

    def _auto_watch(self, item: dict, s: dict) -> None:
        mine = len(self._radar_watches())
        if mine >= s["max_auto"]:
            self._event("info", f"Not watching {item['channel']}: you already have {mine} radar watch{'es' if mine != 1 else ''} running (the limit is {s['max_auto']}).")
            return
        if self._already_watched(item):
            return
        try:
            if self.free_bytes() < MIN_FREE_BYTES:
                self._event("error", f"Not watching {item['channel']}: less than {MIN_FREE_BYTES // 1024 ** 3} GB is free on the disk.")
                return
            info = getattr(self.streams, "disk_info", None)
            left = info().get("hours_left") if callable(info) else None
            if left is not None and left < 3:
                self._event("error", f"Not watching {item['channel']}: at the speed the recordings are growing now, the disk would be full in about {left:g} hours. "
                                     "Stop a stream, or choose 720p under Recording quality.")
                return
            w = self.streams.start(item["url"], name=item["channel"] or "", sensitivity=s["sensitivity"], autoclip=s["autoclip"], buildup=15,
                                   auto_export=True, lookback=s["lookback"], source="radar")
        except ValueError as e:
            self._event("error", f"Couldn't start watching {item['channel']}: {e}")
            return
        self._event("watching", f"Started watching {item['channel'] or item['url']}. It will record it and make the clips by itself.", item["url"])

    def watch_url(self, url: str, name: str = "") -> dict:
        """Start watching a live stream you found by searching for a streamer (with what you chose for the radar: how sensitive, and how far back to clip)."""
        item = {"id": re.sub(r"^.*[=/]", "", url.rstrip("/")), "url": url}
        if self._already_watched(item):
            raise ValueError("That stream is already being watched.")
        s = self.settings()
        return self.streams.start(url, name=name[:60], sensitivity=s["sensitivity"], autoclip=s["autoclip"], buildup=15, auto_export=True, lookback=s["lookback"])

    def watch_now(self, key: str) -> dict:
        """The "Watch it" button: start watching one found stream, big enough or not."""
        item = self.found.get(key)
        if item is None:
            raise KeyError(key)
        if self._already_watched(item):
            raise ValueError("That stream is already being watched.")
        w = self.streams.start(item["url"], name=item["channel"] or "", sensitivity=self.settings()["sensitivity"], autoclip=self.settings()["autoclip"],
                               buildup=15, auto_export=True, lookback=self.settings()["lookback"])      # by hand: not counted in the limit and never stopped by the clock
        return w

    def _already_watched(self, item: dict) -> bool:
        return any(item["id"] and item["id"] in str(w.get("url", "")) or w.get("url") == item["url"] for w in self.streams.list()
                   if w.get("status") in ACTIVE)

    def _radar_watches(self) -> list[dict]:
        """The watches the radar started itself and that are still running (they remember where they came from, even after a restart)."""
        return [w for w in self.streams.list() if w.get("source") == "radar" and w.get("status") in ACTIVE]

    def _enforce_limits(self, s: dict) -> None:
        if s["max_hours"] <= 0:                                  # Never: a watch stops only when you stop it
            return
        for w in self._radar_watches():
            if self.clock() - float(w.get("started") or self.clock()) > s["max_hours"] * 3600:
                try:
                    self.streams.stop(w["id"])
                except (KeyError, ValueError):
                    pass
                self._event("info", f"Stopped watching {w.get('name') or 'a stream'} after {s['max_hours']} hours, as you asked. The clips so far are kept.")

    # -- telling you
    def _event(self, kind: str, text: str, url: str = "") -> None:
        with self.lock:
            self.events.append({"id": self._next_id, "kind": kind, "text": text, "url": url, "time": self.clock()})
            self._next_id += 1
            self.events = self.events[-MAX_EVENTS:]

    alert_async = True                  # tests switch this off to see the message at once

    def alert(self, kind: str, title: str, text: str, url: str = "") -> None:
        """A message to your phone about something the watches did: kind "clip" (a clip was made) or "problem" (a recording needs you).
        Nothing is sent without a phone name (ntfy), or when that kind of alert is switched off. Never blocks the watch that asked."""
        s = self.settings()
        if not s["ntfy"] or (kind == "clip" and not s["alert_clips"]) or (kind == "problem" and not s["alert_problems"]):
            return
        if self.alert_async:
            threading.Thread(target=self._phone, args=(s, title, text, url), daemon=True, name="phone-alert").start()
        else:
            self._phone(s, title, text, url)

    def _phone(self, s: dict, title: str, text: str, url: str) -> None:
        if not s["ntfy"]:
            return
        try:
            self.send_phone(s["ntfy"], title, text, url)
            self.status["phone"] = ""
        except Exception as e:  # noqa: BLE001
            self.status["phone"] = f"couldn't send to your phone: {str(getattr(e, 'reason', e))[:100]}"

    def events_since(self, last: int) -> dict:
        with self.lock:
            return {"events": [e for e in self.events if e["id"] > last], "last": self._next_id - 1}

    def state(self) -> dict:
        s = self.settings()
        with self.lock:
            live = [{**i, "watching": self._already_watched(i)} for i in self.found.values()]
            return {"settings": self.public_settings(), "status": dict(self.status), "live": live, "events": self.events[-12:][::-1],
                    "last": self._next_id - 1, "running": bool(self._thread and self._thread.is_alive() and s["on"])}
