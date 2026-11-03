"""Animated word-by-word captions as an ASS subtitle file (burned in by ffmpeg/libass)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CaptionStyle:
    text: str = "#FFFFFF"       # normal words
    highlight: str = "#FFE600"  # the word being spoken
    outline: str = "#000000"
    upper: bool = True


STYLES = {
    "pop": CaptionStyle(),
    "green": CaptionStyle(highlight="#39FF14"),
    "minimal": CaptionStyle(highlight="#FFFFFF", upper=False),
}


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


def build_ass(words: list[dict], duration: float, size: tuple[int, int], style: str = "pop",
              font: str = "Arial", hook: str = "", hook_seconds: float = 3.0) -> str:
    """words: clip-relative word list. size: (width, height) of the output video."""
    st = STYLES.get(style, STYLES["pop"])
    w, h = size
    k = h / 1920.0
    fs, outline = int(round(100 * k)), max(2, int(round(7 * k)))
    margin_v = int(round(h * 0.27))
    hook_fs, hook_margin = int(round(62 * k)), int(round(h * 0.09))

    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{fs},&H00{_bgr(st.text)},&H000000FF,&H00{_bgr(st.outline)},&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline},{max(1, outline // 3)},2,{int(w * 0.06)},{int(w * 0.06)},{margin_v},1",
        f"Style: Hook,{font},{hook_fs},&H00000000,&H000000FF,&H00FFFFFF,&H00FFFFFF,"
        f"-1,0,0,0,100,100,0,0,3,{int(18 * k)},0,8,{int(w * 0.08)},{int(w * 0.08)},{hook_margin},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    if hook.strip():
        out.append(f"Dialogue: 1,{_ts(0)},{_ts(min(hook_seconds, duration))},Hook,,0,0,0,,"
                   f"{{\\fad(150,250)}}{_escape(hook.strip())}")

    hi = f"{{\\1c&H{_bgr(st.highlight)}&}}"
    # keep each caption on ONE line: bold caps are wide, so allow fewer characters than mixed case
    lines = group_lines(words, max_chars=15 if st.upper else 18)
    for li, line in enumerate(lines):
        line_end = line[-1]["e"]
        next_start = lines[li + 1][0]["s"] if li + 1 < len(lines) else duration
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
