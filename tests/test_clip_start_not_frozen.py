"""A clip cut from a live stream recording (.ts, which has a start time of its own) must not start with a frozen picture."""
import shutil
import subprocess

import numpy as np
import pytest

from wantedclip import pipeline
from wantedclip.highlights import Clip
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def frozen_at_start(path, frames=60):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", str(frames), "-vf", "scale=96:170,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8).reshape(-1, 170, 96).astype(np.int16)
    run = 0
    for i in range(1, len(a)):
        if np.abs(a[i] - a[i - 1]).mean() < 0.01:
            run += 1
        else:
            break
    return run


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["ts", "mp4"])
def test_a_clip_from_a_stream_recording_starts_moving(tmp_path, kind):
    src = tmp_path / f"stream.{kind}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=20", "-f", "lavfi", "-i", "sine=f=300:d=20", "-c:v", "libx264", "-preset", "veryfast",
                    "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-pix_fmt", "yuv420p", "-c:a", "aac"] + (["-f", "mpegts"] if kind == "ts" else []) + [str(src)], check=True)
    info = probe(str(src))
    out = tmp_path / "out"
    pipeline.render_clips(str(src), info, [], [Clip(start=7.0, end=13.0, score=1.0, title="t", hook="")], str(out), [0], reframe="center", size=(540, 960), log=lambda *_: None)
    clip = next(out.glob("*.mp4"))
    assert frozen_at_start(clip) <= 2                                     # moving from the first picture (a still start of half a second or more is the bug)
    assert abs(probe(str(clip)).duration - 6.0) < 0.3                       # and it is as long as it should be
