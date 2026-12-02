"""Making clips and exports faster: the video chip (with the processor as the fallback), pictures made side by side, and the editor opening at once."""
import shutil
import subprocess

import numpy as np
import pytest
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import hwenc, pipeline
from wantedclip.highlights import Clip
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(autouse=True)
def fresh_chip_state():
    before = dict(hwenc._state)
    hwenc._state.update(mode="auto", checked=False, found=None, failed="")
    yield
    hwenc._state.clear()
    hwenc._state.update(before)


def pretend_a_chip(monkeypatch, encoder="h264_nvenc"):
    import threading
    for t in threading.enumerate():                                                     # the app looks for a chip in the background when it starts: let it finish first
        if t.name == "video-chip":
            t.join(30)
    hwenc._state.update(checked=False, found=None, failed="")
    if encoder not in [e for e, _ in hwenc.ENCODERS]:
        monkeypatch.setattr(hwenc, "ENCODERS", ((encoder, "Test"),) + tuple(hwenc.ENCODERS))          # a chip the real ffmpeg has never heard of: it passes the test here and fails the real export
    monkeypatch.setattr(hwenc, "_works", lambda enc, ffmpeg="ffmpeg": enc == encoder)


def test_without_a_chip_or_with_the_switch_off_the_processor_is_used(monkeypatch):
    monkeypatch.setattr(hwenc, "_works", lambda *a, **k: False)
    args, chip = hwenc.video_args((1080, 1920))
    assert not chip and args[:2] == ["-c:v", "libx264"] and "-crf" in args and hwenc.status()["using"] == ""
    pretend_a_chip(monkeypatch)
    hwenc._state.update(checked=False, found=None)
    hwenc.set_mode("off")
    assert hwenc.video_args((1080, 1920))[1] is False                                   # switched off: no chip even though there is one
    hwenc.set_mode("auto")
    args, chip = hwenc.video_args((1080, 1920))
    assert chip and args[:2] == ["-c:v", "h264_nvenc"] and "-b:v" in args and "-crf" not in args and hwenc.status()["using"] == "NVIDIA"


def test_the_first_chip_that_works_is_used_and_the_bitrate_follows_the_picture_size(monkeypatch):
    pretend_a_chip(monkeypatch, "h264_qsv")
    assert hwenc.detect() == ("h264_qsv", "Intel")                                      # NVIDIA does not work here, Intel does
    assert hwenc.bitrate_k((1080, 1920)) == 9000 and hwenc.bitrate_k((720, 1280)) < 5000 and hwenc.bitrate_k((100, 100)) == 3000


def test_a_failed_export_with_the_chip_turns_it_off_until_switched_on_again(monkeypatch):
    pretend_a_chip(monkeypatch)
    assert hwenc.active() is not None
    hwenc.mark_failed("boom")
    assert hwenc.active() is None and hwenc.status()["failed"] == "boom"
    hwenc.clear_failed()
    assert hwenc.active() is not None
    hwenc.mark_failed("again")
    hwenc.set_mode("auto")                                                              # the switch turned off and on tries it again
    assert hwenc.active() is not None


@needs_ffmpeg
def test_a_clip_is_still_made_when_the_chip_fails(tmp_path, monkeypatch, video):
    pretend_a_chip(monkeypatch, "h264_not_a_real_encoder")                              # ffmpeg does not know it: the real export with it fails
    info = probe(str(video))
    logs = []
    out = tmp_path / "out"
    res = pipeline.render_clips(str(video), info, [], [Clip(start=1, end=6, score=1.0, title="t", hook="")], str(out), [0], reframe="center", size=(540, 960), log=logs.append)
    clip = out / res[0]["file"]
    assert clip.is_file() and abs(probe(str(clip)).duration - 5.0) < 0.4 and probe(str(clip)).width == 540
    assert hwenc.status()["failed"] and any("video chip" in x for x in logs)             # said in the log, and the processor is used from now on
    out2 = tmp_path / "out2"
    res2 = pipeline.render_clips(str(video), info, [], [Clip(start=1, end=3, score=1.0, title="t", hook="")], str(out2), [0], reframe="center", size=(540, 960), log=lambda *_: None)
    assert (out2 / res2[0]["file"]).is_file()


@needs_ffmpeg
def test_pictures_made_side_by_side_are_the_same_as_one_at_a_time(tmp_path, monkeypatch, video):
    info = probe(str(video))

    def render(workers):
        monkeypatch.setenv("WANTEDCLIP_THREADS", str(workers))
        out = tmp_path / f"w{workers}"
        res = pipeline.render_clips(str(video), info, [], [Clip(start=1, end=7, score=1.0, title="t", hook="")], str(out), [0], reframe="center", size=(540, 960),
                                    zoom="slow", log=lambda *_: None)
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out / res[0]["file"]), "-vf", "scale=108:192,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        return np.frombuffer(r.stdout, np.uint8).reshape(-1, 192, 108).astype(np.int16)
    one, four = render(1), render(4)
    assert one.shape == four.shape and one.shape[0] >= 150
    assert np.abs(one - four).mean() < 0.5                                               # the same pictures in the same order (the zoom follows the frame number)
    assert np.abs(one[0] - one[-1]).mean() > 1                                           # and they are not all the same picture


@needs_ffmpeg
def test_the_video_editor_export_still_works_when_the_chip_fails(api, tmp_path, monkeypatch):
    pretend_a_chip(monkeypatch, "h264_not_a_real_encoder")
    src = tmp_path / "x.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=frequency=300:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(src)], check=True)
    eid = api.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    assert api.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    import time
    end = time.time() + 60
    st = {}
    while time.time() < end:
        st = api.call("GET", f"/api/videoeditor/{eid}/export")[1]
        if st["state"] in ("done", "error"):
            break
        time.sleep(0.2)
    assert st["state"] == "done", st
    assert hwenc.status()["failed"]


@needs_ffmpeg
def test_the_video_editor_button_opens_at_once_and_the_title_button_is_the_one_that_makes_the_clip_again(api, video):
    import time
    pid = create(api, video, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    api.app.store.update(pid, lambda q: q["export"].update(hook=True, title_mode="hook"))
    assert api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})[0] == 200
    api.wait(pid, lambda p: p["clips"][0]["render"] == "done")
    made = []
    real = api.app.manager.render_untitled
    api.app.manager.render_untitled = lambda *a, **k: (made.append(1) or real(*a, **k))
    t = time.time()
    code, r, _ = api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})              # what the button sends now
    assert code in (200, 201) and not made and time.time() - t < 3                                              # nothing is made again: it is the exported clip
    js = open(__import__("pathlib").Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js", encoding="utf-8").read()
    assert "VE.newEdit({ clip: { pid, idx } })" in js and "untitled: true" not in js
