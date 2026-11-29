"""Exporting a clip makes the next picture while the encoder takes the last one and the decoder prepares the next ones (threads for the two pipes).
It must give the same video as before, never hang (encoder dying, cancelling) and never leave a thread behind."""
import io
import shutil
import subprocess
import threading
import time

import cv2
import numpy as np
import pytest

from wantedclip import render
from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import RenderOptions, _AsyncWriter, _Prefetch, render_clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def threads_named(*names):
    return [t for t in threading.enumerate() if t.name in names and t.is_alive()]


def wait_for_no_thread(*names, seconds=10):
    """None of these threads is still alive, waited for (not asserted the instant render_clip returns): under heavy
    parallel load a background thread can take a little longer than usual to actually finish."""
    end = time.time() + seconds
    while time.time() < end:
        if not threads_named(*names):
            return
        time.sleep(0.05)
    assert not threads_named(*names)


# ----------------------------------------------------------------------------- the two helpers on their own

def test_the_decoder_is_read_ahead_in_order_and_the_short_end_is_kept():
    data = bytes(range(250)) * 4                                       # 1000 bytes: ten whole pictures of 100 bytes
    ahead = _Prefetch(io.BytesIO(data), 100, depth=2)
    got = [ahead.read(100) for _ in range(10)]
    assert b"".join(got) == data and all(len(g) == 100 for g in got)
    assert ahead.read(100) == b"" and ahead.read(100) == b""           # the end, as often as it is asked
    odd = _Prefetch(io.BytesIO(b"x" * 250), 100)
    assert [len(odd.read(100)) for _ in range(4)] == [100, 100, 50, 0]  # the last, short piece is given before the end
    ahead.close()
    odd.close()


def test_reading_ahead_stops_when_nobody_reads_any_more():
    class Endless:
        def read(self, n):
            time.sleep(0.001)
            return b"z" * n
    ahead = _Prefetch(Endless(), 1000, depth=3)
    assert ahead.read(1000) == b"z" * 1000
    ahead.close()
    ahead.thread.join(timeout=3)
    assert not ahead.thread.is_alive()                                 # it did not stay blocked on a full queue


def test_pictures_are_sent_in_order_and_the_stream_is_closed_at_the_end():
    class Sink(io.BytesIO):
        closed_by_us = False

        def close(self):
            self.closed_by_us = True
    sink = Sink()
    w = _AsyncWriter(sink, depth=2)
    for k in range(20):
        w.write(bytes([k]) * 10)
    w.close()
    assert sink.getvalue() == b"".join(bytes([k]) * 10 for k in range(20)) and sink.closed_by_us
    assert not w.thread.is_alive()


def test_an_encoder_that_dies_is_reported_without_a_hang():
    class Dying:
        def __init__(self):
            self.n = 0

        def write(self, data):
            self.n += 1
            if self.n == 3:
                raise BrokenPipeError("the encoder is gone")

        def close(self):
            pass
    w = _AsyncWriter(Dying(), depth=2)
    with pytest.raises(BrokenPipeError):
        for _ in range(200):                                           # far more than the queue holds: the writer keeps emptying it after the error
            w.write(b"x" * 10)
    with pytest.raises(BrokenPipeError):
        w.close()
    assert not w.thread.is_alive()


# ----------------------------------------------------------------------------- a whole export

@pytest.fixture
def moving(tmp_path):
    f = tmp_path / "moving.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=6", "-f", "lavfi", "-i", "sine=frequency=300:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(f)], check=True)
    return f


def frames(path, times):
    out = []
    for t in times:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
        out.append(cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR))
    return out


@needs_ffmpeg
def test_an_export_has_every_picture_in_order_with_its_sound_and_no_thread_is_left(moving, tmp_path):
    opts = RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none", zoom="off")
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "out.mp4"
    done = []
    render_clip(str(moving), probe(str(moving)), Clip(0.5, 4.5, 60.0), [], out, work, opts, None, "c", on_progress=done.append)
    info = probe(str(out))
    n = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(out)], capture_output=True,
                           text=True, check=True).stdout.strip())
    assert (info.width, info.height) == (360, 640) and info.has_audio and abs(info.duration - 4.0) < 0.2 and n == 120      # 4 s at 30 pictures a second
    a, b, c = frames(out, (0.2, 2.0, 3.8))
    assert float(np.abs(a.astype(int) - b.astype(int)).mean()) > 3 and float(np.abs(b.astype(int) - c.astype(int)).mean()) > 3     # the picture moves: pictures are not repeated or frozen
    assert done and done[-1] == 1.0 and done == sorted(done)                                                                        # progress only goes forward
    wait_for_no_thread("decode-ahead", "encode-behind")


@needs_ffmpeg
def test_cancelling_an_export_stops_it_cleanly(moving, tmp_path):
    class Stop(Exception):
        pass

    def cancel(fraction):
        if fraction > 0.3:
            raise Stop()
    opts = RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none")
    work = tmp_path / "w"
    work.mkdir()
    t0 = time.time()
    with pytest.raises(Stop):
        render_clip(str(moving), probe(str(moving)), Clip(0.0, 6.0, 60.0), [], tmp_path / "out.mp4", work, opts, None, "c", on_progress=cancel)
    assert time.time() - t0 < 30
    wait_for_no_thread("decode-ahead", "encode-behind")                                       # no thread keeps running after a cancel


@needs_ffmpeg
def test_an_encoder_that_cannot_start_is_reported_as_an_error_and_not_a_hang(moving, tmp_path, monkeypatch):
    real = subprocess.Popen

    def broken(cmd, *a, **k):
        if cmd and cmd[0] == "ffmpeg" and "libx264" in cmd:
            cmd = [*cmd[:-1], str(tmp_path / "no" / "such" / "folder" / "out.mp4")]          # the encoder cannot write its file and stops at once
        return real(cmd, *a, **k)
    monkeypatch.setattr(render.subprocess, "Popen", broken)
    opts = RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none")
    work = tmp_path / "w"
    work.mkdir()
    t0 = time.time()
    with pytest.raises(RuntimeError):
        render_clip(str(moving), probe(str(moving)), Clip(0.0, 5.0, 60.0), [], tmp_path / "out.mp4", work, opts, None, "c")
    assert time.time() - t0 < 30
    wait_for_no_thread("decode-ahead", "encode-behind")
