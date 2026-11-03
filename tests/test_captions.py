from freeopusclip.captions import _bgr, _ts, build_ass, clip_words, group_lines


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


def test_ts_format():
    assert _ts(0) == "0:00:00.00"
    assert _ts(61.5) == "0:01:01.50"
    assert _ts(3725.25) == "1:02:05.25"


def test_color_conversion_rgb_to_bgr():
    assert _bgr("#FFE600") == "00E6FF"
    assert _bgr("#102030") == "302010"


def test_clip_words_relative_and_clamped():
    words = [W("a", 9.0, 9.4), W("b", 9.8, 10.4), W("c", 11.0, 11.5), W("d", 20.0, 20.5)]
    out = clip_words(words, 10.0, 12.0)
    assert [w["w"] for w in out] == ["b", "c"]
    assert out[0]["s"] == 0 and abs(out[0]["e"] - 0.4) < 1e-9   # clamped to clip start
    assert abs(out[1]["s"] - 1.0) < 1e-9


def test_group_lines_limits():
    words = [W(f"w{i}", i * 0.3, i * 0.3 + 0.25) for i in range(10)]
    lines = group_lines(words, max_words=3)
    assert all(len(l) <= 3 for l in lines)
    assert sum(len(l) for l in lines) == 10


def test_group_lines_breaks_on_pause_and_punctuation():
    words = [W("hi", 0, .2), W("there", .3, .5), W("friend", 2.0, 2.3), W("ok.", 2.4, 2.6), W("next", 2.7, 3.0)]
    lines = group_lines(words)
    assert [[w["w"] for w in l] for l in lines] == [["hi", "there"], ["friend", "ok."], ["next"]]


def test_build_ass_has_one_event_per_word_and_highlight():
    words = [W("hello", 0.0, 0.4), W("big", 0.5, 0.9), W("world", 1.0, 1.4)]
    ass = build_ass(words, 2.0, (1080, 1920), "pop", "Arial")
    events = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    assert len(events) == 3
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "{\\1c&H00E6FF&}HELLO{\\r} BIG WORLD" in events[0]    # yellow = BGR 00E6FF
    assert "HELLO {\\1c&H00E6FF&}BIG{\\r} WORLD" in events[1]


def test_build_ass_events_do_not_overlap_or_run_past_end():
    words = [W(f"w{i}", i * 0.5, i * 0.5 + 0.4) for i in range(8)]
    ass = build_ass(words, 4.0, (1080, 1920))

    def secs(ts):
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    spans = []
    for l in ass.splitlines():
        if l.startswith("Dialogue"):
            f = l.split(",", 9)
            spans.append((secs(f[1]), secs(f[2])))
    assert spans == sorted(spans)
    assert all(e > s for s, e in spans)
    assert all(spans[i][1] <= spans[i + 1][0] + 0.011 for i in range(len(spans) - 1))
    assert spans[-1][1] <= 4.0 + 1e-6


def test_build_ass_hook_and_escaping():
    ass = build_ass([W("a{b}\\n", 0, 0.5)], 5.0, (720, 1280), "minimal", "Impact", hook="You won't {believe} this")
    assert "Style: Hook" in ass and "Impact" in ass
    hook = [l for l in ass.splitlines() if ",Hook," in l and l.startswith("Dialogue")]
    assert len(hook) == 1 and "(believe)" in hook[0] and "{believe}" not in hook[0]
    cap = [l for l in ass.splitlines() if ",Cap," in l and l.startswith("Dialogue")][0]
    assert "\\n" not in cap.split(",,", 1)[1].replace("{\\1c", "").replace("{\\r}", "")


def test_no_hook_line_when_empty():
    ass = build_ass([W("a", 0, 0.5)], 5.0, (1080, 1920), hook="")
    assert ",Hook," not in "\n".join(l for l in ass.splitlines() if l.startswith("Dialogue"))
