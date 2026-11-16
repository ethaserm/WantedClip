"""Fix the words in a clip's captions without losing their timing.

The user edits plain text. We line it up with the original timed words (difflib) so that unchanged
words keep their exact timing, changed words take the time of the words they replace, and added or
removed words borrow or give back a little time.
"""
from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher

MIN_WORD = 0.05      # seconds: the shortest a caption word may last
INSERT_WORD = 0.18   # seconds given to each word the user adds


def _norm(word: str) -> str:
    return re.sub(r"[^\w']+", "", word.lower())


def words_text(words: list[dict]) -> str:
    return " ".join(w["w"] for w in words)


def _spread(tokens: list[str], start: float, end: float) -> list[dict]:
    """Spread tokens over [start, end], giving longer words more time."""
    end = max(end, start + MIN_WORD * len(tokens))
    weights = [max(1, len(re.sub(r"\W", "", t))) for t in tokens]
    total, t0, out = sum(weights), start, []
    for tok, wt in zip(tokens, weights):
        dur = (end - start) * wt / total
        out.append({"w": tok, "s": t0, "e": t0 + dur})
        t0 += dur
    return out


def _tidy(words: list[dict]) -> list[dict]:
    """In order, no overlaps, nothing shorter than MIN_WORD, times rounded."""
    out: list[dict] = []
    for w in sorted(words, key=lambda x: x["s"]):
        w = dict(w)
        if out and out[-1]["e"] > w["s"]:
            prev = out[-1]
            if w["s"] - prev["s"] >= MIN_WORD:
                prev["e"] = w["s"]                        # the earlier word ends where this one begins
            else:                                         # ...unless that would squeeze it: then this one starts later
                boundary = prev["s"] + MIN_WORD
                prev["e"] = boundary
                w["s"] = max(w["s"], boundary)
        if w["e"] < w["s"] + MIN_WORD:
            w["e"] = w["s"] + MIN_WORD
        out.append(w)
    for w in out:
        w["s"], w["e"] = round(w["s"], 3), round(w["e"], 3)
    return out


def retime_words(original: list[dict], new_text: str) -> list[dict]:
    """Timed words for `new_text`, based on the timing of `original` (a list of {"w","s","e"})."""
    tokens = new_text.split()
    if not tokens:
        return []
    if not original:
        return _tidy(_spread(tokens, 0.0, INSERT_WORD * len(tokens)))
    a = [_norm(w["w"]) for w in original]
    b = [_norm(t) for t in tokens]
    out: list[dict] = []
    floor = 0.0  # when words were added at the start, the next original word must begin after them
    for op, i1, i2, j1, j2 in SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):  # same word: keep its timing, take the user's spelling and punctuation
                o = original[i1 + k]
                out.append({"w": tokens[j1 + k], "s": max(o["s"], floor), "e": o["e"]})
                floor = 0.0
        elif op == "replace":     # different words in the same place: they share the time of the ones they replace
            out += _spread(tokens[j1:j2], max(original[i1]["s"], floor), original[i2 - 1]["e"])
            floor = 0.0
        elif op == "insert":      # new words: use the gap if there is one, otherwise borrow from a neighbour
            n = j2 - j1
            needed = min(INSERT_WORD * n, 1.5)
            prev_end = out[-1]["e"] if out else None
            next_start = original[i1]["s"] if i1 < len(original) else None
            if prev_end is not None and next_start is not None:
                gap = max(0.0, next_start - prev_end)
                if gap >= needed:
                    s0 = prev_end + (gap - needed) / 2
                else:
                    s0 = max(out[-1]["s"] + MIN_WORD, prev_end - (needed - gap))
                    out[-1]["e"] = s0
            elif prev_end is not None:
                s0 = prev_end
            else:
                s0 = max(0.0, (next_start or 0.0) - needed)
                floor = s0 + needed  # no room before the first word: the first word starts a little later
            out += _spread(tokens[j1:j2], s0, s0 + needed)
        # "delete": the word simply isn't there any more
    return _tidy(out)


def merge_override(transcript: list[dict], override: list[dict], start: float, end: float) -> list[dict]:
    """The transcript with [start, end] replaced by the user's edited words."""
    outside = [w for w in transcript if w["e"] <= start or w["s"] >= end]
    return sorted(outside + [dict(w) for w in override], key=lambda w: w["s"])


def in_range(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["e"] > start and w["s"] < end]


def fingerprint(words: list[dict]) -> str:
    """Short code for an edit, so an exported clip can tell whether its captions changed since."""
    text = "|".join(f"{w['w']}@{w['s']:.2f}" for w in words)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
