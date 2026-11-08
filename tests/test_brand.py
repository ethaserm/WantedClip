"""Logo watermark and progress bar."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from freeopusclip.brand import DEFAULTS, apply_logo, clean_brand, prepare_logo, resolve_brand
from freeopusclip.captions import build_ass
from freeopusclip.highlights import Clip
from freeopusclip.media import ffmpeg_has_filter, probe
from freeopusclip.render import RenderOptions, render_clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
needs_ass = pytest.mark.skipif(shutil.which("ffmpeg") is None or not ffmpeg_has_filter("ass"), reason="no libass")


def test_clean_brand_keeps_only_valid_values():
    good = {"logo": True, "logo_pos": "bottom-left", "logo_size": "large", "logo_opacity": 55, "bar": True,
            "bar_color": "#00e676", "bar_pos": "top", "bar_size": "thick"}
    out = clean_brand(good)
    assert out == {**good, "bar_color": "#00E676"}
    assert clean_brand({"logo": "yes", "logo_pos": "middle", "logo_size": "huge", "logo_opacity": "x", "bar_color": "red",
                        "bar_pos": "left", "evil": "{\\an1}", "bar_size": 3}) == {}
    assert clean_brand(None) == {} and clean_brand("x") == {} and clean_brand({"logo_opacity": True}) == {}
    assert clean_brand({"logo_opacity": 5})["logo_opacity"] == 20 and clean_brand({"logo_opacity": 500})["logo_opacity"] == 100
    assert resolve_brand({"bar": True}) == {**DEFAULTS, "bar": True}


def _logo_file(tmp_path, name="logo.png", size=(200, 100), colour=(0, 0, 255, 255)):
    img = np.zeros((size[1], size[0], 4), np.uint8)
    img[:] = colour
    cv2.imwrite(str(tmp_path / name), img)
    return tmp_path / name


@pytest.mark.parametrize("pos,corner", [("top-left", (0, 0)), ("top-right", (1, 0)), ("bottom-left", (0, 1)), ("bottom-right", (1, 1))])
def test_logo_goes_in_the_chosen_corner_at_the_chosen_size(tmp_path, pos, corner):
    path = _logo_file(tmp_path)
    frame = np.full((640, 360, 3), 100, np.uint8)
    prep = prepare_logo(path, (360, 640), {"logo_pos": pos, "logo_size": "medium", "logo_opacity": 100})
    h, w = prep.inv_alpha.shape[:2]
    assert abs(w - 360 * 0.18) <= 1 and abs(h - w / 2) <= 1                    # keeps its shape
    assert (prep.x < 180) == (corner[0] == 0) and (prep.y < 320) == (corner[1] == 0)
    apply_logo(frame, prep)
    assert tuple(frame[prep.y + h // 2, prep.x + w // 2]) == (0, 0, 255)       # the logo's colour (BGR red)
    assert tuple(frame[0, 0]) == (100, 100, 100) or corner == (0, 0)           # nothing painted elsewhere
    outside = frame.copy()
    outside[prep.y:prep.y + h, prep.x:prep.x + w] = 100
    assert (outside == 100).all()


def test_logo_transparency_and_opacity_blend_with_the_picture(tmp_path):
    img = np.zeros((50, 100, 4), np.uint8)
    img[:, :50] = (255, 255, 255, 255)           # left half solid white, right half fully transparent
    cv2.imwrite(str(tmp_path / "half.png"), img)
    frame = np.zeros((400, 400, 3), np.uint8)
    prep = prepare_logo(tmp_path / "half.png", (400, 400), {"logo_pos": "top-left", "logo_size": "large", "logo_opacity": 50})
    apply_logo(frame, prep)
    h, w = prep.inv_alpha.shape[:2]
    left, right = frame[prep.y + h // 2, prep.x + w // 4], frame[prep.y + h // 2, prep.x + 3 * w // 4]
    assert all(120 <= v <= 135 for v in left)                                   # 50% of white over black
    assert tuple(right) == (0, 0, 0)                                            # transparent part leaves the video alone


def test_unreadable_logo_gives_none(tmp_path):
    (tmp_path / "x.png").write_bytes(b"not an image")
    assert prepare_logo(tmp_path / "x.png", (360, 640), {}) is None
    assert prepare_logo(tmp_path / "missing.png", (360, 640), {}) is None


def test_progress_bar_is_part_of_the_subtitle_file_only_when_on():
    base = build_ass([], 10.0, (1080, 1920))
    assert "\\p1" not in base
    on = build_ass([], 10.0, (1080, 1920), brand={"bar": True, "bar_color": "#FF0000", "bar_size": "thick", "bar_pos": "top"})
    line = next(ln for ln in on.splitlines() if "\\p1" in ln)
    assert "\\pos(0,0)" in line and "&H0000FF&" in line and "\\t(0,10000,\\fscx100)" in line and "m 0 0 l 1080 0 1080 29 0 29" in line
    assert "\\p1" not in build_ass([], 10.0, (1080, 1920), brand={"bar": False, "logo": True})
    bottom = next(ln for ln in build_ass([], 4.0, (720, 1280), brand={"bar": True}).splitlines() if "\\p1" in ln)
    assert f"\\pos(0,{1280 - 12})" in bottom


def _solid_video(tmp_path, secs=10, colour="black"):
    f = tmp_path / "solid.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:size=320x180:rate=30:duration={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=300:duration={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(f)], check=True)
    return f


def _frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe",
                          "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


@needs_ass
def test_rendered_progress_bar_fills_up_over_the_clip(tmp_path):
    video = _solid_video(tmp_path)
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "bar.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50), [], out, work,
                RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none",
                              brand={"bar": True, "bar_color": "#00FF00", "bar_pos": "bottom", "bar_size": "thick"}), None, "bar")
    fractions = []
    for t in (1.0, 5.0, 9.0):
        f = _frame(out, t)
        row = f[-2]                                              # inside the bar (the bottom of the frame)
        green = (row[:, 1] > 150) & (row[:, 0] < 90) & (row[:, 2] < 90)
        fractions.append(green.mean())
        assert not ((f[len(f) // 2][:, 1] > 150).any())          # nothing green in the middle of the picture
    assert 0.03 < fractions[0] < 0.20 and 0.40 < fractions[1] < 0.60 and 0.80 < fractions[2] <= 1.0
    assert fractions[0] < fractions[1] < fractions[2]


@needs_ffmpeg
def test_rendered_logo_appears_on_every_frame_where_asked(tmp_path):
    video = _solid_video(tmp_path)
    logo = _logo_file(tmp_path, colour=(255, 255, 255, 255))
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "logo.mp4"
    kw = dict(size=(180, 320), reframe="center", hook=False, caption_style="none", logo=str(logo))
    render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50), [], out, work,
                RenderOptions(brand={"logo": True, "logo_pos": "top-left", "logo_size": "large", "logo_opacity": 100}, **kw), None, "logo")
    for t in (0.5, 6.0):
        f = _frame(out, t)
        top_left, bottom_right = f[20:35, 12:40], f[-40:, -40:]
        assert top_left.mean() > 200 and bottom_right.mean() < 20                # white logo top-left, black elsewhere
    off = tmp_path / "nologo.mp4"                                                # asked off: the file is ignored
    render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50), [], off, work,
                RenderOptions(brand={"logo": False}, **kw), None, "nologo")
    assert _frame(off, 1.0)[20:35, 12:40].mean() < 20
    # a logo that is switched on but whose file has gone is skipped, not fatal
    ghost = tmp_path / "ghost.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50), [], ghost, work,
                RenderOptions(brand={"logo": True}, **{**kw, "logo": str(tmp_path / "gone.png")}), None, "ghost")
    assert probe(str(ghost)).has_audio


# ---------------------------------------------------------------- whole screen on black, with a title above

@needs_ass
def test_letterbox_layout_shows_the_whole_picture_on_black_with_a_title_on_top(tmp_path):
    video = _solid_video(tmp_path, colour="blue")                         # a 16:9 picture, all blue
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "lb.mp4"
    r = render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50, hook="BIG TITLE UP HERE"), [], out, work,
                    RenderOptions(size=(360, 640), reframe="letterbox", caption_style="none", hook=True), None, "lb")
    assert r.mode == "letterbox"
    for t in (1.0, 8.5):                                                  # the title stays for the whole clip, not just 3 s
        f = _frame(out, t)
        h, w = f.shape[:2]
        middle = f[h // 2]
        assert (middle[:, 0] > 150).mean() > 0.95 and (middle[:, 2] < 60).all()       # the full-width blue picture in the middle
        assert f[int(h * 0.02)].max() < 30 and f[-5].max() < 30                       # black at the very top and bottom
        top_area = f[int(h * 0.04):int(h * 0.30)]
        assert (top_area.min(axis=2) > 200).sum() > 100                              # white title letters in the black space above
    # the picture is not cropped: its height is exactly 16:9 of the full width
    f = _frame(out, 1.0)
    col = f[:, f.shape[1] // 2, 0]
    rows = (col > 150).nonzero()[0]
    assert abs((rows.max() - rows.min() + 1) - 360 * 9 / 16) < 6


@needs_ass
def test_whole_screen_layout_can_have_a_blurred_backdrop_instead_of_black(tmp_path):
    video = _solid_video(tmp_path, colour="blue")
    work = tmp_path / "w"
    work.mkdir()
    results = {}
    for backdrop in ("black", "blur"):
        out = tmp_path / f"{backdrop}.mp4"
        render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50, hook="TITLE ON TOP"), [], out, work,
                    RenderOptions(size=(360, 640), reframe="letterbox", backdrop=backdrop, caption_style="none", hook=True), None, backdrop)
        results[backdrop] = _frame(out, 2.0)
    black, blur = results["black"], results["blur"]
    h = black.shape[0]
    band = slice(int(h * 0.22), int(h * 0.30))                      # between the title and the picture
    assert black[band].mean() < 12                                  # black: nothing there
    assert blur[band, :, 0].mean() > 40 and blur[band, :, 2].mean() < 40     # blurred: a dimmed copy of the (blue) picture
    for f in (black, blur):                                         # the picture itself is the same in both, and the title is on top
        assert (f[f.shape[0] // 2][:, 0] > 150).mean() > 0.95
        assert (f[int(h * 0.04):int(h * 0.30)].min(axis=2) > 200).sum() > 100
