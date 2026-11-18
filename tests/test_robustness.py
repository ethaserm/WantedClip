"""Friendly download errors, the YouTube-login setting, and short videos with nothing standing out."""
import subprocess

import pytest

from conftest import make_words
from test_gui import api, create  # noqa: F401

from wantedclip import pipeline
from wantedclip.gui.jobs import download_message

AGE = "\x1b[0;31mERROR:\x1b[0m [youtube] tJbzMqJGH4k: Sign in to confirm your age. This video may be inappropriate"


def test_age_restricted_downloads_get_a_plain_explanation():
    msg = download_message(AGE)
    assert "age-restricted" in msg and "Settings" in msg and "\x1b" not in msg and "[0;31m" not in msg
    with_browser = download_message(AGE, "chrome")
    assert "chrome" in with_browser and "Close" in with_browser


def test_other_download_problems_are_explained_too():
    assert "private" in download_message("ERROR: [youtube] x: Private video. Sign in if you've been granted access")
    msg = download_message("ERROR: Video unavailable")
    assert "isn't available" in msg and "network" in msg and "drag a video file" in msg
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


def _make_video(path, w=320, h=180, secs=2, audio=True, fps=25, extra=()):
    import subprocess
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate={fps}:duration={secs}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}"]
    cmd += [*extra, "-c:v", "libx264", "-pix_fmt", "yuv420p"] + (["-c:a", "aac"] if audio else []) + [str(path)]
    subprocess.run(cmd, check=True)
    return path


def test_without_ffprobe_the_video_is_read_with_ffmpeg_alone_and_gives_the_same_answers(tmp_path, monkeypatch):
    import subprocess

    from wantedclip import media
    if not (media.shutil.which("ffmpeg") and media.shutil.which("ffprobe")):
        pytest.skip("needs ffmpeg and ffprobe to compare")
    files = [_make_video(tmp_path / "a.mp4"), _make_video(tmp_path / "b.mp4", 640, 360, 3, audio=False, fps=30),
             _make_video(tmp_path / "c.mp4", 180, 320, 2, fps=24)]
    real = [media.probe(str(f)) for f in files]
    real_run = subprocess.run

    def no_ffprobe(cmd, *a, **k):
        if cmd and cmd[0] == "ffprobe":
            raise FileNotFoundError(2, "The system cannot find the file specified")
        return real_run(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "run", no_ffprobe)
    for f, want in zip(files, real):
        got = media.probe(str(f))
        assert (got.width, got.height, got.has_audio) == (want.width, want.height, want.has_audio)
        assert got.fps == pytest.approx(want.fps, abs=0.01) and got.duration == pytest.approx(want.duration, abs=0.05)
    assert media.probe_audio(files[0]) == pytest.approx(2.0, abs=0.1) and media.probe_audio(files[1]) is None   # a video with no sound
    with pytest.raises(RuntimeError, match="no video stream|could not read"):
        (tmp_path / "x.txt").write_text("not a video")
        media.probe(str(tmp_path / "x.txt"))


def test_a_rotated_phone_video_is_read_the_same_way_without_ffprobe(tmp_path, monkeypatch):
    import subprocess

    from wantedclip import media
    if not (media.shutil.which("ffmpeg") and media.shutil.which("ffprobe")):
        pytest.skip("needs ffmpeg and ffprobe to compare")
    f = _make_video(tmp_path / "r.mp4", 320, 180, 2, extra=("-display_rotation:v", "90")) if False else None
    src = _make_video(tmp_path / "plain.mp4", 320, 180, 2)
    rotated = tmp_path / "rot.mp4"
    done = subprocess.run(["ffmpeg", "-y", "-v", "error", "-display_rotation", "90", "-i", str(src), "-c", "copy", str(rotated)], capture_output=True)
    if done.returncode != 0 or not rotated.exists():
        pytest.skip("this ffmpeg can't write a rotation")
    want = media.probe(str(rotated))
    real_run = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **k: (_ for _ in ()).throw(FileNotFoundError()) if cmd[0] == "ffprobe" else real_run(cmd, *a, **k))
    got = media.probe(str(rotated))
    assert (got.width, got.height) == (want.width, want.height)


def test_a_missing_program_without_a_file_name_gets_a_plain_message():
    from wantedclip.gui.jobs import friendly
    assert "ffmpeg" in friendly(FileNotFoundError(2, "The system cannot find the file specified"))
    assert "x.mp4" in friendly(FileNotFoundError(2, "No such file", "x.mp4"))          # a missing FILE keeps its own message


def test_yt_dlps_boilerplate_does_not_make_every_error_look_like_an_old_downloader():
    from wantedclip.gui.ytauth import download_message, plain_error
    tail = "; please report this issue on https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the appropriate issue template. Confirm you are on the latest version using  yt-dlp -U"
    net = download_message("ERROR: [youtube] x: Unable to download webpage: HTTPSConnectionPool(host='www.youtube.com'): Max retries exceeded (Caused by ProxyError('Unable to connect to proxy'))" + tail)
    assert "Couldn't reach YouTube" in net and "out of date" not in net
    timeout = download_message("ERROR: [youtube] x: Unable to download API page: The read operation timed out" + tail)
    assert "Couldn't reach YouTube" in timeout
    odd = download_message("ERROR: [youtube] x: Some strange new problem nobody has seen" + tail)
    assert "out of date" not in odd and odd.startswith("The download failed")                          # unknown: say what it was, do not guess "update"
    real = download_message("ERROR: [youtube] x: nsig extraction failed: Some formats may be missing" + tail)
    assert "out of date" in real                                                                       # a real sign of an old downloader still says so
    assert plain_error("\x1b[0;31mERROR:\x1b[0m [youtube] x: boom" + tail) == "[youtube] x: boom"
    assert "age-restricted" in download_message("ERROR: [youtube] x: Sign in to confirm your age" + tail)             # a real age check is still explained as one


def test_a_network_that_swaps_youtubes_certificate_is_explained_and_the_system_certificates_are_used(tmp_path):
    from wantedclip.gui.store import Store
    from wantedclip.gui.ytauth import CERTIFICATE_MESSAGE, auth_options, download_message
    raw = ("ERROR: [youtube:search_url] query \"gta 6\" page 1: Unable to download API page: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
           "unable to get local issuer certificate (_ssl.c:1032) (caused by CertificateVerifyError(''))")
    assert download_message(raw) == CERTIFICATE_MESSAGE and "phone's hotspot" in CERTIFICATE_MESSAGE and "Settings" in CERTIFICATE_MESSAGE
    store = Store(tmp_path)
    opts, _ = auth_options(store)
    assert opts["compat_opts"] == ["no-certifi"] and "nocheckcertificate" not in opts                  # the computer's own trusted list, certificates still checked
    store.save_settings({"ignore_certs": True})
    assert auth_options(store)[0]["nocheckcertificate"] is True                                          # only when you chose it
