"""The animated name mark on every exported video.

It is part of the app: every clip gets it unless the owner has entered the licence code. `Licence.bat` (in the zip, with a plain name)
asks for the code and writes it into a small file (watermark.key) in the app's data folder; this module only knows a slow, salted
fingerprint of the right code, so the code cannot be read or worked out from the files, and the zip is safe to hand to anyone.
(This stops casual use. Anyone who edits the Python files themselves can still remove the mark: for real protection the app would
have to be shipped compiled.)

The motion follows Emil Kowalski's animation rules (the `animate` skill): the name arrives with a strong ease-out
(cubic-bezier(0.23, 1, 0.32, 1)) from 94% size and 0% opacity, never from nothing, one letter after the next 40 ms apart; then it
sits quietly at 85% opacity, and every 7 seconds a soft light travels across the letters with the on-screen-movement ease-in-out
(cubic-bezier(0.77, 0, 0.175, 1)). Only opacity, colour and one gentle scale are animated."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from functools import lru_cache
from pathlib import Path

WATERMARK_TEXT = "WantedClip"
KEY_FILE = "watermark.key"
# The owner's licence code is NOT in the code, only a slow, salted fingerprint of it (PBKDF2, 200,000 rounds): it cannot be worked out from here.
KEY_SALT = "490b8c2a0f8d091b43ba00678f95387b"
KEY_ROUNDS = 200_000
KEY_HASH = "ea739f5c3f05ac008bff10e317403ae8312c91583a2c206a92da73083179f0c1"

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


def normalise(word: str) -> str:
    """The code is typed by hand: capitals, dashes and spaces do not matter."""
    return re.sub(r"[^a-z0-9]", "", (word or "").lower())


def fingerprint(word: str, salt: str | None = None, rounds: int | None = None) -> str:
    return hashlib.pbkdf2_hmac("sha256", normalise(word).encode("utf-8"), bytes.fromhex(salt or KEY_SALT), rounds or KEY_ROUNDS).hex()


@lru_cache(maxsize=16)
def _is_the_code(word: str, salt: str, rounds: int, expected: str) -> bool:
    """True if `word` is the owner's code. Slow on purpose (about 0.1 s), so the answer is remembered."""
    return bool(normalise(word)) and hmac.compare_digest(fingerprint(word, salt, rounds), expected)


def active() -> bool:
    """True unless the owner's key file holds the right word."""
    for f in key_files():
        try:
            word = f.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if word and _is_the_code(word, KEY_SALT, KEY_ROUNDS, KEY_HASH):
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


if __name__ == "__main__":      # `python -m wantedclip.watermark`: used by Licence.bat to tell you whether the code was right
    print("The watermark is ON." if active() else "The watermark is OFF.")
