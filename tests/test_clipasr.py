"""Captions for clips cut out of a stream recording: the speech of just that clip is turned into words when it is exported."""
import json
import subprocess

import pytest

from wantedclip.gui import clipasr
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)
from test_streamclip import needs_ffmpeg


def w(text, s, e):
    return {"w": text, "s": s, "e": e}


def test_noise_that_a_speech_model_invents_is_dropped():
    assert clipasr.tidy([w("Thank", 0, 0.3), w("you.", 0.3, 0.6)], 5) == []                       # music heard as "thank you"
    assert clipasr.tidy([w("Thanks", 0, .3), w("for", .3, .5), w("watching!", .5, 1)], 5) == []
    real = clipasr.tidy([w("no", 0, .3), w("way", .3, .6), w("that", .6, .9), w("just", .9, 1.2), w("happened", 1.2, 1.8)], 5)
    assert [x["w"] for x in real] == ["no", "way", "that", "just", "happened"]
    stuck = clipasr.tidy([w("the", i * .2, i * .2 + .15) for i in range(10)] + [w("end", 2.5, 2.8)], 5)
    assert [x["w"] for x in stuck] == ["the", "the", "the", "end"]                                  # a word stuck on repeat is cut short
    clipped = clipasr.tidy([w("late", 4.8, 6.0)], 5.0)
    assert clipped[0]["e"] == 5.0                                                                   # nothing runs past the end of the clip


def test_words_are_put_into_the_transcript_at_the_clip_times_and_replace_older_ones():
    t = {"words": [w("old", 10, 10.5), w("keep", 40, 40.5), w("alsoold", 12, 12.5)]}
    out = clipasr.merge_words(t, [w("new", 11, 11.4), w("words", 11.4, 11.8)], 9.0, 20.0)
    assert [x["w"] for x in out["words"]] == ["new", "words", "keep"]                                 # the stretch was redone; the rest untouched


def test_a_clip_is_only_listened_to_once_unless_it_was_stretched():
    assert clipasr.needs_words({"start": 100, "end": 130}) is True
    assert clipasr.needs_words({"start": 100, "end": 130, "asr": [100, 130]}) is False
    assert clipasr.needs_words({"start": 99.5, "end": 130.5, "asr": [100, 130]}) is False           # a small trim is fine
    assert clipasr.needs_words({"start": 90, "end": 130, "asr": [100, 130]}) is True                # stretched earlier: new words needed
    assert clipasr.needs_words({"start": 100, "end": 140, "asr": [100, 130]}) is True
    assert clipasr.needs_words({"start": 100, "end": 130, "asr": [100, 130]}, translate=True) is True               # listened to as spoken, English wanted now: again
    assert clipasr.needs_words({"start": 100, "end": 130, "asr": [100, 130], "asr_en": True}, translate=True) is False
    assert clipasr.needs_words({"start": 100, "end": 130, "asr": [100, 130], "asr_en": True}) is True              # and the other way round


@needs_ffmpeg
def test_only_the_clips_own_sound_is_given_to_the_speech_model(tmp_path):
    src = tmp_path / "rec.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:size=160x90:rate=10:duration=30", "-f", "lavfi", "-i", "sine=frequency=500:duration=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    seen = {}

    def fake(path, model, language, device, log, hints=""):
        import wave
        with wave.open(path) as f:
            seen.update(rate=f.getframerate(), channels=f.getnchannels(), seconds=f.getnframes() / f.getframerate(), model=model, hints=hints)
        return {"words": [w("hello", 1.0, 1.4), w("there", 1.4, 1.9)]}
    words = clipasr.words_for_range(str(src), 10.0, 20.0, tmp_path, model="base", hints="Names: Vice City", transcribe_fn=fake, log=lambda *_: None)
    assert seen["rate"] == 16000 and seen["channels"] == 1 and 9.8 < seen["seconds"] < 10.2 and seen["model"] == "base" and "Vice City" in seen["hints"]
    assert [(x["w"], x["s"]) for x in words] == [("hello", 11.0), ("there", 11.4)]                  # times are on the recording's own time line
    assert not list(tmp_path.glob("asr_*.wav"))                                                      # the temporary sound file is cleaned up
    with pytest.raises(RuntimeError):
        clipasr.extract_audio(str(tmp_path / "missing.mp4"), 0, 5, tmp_path / "x.wav")


@needs_ffmpeg
def test_exporting_a_stream_clip_makes_its_captions_first_and_never_blocks_the_export(api, tmp_path, monkeypatch):
    from wantedclip.gui.server import clean_options, export_from
    src = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=40", "-f", "lavfi", "-i", "sine=frequency=300:duration=40",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    s = clean_options({"reframe": "action", "length": "short", "caption_style": "pop"}, api.app.store.settings())
    p = api.app.store.create(title="gamer", source=str(src), url=None, settings=s, export=export_from(s))
    pid = p["id"]
    (api.app.store.dir(pid) / "transcript.json").write_text(json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
    clip = {"start": 5.0, "end": 25.0, "score": 60.0, "title": "chat moment", "hook": "", "reason": "", "scores": {"chat": 60}, "scorer": "chat",
            "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": 1}
    api.app.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, duration=40.0, stream=True, clips=[dict(clip)]))
    calls = []

    def fake_words(src_, start, end, work, **kw):
        calls.append((start, end, kw["model"]))
        return [w("that", start + 2, start + 2.3), w("was", start + 2.3, start + 2.5), w("insane", start + 2.5, start + 3.1)]
    monkeypatch.setattr(clipasr, "words_for_range", fake_words)
    assert api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})[0] == 200
    p = api.wait(pid, lambda q: q["clips"][0].get("render") in ("done", "error") and q["status"] == "ready", timeout=120)
    assert p["clips"][0]["render"] == "done" and p["clips"][0]["asr"] == [5.0, 25.0] and calls == [(5.0, 25.0, "small")]
    saved = json.loads((api.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert [x["w"] for x in saved] == ["that", "was", "insane"] and saved[0]["s"] == 7.0
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})                               # exporting again does not listen again
    api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert len(calls) == 1
    # a speech model that breaks must not stop the clip: it is exported without captions
    api.app.store.update(pid, lambda q: q["clips"][0].pop("asr", None))
    monkeypatch.setattr(clipasr, "words_for_range", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no speech model here")))
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") in ("done", "error") and q["status"] == "ready", timeout=120)
    assert p["clips"][0]["render"] == "done" and "Could not make captions" in (api.app.store.dir(pid) / "log.txt").read_text(encoding="utf-8")
    # captions switched off: nothing is listened to at all
    api.app.store.update(pid, lambda q: (q["clips"][0].pop("asr", None), q["export"].update(caption_style="none")))
    monkeypatch.setattr(clipasr, "words_for_range", fake_words)
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert len(calls) == 1


def test_the_english_choice_reaches_the_speech_model_only_when_it_is_on(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(clipasr, "extract_audio", lambda src, start, end, wav: wav.write_bytes(b"x" * 2000))

    def fake(path, model, language, device, log, hints="", **kw):
        seen.append(kw)
        return {"words": [w("hello", 1.0, 1.4)]}
    clipasr.words_for_range("x.mp4", 10.0, 20.0, tmp_path, transcribe_fn=fake, log=lambda *_: None)
    clipasr.words_for_range("x.mp4", 10.0, 20.0, tmp_path, transcribe_fn=fake, log=lambda *_: None, translate=True)
    assert seen == [{}, {"translate": True}]                                                         # a model that does not know the word is never given it


def test_stream_clips_follow_the_english_setting_they_were_exported_under(api, tmp_path, monkeypatch):
    from wantedclip.gui.server import clean_options, export_from
    src = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=40", "-f", "lavfi", "-i", "sine=frequency=300:duration=40",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    s = clean_options({"reframe": "action", "length": "short", "caption_style": "pop"}, api.app.store.settings())
    p = api.app.store.create(title="gamer", source=str(src), url=None, settings=s, export=export_from(s))
    pid = p["id"]
    (api.app.store.dir(pid) / "transcript.json").write_text(json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
    clip = {"start": 5.0, "end": 25.0, "score": 60.0, "title": "chat moment", "hook": "", "reason": "", "scores": {"chat": 60}, "scorer": "chat",
            "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": 1}
    api.app.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, duration=40.0, stream=True, clips=[dict(clip)]))
    calls = []

    def fake_words(src_, start, end, work, **kw):
        calls.append(bool(kw.get("translate")))
        return [w("that", start + 2, start + 2.3), w("was", start + 2.3, start + 2.5), w("insane", start + 2.5, start + 3.1)]
    monkeypatch.setattr(clipasr, "words_for_range", fake_words)
    assert api.call("GET", "/api/status")[1]["translate"] is True                                    # English captions are the default
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert calls == [True]
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})                               # the same again: not listened to twice
    api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert calls == [True]
    code, body, _ = api.call("POST", "/api/settings", {"translate": False})                          # now "as spoken": the clip is listened to again, the other way
    assert code == 200 and api.call("GET", "/api/status")[1]["translate"] is False
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert calls == [True, False]
    assert api.call("POST", "/api/settings", {"translate": "no"})[0] == 200 and api.call("GET", "/api/status")[1]["translate"] is False     # junk changes nothing


@needs_ffmpeg
def test_a_stream_works_out_its_language_once_and_every_later_clip_skips_that_listen(api, tmp_path, monkeypatch):
    from wantedclip.gui.server import clean_options, export_from
    src = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=40", "-f", "lavfi", "-i", "sine=frequency=300:duration=40",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    s = clean_options({"reframe": "center", "length": "short", "caption_style": "pop"}, api.app.store.settings())
    p = api.app.store.create(title="gamer", source=str(src), url=None, settings=s, export=export_from(s))
    pid = p["id"]
    (api.app.store.dir(pid) / "transcript.json").write_text(json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
    clip = lambda a, b, uid: {"start": a, "end": b, "score": 60.0, "title": "m", "hook": "", "reason": "", "scores": {"chat": 60}, "scorer": "chat",  # noqa: E731
                              "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": uid}
    api.app.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, duration=40.0, stream=True, clips=[clip(2.0, 14.0, 1), clip(20.0, 32.0, 2)]))
    asked = []

    def fake_words(src_, start, end, work, **kw):
        asked.append(kw["language"])
        if kw.get("heard") is not None:
            kw["heard"]["language"] = "pt"                                      # the model heard Portuguese, and was sure
        return [w("oi", start + 1, start + 1.3)]
    monkeypatch.setattr(clipasr, "words_for_range", fake_words)
    for idx in (0, 1):
        api.call("POST", f"/api/projects/{pid}/export", {"indexes": [idx]})
        api.wait(pid, lambda q, i=idx: q["clips"][i].get("render") in ("done", "error") and q["status"] == "ready", timeout=120)
    assert asked == [None, "pt"] and api.app.store.get(pid)["heard_language"] == "pt"


def test_the_speech_model_uses_the_real_cores_of_the_computer(monkeypatch):
    from wantedclip import transcribe as tr
    for logical, want in ((2, 4), (4, 4), (8, 4), (12, 6), (16, 8), (32, 12)):
        monkeypatch.setattr(tr.os, "cpu_count", lambda n=logical: n)
        assert tr.cpu_threads() == want, logical
    monkeypatch.setenv("WANTEDCLIP_ASR_THREADS", "3")
    assert tr.cpu_threads() == 3


def test_the_language_the_model_was_sure_of_is_handed_back(tmp_path, monkeypatch):
    monkeypatch.setattr(clipasr, "extract_audio", lambda src, start, end, wav: wav.write_bytes(b"x" * 2000))
    heard = {}
    clipasr.words_for_range("x.mp4", 10.0, 20.0, tmp_path, transcribe_fn=lambda *a, **k: {"words": [], "heard": "es"}, log=lambda *_: None, heard=heard)
    assert heard == {"language": "es"}
    unsure = {}
    clipasr.words_for_range("x.mp4", 10.0, 20.0, tmp_path, transcribe_fn=lambda *a, **k: {"words": [], "heard": ""}, log=lambda *_: None, heard=unsure)
    assert unsure == {}
