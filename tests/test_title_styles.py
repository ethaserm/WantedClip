"""The title on screen: plain words with a thick edge by default (no box), and a few styles to choose from."""
import pytest

from wantedclip.captions import DEFAULT_HOOK_STYLE, HOOK_STYLES, build_ass, clean_design, hook_look, resolve_style
from wantedclip.render import layout_look

WORDS = [{"w": "hello", "s": 0.1, "e": 0.5}]


def lines(design=None, **kw):
    ass = build_ass(WORDS, 4, (1080, 1920), hook="GTA 6 Trailer 2", end_text="Full trailer on the channel", design=design, **kw)
    return {name: next(ln for ln in ass.splitlines() if ln.startswith(f"Style: {name},")).split(",") for name in ("Hook", "End")}


def border_style(fields):                 # the BorderStyle column: 1 = words with an outline, 3 = words on a box
    return int(fields[15])


def test_the_default_title_has_no_background():
    assert DEFAULT_HOOK_STYLE == "clean" and not HOOK_STYLES["clean"]["box"]
    hook = lines()["Hook"]
    assert border_style(hook) == 1 and hook[3] == "&H00FFFFFF" and hook[5] == "&H00000000"       # white words, black edge
    assert int(hook[2]) > 62 * 1920 / 1920                                                        # no box to fit in: bigger than the boxed title


@pytest.mark.parametrize("name", list(HOOK_STYLES))
def test_each_style_is_drawn_as_it_says(name):
    look = HOOK_STYLES[name]
    for style_line in lines({"hook_style": name}).values():
        assert border_style(style_line) == (3 if look["box"] else 1)
        assert style_line[3] == "&H00" + look["color"][5:7] + look["color"][3:5] + look["color"][1:3]          # the words (BGR)


def test_the_soft_box_is_see_through_and_the_red_one_is_solid():
    soft = lines({"hook_style": "soft"})["Hook"]
    assert soft[5].startswith("&H66") and soft[6].startswith("&H66")
    news = lines({"hook_style": "news"})["Hook"]
    assert news[5] == "&H001A14D7"                                                                # BGR of #D7141A


def test_your_own_colours_win_over_the_style():
    hook = lines({"hook_style": "clean", "hook_color": "#FFE600", "hook_bg": "#112233"})["Hook"]
    assert hook[3] == "&H0000E6FF" and hook[5] == "&H00332211"
    assert hook_look(resolve_style("pop", {"hook_style": "gold"}))["color"] == "#FFD400"


def test_the_end_card_follows_the_title_style():
    assert border_style(lines()["End"]) == 1 and border_style(lines({"hook_style": "box"})["End"]) == 3


def test_only_known_styles_are_kept():
    assert clean_design({"hook_style": "gold"}) == {"hook_style": "gold"}
    assert clean_design({"hook_style": "{\\an1}evil"}) == {} and clean_design({"hook_style": 3}) == {}
    assert resolve_style("pop", {"hook_style": "nonsense"}).hook_style == "clean"


def test_the_box_style_is_a_white_box_with_black_words_in_the_big_layouts_too():
    for mode in ("letterbox", "squash", "facecam", "facecam_up"):
        plain, _ = layout_look(mode, None)
        assert "hook_bg" not in plain and "hook_color" not in plain
        boxed, _ = layout_look(mode, {"hook_style": "box"})
        assert "hook_bg" not in boxed and "hook_color" not in boxed and boxed["hook_style"] == "box"        # the style's own colours: a white box, black words
        mine, _ = layout_look(mode, {"hook_style": "box", "hook_bg": "#445566"})
        assert mine["hook_bg"] == "#445566"                                                       # what you chose still wins
        look = hook_look(resolve_style("pop", boxed))
        assert look["box"] and look["edge"] == "#FFFFFF" and look["color"] == "#000000"


def test_the_designer_is_told_about_the_styles(tmp_path):
    import json, threading, urllib.request
    from wantedclip.gui import server as srv
    from wantedclip.gui.store import Store
    app = srv.App(Store(tmp_path / "home"))
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/caption-styles", headers={"X-Token": app.token})
        data = json.loads(urllib.request.urlopen(req, timeout=10).read())
    finally:
        server.shutdown()
    assert data["hook_default"] == "clean" and set(data["hook_styles"]) == set(HOOK_STYLES) and data["hook_styles"]["news"]["box"] is True
    assert data["presets"]["pop"]["hook_style"] == "clean" and data["presets"]["pop"]["hook_bg"] is None
