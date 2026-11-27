"""Captions in the video editor: lines of words with times on the finished video's own time line.

A line is a phrase that was said (or that you typed): its words, each with the time it starts and ends when they are known from listening to
the speech. If you change a line's words the times are spread evenly over the line instead. The look (the same three styles as the clips the app
makes by itself, and the same fonts, sizes, places and colours) belongs to the whole edit and is drawn by the app's own caption engine, so a clip
captioned here looks like one captioned automatically.
"""
from __future__ import annotations

import re
import secrets

from . import captions as _captions
from . import editdoc

STYLES = ("pop", "green", "minimal")
MAX_LINES = 800
MAX_TEXT = 200
LINE_RE = re.compile(r"k[0-9a-f]{6}")


def _text(v) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[{}\\<>\x00-\x1f]", "", str(v or ""))).strip()[:MAX_TEXT]


def _num(v, lo: float, hi: float, default: float) -> float:
    return editdoc._num(v, lo, hi, default)


def clean_words(raw, text: str, start: float, end: float) -> list[dict] | None:
    """The timed words of a line, kept only when they really are the line's words (same words, same order, times that fit)."""
    tokens = text.split()
    if not isinstance(raw, list) or len(raw) != len(tokens):
        return None
    out = []
    for tok, w in zip(tokens, raw):
        if not isinstance(w, dict) or _text(w.get("w")) != tok:
            return None
        s, e = _num(w.get("s"), start - 0.05, end + 0.05, start), _num(w.get("e"), start - 0.05, end + 0.05, end)
        out.append({"w": tok, "s": round(max(0.0, s), 3), "e": round(max(s + 0.02, e), 3)})
    return out


def clean_lines(raw) -> list[dict]:
    out: list[dict] = []
    seen: set = set()
    for ln in (raw if isinstance(raw, list) else [])[:MAX_LINES]:
        if not isinstance(ln, dict):
            continue
        text = _text(ln.get("text"))
        if not text:
            continue
        start = _num(ln.get("start"), 0.0, 21600.0, 0.0)
        end = _num(ln.get("end"), start + editdoc.MIN_LEN, start + 60.0, start + 2.0)
        lid = ln["id"] if isinstance(ln.get("id"), str) and LINE_RE.fullmatch(ln["id"]) and ln["id"] not in seen else "k" + secrets.token_hex(3)
        seen.add(lid)
        item = {"id": lid, "start": round(start, 3), "end": round(end, 3), "text": text}
        words = clean_words(ln.get("words"), text, start, end)
        if words:
            item["words"] = words
        out.append(item)
    return sorted(out, key=lambda x: (x["start"], x["end"]))


def clean_captions(raw) -> dict:
    """The captions from the browser: the lines, which of the three styles, and the design (fonts, colours... checked like everywhere else)."""
    raw = raw if isinstance(raw, dict) else {}
    return {"on": raw["on"] if isinstance(raw.get("on"), bool) else True, "style": raw["style"] if raw.get("style") in STYLES else "pop",
            "design": _captions.clean_design(raw.get("design")), "lines": clean_lines(raw.get("lines"))}


def line_words(line: dict) -> list[dict]:
    """[{w, s, e}] of one line: the times from listening when they are known, otherwise the words spread evenly over the line."""
    if line.get("words"):
        return [dict(w) for w in line["words"]]
    tokens = line["text"].split()
    span = (line["end"] - line["start"]) / max(1, len(tokens))
    return [{"w": t, "s": round(line["start"] + i * span, 3), "e": round(line["start"] + (i + 1) * span, 3)} for i, t in enumerate(tokens)]


def all_words(captions: dict) -> list[dict]:
    words: list[dict] = []
    for line in (captions or {}).get("lines") or []:
        words += line_words(line)
    return sorted(words, key=lambda w: (w["s"], w["e"]))


def lines_from_words(words: list[dict], max_words: int = 7, max_chars: int = 42, pause: float = 0.6, max_seconds: float = 4.0) -> list[dict]:
    """Phrases from a list of timed words: a new line after the end of a sentence, a pause, or when it gets too long."""
    out: list[dict] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x["w"]) for x in cur) + len(cur) - 1
        end_of_sentence = w["w"].rstrip("\"')”’").endswith((".", "?", "!", "…"))
        if (nxt is None or end_of_sentence or len(cur) >= max_words or nxt["s"] - w["e"] > pause or chars + 1 + len(nxt["w"]) > max_chars or nxt["e"] - cur[0]["s"] > max_seconds):
            out.append({"id": "k" + secrets.token_hex(3), "start": round(cur[0]["s"], 3), "end": round(cur[-1]["e"] + 0.15, 3), "text": " ".join(x["w"] for x in cur),
                        "words": [{"w": x["w"], "s": round(x["s"], 3), "e": round(x["e"], 3)} for x in cur]})
            cur = []
    return clean_lines(out)


def build_ass(doc: dict, size: tuple[int, int]) -> str | None:
    """The subtitle file for the captions of an edit, drawn by the same engine as the app's own captions. None when there are none (or they are switched off)."""
    caps = doc.get("captions") or {}
    if not caps.get("on", True) or not caps.get("lines"):
        return None
    total = editdoc.duration(doc)
    words = [w for w in all_words(caps) if w["s"] < total]
    if total <= 0 or not words:
        return None
    return _captions.build_ass(words, total, size, caps.get("style", "pop"), "Arial", design=caps.get("design"))
