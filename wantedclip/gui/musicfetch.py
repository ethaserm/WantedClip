"""Songs from YouTube: look one up by name or by link, and take just its sound into the music library.

The app does the downloading on your own computer (yt-dlp, the same tool as the Downloader), so no song is ever part of the app or of a zip.
Only add music you are allowed to use."""
from __future__ import annotations

import re
from pathlib import Path

from .ytauth import auth_options, download_message, is_forbidden, plain_error, retry_other_clients

MAX_SECONDS = 20 * 60                     # a song, not a whole live stream or a film
LINK = re.compile(r"^https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", re.I)


class MusicFetchError(Exception):
    """Something to tell the user in plain words."""


def is_link(text: str) -> bool:
    return bool(LINK.match(str(text or "").strip()))


def _options(store, extra: dict | None = None) -> tuple[dict, str]:
    base, used = auth_options(store)
    return {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, **base, **(extra or {})}, used


def _item(entry: dict) -> dict:
    vid = str(entry.get("id") or "")
    seconds = entry.get("duration")
    return {"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": str(entry.get("title") or vid),
            "channel": str(entry.get("channel") or entry.get("uploader") or ""), "seconds": int(seconds) if isinstance(seconds, (int, float)) else None}


def search(store, query: str, limit: int = 8, ydl_class=None) -> list[dict]:
    """What YouTube finds for some words (or what a pasted link is): [{id, url, title, channel, seconds}]."""
    query = str(query or "").strip()[:200]
    if not query:
        raise MusicFetchError("Type a song name, or paste a YouTube link.")
    if ydl_class is None:
        import yt_dlp
        ydl_class = yt_dlp.YoutubeDL
    link = is_link(query)
    opts, used = _options(store, {"skip_download": True, **({} if link else {"extract_flat": True})})
    try:
        with ydl_class(opts) as y:
            info = y.extract_info(query if link else f"ytsearch{int(limit)}:{query}", download=False) or {}
    except Exception as e:  # noqa: BLE001 - yt-dlp's own errors are in colours and codes
        raise MusicFetchError(download_message(str(e), used)) from e
    entries = [info] if link else [e for e in (info.get("entries") or []) if e]
    return [_item(e) for e in entries if e.get("id")][:limit]


def fetch_audio(store, url: str, folder: Path, ydl_class=None, say=lambda msg: None, max_seconds: int = MAX_SECONDS) -> tuple[Path, str]:
    """Download the sound of one YouTube video into `folder` as an mp3: (the file, the video's title)."""
    if not is_link(url):
        raise MusicFetchError("That is not a YouTube link.")
    if ydl_class is None:
        import yt_dlp
        ydl_class = yt_dlp.YoutubeDL
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    opts, used = _options(store, {"format": "bestaudio/best", "outtmpl": str(folder / "%(id)s.%(ext)s"), "restrictfilenames": True,
                                  "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]})
    try:
        with ydl_class({**opts, "skip_download": True}) as y:
            info = y.extract_info(url, download=False) or {}
        seconds = info.get("duration")
        if info.get("is_live") or (isinstance(seconds, (int, float)) and seconds > max_seconds):
            what = "a song" if max_seconds >= 300 else "a sound effect"
            raise MusicFetchError(f"That video is too long for {what} ({int(seconds or 0) // 60} min {int(seconds or 0) % 60} s). Pick a shorter one.")

        def go(more=None):
            with ydl_class({**opts, **(more or {})}) as y:
                return y.extract_info(url, download=True) or info
        try:
            got = go()
        except Exception as e:  # noqa: BLE001
            if not is_forbidden(str(e)):
                raise
            got = retry_other_clients(url, e, go, say=say, clean=lambda: [f.unlink(missing_ok=True) for f in folder.glob("*")])
    except MusicFetchError:
        raise
    except Exception as e:  # noqa: BLE001
        raise MusicFetchError(download_message(str(e), used)) from e
    files = sorted((f for f in folder.glob("*.mp3")), key=lambda f: f.stat().st_size, reverse=True)
    if not files:
        raise MusicFetchError("YouTube gave the video, but no sound file came out of it. Try another video.")
    return files[0], plain_error(str(got.get("title") or info.get("title") or files[0].stem))[:120]
