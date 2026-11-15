"""Built-in background music: made in the app, used when the original sound is removed and no song was chosen."""
import subprocess

import numpy as np
import pytest

from freeopusclip import automusic as am
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)
from test_streamclip import needs_ffmpeg


@pytest.mark.parametrize("style", am.STYLES)
def test_each_mood_is_a_loud_enough_clean_loop(style):
    x = am.make_track(style)
    secs = len(x) / am.SR
    assert x.shape[1] == 2 and 25 <= secs <= 45 and not np.isnan(x).any()
    rms = 20 * np.log10(np.sqrt(np.mean(x ** 2)))
    assert -19 < rms < -15 and np.abs(x).max() < 0.9                          # a normal level, never clipping
    assert np.array_equal(x, am.make_track(style))                            # the same every time
    assert not np.allclose(x[:, 0], x[:, 1])                                  # not plain mono


def test_the_three_moods_really_differ():
    a, b, c = (am.make_track(s) for s in am.STYLES)
    n = min(len(a), len(b), len(c))
    assert not np.allclose(a[:n], b[:n]) and not np.allclose(b[:n], c[:n]) and len({len(a), len(b), len(c)}) == 3


def test_sounds_that_run_past_the_end_wrap_round_so_the_loop_is_seamless():
    buf = np.zeros(10)
    am._place(buf, np.ones(6), 7)
    assert buf.tolist() == [1, 1, 1, 0, 0, 0, 0, 1, 1, 1]
    am._place(buf, np.ones(3), 25)                                            # a position past the end wraps too
    assert buf[5] == 1


def test_a_track_is_made_once_and_made_again_if_the_file_is_damaged(tmp_path):
    f = am.ensure_track(tmp_path / "auto", "dark")
    assert f.name == f"auto_dark_v{am.VERSION}.wav" and f.stat().st_size > 1_000_000
    stamp = f.stat().st_mtime_ns
    assert am.ensure_track(tmp_path / "auto", "dark") == f and f.stat().st_mtime_ns == stamp
    f.write_bytes(b"broken")
    assert am.ensure_track(tmp_path / "auto", "dark").stat().st_size > 1_000_000
    assert not list((tmp_path / "auto").glob("*.tmp"))
    with pytest.raises(ValueError):
        am.ensure_track(tmp_path, "country")


def test_the_mood_follows_how_strong_the_clip_is_unless_one_was_asked_for():
    assert am.pick_style("auto", 90) == "hype" and am.pick_style("auto", 55) == "dark" and am.pick_style("auto", 10) == "chill"
    assert am.pick_style(None, 90) == "hype"
    assert am.pick_style("chill", 95) == "chill" and am.pick_style("hype", 0) == "hype"
    assert am.pick_style("off", 95) is None


def tone_of(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768 if raw else np.zeros(1)
    spec = np.abs(np.fft.rfft(a[:8000])) if a.size >= 8000 else np.zeros(2)
    return float(np.sqrt(np.mean(a * a))), (int(spec.argmax()) if spec.any() else 0)


@needs_ffmpeg
def test_a_clip_with_the_sound_removed_gets_the_built_in_music_by_itself(api, video):
    pid = create(api, video, auto_render=False, sound="off")                  # a 440 Hz tone is the video's own sound
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.app.store.get(pid)["export"]["sound"] == "off" and api.app.store.get(pid)["export"]["auto_music"] == "auto"
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready")
    out = api.app.store.dir(pid) / p["clips"][0]["file"]
    rms, peak_hz = tone_of(out)
    assert rms > 0.03 and not 430 <= peak_hz <= 450                           # there is sound, and it is not the video's 440 Hz tone
    assert any(f.name.startswith("auto_") for f in (api.app.store.brand_dir / "auto").iterdir())
    assert "music: built-in" in (api.app.store.dir(pid) / "log.txt").read_text(encoding="utf-8")
    # picking another mood or switching it off changes the clip, so it is marked as needing a re-export
    exp = p["export"]
    code, p2, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"auto_music": "chill" if "hype" in (p["clips"][0].get("reason") or "") else "hype"})
    assert code == 200 and p2["clips"][0]["stale"] is True
    api.call("POST", f"/api/projects/{pid}/export-settings", {"auto_music": "off"})
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready")
    assert tone_of(api.app.store.dir(pid) / p["clips"][0]["file"])[0] < 0.001          # None really means silence
    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"auto_music": "banjo"})[1]["export"]["auto_music"] == "off"   # a bad value keeps what was there


@needs_ffmpeg
def test_your_own_song_wins_and_keeping_the_sound_adds_nothing(api, video, tmp_path):
    pid = create(api, video, auto_render=False)                                # sound is kept (the default)
    api.wait(pid, lambda p: p["status"] == "ready")
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready")
    rms, peak_hz = tone_of(api.app.store.dir(pid) / p["clips"][0]["file"])
    assert 430 <= peak_hz <= 450                                              # the video's own sound, untouched
    assert not (api.app.store.brand_dir / "auto").exists()                    # no built-in music was even made
