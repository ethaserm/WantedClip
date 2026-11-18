"""Short, clean titles and hook lines for clips: rule-based (no AI) or written by an LLM."""
from __future__ import annotations

import re

from .llm import LLMError

HOOK_WORDS = {
    "secret", "never", "always", "mistake", "truth", "why", "how", "nobody", "biggest", "worst",
    "best", "crazy", "insane", "stop", "actually", "wrong", "everyone", "problem", "money",
    "free", "believe", "shocking", "learned", "story", "imagine", "listen", "surprising",
}

# words that make a phrase sound cut off when it ends on them ("... and the")
WEAK_END = {
    "a", "an", "the", "and", "or", "but", "so", "to", "of", "in", "on", "for", "with", "that", "which",
    "is", "are", "was", "were", "it", "this", "at", "as", "by", "from", "if", "than", "then", "because",
    "my", "your", "our", "their", "his", "her", "its", "i", "we", "you", "they", "he", "she", "be", "been",
    "about", "into", "onto", "over", "under", "after", "before", "while", "when", "where", "what", "who",
    "how", "also", "just", "very", "really", "would", "could", "should", "will", "can", "do", "does", "did",
    "have", "has", "had", "not", "no", "up", "out", "all", "some", "any", "more", "most",
}
FILLER_START = re.compile(
    r"^(?:(?:so|and|but|well|okay|ok|um|uh|like|yeah|right|now|then|anyway|alright|basically|actually|"
    r"you know|i mean)\b[,\s]*)+", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")


# --------------------------------------------------------------------------- rule-based

def clean_phrase(text: str) -> str:
    """Collapse spaces, drop leading filler ("so, um, ..."), capitalise the first letter."""
    t = re.sub(r"\s+", " ", text or "").strip()
    t = FILLER_START.sub("", t).strip()
    if not re.search(r"\w", t):  # nothing left but punctuation ("Okay." -> ".")
        return ""
    return t[:1].upper() + t[1:]


def shorten(text: str, max_words: int, keep_end_punct: bool = False) -> str:
    """Cut to at most max_words without ending on a dangling word like 'and' or 'the'."""
    words = text.split()
    truncated = len(words) > max_words
    if truncated:
        cut = None
        for i in range(max_words - 1, max(3, max_words // 2) - 1, -1):  # prefer a clause break in the window
            if words[i].endswith((",", ";", ":", "—")):
                cut = i + 1
                break
        words = words[:cut or max_words]
    if words and (truncated or not words[-1].endswith((".", "!", "?"))):  # cut off, or never finished
        while len(words) > 3 and words[-1].lower().strip(",;:.!?\"'") in WEAK_END:
            words.pop()
    out = " ".join(words).rstrip(",;:—-– ")
    return out if keep_end_punct else out.rstrip(".!?")


def _hookiness(text: str) -> float:
    lower = text.lower()
    n = len(text.split())
    score = (2.0 if "?" in text else 0) + (1.0 if re.search(r"\d", text) else 0)
    score += 1.0 if any(re.sub(r"\W", "", w) in HOOK_WORDS for w in lower.split()) else 0
    score += 0.5 if 5 <= n <= 14 else 0
    return score


def make_hook(unit_texts: list[str]) -> str:
    """The strongest of the opening sentences, trimmed to about 10 words."""
    candidates = [clean_phrase(t) for t in unit_texts[:3] if clean_phrase(t)]
    if not candidates:
        return ""
    best = max(candidates, key=_hookiness) if any(_hookiness(c) for c in candidates) else candidates[0]
    return shorten(best, 10, keep_end_punct=True)


def make_title(unit_texts: list[str]) -> str:
    """A short, plain title (3 to 8 words, no end punctuation) from the opening of the clip."""
    phrases = [p for p in (clean_phrase(t) for t in unit_texts[:4]) if p]
    for p in phrases:  # the first sentence with enough words to mean something
        if len(p.split()) >= 3:
            return shorten(p, 8)
    return shorten(phrases[0], 8) if phrases else ""


# --------------------------------------------------------------------------- the video's own name

_NOISE_BRACKETS = re.compile(
    r"[\(\[\{][^\)\]\}]*\b(official|hd|4k|8k|uhd|hq|full|video|audio|lyrics?|clip|reupload|remastered|subtitled|eng(?:lish)?|sub)\b[^\)\]\}]*[\)\]\}]",
    re.I)
_PLACEHOLDERS = {"", "untitled video", "video from link", "video"}


def speech_bounds(words: list[dict], start: float, end: float, lead: float = 2.5, tail: float = 2.0, min_len: float = 15.0,
                  max_trim: float = 0.4) -> tuple[float, float]:
    """Cut a clip to where the talking is: from a moment before the first word to a moment after the last one, so it does not open and end on
    dead air. It never makes the clip shorter than `min_len`, never takes off more than `max_trim` of it, and leaves it alone when there is
    hardly any speech (a clip of pure gameplay)."""
    inside = [w for w in words if float(w["e"]) > start and float(w["s"]) < end]
    if len(inside) < 6:
        return start, end
    first, last = float(inside[0]["s"]), float(inside[-1]["e"])
    new_start, new_end = max(start, first - lead), min(end, last + tail)
    total = end - start
    need = max(min(min_len, total), (1.0 - max_trim) * total)
    if new_end - new_start < need:                                     # too much would go: give the time back, evenly on both sides
        extra = (need - (new_end - new_start)) / 2
        new_start, new_end = max(start, new_start - extra), min(end, new_end + extra)
        short = need - (new_end - new_start)
        if short > 0:
            new_start, new_end = max(start, new_start - short), min(end, new_end + short)
    return round(new_start, 2), round(new_end, 2)


def video_label(name: str, max_chars: int = 32) -> str:
    """A short on-screen name from a video's title or file name, e.g.
    "Grand Theft Auto VI Trailer 1 | Rockstar Games [4K]" -> "GTA VI Trailer 1". Empty when there is no real name."""
    t = re.sub(r"\.(mp4|mkv|mov|webm|avi|m4v)$", "", str(name or "").strip(), flags=re.I)
    t = re.sub(r"[_]+", " ", t)
    t = re.sub(r"\(\s*(?:part\s*\d+|before you joined)\s*\)", " ", t, flags=re.I)         # "(part 3)" of a stream recording is for you, not for viewers
    t = _NOISE_BRACKETS.sub(" ", t)
    t = EMOJI.sub("", t)
    t = re.split(r"\s+[|\u2013\u2014\u2022]\s+|\s+-\s+(?=[A-Z])", t)[0] if len(t) > max_chars else t
    t = re.sub(r"\bGrand Theft Auto\b", "GTA", t, flags=re.I)
    t = re.sub(r"[#@]\w+", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -|:.,")
    if t.lower() in _PLACEHOLDERS:
        return ""
    if len(t) > max_chars:
        cut = t[:max_chars].rsplit(" ", 1)[0] if " " in t[:max_chars] else t[:max_chars]
        t = cut.rstrip(" -|:.,")
    return t


# --------------------------------------------------------------------------- written by an LLM

SYSTEM = ("You write titles and on-screen hook lines for short vertical videos (TikTok, Reels, YouTube Shorts). "
          "You reply with JSON only.")

PROMPT = """For each clip below write:
- "title": 3 to 8 words. Specific and clear: it says what the clip is about. Sentence case. No quotes, no emoji, no hashtags, no trailing punctuation.
- "hook": one punchy line of at most 10 words, shown on screen during the first 3 seconds to make people keep watching. A bold claim, a surprising fact, or a question the clip answers. Use only what the clip really says: never invent facts or exaggerate. No emoji, no hashtags.

{context}Clips (each is the start of what is said in the clip):
{clips}

Reply with ONLY this JSON:
{{"clips": [{{"id": 0, "title": "...", "hook": "..."}}]}}"""


def clip_text(words: list[dict], start: float, end: float) -> str:
    return " ".join(w["w"] for w in words if w["e"] > start and w["s"] < end)


def clean_written(text, max_words: int, end_punct_ok: bool) -> str:
    """Make an LLM's line safe to put on a video: no quotes, hashtags, emoji or runaway length."""
    t = EMOJI.sub("", str(text or ""))
    t = re.sub(r"[#@]\w+", "", t)
    t = re.sub(r"\s+", " ", t).strip().strip("\"'“”‘’`").strip()
    t = " ".join(t.split()[:max_words]).rstrip(",;:—-– ")
    t = re.sub(r"(\.{2,}|…)$", "", t).rstrip()
    return t if end_punct_ok else t.rstrip(".!?")


def polish_text(clips, words: list[dict], llm, only: list[int] | None = None, batch: int = 6,
                log=print, context: str = "") -> int:
    """Ask the LLM for a better title and hook for each clip. Returns how many clips were updated.

    context: what the whole video is called (it helps the titles fit, e.g. a trailer).
    Raises LLMError if nothing worked at all. Clips whose answer is empty keep their old text."""
    indexes = list(range(len(clips))) if only is None else [i for i in only if 0 <= i < len(clips)]
    ctx = (f"The whole video is called: {re.sub(chr(10), ' ', context)[:150]}. Every title must be relevant to this video: "
           f"start it with the video's short name or subject (for example \"GTA 6 Trailer 2: Cops unite\"), then say what happens. "
           f"Keep titles under 70 characters.\n\n") if context.strip() else ""
    updated, errors = 0, []
    for start in range(0, len(indexes), batch):
        chunk = indexes[start:start + batch]
        listing = "\n".join(
            f"[{i}] {clip_text(words, clips[i].start, clips[i].end)[:1000]}" for i in chunk)
        try:
            data = llm.complete_json(SYSTEM, PROMPT.format(clips=listing, context=ctx))
        except LLMError as e:
            errors.append(e)
            log(f"  ! couldn't write titles for clips {chunk[0] + 1}-{chunk[-1] + 1}: {e}")
            continue
        rows = data.get("clips", []) if isinstance(data, dict) else data
        for row in rows if isinstance(rows, list) else []:
            try:
                i = int(float(row.get("id")))
            except (AttributeError, TypeError, ValueError):
                continue
            if i not in chunk:
                continue
            title = clean_written(row.get("title"), 13 if ctx else 9, end_punct_ok=False)
            hook = clean_written(row.get("hook"), 12, end_punct_ok=True)
            if len(title) >= 3:
                clips[i].title = title[:70] if ctx else title[:90]
                updated += 1
            if len(hook) >= 3:
                clips[i].hook = hook[:90]
    if updated == 0 and errors:
        raise errors[-1]
    return updated
