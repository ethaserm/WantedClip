"""Find the best clip-worthy moments in a transcript.

Two scorers:
  * LLM (Ollama or any OpenAI-compatible API): reads the transcript and picks moments, scoring
    each on hook / flow / value / trend (the same four things Opus Clip says it rates).
  * Heuristic (no LLM needed): scores sliding windows on hook words, speech pace, pauses, etc.

The LLM never sees raw timestamps to copy. It picks line *ids*, and we map them to exact times,
because small local models are bad at copying timestamps but fine at picking line numbers.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field

from .ads import ad_regions, has_cta, is_ad
from .llm import LLMError
from .titles import HOOK_WORDS, make_hook, make_title

SCORE_WEIGHTS = {"hook": 0.35, "flow": 0.25, "value": 0.25, "trend": 0.15}


@dataclass
class Clip:
    start: float
    end: float
    score: float
    title: str = ""
    hook: str = ""
    reason: str = ""
    scores: dict = field(default_factory=dict)
    scorer: str = "llm"

    @property
    def duration(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"], d["end"] = round(self.start, 2), round(self.end, 2)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Clip":
        return cls(
            start=float(d["start"]), end=float(d["end"]), score=float(d.get("score", 0)),
            title=d.get("title", ""), hook=d.get("hook", ""), reason=d.get("reason", ""),
            scores=d.get("scores", {}) or {}, scorer=d.get("scorer", "llm"),
        )


# --------------------------------------------------------------------------- transcript units

def build_units(words: list[dict], max_gap: float = 0.7, max_words: int = 30) -> list[dict]:
    """Group words into sentence-like lines: split at . ? ! , long pauses, or max length."""
    units: list[dict] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        token = w["w"].rstrip("\"')]”’")
        sentence_end = token.endswith((".", "?", "!", "…"))
        gap = words[i + 1]["s"] - w["e"] if i + 1 < len(words) else 999
        if sentence_end or gap > max_gap or len(cur) >= max_words:
            units.append(_unit(cur))
            cur = []
    if cur:
        units.append(_unit(cur))
    for idx, u in enumerate(units):
        u["id"] = idx
    return units


def _unit(ws: list[dict]) -> dict:
    return {"s": ws[0]["s"], "e": ws[-1]["e"], "text": " ".join(w["w"] for w in ws), "n": len(ws)}


def fmt_ts(t: float) -> str:
    t = int(t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# --------------------------------------------------------------------------- range fitting

def fit_range(units: list[dict], a: int, b: int, min_s: float, max_s: float):
    """Adjust unit range [a, b] so its duration is within [min_s, max_s]. None if impossible.

    Clips always start and end on whole transcript lines (never mid-sentence), so with a narrow
    range and long lines an exact fit may not exist; then the bounds are relaxed by ~15%."""
    return _fit_strict(units, a, b, min_s, max_s) or _fit_strict(units, a, b, min_s * 0.85, max_s * 1.15)


def _fit_strict(units: list[dict], a: int, b: int, min_s: float, max_s: float):
    a, b = sorted((a, b))

    def dur(x: int, y: int) -> float:
        return units[y]["e"] - units[x]["s"]

    while dur(a, b) > max_s and b > a:
        b -= 1
    if dur(a, b) > max_s:
        return None
    while dur(a, b) < min_s:
        if b + 1 < len(units) and dur(a, b + 1) <= max_s:
            b += 1
        elif a - 1 >= 0 and dur(a - 1, b) <= max_s:
            a -= 1
        else:
            return None
    return a, b


def _padded_times(units: list[dict], a: int, b: int, total: float) -> tuple[float, float]:
    prev_end = units[a - 1]["e"] if a > 0 else 0.0
    next_start = units[b + 1]["s"] if b + 1 < len(units) else total
    start = units[a]["s"] - min(0.25, max(0.0, (units[a]["s"] - prev_end) / 2))
    end = units[b]["e"] + min(0.4, max(0.0, (next_start - units[b]["e"]) / 2))
    return max(0.0, start), min(total, end) if total else end


# --------------------------------------------------------------------------- LLM scorer

SYSTEM_PROMPT = (
    "You are an expert short-form video editor. You find the most engaging, self-contained "
    "moments in the transcript of a long video so they can be cut into vertical clips for "
    "TikTok, Reels and YouTube Shorts. You reply with JSON only."
)

USER_TEMPLATE = """Below is part of a video transcript. Each line looks like [id|mm:ss] text.

Pick up to {k} clips. Rules:
- A clip is a run of CONSECUTIVE lines from start_id to end_id (inclusive).
- Each clip must last between {min_s} and {max_s} seconds (use the mm:ss times to judge).
- It should open with a strong hook (a bold claim, surprising fact, question, or the start of a story) and must not begin mid-thought.
- It should end on a satisfying payoff or conclusion, and make sense without any other context.
- Skip intros, outros, small talk and filler.
- NEVER pick a sponsor read or advertisement (anything selling a product, app or service, "use code", "link in the description", "free trial", "% off", lines marked [SPONSOR]) or a request to like, subscribe or follow.
- Prefer moments with real stakes, surprise, a reveal, conflict, emotion or a funny reaction over explanations.
- Clips must not overlap.{focus}

Score each clip from 0 to 100 on: hook (how strongly it grabs attention in the first 3 seconds), flow (coherent, well-paced, complete thought), value (insight, entertainment or emotion), trend (shareability and relevance to current topics).

Reply with ONLY this JSON (use {{"clips": []}} if nothing is good):
{{"clips": [{{"start_id": 0, "end_id": 0, "title": "max 8 words", "hook": "on-screen hook text, max 10 words", "reason": "one sentence", "scores": {{"hook": 0, "flow": 0, "value": 0, "trend": 0}}}}]}}

TRANSCRIPT:
{transcript}"""


def combine_scores(scores: dict, fallback: float = 50.0) -> float:
    vals = {}
    for key in SCORE_WEIGHTS:
        try:
            vals[key] = max(0.0, min(100.0, float(scores[key])))
        except (KeyError, TypeError, ValueError):
            pass
    if not vals:
        return fallback
    weight = sum(SCORE_WEIGHTS[k] for k in vals)
    return sum(SCORE_WEIGHTS[k] * v for k, v in vals.items()) / weight


def make_windows(units: list[dict], window_s: float, overlap_s: float) -> list[list[dict]]:
    windows: list[list[dict]] = []
    i = 0
    while i < len(units):
        j = i
        while j + 1 < len(units) and units[j + 1]["e"] - units[i]["s"] <= window_s:
            j += 1
        windows.append(units[i:j + 1])
        if j >= len(units) - 1:
            break
        nxt = next((k for k in range(i + 1, j + 1) if units[k]["s"] >= units[j]["e"] - overlap_s), j)
        i = max(i + 1, nxt)
    return windows


def _as_int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _llm_window(llm, window: list[dict], units: list[dict], total: float, k: int,
                min_s: float, max_s: float, focus: str, regions=()) -> list[Clip]:
    def mark(u):
        return "[SPONSOR] " if any(a <= u["s"] <= b for a, b in regions) else ""
    transcript = "\n".join(f"[{u['id']}|{fmt_ts(u['s'])}] {mark(u)}{u['text']}" for u in window)
    focus_text = f"\n- Prioritise moments about: {focus}" if focus else ""
    user = USER_TEMPLATE.format(k=k, min_s=int(min_s), max_s=int(max_s), focus=focus_text,
                                transcript=transcript)
    data = llm.complete_json(SYSTEM_PROMPT, user)
    raw = data.get("clips", []) if isinstance(data, dict) else data
    lo, hi = window[0]["id"], window[-1]["id"]
    clips: list[Clip] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        a, b = _as_int(item.get("start_id")), _as_int(item.get("end_id"))
        if a is None or b is None or not (lo <= a <= hi and lo <= b <= hi):
            continue
        fitted = fit_range(units, a, b, min_s, max_s)
        if fitted is None:
            continue
        start, end = _padded_times(units, fitted[0], fitted[1], total)
        scores = item.get("scores") if isinstance(item.get("scores"), dict) else {}
        clips.append(Clip(
            start=start, end=end, score=round(combine_scores(scores), 1),
            title=str(item.get("title") or "")[:90], hook=str(item.get("hook") or "")[:90],
            reason=str(item.get("reason") or "")[:300], scores=scores, scorer="llm",
        ))
    return clips


# --------------------------------------------------------------------------- heuristic scorer

# HOOK_WORDS lives in titles.py
BAD_STARTS = {"and", "but", "so", "because", "which", "then", "or", "also", "that"}


def heuristic_clips(units: list[dict], total: float, min_s: float, max_s: float) -> list[Clip]:
    target = min(max_s, max(min_s, (min_s + max_s) / 2))
    out: list[Clip] = []
    for a in range(len(units)):
        b = a
        while b + 1 < len(units) and units[b]["e"] - units[a]["s"] < target:
            b += 1
        fitted = fit_range(units, a, b, min_s, max_s)
        if fitted is None:
            continue
        a2, b2 = fitted
        span = units[a2:b2 + 1]
        text = " ".join(u["text"] for u in span)
        dur = span[-1]["e"] - span[0]["s"]
        words = sum(u["n"] for u in span)
        wps = words / dur if dur else 0
        density = 1 - min(1.0, abs(wps - 3.0) / 2.0)
        spoken = sum(u["e"] - u["s"] for u in span)
        silence = max(0.0, 1 - spoken / dur) if dur else 1.0
        opening = " ".join(u["text"] for u in span[:2]).lower()
        hook = 0.3 + (0.4 if "?" in span[0]["text"] else 0) + (
            0.3 if any(re.sub(r"\W", "", t) in HOOK_WORDS for t in opening.split()) or re.search(r"\d", opening) else 0)
        emph = min(1.0, (text.count("!") + text.count("?")) / 4)
        first = re.sub(r"\W", "", span[0]["text"].split()[0].lower())
        penalty = (0.15 if first in BAD_STARTS else 0) + (
            0.1 if not span[-1]["text"].rstrip("\"'”’").endswith((".", "?", "!")) else 0)
        raw = 0.35 * min(1.0, hook) + 0.25 * density + 0.2 * emph + 0.2 * (1 - silence) - penalty
        start, end = _padded_times(units, a2, b2, total)
        texts = [u["text"] for u in span]
        out.append(Clip(
            start=start, end=end, score=round(100 * max(0.0, min(1.0, raw)), 1),
            title=make_title(texts) or "Clip", hook=make_hook(texts),
            reason="Heuristic: hook words, pace, pauses and punctuation (no LLM used).",
            scores={}, scorer="heuristic",
        ))
    return out


# --------------------------------------------------------------------------- selection

def _overlap(a: Clip, b: Clip) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


def pick_top(clips: list[Clip], n: int, max_overlap: float = 0.25) -> list[Clip]:
    chosen: list[Clip] = []
    for c in sorted(clips, key=lambda c: -c.score):
        if all(_overlap(c, x) <= max_overlap * min(c.duration, x.duration) for x in chosen):
            chosen.append(c)
        if len(chosen) >= n:
            break
    return chosen


def calibrate(chosen: list[Clip], pool: list[Clip]) -> list[Clip]:
    """Turn raw picker scores into a rating that means something: how this clip compares with everything that was
    considered. The best moment of a video lands around 90+, an average candidate around 60, so ratings no longer
    bunch up at 45-55 (heuristic) or 85-95 (AI). The order of the clips never changes."""
    raws = sorted(c.score for c in pool) or [0.0]
    for c in chosen:
        below = sum(1 for r in raws if r < c.score) + 0.5 * sum(1 for r in raws if r == c.score)
        pct = below / len(raws)
        c.scores = {**c.scores, "raw": round(c.score)}
        c.score = round(max(1.0, min(99.0, 42 + 52 * (0.7 * pct + 0.3 * c.score / 100.0))), 1)
    return chosen


def energy_of(loud: list[float], start: float, end: float) -> float:
    """How loud a stretch is compared with the whole video, from 0 (quiet) to 1 (the loudest parts)."""
    sec = [x for x in loud[int(start):int(end) + 1]]
    if len(loud) < 10 or not sec:
        return 0.5
    ranked = sorted(loud)
    lo, hi = ranked[int(0.10 * (len(ranked) - 1))], ranked[int(0.95 * (len(ranked) - 1))]
    if hi - lo < 1e-6:
        return 0.5
    return max(0.0, min(1.0, (sum(sec) / len(sec) - lo) / (hi - lo)))


def screen_and_boost(clips: list[Clip], units: list[dict], regions, loud: list[float] | None, log=print) -> list[Clip]:
    """Drop clips that sit in a sponsor read or ask for subscribes; nudge loud, energetic moments up (up to +12 points)."""
    kept: list[Clip] = []
    dropped = 0
    for c in clips:
        if is_ad(regions, c.start, c.end) or has_cta(units, c.start, c.end):
            dropped += 1
            continue
        if loud:
            e = energy_of(loud, c.start, c.end)
            c.score = round(min(100.0, 0.88 * c.score + 12 * e), 1)
            c.scores = {**c.scores, "energy": round(100 * e)}
            if e >= 0.75 and "loud" not in c.reason.lower():
                c.reason = (c.reason + " Loud, energetic stretch.").strip()
        kept.append(c)
    if dropped:
        log(f"  skipped {dropped} candidate(s) that were sponsor reads or subscribe requests")
    return kept


def find_highlights(words: list[dict], duration: float, n: int = 5, min_s: float = 20,
                    max_s: float = 60, llm=None, focus: str = "", window_s: float = 480,
                    overlap_s: float = 45, log=print, on_progress=None, loud: list[float] | None = None) -> list[Clip]:
    if not words:
        return []
    units = build_units(words)
    total = duration or units[-1]["e"]
    regions = ad_regions(units)
    if regions:
        log(f"  found {len(regions)} sponsor read(s) to avoid: " + ", ".join(f"{fmt_ts(a)}-{fmt_ts(b)}" for a, b in regions))

    if llm is not None:
        windows = make_windows(units, window_s, overlap_s)
        per_window = max(3, min(7, math.ceil(2 * n / len(windows)) + 1))      # a little extra: some picks may be thrown out
        found: list[Clip] = []
        failures = 0
        for i, win in enumerate(windows, 1):
            if on_progress:
                on_progress((i - 1) / len(windows))
            log(f"  asking {llm.name} about part {i}/{len(windows)}...")
            try:
                found += _llm_window(llm, win, units, total, per_window, min_s, max_s, focus, regions)
            except LLMError as e:
                failures += 1
                log(f"  ! LLM problem on part {i}: {e}")
        if on_progress:
            on_progress(1.0)
        found = screen_and_boost(found, units, regions, loud, log)
        if found:
            return calibrate(pick_top(found, n), found)
        log("  LLM gave no usable clips" + (f" ({failures} errors)" if failures else "")
            + "; falling back to the heuristic scorer.")

    pool = screen_and_boost(heuristic_clips(units, total, min_s, max_s), units, regions, loud, log)
    return calibrate(pick_top(pool, n), pool)
