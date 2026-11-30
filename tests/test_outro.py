"""The end card: what it is made of, how it is added after the last word, the Settings boxes, the upload of your own, and that it changes what a clip was made from."""
import shutil
import subprocess

import pytest
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import outro
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(autouse=True)
def own_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(outro, "cache_dir", lambda: tmp_path / "card-cache")             # every test makes its own cards


def make_clip(path, seconds=3, size="360x640", hz=300, audio=True):
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={hz}:d={seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-b:a", "160k", "-shortest"] if audio else []) + [str(path)]
    subprocess.run(cmd, check=True)
    return path


def test_the_words_are_cleaned_and_empty_ones_mean_the_apps_own(tmp_path):
    assert outro.clean_text("  Hi {there}\\ <b>\n you ", 60) == "Hi there b you"
    assert outro.clean_seconds(10) == 6.0 and outro.clean_seconds(0) == 2.0 and outro.clean_seconds("x") == outro.DEFAULT_SECONDS
    assert outro.config({"outro": "off"}, tmp_path) is None and outro.config({}, tmp_path) is None
    cfg = outro.config({"outro": "builtin", "outro_title": "", "outro_name": "Me"}, tmp_path)
    assert cfg["title"] == outro.DEFAULT_TITLE and cfg["name"] == "Me" and cfg["line"] == outro.DEFAULT_LINE and cfg["seconds"] == 3.0
    assert outro.config({"outro": "custom", "outro_file": "gone.mp4"}, tmp_path) is None          # a custom card that is gone: no card
    (tmp_path / "mine.mp4").write_bytes(b"x")
    assert outro.config({"outro": "custom", "outro_file": "mine.mp4"}, tmp_path)["file"].endswith("mine.mp4")
    assert outro.signature(None) is None and outro.signature(cfg) != outro.signature({**cfg, "name": "Other"})


@needs_ffmpeg
def test_the_built_in_card_is_added_after_the_clip_and_nothing_else_changes(tmp_path):
    clip = make_clip(tmp_path / "c.mp4", seconds=3)
    before = probe(str(clip))
    cfg = {"mode": "builtin", "title": "Want to make clips like this?", "name": "WantedClip", "line": "Link in bio", "seconds": 2.5}
    assert outro.attach(clip, cfg, tmp_path / "w") is True
    after = probe(str(clip))
    assert (after.width, after.height) == (before.width, before.height) and after.has_audio
    assert abs(after.duration - (before.duration + 2.5)) < 0.4                                        # the card is after the clip
    assert not (tmp_path / "w" / "outro").exists()                                                    # nothing is left behind
    jpg = outro.preview_jpg((270, 480), cfg, tmp_path / "p")
    assert jpg[:2] == b"\xff\xd8" and len(jpg) > 3000


@needs_ffmpeg
def test_your_own_video_is_fitted_to_the_clip_with_or_without_sound(tmp_path):
    clip = make_clip(tmp_path / "c.mp4", seconds=2, size="320x568")
    mine = make_clip(tmp_path / "mine.mp4", seconds=1.5, size="640x360", audio=False)                 # wide, no sound
    assert outro.attach(clip, {"mode": "custom", "file": str(mine)}, tmp_path / "w") is True
    info = probe(str(clip))
    assert (info.width, info.height) == (320, 568) and info.has_audio and abs(info.duration - 3.5) < 0.4


@needs_ffmpeg
def test_a_card_that_cannot_be_made_leaves_the_clip_as_it_was(tmp_path):
    clip = make_clip(tmp_path / "c.mp4", seconds=2)
    size = clip.stat().st_size
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    logs = []
    assert outro.attach(clip, {"mode": "custom", "file": str(bad)}, tmp_path / "w", logs.append) is False
    assert clip.stat().st_size == size and any("left out" in x for x in logs)
    silent = make_clip(tmp_path / "s.mp4", seconds=2, audio=False)
    assert outro.attach(silent, {"mode": "builtin", "title": "a", "name": "b", "line": "c", "seconds": 2.0}, tmp_path / "w2") is False     # a clip without sound is left alone


def test_the_settings_boxes_are_checked_and_shown(api):
    code, st, _ = api.call("GET", "/api/status")
    assert st["outro"]["mode"] == "off" and st["outro"]["defaults"]["name"] == "WantedClip" and st["outro"]["has_file"] is False
    code, _, _ = api.call("POST", "/api/settings", {"outro": "builtin", "outro_title": "  Get it {now} ", "outro_name": "X" * 50, "outro_seconds": 99})
    assert code == 200
    o = api.call("GET", "/api/status")[1]["outro"]
    assert o["mode"] == "builtin" and o["title"] == "Get it now" and len(o["name"]) == 24 and o["seconds"] == 6.0
    api.call("POST", "/api/settings", {"outro": "nonsense"})
    assert api.call("GET", "/api/status")[1]["outro"]["mode"] == "builtin"                           # junk keeps the choice


@needs_ffmpeg
def test_the_preview_and_the_upload_of_your_own_card(api, tmp_path):
    code, data, hdr = api.call("GET", "/api/outro/preview?title=Hello&name=Me&line=Bye", raw=True)
    assert code == 200 and hdr["Content-Type"] == "image/jpeg" and data[:2] == b"\xff\xd8"
    mine = make_clip(tmp_path / "mine.mp4", seconds=2, size="320x568")
    assert api.call("POST", "/api/outro/file?name=card.txt", b"hello")[0] == 400
    assert api.call("POST", "/api/outro/file?name=card.mp4", b"this is not a video")[0] == 400
    code, o, _ = api.call("POST", "/api/outro/file?name=card.mp4", mine.read_bytes())
    assert code == 201 and o["mode"] == "custom" and o["has_file"] and o["file_name"] == "card.mp4"
    assert api.call("GET", "/api/outro/file", raw=True)[0] == 200
    code, o, _ = api.call("DELETE", "/api/outro/file")
    assert code == 200 and o["has_file"] is False and o["mode"] == "builtin"


@needs_ffmpeg
def test_an_export_ends_with_the_card_and_changing_it_means_export_again(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    first = probe(str(api.app.store.dir(pid) / p["clips"][0]["file"])).duration
    assert not p["clips"][0]["stale"]
    api.call("POST", "/api/settings", {"outro": "builtin", "outro_seconds": 3})
    assert api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["stale"] is True                    # the clip was made without the card
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["clips"][0]["render"] == "done" and not p["clips"][0].get("stale"))
    assert abs(probe(str(api.app.store.dir(pid) / p["clips"][0]["file"])).duration - (first + 3)) < 0.6


@needs_ffmpeg
def test_the_card_is_made_once_and_reused_for_every_clip_of_the_same_kind(tmp_path, monkeypatch):
    made = []
    real = outro.build_card
    monkeypatch.setattr(outro, "build_card", lambda *a, **k: (made.append(a[1:3]) or real(*a, **k)))
    cfg = {"mode": "builtin", "title": "Want to make clips like this?", "name": "WantedClip", "line": "Link in bio", "seconds": 2.0}
    for i in range(3):
        clip = make_clip(tmp_path / f"c{i}.mp4", seconds=2)
        assert outro.attach(clip, cfg, tmp_path / f"w{i}") is True
        assert abs(probe(str(clip)).duration - 4.0) < 0.5
    assert len(made) == 1                                                                 # one card for three clips
    other = make_clip(tmp_path / "x.mp4", seconds=2)
    assert outro.attach(other, {**cfg, "name": "Other"}, tmp_path / "wx") is True        # another wording is another card
    assert len(made) == 2
    big = make_clip(tmp_path / "big.mp4", seconds=2, size="480x854")
    assert outro.attach(big, cfg, tmp_path / "wb") is True                                # another size is another card
    assert len(made) == 3
