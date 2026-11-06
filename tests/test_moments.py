from conftest import make_words

from freeopusclip.highlights import Clip, build_units
from freeopusclip.moments import more_clips, moment_around, search_words


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


SPEECH = [W(w, i * 0.5, i * 0.5 + 0.4) for i, w in enumerate(
    "So the secret about money is simple. Most people never invest early. Investing early lets money compound. "
    "But nobody tells you that. Start investing today and never look back, my friend.".split())]


def test_a_phrase_said_in_order_is_found_with_context():
    hits = search_words(SPEECH, "money is simple")
    assert len(hits) == 1 and hits[0]["match"] == "money is simple."
    assert hits[0]["before"] == "So the secret about" and hits[0]["after"].startswith("Most people")
    assert hits[0]["start"] == SPEECH[4]["s"] and hits[0]["end"] == SPEECH[6]["e"]


def test_search_ignores_case_and_punctuation_and_matches_word_beginnings():
    assert [h["match"] for h in search_words(SPEECH, "NOBODY tells")] == ["nobody tells"]
    hits = search_words(SPEECH, "invest")                                   # "invest" and "Investing"
    assert len(hits) == 2 and hits[0]["start"] < hits[1]["start"]
    assert search_words(SPEECH, "Nobody, TELLS!")[0]["match"] == "nobody tells"
    assert search_words(SPEECH, "inv") == []                                 # short fragments don't match as prefixes


def test_words_not_said_together_are_found_when_they_are_close():
    hits = search_words(SPEECH, "compound money")                           # "money compound" is said, not "compound money"
    assert len(hits) == 1 and "compound" in hits[0]["match"] and "money" in hits[0]["match"]
    assert search_words(SPEECH, "friend secret") == []                       # too far apart to be the same thought


def test_nothing_found_and_bad_queries():
    assert search_words(SPEECH, "elephant") == []
    for q in ("", "   ", "!!!", "a"):
        assert search_words(SPEECH, q) == []
    assert search_words([], "money") == []


def test_close_hits_are_merged_and_results_are_limited_and_in_order():
    words = make_words(120)                                                # "the" appears over and over
    hits = search_words(words, "the", limit=5)
    assert len(hits) == 5 and [h["start"] for h in hits] == sorted(h["start"] for h in hits)
    assert all(b["start"] - a["start"] >= 6 for a, b in zip(hits, hits[1:]))


def test_moment_around_starts_on_a_sentence_and_is_clip_sized():
    words = make_words(300)
    start, end = moment_around(words, 100.2, 100.8, min_s=20, max_s=40, total=300)
    assert 20 <= end - start <= 46 and start <= 100.2 and end >= 100.8
    units = build_units(words)
    assert any(abs(u["s"] - start) < 0.5 for u in units)                      # begins where a sentence begins
    s2, e2 = moment_around(words, 299.0, 299.4, min_s=20, max_s=40, total=300)   # right at the end of the video
    assert 0 <= s2 < 299 and e2 <= 300.01


def test_more_clips_never_overlap_what_you_already_have():
    words = make_words(900)
    first = more_clips(words, [], 900, 3, 20, 40)
    assert len(first) == 3
    again = more_clips(words, first, 900, 4, 20, 40)
    assert len(again) == 4
    allc = [*first, *again]
    for i, a in enumerate(allc):
        for b in allc[i + 1:]:
            assert min(a.end, b.end) - max(a.start, b.start) <= 0.25 * min(a.end - a.start, b.end - b.start)
    assert more_clips(words, first, 900, 0, 20, 40) == []


def test_more_clips_respects_the_focus_through_the_ai():
    seen = {}

    class FakeLLM:
        name = "fake"

        def complete_json(self, system, user):
            seen["prompt"] = user
            return {"clips": []}
    more_clips(make_words(120), [], 120, 2, 20, 40, llm=FakeLLM(), focus="funny stories")
    assert "funny stories" in seen["prompt"]
