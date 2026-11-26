"""The video editor's documents: what an edit is, kept as a small JSON file.

An edit is a list of media (the video files that were added) and a main track: a row of pieces, each piece being a part (in..out, in seconds)
of one medium. The pieces play one after another, like the main track of a phone editor, so there are never gaps. Everything that comes from the
browser goes through clean_doc() first: only pieces of media that really exist, only times that fit inside them, only values in range.
The browser can never name a file: media are added by the server (from a clip of the app, a download, or a file chosen on this computer).
"""
from __future__ import annotations

import re
import secrets
import time

from .presets import FORMATS, RESOLUTIONS

MAX_CLIPS = 120                       # pieces on the main track
MIN_LEN = 0.1                         # shortest piece, seconds
FITS = ("blur", "fill", "black")      # a video that is not the shape of the canvas: blurred sides, cut to fill, or black bars
FIT_HELP = {"blur": "The whole picture on a blurred copy of itself", "fill": "Cut the picture to fill the screen", "black": "The whole picture with black bars"}
ID_RE = re.compile(r"[0-9a-f]{8}")
MEDIA_RE = re.compile(r"m[0-9a-f]{6}")
PIECE_RE = re.compile(r"c[0-9a-f]{6}")


def new_id() -> str:
    return secrets.token_hex(4)


def _name(text, default: str = "New video") -> str:
    out = re.sub(r"[<>\\/:*?\"|]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:60]
    return out or default


def new_doc(name: str = "New video", eid: str | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    return {"v": 1, "id": eid or new_id(), "name": _name(name), "created": now, "updated": now,
            "format": "vertical", "res": "1080", "fit": "blur", "media": {}, "main": []}


def new_media_id(doc: dict) -> str:
    while True:
        mid = "m" + secrets.token_hex(3)
        if mid not in doc["media"]:
            return mid


def media_entry(mid: str, name: str, path: str, *, owned: bool, duration: float, width: int, height: int, fps: float, audio: bool, play: str = "", proxy: str = "") -> dict:
    """What the doc keeps about one added video. path is on this computer (never sent to the browser); play is a browser-friendly copy made for the preview."""
    return {"id": mid, "name": _name(name, "video")[:80], "path": str(path), "owned": bool(owned), "duration": round(max(0.0, float(duration)), 3),
            "w": int(width), "h": int(height), "fps": round(float(fps), 3) if 1 <= float(fps) <= 240 else 30.0, "audio": bool(audio), "play": play, "proxy": proxy}


def piece_for(doc: dict, mid: str, start: float = 0.0, end: float | None = None) -> dict | None:
    """A new piece of the main track that plays (part of) a medium."""
    m = doc["media"].get(mid)
    if not m or m["duration"] <= 0:
        return None
    a = max(0.0, min(float(start), m["duration"] - MIN_LEN))
    b = m["duration"] if end is None else max(a + MIN_LEN, min(float(end), m["duration"]))
    return {"id": "c" + secrets.token_hex(3), "media": mid, "in": round(a, 3), "out": round(b, 3), "volume": 1.0}


def _num(v, lo: float, hi: float, default: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return default
    return max(lo, min(hi, float(v)))


def clean_main(raw, media: dict) -> list[dict]:
    """The pieces of the main track from the browser: only real media, times inside the medium, a volume from 0 to 200%."""
    out: list[dict] = []
    seen: set = set()
    for p in (raw if isinstance(raw, list) else [])[:MAX_CLIPS]:
        if not isinstance(p, dict):
            continue
        m = media.get(p.get("media")) if isinstance(p.get("media"), str) else None
        if not m or m["duration"] < MIN_LEN:
            continue
        a = _num(p.get("in"), 0.0, m["duration"] - MIN_LEN, 0.0)
        b = _num(p.get("out"), a + MIN_LEN, m["duration"], m["duration"])
        pid = p["id"] if isinstance(p.get("id"), str) and PIECE_RE.fullmatch(p["id"]) and p["id"] not in seen else "c" + secrets.token_hex(3)
        seen.add(pid)
        out.append({"id": pid, "media": m["id"], "in": round(a, 3), "out": round(b, 3), "volume": round(_num(p.get("volume"), 0.0, 2.0, 1.0), 2)})
    return out


def clean_doc(raw, old: dict, now: float | None = None) -> dict:
    """The saved doc with the browser's changes on top. Media, ids and dates always stay as they were."""
    raw = raw if isinstance(raw, dict) else {}
    doc = {**old}
    if "name" in raw:
        doc["name"] = _name(raw["name"])
    if raw.get("format") in FORMATS:
        doc["format"] = raw["format"]
    if str(raw.get("res")) in RESOLUTIONS:
        doc["res"] = str(raw["res"])
    if raw.get("fit") in FITS:
        doc["fit"] = raw["fit"]
    if "main" in raw:
        doc["main"] = clean_main(raw["main"], old["media"])
    doc["updated"] = time.time() if now is None else now
    return doc


def piece_seconds(p: dict) -> float:
    return max(0.0, float(p["out"]) - float(p["in"]))


def duration(doc: dict) -> float:
    return round(sum(piece_seconds(p) for p in doc.get("main", [])), 3)


def public_media(m: dict) -> dict:
    """A medium as the browser sees it: no file path on this computer."""
    return {k: m[k] for k in ("id", "name", "owned", "duration", "w", "h", "fps", "audio", "proxy", "strip") if k in m}


def public_doc(doc: dict) -> dict:
    return {"id": doc["id"], "name": doc["name"], "created": doc["created"], "updated": doc["updated"], "format": doc["format"], "res": doc["res"], "fit": doc["fit"],
            "media": {k: public_media(m) for k, m in doc["media"].items()}, "main": doc["main"], "duration": duration(doc)}


def summary(doc: dict) -> dict:
    first = next(iter(doc["main"]), None)
    thumb = {"media": first["media"], "t": first["in"], "strip": (doc["media"].get(first["media"]) or {}).get("strip")} if first else None
    return {"id": doc["id"], "name": doc["name"], "updated": doc["updated"], "duration": duration(doc), "pieces": len(doc["main"]), "format": doc["format"], "thumb": thumb}
