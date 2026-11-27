"""Speed, colour looks and transitions of the clips on the video editor's main track."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editdoc, editrender
from wantedclip.media import probe
from wantedclip.render import GRADE_FILTERS

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
W, H = 1080, 1920


def make(path, colour, seconds, hz=440, size="640x360"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:s={size}:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=frequency={hz}:d={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def edit_of(tmp_path, *pieces):
    """An edit with one piece per (colour, seconds, extra settings)."""
    doc = editdoc.new_doc("t")
    for n, (colour, seconds, extra) in enumerate(pieces):
        f = make(tmp_path / f"p{n}.mp4", colour, seconds)
        info = probe(str(f))
        mid = f"m00000{n + 1}"
        doc["media"][mid] = editdoc.media_entry(mid, f"p{n}", f, owned=False, duration=info.duration, width=info.width, height=info.height, fps=info.fps, audio=True)
        doc["main"].append({**editdoc.piece_for(doc, mid), **extra})
    return doc


def frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def level(path, hz, t0, t1, sr=8000):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)[int(t0 * sr):int(t1 * sr)]
    x = x * np.hanning(len(x))
    return float(np.abs(np.fft.rfft(x))[int(round(hz * len(x) / sr))] / (len(x) / 4))


# ---------------------------------------------------------------- the document

def test_the_settings_of_a_piece_are_kept_in_range_and_speed_changes_how_long_it_lasts():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "v.mp4", "/v.mp4", owned=False, duration=20, width=640, height=360, fps=30, audio=True)
    p = editdoc.piece_for(doc, "m000001", 0, 8)
    assert {k: p[k] for k in editdoc.PIECE_DEFAULTS} == editdoc.PIECE_DEFAULTS and editdoc.piece_seconds(p) == 8.0
    raw = [{**p, "speed": 99, "filter": "neon", "bright": 5, "contrast": 0, "sat": -3, "trans": "spin", "trans_len": 99},
           {**p, "id": "c000002", "speed": 0.5, "filter": "bw", "bright": -0.25, "contrast": 1.4, "sat": 0.0, "trans": "fade", "trans_len": 1.2},
           {**p, "id": "c000003", "speed": "fast", "trans_len": "long"}, {"media": "m000001", "in": 0, "out": 2}]
    a, b, c, d = editdoc.clean_main(raw, doc["media"])
    assert (a["speed"], a["filter"], a["bright"], a["contrast"], a["sat"], a["trans"], a["trans_len"]) == (4.0, "none", 0.5, 0.5, 0.0, "none", 2.0)
    assert (b["speed"], b["filter"], b["bright"], b["contrast"], b["sat"], b["trans"], b["trans_len"]) == (0.5, "bw", -0.25, 1.4, 0.0, "fade", 1.2)
    assert (c["speed"], c["trans_len"]) == (1.0, 0.6) and d["speed"] == 1.0 and d["trans"] == "none"                         # nothing sent means the usual
    doc["main"] = [a, b]
    assert editdoc.piece_seconds(a) == 2.0 and editdoc.piece_seconds(b) == 16.0 and editdoc.duration(doc) == 18.0                 # 8 s at 4x, 8 s at half speed
    assert tuple(editdoc.FILTERS[1:]) == tuple(GRADE_FILTERS)                                                                    # the same looks as the app's own clips


# ---------------------------------------------------------------- speed

@needs_ffmpeg
@pytest.mark.parametrize("speed,expected", [(2.0, 2.0), (0.5, 8.0), (4.0, 1.0), (0.25, 16.0)])
def test_a_clip_plays_faster_or_slower_and_the_finished_video_is_as_long_as_the_timeline_says(tmp_path, speed, expected):
    doc = edit_of(tmp_path, ("blue", 4, {"speed": speed}))
    assert editdoc.duration(doc) == pytest.approx(expected, abs=0.01)
    out = editrender.export(doc, tmp_path / "o.mp4")
    info = probe(str(out))
    assert info.has_audio and abs(info.duration - expected) < 0.35
    assert level(out, 440, 0.2, min(expected, 1.0) - 0.1) > 0.05 and level(out, 880, 0.2, min(expected, 1.0) - 0.1) < 0.02      # the pitch stays: it is only faster or slower


@needs_ffmpeg
def test_what_follows_a_sped_up_clip_starts_where_the_timeline_says(tmp_path):
    doc = edit_of(tmp_path, ("red", 4, {"speed": 2.0}), ("green", 3, {}))
    out = editrender.export(doc, tmp_path / "o.mp4")
    assert abs(probe(str(out)).duration - 5.0) < 0.3
    f_red, f_green = frame(out, 1.5), frame(out, 2.5)
    assert f_red[:, :, 2].mean() > 150 and f_red[:, :, 1].mean() < 60 and f_green[:, :, 1].mean() > 100 and f_green[:, :, 2].mean() < 60       # red until 2 s, then green


# ---------------------------------------------------------------- colour

@needs_ffmpeg
def test_colour_looks_and_the_three_sliders_change_the_picture(tmp_path):
    plain = editrender.export(edit_of(tmp_path, ("0x3070D0", 2, {})), tmp_path / "plain.mp4")
    mean = lambda path: frame(path, 1.0).reshape(-1, 3).mean(axis=0)                           # blue, green, red
    base = mean(plain)
    assert base[0] - base[2] > 60                                                              # clearly blue
    for name, extra in (("bw", {"filter": "bw"}), ("grey", {"sat": 0.0})):
        got = mean(editrender.export(edit_of(tmp_path, ("0x3070D0", 2, extra)), tmp_path / f"{name}.mp4"))
        assert abs(got[0] - got[2]) < 12, name                                                 # no colour left: blue, green and red are the same
    bright = mean(editrender.export(edit_of(tmp_path, ("0x3070D0", 2, {"bright": 0.3})), tmp_path / "bright.mp4"))
    dark = mean(editrender.export(edit_of(tmp_path, ("0x3070D0", 2, {"bright": -0.3})), tmp_path / "dark.mp4"))
    assert bright.mean() > base.mean() + 30 and dark.mean() < base.mean() - 30
    neutral = mean(editrender.export(edit_of(tmp_path, ("0x404040", 2, {})), tmp_path / "grey.mp4"))
    warm = mean(editrender.export(edit_of(tmp_path, ("0x404040", 2, {"filter": "warm"})), tmp_path / "warm.mp4"))
    assert abs(neutral[2] - neutral[0]) < 4 and warm[2] - warm[0] > 6                         # a grey picture gets warmer: more red, less blue


# ---------------------------------------------------------------- transitions

@needs_ffmpeg
def test_a_fade_dips_through_black_and_a_flash_through_white_without_changing_the_length(tmp_path):
    fade = edit_of(tmp_path, ("white", 3, {}), ("white", 3, {"trans": "fade", "trans_len": 1.0}))
    out = editrender.export(fade, tmp_path / "f.mp4")
    assert abs(probe(str(out)).duration - 6.0) < 0.3                                           # the timeline is as long as before: nothing overlaps
    assert frame(out, 1.5).mean() > 230 and frame(out, 4.5).mean() > 230                      # far from the cut: white
    assert frame(out, 2.97).mean() < 110 and frame(out, 3.02).mean() < 110                     # at the cut: nearly black
    assert level(out, 440, 5.0, 5.8) > 0.05                                                    # and the sound is there again afterwards
    flash = edit_of(tmp_path, ("black", 3, {}), ("black", 3, {"trans": "flash", "trans_len": 0.8}))
    out = editrender.export(flash, tmp_path / "w.mp4")
    assert frame(out, 1.0).mean() < 20 and frame(out, 3.0).mean() > 150 and frame(out, 5.0).mean() < 20


@needs_ffmpeg
def test_a_slide_comes_in_from_the_right_and_a_zoom_settles_in(tmp_path):
    slide = edit_of(tmp_path, ("red", 2, {}), ("green", 3, {"trans": "slide", "trans_len": 0.8}))
    out = editrender.export(slide, tmp_path / "s.mp4")
    assert abs(probe(str(out)).duration - 5.0) < 0.3
    early, late = frame(out, 2.4), frame(out, 3.2)
    left, right = early[:, : W // 4], early[:, 3 * W // 4:]
    assert left.mean() < 25 and right[:, :, 1].mean() > 100                                    # at first the left of the screen is still empty and the clip is coming in from the right
    assert late[:, :, 1].mean() > 100 and late[:, :, 2].mean() < 60 and late[:, : W // 4, 1].mean() > 100       # then it fills the screen
    zoom = edit_of(tmp_path, ("red", 2, {}), ("green", 3, {"trans": "zoom", "trans_len": 0.6}))
    out = editrender.export(zoom, tmp_path / "z.mp4")
    assert abs(probe(str(out)).duration - 5.0) < 0.3 and frame(out, 4.0)[:, :, 1].mean() > 100
    first = edit_of(tmp_path, ("red", 2, {"trans": "fade"}))                                   # a transition on the first clip means nothing
    assert editrender.export(first, tmp_path / "1.mp4").is_file()


def test_what_the_screen_offers_for_clips_is_what_the_server_accepts():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    names = lambda const: tuple(re.findall(r"\['(\w+)', '", re.search(rf"const {const} = \[(.*?)\];", js).group(1)))
    assert names("FILTER_NAMES") == editdoc.FILTERS and names("TRANS_NAMES") == editdoc.TRANSITIONS
    assert set(re.findall(r"(\w+): '", re.search(r"const FILTER_CSS = \{(.*?)\};", js, re.S).group(1))) == set(editdoc.FILTERS[1:])                 # a preview look for every look
    defaults = dict(re.findall(r"(\w+): ('?\w*\.?\w*'?)", re.search(r"const PIECE_DEFAULTS = \{(.*?)\};", js).group(1)))
    assert set(defaults) == set(editdoc.PIECE_DEFAULTS) and defaults["filter"] == "'none'" and defaults["trans"] == "'none'" and float(defaults["trans_len"]) == editdoc.PIECE_DEFAULTS["trans_len"]
    assert re.search(r"min: 25, max: 400", js) and editdoc.SPEED == (0.25, 4.0)
    assert re.search(r"'Brightness', 'bright', -50, 50,", js) and re.search(r"'Contrast', 'contrast', 50, 200,", js) and re.search(r"'Colour strength', 'sat', 0, 200,", js)
    assert re.search(r"'How long', 'trans_len', 20, 200,", js)
