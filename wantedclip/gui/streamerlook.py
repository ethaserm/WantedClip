"""Look a streamer up: type a name (or paste a channel link) and the app goes to the streamer's Twitch and YouTube channels and says whether they are live
now, whether they streamed lately and whether they posted a video lately, so a recent stream or video can be clipped.

No keys are needed: it asks yt-dlp (the same helper that downloads), which reads the public pages of the channels. The parts that touch the network are
attributes of StreamerLook, so tests can swap them for fakes."""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .. import streamclip as sc
from .radar import parse_streamer, same_channel, yt_details

RECENT_DAYS = 3                  # "recent": a stream or a video from the last three days
PER_SOURCE = 8                   # how many of the newest each list is asked for
MAX_ITEMS = 14
ONGOING = 300                    # a recording that ended less than this many seconds ago is the stream that is still going on, not a past one
CHANNEL_SEARCH = "EgIQAg%3D%3D"  # YouTube's "Channel" filter for its search


class StreamerError(Exception):
    """A problem looking at one site, already in plain words."""


OFFLINE = re.compile(r"not currently live|is offline", re.I)                                   # a Twitch channel that exists but is not streaming now
MISSING = re.compile(r"does not exist|doesn't exist|http error 404|not found|no such", re.I)    # there is no such channel
NO_TAB = re.compile(r"does not have a (streams|videos|live) tab|no (streams|videos) tab", re.I)  # a channel that never streamed has no list of streams
FORBIDDEN = re.compile(r"http error 403|403:? forbidden|not a bot|sign in to confirm", re.I)


def friendly(raw, site: str) -> str:
    """What went wrong with a site, in plain words (yt-dlp's colour codes and "please report this issue" sentence are left out)."""
    from .ytauth import CERTIFICATE, CERTIFICATE_MESSAGE, NETWORK, plain_error
    text = plain_error(raw)
    if CERTIFICATE.search(text):
        return CERTIFICATE_MESSAGE.replace("YouTube's", f"{site}'s")
    if NETWORK.search(text):
        return f"Couldn't reach {site} from this computer. Check the internet connection (a school or work network, a VPN or a firewall can block it), then try again."
    if FORBIDDEN.search(text):
        return (f"{site} refused to answer this computer (error 403). Usually an update of the downloader fixes it (the \"Update downloader\" button at the bottom of this page, then close the app "
                "and start it again). If not, choose the browser you are signed in to YouTube with (Settings, YouTube login), or try your phone's hotspot.")
    return text[:200] or f"{site} did not answer."


def _opts(extra: dict | None, limit: int, flat: bool = True) -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 20, "logger": sc._QuietLog(), "ignore_no_formats_error": True, **(extra or {})}
    if flat:
        opts.update(extract_flat="in_playlist", playlistend=limit)
    tabs = dict((extra or {}).get("extractor_args") or {})
    tabs["youtubetab"] = {**tabs.get("youtubetab", {}), "approximate_date": [""]}              # a date, even if only "3 days ago", for each entry of a channel's list
    opts["extractor_args"] = tabs
    return opts


def _stamp(e: dict) -> float | None:
    """When an entry was made, in seconds since 1970, from whichever of the fields the page gave."""
    for key in ("release_timestamp", "timestamp"):
        v = e.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            return float(v)
    d = str(e.get("upload_date") or "")
    if re.fullmatch(r"\d{8}", d):
        try:
            return time.mktime(time.strptime(d, "%Y%m%d")) + 12 * 3600                           # the middle of that day
        except (ValueError, OverflowError):
            return None
    return None


def _entry(e: dict) -> dict:
    count, length = e.get("view_count"), e.get("duration")
    return {"id": str(e.get("id") or ""), "url": str(e.get("url") or e.get("webpage_url") or ""), "title": str(e.get("title") or ""), "ts": _stamp(e),
            "seconds": float(length) if isinstance(length, (int, float)) and not isinstance(length, bool) and length > 0 else None,
            "views": int(count) if isinstance(count, (int, float)) and not isinstance(count, bool) else None, "status": str(e.get("live_status") or ""),
            "channel": str(e.get("channel") or e.get("uploader") or "")}


def yt_list(url: str, extra: dict | None, limit: int = PER_SOURCE) -> list[dict]:
    """The newest entries of a channel's list (yt-dlp, no download): [{id, url, title, ts or None, seconds or None, views or None, status, channel}]."""
    import yt_dlp
    with yt_dlp.YoutubeDL(_opts(extra, limit)) as y:
        info = y.extract_info(url, download=False) or {}
    page = str(info.get("channel") or info.get("uploader") or re.sub(r"\s+-\s+(Videos|Live|Streams|Shorts)$", "", str(info.get("title") or ""))).strip()
    rows = [_entry(e) for e in (info.get("entries") or []) if e and (e.get("id") or e.get("url"))][:limit]
    for r in rows:
        r["channel"] = r["channel"] or page                                                    # the list's own name for the channel, when a row has none
    return rows


def yt_find_channels(name: str, extra: dict | None) -> list[dict]:
    """YouTube's search for channels called like this: [{url, title}]."""
    import urllib.parse
    url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": name, "sp": urllib.parse.unquote(CHANNEL_SEARCH)})
    import yt_dlp
    with yt_dlp.YoutubeDL(_opts(extra, 6)) as y:
        info = y.extract_info(url, download=False) or {}
    out = []
    for e in info.get("entries") or []:
        link = str((e or {}).get("url") or (e or {}).get("channel_url") or "")
        title = str((e or {}).get("channel") or (e or {}).get("title") or (e or {}).get("uploader") or "")
        if re.match(r"https?://(www\.)?youtube\.com/(@|channel/|c/|user/)", link) and title:
            out.append({"url": link.rstrip("/"), "title": title})
    return out


class StreamerLook:
    def __init__(self, store, *, clock=time.time):
        self.store, self.clock = store, clock
        # the parts that touch the network (tests swap them)
        self.find_channels = lambda name: yt_find_channels(name, self._extra())
        self.list_youtube = lambda url: yt_list(url, self._extra())
        self.list_twitch = lambda login: yt_list(f"https://www.twitch.tv/{login}/videos?filter=all&sort=time", self._net_extra())      # ("archives" gives no entries in yt-dlp)
        self.details = lambda url, strict=False: yt_details(url, self._net_extra(), strict)         # a Twitch channel or one of its past streams

    def _extra(self) -> dict:
        try:
            from .ytauth import auth_options
            return auth_options(self.store)[0]
        except Exception:  # noqa: BLE001
            return {}

    def _net_extra(self) -> dict:
        try:
            from .ytauth import network_options
            return network_options(self.store)
        except Exception:  # noqa: BLE001
            return {"compat_opts": ["no-certifi"]}

    # ---------------------------------------------------------------------------------------- Twitch
    def _twitch(self, login: str) -> tuple[dict | None, list[dict]]:
        url = f"https://www.twitch.tv/{login}"
        now = self.clock()
        exists, problem, live, vods = None, None, None, []
        try:
            live = self.details(url, strict=True)
        except Exception as e:  # noqa: BLE001
            text = str(e)
            if OFFLINE.search(text):
                exists = True                                 # there, but not streaming now
            elif MISSING.search(text):
                exists = False
            else:
                problem = e
        try:
            vods = self.list_twitch(login)
        except Exception as e:  # noqa: BLE001
            if not MISSING.search(str(e)) and not NO_TAB.search(str(e)):
                problem = problem or e
        if live or vods:
            exists = True
        if not exists and not vods:
            if problem is not None:
                raise StreamerError(friendly(problem, "Twitch"))
            return None, []
        items = []
        if live and live.get("live"):
            items.append({"platform": "twitch", "kind": "live", "title": live.get("title", ""), "url": url, "ts": now, "seconds": None, "views": live.get("viewers"),
                          "channel": live.get("channel") or login})

        def full(v):                                          # the list may give no date or length: ask about that one past stream
            if v["ts"] and v["seconds"]:
                return v
            try:
                d = self.details(v["url"]) or {}
            except Exception:  # noqa: BLE001
                d = {}
            return {**v, "ts": v["ts"] or d.get("timestamp"), "seconds": v["seconds"] or d.get("duration"), "views": v["views"] if v["views"] is not None else d.get("viewers")}
        with ThreadPoolExecutor(max_workers=4) as pool:
            vods = list(pool.map(full, vods[:6]))
        for v in vods:
            if live and live.get("live") and v["ts"] and v["seconds"] and v["ts"] + v["seconds"] > now - ONGOING:
                continue                                      # that is the stream going on right now, already listed as live
            items.append({"platform": "twitch", "kind": "stream", "title": v["title"], "url": v["url"], "ts": v["ts"], "seconds": v["seconds"], "views": v["views"],
                          "channel": (live or {}).get("channel") or v["channel"] or login})
        name = (live or {}).get("channel") or next((v["channel"] for v in vods if v["channel"]), "") or login
        channel = {"platform": "twitch", "name": name, "url": url, "live": bool(live and live.get("live")), "viewers": (live or {}).get("viewers")}
        return channel, items

    # ---------------------------------------------------------------------------------------- YouTube
    def _tab(self, url: str):
        """(rows, None), or (None, the error). A channel that never streamed has no list of streams: that is an empty list, not a problem."""
        try:
            return self.list_youtube(url), None
        except Exception as e:  # noqa: BLE001
            return ([], None) if NO_TAB.search(str(e)) else (None, e)

    def _channel(self, base: str, check_name: str, title: str = ""):
        """The streams and videos of one YouTube channel: (channel, items), (None, []) when there is no such channel (or, with check_name, it is another one's),
        or a StreamerError when YouTube would not answer."""
        with ThreadPoolExecutor(max_workers=2) as pool:
            got = list(pool.map(lambda tab: self._tab(f"{base}/{tab}"), ("streams", "videos")))
        errors = [e for rows, e in got if e is not None]
        if all(rows is None for rows, _ in got):
            if all(MISSING.search(str(e)) for e in errors):
                return None, []
            raise StreamerError(friendly(next(e for e in errors if not MISSING.search(str(e))), "YouTube"))
        names = [v["channel"] for rows, _ in got for v in rows or [] if v["channel"]]
        if check_name and not any(same_channel(check_name, n) for n in names):
            return None, []                                   # an address that is somebody else's (or nothing on it that says whose it is): not taken on a guess
        seen: set[str] = set()
        items = []
        for tab, (rows, _) in zip(("streams", "videos"), got):
            for v in rows or []:
                if not v["id"] or v["id"] in seen or v["status"] == "is_upcoming":
                    continue
                seen.add(v["id"])
                live = v["status"] == "is_live"
                url = v["url"] if v["url"].startswith("http") else f"https://www.youtube.com/watch?v={v['id']}"
                items.append({"platform": "youtube", "kind": "live" if live else ("stream" if tab == "streams" or v["status"] == "was_live" else "video"), "title": v["title"],
                              "url": url, "ts": self.clock() if live else v["ts"], "seconds": None if live else v["seconds"], "views": v["views"], "channel": v["channel"] or title})
        name_of = title or (names[0] if names else "") or re.sub(r"^.*/(@?[^/]+)$", r"\1", base)
        for i in items:
            i["channel"] = i["channel"] or name_of
        return {"platform": "youtube", "name": name_of, "url": base, "live": any(i["kind"] == "live" for i in items),
                "viewers": next((i["views"] for i in items if i["kind"] == "live"), None)}, items

    def _youtube(self, name: str, direct: str) -> tuple[dict | None, list[dict]]:
        if direct:                                            # a channel link or an @name: no guessing
            return self._channel(direct[:-len("/live")] if direct.endswith("/live") else direct, "")
        guess_error = None
        flat = re.sub(r"[\W_]+", "", name.lower())
        if len(flat) >= 3:                                    # most streamers' address is their name: try it first (no search needed), and check that it is really them
            try:
                got = self._channel(f"https://www.youtube.com/@{flat}", name)
                if got[0] is not None:
                    return got
            except StreamerError as e:
                guess_error = e
        try:
            found = self.find_channels(name)
        except Exception as e:  # noqa: BLE001
            raise StreamerError(friendly(e, "YouTube")) from e
        exact = next((c for c in found if re.sub(r"[\W_]+", "", c["title"].lower()) == flat), None)  # a channel called exactly that beats one that only has it in its name ("Kai Cenat Clips")
        picked = exact or next((c for c in found if same_channel(name, c["title"])), None)
        if picked is None:
            if guess_error is not None:
                raise guess_error                             # it could not be checked, so it is not "no such channel"
            return None, []
        return self._channel(picked["url"], "", picked["title"])

    # ---------------------------------------------------------------------------------------- the answer
    def look(self, query: str) -> dict:
        """Raises ValueError, in plain words, for something that is not a streamer's name or channel link."""
        q = parse_streamer(query)
        now = self.clock()
        link = re.match(r"(https?://|www\.|(m\.)?(twitch\.tv|youtube\.com|youtu\.be)/)", str(query).strip(), re.I) is not None
        jobs = []
        if q["twitch"]:                                                    # a name or an @name: both sites; a link: only the site it is a link to
            jobs.append(("Twitch", lambda: self._twitch(q["twitch"])))
        if q["youtube"] or (q["name"] and not link):
            jobs.append(("YouTube", lambda: self._youtube(q["name"], q["youtube"])))
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [(label, pool.submit(job)) for label, job in jobs]
        channels, items, notes, problems = [], [], [], 0
        for label, f in futures:
            try:
                channel, rows = f.result()
            except StreamerError as e:
                notes.append(f"{label}: {e}")
                problems += 1
                continue
            except Exception as e:  # noqa: BLE001 - say that this side could not be looked at, and show the other
                notes.append(f"{label}: {friendly(e, label)}")
                problems += 1
                continue
            if channel is None:
                notes.append(f"No {label} channel found for \"{q['name'] or query}\".")
                continue
            channels.append(channel)
            items += rows
        for i in items:
            i["recent"] = i["kind"] == "live" or bool(i["ts"] and now - i["ts"] <= RECENT_DAYS * 86400)
        items.sort(key=lambda i: (i["kind"] != "live", -(i["ts"] or 0)))
        items = items[:MAX_ITEMS]
        newest = max((i["ts"] for i in items if i["ts"] and i["kind"] != "live"), default=None)
        return {"query": str(query).strip()[:120], "channels": channels, "items": items, "notes": notes, "problems": problems, "newest": newest, "now": now, "recent_days": RECENT_DAYS}
