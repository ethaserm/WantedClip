"""The Windows installer: the folder it packs (installer/stage.py) and the files that build it."""
import importlib.util
from pathlib import Path

from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

ROOT = Path(__file__).resolve().parent.parent


def load_stage():
    spec = importlib.util.spec_from_file_location("stage", ROOT / "installer" / "stage.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_stage_folder_holds_the_app_its_python_ffmpeg_and_the_launcher(tmp_path):
    stage = load_stage()
    py, ff = tmp_path / "py", tmp_path / "ff"
    (py / "Lib" / "test").mkdir(parents=True)
    (py / "Lib" / "test" / "big.py").write_text("x")
    (py / "Lib" / "site-packages" / "pkg" / "__pycache__").mkdir(parents=True)
    (py / "Lib" / "site-packages" / "pkg" / "__pycache__" / "m.pyc").write_bytes(b"x")
    (py / "Lib" / "site-packages" / "pkg" / "m.py").write_text("x")
    (py / "python.exe").write_bytes(b"MZ")
    (ff / "bin").mkdir(parents=True)
    (ff / "bin" / "ffmpeg.exe").write_bytes(b"MZ")
    (ff / "bin" / "ffprobe.exe").write_bytes(b"MZ")
    exe = tmp_path / "WantedClip.exe"
    exe.write_bytes(b"MZ")
    out = tmp_path / "stage"
    assert stage.main(["--out", str(out), "--python", str(py), "--ffmpeg", str(ff), "--launcher", str(exe), "--version", "9.9.9"]) == 0
    for needed in ("WantedClip.exe", "python/python.exe", "ffmpeg/bin/ffmpeg.exe", "ffmpeg/bin/ffprobe.exe", "wantedclip/__init__.py", "Start WantedClip.bat",
                   "Licence.bat", "stop_wantedclip.ps1", "requirements.txt", "VERSION.txt", "find_python.bat"):
        assert (out / needed).exists(), needed
    assert (out / "VERSION.txt").read_text().strip() == "9.9.9"
    assert 'python\\python.exe' in (out / "find_python.bat").read_text() and "py -3" not in (out / "find_python.bat").read_text()      # the installed app carries its own Python
    assert not (out / "Update WantedClip.bat").exists()                                                  # an installed copy is updated by installing the new version
    for gone in ("tests", "colab", "deploy", "installer", ".github", ".claude"):
        assert not (out / gone).exists(), gone
    assert not list(out.rglob("__pycache__")) and not list(out.rglob("*.pyc")) and not (out / "python" / "Lib" / "test").exists()      # nothing the app never uses
    assert (out / "python" / "Lib" / "site-packages" / "pkg" / "m.py").is_file()                         # but the packages stay
    assert not list(out.rglob("*.exe.config")) and not (out / "wantedclip" / "gui" / "__pycache__").exists()


def test_the_installer_script_installs_for_the_user_with_an_icon_a_startup_choice_and_a_clean_uninstall():
    iss = (ROOT / "installer" / "WantedClip.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in iss and "DefaultDirName={localappdata}\\Programs\\WantedClip" in iss                 # no administrator needed
    assert 'Name: "desktopicon"' in iss and 'Name: "startup"' in iss and 'ValueData: """{app}\\WantedClip.exe"" startup"' in iss
    assert "stop_wantedclip.ps1" in iss and "ssInstall" in iss and "InitializeUninstall" in iss                              # a running copy is stopped first
    assert 'Type: filesandordirs; Name: "{app}"' in iss and "OutputBaseFilename=WantedClip-Setup" in iss
    assert (ROOT / "installer" / "icon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"                                         # a real .ico


def test_the_launcher_runs_the_start_script_out_of_sight_and_keeps_a_log():
    cs = (ROOT / "installer" / "launcher.cs").read_text(encoding="utf-8")
    assert "CreateNoWindow = true" in cs and "Start WantedClip.bat" in cs and "launcher.log" in cs and '"startup"' in cs
    assert "<nul" in cs                                                                                                      # the "press a key" at the end of the script must not wait for anyone
    assert "RunningUrl()" in cs and "/ping" in cs and '"wantedclip"' in cs                                                  # an app that is already running: its page opens at once, from here
    assert "Starting(proc, log)" in cs and "Starting WantedClip..." in cs                                                    # else a small window while it starts, so the click is never "nothing"
    assert 'MessageBox.Show("WantedClip did not open.' in cs and "tail" in cs                                                # and if it does not answer, say so with the log
    assert "WANTEDCLIP_NO_BROWSER" in cs and "quiet ? 0 : Starting" in cs                                                    # not at sign-in, not in the build's own checks


def test_the_build_checks_the_installed_app_and_the_uninstall_on_a_clean_windows_machine():
    import yaml
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8"))
    steps = " ".join(s.get("name", "") for s in wf["jobs"]["build"]["steps"])
    for part in ("Python", "ffmpeg", "launcher", "installer", "Install it, start it, uninstall it", "Check the staged app runs", "closes an older one that is still running"):
        assert part in steps, part
    text = (ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8")
    assert "runs-on: windows-latest" in text and "WantedClip-Setup.exe" in text and "8795" in text and "unins000.exe" in text


def test_the_file_picker_uses_the_windows_dialog_first_and_does_not_need_tkinter(api, monkeypatch):
    import sys
    from wantedclip.gui import server as srv
    monkeypatch.setattr(srv.os, "name", "nt")
    cmds = srv.browse_commands()
    monkeypatch.undo()
    assert cmds[0][0] == "powershell.exe" and "-STA" in cmds[0] and cmds[-1][0] == sys.executable                  # PowerShell's dialog first, tkinter after
    script = cmds[0][-1]
    assert "OpenFileDialog" in script and "*.mp4;*.mov;*.mkv" in script and "'Choose a video'" in script
    # the first program that fails gives way to the next; what the first one that works prints is the path
    monkeypatch.setattr(srv, "browse_commands", lambda kind="video": [[sys.executable, "-c", "import sys; sys.exit(3)"], [sys.executable, "-c", "print('C:/Videos/my clip.mp4')"]])
    code, body, _ = api.call("POST", "/api/browse", {})
    assert code == 200 and body == {"path": "C:/Videos/my clip.mp4"}
    monkeypatch.setattr(srv, "browse_commands", lambda kind="video": [[sys.executable, "-c", "import sys; sys.exit(3)"]])
    assert api.call("POST", "/api/browse", {})[0] == 501                                                          # nothing could open: it says to drag the video in


def test_the_stop_script_never_stops_the_installer_or_the_uninstaller_that_runs_it():
    ps = (ROOT / "stop_wantedclip.ps1").read_bytes().decode("ascii")                        # plain ASCII: Windows PowerShell 5 reads it without a BOM
    assert "unins" in ps and "-Setup" in ps and r"\\is-[A-Za-z0-9]+\.tmp\\" in ps and "return $false" in ps
    assert ps.index("unins") < ps.index("$ex.StartsWith")                                    # the exclusion comes before anything is chosen to be stopped


def test_the_app_leaves_the_browser_to_the_launcher_when_it_is_told_to(monkeypatch, tmp_path):
    from wantedclip.gui import server as srv
    opened = []
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("WANTEDCLIP_NO_BROWSER", raising=False)
    monkeypatch.setattr(srv.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(srv, "_already_running", lambda port: True)
    srv.main(["--port", "8795"])                                      # run from a start script: the app opens its page itself
    assert opened == ["http://127.0.0.1:8795/"]
    opened.clear()
    monkeypatch.setenv("WANTEDCLIP_NO_BROWSER", "1")                  # run by WantedClip.exe: that opens the page
    srv.main(["--port", "8795"])
    assert opened == []


def test_a_newer_copy_closes_an_older_one_that_is_still_running(monkeypatch):
    from wantedclip import __version__
    from wantedclip.gui import server as srv
    said, stopped = [], []
    monkeypatch.setattr(srv, "_stop_running", lambda port: stopped.append(port) or True)
    monkeypatch.setattr(srv.time, "sleep", lambda s: None)
    monkeypatch.setattr(srv, "_running_version", lambda port: "0.1.0")
    assert srv._take_over(8795, said.append) is True and stopped == [8795] and "0.1.0" in said[0] and __version__ in said[0]    # older: closed
    stopped.clear()
    for same_or_newer in (__version__, "99.0.0"):
        monkeypatch.setattr(srv, "_running_version", lambda port, v=same_or_newer: v)
        assert srv._take_over(8795, said.append) is False and stopped == []                                                  # same or newer: left alone
    monkeypatch.setattr(srv, "_running_version", lambda port: "0")                                                           # too old to say what it is
    assert srv._take_over(8795, said.append) is True
    monkeypatch.setattr(srv, "_running_version", lambda port: None)                                                          # nothing answers
    assert srv._take_over(8795, said.append) is False
    monkeypatch.setattr(srv, "_running_version", lambda port: "0.1.0")
    monkeypatch.setattr(srv, "_stop_running", lambda port: False)                                                            # it would not close
    assert srv._take_over(8795, said.append) is False and "Close its window" in said[-1]


def test_the_version_of_the_running_copy_is_read_from_its_page(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from wantedclip.gui import server as srv

    class Page(BaseHTTPRequestHandler):
        body = b'<body data-token="abc" data-version="0.2.0">'

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.body)

        def log_message(self, *a):
            pass
    httpd = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    assert srv._running_version(port) == "0.2.0"
    Page.body = b"<html>an old page that says nothing about its version</html>"
    assert srv._running_version(port) == "0"                                                                                 # older than versions that say
    httpd.shutdown()
    assert srv._running_version(port) is None                                                                                # nothing there


def test_starting_when_an_older_copy_runs_replaces_it_instead_of_opening_it(monkeypatch, tmp_path):
    from wantedclip.gui import server as srv
    opened = []
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("WANTEDCLIP_NO_BROWSER", raising=False)
    monkeypatch.setattr(srv.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(srv, "_already_running", lambda port: True)
    monkeypatch.setattr(srv, "_take_over", lambda port, log=print: True)                     # the old one was closed

    class Started(Exception):
        pass

    def fake_server(*a, **k):
        raise Started()
    monkeypatch.setattr(srv, "make_server", fake_server)
    try:
        srv.main(["--port", "8795"])
    except (Started, SystemExit):
        pass
    assert opened == []                                                                      # it went on to start its own server, it did not open the old one
