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


# ---------------------------------------------------------------- caption designer

from freeopusclip.captions import CAPTION_FONTS, STYLES, clean_design, resolve_style  # noqa: E402


def test_clean_design_keeps_only_valid_values():
    good = {"font": "Impact", "text": "#ff0000", "highlight": "#00FF00", "outline": "#101010", "size": "large",
            "position": "top", "words": 2, "upper": False, "highlight_on": False, "hook_bg": "#112233",
            "hook_color": "#ffffff", "hook_position": "middle"}
    out = clean_design(good)
    assert out["text"] == "#FF0000" and out["font"] == "Impact" and out["words"] == 2 and out["upper"] is False
    assert set(out) == set(good)
    bad = {"font": "Wingdings; DROP", "text": "red", "highlight": "#12", "size": "huge", "position": "left",
           "words": 99, "upper": "yes", "hook_bg": "#GGGGGG", "evil": "{\\an1}", "words2": 3}
    assert clean_design(bad) == {}
    assert clean_design(None) == {} and clean_design("x") == {} and clean_design({"words": True}) == {}
    assert all(f in CAPTION_FONTS for f in ("Arial", "Impact"))


def test_resolve_style_layers_overrides_on_the_preset():
    assert resolve_style("pop") == STYLES["pop"]
    st = resolve_style("green", {"text": "#FF0000", "words": 1, "junk": 5})
    assert st.text == "#FF0000" and st.words == 1 and st.highlight == STYLES["green"].highlight
    assert resolve_style("nonsense") == STYLES["pop"]


def _events(ass):
    return [ln for ln in ass.splitlines() if ln.startswith("Dialogue") and ",Cap," in ln]


def test_design_changes_the_subtitle_file():
    words = [W(f"w{i}", i * 0.4, i * 0.4 + 0.3) for i in range(9)]
    base = build_ass(words, 5.0, (1080, 1920), "pop", "Arial", hook="A hook")
    ass = build_ass(words, 5.0, (1080, 1920), "pop", "Arial", hook="A hook", design={
        "font": "Impact", "text": "#FF0000", "highlight": "#00FF00", "outline": "#0000FF", "size": "xlarge",
        "position": "top", "words": 2, "upper": False, "hook_bg": "#112233", "hook_color": "#FFFFFF",
        "hook_position": "middle"})
    cap = next(ln for ln in ass.splitlines() if ln.startswith("Style: Cap"))
    hook = next(ln for ln in ass.splitlines() if ln.startswith("Style: Hook"))
    assert "Impact" in cap and "&H000000FF" in cap.split(",")[3]                       # text red (BGR)
    assert ",150,&H00" in cap or ",150," in cap                                        # 100 * 1.5 at full height
    assert cap.split(",")[18] == "8"                                                    # alignment: top
    assert "&H00332211" in hook and hook.split(",")[18] == "5"                           # box colour (BGR), centred
    assert "&H00FFFFFF" in hook.split(",")[3]                                           # hook text white
    sizes = {len(ln.split(",,")[-1].replace("{\\r}", "").split()) for ln in _events(ass)}
    assert max(sizes) == 2                                                              # never more than 2 words a line
    assert "W0" not in ass and "w0" in ass                                              # not upper-cased
    assert base != ass and "Impact" not in base


def test_no_highlight_means_one_steady_line_per_group():
    words = [W(f"w{i}", i * 0.4, i * 0.4 + 0.3) for i in range(6)]
    steady = build_ass(words, 4.0, (1080, 1920), "pop", design={"highlight_on": False})
    assert len(_events(steady)) == 2 and "\\1c" not in "".join(_events(steady))         # 6 words / 3 = 2 lines
    assert len(_events(build_ass(words, 4.0, (1080, 1920), "pop"))) == 6               # normally one event per word


def test_position_and_size_numbers():
    words = [W("hi", 0, 0.5)]
    bottom = next(ln for ln in build_ass(words, 2, (1080, 1920)).splitlines() if ln.startswith("Style: Cap")).split(",")
    middle = next(ln for ln in build_ass(words, 2, (1080, 1920), design={"position": "middle"}).splitlines()
                  if ln.startswith("Style: Cap")).split(",")
    assert bottom[18] == "2" and int(bottom[21]) > 400 and middle[18] == "5" and middle[21] == "0"
    small = next(ln for ln in build_ass(words, 2, (1080, 1920), design={"size": "small"}).splitlines()
                 if ln.startswith("Style: Cap")).split(",")
    assert int(small[2]) == 80 and int(bottom[2]) == 100
