"""A very old ffmpeg is noticed, the app's own newer one is used first, and the page can ask for it."""
import os
from pathlib import Path

from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import newffmpeg


def test_an_old_ffmpeg_is_recognised_from_its_version_line():
    assert newffmpeg.is_old("ffmpeg version N-90590-g197a4e8fee Copyright (c) 2000-2018 the FFmpeg developers")
    assert not newffmpeg.is_old("ffmpeg version 7.1.1-essentials_build Copyright (c) 2000-2025 the FFmpeg developers")
    assert not newffmpeg.is_old("")                                                          # nothing known: no claim


def test_the_apps_own_ffmpeg_goes_first_on_the_path(tmp_path, monkeypatch):
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin")
    assert not newffmpeg.use_if_installed()
    exe = ".exe" if os.name == "nt" else ""
    for name in ("ffmpeg", "ffprobe"):
        (newffmpeg.folder() / f"{name}{exe}").parent.mkdir(parents=True, exist_ok=True)
        (newffmpeg.folder() / f"{name}{exe}").write_bytes(b"x")
    assert newffmpeg.use_if_installed() and os.environ["PATH"].split(os.pathsep)[0] == str(newffmpeg.folder())
    assert newffmpeg.use_if_installed() and os.environ["PATH"].split(os.pathsep).count(str(newffmpeg.folder())) == 1


def test_the_page_can_ask_about_and_start_the_download(api, monkeypatch):
    code, d, _ = api.call("GET", "/api/ffmpeg")
    assert code == 200 and {"version", "old", "own", "busy", "windows"} <= set(d)
    started = []
    monkeypatch.setattr(newffmpeg.Fetch, "_run", lambda self: started.append(1) or setattr(self, "busy", False))
    code, d, _ = api.call("POST", "/api/ffmpeg/update", {})
    assert code == 202 and d["started"] is True
