"""Post-ready text for a clip: a short description and hashtags to paste into TikTok, Reels or Shorts."""
from __future__ import annotations

import re
from collections import Counter

from .llm import LLMError
from .titles import EMOJI, clean_phrase, clip_text, shorten

PLATFORMS = {
    "tiktok": {"name": "TikTok", "tags": 5, "cta": "Follow for more."},
    "instagram": {"name": "Instagram Reels", "tags": 8, "cta": "Save this for later."},
    "shorts": {"name": "YouTube Shorts", "tags": 4, "cta": "Subscribe for more.", "keywords": 12},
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


def clean_tags(tags, limit: int = 25, max_chars: int = 480) -> list[str]:
    """YouTube 'Tags' (not hashtags): lowercase keywords or short phrases, no # or commas, no repeats, and the whole list
    under YouTube's 500-character limit."""
    if isinstance(tags, str):
        tags = re.split(r"[,\n]+", tags)
    out: list[str] = []
    total = 0
    for t in tags if isinstance(tags, (list, tuple)) else []:
        tag = re.sub(r"\s+", " ", re.sub(r"[#,<>\"]", " ", str(t))).strip().lower()
        if len(tag) < 2 or len(tag) > 40 or tag in out:
            continue
        if total + len(tag) + 1 > max_chars:
            break
        out.append(tag)
        total += len(tag) + 1
        if len(out) >= limit:
            break
    return out


def merge_tags(base, ai, limit: int = 12) -> list[str]:
    """The final tag list: "shorts" first, then the tags you always want (like "gta 6"), then the ones made for this clip."""
    if isinstance(base, str):
        base = re.split(r"[,\n]+", base)
    return clean_tags(["shorts", *(base or []), *(ai or [])], limit)


def clean_title(text, max_chars: int = 100) -> str:
    """A YouTube title: one line, no emoji or hashtags, not longer than YouTube allows."""
    t = EMOJI.sub("", str(text or ""))
    t = re.sub(r"#\w+", "", t)
    t = re.sub(r"\s+", " ", t).strip().strip("\"'“”‘’`").strip()
    return t[:max_chars].rstrip(" ,;:-–—")


def clean_description(text, max_chars: int = 600) -> str:
    t = EMOJI.sub("", str(text or ""))
    t = re.sub(r"#\w+", "", t)                       # hashtags are kept separately
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:max_chars].rstrip()


def post_title_of(title: str, hook: str, lead: str, context: str) -> str:
    from .titles import video_label
    name_words = re.findall(r"[A-Za-z0-9]+", video_label(context) or "")
    t = (title or hook or lead or "").strip()
    return f"{' '.join(name_words[:6])}: {t}" if name_words and t and not t.lower().startswith(" ".join(name_words[:2]).lower()) else t


SHORTS_CTAS = ("Subscribe for more {topic} clips.", "Like and subscribe for more {topic}.",
               "Follow the channel for more {topic} news, trailers and clips.")


def _shorts_description(head: str, context: str, base_tags, clip_title: str) -> str:
    """No-AI description for a Short: what video it is from and where the full video is, then a subscribe line.
    It never copies spoken lines (a trailer's dialogue makes a terrible description)."""
    from .titles import video_label
    label = video_label(context)
    tags = re.split(r"[,\n]+", base_tags) if isinstance(base_tags, str) else list(base_tags or [])
    topic = next((t.strip() for t in tags if t.strip()), "")
    topic = (topic.upper() if len(topic) <= 6 else topic.title()) if topic else ""
    cta = (SHORTS_CTAS[sum(map(ord, clip_title or head)) % len(SHORTS_CTAS)].format(topic=topic) if topic
           else "Subscribe for more clips like this.")
    middle = (f"This clip is from {label}. The full video is on the channel." if label
              else "A short clip, cut for YouTube Shorts. The full video is on the channel.")
    return "\n\n".join(clean_description(p, 300) for p in (head, middle, cta) if p)


def rule_based_post(title: str, hook: str, text: str, platform: str = "tiktok", context: str = "", base_tags="") -> dict:
    """A simple description and hashtags built from the clip's own words (no AI). For Shorts it also gives a title and tags."""
    plat = PLATFORMS.get(platform, PLATFORMS["tiktok"])
    lead = (hook or "").strip() or (title or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    teaser = next((clean_phrase(s) for s in sentences if clean_phrase(s) and clean_phrase(s).lower().rstrip(".!?") != lead.lower().rstrip(".!?")), "")
    teaser = shorten(teaser, 22, keep_end_punct=True) if teaser else ""
    parts = [p for p in (lead, teaser, plat["cta"]) if p]
    tags = keywords(text, plat["tags"] + 2) or keywords(title or "", plat["tags"])
    if platform == "shorts":
        tags = ["shorts"] + tags
    post = {"description": "\n\n".join(clean_description(p, 300) for p in parts),
            "hashtags": clean_hashtags(tags, plat["tags"])}
    if platform == "shorts":
        post["description"] = _shorts_description(post_title_of(title, hook, lead, context), context, base_tags, title)
        from .titles import video_label
        name_words = [w for w in re.findall(r"[A-Za-z0-9]+", video_label(context) or context)]
        phrases = [" ".join(name_words)] if name_words else []
        phrases += [" ".join(name_words[:n]) for n in (2, 3) if len(name_words) >= n]
        ai_like = phrases[:2] + ["youtube shorts"] + keywords(text, 6) + keywords(title or "", 3)
        post["title"] = clean_title(post_title_of(title, hook, lead, context))
        post["tags"] = merge_tags(base_tags, ai_like, plat["keywords"])
    return post


SYSTEM = ("You write post descriptions and hashtags for short vertical videos. You reply with JSON only.")

PROMPT = """For each clip below write a post for {platform}:
- "description": one to three short, natural sentences that make people want to watch. No emoji, no hashtags. Use only what the clip really says: never invent facts or exaggerate.
- "hashtags": exactly {n} relevant hashtags, lowercase, no spaces, each starting with #. Mix specific topic tags with one or two broader ones.

Clips (the clip title and what is said in each):
{clips}

Reply with ONLY this JSON:
{{"clips": [{{"id": 0, "description": "...", "hashtags": ["#example"]}}]}}"""


SHORTS_PROMPT = """{context}For each clip below write the details for a YouTube Short:
- "title": at most 70 characters, specific and clear. It must be relevant to the video the clip comes from: start with that video's short name or subject (for example "GTA 6 Trailer 2: Cops unite, guns arrive"), then say what happens in the clip. No quotes, no emoji, no hashtags, no clickbait lies.
- "description": three or four short, natural sentences. Never paste lines of dialogue as the description: if the clip has little or no speech, describe it from the video name and what the title says. First say which video this clip is from and what is happening in it, then what is in the clip and why it is worth watching, then end with ONE short call to action in your own words (for example asking people to subscribe for more, to like if they want more, or to say what they think in the comments). Vary the call to action. No emoji, no hashtags. Use only what the clip really says or what the video name tells you: never invent facts, dates or leaks.
- "hashtags": exactly {n} relevant hashtags, lowercase, no spaces, each starting with #.
- "tags": {k} YouTube tags: lowercase keywords and short phrases people search for (the game or film, characters, the type of scene, related terms), no # signs, no commas inside a tag. Do not add "shorts".

Clips (the clip title and what is said in each):
{clips}

Reply with ONLY this JSON:
{{"clips": [{{"id": 0, "title": "...", "description": "...", "hashtags": ["#example"], "tags": ["example tag"]}}]}}"""


def _listing_row(i: int, clip, words: list[dict]) -> str:
    said = clip_text(words, clip.start, clip.end)[:900].strip()
    title = (getattr(clip, "title", "") or "").strip()
    return f"[{i}] clip title: {title or '(none)'} | said: {said or '(little or no speech: describe it from the video name and the clip title)'}"


FALLBACK_MODELS = (None, "openai/gpt-oss-20b", "qwen/qwen3-32b")    # free-tier model names change: try a few


def write_post_text_with_fallbacks(clips, words, make, platform: str = "shorts", only=None, log=print,
                                   context: str = "", base_tags="", models=FALLBACK_MODELS) -> dict[int, dict]:
    """write_post_text, but a clip the AI skipped or failed on is retried with the next model. make(model) -> an LLM.
    Raises LLMError only if no model wrote anything at all."""
    indexes = list(range(len(clips))) if only is None else [i for i in only if 0 <= i < len(clips)]
    results: dict[int, dict] = {}
    last: Exception | None = None
    for model in models:
        todo = [i for i in indexes if i not in results]
        if not todo:
            break
        try:
            got = write_post_text(clips, words, make(model), platform=platform, only=todo, log=log, context=context, base_tags=base_tags)
            results.update(got)
        except LLMError as e:
            last = e
            log(f"  (the AI model {model or 'default'} failed: {e}; trying another)")
    if not results and last is not None:
        raise last
    return results


def write_post_text(clips, words: list[dict], llm, platform: str = "tiktok", only: list[int] | None = None,
                    batch: int = 5, log=print, context: str = "", base_tags="") -> dict[int, dict]:
    """Ask the LLM for a description and hashtags per clip (for Shorts also a title and tags). Returns {clip_index: post}.

    context: what the whole video is called. Raises LLMError if every request failed; clips the AI skipped are simply
    missing from the result."""
    plat = PLATFORMS.get(platform, PLATFORMS["tiktok"])
    ctx = f"The whole video is called: {re.sub(chr(10), ' ', context)[:150]}.\n\n" if context.strip() else ""
    indexes = list(range(len(clips))) if only is None else [i for i in only if 0 <= i < len(clips)]
    results: dict[int, dict] = {}
    errors: list[Exception] = []
    for start in range(0, len(indexes), batch):
        chunk = indexes[start:start + batch]
        listing = "\n".join(_listing_row(i, clips[i], words) for i in chunk)
        try:
            if platform == "shorts":
                prompt = SHORTS_PROMPT.format(context=ctx, n=plat["tags"], k=8, clips=listing)
            else:
                prompt = PROMPT.format(platform=plat["name"], n=plat["tags"], clips=listing)
            data = llm.complete_json(SYSTEM, prompt)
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
                if platform == "shorts":
                    title, kw = clean_title(row.get("title")), merge_tags(base_tags, row.get("tags"), plat["keywords"])
                    if title:
                        results[i]["title"] = title
                    if len(kw) > 1:
                        results[i]["tags"] = kw
    if not results and errors:
        raise errors[-1]
    return results
