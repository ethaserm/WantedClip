"""Animated word-by-word captions as an ASS subtitle file (burned in by ffmpeg/libass)."""
from __future__ import annotations

import re
from dataclasses import dataclass, fields, replace

from . import watermark as _watermark


@dataclass(frozen=True)
class CaptionStyle:
    text: str = "#FFFFFF"        # normal words
    highlight: str = "#FFE600"   # the word being spoken
    outline: str = "#000000"
    upper: bool = True
    font: str | None = None      # None = the font passed to build_ass
    size: str = "medium"         # small | medium | large | xlarge
    position: str = "bottom"     # bottom | middle | top
    words: int = 3               # most words on screen at once
    highlight_on: bool = True    # colour the word being spoken
    hook_bg: str | None = None     # the title's outline or box colour (None = the title style's own)
    hook_color: str | None = None  # ... and its text colour (None = the title style's own)
    hook_position: str = "top"     # top | middle
    hook_style: str = "clean"      # how the title on screen looks: see HOOK_STYLES


# How the title on screen can look. "box" styles draw the words on a coloured box; the others are plain words with a thick edge,
# which reads on any picture. color = the words, edge = the outline (or the box).
HOOK_STYLES = {
    "clean": {"label": "Clean: no background", "color": "#FFFFFF", "edge": "#000000", "box": False},
    "gold": {"label": "Gold: no background", "color": "#FFD400", "edge": "#000000", "box": False},
    "news": {"label": "Breaking news: red box", "color": "#FFFFFF", "edge": "#D7141A", "box": True},
    "soft": {"label": "Soft: see-through dark box", "color": "#FFFFFF", "edge": "#000000", "box": True, "alpha": 0x66},
    "box": {"label": "Box: white box, black words", "color": "#000000", "edge": "#FFFFFF", "box": True},
}
DEFAULT_HOOK_STYLE = "clean"

STYLES = {
    "pop": CaptionStyle(),
    "green": CaptionStyle(highlight="#39FF14"),
    "minimal": CaptionStyle(highlight="#FFFFFF", upper=False, highlight_on=False),
}

CAPTION_FONTS = ("Arial", "Arial Black", "Impact", "Verdana", "Tahoma", "Trebuchet MS", "Georgia",
                 "Comic Sans MS", "Courier New", "Segoe UI")
SIZE_SCALE = {"small": 0.8, "medium": 1.0, "large": 1.25, "xlarge": 1.5}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_design(design) -> dict:
    """Keep only valid style overrides (fonts, colours, sizes...). Anything odd is dropped, never trusted."""
    if not isinstance(design, dict):
        return {}
    out: dict = {}
    for key in ("text", "highlight", "outline", "hook_bg", "hook_color"):
        v = design.get(key)
        if isinstance(v, str) and _HEX.match(v):
            out[key] = v.upper()
    choices = {"font": CAPTION_FONTS, "size": tuple(SIZE_SCALE), "position": ("bottom", "middle", "top"),
               "hook_position": ("top", "middle"), "hook_style": tuple(HOOK_STYLES)}
    for key, allowed in choices.items():
        if design.get(key) in allowed:
            out[key] = design[key]
    for key in ("upper", "highlight_on"):
        if isinstance(design.get(key), bool):
            out[key] = design[key]
    n = design.get("words")
    if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 5:
        out["words"] = n
    for key, lo, hi in (("caption_y", 5, 95), ("caption_scale", 50, 200), ("title_y", 3, 90), ("title_scale", 50, 200)):   # exact place and size (the Editor tab)
        v = design.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            out[key] = int(round(max(lo, min(hi, v))))
    return out


def resolve_style(name: str, design=None) -> CaptionStyle:
    """A preset ("pop", "green", "minimal") with any of the user's overrides applied on top."""
    base = STYLES.get(name, STYLES["pop"])
    overrides = {k: v for k, v in clean_design(design).items() if k in {f.name for f in fields(CaptionStyle)}}
    return replace(base, **overrides) if overrides else base


def hook_look(st: CaptionStyle) -> dict:
    """The colours and kind (box or plain words) of the title on screen: the chosen style's own, with the user's colours on top."""
    base = HOOK_STYLES.get(st.hook_style, HOOK_STYLES[DEFAULT_HOOK_STYLE])
    return {"color": st.hook_color or base["color"], "edge": st.hook_bg or base["edge"], "box": base["box"], "alpha": base.get("alpha", 0)}


def _title_style(name: str, font: str, size: int, look: dict, align: int, margin_v: int, w: int, k: float, pad: int) -> str:
    """An ASS style line for the title (or the end card): words on a box, or plain words with a thick edge and a soft shadow."""
    col, edge = _bgr(look["color"]), _bgr(look["edge"])
    if look["box"]:
        a = f"{look['alpha']:02X}"
        border, extra = f"&H{a}{edge},&H{a}{edge},-1,0,0,0,100,100,0,0,3,{int(pad * k)},0", ""
    else:
        border = f"&H00{edge},&H80000000,-1,0,0,0,100,100,0,0,1,{max(3, int(10 * k))},{max(2, int(4 * k))}"
    return (f"Style: {name},{font},{size},&H00{col},&H000000FF,{border},{align},{int(w * 0.08)},{int(w * 0.08)},{margin_v},1")


def _bgr(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#")
    return f"{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _escape(text: str) -> str:
    return (text.replace("\\", "").replace("{", "(").replace("}", ")")
            .replace("\n", " ").replace("\r", " "))


def clip_words(words: list[dict], start: float, end: float) -> list[dict]:
    """Words inside [start, end], with times relative to the clip start."""
    out = []
    for w in words:
        if w["e"] <= start or w["s"] >= end:
            continue
        s, e = max(w["s"], start) - start, min(w["e"], end) - start
        if e > s:
            out.append({"w": w["w"], "s": s, "e": e})
    return out


def group_lines(words: list[dict], max_words: int = 3, max_chars: int = 20,
                pause: float = 0.45) -> list[list[dict]]:
    lines: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        chars = sum(len(x["w"]) for x in cur) + len(cur) - 1
        nxt = words[i + 1] if i + 1 < len(words) else None
        punct = w["w"].rstrip("\"')”’").endswith((".", "?", "!", ",", ";", ":", "…"))
        too_long = nxt is not None and chars + 1 + len(nxt["w"]) > max_chars
        if (len(cur) >= max_words or too_long or nxt is None or punct
                or (nxt["s"] - w["e"]) > pause):
            lines.append(cur)
            cur = []
    return lines


def title_area(size: tuple[int, int], style: str = "pop", design=None, text: str = "") -> tuple[int, int]:
    """Where build_ass puts the title on the picture: (top, bottom) in pixels, with a little room around it. Used to cover an old title that is
    burned into a clip when the clip cannot be made again without it. Same sums as build_ass (keep the two in step)."""
    import math
    st = resolve_style(style, design)
    exact = clean_design(design)
    w, h = size
    k = h / 1920.0
    look = hook_look(st)
    hook_fs = int(round((62 if look["box"] else 80) * k * exact.get("title_scale", 100) / 100.0))
    per_line = max(6, int((w * 0.84) / max(1.0, hook_fs * 0.55)))            # about how many letters fit on one line between the side margins
    lines = max(1, min(4, math.ceil(len(text.strip() or "x") / per_line)))
    pad = int(18 * k) if look["box"] else max(3, int(10 * k))
    tall = int(lines * hook_fs * 1.2 + 2 * pad)
    if "title_y" in exact:
        top = max(0, int(round(h * exact["title_y"] / 100.0 - hook_fs * 0.6)))
    elif st.hook_position == "middle":
        top = (h - tall) // 2
    else:
        top = int(round(h * 0.09))
    room = int(hook_fs * 0.35)
    return max(0, top - pad - room), min(h, top + tall + room)


def build_ass(words: list[dict], duration: float, size: tuple[int, int], style: str = "pop",
              font: str = "Arial", hook: str = "", hook_seconds: float = 3.0, design=None, brand=None,
              end_text: str = "", end_seconds: float = 2.0, watermark: bool = False, mark_text: str | None = None, mark_pos: str = "top-right") -> str:
    """words: clip-relative word list. size: (width, height) of the output video. watermark: add the animated name mark (see watermark.py).

    style is a preset name; design holds the user's overrides (font, colours, size, position...)."""
    st = resolve_style(style, design)
    exact = clean_design(design)
    font = st.font or font
    w, h = size
    k = h / 1920.0
    scale = SIZE_SCALE.get(st.size, 1.0) * exact.get("caption_scale", 100) / 100.0
    fs, outline = int(round(100 * k * scale)), max(2, int(round(7 * k * scale)))
    if st.position == "top":
        cap_align, margin_v = 8, int(round(h * 0.12))
    elif st.position == "middle":
        cap_align, margin_v = 5, 0
    else:
        cap_align, margin_v = 2, int(round(h * 0.27))
    if "caption_y" in exact:                                           # an exact place: the middle of the words sits this far down the frame
        cap_align, margin_v = 8, max(0, int(round(h * exact["caption_y"] / 100.0 - fs * 0.6)))
    look = hook_look(st)
    title_k = exact.get("title_scale", 100) / 100.0
    hook_fs = int(round((62 if look["box"] else 80) * k * title_k))    # plain words have no box to fit in, so they can be bigger
    end_fs = int(round((78 if look["box"] else 92) * k * title_k))
    hook_align, hook_margin = (5, 0) if st.hook_position == "middle" else (8, int(round(h * 0.09)))
    if "title_y" in exact:
        hook_align, hook_margin = 8, max(0, int(round(h * exact["title_y"] / 100.0 - hook_fs * 0.6)))

    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{fs},&H00{_bgr(st.text)},&H000000FF,&H00{_bgr(st.outline)},&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline},{max(1, outline // 3)},{cap_align},{int(w * 0.06)},{int(w * 0.06)},{margin_v},1",
        _title_style("Hook", font, hook_fs, look, hook_align, hook_margin, w, k, 18),
        _title_style("End", font, end_fs, look, 5, 0, w, k, 22),
        *([_watermark.style_line(size, font, mark_pos)] if watermark else []),
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    if watermark and duration >= 1.0:
        out.extend(_watermark.dialogue_lines(duration, mark_text or _watermark.WATERMARK_TEXT, mark_pos, size))
    if hook.strip():
        out.append(f"Dialogue: 1,{_ts(0)},{_ts(min(hook_seconds, duration))},Hook,,0,0,0,,"
                   f"{{\\fad(150,250)}}{_escape(hook.strip())}")

    if end_text.strip() and duration >= 3.0:
        secs = min(end_seconds, duration / 3)
        out.append(f"Dialogue: 2,{_ts(duration - secs)},{_ts(duration)},End,,0,0,0,,"
                   f"{{\\fad(300,250)}}{_escape(end_text.strip())}")

    if brand:
        from .brand import bar_event, resolve_brand
        line = bar_event(duration, size, brand, _bgr(resolve_brand(brand)["bar_color"]), _ts)
        if line:
            out.append(line)

    hi = f"{{\\1c&H{_bgr(st.highlight)}&}}"
    # keep each caption on ONE line: bold caps are wide and big text is wider still, so allow fewer characters
    max_chars = max(6, int((15 if st.upper else 18) / scale))
    lines = group_lines(words, max_words=st.words, max_chars=max_chars)
    for li, line in enumerate(lines):
        line_end = line[-1]["e"]
        next_start = lines[li + 1][0]["s"] if li + 1 < len(lines) else duration
        if not st.highlight_on:  # one steady line, no word-by-word colouring
            end = min(line_end + 0.3, next_start, duration)
            if end - line[0]["s"] >= 0.04:
                text = " ".join(_escape(x["w"].upper() if st.upper else x["w"]) for x in line)
                out.append(f"Dialogue: 0,{_ts(line[0]['s'])},{_ts(end)},Cap,,0,0,0,,{text}")
            continue
        for j, word in enumerate(line):
            start = word["s"]
            end = line[j + 1]["s"] if j + 1 < len(line) else min(line_end + 0.3, next_start, duration)
            if end - start < 0.04:
                continue
            parts = []
            for m, other in enumerate(line):
                text = _escape(other["w"].upper() if st.upper else other["w"])
                parts.append(f"{hi}{text}{{\\r}}" if m == j else text)
            out.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{' '.join(parts)}")
    return "\n".join(out) + "\n"
