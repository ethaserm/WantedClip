"""The Sound effects page: the meme-style effects the app makes, adding many sounds (and short videos), and finding sounds online."""
import shutil
import subprocess

import numpy as np
import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import sfx
from wantedclip.gui import musicfetch

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def tone(path, seconds=1.0, hz=440):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration={seconds}", str(path)], check=True)
    return path


def test_every_effect_is_made_loud_enough_short_and_never_clipped_and_every_one_has_a_group():
    meme = [n for n in sfx.LIBRARY if sfx.group_of(n) == "meme"]
    assert len(meme) >= 15 and {"vineboom", "bruh", "sadtrombone", "rimshot", "airhorn"} <= set(meme) and set(sfx.MEME) <= set(sfx.LIBRARY)
    for name in sfx.LIBRARY:
        x = sfx.make(name)
        assert x.dtype == np.float32 and np.isfinite(x).all(), name
        assert 0.1 < len(x) / sfx.SR < 3.5, name                                             # a sound effect, not a song
        assert 0.03 < float(np.sqrt(np.mean(x ** 2))) and float(np.max(np.abs(x))) <= 0.9, name
        assert name.isalpha() and name.islower() and len(name) <= 20, name                   # the name fits the address of its play button
    assert (sfx.make("vineboom") == sfx.make("vineboom")).all()                              # the same every time


def test_the_list_says_which_group_each_effect_is_in(api):
    code, d, _ = api.call("GET", "/api/sfx")
    assert code == 200 and all(x["group"] in ("meme", "basic") for x in d["library"]) and any(x["group"] == "meme" and x["name"] == "vineboom" for x in d["library"])
    code, data, hdr = api.call("GET", "/media/sfx/vineboom", raw=True)
    assert code == 200 and "audio" in hdr["Content-Type"] and data[:4] == b"RIFF"


@needs_ffmpeg
def test_many_sounds_and_a_short_video_can_be_added_one_after_the_other(api, tmp_path):
    for i, hz in enumerate((300, 500, 700)):
        code, d, _ = api.call("POST", f"/api/sfx?name=meme{i}.mp3", tone(tmp_path / f"m{i}.mp3", 1.0, hz).read_bytes())
        assert code == 201, d
    clip = tmp_path / "boom.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:r=10:d=2", "-f", "lavfi", "-i", "sine=frequency=400:d=2", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(clip)], check=True)
    code, d, _ = api.call("POST", "/api/sfx?name=boom.mp4", clip.read_bytes())
    assert code == 201 and d["name"] == "custom:boom.mp3"                                    # only the sound of the video is kept
    assert set(d["custom"]) == {"meme0.mp3", "meme1.mp3", "meme2.mp3", "boom.mp3"}
    assert api.call("GET", "/media/sfxc/boom.mp3", raw=True)[0] == 200
    assert api.call("POST", "/api/sfx?name=notes.txt", b"hello")[0] == 400
    long = tmp_path / "long.mp3"
    tone(long, 20.0)
    assert api.call("POST", "/api/sfx?name=long.mp3", long.read_bytes())[0] == 400            # a song is not an effect
    code, d, _ = api.call("DELETE", "/api/sfx?name=meme1.mp3")
    assert "meme1.mp3" not in d["custom"] and len(d["custom"]) == 3


@needs_ffmpeg
def test_a_sound_can_be_found_on_youtube_and_added_with_its_first_twelve_seconds(api, tmp_path, monkeypatch):
    seen = {}

    def fake_search(store, query, limit=8, ydl_class=None):
        seen["q"] = query
        return [{"id": "abc", "url": "https://www.youtube.com/watch?v=abc", "title": "Vine boom sound effect", "channel": "Sounds", "seconds": 5}]

    def fake_fetch(store, url, folder, ydl_class=None, say=lambda m: None, max_seconds=musicfetch.MAX_SECONDS):
        seen["max"] = max_seconds
        return tone(folder / "abc.mp3", 30.0), "Vine boom sound effect"
    monkeypatch.setattr(musicfetch, "search", fake_search)
    monkeypatch.setattr(musicfetch, "fetch_audio", fake_fetch)
    code, d, _ = api.call("POST", "/api/sfx/search", {"q": "vine boom sound effect"})
    assert code == 200 and d["results"][0]["title"] == "Vine boom sound effect" and seen["q"] == "vine boom sound effect"
    code, d, _ = api.call("POST", "/api/sfx/from-link", {"url": "https://www.youtube.com/watch?v=abc"})
    assert code == 201 and d["name"].startswith("custom:Vine_boom_sound_effect") and seen["max"] == sfx.FIND_MAX_VIDEO_SECONDS
    stored = api.app.store.brand_dir / "sfx_custom" / d["name"][7:]
    from wantedclip.media import probe_audio
    assert abs(probe_audio(stored) - sfx.FIND_KEEP_SECONDS) < 0.7                              # only the first 12 seconds
    code, d2, _ = api.call("POST", "/api/sfx/from-link", {"url": "https://www.youtube.com/watch?v=abc"})
    assert code == 201 and d2["name"] != d["name"] and len(d2["custom"]) == 2                  # the same sound twice keeps both, with different names
    monkeypatch.setattr(musicfetch, "search", lambda *a, **k: (_ for _ in ()).throw(musicfetch.MusicFetchError("Type a song name, or paste a YouTube link.")))
    assert api.call("POST", "/api/sfx/search", {"q": ""})[0] == 400


def test_the_page_is_in_the_menu_and_the_router():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static"
    assert 'id="nav-sounds"' in (root / "index.html").read_text(encoding="utf-8")
    js = (root / "app.js").read_text(encoding="utf-8")
    assert "['#/sounds', soundsView]" in js and "function soundsView()" in js and "sounds: ['Sound effects', 'volume']" in js
