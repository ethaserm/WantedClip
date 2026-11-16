"""Spot sponsor reads, ads and 'please subscribe' lines in a transcript, so they are never picked as highlights.

Plain rules, no AI and no internet. A single mention of a brand can be genuine content, so an ad is only declared when
there are strong signals ("this video is sponsored by", "use code", "link in the description", ...) or several weaker ones
close together. The ad region is the stretch around those lines."""
from __future__ import annotations

import re

# a few of these together, or any one of the first group, means a sponsor read
STRONG = [
    r"\bsponsor(?:ed|s|ship)?\b", r"\bbrought to you by\b", r"\bpartner(?:ed|ing)? with\b",
    r"\b(?:use|enter|with) (?:the )?(?:promo |discount |coupon )?code\b", r"\bpromo(?:tion(?:al)?)? code\b", r"\bdiscount code\b",
    r"\blinks? (?:is |are )?(?:down )?(?:in|below|on)\b", r"\bin the (?:video )?description\b", r"\bfirst link\b",
    r"\bfree trial\b", r"\b\d{1,3}\s?% (?:off|discount)\b", r"\bpercent off\b", r"\bdays? free\b",
]
BRANDS = [
    r"\bshopify\b", r"\bsquarespace\b", r"\bwix\b", r"\bnord ?vpn\b", r"\bexpress ?vpn\b", r"\bsurfshark\b", r"\braid\b.{0,12}\bshadow\b",
    r"\baudible\b", r"\bskillshare\b", r"\bhello ?fresh\b", r"\bgrammarly\b", r"\bbetter ?help\b", r"\bhoney ?gain\b", r"\bbrilliant\b.{0,20}\b(?:org|learn)",
    r"\bfeastables\b", r"\bprime ?bites?\b", r"\bmanscaped\b", r"\bcanva\b", r"\bnotion\b.{0,15}\b(?:ai|workspace)\b", r"\bkiwico\b", r"\bdashlane\b",
]
WEAK = [
    r"\bcheck (?:it|them|this|that) out\b", r"\bsign up\b", r"\bdownload (?:the|their|it|now)\b", r"\bwebsite\b", r"\bour (?:new )?(?:app|store|product)\b",
    r"\bget (?:started|yours)\b", r"\bgo to [a-z0-9\-]+\.(?:com|org|io|co|net)\b", r"\b[a-z0-9\-]+\.(?:com|io|co)/[a-z0-9\-]+\b",
    r"\bthanks to\b", r"\bfor (?:supporting|sponsoring)\b",
]
# lines asking for likes and subscribes, channel plugs and sign-offs: never a highlight, whatever surrounds them
CTA = [
    r"\b(?:like|subscribe)\b.{0,40}\b(?:subscribe|like|bell|comment|channel)\b", r"\bsmash (?:that )?(?:like|subscribe)\b", r"\bhit (?:the )?bell\b",
    r"\bthanks? for watching\b", r"\bsee you (?:in|next|guys)\b", r"\bin the next video\b", r"\bleave a (?:like|comment)\b",
    r"\b(?:follow|join) (?:me|us) on (?:instagram|twitter|tiktok|discord)\b", r"\bsecond channel\b", r"\bmy other channel\b",
]


def _any(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text, re.I))


def line_signals(text: str) -> tuple[int, int, int]:
    """(strong cues, weak cues, subscribe-style cues) found in one line."""
    return _any(STRONG, text) + _any(BRANDS, text), _any(WEAK, text), _any(CTA, text)


def ad_regions(units: list[dict], lead: float = 8.0, tail: float = 3.0, window: float = 90.0) -> list[tuple[float, float]]:
    """Time ranges (start, end) that look like a sponsor read. units are the transcript lines (dicts with s, e, text)."""
    hits: list[tuple[float, float, int]] = []          # (start, end, weight) of lines that carry a cue
    for u in units:
        strong, weak, _ = line_signals(u["text"])
        weight = 2 * strong + weak
        if weight:
            hits.append((u["s"], u["e"], weight))
    regions: list[tuple[float, float]] = []
    i = 0
    while i < len(hits):
        j = i
        total = hits[i][2]
        while j + 1 < len(hits) and hits[j + 1][0] - hits[i][0] <= window:
            j += 1
            total += hits[j][2]
        has_strong = any(line_signals(u["text"])[0] for u in units if hits[i][0] <= u["s"] <= hits[j][1])
        sponsor_words = any(re.search(r"\bsponsor|brought to you by|promo code|use code|discount code|free trial", u["text"], re.I)
                            for u in units if hits[i][0] <= u["s"] <= hits[j][1])
        if sponsor_words or (has_strong and total >= 3) or total >= 4:
            regions.append((max(0.0, hits[i][0] - lead), hits[j][1] + tail))
            i = j + 1
        else:
            i += 1
    merged: list[tuple[float, float]] = []
    for a, b in sorted(regions):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def overlap_with(regions: list[tuple[float, float]], start: float, end: float) -> float:
    return sum(max(0.0, min(end, b) - max(start, a)) for a, b in regions)


def is_ad(regions: list[tuple[float, float]], start: float, end: float, limit: float = 4.0) -> bool:
    """True if a clip from start to end spends more than `limit` seconds inside a sponsor read."""
    return overlap_with(regions, start, end) > limit


def has_cta(units: list[dict], start: float, end: float) -> bool:
    """True if a line inside the clip asks for likes/subscribes or signs off."""
    return any(line_signals(u["text"])[2] for u in units if u["e"] > start and u["s"] < end)
