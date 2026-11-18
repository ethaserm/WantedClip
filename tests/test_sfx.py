"""Sound effects: made inside the app, picked per clip, mixed in at their moment when the clip is exported."""
import re
import shutil
import subprocess

import numpy as np
import pytest

from wantedclip import sfx
from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import RenderOptions, _audio_graph, _with_audio_fade, render_clip
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def mean_db(path, start, seconds):
    """The average loudness of a stretch of a file, in dB (more negative = quieter)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(start), "-t", str(seconds), "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[0-9.]+|-inf) dB", r.stderr)
    return float("-inf") if not m or m.group(1) == "-inf" else float(m.group(1))


# ---------------------------------------------------------------- the sounds themselves

@pytest.mark.parametrize("name", list(sfx.LIBRARY))
def test_every_effect_is_a_real_clean_sound_and_always_the_same(name):
    a, b = sfx.make(name), sfx.make(name)
    assert np.array_equal(a, b)
    assert 0.05 < len(a) / sfx.SR < 2.5 and np.isfinite(a).all() and 0.7 < float(np.abs(a).max()) <= 0.86
    assert float(np.sqrt((a ** 2).mean())) > 0.05                                                  # not silence
    with pytest.raises(ValueError):
        sfx.make("nonsense")


def test_an_effect_is_written_once_and_reused(tmp_path):
    p = sfx.ensure(tmp_path / "sfx", "boom")
    assert p.is_file() and p.suffix == ".wav" and p.stat().st_size > 20_000
    stamp = p.stat().st_mtime_ns
    assert sfx.ensure(tmp_path / "sfx", "boom") == p and p.stat().st_mtime_ns == stamp
    with pytest.raises(ValueError):
        sfx.ensure(tmp_path, "../../etc/passwd")


def test_a_clips_list_of_effects_is_cleaned(tmp_path):
    items = [{"name": "boom", "at": 4.0, "vol": 100}, {"name": "whoosh", "at": "1.5", "vol": 3},
             {"name": "custom:mine.wav", "at": 2, "vol": 50}, {"name": "custom:nothing.wav", "at": 2},
             {"name": "../../x", "at": 1}, {"name": "ding", "at": -1}, {"name": "ding", "at": 99}, {"name": "pop", "at": "soon"},
             {"name": "pop", "at": float("nan")}, "junk", {"at": 1}]
    got = sfx.clean_items(items, 10.0, {"mine.wav"})
    assert got == [{"name": "whoosh", "at": 1.5, "vol": 5}, {"name": "custom:mine.wav", "at": 2.0, "vol": 50}, {"name": "boom", "at": 4.0, "vol": 100}]
    assert sfx.clean_items("nope", 10.0) == [] and sfx.clean_items([{"name": "pop", "at": 1}] * 40, 10.0) == [{"name": "pop", "at": 1.0, "vol": 80}] * sfx.MAX_PER_CLIP


def test_effects_are_turned_into_files_the_exporter_can_use(tmp_path):
    custom = tmp_path / "custom"
    custom.mkdir()
    (custom / "mine.wav").write_bytes(b"x" * 100)
    got = sfx.resolve([{"name": "boom", "at": 1.0, "vol": 100}, {"name": "custom:mine.wav", "at": 2.0, "vol": 50}, {"name": "custom:gone.wav", "at": 3.0, "vol": 50}, {"name": "?", "at": 1}],
                      tmp_path / "builtin", custom)
    assert [(a, v) for _, a, v in got] == [(1.0, 1.0), (2.0, 0.5)] and got[0][0].endswith(".wav") and got[1][0].endswith("mine.wav")
    assert sfx.resolve(None, tmp_path, tmp_path) == []


# ---------------------------------------------------------------- the filter graph

def test_effects_are_laid_over_the_original_sound():
    g = _audio_graph([(0, 6)], 0, False, True, False, None, 6.0, "keep", sfx=[(2, 1.5, 1.0), (3, 4.0, 0.5)])
    assert g.startswith("[1:a:0]apad,atrim=0:6.000") and "[2:a:0]" in g and "[3:a:0]" in g and "adelay=1500|1500" in g and "adelay=4000|4000" in g
    assert "volume=0.500" in g and "amix=inputs=3" in g and g.endswith("[aout]") and g.count("[aout]") == 1


def test_effects_go_over_music_and_tightened_speech_too():
    g = _audio_graph([(0, 2), (3, 6)], 0, True, True, True, 20, 5.0, "keep", sfx=[(3, 1.0, 1.0)])
    assert "[base]" in g and "[aout]" in g and g.index("[base]") < g.index("adelay") and g.count("[aout]") == 1 and "[3:a:0]" in g
    assert _with_audio_fade(g, True, True, 5.0).count("[aout]") == 1                           # the fade still finds the end of the graph


def test_effects_alone_when_the_original_sound_is_off():
    g = _audio_graph([(0, 6)], 0, False, True, False, None, 6.0, "off", sfx=[(2, 1.0, 0.8)])
    assert "[1:a:0]" not in g and g.endswith("anull[aout]") and "[2:a:0]" in g
    assert _audio_graph([(0, 6)], 0, False, True, False, None, 6.0, "off") is None            # and nothing changes without effects


# ---------------------------------------------------------------- really exported

def quiet_video(tmp_path, seconds=8):
    f = tmp_path / "quiet.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=15:duration={seconds}", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", "-af", "volume=0.05", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


@needs_ffmpeg
def test_an_effect_is_heard_at_its_moment_and_only_there(tmp_path):
    v = quiet_video(tmp_path)
    boom = sfx.ensure(tmp_path / "sfx", "boom")
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "out.mp4"
    res = render_clip(str(v), probe(str(v)), Clip(0.0, 6.0, 50), [], out, work,
                      RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none", sfx=[(str(boom), 3.0, 1.0)]), None, "fx")
    assert res.mode
    before, during, after = mean_db(out, 0.5, 1.5), mean_db(out, 3.0, 0.8), mean_db(out, 5.2, 0.7)
    assert during > before + 8 and during > after + 4, (before, during, after)                 # loud when the boom lands, back to normal after it
    info = probe(str(out))
    assert info.has_audio and 5.7 < info.duration < 6.3                                         # the clip is as long as it was


@needs_ffmpeg
def test_effects_are_the_only_sound_when_the_original_is_removed(tmp_path):
    v = quiet_video(tmp_path)
    ding = sfx.ensure(tmp_path / "sfx", "ding")
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "out.mp4"
    render_clip(str(v), probe(str(v)), Clip(0.0, 5.0, 50), [], out, work,
                RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none", sound="off", sfx=[(str(ding), 2.0, 1.0)]), None, "solo")
    assert mean_db(out, 0.2, 1.0) < -60 and mean_db(out, 2.0, 0.6) > -35                       # silence, then the ding
    assert probe(str(out)).has_audio


@needs_ffmpeg
def test_a_missing_or_late_effect_file_is_skipped_not_fatal(tmp_path):
    v = quiet_video(tmp_path)
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "out.mp4"
    render_clip(str(v), probe(str(v)), Clip(0.0, 4.0, 50), [], out, work,
                RenderOptions(size=(360, 640), reframe="center", hook=False, caption_style="none",
                              sfx=[(str(tmp_path / "gone.wav"), 1.0, 1.0), (str(sfx.ensure(tmp_path / "s", "pop")), 99.0, 1.0)]), None, "skip")
    assert probe(str(out)).has_audio and abs(mean_db(out, 0.3, 3.0) - mean_db(v, 0.3, 3.0)) < 2.5       # the original sound is untouched


# ---------------------------------------------------------------- inside the app

def test_the_page_can_list_upload_play_and_remove_sounds(api, tmp_path):
    code, body, _ = api.call("GET", "/api/sfx")
    assert code == 200 and [x["name"] for x in body["library"]] == list(sfx.LIBRARY) and body["custom"] == []
    wav = tmp_path / "mine.wav"
    sfx.write_wav(wav, sfx.make("pop"))
    octet = {"Content-Type": "application/octet-stream"}
    code, body, _ = api.call("POST", "/api/sfx?name=my%20boom!.wav", wav.read_bytes(), headers=octet)
    assert code == 201 and body["name"] == "custom:my_boom_.wav" and body["custom"] == ["my_boom_.wav"]
    assert api.call("POST", "/api/sfx?name=notes.txt", b"hello", headers=octet)[0] == 400
    assert api.call("POST", "/api/sfx?name=fake.wav", b"this is not sound", headers=octet)[0] == 400
    long = tmp_path / "long.wav"
    sfx.write_wav(long, np.zeros(sfx.SR * 17, np.float32))
    code, body, _ = api.call("POST", "/api/sfx?name=long.wav", long.read_bytes(), headers=octet)
    assert code == 400 and "under 15 seconds" in body["error"]
    code, data, headers = api.call("GET", "/media/sfx/boom", raw=True)
    assert code == 200 and headers["Content-Type"] == "audio/wav" and data[:4] == b"RIFF"
    assert api.call("GET", "/media/sfx/nope")[0] == 404 and api.call("GET", "/media/sfxc/my_boom_.wav", raw=True)[0] == 200
    assert api.call("DELETE", "/api/sfx?name=my_boom_.wav")[1]["custom"] == [] and api.call("GET", "/media/sfxc/my_boom_.wav")[0] == 404


@needs_ffmpeg
def test_an_effect_added_to_a_clip_marks_it_for_re_export_and_is_in_the_new_video(api, video):
    pid = create(api, video)
    p = api.wait(pid, lambda q: q["status"] == "ready" and q["clips"] and all(c.get("render") == "done" for c in q["clips"]), timeout=180)
    c = p["clips"][0]
    assert not c["stale"] and "sfx" not in c
    f = api.app.store.dir(pid) / c["file"]
    before = mean_db(f, 0.3, 1.0)
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/sfx", {"items": [{"name": "boom", "at": 0.2, "vol": 100}, {"name": "ding", "at": 9999}, {"name": "x"}]})
    assert code == 200 and clip["sfx"] == [{"name": "boom", "at": 0.2, "vol": 100}] and clip["stale"] is True            # the bad ones are dropped
    assert api.call("POST", f"/api/projects/{pid}/clips/9/sfx", {"items": []})[0] == 404
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and not q["clips"][0].get("stale") and q["status"] == "ready", timeout=180)
    f2 = api.app.store.dir(pid) / p["clips"][0]["file"]
    assert mean_db(f2, 0.3, 1.0) > before + 3                                                                           # the boom is in the video now
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/sfx", {"items": []})
    assert code == 200 and "sfx" not in clip and clip["stale"] is True                                                    # taking it off is a change too
