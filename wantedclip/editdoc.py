"""The video editor's documents: what an edit is, kept as a small JSON file.

An edit is a list of media (the video files and pictures that were added) and a main track: a row of pieces, each piece being a part (in..out, in
seconds) of one video. The pieces play one after another, like the main track of a phone editor, so there are never gaps. On top of the main track
sit overlays: your own text, and pictures (a sticker is a picture), each shown for a while (start..end, in seconds of the finished video) at a
place, with a size, a turn and a way of arriving. Sounds (music, sound effects, a voice-over) sit on audio rows: each plays a part (in..out) of
one sound file from a start time, with a volume and fades. Everything that comes from the
browser goes through clean_doc() first: only pieces of media that really exist, only times that fit inside them, only values in range.
The browser can never name a file: media are added by the server (from a clip of the app, a download, or a file chosen on this computer).
"""
from __future__ import annotations

import re
import secrets
import time

from .captions import CAPTION_FONTS
from .presets import FORMATS, RESOLUTIONS

MAX_CLIPS = 120                       # pieces on the main track
MIN_LEN = 0.1                         # shortest piece, seconds
FITS = ("blur", "fill", "black")      # a video that is not the shape of the canvas: blurred sides, cut to fill, or black bars
FIT_HELP = {"blur": "The whole picture on a blurred copy of itself", "fill": "Cut the picture to fill the screen", "black": "The whole picture with black bars"}
ID_RE = re.compile(r"[0-9a-f]{8}")
MEDIA_RE = re.compile(r"m[0-9a-f]{6}")
PIECE_RE = re.compile(r"c[0-9a-f]{6}")
OVERLAY_RE = re.compile(r"o[0-9a-f]{6}")
AUDIO_RE = re.compile(r"a[0-9a-f]{6}")
AUDIO_KINDS = ("music", "sfx", "voice")
MAX_AUDIO = 60
FADE_MAX = 10.0                                    # longest fade in or out, seconds
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}")
MAX_OVERLAYS = 80
MAX_TEXT = 200
ANIMS = ("none", "fade", "pop", "slide")           # how an overlay arrives
FILTERS = ("none", "vivid", "punchy", "cinematic", "warm", "cool", "vintage", "bw")      # colour looks of a clip: the same names as the app's own looks
TRANSITIONS = ("none", "fade", "flash", "zoom", "slide")                                  # how a clip starts when it follows another one
SPEED = (0.25, 4.0)
TEXT_SIZE = (2, 30)                                # text height, % of the video's height
IMAGE_SIZE = (3, 100)                              # picture width, % of the video's width


PIECE_DEFAULTS = {"speed": 1.0, "filter": "none", "bright": 0.0, "contrast": 1.0, "sat": 1.0, "trans": "none", "trans_len": 0.6}


def new_id() -> str:
    return secrets.token_hex(4)


def _name(text, default: str = "New video") -> str:
    out = re.sub(r"[<>\\/:*?\"|]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:60]
    return out or default


def new_doc(name: str = "New video", eid: str | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    return {"v": 1, "id": eid or new_id(), "name": _name(name), "created": now, "updated": now,
            "format": "vertical", "res": "1080", "fit": "blur", "media": {}, "main": [], "overlays": [], "audio": []}


def new_media_id(doc: dict) -> str:
    while True:
        mid = "m" + secrets.token_hex(3)
        if mid not in doc["media"]:
            return mid


def media_entry(mid: str, name: str, path: str, *, owned: bool, duration: float, width: int, height: int, fps: float, audio: bool, play: str = "", proxy: str = "",
                kind: str = "video") -> dict:
    """What the doc keeps about one added video or picture. path is on this computer (never sent to the browser); play is a browser-friendly copy made for the preview."""
    return {"id": mid, "name": _name(name, "video")[:80], "kind": kind if kind in ("image", "audio") else "video", "path": str(path), "owned": bool(owned),
            "duration": round(max(0.0, float(duration)), 3), "w": int(width), "h": int(height), "fps": round(float(fps), 3) if 1 <= float(fps) <= 240 else 30.0,
            "audio": bool(audio), "play": play, "proxy": proxy}


def kind_of(m: dict | None) -> str:
    return (m or {}).get("kind") or "video"


def piece_for(doc: dict, mid: str, start: float = 0.0, end: float | None = None) -> dict | None:
    """A new piece of the main track that plays (part of) a medium."""
    m = doc["media"].get(mid)
    if not m or m["duration"] <= 0 or kind_of(m) != "video":
        return None
    a = max(0.0, min(float(start), m["duration"] - MIN_LEN))
    b = m["duration"] if end is None else max(a + MIN_LEN, min(float(end), m["duration"]))
    return {"id": "c" + secrets.token_hex(3), "media": mid, "in": round(a, 3), "out": round(b, 3), "volume": 1.0, **PIECE_DEFAULTS}


def _num(v, lo: float, hi: float, default: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return default
    return max(lo, min(hi, float(v)))


# ----------------------------------------------------------------------------------------------- the camera and the gameplay
PANEL_LIMITS = {"x": (-50, 50, 0), "y": (-50, 50, 0), "s": (40, 200, 100)}      # sideways and up/down as % of the picture, size as % of the panel


def clean_panels(raw) -> dict:
    """What a piece says about its two panels: {"swap": 1, "game": {"x", "y", "s"}, "face": {...}}. Only what differs from the clip as it was made is kept."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    if raw.get("swap") in (1, True):
        out["swap"] = 1
    for name in ("game", "face"):
        src, one = raw.get(name), {}
        if isinstance(src, dict):
            for key, (lo, hi, dflt) in PANEL_LIMITS.items():
                v = int(round(_num(src.get(key), lo, hi, dflt)))
                if v != dflt:
                    one[key] = v
        if one:
            out[name] = one
    return out


def panels_changed(ps) -> bool:
    return bool(clean_panels(ps))


def panel_layout(mp: dict | None, ps: dict | None, width: int, height: int) -> dict | None:
    """Where the two panels of a clip go on the finished picture (width x height): {"strip": height of the title strip that stays where it is,
    "panels": [{"name", "src": (x, y, w, h), "dst": (x, y, w, h)}]} in whole even pixels, the game first and the camera on top of it. mp says where the panels
    sit in the clip as it was made (see Handler._clip_panels); None when the clip has none or nothing was changed. The browser's preview does the same sums
    (videoeditor.js, panelLayout): keep the two the same."""
    ps = clean_panels(ps)
    if not mp or not ps or not mp.get("w") or not mp.get("h"):
        return None
    sx, sy = width / mp["w"], height / mp["h"]

    def rect(k):
        x0, y0, x1, y1 = mp[k]
        return [x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy]
    base = {"game": rect("game"), "face": rect("face")}
    order = sorted(base, key=lambda k: base[k][1])
    top = base[order[0]][1]
    gap = max(0.0, base[order[1]][1] - (base[order[0]][1] + base[order[0]][3]))
    if ps.get("swap"):
        order.reverse()
        y = top
        for k in order:
            base[k][1] = y
            y += base[k][3] + gap
    even = lambda v: max(2, int(round(v)) // 2 * 2)  # noqa: E731
    panels = []
    for k in ("game", "face"):
        x, y, w, h = base[k]
        cfg = ps.get(k) or {}
        s = cfg.get("s", 100) / 100.0
        cx, cy = x + w / 2 + cfg.get("x", 0) / 100.0 * width, y + h / 2 + cfg.get("y", 0) / 100.0 * height
        nw, nh = even(w * s), even(h * s)
        sx0, sy0, sw, sh = rect(k)
        panels.append({"name": k, "src": (even(sx0) if sx0 >= 2 else 0, even(sy0) if sy0 >= 2 else 0, even(sw), even(sh)), "dst": (int(round(cx - nw / 2)), int(round(cy - nh / 2)), nw, nh)})
    return {"strip": even(top), "panels": panels}


def clean_main(raw, media: dict) -> list[dict]:
    """The pieces of the main track from the browser: only real media, times inside the medium, a volume from 0 to 200%."""
    out: list[dict] = []
    seen: set = set()
    for p in (raw if isinstance(raw, list) else [])[:MAX_CLIPS]:
        if not isinstance(p, dict):
            continue
        m = media.get(p.get("media")) if isinstance(p.get("media"), str) else None
        if not m or m["duration"] < MIN_LEN or kind_of(m) != "video":
            continue
        a = _num(p.get("in"), 0.0, m["duration"] - MIN_LEN, 0.0)
        b = _num(p.get("out"), a + MIN_LEN, m["duration"], m["duration"])
        pid = p["id"] if isinstance(p.get("id"), str) and PIECE_RE.fullmatch(p["id"]) and p["id"] not in seen else "c" + secrets.token_hex(3)
        seen.add(pid)
        out.append({"id": pid, "media": m["id"], "in": round(a, 3), "out": round(b, 3), "volume": round(_num(p.get("volume"), 0.0, 2.0, 1.0), 2),
                    "speed": round(_num(p.get("speed"), *SPEED, 1.0), 2), "filter": p["filter"] if p.get("filter") in FILTERS else "none",
                    "bright": round(_num(p.get("bright"), -0.5, 0.5, 0.0), 2), "contrast": round(_num(p.get("contrast"), 0.5, 2.0, 1.0), 2), "sat": round(_num(p.get("sat"), 0.0, 2.0, 1.0), 2),
                    "trans": p["trans"] if p.get("trans") in TRANSITIONS else "none", "trans_len": round(_num(p.get("trans_len"), 0.2, 2.0, 0.6), 2),
                    **({"panels": clean_panels(p.get("panels"))} if clean_panels(p.get("panels")) else {})})
    return out


def _text(v, limit: int = MAX_TEXT) -> str:
    """The words of a text overlay: no braces or backslashes (they would be read as subtitle codes), lines kept."""
    t = re.sub(r"[{}\\<>\x00-\x08\x0b-\x1f]", "", str(v or "")).replace("\r", "")
    return "\n".join(ln.strip() for ln in t.split("\n"))[:limit].strip("\n")


def _hex(v, default: str, allow_none: bool = False) -> str:
    if allow_none and (v == "" or v is None):
        return ""
    return v.upper() if isinstance(v, str) and HEX_RE.fullmatch(v) else default


# Text that looks like the words the app puts on its own clips (white capitals with a thick black edge and a soft shadow). The editor's Text tab has the same
# four as buttons, and the AI helper asks for them by name ("look").
TEXT_LOOKS = {
    "pop": {"color": "#FFFFFF", "outline": "#000000", "bg": "", "bold": True, "shadow": True, "upper": True, "size": 6.5, "anim": "pop"},
    "pop_yellow": {"color": "#FFE600", "outline": "#000000", "bg": "", "bold": True, "shadow": True, "upper": True, "size": 6.5, "anim": "pop"},
    "action": {"color": "#FFFFFF", "outline": "#000000", "bg": "", "bold": True, "shadow": True, "upper": True, "size": 8.0, "anim": "pop", "y": 40.0},
    "name": {"color": "#FFFFFF", "outline": "#000000", "bg": "", "bold": True, "shadow": True, "upper": False, "size": 4.5, "anim": "none", "y": 9.0},
}


def clean_overlays(raw, media: dict) -> list[dict]:
    """The overlays from the browser: only real kinds, pictures that exist, a place inside the picture, sizes and times in range, colours as #RRGGBB."""
    out: list[dict] = []
    seen: set = set()
    for o in (raw if isinstance(raw, list) else [])[:MAX_OVERLAYS]:
        if not isinstance(o, dict) or o.get("kind") not in ("text", "image"):
            continue
        kind = o["kind"]
        item = {"kind": kind}
        if kind == "image":
            m = media.get(o.get("media")) if isinstance(o.get("media"), str) else None
            if not m or kind_of(m) != "image":
                continue
            item["media"] = m["id"]
            item["size"] = round(_num(o.get("size"), *IMAGE_SIZE, 30.0), 1)
        else:
            text = _text(o.get("text"))
            if not text:
                continue
            item.update(text=text, size=round(_num(o.get("size"), *TEXT_SIZE, 6.0), 1), font=o["font"] if o.get("font") in CAPTION_FONTS else "Arial",
                        color=_hex(o.get("color"), "#FFFFFF"), outline=_hex(o["outline"], "#000000", True) if "outline" in o else "#000000", bg=_hex(o.get("bg"), "#000000", True) if o.get("bg") else "",
                        bold=o["bold"] if isinstance(o.get("bold"), bool) else True, shadow=o.get("shadow") is True, upper=o.get("upper") is True)
        start = _num(o.get("start"), 0.0, 21600.0, 0.0)
        end = _num(o.get("end"), start + MIN_LEN, start + 21600.0, start + 3.0)
        oid = o["id"] if isinstance(o.get("id"), str) and OVERLAY_RE.fullmatch(o["id"]) and o["id"] not in seen else "o" + secrets.token_hex(3)
        seen.add(oid)
        item.update(id=oid, start=round(start, 3), end=round(end, 3), x=round(_num(o.get("x"), 0.0, 100.0, 50.0), 1), y=round(_num(o.get("y"), 0.0, 100.0, 50.0), 1),
                    rot=round(_num(o.get("rot"), -180.0, 180.0, 0.0), 1), opacity=int(round(_num(o.get("opacity"), 10.0, 100.0, 100.0))),
                    anim=o["anim"] if o.get("anim") in ANIMS else "none")
        out.append(item)
    return out


def clean_audio(raw, media: dict) -> list[dict]:
    """The sounds from the browser: only sound files that are in the edit, a part inside the file, a volume from 0 to 200%, fades that fit."""
    out: list[dict] = []
    seen: set = set()
    for a in (raw if isinstance(raw, list) else [])[:MAX_AUDIO]:
        if not isinstance(a, dict):
            continue
        m = media.get(a.get("media")) if isinstance(a.get("media"), str) else None
        if not m or kind_of(m) != "audio" or m["duration"] < MIN_LEN:
            continue
        lo = _num(a.get("in"), 0.0, m["duration"] - MIN_LEN, 0.0)
        hi = _num(a.get("out"), lo + MIN_LEN, m["duration"], m["duration"])
        length = hi - lo
        aid = a["id"] if isinstance(a.get("id"), str) and AUDIO_RE.fullmatch(a["id"]) and a["id"] not in seen else "a" + secrets.token_hex(3)
        seen.add(aid)
        kind = a["kind"] if a.get("kind") in AUDIO_KINDS else "music"
        out.append({"id": aid, "kind": kind, "media": m["id"], "start": round(_num(a.get("start"), 0.0, 21600.0, 0.0), 3), "in": round(lo, 3), "out": round(hi, 3),
                    "volume": round(_num(a.get("volume"), 0.0, 2.0, 1.0), 2), "fade_in": round(_num(a.get("fade_in"), 0.0, min(FADE_MAX, length / 2), 0.0), 2),
                    "fade_out": round(_num(a.get("fade_out"), 0.0, min(FADE_MAX, length / 2), 0.0), 2), "duck": bool(a.get("duck")) if kind == "music" else False})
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
    doc["overlays"] = clean_overlays(raw["overlays"], old["media"]) if "overlays" in raw else clean_overlays(old.get("overlays"), old["media"])
    doc["audio"] = clean_audio(raw["audio"], old["media"]) if "audio" in raw else clean_audio(old.get("audio"), old["media"])
    from . import editcaptions
    if "captions" in raw:
        doc["captions"] = editcaptions.clean_captions(raw["captions"])
    elif old.get("captions"):
        doc["captions"] = editcaptions.clean_captions(old["captions"])
    doc["updated"] = time.time() if now is None else now
    return doc


def piece_seconds(p: dict) -> float:
    """How long a piece lasts on the finished video: the part of the video it plays, divided by its speed."""
    return max(0.0, float(p["out"]) - float(p["in"])) / max(SPEED[0], float(p.get("speed") or 1.0))


def duration(doc: dict) -> float:
    return round(sum(piece_seconds(p) for p in doc.get("main", [])), 3)


def public_media(m: dict) -> dict:
    """A medium as the browser sees it: no file path on this computer."""
    return {**{k: m[k] for k in ("id", "name", "owned", "duration", "w", "h", "fps", "audio", "proxy", "strip", "wave", "panels", "origin") if k in m}, "kind": kind_of(m)}


def public_doc(doc: dict) -> dict:
    return {"id": doc["id"], "name": doc["name"], "created": doc["created"], "updated": doc["updated"], "format": doc["format"], "res": doc["res"], "fit": doc["fit"],
            "media": {k: public_media(m) for k, m in doc["media"].items()}, "main": doc["main"], "overlays": doc.get("overlays", []), "audio": doc.get("audio", []), "captions": doc.get("captions"), "duration": duration(doc)}


def summary(doc: dict) -> dict:
    first = next(iter(doc["main"]), None)
    thumb = {"media": first["media"], "t": first["in"], "strip": (doc["media"].get(first["media"]) or {}).get("strip")} if first else None
    return {"id": doc["id"], "name": doc["name"], "updated": doc["updated"], "duration": duration(doc), "pieces": len(doc["main"]), "format": doc["format"], "thumb": thumb}
