"""Music, sound effects and voice-over in the video editor: the document, the mix in the export, and adding sounds through the app."""
import shutil
import subprocess
import time

import numpy as np
import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editdoc, editrender
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
SR = 8000


def tone(path, hz, seconds, volume=0.8):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration={seconds}:sample_rate=44100", "-af", f"volume={volume}", str(path)], check=True)
    return path


def silent_doc(tmp_path, seconds=6, speech_hz=None):
    """A black 6 second video whose own sound is silence (or, with speech_hz, a loud tone that stands for someone talking), and a 440 Hz sound file in the edit."""
    src = tmp_path / "base.mp4"
    audio = f"sine=frequency={speech_hz}:duration={seconds}" if speech_hz else f"anullsrc=r=44100:cl=stereo:d={seconds}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s=320x180:r=30:d={seconds}", "-f", "lavfi", "-i", audio, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(src)], check=True)
    doc = editdoc.new_doc("t")
    info = probe(str(src))
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "base", src, owned=False, duration=info.duration, width=info.width, height=info.height, fps=info.fps, audio=True)
    doc["media"]["m000002"] = editdoc.media_entry("m000002", "tone", tone(tmp_path / "tone.wav", 440, 4), owned=True, duration=4, width=0, height=0, fps=0, audio=True, kind="audio")
    doc["main"] = [editdoc.piece_for(doc, "m000001")]
    return doc


def level(path, hz, t0, t1):
    """How much of the tone `hz` is in the sound of the video between t0 and t1 seconds (0 when it is silent there)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)[int(t0 * SR):int(t1 * SR)]
    if len(x) < 100:
        return 0.0
    x = x * np.hanning(len(x))
    spec = np.abs(np.fft.rfft(x)) / (len(x) / 4)
    return float(spec[int(round(hz * len(x) / SR))])


# ---------------------------------------------------------------- the document

def test_sounds_are_cleaned_like_everything_else_from_the_browser():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "song", "/secret/s.mp3", owned=True, duration=30, width=0, height=0, fps=0, audio=True, kind="audio")
    doc["media"]["m000002"] = editdoc.media_entry("m000002", "v", "/secret/v.mp4", owned=False, duration=9, width=640, height=360, fps=30, audio=True)
    raw = [{"media": "m000001", "kind": "sfx", "start": 2, "in": -4, "out": 99, "volume": 9, "fade_in": 99, "fade_out": "x", "duck": True, "id": "a000001", "path": "/etc/passwd"},
           {"media": "m000001", "kind": "weird", "duck": True, "id": "a000001", "start": -1, "in": 5, "out": 5.01},
           {"media": "m000002"}, {"media": "nope"}, "junk", {"kind": "music"}]
    out = editdoc.clean_audio(raw, doc["media"])
    assert len(out) == 2 and out[0]["id"] == "a000001" and out[1]["id"] != "a000001" and "path" not in out[0]
    a, b = out
    assert (a["kind"], a["start"], a["in"], a["out"], a["volume"], a["fade_in"], a["fade_out"], a["duck"]) == ("sfx", 2.0, 0.0, 30.0, 2.0, 10.0, 0.0, False)      # a duck on an effect means nothing
    assert (b["kind"], b["start"], b["in"], b["duck"]) == ("music", 0.0, 5.0, True) and b["out"] - b["in"] >= editdoc.MIN_LEN - 1e-9 and b["fade_in"] == 0.0
    assert len(editdoc.clean_audio([{"media": "m000001"}] * 200, doc["media"])) == editdoc.MAX_AUDIO
    saved = editdoc.clean_doc({"audio": raw}, doc)
    assert len(saved["audio"]) == 2 and editdoc.clean_doc({"name": "x"}, saved)["audio"] == saved["audio"]                  # a save without sounds keeps them
    assert "path" not in editdoc.public_doc(saved)["media"]["m000001"] and len(editdoc.public_doc(saved)["audio"]) == 2
    assert editdoc.piece_for(doc, "m000001") is None and editdoc.clean_main([{"media": "m000001", "in": 0, "out": 1}], doc["media"]) == []       # a sound is not a piece of the video
    assert editdoc.clean_overlays([{"kind": "image", "media": "m000001"}], doc["media"]) == []                                              # nor a picture


# ---------------------------------------------------------------- the mix in the export

@needs_ffmpeg
def test_a_sound_plays_from_its_start_for_its_length_at_its_volume_with_its_fades(tmp_path):
    doc = silent_doc(tmp_path)
    doc["audio"] = editdoc.clean_audio([{"media": "m000002", "kind": "music", "start": 1.0, "in": 0.0, "out": 2.0, "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0},
                                        {"media": "m000002", "kind": "sfx", "start": 3.5, "in": 0.0, "out": 2.0, "volume": 0.5, "fade_in": 1.0, "fade_out": 0.5}], doc["media"])
    out = editrender.export(doc, tmp_path / "out" / "r.mp4")
    info = probe(str(out))
    assert info.has_audio and abs(info.duration - 6.0) < 0.3
    unit = 0.8 * 0.125                                                                       # the test tone: a sine of 0.125 at volume 0.8
    before, music, gap, quiet, loud = (level(out, 440, a, b) for a, b in ((0.1, 0.9), (1.2, 2.8), (3.1, 3.4), (3.6, 3.8), (4.6, 4.9)))
    assert before < 0.005 and gap < 0.005                                                     # nothing before it starts or between the two
    assert 0.8 * unit < music < 1.2 * unit                                                    # the first one plays at its own volume from 1 s to 3 s
    assert 0.003 < quiet < 0.5 * loud and 0.4 * unit < loud < 0.6 * unit                      # the second is at half volume, and fading in at first
    assert level(out, 440, 5.6, 6.0) < 0.005                                                  # ... and it has finished by the end


@needs_ffmpeg
def test_music_can_be_lowered_while_someone_talks(tmp_path):
    doc = silent_doc(tmp_path, speech_hz=1000)                                                 # the video's own sound is a loud 1000 Hz tone: "speech"
    item = {"media": "m000002", "kind": "music", "start": 0.0, "in": 0.0, "out": 4.0, "volume": 1.0}
    doc["audio"] = editdoc.clean_audio([{**item, "duck": False}], doc["media"])
    loud = level(editrender.export(doc, tmp_path / "a.mp4"), 440, 1.5, 3.0)
    doc["audio"] = editdoc.clean_audio([{**item, "duck": True}], doc["media"])
    ducked = level(editrender.export(doc, tmp_path / "b.mp4"), 440, 1.5, 3.0)
    assert loud > 0.05 and ducked < loud * 0.5                                                  # pressed down by the speech
    assert level(tmp_path / "b.mp4", 1000, 1.5, 3.0) > 0.05                                     # the speech itself is still there


@needs_ffmpeg
def test_a_sound_that_is_gone_or_starts_after_the_end_is_skipped_not_fatal(tmp_path):
    doc = silent_doc(tmp_path)
    doc["audio"] = editdoc.clean_audio([{"media": "m000002", "start": 30.0}, {"media": "m000002", "start": 1.0, "out": 1.0}], doc["media"])
    out = editrender.export(doc, tmp_path / "x.mp4")                                           # one starts after the end of the 6 second video
    assert probe(str(out)).has_audio
    (tmp_path / "tone.wav").unlink()
    again = editrender.export(doc, tmp_path / "y.mp4")                                         # the file is gone: the video still comes out
    assert level(again, 440, 1.5, 2.0) < 0.005


# ---------------------------------------------------------------- through the app

def wait_for(fn, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.3)
    raise AssertionError("timed out")


@needs_ffmpeg
def test_sounds_come_from_the_music_page_the_effects_uploads_and_a_recording(api, tmp_path):
    eid = api.call("POST", "/api/videoeditor", {})[1]["doc"]["id"]
    lib = api.call("GET", "/api/videoeditor/library")[1]
    assert {s["id"] for s in lib["songs"]} >= {"p-hype", "p-dark", "p-chill"} and any(s["builtin"] for s in lib["songs"])
    assert {e["name"] for e in lib["sfx"]["library"]} >= {"whoosh", "pop", "airhorn"} and lib["sfx"]["custom"] == []
    # a built-in effect and a song of the Music page are copied into the edit
    pop = api.call("POST", f"/api/videoeditor/{eid}/media", {"sfx": "pop"})[1]["media"]
    assert pop["kind"] == "audio" and pop["duration"] > 0.05 and pop["owned"] is True and pop["name"] == "Pop" and "path" not in pop
    wait_for(lambda: api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["media"][pop["id"]].get("wave"))                  # the drawing of the sound appears
    wave = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["media"][pop["id"]]["wave"]
    assert len(wave) >= 20 and max(wave) == 100 and min(wave) >= 0
    song = api.call("POST", f"/api/videoeditor/{eid}/media", {"song": "p-chill"})[1]["media"]
    assert song["duration"] > 20 and song["name"] == "Chill"
    code, data, hdr = api.call("GET", f"/media/edit/{eid}/{pop['id']}?t={api.token}", raw=True)
    assert code == 200 and "audio" in hdr["Content-Type"] and len(data) > 1000
    for bad in ({"song": "nope"}, {"sfx": "nope"}, {"sfxc": "missing.wav"}):
        assert api.call("POST", f"/api/videoeditor/{eid}/media", bad)[0] == 404, bad
    # an uploaded file, and a recording made by a browser (a webm with no length in it) which is turned into an .m4a whose length is known
    up = api.call("POST", f"/api/videoeditor/{eid}/upload?name=my%20beat.mp3", tone(tmp_path / "beat.mp3", 300, 3).read_bytes())[1]["media"]
    assert up["kind"] == "audio" and abs(up["duration"] - 3.0) < 0.2 and up["name"] == "my beat"
    streamed = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=500:duration=2", "-c:a", "libopus", "-f", "webm", "pipe:1"], capture_output=True, check=True).stdout
    rec = api.call("POST", f"/api/videoeditor/{eid}/upload?name=voice-over.webm&as=sound", streamed)[1]["media"]
    assert rec["kind"] == "audio" and abs(rec["duration"] - 2.0) < 0.3
    folder = api.app.store.root / "edits" / eid / "media"
    assert not list(folder.glob("up_*")) and len(list(folder.glob("*_sound.*"))) == 4 and list(folder.glob(f"{rec['id']}_sound.m4a"))
    assert api.call("POST", f"/api/videoeditor/{eid}/upload?name=x.txt&as=sound", b"hello")[0] == 400
    assert api.call("POST", f"/api/videoeditor/{eid}/upload?name=bad.mp3", b"this is not a sound")[0] == 400
    # they are put on the timeline, saved, and exported with the video
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=4", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    medium = api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(src)})[1]["media"]
    doc = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]
    piece = {"media": medium["id"], "in": 0, "out": 4}
    audio = [{"media": up["id"], "kind": "music", "start": 0.5, "in": 0, "out": 3, "volume": 0.8, "fade_out": 0.5, "duck": True}, {"media": pop["id"], "kind": "sfx", "start": 2.0, "in": 0, "out": 0.2}]
    saved = api.call("POST", f"/api/videoeditor/{eid}", {"main": [piece], "audio": audio})[1]["doc"]
    assert [a["kind"] for a in saved["audio"]] == ["music", "sfx"] and saved["audio"][0]["duck"] is True and api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["audio"] == saved["audio"]
    api.call("POST", f"/api/videoeditor/{eid}/export", {})
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "done", st
    out = tmp_path / "result.mp4"
    out.write_bytes(api.call("GET", f"/media/edit/{eid}/export?t={api.token}", raw=True)[1])
    assert level(out, 300, 1.0, 2.0) > 0.04 and level(out, 300, 3.7, 4.0) < 0.01
    # taking a sound out of the edit takes it off the timeline and deletes its file
    body = api.call("DELETE", f"/api/videoeditor/{eid}/media/{up['id']}")[1]
    assert [a["kind"] for a in body["doc"]["audio"]] == ["sfx"] and up["id"] not in body["doc"]["media"] and not list(folder.glob(f"{up['id']}_sound.*"))


def test_what_the_screen_offers_for_sounds_is_what_the_server_accepts():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    assert tuple(re.findall(r"(\w+): '", re.search(r"const AUDIO_NAMES = \{(.*?)\};", js).group(1))) == editdoc.AUDIO_KINDS
    assert "as=sound" in js and "/media/music/" in js and "/media/sfx/" in js and "/media/sfxc/" in js                       # the routes the lists listen to and add from
    assert re.search(r"function soundItem\(m, kind, start, o = \{\}\)", js) and "fade_out: o.fade_out != null" in js and "Math.min(10," in js and editdoc.FADE_MAX == 10.0


@needs_ffmpeg
def test_a_music_video_can_be_used_as_music_with_only_its_sound(api, tmp_path):
    """A video (with gameplay) used as music becomes a plain sound: no picture, nothing added to the video track."""
    eid = api.call("POST", "/api/videoeditor", {})[1]["doc"]["id"]
    mv = tmp_path / "musicvideo.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=3", "-f", "lavfi", "-i", "sine=frequency=350:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(mv)], check=True)
    # dropped/picked as a sound file
    m = api.call("POST", f"/api/videoeditor/{eid}/upload?name=musicvideo.mp4&as=sound", mv.read_bytes())[1]["media"]
    assert m["kind"] == "audio" and abs(m["duration"] - 3.0) < 0.3
    doc = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]
    assert doc["main"] == [] and doc["media"][m["id"]]["kind"] == "audio"
    # a file on this computer, with as_sound
    got = api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(mv), "as_sound": True})
    assert got[0] == 201 and got[1]["media"]["kind"] == "audio"
    # the same file without as_sound is still a video
    assert api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(mv)})[1]["media"]["kind"] == "video"


def test_music_is_put_under_the_whole_video_from_the_start():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    assert "kind === 'music' ? 0 : st.head" in js and "as_sound: true" in js and "video/*" in js


@needs_ffmpeg
def test_a_sound_whose_settings_change_part_way_does_not_stop_the_export(tmp_path):
    """Some downloaded songs change their sample rate or channels in the middle: ffmpeg used to stop with "Error reinitializing filters"."""
    a = tmp_path / "a.wav"
    b = tmp_path / "b.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=44100", "-ac", "2", str(a)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=660:duration=2:sample_rate=22050", "-ac", "1", str(b)], check=True)
    (tmp_path / "list.txt").write_text(f"file '{a}'\nfile '{b}'\n")
    odd = tmp_path / "odd.ts"                                                                        # a transport stream can carry the two settings one after the other
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-i", str(b), "-filter_complex", "[0:a]aresample=44100[x];[1:a]aresample=44100[y];[x][y]concat=n=2:v=0:a=1", "-c:a", "mp2", str(odd)], check=True)
    doc = silent_doc(tmp_path, seconds=4)
    doc["media"]["m000002"] = editdoc.media_entry("m000002", "odd", odd, owned=True, duration=4, width=0, height=0, fps=0, audio=True, kind="audio")
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    out = tmp_path / "out.mp4"
    editrender.export(doc, out, lambda f: None)
    assert out.is_file() and probe(str(out)).has_audio


@needs_ffmpeg
def test_plan_b_mixes_the_sounds_first_and_the_export_has_the_same_sound(tmp_path):
    doc = silent_doc(tmp_path, seconds=6)
    doc["media"]["m000003"] = editdoc.media_entry("m000003", "t3", tone(tmp_path / "t3.wav", 880, 5), owned=True, duration=5, width=0, height=0, fps=0, audio=True, kind="audio")
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False},
                    {"id": "a000002", "kind": "sfx", "media": "m000003", "start": 4, "in": 0, "out": 2, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    folder = tmp_path / "w"
    folder.mkdir()
    b = editrender._premixed(doc, folder)
    assert b is not None and len(b["audio"]) == 1 and b["audio"][0]["media"] == "m_bed"
    out = tmp_path / "b.mp4"
    editrender._export_steady(b, out, tmp_path / "b.part.mp4", [], lambda f: None, None)
    assert level(out, 440, 0.5, 3.5) > level(out, 880, 0.5, 3.5) * 5 and level(out, 880, 4.2, 5.8) > level(out, 440, 4.2, 5.8) * 5


@needs_ffmpeg
def test_when_ffmpeg_stops_with_reinitializing_filters_the_export_is_tried_again_with_plan_b(tmp_path, monkeypatch):
    doc = silent_doc(tmp_path, seconds=4)
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    real, seen = editrender._export_steady, []

    def flaky(d, *a, **k):
        seen.append(len(d["audio"]) and d["audio"][0]["media"])
        if len(seen) == 1:
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters!)")
        return real(d, *a, **k)
    monkeypatch.setattr(editrender, "_export_steady", flaky)
    out = tmp_path / "o.mp4"
    editrender.export(doc, out, lambda f: None)
    assert out.is_file() and seen == ["m000002", "m_bed"]


@needs_ffmpeg
def test_plan_c_makes_the_video_the_sound_and_the_joining_as_three_small_jobs(tmp_path):
    doc = silent_doc(tmp_path, seconds=6, speech_hz=300)
    doc["media"]["m000003"] = editdoc.media_entry("m000003", "t3", tone(tmp_path / "t3.wav", 880, 5), owned=True, duration=5, width=0, height=0, fps=0, audio=True, kind="audio")
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False},
                    {"id": "a000002", "kind": "sfx", "media": "m000003", "start": 4, "in": 0, "out": 2, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    folder = tmp_path / "w"
    folder.mkdir()
    out = tmp_path / "c.mp4"
    got = editrender._export_in_steps(doc, folder, out, tmp_path / "c.part.mp4", [], lambda f: None, None)
    info = probe(str(got))
    assert got == out and info.has_audio and abs(info.duration - 6.0) < 0.3 and not list(tmp_path.glob("*.nosounds*"))
    assert level(out, 300, 0.5, 3.5) > 0.05 and level(out, 440, 0.5, 3.5) > 0.05 and level(out, 880, 4.2, 5.8) > 0.05      # the clip's own sound, the first sound, the second sound


@needs_ffmpeg
def test_when_plan_b_fails_too_plan_c_is_used(tmp_path, monkeypatch):
    doc = silent_doc(tmp_path, seconds=4)
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    real, calls = editrender._export_steady, []

    def old_ffmpeg(d, *a, **k):
        calls.append(len(d.get("audio") or []))
        if d.get("audio"):                                                         # any export with a sound in the video graph fails, like on an old ffmpeg
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters!)")
        return real(d, *a, **k)
    monkeypatch.setattr(editrender, "_export_steady", old_ffmpeg)
    out = tmp_path / "o.mp4"
    editrender.export(doc, out, lambda f: None)
    assert out.is_file() and calls == [1, 1, 0] and level(out, 440, 0.5, 3.5) > 0.05


def _doc_with_a_picture(tmp_path):
    import cv2
    doc = silent_doc(tmp_path, seconds=4)
    img = np.zeros((100, 100, 4), np.uint8)
    img[:, :] = (0, 0, 255, 255)                                                                         # a solid red square
    png = tmp_path / "m000009_img.png"
    cv2.imwrite(str(png), img)
    doc["media"]["m000009"] = editdoc.media_entry("m000009", "red", png, owned=True, duration=0, width=100, height=100, fps=0, audio=False, kind="image")
    doc["overlays"] = [{"id": "o000001", "kind": "image", "media": "m000009", "start": 0, "end": 4, "x": 50, "y": 50, "size": 50, "rot": 0, "opacity": 100, "anim": "none"}]
    return doc


def _red_in_the_middle(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-vf", "scale=90:160", "-"], capture_output=True, check=True).stdout
    frame = np.frombuffer(raw, np.uint8).reshape(160, 90, 3)
    return float(frame[80, 45, 0])                                                                       # the red channel in the middle


@needs_ffmpeg
def test_a_picture_is_read_inside_the_graph_when_ffmpeg_cannot_take_it_as_an_input(tmp_path, monkeypatch):
    doc = _doc_with_a_picture(tmp_path)
    real, tried = editrender._export_steady, []

    def old_ffmpeg(d, *a, **k):
        tried.append(d.get("_pictures"))
        if d.get("_pictures") != "movie" and d.get("overlays"):
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters! stream #1:0 [that is the file m000009_img.png])")
        return real(d, *a, **k)
    monkeypatch.setattr(editrender, "_export_steady", old_ffmpeg)
    out, notes = tmp_path / "o.mp4", []
    editrender.export(doc, out, lambda f: None, notes=notes)
    assert tried == [None, "movie"] and notes == [] and _red_in_the_middle(out) > 200                    # the picture is there
    assert not list(tmp_path.glob("wc_pic_*"))                                                           # and the copies are cleaned up


@needs_ffmpeg
def test_when_even_that_fails_the_pictures_are_left_out_and_the_video_is_still_made(tmp_path, monkeypatch):
    doc = _doc_with_a_picture(tmp_path)
    real = editrender._export_steady

    def very_old(d, *a, **k):
        if any(o.get("kind") == "image" for o in d.get("overlays") or []):
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters! stream #1:0 [that is the file m000009_img.png])")
        return real(d, *a, **k)
    monkeypatch.setattr(editrender, "_export_steady", very_old)
    out, notes = tmp_path / "o.mp4", []
    editrender.export(doc, out, lambda f: None, notes=notes)
    assert out.is_file() and probe(str(out)).has_audio and len(notes) == 1 and "too old" in notes[0] and _red_in_the_middle(out) < 50


@needs_ffmpeg
def test_an_old_ffmpeg_that_fails_at_every_extra_input_still_gets_the_picture_and_the_sound(tmp_path, monkeypatch):
    doc = _doc_with_a_picture(tmp_path)
    doc["audio"] = [{"id": "a000001", "kind": "music", "media": "m000002", "start": 0, "in": 0, "out": 4, "volume": 1.0, "fade_in": 0, "fade_out": 0, "duck": False}]
    real = editrender._export_steady

    def old_ffmpeg(d, *a, **k):
        if d.get("audio"):
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters! stream #2:0 [that is the file wc_steady_m000002.wav])")
        if d.get("_pictures") != "movie" and d.get("overlays"):
            raise editrender.ExportError("ffmpeg could not make the video. (Error reinitializing filters! stream #1:0 [that is the file m000009_img.png])")
        return real(d, *a, **k)
    monkeypatch.setattr(editrender, "_export_steady", old_ffmpeg)
    out, notes = tmp_path / "o.mp4", []
    editrender.export(doc, out, lambda f: None, notes=notes)
    assert notes == [] and _red_in_the_middle(out) > 200 and level(out, 440, 0.5, 3.5) > 0.05
    assert not list(tmp_path.glob("wc_pic_*")) and not list(tmp_path.glob("*.nosounds*"))
