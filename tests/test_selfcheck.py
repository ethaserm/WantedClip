"""Check my setup: each check says plainly what works and what to fix."""
import json
import sys
import threading
import types
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pytest

from wantedclip.gui import selfcheck as sc
from wantedclip.gui import server as srv
from wantedclip.gui.store import Store


def with_version(monkeypatch, days_old):
    d = date.today() - timedelta(days=days_old)
    fake = types.SimpleNamespace(version=types.SimpleNamespace(__version__=f"{d.year}.{d.month:02d}.{d.day:02d}"))
    monkeypatch.setitem(sys.modules, "yt_dlp", fake)


def test_the_downloader_age_is_judged(monkeypatch):
    with_version(monkeypatch, 3)
    assert sc.check_downloader()["state"] == "ok"
    with_version(monkeypatch, 30)
    assert sc.check_downloader()["state"] == "warn"
    with_version(monkeypatch, 120)
    r = sc.check_downloader()
    assert r["state"] == "bad" and "120 days old" in r["detail"] and "Update Downloader.bat" in r["fix"]
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(version=types.SimpleNamespace(__version__="nightly")))
    assert sc.check_downloader()["state"] == "ok"


def test_disk_space_is_judged(monkeypatch, tmp_path):
    for free_gb, state in ((3, "bad"), (10, "warn"), (100, "ok")):
        monkeypatch.setattr(sc.shutil, "disk_usage", lambda p, g=free_gb: types.SimpleNamespace(free=g * 1024 ** 3))
        assert sc.check_disk(tmp_path)["state"] == state


def test_the_javascript_helper_must_exist_and_run(monkeypatch, tmp_path):
    from wantedclip.gui import ytauth
    monkeypatch.setattr(ytauth, "find_runtime", lambda name: None)
    r = sc.check_js()
    assert r["state"] == "bad" and "Install Download Helper.bat" in r["fix"]
    broken = tmp_path / "deno.cmd"
    broken.write_text("#!/bin/sh\nexit 3\n")
    broken.chmod(0o755)
    monkeypatch.setattr(ytauth, "find_runtime", lambda name: str(broken) if name == "deno" else None)
    r = sc.check_js()
    assert r["state"] == "bad" and "does not run" in r["detail"]
    good = tmp_path / "node"
    good.write_text("#!/bin/sh\necho v22.1.0\n")
    good.chmod(0o755)
    monkeypatch.setattr(ytauth, "find_runtime", lambda name: str(good) if name == "deno" else None)
    monkeypatch.setitem(sys.modules, "yt_dlp_ejs", types.ModuleType("yt_dlp_ejs"))
    r = sc.check_js()
    assert r["state"] == "ok" and "v22.1.0" in r["detail"]
    monkeypatch.setitem(sys.modules, "yt_dlp_ejs", None)                                  # an import that fails
    r = sc.check_js()
    assert r["state"] == "bad" and "helper scripts are missing" in r["detail"]


def test_the_internet_check_names_what_it_could_not_reach(monkeypatch):
    class R:
        def read(self, n=-1):
            return b""
    monkeypatch.setattr(sc.urllib.request, "urlopen", lambda req, timeout=0, context=None: R())
    assert sc.check_internet()["state"] == "ok"

    def blocked(req, timeout=0, context=None):
        if "youtube" in req.full_url:
            raise urllib.error.URLError("proxy refused")
        return R()
    monkeypatch.setattr(sc.urllib.request, "urlopen", blocked)
    r = sc.check_internet()
    assert r["state"] == "bad" and "YouTube: proxy refused" in r["detail"] and "Google" not in r["detail"].split("Could not reach:")[1]


def fake_ytdlp(monkeypatch, info=None, error=None):
    class Y:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            if error:
                raise Exception(error)
            return info
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Y, version=types.SimpleNamespace(__version__="2026.01.01")))


def test_opening_a_link_reports_success_or_what_yt_dlp_said(monkeypatch):
    fake_ytdlp(monkeypatch, info={"title": "GTA 6 LAUNCH", "is_live": True})
    r = sc.check_open("https://www.youtube.com/watch?v=x", {})
    assert r["state"] == "ok" and "live stream" in r["detail"] and "GTA 6 LAUNCH" in r["detail"]
    fake_ytdlp(monkeypatch, error="ERROR: [youtube] x: nsig extraction failed: Some formats may be missing; please report this issue on github. Make sure you are using the latest version")
    r = sc.check_open("https://www.youtube.com/watch?v=x", {})
    assert r["state"] == "bad" and "nsig extraction failed" in r["detail"] and "out of date" in r["fix"]          # the real words AND the plain advice
    assert "please report" not in r["detail"]                                                                   # without yt-dlp's boilerplate
    fake_ytdlp(monkeypatch, error="ERROR: [youtube] x: Unable to download API page: ('Unable to connect to proxy', OSError('Tunnel connection failed: 403 Forbidden')); please report this issue on github. Confirm you are on the latest version using yt-dlp -U")
    r = sc.check_open("https://www.youtube.com/watch?v=x", {})
    assert r["state"] == "bad" and "Couldn't reach YouTube" in r["fix"] and "out of date" not in r["fix"]       # a blocked network is not "update me"


def test_folders_are_tried_for_real(tmp_path):
    ok = sc.check_folders({"export_folder": str(tmp_path / "Ready to post"), "autoclip_folder": ""})
    assert [r["state"] for r in ok] == ["ok"] and (tmp_path / "Ready to post").is_dir() and not list((tmp_path / "Ready to post").iterdir())
    none = sc.check_folders({"export_folder": "", "autoclip_folder": ""})
    assert none[0]["state"] == "warn"
    a_file = tmp_path / "file.txt"
    a_file.write_text("x")
    rows = sc.check_folders({"export_folder": str(a_file / "inside"), "autoclip_folder": str(tmp_path / "G drive not connected")})
    assert [r["state"] for r in rows] == ["bad", "bad"] and "Google Drive for desktop" in rows[1]["fix"]
    drive = tmp_path / "Drive"
    drive.mkdir()
    (drive / "a.mp4").write_bytes(b"x")
    (drive / "b.mkv").write_bytes(b"x")
    rows = sc.check_folders({"export_folder": "", "autoclip_folder": str(drive)})
    assert rows[1]["state"] == "ok" and "2 videos waiting" in rows[1]["detail"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = srv.App(Store(tmp_path / "home"))
    for name in ("check_ffmpeg", "check_parts", "check_downloader", "check_js", "check_internet", "check_faces"):
        monkeypatch.setattr(sc, name, lambda n=name: sc._row(n, n, "ok", "fine"))
    monkeypatch.setattr(sc, "check_open", lambda url, extra: sc._row("open", "open", "ok", "opened " + url))
    return a


def test_all_the_checks_run_in_order_and_a_check_that_breaks_is_a_finding(app, monkeypatch):
    rows = sc.run_checks(app)
    ids = [r["id"] for r in rows]
    assert ids[:6] == ["check_ffmpeg", "check_parts", "check_downloader", "check_js", "check_internet", "open"]
    assert {"disk", "whisper", "export", "youtube", "radar"} <= set(ids)
    assert [r for r in rows if r["id"] == "open"][0]["detail"] == "opened " + sc.ZOO                         # an ordinary video when no link is given
    monkeypatch.setattr(sc, "check_faces", lambda: 1 / 0)
    rows = sc.run_checks(app, "https://www.youtube.com/watch?v=live1")
    broken = [r for r in rows if r["id"] == "error"]
    assert broken and broken[0]["state"] == "bad" and "division by zero" in broken[0]["detail"]
    assert [r for r in rows if r["id"] == "open"][0]["detail"] == "opened https://www.youtube.com/watch?v=live1"


def test_the_report_is_plain_text_to_paste(app):
    text = sc.report([sc._row("a", "Disk space", "bad", "Only 2 GB free.", "Free some space."), sc._row("b", "Internet", "ok", "fine", "unused")])
    lines = text.splitlines()
    assert lines[0].startswith("WantedClip setup check") and lines[1] == "BAD  Disk space: Only 2 GB free.  -> Free some space." and lines[2] == "OK   Internet: fine"


def test_the_page_can_run_the_check_and_defaults_to_the_biggest_live_stream(app):
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(body):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/selfcheck", method="POST", data=json.dumps(body).encode(),
                                     headers={"X-Token": app.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        code, r = call({})
        assert code == 200 and r["tried"] == sc.ZOO and r["report"].startswith("WantedClip setup check") and r["rows"]
        app.radar.found = {"yt:a": {"platform": "youtube", "url": "https://www.youtube.com/watch?v=small", "viewers": 300},
                           "yt:b": {"platform": "youtube", "url": "https://www.youtube.com/watch?v=big", "viewers": 9000},
                           "tw:c": {"platform": "twitch", "url": "https://www.twitch.tv/x", "viewers": 99999}}
        assert call({})[1]["tried"] == "https://www.youtube.com/watch?v=big"
        assert call({"url": "https://www.youtube.com/watch?v=mine"})[1]["tried"] == "https://www.youtube.com/watch?v=mine"
        assert call({"url": "not a link"})[0] == 400
    finally:
        server.shutdown()


# ---------------------------------------------------------------- did the app stop by itself?

def test_the_crash_log_is_read_and_explained(tmp_path):
    assert sc.check_crashes(tmp_path) is None                                             # no log yet
    log = tmp_path / "crash.log"
    log.write_text("--- started 2026-11-18 09:00:00 ---\n--- stopped cleanly ---\n--- started 2026-11-18 10:00:00 ---\n", encoding="utf-8")
    assert sc.check_crashes(tmp_path)["state"] == "ok"                                   # the current run is still going
    log.write_text("".join(f"--- started 2026-11-18 0{i}:00:00 ---\n" for i in range(5)), encoding="utf-8")
    r = sc.check_crashes(tmp_path)
    assert r["state"] == "warn" and "4 times" in r["detail"]                              # four starts that never said they stopped
    log.write_text("--- started 2026-11-18 09:00:00 ---\nWindows fatal exception: access violation\n\nThread 0x1 (most recent call first):\n  File \"ctranslate2\", line 5\n--- started 2026-11-18 09:05:00 ---\n", encoding="utf-8")
    r = sc.check_crashes(tmp_path)
    assert r["state"] == "bad" and "access violation" in r["detail"] and "ctranslate2" in r["detail"]
    log.write_text("--- started x ---\nUNCAUGHT error in thread stream-ab12 at 09:01:02:\nTraceback...\nValueError: boom\n--- started y ---\n", encoding="utf-8")
    assert sc.check_crashes(tmp_path)["state"] == "bad"


def test_the_app_writes_a_crash_log_with_starts_stops_and_thread_errors(tmp_path):
    import threading
    from wantedclip.gui import server as srv
    original = threading.excepthook
    try:
        fh = srv._start_crash_log(tmp_path)
        t = threading.Thread(target=lambda: 1 / 0, name="a-broken-watch")
        t.start()
        t.join()
        srv._crash_note(fh, "--- stopped cleanly ---")
        text = (tmp_path / "crash.log").read_text(encoding="utf-8")
        assert text.startswith("--- started ") and "UNCAUGHT error in thread a-broken-watch" in text and "ZeroDivisionError" in text and text.rstrip().endswith("--- stopped cleanly ---")
    finally:
        threading.excepthook = original
        import faulthandler
        faulthandler.disable()
        fh.close()


def test_the_launcher_starts_the_app_again_when_it_stops_by_itself():
    from pathlib import Path
    start = (Path(__file__).resolve().parent.parent / "Start WantedClip.bat").read_bytes().decode()
    assert ":run\r\n%PY% -m wantedclip.gui %FOC_ARGS%\r\nif errorlevel 1" in start and "goto run" in start and "LSS 40" in start     # restarts, but not for ever
    assert "timeout /t 5" in start and "crash.log" in start and start.rstrip().endswith("pause")


def test_a_run_that_ended_without_saying_goodbye_is_noted_with_when_it_was_last_seen_and_sleep_is_noticed(tmp_path):
    import time as _t
    from wantedclip.gui import server as srv
    log = tmp_path / "crash.log"
    log.write_text("--- started 2026-11-18 19:00:00 ---\n", encoding="utf-8")
    (tmp_path / "alive.txt").write_text(str(_t.mktime((2026, 11, 18, 19, 43, 10, 0, 0, -1))), encoding="utf-8")
    note = srv._previous_run_note(tmp_path)
    assert "ended without saying goodbye" in note and "19:43:10" in note
    log.write_text("--- started 2026-11-18 19:00:00 ---\n--- stopped cleanly ---\n", encoding="utf-8")
    assert srv._previous_run_note(tmp_path) == ""                                         # a clean stop says nothing
    assert srv._previous_run_note(tmp_path / "nothing-here") == ""
    log.write_text("--- started 2026-11-18 19:00:00 ---\n", encoding="utf-8")
    import threading, faulthandler
    original = threading.excepthook
    try:
        fh = srv._start_crash_log(tmp_path)
        text = log.read_text(encoding="utf-8")
        assert text.count("--- started") == 2 and "ended without saying goodbye" in text.split("--- started")[2]
        r = sc.check_crashes(tmp_path)
        assert r["state"] == "warn" and "last seen alive at 19:43:10" in r["detail"]
        last = _t.time()
        assert srv._heartbeat_step(tmp_path, fh, last, last + 30, 30) == last + 30        # a normal tick: nothing written
        assert "asleep" not in log.read_text(encoding="utf-8")
        srv._heartbeat_step(tmp_path, fh, last, last + 1500, 30)                          # 25 minutes with no tick
        assert "asleep" in log.read_text(encoding="utf-8") and "25 min" in log.read_text(encoding="utf-8")
        assert float((tmp_path / "alive.txt").read_text()) == last + 1500
    finally:
        threading.excepthook = original
        faulthandler.disable()
