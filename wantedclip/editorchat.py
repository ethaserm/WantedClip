"""Talk to the Editor: you say what you want ("make the captions yellow and bigger"), an AI turns it into changes to the Editor's own settings.

The AI never touches a file or runs anything. It only answers with a short reply and a list of settings to change, and every setting in that
list is checked here (the same checks as the sliders and drop-downs use) before the browser is told about it. Anything that is not a real
setting, or is out of range, is dropped. The browser applies the changes like you had moved the controls yourself, and can undo them.
"""
from __future__ import annotations

import json
import re

from . import watermark
from .captions import CAPTION_FONTS, HOOK_STYLES, SIZE_SCALE, clean_design
from .layout import LIMITS, clean_layout
from .presets import BACKDROPS, CAPTION_STYLES, FORMATS, REFRAMES

TITLE_CHOICES = ("hook", "video", "none")
MAX_MESSAGE = 400
MAX_HISTORY = 6

REFRAME_HELP = {
    "facecam": "game on top, streamer's face below (two panels)", "facecam_up": "face on top, game below (two panels)",
    "player": "zoomed on the player", "action": "follows the action", "face": "follows the face", "auto": "the app chooses",
    "center": "the middle of the picture", "letterbox": "the whole screen with black bars", "fit": "the whole screen with blurred sides",
    "squash": "squeezed tall",
}


def system_prompt() -> str:
    layout_lines = "\n".join(f"  - {k}: {lo} to {hi} (normal {d}). {text}" for k, (lo, hi, d, text) in LIMITS.items())
    return f"""You are the voice control of a video editor that makes vertical clips. The user types what they want changed. You change the editor's settings, nothing else.
Answer with ONE JSON object and nothing more:
{{"reply": "one or two short, friendly sentences saying what you changed, or why you could not", "changes": {{...}}}}

"changes" may only use these settings (leave out everything the user did not ask about):
- "reframe": one of {json.dumps({k: REFRAME_HELP[k] for k in REFRAMES})}
- "format": one of {list(FORMATS)}  (vertical = 9:16, square, portrait = 4:5, wide = 16:9)
- "backdrop": "black" or "blur"  (behind the picture in the whole-screen layouts)
- "caption_style": one of {list(CAPTION_STYLES)}  (none = no captions)
- "title_mode": "hook" (a line from what they say, 3 seconds), "video" (the streamer's name all clip) or "none"
- "watermark_text": the words of the animated watermark (up to 24 characters; "" = the app's own)
- "watermark_pos": a corner ("top-left", "top-right", "bottom-left", "bottom-right") or "x,y" in percent from the left and from the top
- "design": an object, any of:
    "text", "highlight", "outline", "hook_color", "hook_bg": colours as "#RRGGBB" (text = caption words, highlight = the word being spoken, outline = caption outline, hook_color = title words, hook_bg = the title's outline or box). Pick a fitting hex for colour names.
    "font": one of {list(CAPTION_FONTS)}
    "size": caption size, one of {list(SIZE_SCALE)}
    "position": caption place, "bottom", "middle" or "top";  "hook_position": title place, "top" or "middle"
    "hook_style": one of {list(HOOK_STYLES)}  ({"; ".join(f"{k} = {v['label']}" for k, v in HOOK_STYLES.items())})
    "upper": true/false (capital letters);  "highlight_on": true/false (colour the word being spoken)
    "words": 1 to 5 (words on screen at once)
    "caption_y": 5 to 95 (exact height of the captions, % from the top);  "caption_scale": 50 to 200 (percent, 100 = normal)
    "title_y": 3 to 90;  "title_scale": 50 to 200
- "layout": an object of numbers, any of:
{layout_lines}
For "design" and "layout" a value of null puts that one setting back to normal. Use the current values you are given to work out "a bit bigger" or "more to the left": move by a clear step (about 10 to 25 percent of the range), never by a tiny amount.
Which layout numbers matter depends on "reframe": "facecam" and "facecam_up" use the game_* and face_* numbers and "top", "bottom", "gap"; "player", "action", "face", "auto" and "center" use crop_*; "letterbox" and "fit" use picture_*.
You can NOT cut or trim the clip, add stickers or pictures, change the sound or music, or write new captions or titles in this version. If asked, say so in "reply" and leave "changes" empty. If the request is unclear, ask one short question in "reply" and leave "changes" empty.
The user writes in simple English and may be typing fast. Never put anything but the JSON object in your answer."""


def _plain(value, limit: int = 3000) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))[:limit]


def clean_state(raw) -> dict:
    """What the Editor looks like right now, checked, so the AI is told only true things."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {"reframe": "facecam", "format": "vertical", "backdrop": "blur", "caption_style": "pop", "title_mode": "hook"}
    for key, allowed in (("reframe", REFRAMES), ("format", tuple(FORMATS)), ("backdrop", BACKDROPS), ("caption_style", CAPTION_STYLES), ("title_mode", TITLE_CHOICES)):
        if raw.get(key) in allowed:
            out[key] = raw[key]
    out["design"] = clean_design(raw.get("design"))
    out["layout"] = {k: v for k, v in clean_layout(raw.get("layout")).items() if k in LIMITS}
    out["watermark_text"] = watermark.clean_text(raw.get("mark_text", raw.get("watermark_text")))
    out["watermark_pos"] = watermark.clean_pos(raw.get("mark_pos", raw.get("watermark_pos"))) or "top-right"
    return out


def clean_history(raw) -> list[dict]:
    out = []
    for m in (raw if isinstance(raw, list) else [])[-MAX_HISTORY:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("text"), str) and m["text"].strip():
            out.append({"role": m["role"], "text": re.sub(r"\s+", " ", m["text"]).strip()[:MAX_MESSAGE]})
    return out


def clean_message(raw) -> str:
    return re.sub(r"\s+", " ", str(raw or "")).strip()[:MAX_MESSAGE]


def clean_changes(raw) -> dict:
    """The part of the AI's list of changes that is real and in range. design/layout values of None mean "back to normal"."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    for key, allowed in (("reframe", REFRAMES), ("format", tuple(FORMATS)), ("backdrop", BACKDROPS), ("caption_style", CAPTION_STYLES), ("title_mode", TITLE_CHOICES)):
        if raw.get(key) in allowed:
            out[key] = raw[key]
    if isinstance(raw.get("watermark_text"), str):
        out["watermark_text"] = watermark.clean_text(raw["watermark_text"])
    pos = watermark.clean_pos(raw.get("watermark_pos"))
    if pos:
        out["watermark_pos"] = pos
    design = raw.get("design")
    if isinstance(design, dict):
        fixed: dict = {}
        for key, value in design.items():
            if value is None:
                if key in _DESIGN_KEYS:
                    fixed[key] = None
            elif key in _DESIGN_KEYS:
                got = clean_design({key: value})
                if key in got:
                    fixed[key] = got[key]
        if fixed:
            out["design"] = fixed
    layout = raw.get("layout")
    if isinstance(layout, dict):
        fixed = {}
        for key, value in layout.items():
            if key not in LIMITS:
                continue
            if value is None:
                fixed[key] = None
            elif isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
                fixed[key] = clean_layout({key: value}).get(key)           # in range; a value equal to the normal one is not kept by the cleaner, which means "back to normal"
        if fixed:
            out["layout"] = fixed
    return out


_DESIGN_KEYS = {"text", "highlight", "outline", "hook_bg", "hook_color", "font", "size", "position", "hook_position", "hook_style", "upper", "highlight_on",
                "words", "caption_y", "caption_scale", "title_y", "title_scale"}


def ask(llm, message: str, state, history=None) -> dict:
    """{"reply": text, "changes": {...checked...}}. Raises LLMError (from the AI) when it cannot be reached."""
    message = clean_message(message)
    user = ("The editor right now:\n" + _plain(clean_state(state)) +
            ("\n\nThe conversation so far:\n" + "\n".join(f"{m['role']}: {m['text']}" for m in clean_history(history)) if clean_history(history) else "") +
            "\n\nThe user now says:\n" + message)
    raw = llm.complete_json(system_prompt(), user)
    raw = raw if isinstance(raw, dict) else {}
    reply = re.sub(r"\s+", " ", str(raw.get("reply") or "")).strip()[:300]
    changes = clean_changes(raw.get("changes"))
    if not reply:
        reply = "Done." if changes else "I did not understand that. Try saying it another way."
    return {"reply": reply, "changes": changes}
