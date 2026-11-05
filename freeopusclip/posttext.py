"""Post-ready text for a clip: a short description and hashtags to paste into TikTok, Reels or Shorts."""
from __future__ import annotations

import re
from collections import Counter

from .llm import LLMError
from .titles import EMOJI, clean_phrase, clip_text, shorten

PLATFORMS = {
    "tiktok": {"name": "TikTok", "tags": 5, "cta": "Follow for more."},
    "instagram": {"name": "Instagram Reels", "tags": 8, "cta": "Save this for later."},
    "shorts": {"name": "YouTube Shorts", "tags": 3, "cta": "Subscribe for more."},
}

STOPWORDS = set("""
about above after again against all also always among and any are around because been before being below between both
but can could did does doing down during each even every few for from further get gets getting going got had has have
having her here hers him his how into its just like made make many may might more most much must myself need never
not now off once only other our out over own really right said same she should since some something still such
take than that the their them then there these they thing things think this those through today too under until
very want was way were what when where which while who whom why will with would yeah you your youre theyre dont
doesnt cant didnt isnt thats ive weve its lets okay actually basically literally kind sort gonna going people
""".split())


def keywords(text: str, n: int) -> list[str]:
    """The most repeated meaningful words, as lowercase hashtag candidates."""
    counts: Counter = Counter()
    for raw in re.findall(r"[A-Za-z][A-Za-z']+", text.lower()):
        w = raw.replace("'", "")
        if len(w) >= 4 and w not in STOPWORDS:
            counts[w] += 1
    first_seen = {w: i for i, w in enumerate(dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z']+", text.lower())))}
    ranked = sorted(counts, key=lambda w: (-counts[w], first_seen.get(w, 0)))
    return ranked[:n]


def clean_hashtags(tags, limit: int) -> list[str]:
    """#lowercase, letters and digits only, no repeats, at most `limit`."""
    if isinstance(tags, str):
        tags = re.split(r"[\s,]+", tags)
    out: list[str] = []
    for t in tags if isinstance(tags, (list, tuple)) else []:
        word = re.sub(r"[^0-9a-z]", "", str(t).lower())
        if 2 <= len(word) <= 30 and not word.isdigit() and f"#{word}" not in out:
            out.append(f"#{word}")
        if len(out) >= limit:
            break
    return out


def clean_description(text, max_chars: int = 600) -> str:
    t = EMOJI.sub("", str(text or ""))
    t = re.sub(r"#\w+", "", t)                       # hashtags are kept separately
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:max_chars].rstrip()


def rule_based_post(title: str, hook: str, text: str, platform: str = "tiktok") -> dict:
    """A simple description and hashtags built from the clip's own words (no AI)."""
    plat = PLATFORMS.get(platform, PLATFORMS["tiktok"])
    lead = (hook or "").strip() or (title or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    teaser = next((clean_phrase(s) for s in sentences if clean_phrase(s) and clean_phrase(s).lower().rstrip(".!?") != lead.lower().rstrip(".!?")), "")
    teaser = shorten(teaser, 22, keep_end_punct=True) if teaser else ""
    parts = [p for p in (lead, teaser, plat["cta"]) if p]
    tags = keywords(text, plat["tags"] + 2) or keywords(title or "", plat["tags"])
    if platform == "shorts":
        tags = ["shorts"] + tags
    return {"description": "\n\n".join(clean_description(p, 300) for p in parts),
            "hashtags": clean_hashtags(tags, plat["tags"])}


SYSTEM = ("You write post descriptions and hashtags for short vertical videos. You reply with JSON only.")

PROMPT = """For each clip below write a post for {platform}:
- "description": one to three short, natural sentences that make people want to watch. No emoji, no hashtags. Use only what the clip really says: never invent facts or exaggerate.
- "hashtags": exactly {n} relevant hashtags, lowercase, no spaces, each starting with #. Mix specific topic tags with one or two broader ones.

Clips (what is said in each):
{clips}

Reply with ONLY this JSON:
{{"clips": [{{"id": 0, "description": "...", "hashtags": ["#example"]}}]}}"""


def write_post_text(clips, words: list[dict], llm, platform: str = "tiktok", only: list[int] | None = None,
                    batch: int = 5, log=print) -> dict[int, dict]:
    """Ask the LLM for a description and hashtags per clip. Returns {clip_index: post}.

    Raises LLMError if every request failed; clips the AI skipped are simply missing from the result."""
    plat = PLATFORMS.get(platform, PLATFORMS["tiktok"])
    indexes = list(range(len(clips))) if only is None else [i for i in only if 0 <= i < len(clips)]
    results: dict[int, dict] = {}
    errors: list[Exception] = []
    for start in range(0, len(indexes), batch):
        chunk = indexes[start:start + batch]
        listing = "\n".join(f"[{i}] {clip_text(words, clips[i].start, clips[i].end)[:900]}" for i in chunk)
        try:
            data = llm.complete_json(SYSTEM, PROMPT.format(platform=plat["name"], n=plat["tags"], clips=listing))
        except LLMError as e:
            errors.append(e)
            log(f"  ! couldn't write post text for clips {chunk[0] + 1}-{chunk[-1] + 1}: {e}")
            continue
        rows = data.get("clips", []) if isinstance(data, dict) else data
        for row in rows if isinstance(rows, list) else []:
            try:
                i = int(float(row.get("id")))
            except (AttributeError, TypeError, ValueError):
                continue
            desc = clean_description(row.get("description"))
            tags = clean_hashtags(row.get("hashtags"), plat["tags"])
            if i in chunk and len(desc) >= 10:
                results[i] = {"description": desc, "hashtags": tags}
    if not results and errors:
        raise errors[-1]
    return results
