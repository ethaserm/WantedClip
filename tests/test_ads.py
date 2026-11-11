"""Sponsor reads and subscribe requests are never picked as highlights, and loud moments are favoured."""
import pytest

from freeopusclip import highlights as H
from freeopusclip.ads import ad_regions, has_cta, is_ad, line_signals
from freeopusclip.highlights import Clip, build_units, find_highlights, screen_and_boost

STORY = ("I never thought this would happen to me. Last week I lost everything I owned in one single night. "
         "Why did nobody warn me about the biggest mistake of my life? Then I opened the door and the truth was shocking.")
SPONSOR = ("This video is sponsored by Shopify. Shopify lets anyone sell online and start a free trial today. "
           "Use code MONEY at the link in the description to get thirty percent off. Go to shopify.com/money and sign up now.")


def words_for(parts, wps=2.5):
    """Words with timestamps: each part is (text, seconds of audio)."""
    out, t = [], 0.0
    for text, secs in parts:
        toks = text.split()
        step = secs / len(toks)
        for w in toks:
            out.append({"w": w, "s": round(t, 3), "e": round(t + step * 0.9, 3)})
            t += step
        t += 1.0
    return out


FILLER = "We walked on and talked about the weather and the plan for later in the day."


def test_a_sponsor_read_is_spotted_but_a_single_brand_mention_is_not():
    units = build_units(words_for([(FILLER, 20), (SPONSOR, 40), (FILLER, 20)]))
    regions = ad_regions(units)
    assert len(regions) == 1 and regions[0][0] < 25 and regions[0][1] > 55
    plain = build_units(words_for([("I started my first store on Shopify when I was young and it was hard work.", 10), (FILLER, 20)]))
    assert ad_regions(plain) == []                                          # a genuine mention is not an ad
    assert line_signals("Use code MONEY at the link in the description")[0] >= 2
    assert has_cta(build_units(words_for([("Smash that like button and subscribe to the channel.", 5)])), 0, 10)
    assert not has_cta(build_units(words_for([(FILLER, 10)])), 0, 10)


def test_the_simple_scorer_no_longer_picks_the_sponsor_read():
    words = words_for([(FILLER, 40), (SPONSOR, 40), (STORY, 40), (FILLER, 40)])
    ad_start = 41.0
    for scorer_clip in find_highlights(words, 0, n=2, min_s=15, max_s=35):
        assert not (scorer_clip.start < ad_start + 38 and scorer_clip.end > ad_start + 3), scorer_clip.to_dict()


class FakeLLM:
    name = "fake"

    def __init__(self, picks):
        self.picks, self.prompts = picks, []

    def ensure_ready(self): pass

    def complete_json(self, system, user):
        self.prompts.append(user)
        return {"clips": [{"start_id": a, "end_id": b, "title": "t", "hook": "h", "reason": "r",
                           "scores": {"hook": 99, "flow": 99, "value": 99, "trend": 99}} for a, b in self.picks]}


def test_even_if_the_ai_picks_the_ad_it_is_thrown_out_and_the_ad_is_marked_for_the_ai():
    words = words_for([(FILLER, 40), (SPONSOR, 40), (STORY, 40)])
    units = build_units(words)
    ad_ids = [u["id"] for u in units if 41 <= u["s"] <= 78]
    story_ids = [u["id"] for u in units if u["s"] >= 82]
    llm = FakeLLM([(ad_ids[0], ad_ids[-1]), (story_ids[0], story_ids[-1])])
    clips = find_highlights(words, 0, n=3, min_s=15, max_s=60, llm=llm)
    assert clips and all(c.start >= 70 for c in clips)                       # only the story survives
    assert "[SPONSOR]" in llm.prompts[0] and "NEVER pick a sponsor read" in llm.prompts[0]


def test_loud_moments_are_favoured_and_scores_stay_in_range():
    loud = [-40.0] * 100
    for s in range(60, 80):
        loud[s] = -12.0
    quiet, lively = Clip(10, 30, 70.0, reason="r"), Clip(60, 80, 70.0, reason="r")
    out = screen_and_boost([quiet, lively], [], [], loud)
    q, l = out
    assert l.score > q.score and 0 <= q.score <= 100 and 0 <= l.score <= 100 and "Loud" in l.reason and l.scores["energy"] >= 90
    top = screen_and_boost([Clip(0, 20, 100.0)], [], [], loud)[0]
    assert top.score <= 100
    assert screen_and_boost([Clip(0, 20, 55.0)], [], [], None)[0].score == 55.0       # no sound info: unchanged


def test_the_picker_version_makes_old_saved_picks_be_redone(tmp_path):
    import inspect

    from freeopusclip import pipeline
    assert '"picker": 2' in inspect.getsource(pipeline.analyze)
