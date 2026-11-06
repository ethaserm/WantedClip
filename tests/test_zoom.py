import shutil
import subprocess

import cv2
import numpy as np
import pytest

from freeopusclip.highlights import Clip
from freeopusclip.media import probe
from freeopusclip.render import RenderOptions, render_clip
from freeopusclip.zoom import MIN_HOLD, PUNCH, SUBTLE_END, zoom_curve

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


def sentences(n, gap=2.0):
    """n one-line sentences, one every `gap` seconds (output-timeline words)."""
    out = []
    for k in range(n):
        t = 0.2 + k * gap
        out += [W(f"word{k}a", t, t + 0.4), W(f"word{k}b.", t + 0.5, t + 0.9)]
    return out


def test_off_and_unknown_modes_do_not_zoom():
    assert (zoom_curve("off", 100, 30, sentences(5)) == 1).all() and len(zoom_curve("off", 100, 30, [])) == 100
    assert (zoom_curve("bogus", 100, 30, sentences(5)) == 1).all()
    assert len(zoom_curve("dynamic", 0, 30, [])) == 0 and len(zoom_curve("subtle", 1, 30, [])) == 1


def test_subtle_is_a_slow_steady_push_in():
    z = zoom_curve("subtle", 300, 30, [])
    assert z[0] == 1.0 and abs(z[-1] - SUBTLE_END) < 1e-9 and (np.diff(z) >= 0).all()


def test_dynamic_alternates_between_far_and_close_without_jumping():
    z = zoom_curve("dynamic", 30 * 20, 30, sentences(10, gap=2.0))
    assert z.min() >= 1.0 - 1e-9 and z.max() <= PUNCH + 1e-9
    assert z[10] < 1.01                                                         # the opening is left alone
    assert z.max() > PUNCH - 0.02 and (z > PUNCH - 0.02).any() and (z < 1.02)[60:].any()   # it goes in, and comes back out
    assert np.abs(np.diff(z)).max() < 0.03                                      # eased: no frame-to-frame jump
    changes = np.where(np.abs(np.diff(np.round(z, 2))) > 0.0049)[0]
    assert len(changes) >= 6


def test_dynamic_changes_are_spaced_out_even_with_very_short_sentences():
    z = zoom_curve("dynamic", 30 * 12, 30, sentences(40, gap=0.3))
    turning = [i for i in range(2, len(z) - 1) if (z[i] - z[i - 1]) * (z[i + 1] - z[i]) < 0]
    assert all(b - a >= MIN_HOLD * 30 * 0.6 for a, b in zip(turning, turning[1:]))     # the camera doesn't flutter


def test_dynamic_without_words_stays_still():
    assert (zoom_curve("dynamic", 200, 30, []) == 1).all()


def _box_video(tmp_path):
    f = tmp_path / "box.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=640x360:r=30:d=12,drawbox=x=270:y=130:w=100:h=100:color=white:t=fill",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=12", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)],
                   check=True)
    return f


def _box_width(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe",
                          "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
    row = img[img.shape[0] // 2]
    return int((row > 128).sum())


@needs_ffmpeg
@pytest.mark.parametrize("mode", ["center", "fit"])
def test_rendered_zoom_makes_the_subject_bigger(tmp_path, mode):
    video = _box_video(tmp_path)
    work = tmp_path / "w"
    work.mkdir()
    base = dict(size=(180, 320), reframe=mode, hook=False, caption_style="none")
    plain = tmp_path / "plain.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 12.0, 50), [], plain, work, RenderOptions(**base), None, "plain")
    zoomed = tmp_path / "subtle.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 12.0, 50), [], zoomed, work, RenderOptions(zoom="subtle", **base), None, "subtle")
    w0, w_start, w_end = _box_width(plain, 11.0), _box_width(zoomed, 0.1), _box_width(zoomed, 11.5)
    assert w0 > 20 and abs(w_start - w0) <= 2                                   # starts at the normal size
    assert 1.03 < w_end / w0 < 1.10                                              # ends about 6% closer
    assert abs(probe(str(zoomed)).duration - 12.0) < 0.35 and probe(str(zoomed)).has_audio


@needs_ffmpeg
def test_rendered_dynamic_zoom_follows_the_sentences(tmp_path):
    video = _box_video(tmp_path)
    work = tmp_path / "w"
    work.mkdir()
    words = sentences(6, gap=2.0)                                                # a sentence every 2 s: the camera changes about every 2.5 s
    out = tmp_path / "dyn.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 12.0, 50), words, out, work,
                RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none", zoom="dynamic"), None, "dyn")
    widths = [_box_width(out, t) for t in (0.3, 3.0, 4.5, 6.5, 8.0, 10.5)]
    base = min(widths)
    assert max(widths) / base > 1.08 and widths[0] <= base + 2                    # some stretches are closer, the start isn't
