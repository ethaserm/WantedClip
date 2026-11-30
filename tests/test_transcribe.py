import shutil
import subprocess
import types

import numpy as np
import pytest

from wantedclip import transcribe as tr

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
    from wantedclip import transcribe as tr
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
    from wantedclip import transcribe as tr
    monkeypatch.setattr(tr, "_gpu_failed", False)
    monkeypatch.setattr(tr, "_cuda_available", lambda: True)
    monkeypatch.setattr(tr.sys, "platform", "win32")

    def missing(name):
        raise OSError("not found")
    monkeypatch.setattr(ctypes, "WinDLL", missing, raising=False)
    assert tr._cuda_usable() is False
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: object(), raising=False)
    assert tr._cuda_usable() is True


class TranslatingModel:
    """A stand-in speech model that says what language it hears and records how it was asked to transcribe."""
    heard, prob, asked = "pt", 0.93, []

    def __init__(self, *a, **k):
        pass

    def detect_language(self, audio):
        if TranslatingModel.heard == "boom":
            raise RuntimeError("no language detection here")
        return TranslatingModel.heard, TranslatingModel.prob, []

    def transcribe(self, audio, **kw):
        TranslatingModel.asked.append(kw)
        word = types.SimpleNamespace(word=" hello", start=0.1, end=0.5)
        seg = types.SimpleNamespace(words=[word], start=0.0, end=1.0, text="hello")
        return iter([seg]), types.SimpleNamespace(language=TranslatingModel.heard if TranslatingModel.heard != "boom" else "pt", duration=4.0)


def test_other_languages_are_written_in_english_and_english_is_left_alone(tone_video, monkeypatch):
    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", TranslatingModel)
    run = lambda **k: tr._run(str(tone_video), "small", k.get("language"), "cpu", "int8", lambda *_: None, translate=k.get("translate", False))

    TranslatingModel.asked.clear()
    out = run(translate=True)                                                          # Portuguese heard: translate it
    assert TranslatingModel.asked[-1]["task"] == "translate" and TranslatingModel.asked[-1]["language"] == "pt"
    assert out["language"] == "en" and out["spoken"] == "pt"                          # the words are English now: the rest of the app must see "en"

    TranslatingModel.heard = "en"                                                      # English heard: nothing to translate
    out = run(translate=True)
    assert "task" not in TranslatingModel.asked[-1] and TranslatingModel.asked[-1]["language"] == "en" and out["language"] == "en" and "spoken" not in out

    TranslatingModel.heard, TranslatingModel.prob = "es", 0.3                          # not sure what it is: let the model translate what it hears
    run(translate=True)
    assert TranslatingModel.asked[-1]["task"] == "translate" and TranslatingModel.asked[-1]["language"] is None

    TranslatingModel.heard = "boom"                                                    # a model that cannot say: the same
    run(translate=True)
    assert TranslatingModel.asked[-1]["task"] == "translate" and TranslatingModel.asked[-1]["language"] is None

    TranslatingModel.heard, TranslatingModel.prob = "pt", 0.93                         # you said the language yourself: nothing to detect
    run(translate=True, language="pt")
    assert TranslatingModel.asked[-1]["task"] == "translate" and TranslatingModel.asked[-1]["language"] == "pt"
    run(translate=True, language="en")
    assert "task" not in TranslatingModel.asked[-1]

    out = run(translate=False)                                                         # off: as spoken, exactly as before
    assert "task" not in TranslatingModel.asked[-1] and out["language"] == "pt" and "spoken" not in out


def test_the_speech_model_is_loaded_once_for_many_clips(tone_video, monkeypatch):
    import faster_whisper
    loaded = []

    class Counting(FakeModel):
        def __init__(self, *a, **k):
            loaded.append(a)

    monkeypatch.setattr(faster_whisper, "WhisperModel", Counting)
    tr.forget_model()
    for _ in range(3):
        tr._run(str(tone_video), "base", None, "cpu", "int8", lambda *_: None)
    assert len(loaded) == 1                                              # three clips, one load
    tr._run(str(tone_video), "small", None, "cpu", "int8", lambda *_: None)
    assert len(loaded) == 2                                              # another size is loaded (and the old one let go)
    tr.forget_model()


def test_a_short_clip_is_listened_to_with_the_quick_setting(tmp_path, monkeypatch):
    from wantedclip.gui import clipasr
    seen = {}
    monkeypatch.setattr(clipasr, "extract_audio", lambda *a, **k: (tmp_path / "w.wav").write_bytes(b"x" * 2000))

    def fake(path, model, language, device, log, **kw):
        seen.update(kw)
        return {"words": []}
    clipasr.words_for_range("x.mp4", 1.0, 5.0, tmp_path, transcribe_fn=fake, log=lambda *_: None)
    assert "beam_size" not in seen                                        # your own function is called as before
    import wantedclip.transcribe as real
    monkeypatch.setattr(real, "transcribe", lambda path, model, language, device, log, **kw: seen.update(kw) or {"words": []})
    clipasr.words_for_range("x.mp4", 1.0, 5.0, tmp_path, log=lambda *_: None)
    assert seen.get("beam_size") == 1
