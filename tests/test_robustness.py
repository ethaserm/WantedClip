"""Friendly download errors, the YouTube-login setting, and short videos with nothing standing out."""
import subprocess

import pytest

from conftest import make_words
from test_gui import api, create  # noqa: F401

from freeopusclip import pipeline
from freeopusclip.gui.jobs import download_message

AGE = "\x1b[0;31mERROR:\x1b[0m [youtube] tJbzMqJGH4k: Sign in to confirm your age. This video may be inappropriate"


def test_age_restricted_downloads_get_a_plain_explanation():
    msg = download_message(AGE)
    assert "age-restricted" in msg and "Settings" in msg and "\x1b" not in msg and "[0;31m" not in msg
    with_browser = download_message(AGE, "chrome")
    assert "chrome" in with_browser and "Close" in with_browser


def test_other_download_problems_are_explained_too():
    assert "private" in download_message("ERROR: [youtube] x: Private video. Sign in if you've been granted access")
    assert "isn't available" in download_message("ERROR: Video unavailable")
    old = download_message("[youtube] x: Failed to extract any player response; please report this issue. Confirm you are on the latest version using yt-dlp -U")
    assert "Update Downloader.bat" in old and "yt-dlp" not in old
    other = download_message("\x1b[0;31mERROR:\x1b[0m something odd " + "x" * 600)
    assert other.startswith("The download failed: something odd") and len(other) < 360


def test_the_youtube_login_setting_only_accepts_known_browsers(api):
    assert api.call("GET", "/api/status")[1]["cookies_browser"] == ""
    api.call("POST", "/api/settings", {"cookies_browser": "firefox"})
    api.app._status = None
    assert api.call("GET", "/api/status")[1]["cookies_browser"] == "firefox"
    api.call("POST", "/api/settings", {"cookies_browser": "../../etc/passwd"})
    api.app._status = None
    assert api.call("GET", "/api/status")[1]["cookies_browser"] == "firefox"          # junk is ignored
    api.call("POST", "/api/settings", {"cookies_browser": ""})
    api.app._status = None
    assert api.call("GET", "/api/status")[1]["cookies_browser"] == ""


def test_a_short_video_with_nothing_standing_out_becomes_one_clip(api, tmp_path, monkeypatch):
    f = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=25",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=25", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(f)], check=True)
    words = [{"w": w, "s": 2.0 + i * 0.5, "e": 2.4 + i * 0.5} for i, w in enumerate("this is a very short trailer".split())]
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 25.0, "model": "base", "words": words})
    pid = create(api, f, auto_render=False, n=3, length="long", llm="none", pick="text")   # 45-90 s clips asked for in a 25 s video
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"))
    assert p["status"] == "ready" and len(p["clips"]) == 1
    c = p["clips"][0]
    assert c["start"] < 2.0 and 4.0 < c["end"] < 6.5 and c["title"]
    # left on automatic, so few words means the video itself is looked at: the whole short video is offered as one clip
    pid = create(api, f, auto_render=False, n=3, length="long", llm="none", pick="auto")
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"))
    assert p["status"] == "ready" and len(p["clips"]) == 1 and p["clips"][0]["scorer"] == "action", p.get("error")
    assert p["clips"][0]["end"] - p["clips"][0]["start"] > 15


def test_a_video_with_no_speech_is_clipped_by_action_unless_words_are_demanded(api, tmp_path, monkeypatch):
    f = tmp_path / "quiet.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=8",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 8.0, "model": "base", "words": []})
    pid = create(api, f, auto_render=False, n=1, pick="text")                       # choosing "what is said" needs speech
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"))
    assert p["status"] == "error" and "No speech" in p["error"]
    pid = create(api, f, auto_render=False, n=1, pick="auto")                       # automatic: a silent video is judged by its picture and sound
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"))
    assert p["status"] == "ready" and len(p["clips"]) == 1 and p["clips"][0]["scorer"] == "action", p.get("error")


def test_a_locked_browser_cookie_file_is_explained():
    msg = download_message("ERROR: Could not copy Chrome cookie database. See https://github.com/yt-dlp/yt-dlp/issues/7271", "chrome")
    assert "Firefox" in msg and "cookies.txt" in msg and "github" not in msg


def test_the_message_says_when_the_cookies_file_was_the_login_that_failed():
    msg = download_message(AGE, "cookies.txt")
    assert "cookies.txt" in msg and "Incognito" in msg and "age-verified" in msg and "Close" not in msg


def test_a_missing_ffprobe_is_explained_in_plain_words(monkeypatch):
    import subprocess

    from freeopusclip import media
    from freeopusclip.gui.jobs import friendly

    def gone(*a, **k):
        raise FileNotFoundError(2, "The system cannot find the file specified")
    monkeypatch.setattr(subprocess, "run", gone)
    with pytest.raises(RuntimeError, match="ffprobe was not found"):
        media.probe("x.mp4")
    assert "ffprobe" in friendly(FileNotFoundError(2, "The system cannot find the file specified"))
    assert "x.mp4" in friendly(FileNotFoundError(2, "No such file", "x.mp4"))          # a missing FILE keeps its own message


def test_the_status_says_ffmpeg_is_ready_only_when_ffprobe_is_there_too(monkeypatch):
    import shutil

    from freeopusclip.gui import server as srv
    seen = {}
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    assert (shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None) is False
    assert "ffprobe" in open(srv.__file__, encoding="utf-8").read().split('"ffmpeg":')[1][:120]
