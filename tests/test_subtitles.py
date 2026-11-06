import re

from freeopusclip.subtitles import build_cues, to_srt, to_vtt
from freeopusclip.tighten import caption_timeline


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


WORDS = [W("Here", 0.2, 0.5), W("is", 0.55, 0.7), W("the", 0.75, 0.9), W("thing.", 0.95, 1.4),
         W("People", 3.0, 3.4), W("forget", 3.45, 3.9), W("sleep", 3.95, 4.4)]


def test_cues_break_on_sentences_and_pauses_and_never_overlap():
    cues = build_cues(WORDS)
    assert [c[2] for c in cues] == ["Here is the thing.", "People forget sleep"]
    for (a, b, _), (c, d, _) in zip(cues, cues[1:]):
        assert a < b <= c < d
    assert cues[0][1] >= 1.4 and cues[-1][1] >= 4.4            # each caption lasts through its last word
    assert all(b - a >= 0.8 or i + 1 < len(cues) for i, (a, b, _) in enumerate(cues))


def test_lines_are_limited_in_length():
    words = [W(f"word{i}", i * 0.3, i * 0.3 + 0.25) for i in range(30)]
    assert all(len(t) <= 42 and len(t.split()) <= 7 for _, _, t in build_cues(words))
    assert sum(len(t.split()) for _, _, t in build_cues(words)) == 30


def test_srt_and_vtt_formats():
    cues = [(0.0, 1.5, "Hello"), (3725.25, 3727.0, "Late")]
    srt = to_srt(cues)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nHello\n\n2\n01:02:05,250 --> 01:02:07,000\nLate\n")
    vtt = to_vtt(cues)
    assert vtt.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nHello\n\n") and "01:02:05.250" in vtt
    assert re.fullmatch(r"(\d+\n\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}\n.+\n\n)+", srt)
    assert to_srt([]) == "" and to_vtt([]) == "WEBVTT\n\n"


def test_caption_timeline_matches_the_exported_video_when_tightened():
    speech = [W("so", 1.0, 1.4), W("um", 1.5, 2.0), W("here", 2.1, 2.5), W("it", 6.5, 6.8), W("is.", 6.9, 7.2)]
    pieces, words, dur = caption_timeline(speech, 0.0, 9.0, "natural", 30)
    assert len(pieces) > 1 and dur < 9.0 - 3 and "um" not in [w["w"] for w in words]
    assert max(w["e"] for w in words) <= dur + 1e-9
    cues = build_cues(words)
    assert cues[-1][1] <= dur + 0.3                              # subtitles end with the shortened video
    off_pieces, off_words, off_dur = caption_timeline(speech, 0.0, 9.0, "off", 30)
    assert off_pieces == [(0.0, 9.0)] and off_dur == 9.0 and [w["w"] for w in off_words][1] == "um"
