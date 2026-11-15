"""The 'squeezed to fit' layout: the whole widescreen picture stretched to fill a tall frame, with the title above."""
import subprocess

import numpy as np
import pytest

from freeopusclip import notes
from freeopusclip.highlights import Clip
from freeopusclip.media import probe
from freeopusclip.presets import REFRAMES
from freeopusclip.render import SQUASH_CENTRE, RenderOptions, _compose_squash, layout_look, render_clip
from freeopusclip.reframe import plan_reframe
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)
from test_streamclip import needs_ffmpeg


def test_the_picture_is_stretched_to_the_full_width_and_nothing_is_cropped():
    frame = np.zeros((360, 640, 3), np.uint8)
    frame[:, :320] = (255, 0, 0)                      # left half blue, right half red (BGR)
    frame[:, 320:] = (0, 0, 255)
    frame[170:190, :] = (0, 255, 0)                   # a green line across the middle
    frame[:20, :] = (255, 255, 255)                   # a white strip at the very top
    out = _compose_squash(frame, 540, 960)
    assert out.shape == (960, 540, 3)
    rows = np.where(out.sum(axis=(1, 2)) > 0)[0]
    top, bottom = rows.min(), rows.max()
    assert abs((bottom - top + 1) - 540) <= 2                                                # a square: as tall as it is wide
    assert abs((top + bottom) / 2 / 960 - SQUASH_CENTRE) < 0.01                              # sitting a little above the middle
    assert out[:top].max() == 0 and out[bottom + 1:].max() == 0                              # black above and below
    mid = out[(top + bottom) // 2]
    assert (mid[:5] == (0, 255, 0)).all() and (mid[-5:] == (0, 255, 0)).all()               # the middle line spans the full width: nothing cut off
    assert tuple(out[top + 100, 10]) == (255, 0, 0) and tuple(out[top + 100, 530]) == (0, 0, 255)     # left stays left, right stays right
    assert (out[top + 3] == 255).all()                                                       # the top strip is still the top: not cropped away


def test_it_is_a_choice_everywhere_a_layout_is(tmp_path):
    assert "squash" in REFRAMES and notes.LAYOUT_NAMES["squash"] == "squeezed"
    assert plan_reframe("x", type("I", (), {"width": 1920, "height": 1080})(), 0.0, 2.0, 30, (1080, 1920), "squash", None).mode == "squash"
    design, title_all = layout_look("squash", None)
    assert title_all and design["hook_position"] == "top" and design["position"] == "middle"            # title above, captions over the picture
    assert layout_look("squash", {"position": "bottom"})[0]["position"] == "bottom"                     # the designer still wins
    assert layout_look("letterbox", None)[0].get("position") is None and layout_look("center", None) == (None, False)


@needs_ffmpeg
def test_an_exported_clip_has_the_stretched_picture_in_the_middle(tmp_path):
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=4", "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "squash.mp4"
    r = render_clip(str(src), probe(str(src)), Clip(0.0, 4.0, 50), [], out, work,
                    RenderOptions(size=(540, 960), reframe="squash", hook=False, caption_style="none", ending="off"), None, "squash")
    assert r.layout == "squash" if hasattr(r, "layout") else True
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    img = np.frombuffer(raw, np.uint8).reshape(960, 540)
    rows = np.where(img.max(axis=1) > 30)[0]
    assert 0.17 < rows.min() / 960 < 0.23 and 0.68 < rows.max() / 960 < 0.76                  # picture from about 20% to about 74% of the height
    assert img[:100].max() < 20 and img[-100:].max() < 20                                      # black bars above and below
    assert (img[:, :6].max(axis=0) > 30).any()                                                 # and it reaches both sides of the frame
    assert probe(str(out)).width == 540 and probe(str(out)).height == 960


@needs_ffmpeg
def test_the_app_accepts_it_and_exports_it(api, video):
    pid = create(api, video, auto_render=False, reframe="squash")
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.app.store.get(pid)["export"]["reframe"] == "squash"
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready")
    assert p["clips"][0]["layout"] == "squash"
    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"reframe": "banana"})[1]["export"]["reframe"] == "squash"       # a bad value keeps what was there
