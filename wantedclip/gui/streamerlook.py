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
    return [_entry(e) for e in (info.get("entries") or []) if e and (e.get("id") or e.get("url"))][:limit]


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
        self.list_twitch = lambda login: yt_list(f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time", {})
        self.details = lambda url: yt_details(url, {})                    # a Twitch channel or one of its past streams

    def _extra(self) -> dict:
        try:
            from .ytauth import auth_options
            return auth_options(self.store)[0]
        except Exception:  # noqa: BLE001
            return {}

    # ---------------------------------------------------------------------------------------- Twitch
    def _twitch(self, login: str) -> tuple[dict | None, list[dict]]:
        url = f"https://www.twitch.tv/{login}"
        now = self.clock()
        live = self.details(url)
        try:
            vods = self.list_twitch(login)
        except Exception:  # noqa: BLE001 - a channel that does not exist, or a page that would not open
            vods = []
        if not vods and not (live and live.get("live")) and not (live and live.get("channel")):
            return None, []
        items = []
        if live and live.get("live"):
            items.append({"platform": "twitch", "kind": "live", "title": live.get("title", ""), "url": url, "ts": now, "seconds": None, "views": live.get("viewers"),
                          "channel": live.get("channel") or login})

        def full(v):                                          # the list may give no date or length: ask about that one past stream
            if v["ts"] and v["seconds"]:
                return v
            d = self.details(v["url"]) or {}
            return {**v, "ts": v["ts"] or d.get("timestamp"), "seconds": v["seconds"] or d.get("duration"), "views": v["views"] if v["views"] is not None else d.get("viewers")}
        with ThreadPoolExecutor(max_workers=4) as pool:
            vods = list(pool.map(full, vods[:6]))
        for v in vods:
            if live and live.get("live") and v["ts"] and v["seconds"] and v["ts"] + v["seconds"] > now - ONGOING:
                continue                                      # that is the stream going on right now, already listed as live
            items.append({"platform": "twitch", "kind": "stream", "title": v["title"], "url": v["url"], "ts": v["ts"], "seconds": v["seconds"], "views": v["views"],
                          "channel": (live or {}).get("channel") or login})
        channel = {"platform": "twitch", "name": (live or {}).get("channel") or login, "url": url, "live": bool(live and live.get("live")), "viewers": (live or {}).get("viewers")}
        return channel, items

    # ---------------------------------------------------------------------------------------- YouTube
    def _youtube(self, name: str, direct: str) -> tuple[dict | None, list[dict]]:
        base, title = (direct[:-len("/live")] if direct.endswith("/live") else direct), ""
        if not base:
            found = self.find_channels(name)
            flat = lambda t: re.sub(r"[\W_]+", "", str(t).lower())                        # a channel called exactly that beats one that only has it in its name ("Kai Cenat Clips")
            picked = next((c for c in found if flat(c["title"]) == flat(name)), None) or next((c for c in found if same_channel(name, c["title"])), None)
            if picked is None:
                return None, []
            base, title = picked["url"], picked["title"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            got = list(pool.map(lambda tab: self._safe(self.list_youtube, f"{base}/{tab}"), ("streams", "videos")))
        if got[0] is None and got[1] is None:
            return None, []
        seen: set[str] = set()
        items = []
        for tab, rows in zip(("streams", "videos"), got):
            for v in rows or []:
                if not v["id"] or v["id"] in seen or v["status"] == "is_upcoming":
                    continue
                seen.add(v["id"])
                live = v["status"] == "is_live"
                url = v["url"] if v["url"].startswith("http") else f"https://www.youtube.com/watch?v={v['id']}"
                items.append({"platform": "youtube", "kind": "live" if live else ("stream" if tab == "streams" or v["status"] == "was_live" else "video"), "title": v["title"],
                              "url": url, "ts": self.clock() if live else v["ts"], "seconds": None if live else v["seconds"], "views": v["views"], "channel": v["channel"] or title})
        name_of = title or next((i["channel"] for i in items if i["channel"]), "") or re.sub(r"^.*/(@?[^/]+)$", r"\1", base)
        for i in items:
            i["channel"] = i["channel"] or name_of
        return {"platform": "youtube", "name": name_of, "url": base, "live": any(i["kind"] == "live" for i in items),
                "viewers": next((i["views"] for i in items if i["kind"] == "live"), None)}, items

    @staticmethod
    def _safe(fn, *args):
        try:
            return fn(*args)
        except Exception:  # noqa: BLE001 - one list that will not open does not stop the other
            return None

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
        channels, items, notes = [], [], []
        for label, f in futures:
            try:
                channel, rows = f.result()
            except Exception as e:  # noqa: BLE001 - say that this side could not be looked at, and show the other
                notes.append(f"Couldn't look on {label}: {str(e)[:120]}")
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
        return {"query": str(query).strip()[:120], "channels": channels, "items": items, "notes": notes, "newest": newest, "now": now, "recent_days": RECENT_DAYS}
