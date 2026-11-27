"""A recording that changes picture size part-way through (a stream that switches quality while it is recorded) must still give a clean clip.

The size of a recording is read once, from its start. The pictures of the clip are then read from the decoder as raw bytes of that size, so when the
real pictures are another size every picture is cut in the wrong places: stripes and copies of the picture, which is what a clip looked like when this
went wrong."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from wantedclip import render
from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import RenderOptions, render_clip, true_size

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture
def recordings(tmp_path):
    """A transport stream whose first two seconds are 640x360 (plain red) and the rest 320x180 (a gradient that does not move), and that second part on its own."""
    def make(name, graph, size):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", graph, "-f", "lavfi", "-i", "sine=frequency=300:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30",
                        "-c:a", "aac", "-shortest", str(tmp_path / name)], check=True)
    make("a.mp4", "color=c=red:s=640x360:r=30:d=2", "640x360")
    make("b.mp4", "color=c=black:s=320x180:r=30:d=2,geq=r='X*255/W':g='Y*255/H':b='128'", "320x180")
    (tmp_path / "list.txt").write_text("file 'a.mp4'\nfile 'b.mp4'\n")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tmp_path / "list.txt"), "-c", "copy", "-f", "mpegts", str(tmp_path / "c.ts")], check=True)
    return tmp_path / "c.ts", tmp_path / "b.mp4"


def frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def test_the_size_that_counts_is_the_size_where_the_clip_is(recordings):
    ts, _ = recordings
    info = probe(str(ts))
    assert (info.width, info.height) == (640, 360)                                   # what the start of the file says
    said = []
    assert true_size(str(ts), info, 0.3, said.append) is info and not said            # the start: the same
    here = true_size(str(ts), info, 2.6, said.append)
    assert (here.width, here.height) == (320, 180) and here.fps == info.fps and (info.width, info.height) == (640, 360) and "320x180" in said[0]
    assert true_size(str(ts) + ".missing", info, 2.6) is info                          # a file that cannot be read changes nothing


def test_a_clip_from_after_the_change_looks_like_the_same_picture_from_a_plain_file(recordings, tmp_path):
    ts, plain = recordings
    opts = RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none")
    results = {}
    for name, src, start in (("changed", ts, 2.6), ("plain", plain, 0.2)):
        work = tmp_path / f"w_{name}"
        work.mkdir()
        out = tmp_path / f"{name}.mp4"
        render_clip(str(src), probe(str(src)), Clip(start, start + 0.8, 50), [], out, work, opts, None, name)
        results[name] = frame(out, 0.4).astype(np.int16)
    assert results["changed"].shape == results["plain"].shape == (320, 180, 3)
    assert float(np.abs(results["changed"] - results["plain"]).mean()) < 12              # the same gradient, not torn into stripes and copies
    left, right = results["changed"][:, :30, 2].mean(), results["changed"][:, -30:, 2].mean()
    assert right - left > 40                                                           # and still a gradient from left to right


def test_a_recording_that_does_not_change_is_left_alone(tmp_path):
    f = tmp_path / "plain.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    info = probe(str(f))
    assert true_size(str(f), info, 1.0) is info
