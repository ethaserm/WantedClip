"""The animated name mark on every exported video.

It is part of the app: every clip gets it unless the owner's switch is present. The switch is a small key file in the app's home
folder (watermark.key) that holds a secret word; only the owner's "Watermark Off" file writes it, and this module only knows the
word's fingerprint (a SHA-256), so it cannot be copied out of the code. (This stops casual use. Anyone who edits the Python
files themselves can still remove it: for real protection the app would have to be shipped compiled.)

The motion follows Emil Kowalski's animation rules (the `animate` skill): the name arrives with a strong ease-out
(cubic-bezier(0.23, 1, 0.32, 1)) from 94% size and 0% opacity, never from nothing, one letter after the next 40 ms apart; then it
sits quietly at 85% opacity, and every 7 seconds a soft light travels across the letters with the on-screen-movement ease-in-out
(cubic-bezier(0.77, 0, 0.175, 1)). Only opacity, colour and one gentle scale are animated."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

WATERMARK_TEXT = "WantedClip"
KEY_FILE = "watermark.key"
# SHA-256 of the owner's secret word. The word itself is only in the owner's own "Watermark Off" file, never in the code.
KEY_SHA256 = "cec7d6acf465bb28b1f0c011679cd518db0a22355ba975be82c6b8ba2232d3aa"

ENTRANCE_AT = 0.5          # seconds into the clip
ENTRANCE_LEN = 0.55        # seconds each letter takes to arrive
STAGGER = 0.04             # seconds between letters
SHEEN_FIRST = 3.2          # first light sweep
SHEEN_EVERY = 7.0          # and then this often
SHEEN_LEN = 0.45           # seconds a letter takes to light up and go back
SHEEN_STAGGER = 0.07
REST_ALPHA = 0x26          # 85% opaque (ASS alpha 00 = solid, FF = clear)
EASE_OUT = (0.23, 1.0, 0.32, 1.0)
EASE_IN_OUT = (0.77, 0.0, 0.175, 1.0)


def home() -> Path:
    from .home import default_home
    return default_home()


def key_files() -> list[Path]:
    """Every place the owner's key may be: the app's folder, under the new name and under the old one."""
    chosen = os.environ.get("WANTEDCLIP_HOME")
    return [Path(chosen) / KEY_FILE] if chosen else [home() / KEY_FILE, Path.home() / "WantedClip" / KEY_FILE, Path.home() / "FreeOpusClip" / KEY_FILE]


def sha(word: str) -> str:
    return hashlib.sha256(word.strip().encode("utf-8")).hexdigest()


def active() -> bool:
    """True unless the owner's key file holds the right word."""
    for f in key_files():
        try:
            word = f.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if word and sha(word) == KEY_SHA256:
            return False
    return True


def bezier(x1: float, y1: float, x2: float, y2: float):
    """The CSS cubic-bezier(x1, y1, x2, y2) curve as a function of progress 0..1."""
    def coord(t: float, a: float, b: float) -> float:
        return 3 * (1 - t) ** 2 * t * a + 3 * (1 - t) * t ** 2 * b + t ** 3

    def curve(x: float) -> float:
        if x <= 0:
            return 0.0
        if x >= 1:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(40):                                  # find the t whose x matches, then read y
            mid = (lo + hi) / 2
            if coord(mid, x1, x2) < x:
                lo = mid
            else:
                hi = mid
        return coord((lo + hi) / 2, y1, y2)
    return curve


_OUT = bezier(*EASE_OUT)
_IN_OUT = bezier(*EASE_IN_OUT)


def _ms(seconds: float) -> int:
    return int(round(seconds * 1000))


def _alpha(value: float) -> str:
    return f"&H{max(0, min(255, int(round(value)))):02X}&"


def _segments(curve, start: float, length: float, frm: float, to: float, tag: str, fmt, steps: int = 8) -> str:
    """A move from `frm` to `to` along a curve, written as short straight pieces (ASS only knows straight and power curves),
    so the real cubic-bezier of the skill is followed instead of an approximation."""
    out = []
    for i in range(steps):
        a, b = i / steps, (i + 1) / steps
        va, vb = frm + (to - frm) * curve(a), frm + (to - frm) * curve(b)
        out.append(f"\\t({_ms(start + length * a)},{_ms(start + length * b)},\\{tag}{fmt(vb)})")
    return "".join(out)


def _color(r: int, g: int, b: int) -> str:
    return f"&H{b:02X}{g:02X}{r:02X}&"                         # ASS colours are written blue-green-red


def _bgr_white() -> str:
    return _color(255, 255, 255)


def style_line(size: tuple[int, int], font: str = "Arial") -> str:
    w, h = size
    k = h / 1920.0
    fs = max(14, int(round(50 * k)))
    outline = max(1, int(round(2.5 * k)))
    # alignment 9 = top right; below the phone's own top bar, clear of the buttons on the right edge
    return (f"Style: Mark,{font},{fs},&H00FFFFFF,&H000000FF,&H60000000,&H70000000,-1,0,0,0,100,100,1.5,0,1,{outline},{max(1, outline)},9,"
            f"{int(w * 0.05)},{int(w * 0.055)},{int(h * 0.19)},1")


def dialogue_line(duration: float, text: str = WATERMARK_TEXT) -> str:
    """One subtitle event holding the whole animation: the arrival, then the repeating light."""
    letters = list(text)
    gold = _color(255, 214, 90)
    white = _bgr_white()
    arrive = STAGGER * (len(letters) - 1) + ENTRANCE_LEN           # from the first letter starting to the last one landing
    grow = _segments(_OUT, ENTRANCE_AT, arrive, 94, 100, "fscx", lambda v: f"{v:.1f}") + _segments(_OUT, ENTRANCE_AT, arrive, 94, 100, "fscy", lambda v: f"{v:.1f}")
    body = [f"{{\\fscx94\\fscy94{grow}}}"]
    for i, ch in enumerate(letters):
        t0 = ENTRANCE_AT + STAGGER * i
        tags = f"\\alpha{_alpha(255)}" + _segments(_OUT, t0, ENTRANCE_LEN, 255, REST_ALPHA, "alpha", _alpha)
        n = 0
        t = SHEEN_FIRST + SHEEN_STAGGER * i
        while t + SHEEN_LEN < duration and n < 40:                  # a light passes over this letter, then it settles back
            half = SHEEN_LEN / 2
            tags += _segments(_IN_OUT, t, half, 0, 1, "1c", lambda v: _blend(white, gold, v), steps=4)
            tags += _segments(_IN_OUT, t + half, half, 1, 0, "1c", lambda v: _blend(white, gold, v), steps=4)
            t += SHEEN_EVERY
            n += 1
        body.append(f"{{{tags}}}{ch}")
    return f"Dialogue: 5,{_ts(0)},{_ts(duration)},Mark,,0,0,0,,{''.join(body)}"


def _blend(a: str, b: str, v: float) -> str:
    """A colour part-way between two ASS colours (v = 0 gives a, v = 1 gives b)."""
    pa = [int(a[2 + 2 * i:4 + 2 * i], 16) for i in range(3)]
    pb = [int(b[2 + 2 * i:4 + 2 * i], 16) for i in range(3)]
    p = [round(x + (y - x) * v) for x, y in zip(pa, pb)]
    return f"&H{p[0]:02X}{p[1]:02X}{p[2]:02X}&"


def _ts(seconds: float) -> str:
    cs = int(round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"
