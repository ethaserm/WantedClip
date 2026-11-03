from conftest import make_words

from freeopusclip.highlights import (Clip, build_units, combine_scores, find_highlights, fit_range,
                                     make_windows, pick_top)
from freeopusclip.llm import LLMError


def test_build_units_splits_on_punctuation_and_pauses():
    ws = [
        {"w": "Hello", "s": 0.0, "e": 0.4}, {"w": "there.", "s": 0.5, "e": 0.9},
        {"w": "Next", "s": 1.0, "e": 1.3}, {"w": "bit", "s": 3.0, "e": 3.3},  # 1.7 s pause
    ]
    units = build_units(ws)
    assert [u["text"] for u in units] == ["Hello there.", "Next", "bit"]
    assert [u["id"] for u in units] == [0, 1, 2]


def _units(n, each=5.0):
    return [{"id": i, "s": i * each, "e": i * each + each - 0.5, "text": f"t{i}", "n": 5} for i in range(n)]


def test_fit_range_trims_long_and_extends_short():
    units = _units(40)
    a, b = fit_range(units, 0, 30, 20, 60)
    assert 20 <= units[b]["e"] - units[a]["s"] <= 60
    a, b = fit_range(units, 5, 5, 20, 60)
    assert 20 <= units[b]["e"] - units[a]["s"] <= 60
    assert a <= 5 <= b


def test_fit_range_relaxes_bounds_when_lines_are_long():
    units = _units(10, each=4.8)                     # lines of 4.3 s, range 5-8 s: no exact fit
    a, b = fit_range(units, 3, 3, 5, 8)
    d = units[b]["e"] - units[a]["s"]
    assert 5 * 0.85 <= d <= 8 * 1.15


def test_fit_range_impossible():
    assert fit_range(_units(2), 0, 1, 50, 60) is None  # whole video shorter than min
    assert fit_range([{"s": 0, "e": 100, "text": "x", "n": 1, "id": 0}], 0, 0, 20, 60) is None


def test_pick_top_drops_overlaps_and_ranks():
    clips = [Clip(0, 30, 90), Clip(10, 40, 95), Clip(100, 130, 70), Clip(120, 150, 60)]
    top = pick_top(clips, 5)
    assert [c.score for c in top] == [95, 70]


def test_combine_scores_weights_and_missing():
    assert combine_scores({"hook": 100, "flow": 100, "value": 100, "trend": 100}) == 100
    assert combine_scores({"hook": 80}) == 80          # only known parts are averaged
    assert combine_scores({}, fallback=42) == 42
    assert combine_scores({"hook": 500, "flow": "x"}) == 100  # clamped, junk ignored


def test_make_windows_cover_everything_with_progress():
    units = _units(200)
    wins = make_windows(units, 300, 30)
    assert wins[0][0]["id"] == 0 and wins[-1][-1]["id"] == 199
    starts = [w[0]["id"] for w in wins]
    assert starts == sorted(set(starts))


def test_heuristic_returns_valid_non_overlapping_clips():
    words = make_words(600)
    clips = find_highlights(words, 600, n=4, min_s=20, max_s=45, llm=None)
    assert 1 <= len(clips) <= 4
    for c in clips:
        assert 19 <= c.duration <= 46.5 and 0 <= c.start < c.end <= 600
        assert c.scorer == "heuristic"
    for i, a in enumerate(clips):
        for b in clips[i + 1:]:
            assert min(a.end, b.end) - max(a.start, b.start) <= 0.25 * min(a.duration, b.duration)


class FakeLLM:
    name = "fake"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def complete_json(self, system, user):
        self.prompts.append(user)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_llm_ids_map_to_exact_times_and_bad_items_are_ignored():
    words = make_words(300)
    units = build_units(words)
    reply = {"clips": [
        {"start_id": 10, "end_id": 20, "title": "Good one", "hook": "Watch this",
         "reason": "because", "scores": {"hook": 90, "flow": 80, "value": 70, "trend": 60}},
        {"start_id": "x", "end_id": 5},                # junk ids
        {"start_id": 9999, "end_id": 10000},           # out of range
        "not a dict",
    ]}
    llm = FakeLLM(reply)
    clips = find_highlights(words, 300, n=3, min_s=10, max_s=60, llm=llm, focus="funny moments")
    llm_clips = [c for c in clips if c.scorer == "llm"]
    assert len(llm_clips) >= 1
    c = llm_clips[0]
    assert c.title == "Good one" and c.hook == "Watch this"
    assert abs(c.start - units[10]["s"]) <= 0.26      # only a little padding
    assert 10 <= c.duration <= 61
    assert "funny moments" in llm.prompts[0]
    assert f"[{units[10]['id']}|" in llm.prompts[0]  # ids are shown to the model


def test_llm_failure_falls_back_to_heuristic():
    clips = find_highlights(make_words(300), 300, n=2, min_s=20, max_s=45,
                            llm=FakeLLM(LLMError("boom")), log=lambda *_: None)
    assert clips and all(c.scorer == "heuristic" for c in clips)


def test_llm_returning_nothing_falls_back():
    clips = find_highlights(make_words(300), 300, n=2, min_s=20, max_s=45,
                            llm=FakeLLM({"clips": []}), log=lambda *_: None)
    assert clips and all(c.scorer == "heuristic" for c in clips)


def test_clip_dict_roundtrip():
    c = Clip(1.234, 50.0, 77.7, "t", "h", "r", {"hook": 1}, "llm")
    d = Clip.from_dict(c.to_dict())
    assert (d.title, d.hook, d.scores, d.scorer) == ("t", "h", {"hook": 1}, "llm")
