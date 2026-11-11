import shutil
import subprocess
import types

import numpy as np
import pytest

from freeopusclip import transcribe as tr

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture
def tone_video(tmp_path):
    f = tmp_path / "tone.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=4",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(f)], check=True)
    return f


def test_decode_audio_gives_16k_mono_float32(tone_video):
    a = tr.decode_audio(str(tone_video))
    assert a.dtype == np.float32 and a.ndim == 1
    assert abs(len(a) - 4 * 16000) < 2500            # about 4 seconds
    assert float(np.sqrt(np.mean(a ** 2))) > 0.03     # there is actual sound in it


def test_video_without_audio_says_so_plainly(tmp_path):
    f = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    with pytest.raises(SystemExit, match="no audio"):
        tr.decode_audio(str(f))


def test_unreadable_file_is_an_error(tmp_path):
    f = tmp_path / "junk.mp4"
    f.write_bytes(b"not a video at all")
    with pytest.raises(RuntimeError, match="couldn't read the audio"):
        tr.decode_audio(str(f))


class FakeModel:
    seen = None

    def __init__(self, *a, **k):
        pass

    def transcribe(self, audio, **kw):
        FakeModel.seen = audio
        word = types.SimpleNamespace(word=" hello", start=0.1, end=0.5)
        seg = types.SimpleNamespace(words=[word], start=0.0, end=1.0, text="hello")
        return iter([seg]), types.SimpleNamespace(language="en", duration=4.0)


def test_whisper_gets_decoded_samples_not_a_filename(tone_video, monkeypatch):
    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    progress = []
    out = tr._run(str(tone_video), "base", None, "cpu", "int8", lambda *_: None, progress.append)
    assert isinstance(FakeModel.seen, np.ndarray) and FakeModel.seen.dtype == np.float32
    assert out["words"] == [{"w": "hello", "s": 0.1, "e": 0.5}] and out["language"] == "en"
    assert progress and progress[-1] == pytest.approx(0.25)


def test_survives_pyav_rejecting_metadata_errors(tone_video, monkeypatch):
    """Regression: with PyAV 19, av.open(..., metadata_errors=...) raises TypeError. We must not call it."""
    av = pytest.importorskip("av")
    import faster_whisper

    def broken_open(*a, **k):
        raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")

    monkeypatch.setattr(av, "open", broken_open)
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    out = tr._run(str(tone_video), "base", None, "cpu", "int8", lambda *_: None)
    assert out["words"]


def test_error_message_only_blames_the_network_when_it_looks_like_the_network(monkeypatch):
    monkeypatch.setattr(tr, "_cuda_available", lambda: False)

    def boom(exc):
        def _run(*a, **k):
            raise exc
        return _run

    monkeypatch.setattr(tr, "_run", boom(ValueError("weird internal problem")))
    with pytest.raises(SystemExit) as e:
        tr.transcribe("x.mp4", log=lambda *_: None)
    assert "weird internal problem" in str(e.value) and "huggingface" not in str(e.value)

    monkeypatch.setattr(tr, "_run", boom(ConnectionError("Max retries exceeded with url huggingface.co")))
    with pytest.raises(SystemExit) as e:
        tr.transcribe("x.mp4", log=lambda *_: None)
    assert "huggingface" in str(e.value) and "antivirus" in str(e.value)


def test_after_the_gpu_fails_once_it_is_not_tried_again(monkeypatch):
    from freeopusclip import transcribe as tr
    calls = []

    def fake_run(path, model, lang, device, compute, log, on_progress=None, hints=""):
        calls.append(device)
        if device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found")
        return {"language": "en", "duration": 1.0, "model": model, "words": []}
    monkeypatch.setattr(tr, "_gpu_failed", False)
    monkeypatch.setattr(tr, "_cuda_available", lambda: True)
    monkeypatch.setattr(tr, "_run", fake_run)
    tr.transcribe("a.mp4", "base", log=lambda *_: None)
    tr.transcribe("b.mp4", "base", log=lambda *_: None)
    assert calls == ["cuda", "cpu", "cpu"]                               # the second video never touches the GPU


def test_on_windows_missing_nvidia_libraries_mean_no_gpu_attempt(monkeypatch):
    import ctypes
    from freeopusclip import transcribe as tr
    monkeypatch.setattr(tr, "_gpu_failed", False)
    monkeypatch.setattr(tr, "_cuda_available", lambda: True)
    monkeypatch.setattr(tr.sys, "platform", "win32")

    def missing(name):
        raise OSError("not found")
    monkeypatch.setattr(ctypes, "WinDLL", missing, raising=False)
    assert tr._cuda_usable() is False
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: object(), raising=False)
    assert tr._cuda_usable() is True
