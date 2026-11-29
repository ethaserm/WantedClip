"""The Sound effects page: the meme-style effects the app makes, adding many sounds (and short videos), and finding sounds online."""
import shutil
import subprocess

import numpy as np
import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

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


# ----------------------------------------------------------------------------- one recording with many sounds ("top 20 meme sounds")

def compilation(path, parts=((300, 1.0), (500, 0.5), (700, 2.0)), gap=0.6):
    """Tones of different lengths with quiet between them, like a video that plays one meme sound after the other."""
    inputs, labels = [], []
    for i, (hz, sec) in enumerate(parts):
        inputs += ["-f", "lavfi", "-i", f"sine=f={hz}:d={sec}"]
        labels.append(f"[{i * 2}:a]")
        if i < len(parts) - 1:
            inputs += ["-f", "lavfi", "-t", str(gap), "-i", "anullsrc=r=44100:cl=mono"]
            labels.append(f"[{i * 2 + 1}:a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", "".join(labels) + f"concat=n={len(labels)}:v=0:a=1", "-ar", "44100", "-ac", "1", str(path)], check=True)
    return path


@needs_ffmpeg
def test_the_separate_sounds_are_found_at_the_quiet_gaps(tmp_path):
    f = compilation(tmp_path / "c.wav")
    pieces = sfx.detect_pieces(f)
    assert len(pieces) == 3
    assert abs(pieces[0]["end"] - pieces[0]["start"] - 1.1) < 0.25 and abs(pieces[2]["end"] - pieces[2]["start"] - 2.1) < 0.25
    assert all(pieces[i]["end"] <= pieces[i + 1]["start"] + 0.2 for i in range(2))
    assert len(sfx.detect_pieces(tmp_path / "c.wav", "fewer")) <= 3 and len(sfx.detect_pieces(tmp_path / "c.wav", "more")) >= 3
    one = tone(tmp_path / "one.wav", 2.0)
    assert len(sfx.detect_pieces(one)) == 1                                                  # no gap: one sound
    long = compilation(tmp_path / "long.wav", parts=((300, 20.0),))
    assert sfx.detect_pieces(long)[0]["end"] - sfx.detect_pieces(long)[0]["start"] <= sfx.MAX_PIECE + 0.01       # a very long stretch is shortened


@needs_ffmpeg
def test_a_long_recording_is_cut_into_sounds_you_choose_and_name(api, tmp_path):
    rec = compilation(tmp_path / "top.wav")
    code, d, _ = api.call("POST", "/api/sfx/split/file?name=Top_meme_sounds.wav", rec.read_bytes())
    assert code == 201 and len(d["pieces"]) == 3 and d["title"] == "Top meme sounds" and d["level"] == "normal"
    sid = d["id"]
    assert api.call("GET", f"/media/sfxpending/{sid}", raw=True)[0] == 200                   # the page plays the pieces from it
    code, d2, _ = api.call("POST", "/api/sfx/split/detect", {"id": sid, "level": "more"})
    assert code == 200 and d2["level"] == "more" and len(d2["pieces"]) >= 3
    chosen = [{"start": d["pieces"][0]["start"], "end": d["pieces"][0]["end"], "name": "Where are you going"},
              {"start": d["pieces"][2]["start"], "end": d["pieces"][2]["end"], "name": ""},
              {"start": 1.0, "end": 1.05, "name": "too short"}]                              # this one is refused: not even a blip
    code, r, _ = api.call("POST", "/api/sfx/split/save", {"id": sid, "pieces": chosen})
    assert code == 201 and len(r["added"]) == 2 and len(r["problems"]) == 1
    assert "Where_are_you_going.mp3" in r["custom"] and any(n.startswith("Top_meme_sounds_02") for n in r["custom"])
    from wantedclip.media import probe_audio
    assert abs(probe_audio(api.app.store.brand_dir / "sfx_custom" / "Where_are_you_going.mp3") - (chosen[0]["end"] - chosen[0]["start"])) < 0.3
    assert api.call("GET", f"/media/sfxpending/{sid}", raw=True)[0] == 404                   # the working copy is gone
    assert api.call("POST", "/api/sfx/split/detect", {"id": sid})[0] == 404


@needs_ffmpeg
def test_a_recording_can_be_cancelled_and_a_bad_id_is_refused(api, tmp_path):
    d = api.call("POST", "/api/sfx/split/file?name=a.wav", compilation(tmp_path / "a.wav").read_bytes())[1]
    assert api.call("POST", "/api/sfx/split/cancel", {"id": d["id"]})[0] == 200
    assert api.call("GET", f"/media/sfxpending/{d['id']}", raw=True)[0] == 404
    assert api.call("POST", "/api/sfx/split/save", {"id": "../../etc", "pieces": []})[0] == 404
    assert api.call("POST", "/api/sfx/split/file?name=x.txt", b"hello")[0] == 400
    assert api.call("POST", "/api/sfx/split/file?name=bad.wav", b"this is not a sound")[0] == 400
    assert not list((api.app.store.brand_dir / "sfx_pending").glob("*"))                      # nothing is left behind


@needs_ffmpeg
def test_a_youtube_video_can_be_split_too(api, tmp_path, monkeypatch):
    seen = {}

    def fake_fetch(store, url, folder, ydl_class=None, say=lambda m: None, max_seconds=musicfetch.MAX_SECONDS):
        seen["max"] = max_seconds
        folder.mkdir(parents=True, exist_ok=True)
        compilation(folder / "x.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(folder / "x.wav"), str(folder / "x.mp3")], check=True)
        return folder / "x.mp3", "Top 20 Viral Meme Sound Effects"
    monkeypatch.setattr(musicfetch, "fetch_audio", fake_fetch)
    code, d, _ = api.call("POST", "/api/sfx/split/link", {"url": "https://www.youtube.com/watch?v=abc"})
    assert code == 201 and len(d["pieces"]) == 3 and seen["max"] == sfx.SPLIT_MAX_VIDEO_SECONDS and d["title"].startswith("Top 20")
    api.call("POST", "/api/sfx/split/cancel", {"id": d["id"]})
    js = (__import__("pathlib").Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Split into sounds" in js and "Split a long file" in js


# ----------------------------------------------------------------------------- renaming a sound of yours

@needs_ffmpeg
def test_a_sound_can_be_renamed_and_names_are_checked(api, tmp_path):
    for n in ("a.mp3", "b.mp3"):
        assert api.call("POST", f"/api/sfx?name={n}", tone(tmp_path / n, 1.0).read_bytes())[0] == 201
    code, d, _ = api.call("POST", "/api/sfx/rename", {"name": "a.mp3", "to": "  Where are   you going "})
    assert code == 200 and d["renamed"] == "Where_are_you_going.mp3" and "Where_are_you_going.mp3" in d["custom"] and "a.mp3" not in d["custom"]
    assert api.call("GET", "/media/sfxc/Where_are_you_going.mp3", raw=True)[0] == 200 and api.call("GET", "/media/sfxc/a.mp3", raw=True)[0] == 404
    assert api.call("POST", "/api/sfx/rename", {"name": "b.mp3", "to": "Where are you going"})[0] == 400        # that name is taken
    assert api.call("POST", "/api/sfx/rename", {"name": "b.mp3", "to": "   "})[0] == 400
    assert api.call("POST", "/api/sfx/rename", {"name": "gone.mp3", "to": "x"})[0] == 404
    code, d, _ = api.call("POST", "/api/sfx/rename", {"name": "Where_are_you_going.mp3", "to": "where are you GOING"})
    assert code == 200 and d["renamed"] == "where_are_you_GOING.mp3"                                              # only the capitals changed: fine
    code, d, _ = api.call("POST", "/api/sfx/rename", {"name": "b.mp3", "to": "../../etc/passwd"})
    assert code == 200 and "/" not in d["renamed"] and ".." not in d["renamed"]                                    # the name cannot leave the folder


@needs_ffmpeg
def test_a_renamed_sound_stays_on_the_clips_that_use_it_and_they_are_not_marked_as_edited(api, video, tmp_path):
    from test_gui import create
    api.call("POST", "/api/sfx?name=boom.mp3", tone(tmp_path / "boom.mp3", 1.0).read_bytes())
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert api.call("POST", f"/api/projects/{pid}/clips/0/sfx", {"items": [{"name": "custom:boom.mp3", "at": 0.5, "vol": 70}]})[0] == 200
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["clips"][0]["render"] == "done" and not p["clips"][0].get("stale"))
    assert p["clips"][0]["sfx"][0]["name"] == "custom:boom.mp3"
    code, d, _ = api.call("POST", "/api/sfx/rename", {"name": "boom.mp3", "to": "Big boom"})
    assert code == 200
    p = api.call("GET", f"/api/projects/{pid}")[1]
    assert p["clips"][0]["sfx"][0]["name"] == "custom:Big_boom.mp3"                                                # the clip follows the new name
    assert not p["clips"][0].get("stale")                                                                           # and its video is still up to date
