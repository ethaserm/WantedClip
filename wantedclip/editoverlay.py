"""Text on a video made in the video editor: the overlays of kind "text" turned into a subtitle (ASS) file that ffmpeg burns into the picture.

The subtitle engine draws words with a real font, an outline or a box, a turn, and the ways of arriving (fade, pop, slide) very well, and the
app already uses it for captions. Pictures and stickers are drawn by ffmpeg's overlay filter instead (see editrender.py), so the text is always
drawn on top of the pictures.
"""
from __future__ import annotations

from .captions import _bgr, _ts

ARRIVE = 0.3                 # seconds a "pop" or a "slide" takes to arrive
FADE = 0.25                  # seconds of a fade in or out


def text_overlays(doc: dict) -> list[dict]:
    return [o for o in doc.get("overlays") or [] if o.get("kind") == "text" and o.get("text")]


def _alpha(opacity: int) -> str:
    return f"&H{255 - int(round(max(10, min(100, opacity)) * 2.55)):02X}&"


def _line(o: dict, size: tuple[int, int]) -> str:
    w, h = size
    px = max(8, int(round(h * float(o["size"]) / 100.0)))
    x, y = w * float(o["x"]) / 100.0, h * float(o["y"]) / 100.0
    boxed = bool(o.get("bg"))
    shadow = f"\\shad{max(1, int(round(px * 0.035)))}\\4c&H000000&\\4a&H80&" if o.get("shadow") else "\\shad0"        # the same soft shadow the captions have
    tags = [f"\\an5\\fn{o.get('font') or 'Arial'}\\fs{px}\\b{1 if o.get('bold', True) else 0}\\1c&H{_bgr(o.get('color') or '#FFFFFF')}&{shadow}"]
    if boxed:
        tags.append(f"\\3c&H{_bgr(o['bg'])}&\\bord{max(2, int(round(px * 0.3)))}")
    elif o.get("outline"):
        tags.append(f"\\3c&H{_bgr(o['outline'])}&\\bord{max(1, int(round(px * 0.08)))}")
    else:
        tags.append("\\bord0")
    if o.get("rot"):
        tags.append(f"\\frz{-float(o['rot']):g}")                         # the subtitle engine turns the other way round from a web page
    if int(o.get("opacity", 100)) < 100:
        tags.append(f"\\alpha{_alpha(int(o['opacity']))}")
    anim = o.get("anim", "none")
    if anim == "slide":
        tags.append(f"\\move({x:.1f},{y + px * 1.2:.1f},{x:.1f},{y:.1f},0,{int(ARRIVE * 1000)})\\fad({int(FADE * 1000)},{int(FADE * 1000)})")
    else:
        tags.append(f"\\pos({x:.1f},{y:.1f})")
        if anim == "fade":
            tags.append(f"\\fad({int(FADE * 1000)},{int(FADE * 1000)})")
        elif anim == "pop":
            tags.append("\\fscx40\\fscy40\\t(0,180,\\fscx115\\fscy115)\\t(180,320,\\fscx100\\fscy100)\\fad(0,150)")
    text = str(o["text"]).upper() if o.get("upper") else str(o["text"])
    text = text.replace("\n", "\\N")
    style = "Box" if boxed else "Plain"
    return f"Dialogue: 1,{_ts(float(o['start']))},{_ts(float(o['end']))},{style},,0,0,0,,{{{''.join(tags)}}}{text}"


def build_ass(doc: dict, size: tuple[int, int]) -> str | None:
    """The subtitle file for all the text overlays of an edit, or None when there is no text."""
    items = text_overlays(doc)
    if not items:
        return None
    w, h = size
    margin = int(round(w * 0.04))
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
        "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Plain,Arial,60,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,{margin},{margin},0,1",
        f"Style: Box,Arial,60,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,3,0,0,5,{margin},{margin},0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    return "\n".join(head + [_line(o, size) for o in items]) + "\n"
