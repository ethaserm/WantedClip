"""Keep watching while the laptop is closed or idle: keep-awake, the lid setting, and starting with Windows."""
import time
import types
from pathlib import Path

import pytest

from wantedclip import keepawake, power

ROOT = Path(__file__).resolve().parent.parent
QUERY = """
  GUID Alias: LIDACTION
    Minimum Possible Setting: 0x00000000
    Maximum Possible Setting: 0x00000003
    Possible Settings increment: 0x00000001
    Current AC Power Setting Index: 0x00000001
    Current DC Power Setting Index: 0x00000000
"""


def test_the_computer_is_kept_awake_only_while_something_is_watched():
    calls, state = [], {"on": False}
    k = keepawake.KeepAwake(lambda: state["on"], interval=0.02, set_state=calls.append, platform="win32")
    k.start()
    time.sleep(0.1)
    assert calls and all(c == keepawake.ES_CONTINUOUS for c in calls) and not k.keeping
    state["on"] = True
    time.sleep(0.1)
    assert calls[-1] == keepawake.ES_CONTINUOUS | keepawake.ES_SYSTEM_REQUIRED and k.keeping
    state["on"] = False
    time.sleep(0.1)
    assert calls[-1] == keepawake.ES_CONTINUOUS and not k.keeping
    k.stop()
    assert calls[-1] == keepawake.ES_CONTINUOUS                                         # Windows is left as it was found


def test_it_does_nothing_off_windows_and_survives_errors():
    assert keepawake.KeepAwake(lambda: True, platform="linux").supported is False
    k = keepawake.KeepAwake(lambda: 1 / 0, interval=0.02, set_state=lambda f: 1 / 0, platform="win32")
    k.start()
    time.sleep(0.08)
    assert not k.keeping
    k.stop()


def run_with(stdout="", code=0, log=None):
    def run(cmd, **kw):
        if log is not None:
            log.append(cmd)
        return types.SimpleNamespace(returncode=code, stdout=stdout, stderr="Access denied" if code else "")
    return run


def test_the_lid_setting_is_read_from_the_numbers_whatever_the_language():
    s = power.lid_state(run_with(QUERY), "win32")
    assert (s["ac"], s["dc"], s["ac_name"], s["dc_name"]) == (1, 0, "Sleep", "Do nothing")
    german = QUERY.replace("Current AC Power Setting Index", "Aktueller Wechselstromeinstellungsindex").replace("Current DC Power Setting Index", "Aktueller Gleichstromeinstellungsindex")
    assert power.lid_state(run_with(german), "win32")["ac"] == 1
    assert power.lid_state(run_with(QUERY), "linux") is None and power.lid_state(run_with("nothing here"), "win32") is None
    assert power.lid_state(run_with(QUERY, code=1), "win32") is None


def test_changing_what_the_lid_does_sends_the_right_commands_and_explains_a_refusal():
    log = []
    s = power.set_lid(power.DO_NOTHING, run_with(QUERY, log=log), "win32")
    verbs = [c[1] for c in log]
    assert verbs == ["/setacvalueindex", "/setdcvalueindex", "/setactive", "/query"] and log[0][-1] == "0" and power.LIDACTION in log[0] and s["ac"] == 1
    with pytest.raises(RuntimeError) as e:
        power.set_lid(power.SLEEP, run_with("", code=1), "win32")
    assert "refused" in str(e.value) and "Access denied" in str(e.value)
    with pytest.raises(RuntimeError):
        power.set_lid(power.SLEEP, run_with(QUERY), "linux")
    with pytest.raises(ValueError):
        power.set_lid(7, run_with(QUERY), "win32")


def test_the_launchers_start_the_app_by_itself_and_undo_it():
    start = (ROOT / "Start WantedClip.bat").read_bytes().decode()
    assert 'if /i "%~1"=="startup" set "FOC_ARGS=--no-browser"' in start and "wantedclip.gui %FOC_ARGS%" in start and 'if /i "%~1"=="startup" exit /b' in start
    on, off = (ROOT / "Start With Windows.bat").read_bytes().decode(), (ROOT / "Stop Starting With Windows.bat").read_bytes().decode()
    ps = (ROOT / "startup_shortcut.ps1").read_bytes().decode()
    assert "startup_shortcut.ps1" in on and "-Remove" in off and "\r\n" in on and "\r\n" in off and "\r\n" in ps
    assert "'startup'" in ps and "WindowStyle = 7" in ps and "Startup" in ps and "WantedClip.lnk" in ps


def test_the_page_can_read_and_change_the_lid_setting(tmp_path, monkeypatch):
    import json, threading, urllib.error, urllib.request
    from wantedclip.gui import server as srv
    from wantedclip.gui.store import Store
    state = {"ac": 1, "dc": 1}
    monkeypatch.setattr(power, "supported", lambda platform=None: True)
    monkeypatch.setattr(power, "lid_state", lambda *a, **k: {**state, "ac_name": "x", "dc_name": "x"})

    def fake_set(action, *a, **k):
        state["ac"] = state["dc"] = action
        return power.lid_state()
    monkeypatch.setattr(power, "set_lid", fake_set)
    app = srv.App(Store(tmp_path / "home"))
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers={"X-Token": app.token, "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        code, st = call("GET", "/api/power")
        assert code == 200 and st["supported"] and st["lid_sleeps"] is True and st["needs_awake"] is False
        assert call("POST", "/api/power/lid", {"mode": "keep"})[1]["lid_sleeps"] is False
        assert call("POST", "/api/power/lid", {"mode": "normal"})[1]["lid_sleeps"] is True
        assert call("POST", "/api/power/lid", {"mode": "x"})[0] == 400
        app.radar.save({"on": False})
        assert app._needs_awake() is False
    finally:
        server.shutdown()


# ---------------------------------------------------------------- helpers end with the app

def test_the_app_is_put_in_a_job_that_ends_its_helpers_with_it():
    from wantedclip import winjob
    calls = []

    class Fn:
        def __init__(self, name, result):
            self.name, self.result = name, result

        def __call__(self, *a):
            calls.append((self.name, a))
            return self.result

    k = types.SimpleNamespace(CreateJobObjectW=Fn("create", 77), SetInformationJobObject=Fn("set", 1), AssignProcessToJobObject=Fn("assign", 1), GetCurrentProcess=Fn("me", 4242))
    assert winjob.kill_children_on_exit(k, "win32") is True
    names = [c[0] for c in calls]
    assert names == ["create", "set", "me", "assign"] and calls[1][1][0] == 77 and calls[1][1][1] == winjob.JobObjectExtendedLimitInformation == 9
    assert calls[3][1] == (77, 4242)
    assert winjob.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE == 0x2000
    assert winjob.kill_children_on_exit(k, "linux") is False                                  # only Windows has jobs
    k2 = types.SimpleNamespace(CreateJobObjectW=Fn("c", 0), SetInformationJobObject=Fn("s", 1), AssignProcessToJobObject=Fn("a", 1), GetCurrentProcess=Fn("m", 1))
    assert winjob.kill_children_on_exit(k2, "win32") is False                                 # Windows said no: the app just runs as before
    assert winjob.kill_children_on_exit(object(), "win32") is False                           # nothing breaks if the call is not there


def test_the_stop_launcher_closes_the_app_and_its_helpers_only():
    bat = (ROOT / "Stop WantedClip.bat").read_bytes().decode()
    ps = (ROOT / "stop_wantedclip.ps1").read_bytes().decode()
    assert "stop_wantedclip.ps1" in bat and "\r\n" in bat and "\r\n" in ps
    old_name = "wantedclip|free" + "opusclip"                                                  # the old name is still stopped if an old copy is running
    assert "Start WantedClip" in ps and old_name in ps and "ffmpeg" in ps and "$AppDir" in ps
    assert ps.index("Start WantedClip") < ps.index(old_name)                # the window that restarts the app is closed first
    assert "cmd|powershell|pwsh|conhost|explorer" in ps                                       # never its own window, the terminal host or Explorer


def test_one_click_setup_makes_a_pc_watch_streams_all_the_time():
    bat = (ROOT / "Make This PC A Server.bat").read_bytes().decode()
    ps = (ROOT / "make_pc_server.ps1").read_bytes().decode()
    assert "\r\n" in bat and "make_pc_server.ps1" in bat and "startup_shortcut.ps1" in bat                           # also starts the app when you sign in
    assert bat.index("startup_shortcut.ps1") < bat.index("make_pc_server.ps1")                                         # that part runs as you, before the part that asks for admin
    assert "RunAs" in ps and "IsInRole" in ps                                                                          # it asks Windows for permission, it does not just fail
    for needed in ("standby-timeout-ac 0", "standby-timeout-dc 0", "hibernate-timeout-ac 0", "SUB_BUTTONS LIDACTION 0", "setactive SCHEME_CURRENT",
                   "-LocalPort 8795", "-Profile Private", "ActiveHoursStart", "ActiveHoursEnd", "netplwiz", "Tailscale"):
        assert needed in ps, needed
    assert "Public" not in ps and "-Profile Any" not in ps and "-Profile Domain" not in ps                           # the firewall is opened for home networks only
    assert ps.count("powercfg") >= 8 and all(ord(ch) < 128 for ch in ps + bat)
