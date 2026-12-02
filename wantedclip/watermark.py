"""The animated name mark on every exported video.

It is part of the app: every clip gets it unless the owner has entered the licence code. `Licence.bat` (in the zip, with a plain name)
asks for the code and writes it into a small file (watermark.key) in the app's data folder; this module only knows a slow, salted
fingerprint of the right code, so the code cannot be read or worked out from the files, and the zip is safe to hand to anyone.
(This stops casual use. Anyone who edits the Python files themselves can still remove the mark: for real protection the app would
have to be shipped compiled.)

The motion follows Emil Kowalski's animation rules (the `animate` skill) and repeats over and over, every 5.4 seconds: the name arrives
with a strong ease-out (cubic-bezier(0.23, 1, 0.32, 1)) from 94% size and 0% opacity, never from nothing, one letter after the next
40 ms apart; it sits at 85% opacity while a soft light travels across the letters with the on-screen-movement ease-in-out
(cubic-bezier(0.77, 0, 0.175, 1)); then it leaves the way it came, quickly, one letter after the next, and the cycle starts again.
Only opacity, colour and one gentle scale are animated."""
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
KEY_SALT = "111afb9baa2fc828d0be4fc7e976e036"
KEY_ROUNDS = 200_000
KEY_HASH = "ad2f5bccc841559a1ebe97adbf04c9e825a2f756f44bb7aa23be0d3000812a82"
# Codes that were shared around and are switched off for good (see revoked.py for switching one off without a new version). A code on this list, or on the list the
# app reads from the internet, never works, even if it is also in KEY_HASH or GUEST_CODES.
REVOKED = (
    "313fc65bcab52fa179bc5e6d88dfe7e3279bcd2b235908d901274c9e670e2597",           # the first shared "free code": it was passed on to people who had not done what was asked for it
)
# Codes for other people, one each, so one of them can be switched off without touching the others: (who it is for, fingerprint). A code is made with
#   python -m wantedclip.watermark --new-code "Tom"
# which prints the code to give to that person and the line to add here; delete that line and release a new version to switch the person's watermark back on
# (it comes back as soon as they update: an old copy that is never updated keeps working).
GUEST_CODES: tuple = ()

POSITIONS = {"top-right": 9, "top-left": 7, "bottom-right": 3, "bottom-left": 1}      # where the mark sits: the ASS alignment number of each corner
MAX_TEXT = 24


def clean_text(text) -> str:
    """The words of a watermark you typed: one line, at most 24 characters, no angle brackets or braces (they would break the subtitle file)."""
    return re.sub(r"[<>{}\\]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:MAX_TEXT]


def clean_pos(pos) -> str | None:
    """Where the mark sits: a corner ("top-right"...), or a place anywhere in the picture as "x,y" (percent from the left and from the top;
    the middle of the mark goes there). None if it is neither."""
    if pos in POSITIONS:
        return pos
    m = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*,\s*(\d{1,3}(?:\.\d+)?)\s*", pos if isinstance(pos, str) else "")
    if m and float(m[1]) <= 100 and float(m[2]) <= 100:
        return f"{round(float(m[1]), 1):g},{round(float(m[2]), 1):g}"
    return None


def free_xy(pos) -> tuple[float, float] | None:
    """(x, y) in percent when the mark is placed anywhere, None when it sits in a corner."""
    pos = clean_pos(pos)
    if pos is None or pos in POSITIONS:
        return None
    x, y = pos.split(",")
    return float(x), float(y)


def effective(custom_text=None, custom_pos=None) -> tuple[str, str]:
    """(the words, the place) the mark really has: what you typed (it shows whatever the licence says), otherwise the app's own name
    unless the owner's licence is in, in which case no words at all. The place is a corner or an "x,y" (see clean_pos)."""
    pos = clean_pos(custom_pos) or "top-right"
    text = clean_text(custom_text)
    if text:
        return text, pos
    return (WATERMARK_TEXT, pos) if active() else ("", pos)


FIRST_AT = 0.5            # seconds into the clip when it first arrives
CYCLE = 5.4               # and again every this many seconds, over and over
ENTRANCE_LEN = 0.55       # seconds each letter takes to arrive
STAGGER = 0.04            # seconds between letters arriving
SHEEN_AT = 1.7            # the light starts to travel this long after the cycle begins
SHEEN_LEN = 0.45          # seconds a letter takes to light up and go back
SHEEN_STAGGER = 0.07
EXIT_AT = 4.2             # the letters start to leave this long after the cycle begins
EXIT_LEN = 0.28           # leaving is quicker than arriving
EXIT_STAGGER = 0.025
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


def switched_off() -> set[str]:
    """The fingerprints that do not work any more: the ones in this file and the list from the internet."""
    from . import revoked
    return {*REVOKED, *revoked.load()}


def code_hashes() -> list[str]:
    off = switched_off()
    return [h for h in (KEY_HASH, *[str(h) for _who, h in GUEST_CODES]) if h not in off]


def matches(word: str) -> bool:
    """True if `word` is the owner's code or one of the codes made for other people (and has not been switched off)."""
    return any(_is_the_code(word, KEY_SALT, KEY_ROUNDS, h) for h in code_hashes())


def code_was_switched_off() -> bool:
    """True when the code typed on this computer is one that was switched off (so the page can say why the mark is back)."""
    off = switched_off()
    for f in key_files():
        try:
            word = f.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if word and any(_is_the_code(word, KEY_SALT, KEY_ROUNDS, h) for h in off):
            return True
    return False


def new_code(who: str = "") -> tuple[str, str]:
    """A fresh code for one person: (the code to give them, the line to add to GUEST_CODES). Easy to read out loud: no 0/O or 1/I."""
    import secrets
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "WC-" + "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
    who = re.sub(r"[^A-Za-z0-9 ._-]", "", who).strip()[:40] or "someone"
    return code, f'    ("{who}", "{fingerprint(code)}"),'


def has_friend_code() -> bool:
    """True when the owner's free code is in (the "friend pass")."""
    for f in key_files():
        try:
            word = f.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if word and matches(word):
            return True
    return False


def active() -> bool:
    """True (the mark is on the clips) unless the owner's free code is in or a Starter/Pro subscription is running."""
    if has_friend_code():
        return False
    from . import licence
    return not licence.paid()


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


SIZE = 62                 # font size at 1920 pixels high (it was 50): a little bigger


def style_line(size: tuple[int, int], font: str = "Arial", pos: str = "top-right") -> str:
    w, h = size
    k = h / 1920.0
    fs = max(16, int(round(SIZE * k)))
    outline = max(1, int(round(3 * k)))
    pos = pos if pos in POSITIONS else "top-right"          # (a mark placed anywhere is positioned by its events, not by this style)
    align = POSITIONS.get(pos, 9)
    # at the top: below the phone's top bar, clear of the buttons on the right edge; at the bottom: above the title and buttons of a Short
    margin_v = int(h * (0.185 if pos.startswith("top") else 0.23))
    margin_l, margin_r = (int(w * 0.055), int(w * 0.05)) if pos.endswith("left") else (int(w * 0.05), int(w * 0.055))
    return (f"Style: Mark,{font},{fs},&H00FFFFFF,&H000000FF,&H60000000,&H70000000,-1,0,0,0,100,100,1.5,0,1,{outline},{max(1, outline)},{align},"
            f"{margin_l},{margin_r},{margin_v},1")


def _cycle_event(start: float, length: float, text: str, place: tuple[int, int] | None = None) -> str:
    """One round of the animation (arrive, light, leave) as one subtitle event. All the times inside are from the event's own start."""
    letters = list(text)
    gold, white = _color(255, 214, 90), _bgr_white()
    arrive = STAGGER * (len(letters) - 1) + ENTRANCE_LEN              # from the first letter starting to the last one landing
    grow = (_segments(_OUT, 0.0, arrive, 94, 100, "fscx", lambda v: f"{v:.1f}") + _segments(_OUT, 0.0, arrive, 94, 100, "fscy", lambda v: f"{v:.1f}"))
    shrink = (_segments(_OUT, EXIT_AT, EXIT_LEN + EXIT_STAGGER * (len(letters) - 1), 100, 97, "fscx", lambda v: f"{v:.1f}", steps=4)
              + _segments(_OUT, EXIT_AT, EXIT_LEN + EXIT_STAGGER * (len(letters) - 1), 100, 97, "fscy", lambda v: f"{v:.1f}", steps=4))
    where = f"\\an5\\pos({place[0]},{place[1]})" if place else ""            # placed anywhere: the middle of the words goes to this spot
    body = [f"{{{where}\\fscx94\\fscy94{grow}{shrink}}}"]
    for i, ch in enumerate(letters):
        tags = f"\\alpha{_alpha(255)}" + _segments(_OUT, STAGGER * i, ENTRANCE_LEN, 255, REST_ALPHA, "alpha", _alpha)
        t = SHEEN_AT + SHEEN_STAGGER * i                                 # a light passes over this letter, then it settles back
        half = SHEEN_LEN / 2
        tags += _segments(_IN_OUT, t, half, 0, 1, "1c", lambda v: _blend(white, gold, v), steps=4)
        tags += _segments(_IN_OUT, t + half, half, 1, 0, "1c", lambda v: _blend(white, gold, v), steps=4)
        tags += _segments(_OUT, EXIT_AT + EXIT_STAGGER * i, EXIT_LEN, REST_ALPHA, 255, "alpha", _alpha, steps=4)      # and it leaves the way it came
        body.append(f"{{{tags}}}{ch}")
    return f"Dialogue: 5,{_ts(start)},{_ts(start + length)},Mark,,0,0,0,,{''.join(body)}"


def dialogue_lines(duration: float, text: str = WATERMARK_TEXT, pos=None, size: tuple[int, int] | None = None) -> list[str]:
    """The whole clip: the animation again and again, a new round every CYCLE seconds. pos/size: a place anywhere in a picture of that size."""
    xy = free_xy(pos)
    place = (int(round(size[0] * xy[0] / 100.0)), int(round(size[1] * xy[1] / 100.0))) if xy and size else None
    lines, start = [], FIRST_AT
    round_len = EXIT_AT + EXIT_LEN + EXIT_STAGGER * (len(text) - 1) + 0.05
    while start + 1.2 < duration and len(lines) < 400:
        lines.append(_cycle_event(start, min(round_len, duration - start), text, place))
        start += CYCLE
    return lines


def dialogue_line(duration: float, text: str = WATERMARK_TEXT) -> str:
    return "\n".join(dialogue_lines(duration, text))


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
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "--new-code":
        made, line = new_code(" ".join(sys.argv[2:]))
        print(f"Give this code to the person:   {made}\n\nAdd this line inside GUEST_CODES in wantedclip/watermark.py (and release a new version):\n{line}")
    else:
        print("The watermark is ON." if active() else "The watermark is OFF.")
