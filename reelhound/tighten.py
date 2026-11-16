"""Tighten a clip: cut "um"/"uh" sounds and shorten long pauses, keeping picture, sound and captions in sync.

The plan is a list of (start, end) pieces of the original video to keep, in order. Everything between
the pieces is dropped. Piece edges sit on the video's frame grid so picture and sound stay exactly
the same length.
"""
from __future__ import annotations

import re

from .captions import clip_words

# Pure hesitation sounds only. Real words ("like", "you know", "ah!") are never touched.
FILLERS = frozenset("um umm ummm uh uhh uhhh uhm uhhm er erm hmm hmmm hm mm mmm".split())

# level -> (a pause longer than this many seconds is shortened, air left on each side of a cut)
LEVELS = {"natural": (0.80, 0.20), "tight": (0.45, 0.13)}
TIGHTEN = ("off", *LEVELS)

PAD = 0.03          # extra margin around a filler sound that is cut out
MIN_CUT = 0.10      # cuts shorter than this are not worth the jump
MIN_TOTAL = 0.25    # if less than this would be removed, leave the clip alone
MAX_PIECES = 60     # keeps the ffmpeg command a sane size; only the biggest cuts are kept


def is_filler(word: dict) -> bool:
    return re.sub(r"[^a-z]", "", str(word.get("w", "")).lower()) in FILLERS


def _snap(t: float, start: float, fps: float) -> float:
    return start + round((t - start) * fps) / fps


def _gap_cut(g0: float, g1: float, fillers: list[dict], max_pause: float, side: float,
             open_left: bool = False, open_right: bool = False):
    """Which part of the silence/filler region [g0, g1] to remove, or None.

    open_left / open_right: the region touches the start / end of the clip (no speech on that side)."""
    length = g1 - g0
    if length <= 0:
        return None
    need = (open_left or open_right) and length > side + MIN_CUT
    if not (fillers or need or length > max_pause):
        return None
    lo = g0 if open_left else g0 + side
    hi = g1 if open_right else g1 - side
    if fillers:                                    # the whole filler sound has to go
        lo = min(lo, fillers[0]["s"] - PAD)
        hi = max(hi, fillers[-1]["e"] + PAD)
    lo = max(lo, g0 if open_left else g0 + 0.04)
    hi = min(hi, g1 if open_right else g1 - 0.04)
    return (lo, hi) if hi - lo >= MIN_CUT else None


def plan_segments(words: list[dict], start: float, end: float, level: str = "natural",
                  fps: float = 30) -> list[tuple[float, float]]:
    """The pieces of [start, end] to keep. A single (start, end) piece means nothing is cut."""
    whole = [(start, end)]
    if level not in LEVELS or end - start < 2:
        return whole
    max_pause, side = LEVELS[level]
    inside = [w for w in words if w["e"] > start and w["s"] < end]
    speech = [w for w in inside if not is_filler(w)]
    if not speech:
        return whole
    fillers = [w for w in inside if is_filler(w)]

    def between(a, b):
        return [f for f in fillers if f["s"] >= a - 0.02 and f["e"] <= b + 0.02]

    cuts = []
    first, last = speech[0], speech[-1]
    c = _gap_cut(start, max(start, first["s"]), between(start, first["s"]), max_pause, side, open_left=True)
    if c:
        cuts.append(c)
    for a, b in zip(speech, speech[1:]):
        c = _gap_cut(a["e"], b["s"], between(a["e"], b["s"]), max_pause, side)
        if c:
            cuts.append(c)
    c = _gap_cut(min(end, last["e"]), end, between(last["e"], end), max_pause, side, open_right=True)
    if c:
        cuts.append(c)

    cuts = [(max(start, a), min(end, b)) for a, b in cuts]
    cuts = [(_snap(a, start, fps), _snap(b, start, fps)) for a, b in cuts]
    cuts = sorted((a, b) for a, b in cuts if b - a >= 1.5 / fps)
    if len(cuts) > MAX_PIECES - 1:
        biggest = sorted(cuts, key=lambda x: x[0] - x[1])[:MAX_PIECES - 1]
        cuts = sorted(biggest)
    if sum(b - a for a, b in cuts) < MIN_TOTAL:
        return whole

    pieces, pos = [], start
    for a, b in cuts:
        if a - pos >= 1.5 / fps:
            pieces.append((pos, a))
        pos = max(pos, b)
    if end - pos >= 1.5 / fps:
        pieces.append((pos, end))
    kept = sum(b - a for a, b in pieces)
    return pieces if pieces and kept >= 1.0 else whole


def kept_seconds(pieces: list[tuple[float, float]]) -> float:
    return sum(b - a for a, b in pieces)


def words_on_cut_timeline(words: list[dict], pieces: list[tuple[float, float]]) -> list[dict]:
    """Caption words for the tightened clip: times counted from 0 on the shortened timeline.

    Filler sounds are dropped (they are not in the video any more). A word that straddles a cut goes
    with the piece that holds most of it; one that is mostly cut away is dropped."""
    offsets, total = [], 0.0
    for a, b in pieces:
        offsets.append(total)
        total += b - a
    lo, hi = pieces[0][0], pieces[-1][1]
    out = []
    for w in words:
        if w["e"] <= lo or w["s"] >= hi or is_filler(w):
            continue
        best, best_overlap = None, 0.0
        for k, (a, b) in enumerate(pieces):
            overlap = min(w["e"], b) - max(w["s"], a)
            if overlap > best_overlap:
                best, best_overlap = k, overlap
        if best is None or best_overlap < 0.5 * (w["e"] - w["s"]):
            continue
        a, b = pieces[best]
        s, e = max(w["s"], a), min(w["e"], b)
        out.append({"w": w["w"], "s": offsets[best] + s - a, "e": offsets[best] + e - a})
    return out


def caption_timeline(words: list[dict], start: float, end: float, level: str = "off",
                     fps: float = 30) -> tuple[list[tuple[float, float]], list[dict], float]:
    """(pieces kept, caption words counted from 0 on the exported video, exported length in seconds).

    The renderer, the .srt/.vtt files and anything else that must match the exported video use this."""
    pieces = plan_segments(words, start, end, level, fps)
    if len(pieces) > 1 or pieces[0] != (start, end):
        return pieces, words_on_cut_timeline(words, pieces), kept_seconds(pieces)
    return pieces, clip_words(words, start, end), end - start
