"""Find moments by what is said (search), and find more clips after the first pass."""
from __future__ import annotations

import re

from .highlights import Clip, _overlap, _padded_times, build_units, find_highlights, fit_range

MAX_TERMS = 8
NEAR = 14            # words within which all search terms must appear when they aren't said as a phrase
MERGE_S = 6.0        # hits closer than this are shown once


def _norm(text: str) -> str:
    return re.sub(r"[^\w']", "", str(text).lower()).replace("'", "")


def _terms(query: str) -> list[str]:
    return [t for t in (_norm(x) for x in str(query).split()) if t][:MAX_TERMS]


def _same(word: str, term: str) -> bool:
    return word == term or (len(term) >= 4 and word.startswith(term))    # "invest" also finds "investing"


def search_words(words: list[dict], query: str, limit: int = 30, context: int = 7) -> list[dict]:
    """Where is `query` said? Returns [{"start", "end", "before", "match", "after"}] in time order.

    A phrase said in order matches first; if there are none, all the words close together (any order)."""
    terms = _terms(query)
    if not terms or sum(len(t) for t in terms) < 2:
        return []
    norm = [_norm(w["w"]) for w in words]
    spans: list[tuple[int, int]] = []
    n = len(terms)
    for i in range(len(words) - n + 1):
        if all(_same(norm[i + k], terms[k]) for k in range(n)):
            spans.append((i, i + n - 1))
    if not spans and n > 1:
        for i in range(len(words)):
            if not _same(norm[i], terms[0]):
                continue
            hit = [i]
            for t in terms[1:]:
                found = next((j for j in range(max(0, i - NEAR), min(len(words), i + NEAR + 1)) if _same(norm[j], t)), None)
                if found is None:
                    break
                hit.append(found)
            else:
                spans.append((min(hit), max(hit)))
    out: list[dict] = []
    for a, b in sorted(set(spans)):
        if out and words[a]["s"] - out[-1]["start"] < MERGE_S:
            continue
        join = lambda lo, hi: " ".join(w["w"] for w in words[max(0, lo):max(0, hi)])  # noqa: E731
        out.append({"start": words[a]["s"], "end": words[b]["e"], "before": join(a - context, a),
                    "match": join(a, b + 1), "after": join(b + 1, b + 1 + context)})
        if len(out) >= limit:
            break
    return out


def moment_around(words: list[dict], start: float, end: float, min_s: float = 20, max_s: float = 60,
                  total: float = 0.0) -> tuple[float, float]:
    """A clip-sized stretch that starts on a sentence and contains [start, end]."""
    units = build_units(words)
    if not units:
        return max(0.0, start - 2), end + 20
    total = total or units[-1]["e"]
    idx = next((u["id"] for u in units if u["s"] <= start <= u["e"]), None)
    if idx is None:
        idx = min(units, key=lambda u: abs(u["s"] - start))["id"]
    last = next((u["id"] for u in units if u["s"] <= end <= u["e"]), idx)
    fit = fit_range(units, idx, max(idx, last), min_s, max_s)
    if fit is None:
        return max(0.0, start - 2), min(total, start + min_s)
    return _padded_times(units, fit[0], fit[1], total)


def more_clips(words: list[dict], existing: list[Clip], duration: float, n: int, min_s: float, max_s: float,
               llm=None, focus: str = "", log=print, on_progress=None, finder=None, loud=None) -> list[Clip]:
    """Up to n new clips that don't overlap the ones already chosen (best first)."""
    wanted = n + len(existing) + 4          # ask for extra: some will land on top of the existing clips
    candidates = finder(wanted) if finder else find_highlights(words, duration, wanted, min_s, max_s, llm, focus, log=log, on_progress=on_progress, loud=loud)
    fresh: list[Clip] = []
    for c in candidates:
        if all(_overlap(c, x) <= 0.25 * min(c.duration, x.duration) for x in [*existing, *fresh]):
            fresh.append(c)
        if len(fresh) >= n:
            break
    return fresh
