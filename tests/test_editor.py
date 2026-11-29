"""The Editor tab: every number that moves things in the frame, the live preview, and the Update button."""
import numpy as np
import pytest

from wantedclip import layout as lay
from wantedclip.captions import build_ass, clean_design
from wantedclip.preview import SAMPLE_FACE_BOX, sample_frame, sample_words
from wantedclip.render import _compose_facecam, _compose_letterbox
from wantedclip.gui.store import render_signature
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)

BOX = SAMPLE_FACE_BOX


def test_the_layout_numbers_are_kept_inside_their_limits_and_only_when_they_differ_from_the_default():
    assert lay.clean_layout({}) == {} and lay.clean_layout(None) == {} and lay.clean_layout("x") == {}
    got = lay.clean_layout({"top": 999, "bottom": -5, "gap": 3.6, "game_share": 3, "game_zoom": 100, "face_x": True, "crop_zoom": "150", "nonsense": 1})
    assert got == {"top": 35, "bottom": 0, "gap": 4, "game_share": 25}            # clamped to the limits; default / bool / text / unknown are dropped
    assert lay.clean_layout({"game_share": 60})["game_share"] == 60 and "game_share" not in lay.clean_layout({"game_share": 62})
    assert lay.clean_layout({"face_box": [2, 60, 25, 98]})["face_box"] == [2.0, 60.0, 25.0, 98.0]
    for bad in ([1, 2, 3], [10, 10, 11, 90], [50, 10, 20, 90], ["a", 1, 2, 3], [0, 0, 100, True]):
        assert "face_box" not in lay.clean_layout({"face_box": bad})
    assert lay.face_box_px({"face_box": [10, 50, 30, 90]}, 1280, 720) == (128, 360, 384, 648)
    assert lay.face_box_px({}, 1280, 720) is None


def _rows_lit(img, lo=0.0, hi=1.0):
    h = img.shape[0]
    return np.where(img[int(h * lo):int(h * hi)].max(axis=(1, 2)) > 25)[0] + int(h * lo)


def test_every_number_really_moves_the_pictures():
    frame = sample_frame()
    base = _compose_facecam(frame, 540, 960, BOX, False, "black")
    assert np.array_equal(base, _compose_facecam(frame, 540, 960, BOX, False, "black", {}))               # no layout = the app's own look
    more_top = _compose_facecam(frame, 540, 960, BOX, False, "black", {"top": 30})
    assert _rows_lit(more_top)[0] > _rows_lit(base)[0] + 100                                                # the pictures start lower
    gap = _compose_facecam(frame, 540, 960, BOX, False, "black", {"gap": 8, "game_share": 40})
    lit = _rows_lit(gap, 0.14, 0.97)
    assert (np.diff(lit) > 1).any()                                                                         # a dark band between the two panels
    small_face = _compose_facecam(frame, 540, 960, BOX, False, "black", {"face_scale": 50})
    bottom = small_face[int(960 * 0.9)]
    assert (bottom.max(axis=1) > 25).sum() < 540 * 0.6                                                      # the face panel is half as wide
    shifted = _compose_facecam(frame, 540, 960, BOX, False, "black", {"face_scale": 50, "face_x": 50})
    assert not np.array_equal(small_face, shifted)
    zoomed = _compose_facecam(frame, 540, 960, BOX, False, "black", {"game_zoom": 200})
    panned = _compose_facecam(frame, 540, 960, BOX, False, "black", {"game_zoom": 200, "game_x": 40, "game_y": -40})
    assert not np.array_equal(zoomed, base) and not np.array_equal(zoomed, panned)
    assert np.array_equal(_compose_facecam(frame, 540, 960, BOX, False, "black", {"top": 14}), base)       # a value equal to the default changes nothing
    for first in (False, True):                                                                              # extreme values never break it
        out = _compose_facecam(frame, 540, 960, BOX, first, "blur", {"top": 35, "bottom": 25, "gap": 10, "game_share": 85, "face_scale": 40, "face_x": -50, "game_zoom": 250})
        assert out.shape == (960, 540, 3)
    small = _compose_letterbox(frame, 540, 960, "black", {"picture_scale": 50, "picture_y": -30})
    full = _compose_letterbox(frame, 540, 960, "black", {})
    assert len(_rows_lit(small)) < 0.6 * len(_rows_lit(full)) and _rows_lit(small)[0] < _rows_lit(full)[0]


def test_the_title_and_the_captions_can_be_placed_and_sized_exactly():
    words = sample_words()
    base = build_ass(words, 12.0, (1080, 1920), "pop", hook="A title", hook_seconds=3.0)
    placed = build_ass(words, 12.0, (1080, 1920), "pop", hook="A title", hook_seconds=3.0,
                       design={"title_y": 50, "title_scale": 150, "caption_y": 20, "caption_scale": 50})
    assert base != placed and "Style: Hook" in placed
    assert clean_design({"title_y": 500, "caption_y": -4, "title_scale": 10, "caption_scale": "x"}) == {"title_y": 90, "caption_y": 5, "title_scale": 50}

    def style(text, name):
        return next(line for line in text.splitlines() if line.startswith(f"Style: {name},")).split(",")
    cap_a, cap_b = style(base, "Cap"), style(placed, "Cap")
    assert int(cap_b[2]) < int(cap_a[2])                                                                    # smaller captions
    assert int(style(placed, "Hook")[2]) > int(style(base, "Hook")[2])                                       # bigger title
    assert cap_b[18] != cap_a[18] or cap_b[17] != cap_a[17]                                                  # moved (alignment or margin)
    assert build_ass(words, 12.0, (1080, 1920), "pop", hook="A title", design={}) == build_ass(words, 12.0, (1080, 1920), "pop", hook="A title")


def test_a_moved_panel_makes_an_exported_clip_out_of_date():
    clip = {"start": 1.0, "end": 20.0, "hook": "x"}
    export = {"caption_style": "pop", "reframe": "facecam", "res": "1080", "hook": True}
    plain = render_signature(clip, export)
    moved = render_signature(clip, {**export, "layout": {"top": 20}})
    assert plain != moved and render_signature(clip, {**export, "layout": {}}) == plain                      # empty layout = same as before the Editor existed
    assert render_signature(clip, {**export, "design": {"title_y": 40}}) != plain


def test_the_editor_shows_its_limits_and_a_made_up_picture_with_the_changes(api):
    code, state, _ = api.call("GET", "/api/editor")
    assert code == 200 and state["limits"]["top"] == {"min": 0, "max": 35, "default": 14, "label": state["limits"]["top"]["label"]}
    assert state["stream"]["reframe"] == "facecam" and "Arial" in state["fonts"] and "clean" in state["hook_styles"]
    plain = api.call("POST", "/api/editor/sample-preview", {}, raw=True)
    assert plain[0] == 200
    changed = api.call("POST", "/api/editor/sample-preview", {"layout": {"top": 30, "game_zoom": 180}, "design": {"title_y": 45, "caption_y": 80}, "backdrop": "black", "format": "square"}, raw=True)
    assert changed[0] == 200 and changed[1] != plain[1]
    bad = api.call("POST", "/api/editor/sample-preview", {"layout": {"top": "x", "face_box": "no"}, "reframe": "nonsense", "format": "nonsense"}, raw=True)
    assert bad[0] == 200                                                                                      # bad values fall back instead of failing
    for mode in ("player", "letterbox", "squash", "fit", "center", "action"):
        assert api.call("POST", "/api/editor/sample-preview", {"reframe": mode, "layout": {"crop_zoom": 150, "crop_x": 20, "picture_scale": 70}}, raw=True)[0] == 200


def test_update_sends_the_look_to_stream_clips_and_to_one_project(api):
    store, sw = api.app.store, api.app.streams
    live = sw._make_project({"name": "w"}, "/nowhere.ts", "Live one")
    sw._watches["live"] = {"id": "live", "status": "recording", "parts": [{"project": live, "name": "w"}], "back": {}}
    mine = store.create(title="my video", source=None, url=None, settings={}, export={"reframe": "face", "caption_style": "pop"})["id"]
    done = [{"start": 1.0, "end": 9.0, "score": 1.0, "title": "t", "hook": "", "render": "done", "file": "x.mp4", "uid": 1}]
    store.update(live, lambda q: q.update(clips=[dict(c) for c in done]))
    body = {"target": "streams", "reframe": "facecam", "layout": {"top": 22, "face_scale": 70, "bogus": 1}, "design": {"title_y": 40, "caption_scale": 130}, "backdrop": "black"}
    code, r, _ = api.call("POST", "/api/editor/apply", body)
    assert code == 200 and r == {"projects": 1, "queued": 0}
    e = store.get(live)["export"]
    assert e["layout"] == {"top": 22, "face_scale": 70} and e["design"] == {"title_y": 40, "caption_scale": 130} and e["backdrop"] == "black"
    fmt = api.call("GET", "/api/status")[1]["stream_format"]
    assert fmt["layout"] == {"top": 22, "face_scale": 70} and fmt["editor"] is True and fmt["backdrop"] == "black"
    new = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "x"))
    assert new["export"]["layout"] == {"top": 22, "face_scale": 70} and new["export"]["design"]["title_y"] == 40            # the next stream project gets it
    assert api.call("POST", "/api/editor/apply", {**body, "reexport": True, "target": "streams"})[1]["queued"] == 1        # exported clips are exported again
    assert store.get(mine)["export"].get("layout") in (None, {})                                                          # a video of your own is not touched
    code, r, _ = api.call("POST", "/api/editor/apply", {"target": mine, "reframe": "squash", "layout": {"picture_scale": 80}, "design": {}})
    assert code == 200 and store.get(mine)["export"]["reframe"] == "squash" and store.get(mine)["export"]["layout"] == {"picture_scale": 80}
    assert api.call("POST", "/api/editor/apply", {"target": "0123456789"})[0] == 404
    api.call("POST", "/api/editor/apply", {"target": "streams", "reframe": "facecam"})                                       # the Editor "start again": no layout, no design
    assert "layout" not in api.call("GET", "/api/status")[1]["stream_format"] and store.get(live)["export"]["layout"] == {}


def test_the_card_save_does_not_wipe_what_the_editor_set_unless_the_editor_was_used(api):
    store, sw = api.app.store, api.app.streams
    p = sw._make_project({"name": "w"}, "/nowhere.ts", "w")
    sw._watches["live"] = {"id": "live", "status": "recording", "parts": [{"project": p, "name": "w"}], "back": {}}
    store.update(p, lambda q: q["export"].update(design={"title_y": 33}, layout={"top": 20}))                              # set by hand in the project
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "title_mode": "hook"}})                       # the Streams card, Editor never used
    assert store.get(p)["export"]["design"] == {"title_y": 33} and store.get(p)["export"]["layout"] == {"top": 20}


from test_streamclip import needs_ffmpeg  # noqa: E402


@needs_ffmpeg
def test_a_clip_is_exported_with_the_editors_layout_and_a_hand_drawn_facecam_box(tmp_path):
    import cv2
    import subprocess
    from wantedclip import pipeline
    from wantedclip.highlights import Clip
    from wantedclip.media import probe
    png = tmp_path / "sample.png"
    cv2.imwrite(str(png), sample_frame())
    video = tmp_path / "game.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "15", "-i", str(png), "-f", "lavfi", "-i", "sine=frequency=300:duration=4",
                    "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)], check=True)
    info = probe(str(video))
    clip = Clip(start=0.0, end=3.5, score=50.0, title="t", hook="Hello there", reason="", scores={}, scorer="chat")
    logs = []
    out = tmp_path / "out"
    res = pipeline.render_clips(str(video), info, sample_words(), [clip], str(out), reframe="facecam", caption_style="pop", hook=True, backdrop="blur",
                                design={"title_y": 12, "caption_y": 60}, layout={"top": 20, "game_zoom": 130, "face_box": [1.5, 65, 25, 97]}, log=logs.append)
    assert res[0]["layout"] == "facecam" and any("facecam box set by hand" in x for x in logs)
    made = probe(str(out / res[0]["file"]))
    assert (made.width, made.height) == (1080, 1920)
    other = pipeline.render_clips(str(video), info, sample_words(), [clip], str(tmp_path / "out2"), reframe="player", caption_style="none", hook=False,
                                  layout={"crop_zoom": 160, "crop_x": 30, "crop_y": -20}, log=lambda *_: None)
    second = probe(str(tmp_path / "out2" / other[0]["file"]))
    assert (second.width, second.height) == (1080, 1920)


def test_the_gameplay_is_bigger_than_the_face_unless_you_say_otherwise():
    from wantedclip.render import _cover
    frame = sample_frame()
    for first in (False, True):
        trace: list = []
        out = _compose_facecam(frame, 1080, 1920, BOX, first, "blur", None, trace)
        panels = {name: (x1 - x0, y1 - y0) for name, x0, y0, x1, y1 in trace}
        assert panels["Game"][0] == 1080 and panels["Face"][0] == 1080
        assert panels["Game"][1] > panels["Face"][1] * 1.4                                                      # about 62 / 38: the game clearly bigger
        assert [t[0] for t in trace] == (["Face", "Game"] if first else ["Game", "Face"])                      # the order is the choice of framing
        assert abs(panels["Game"][1] + panels["Face"][1] - (1920 - int(1920 * 0.14) - int(1920 * 0.04))) <= 2    # together they fill the room: nothing is left over
        assert out.shape == (1920, 1080, 3)
    trace = []
    _compose_facecam(frame, 1080, 1920, BOX, False, "black", {"game_share": 35}, trace)
    sizes = {t[0]: t[4] - t[2] for t in trace}
    assert sizes["Face"] > sizes["Game"]                                                                         # and you can give the face the bigger share
    narrow = []
    _compose_facecam(frame, 1080, 1920, BOX, False, "black", {"face_scale": 50, "face_x": 50, "gap": 4}, narrow)
    face = next(t for t in narrow if t[0] == "Face")
    assert face[3] - face[1] == 540 and face[3] == 1080 and narrow[1][2] - narrow[0][4] == int(1080 * 0.04)      # half as wide, pushed right, a gap between
    # a picture is cut to fit its panel, never bent: a wide region into a tall panel keeps the middle
    assert _cover((0, 0, 1280, 720), 1.0) == (280, 0, 1000, 720)
    assert _cover((0, 0, 400, 300), 4.0) == (0, 69, 400, 169) or _cover((0, 0, 400, 300), 4.0)[3] - _cover((0, 0, 400, 300), 4.0)[1] == 100
    assert _cover((0, 0, 1280, 720), 1.0, 2.0) == (460, 180, 820, 540)                                           # zoomed in: a smaller window in the same middle
    top, bottom = _cover((0, 0, 400, 300), 4.0, 1.0, 0.5, 0.0), _cover((0, 0, 400, 300), 4.0, 1.0, 0.5, 1.0)
    assert top[1] == 0 and bottom[3] == 300                                                                      # the focus slides the cut: the top of the face, or the bottom


def test_the_face_can_be_zoomed_and_the_cut_can_slide_and_both_are_kept_inside_their_limits():
    got = lay.clean_layout({"face_zoom": 999, "face_focus": -5})
    assert got == {"face_zoom": 250, "face_focus": 0}
    assert lay.clean_layout({"face_zoom": 100, "face_focus": 40}) == {}                                          # the defaults are not saved
    frame = sample_frame()
    plain, zoomed = [], []
    a = _compose_facecam(frame, 1080, 1920, BOX, False, "black", None, plain)
    b = _compose_facecam(frame, 1080, 1920, BOX, False, "black", {"face_zoom": 220}, zoomed)
    assert plain == zoomed                                                                                           # zooming does not move the panels ...
    _, _, y0, _, y1 = next(t for t in plain if t[0] == "Face")
    assert np.abs(a[y0:y1].astype(int) - b[y0:y1].astype(int)).mean() > 5                                       # ... it changes what is inside the face panel
    assert np.abs(a[:y0 - 1].astype(int) - b[:y0 - 1].astype(int)).mean() < 1                                    # and the game panel stays as it was


def test_the_preview_can_show_the_typed_watermark_and_the_outlines_of_the_panels(api):
    import cv2

    def shot(**more):
        code, jpg, _ = api.call("POST", "/api/editor/sample-preview", {"size": "large", **more}, raw=True)
        assert code == 200
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    base, marked = shot(), shot(watermark_text="@WantedLevel", watermark_pos="top-right")
    small = api.call("POST", "/api/editor/sample-preview", {"size": "small"}, raw=True)[1]
    assert base.shape[0] > cv2.imdecode(np.frombuffer(small, np.uint8), cv2.IMREAD_COLOR).shape[0] * 1.5          # "large" is a bigger picture than the gallery's small ones
    h, w = base.shape[:2]
    corner = (slice(int(h * 0.15), int(h * 0.27)), slice(int(w * 0.4), w))
    assert np.abs(marked[corner].astype(int) - base[corner].astype(int)).max() > 60                              # the words you type show up in the corner
    low = (slice(int(h * 0.5), h), slice(0, w))
    assert np.abs(marked[low].astype(int) - base[low].astype(int)).mean() < 1.5                                  # and nowhere else
    outlined = shot(guides=True)

    def green(img):
        b, g, r = (img[..., i].astype(int) for i in range(3))
        return int(((g > 150) & (r < 140) & (b < 140)).sum())
    assert green(outlined) > green(base) + 500                                                                      # the outline of the game panel is drawn
    assert api.call("POST", "/api/editor/sample-preview", {"size": "nonsense", "guides": "yes"}, raw=True)[0] == 200  # nonsense falls back to the normal size


def test_one_switch_puts_the_streamer_on_top_or_the_gameplay_on_top(api):
    import cv2
    from pathlib import Path

    def shot(mode):
        code, jpg, _ = api.call("POST", "/api/editor/sample-preview", {"reframe": mode, "size": "large", "hook": False}, raw=True)
        assert code == 200
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_GRAYSCALE).astype(float)
    game_top, face_top = shot("facecam"), shot("facecam_up")
    h = game_top.shape[0]
    top, bottom = slice(int(h * 0.20), int(h * 0.40)), slice(int(h * 0.80), int(h * 0.95))
    assert game_top[top].mean() > face_top[top].mean() + 15                 # the bright game picture is at the top of one, the dark webcam panel at the top of the other
    assert face_top[bottom].mean() > game_top[bottom].mean() + 8            # and the other way round at the bottom (a dark road is not as bright as the sky)
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert js.count("faceSwitch(") == 4 and "'Streamer on top'" in js and "'Gameplay on top'" in js    # the switch (defined once) is in the Editor, each project's toolbar and the Streams card


def test_the_box_title_really_is_a_white_box_with_black_words_in_the_preview(api):
    import cv2
    from pathlib import Path
    from wantedclip.captions import HOOK_STYLES

    def band(style):
        code, jpg, _ = api.call("POST", "/api/editor/sample-preview", {"reframe": "facecam", "size": "large", "title_text": "Typical Gamer",
                                                                      "design": {"hook_style": style, "title_y": 8, "caption_y": 90}, "t": 1.6}, raw=True)
        assert code == 200
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_GRAYSCALE)
        h = img.shape[0]
        return img[int(h * 0.04):int(h * 0.12)]
    box, clean = band("box"), band("clean")
    assert (box > 235).mean() > 0.12 and (box < 60).mean() > 0.02          # a lot of white (the box) with dark words on it
    assert (box > 235).mean() > (clean > 235).mean() * 3                    # not the thin white words of the other style
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    for key, v in HOOK_STYLES.items():                                      # the swatches of the Editor show what each style really looks like
        assert f"{key}: ['{v['color'].upper()}', '{v['edge'].upper()}']" in js


def test_the_whole_game_picture_can_be_kept_even_where_the_facecam_sits():
    frame = sample_frame()
    cut, whole = [], []
    _compose_facecam(frame, 1080, 1920, BOX, False, "black", None, cut)
    _compose_facecam(frame, 1080, 1920, BOX, False, "black", {"game_whole": 1}, whole)
    gx0, gy0, gx1, gy1 = next((x0, y0, x1, y1) for name, x0, y0, x1, y1 in cut if name == "Game")
    a = _compose_facecam(frame, 1080, 1920, BOX, False, "black", None)
    b = _compose_facecam(frame, 1080, 1920, BOX, False, "black", {"game_whole": 1})
    assert np.abs(a[gy0:gy1, gx0:gx1].astype(int) - b[gy0:gy1, gx0:gx1].astype(int)).mean() > 5     # with game_whole the game panel shows more of the picture
    assert lay.clean_layout({"game_whole": 1}) == {"game_whole": 1} and lay.clean_layout({"game_whole": 0}) == {}


def test_a_clip_can_have_its_own_framing_that_overrides_the_projects(api, video):
    pid = create(api, video, reframe="facecam", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"framing": {"face_zoom": 60, "game_y": 30}})
    assert code == 200 and c["framing"] == {"face_zoom": 60, "game_y": 30}
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"framing": {"face_zoom": 999}})
    assert code == 200 and c["framing"]["face_zoom"] == 250                            # out-of-range numbers are clamped like anywhere else
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"framing": {}})
    assert code == 200 and "framing" not in c                                          # empty = back to the project's own layout


@needs_ffmpeg
def test_a_clips_own_framing_really_changes_the_exported_picture(tmp_path):
    import cv2
    import subprocess
    from wantedclip import pipeline
    from wantedclip.highlights import Clip
    from wantedclip.media import probe
    png = tmp_path / "sample.png"
    cv2.imwrite(str(png), sample_frame())
    video = tmp_path / "game.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "15", "-i", str(png), "-f", "lavfi", "-i", "sine=frequency=300:duration=4",
                    "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)], check=True)
    info = probe(str(video))
    clip = Clip(start=0.0, end=3.5, score=50.0, title="t", hook="", reason="", scores={}, scorer="chat")
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    pipeline.render_clips(str(video), info, sample_words(), [clip], str(out_a), reframe="facecam", caption_style="none", hook=False, backdrop="black",
                          layout={"face_box": [1.5, 65, 25, 97]}, log=lambda *_: None)
    pipeline.render_clips(str(video), info, sample_words(), [clip], str(out_b), reframe="facecam", caption_style="none", hook=False, backdrop="black",
                          layout={"face_box": [1.5, 65, 25, 97], "face_zoom": 60}, log=lambda *_: None)
    fa = subprocess.run(["ffmpeg", "-v", "error", "-i", str(next(out_a.glob("*.mp4"))), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    fb = subprocess.run(["ffmpeg", "-v", "error", "-i", str(next(out_b.glob("*.mp4"))), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    a = cv2.imdecode(np.frombuffer(fa, np.uint8), cv2.IMREAD_COLOR)
    b = cv2.imdecode(np.frombuffer(fb, np.uint8), cv2.IMREAD_COLOR)
    assert a.shape == b.shape and float(np.abs(a.astype(int) - b.astype(int)).mean()) > 5          # the framing override really changed the picture


def test_a_clip_can_have_its_own_on_screen_title_shown_the_whole_clip(api, video):
    from wantedclip.gui.store import render_signature, screen_title
    exp = {"hook": True, "title_mode": "hook", "caption_style": "pop", "reframe": "center", "res": "720"}
    clip = {"start": 0, "end": 5}
    assert screen_title(exp, "My stream", clip) == ""                                   # the hook line, as before
    assert screen_title(exp, "My stream", {**clip, "screen_text": "  GTA chase  "}) == "GTA chase"
    assert screen_title({**exp, "title_mode": "video"}, "My stream", {**clip, "screen_text": "Mine"}) == "Mine"   # beats the video name
    assert render_signature(clip, exp, None, "GTA chase") != render_signature(clip, exp, None, "")               # changing it means: export again
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"screen_text": "The car jump"})
    assert code == 200 and c["screen_text"] == "The car jump"
    _, p, _ = api.call("GET", f"/api/projects/{pid}")
    assert p["clips"][0]["stale"] is True
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"screen_text": ""})
    assert code == 200 and "screen_text" not in c
