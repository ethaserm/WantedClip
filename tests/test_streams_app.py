"""Stream watches inside the app: wait for a channel to go live, record, watch chat, add clips to a project."""
import json
import subprocess
import sys
import threading
import types
import time

import pytest

from wantedclip import streamclip as sc
from wantedclip.gui import streams as st
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)
from test_streamclip import fake_stream_chat, needs_ffmpeg


class FakeProc:
    def __init__(self, stop):
        self.stop, self.stderr, self.ended = stop, None, False

    def poll(self):
        return 0 if (self.stop.is_set() or self.ended) else None

    def terminate(self):
        self.ended = True


def wire(app, recording, chat, t0=1000.0, live_after=0, latency=15.0):
    """Swap the network parts of the app's stream watcher for fakes that replay a recording and a chat log."""
    sw = app.streams
    sim = {"t": t0, "checks": 0}
    sw.clock = lambda: sim["t"]
    sw.sleep = lambda s: time.sleep(0.003)
    sw.step_every, sw.poll_live_every, sw.recheck_ended, sw.stall_seconds = 0.02, 0.01, 0, 1e9

    def is_live(url):
        sim["checks"] += 1
        return sim["checks"] > live_after
    sw.is_live = is_live

    def start_recorder(url, work, quality, log):
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        return FakeProc(threading.Event())
    sw.start_recorder = start_recorder
    sw.find_recording = lambda work: str(work / "stream.mp4") if (work / "stream.mp4").exists() else None
    sw.rec_duration = lambda video: min(240.0, max(0.0, sim["t"] - t0 - latency))

    def chat_source(url, watcher, stop, log):
        for t, text in chat:
            if stop.is_set():
                return
            sim["t"] = t0 + t
            watcher.add(t0 + t, text, "viewer")
            time.sleep(0.0004)
        sim["t"] = t0 + 245
        time.sleep(0.15)
        stop.set()                                              # the stream ended
    sw.chat_source = chat_source
    return sim


def wait_for(fn, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("timed out waiting")


def test_the_channel_name_and_the_sensitivity_slider():
    assert st.channel_name("https://www.twitch.tv/some_streamer") == "some_streamer"
    assert st.channel_name("https://www.youtube.com/@MyChannel/live") == "@MyChannel"
    assert st.channel_name("https://example.com/x") == "example.com"
    assert st.min_score_for(50) == 6.5 and st.min_score_for(95) == 2.5 and st.min_score_for(75) < st.min_score_for(60)
    assert st.min_score_for(0) == 6.5 and st.min_score_for(500) == 2.5


@pytest.fixture(autouse=True)
def no_auto_export_unless_asked(request):
    """Most of these tests are about finding moments, not rendering them: watches start with auto-export off (the default in the app is on)."""
    if "api" in request.fixturenames:
        request.getfixturevalue("api").app.streams.default_auto_export = False


@pytest.fixture
def recording(tmp_path):
    f = tmp_path / "rec.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=240",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=240", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


@needs_ffmpeg
def test_a_watch_waits_for_the_stream_records_it_and_adds_clips_to_a_project(api, recording):
    chat = fake_stream_chat(hours=240 / 3600, base_rate=0.8, events=((100, 10, 15), (190, 8, 15)), seed=5)
    wire(api.app, recording, chat, live_after=3)
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.twitch.tv/gamer1", "sensitivity": 80, "autoclip": 40, "buildup": 20})
    assert code == 201 and w["name"] == "gamer1" and w["status"] == "waiting"
    done = wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["status"] in ("stopped", "error")), None))
    assert done["status"] == "stopped", done
    assert done["project"] and done["clips"] >= 1
    p = api.app.store.get(done["project"])
    assert p["title"] == "gamer1" and p["status"] == "ready" and p["clips"]
    c = p["clips"][0]
    assert c["scorer"] == "chat" and c["end"] > c["start"] and "faster than normal" in c["reason"] and c["title"].startswith("gamer1: chat moment")
    assert any(m["state"] == "clipped" and m["rating"] >= 40 for m in done["moments"])
    # the clips are ordinary clips: export one
    code, _, _ = api.call("POST", f"/api/projects/{done['project']}/export", {"indexes": [0]})
    assert code == 200
    p = api.wait(done["project"], lambda q: q["clips"][0].get("render") == "done" and q["status"] == "ready")
    assert p["clips"][0]["file"]


@needs_ffmpeg
def test_flagged_moments_wait_for_you_and_clip_now_works(api, recording):
    chat = fake_stream_chat(hours=240 / 3600, base_rate=0.8, events=((100, 10, 15), (190, 3.5, 15)), seed=9)
    wire(api.app, recording, chat)
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.twitch.tv/gamer2", "sensitivity": 95, "autoclip": 60})
    wid = w["id"]
    done = wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["id"] == wid and x["status"] in ("stopped", "error")), None))
    assert done["status"] == "stopped", done
    flagged = [m for m in done["moments"] if m["state"] == "flagged"]
    assert any(m["state"] == "clipped" for m in done["moments"]) and flagged
    assert api.call("POST", f"/api/streams/{wid}/moments/{flagged[0]['n']}/clip", {})[0] == 200
    after = api.call("GET", "/api/streams")[1]["watches"][0]
    assert all(m["state"] == "clipped" for m in after["moments"] if m["n"] == flagged[0]["n"])
    assert api.call("POST", f"/api/streams/{wid}/moments/999/clip", {})[0] == 400
    assert api.call("DELETE", f"/api/streams/{wid}")[0] == 200 and api.call("GET", "/api/streams")[1]["watches"] == []


def test_the_api_checks_its_input_and_limits_how_many_watches_run_at_once(api, recording):
    assert api.call("POST", "/api/streams", {"url": "not a link"})[0] == 400
    assert api.call("POST", "/api/streams/aaaaaaaaaa/stop", {})[0] == 404
    sw = api.app.streams
    sw.is_live = lambda url: False                                    # never goes live: the watches just wait
    sw.poll_live_every = 0.05
    ids = []
    for i in range(st.MAX_WATCHES):
        code, w, _ = api.call("POST", "/api/streams", {"url": f"https://www.twitch.tv/chan{i}"})
        assert code == 201
        ids.append(w["id"])
    code, body, _ = api.call("POST", "/api/streams", {"url": "https://www.twitch.tv/one_too_many"})
    assert code == 400 and "up to" in body["error"]
    assert api.call("DELETE", f"/api/streams/{ids[0]}")[0] == 400                       # still running: stop it first
    for wid in ids:
        assert api.call("POST", f"/api/streams/{wid}/stop", {})[0] == 200
    wait_for(lambda: all(x["status"] == "stopped" for x in api.call("GET", "/api/streams")[1]["watches"]))
    assert api.call("GET", "/api/status")[1]["streams"] is True


def test_a_failed_recording_is_reported_not_crashed(api):
    sw = api.app.streams
    sw.is_live = lambda url: True
    sw.sleep = lambda s: None

    class Dead:
        stderr = type("E", (), {"read": lambda self: "ERROR: this stream is private"})()

        def poll(self):
            return 1

        def terminate(self):
            pass
    sw.start_recorder = lambda url, work, quality, log: Dead()
    sw.find_recording = lambda work: None
    sw.error_wait, sw.retry_cap = 0.05, 0.1
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.twitch.tv/gone"})
    done = wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["status"] == "retrying"), None))
    assert "private" in done["message"] and "Trying again" in done["message"]                     # it does not give up: it says why and tries again
    time.sleep(0.4)
    assert next(x for x in api.call("GET", "/api/streams")[1]["watches"] if x["id"] == w["id"])["status"] == "retrying"
    assert api.call("POST", f"/api/streams/{w['id']}/stop", {})[0] == 200                         # only YOU stop it
    wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["id"] == w["id"] and x["status"] == "stopped"), None))


def test_the_chat_helper_can_be_installed_with_one_click(api, monkeypatch):
    from wantedclip.gui import server as srv
    status = api.call("GET", "/api/status")[1]
    assert isinstance(status["chat_helper"], bool)
    calls = []

    class Done:
        returncode, stdout, stderr = 0, "ok", ""
    monkeypatch.setattr(srv.subprocess, "run", lambda cmd, **k: calls.append(cmd) or Done())
    assert api.call("POST", "/api/streams/install-helper", {})[0] == 200
    assert calls and calls[0][-3:] == ["pip", "install", "chat-downloader"]

    class Failed:
        returncode, stdout, stderr = 1, "", "ERROR: no network"
    monkeypatch.setattr(srv.subprocess, "run", lambda cmd, **k: Failed())
    code, body, _ = api.call("POST", "/api/streams/install-helper", {})
    assert code == 500 and "no network" in body["error"]


def test_a_watch_on_a_video_link_is_named_after_the_stream_and_open_errors_are_explained(api, recording):
    sw = api.app.streams
    sw.is_live = lambda url: "Late night GTA stream"
    sw.sleep = lambda s: time.sleep(0.003)

    class Rec(FakeProc):
        title = "Late night GTA stream"
    started = {}

    def good(url, work, quality, log):
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        started["proc"] = Rec(threading.Event())
        return started["proc"]
    sw.start_recorder = good
    sw.find_recording = lambda work: str(work / "stream.mp4")
    sw.rec_duration = lambda video: 100.0
    sw.chat_source = lambda url, watcher, stop, log: None                  # no chat: the watch just runs until stopped
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc123"})
    assert code == 201 and w["name"] == "youtube.com"
    named = wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["status"] == "recording"), None))
    assert named["name"] == "Late night GTA stream"
    api.call("POST", f"/api/streams/{named['id']}/stop", {})
    wait_for(lambda: all(x["status"] == "stopped" for x in api.call("GET", "/api/streams")[1]["watches"]))
    # a stream yt-dlp cannot open: a plain-words error instead of a crash
    api.call("DELETE", f"/api/streams/{named['id']}")

    def bad(url, work, quality, log):
        raise RuntimeError("ERROR: [youtube] abc: Requested format is not available")
    sw.start_recorder = bad
    sw.error_wait, sw.retry_cap = 0.05, 0.1
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=zzz"})
    err = wait_for(lambda: next((x for x in api.call("GET", "/api/streams")[1]["watches"] if x["status"] == "retrying"), None))
    assert "Could not record the stream" in err["message"] and "Requested format is not available" in err["message"]     # the real yt-dlp words are shown too
    assert any("What yt-dlp said: [youtube] abc: Requested format is not available" in line for line in err["log"])
    api.call("POST", f"/api/streams/{err['id']}/stop", {})


def fast_watch(api, recording, live=lambda url: True):
    """A watch whose recording is a short file that never ends by itself; returns the recorder fakes it started."""
    sw = api.app.streams
    sw.is_live = live
    sw.sleep = lambda s: time.sleep(0.003)
    sw.step_every, sw.poll_live_every, sw.retry_wait, sw.chat_retry, sw.recheck_ended, sw.stall_seconds = 0.02, 0.01, 0.02, (0.01, 0.02), 0, 1e9
    sw.rec_duration = lambda video: 100.0
    procs = []

    def start(url, work, quality, log):
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        procs.append(FakeProc(threading.Event()))
        return procs[-1]
    sw.start_recorder = start
    sw.find_recording = lambda work: str(work / "stream.mp4") if (work / "stream.mp4").exists() else None
    return sw, procs


def watches(api):
    return api.call("GET", "/api/streams")[1]["watches"]


@needs_ffmpeg
def test_a_chat_that_cannot_connect_does_not_stop_the_recording_and_the_card_says_why(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    attempts = []

    def broken(url, add, stop, log=None, on_open=None, **kw):
        attempts.append(1)
        raise sc.ChatUnavailable("Could not open the chat: ChatDisabled: this stream has chat turned off")
    monkeypatch.setattr(sc, "read_chat", broken)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["chat"]["state"] == "failed"), None))
    assert w["status"] == "recording"                                        # the recording carries on
    assert "chat turned off" in w["chat"]["text"] and len(attempts) >= 4     # and it kept trying
    assert any("Chat:" in line for line in w["log"])
    assert procs[0].poll() is None
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    assert wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))["message"] == "Stopped."


@needs_ffmpeg
def test_a_missing_chat_helper_is_reported_and_the_recording_carries_on(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)

    def missing(url, add, stop, log=None, on_open=None, **kw):
        raise sc.ChatUnavailable("Live chat needs a one-time install of the chat helper (pip install chat-downloader).", permanent=True)
    monkeypatch.setattr(sc, "read_chat", missing)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["chat"]["state"] == "missing"), None))
    assert w["status"] == "recording" and "chat-downloader" in w["chat"]["text"]
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_a_chat_that_drops_reconnects_and_counts_the_messages(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    runs = []

    def flaky(url, add, stop, log=None, on_open=None, **kw):
        runs.append(1)
        if len(runs) == 1:
            raise RuntimeError("connection reset")
        on_open()
        for i in range(5):
            add(time.time(), f"message {i}", "viewer")
        stop.wait(5)
        return 5
    monkeypatch.setattr(sc, "read_chat", flaky)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["chat"]["state"] == "connected" and x["chat"]["count"] == 5), None))
    assert w["status"] == "recording" and len(runs) == 2
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_a_recording_that_drops_while_the_stream_is_live_is_reconnected_as_a_new_part(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: (add(time.time(), "hello", "viewer"), stop.wait(30))[1] or 0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    wait_for(lambda: procs)
    wait_for(lambda: watches(api)[0]["status"] == "recording")
    sw.rec_duration = lambda video: 200.0
    assert api.call("POST", f"/api/streams/{watches(api)[0]['id']}/clip-now", {})[0] == 200          # the first clip makes the first project
    procs[0].ended = True                                                    # ffmpeg dies; the stream is still live
    wait_for(lambda: len(procs) == 2 and watches(api)[0]["status"] == "recording" and watches(api)[0]["parts"][0]["name"] == watches(api)[0]["name"])
    assert len(watches(api)[0]["parts"]) == 1                                # the second part has no clip yet, so no project yet
    assert api.call("POST", f"/api/streams/{watches(api)[0]['id']}/clip-now", {})[0] == 200
    w = wait_for(lambda: next((x for x in watches(api) if len(x["parts"]) == 2), None))
    assert len(procs) == 2 and w["parts"][0]["project"] != w["parts"][1]["project"] and w["project"] == w["parts"][1]["project"]
    assert "(part 2)" in w["parts"][1]["name"]
    wait_for(lambda: watches(api)[0]["status"] == "recording")
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    assert wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))


@needs_ffmpeg
def test_a_recording_that_ends_with_the_stream_is_not_restarted(api, recording, monkeypatch):
    live = {"on": True}
    sw, procs = fast_watch(api, recording, live=lambda url: live["on"])
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    wait_for(lambda: watches(api) and watches(api)[0]["status"] == "recording")
    live["on"] = False
    procs[0].ended = True
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))
    assert w["message"] == "The stream ended." and len(procs) == 1
    assert len(w["parts"]) == 0 and w["project"] is None and api.app.store.all() == []           # no clip, so no empty project


@needs_ffmpeg
def test_a_recording_that_keeps_dropping_is_never_given_up_on(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)

    def start(url, work, quality, log):
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        p = FakeProc(threading.Event())
        p.ended = True                                                       # every recording dies at once
        procs.append(p)
        return p
    sw.start_recorder = start
    sw.retry_wait, sw.retry_cap = 0.02, 0.05
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "retrying"), None))              # past the first few drops the card turns red ...
    assert "Reconnecting" in w["message"]
    wait_for(lambda: len(procs) > st.MAX_RETRIES + 4)                                                      # ... and it keeps on reconnecting
    assert all(x["status"] != "error" for x in watches(api))
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))


@needs_ffmpeg
def test_a_youtube_watch_reads_chat_through_yt_dlp_end_to_end(api, recording, monkeypatch, tmp_path):
    from test_streamclip import FAKE_YTDLP
    script = tmp_path / "fake_ytdlp.py"
    script.write_text(FAKE_YTDLP)
    monkeypatch.setattr(sc, "ytdlp_chat_command", lambda url, stem, extra=None: [sys.executable, str(script), str(stem), "run"])
    monkeypatch.setattr(sc, "read_chat_helper", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the helper must not be needed")))
    sw, procs = fast_watch(api, recording)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["chat"]["count"] >= 4), None))
    assert w["status"] == "recording" and w["chat"]["state"] in ("connected", "connecting", "retrying")
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    assert wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))


class RewoundProc(FakeProc):
    def __init__(self, stop, preroll, window=0.0):
        super().__init__(stop)
        self.preroll, self.window = preroll, window


def look_back_watch(api, recording, monkeypatch, preroll, window=None, scan=None, lengths=None):
    """A watch whose recorder says it started `preroll` seconds back; `lengths` is what the recording length reads as, one value per look."""
    from test_streamclip import fake_loudness
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    sw, procs = fast_watch(api, recording)
    asked = {}

    def start(url, work, quality, log, lookback=0.0):
        asked["lookback"] = lookback
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        procs.append(RewoundProc(threading.Event(), preroll, preroll if window is None else window))
        return procs[-1]
    sw.start_recorder = start
    seq = iter(lengths or [])
    sw.rec_duration = lambda video: next(seq, preroll + 100.0)
    sw.scan_sound = scan or (lambda video, limit: fake_loudness(int(limit)))
    return sw, procs, asked


@needs_ffmpeg
def test_joining_late_finds_moments_in_the_part_that_was_missed(api, recording, monkeypatch):
    sw, procs, asked = look_back_watch(api, recording, monkeypatch, preroll=1800.0, lengths=[300.0, 900.0, 1700.0, 1801.0])
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 15, "autoclip": 40, "buildup": 20})
    assert code == 201 and w["lookback"] == 15
    done = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    assert asked["lookback"] == 900.0 and done["status"] == "recording"
    vids = [m for m in done["moments"] if m["source"] == "video"]
    assert len(vids) == 3 and all("before you joined" in m["time"] for m in vids) and "Found 3 moments" in done["back"]["text"]
    assert any(m["state"] == "clipped" for m in vids)
    p = api.app.store.get(done["project"])
    c = next(c for c in p["clips"] if c["scorer"] == "chat" and "loud moment" in c["title"])
    assert "Before you joined" in c["reason"] and c["end"] > c["start"] and c["end"] <= 1800.0
    api.call("POST", f"/api/streams/{done['id']}/stop", {})


@needs_ffmpeg
def test_looking_back_is_off_unless_asked_for_and_says_so_when_it_cannot(api, recording, monkeypatch):
    sw, procs, asked = look_back_watch(api, recording, monkeypatch, preroll=0.0, window=0.0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})                    # no look back asked for
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "recording"), None))
    assert asked.get("lookback") == 0.0 and w["back"]["state"] == "off"
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    wait_for(lambda: watches(api)[0]["status"] == "stopped")
    api.call("DELETE", f"/api/streams/{w['id']}")
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 15})   # asked, but the stream cannot be rewound
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "unavailable"), None))
    assert w["status"] == "recording" and "does not let anyone rewind" in w["back"]["text"]
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    wait_for(lambda: watches(api)[0]["status"] == "stopped")
    api.call("DELETE", f"/api/streams/{w['id']}")
    sw2, procs, asked = look_back_watch(api, recording, monkeypatch, preroll=0.0, window=120.0)        # a stream that only just started
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abd", "lookback": 15})
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "none"), None))
    assert "only just started" in w["back"]["text"]
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_a_failed_look_back_never_stops_the_live_watch(api, recording, monkeypatch):
    def boom(video, limit):
        raise RuntimeError("ffmpeg could not read the file")
    sw, procs, asked = look_back_watch(api, recording, monkeypatch, preroll=600.0, scan=boom, lengths=[610.0, 610.0, 610.0])
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 10})
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "failed"), None))
    assert w["status"] == "recording" and "ffmpeg could not read" in w["back"]["text"] and any("Look back failed" in t for t in w["log"])
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_the_look_back_option_is_checked(api, recording, monkeypatch):
    sw, procs, asked = look_back_watch(api, recording, monkeypatch, preroll=0.0, window=0.0)
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 99999})
    assert code == 201 and w["lookback"] == 1000
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    wait_for(lambda: watches(api)[0]["status"] == "stopped")
    api.call("DELETE", f"/api/streams/{w['id']}")
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": "lots"})
    assert code == 201 and w["lookback"] == 0
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_a_watch_that_waits_says_what_the_last_check_found(api, monkeypatch):
    monkeypatch.setattr(sc, "live_state", lambda url, extra=None: ("offline", "", "The channel is not live right now."))
    sw = api.app.streams
    sw.poll_live_every = 0.05
    sw.sleep = lambda s: time.sleep(0.003)
    api.call("POST", "/api/streams", {"url": "https://www.twitch.tv/gamer"})
    w = wait_for(lambda: next((x for x in watches(api) if "Last check" in x["message"]), None))
    assert w["status"] == "waiting" and "not live right now" in w["message"] and any("Checked" in t for t in w["log"])
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_a_link_to_a_stream_that_already_ended_stops_with_a_clear_message(api, monkeypatch):
    monkeypatch.setattr(sc, "live_state", lambda url, extra=None: ("ended", "Over", "That stream has ended (it is a finished video now)."))
    api.app.streams.poll_live_every = 0.05
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))
    assert "already ended" in w["message"] and "channel link" in w["message"]
    # a channel link keeps waiting: it will go live again
    api.call("DELETE", f"/api/streams/{w['id']}")
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/@somechannel/live"})
    w = wait_for(lambda: next((x for x in watches(api) if "Last check" in x["message"]), None))
    assert w["status"] == "waiting"
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_the_card_shows_the_recording_size_and_a_nearly_full_disk_stops_the_watch(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: (add(time.time(), "hello", "viewer"), stop.wait(30))[1] or 0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "recording" and x["size"] > 0), None))
    assert w["size"] == recording.stat().st_size and w["free"] > 0
    sw.rec_duration = lambda video: 200.0
    assert api.call("POST", f"/api/streams/{w['id']}/clip-now", {})[0] == 200
    sw.min_free = 10 ** 18                                                   # pretend the disk is almost full
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "stopped"), None))
    assert "protect your computer" in w["message"] and "kept" in w["message"] and w["project"]


@needs_ffmpeg
def test_a_finished_recording_keeps_only_the_mp4_and_deleting_the_project_removes_it(api, tmp_path):
    store = api.app.store
    work = store.root / "streams" / "abc123" 
    work.mkdir(parents=True)
    ts = work / "stream.ts"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=3", "-c:v", "libx264", "-f", "mpegts", str(ts)], check=True)
    p = store.create(title="x", source=str(ts), url=None, settings={}, export={})
    sw = api.app.streams
    sw._finish_recording({"project": p["id"]})
    after = store.get(p["id"])
    assert after["source"].endswith("stream.mp4") and not ts.exists() and (work / "stream.mp4").exists()
    mine = tmp_path / "my_video.mp4"                                         # a video of the user's own must never be deleted
    mine.write_bytes(b"x")
    q = store.create(title="y", source=str(mine), url=None, settings={}, export={})
    store.delete(q["id"])
    assert mine.exists()
    store.delete(p["id"])
    assert not (work / "stream.mp4").exists() and not work.exists()


class FakePast:
    """Stands in for the yt-dlp download of the whole past: climbs from 0 to done, then the 'merged' file is the test recording."""

    def __init__(self, work, steps=3, die=False):
        self.work, self.steps, self.die, self.n, self.stopped, self.discarded = work, steps, die, 0, False, False
        work.mkdir(parents=True, exist_ok=True)
        (work / "past.f136.mp4").write_bytes(b"v" * 500)
        (work / "past.f140.m4a").write_bytes(b"a" * 100)

    def fraction(self):
        self.n += 1
        return min(1.0, self.n / self.steps)

    def done(self):
        return self.n >= self.steps and not self.die

    def alive(self):
        return not (self.die and self.n >= self.steps) and not self.stopped

    def error(self):
        return "ERROR: [youtube] Sign in to confirm you're not a bot" if self.die else ""

    def files(self):
        return sorted(f for f in self.work.glob("past*") if f.is_file())

    def size(self):
        return sum(f.stat().st_size for f in self.files())

    def stop(self):
        self.stopped = True

    def discard(self):
        self.stopped = self.discarded = True
        for f in self.files():
            f.unlink()


def whole_stream_watch(api, recording, monkeypatch, die=False, hours=1.5):
    from test_streamclip import fake_loudness
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    sw, procs = fast_watch(api, recording)
    made, asked = [], {"procs": procs}

    def start(url, work, quality, log, lookback=0.0):
        asked["lookback"] = lookback
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        procs.append(FakeProc(threading.Event()))
        return procs[-1]
    sw.start_recorder = start
    sw.start_past = lambda url, work, quality: made.append(FakePast(work, die=die)) or made[-1]

    def merge(files, out_dir, log=None):
        out = out_dir / "past.mp4"
        out.write_bytes(recording.read_bytes())
        return out
    sw.merge_past = merge
    trimmed = []

    def trim(path, keep, log=None):
        trimmed.append(keep)
        return path
    sw.trim_past = trim
    sw.trimmed = trimmed
    seconds = int(hours * 3600)
    sw.rec_duration = lambda video: float(seconds) if video.endswith("past.mp4") else 100.0
    sw.scan_sound = lambda video, limit: fake_loudness(seconds, bursts=((600, 6, 16), (3000, 5, 14), (5000, 8, 20)))
    sw.sleep = lambda s: time.sleep(0.01)
    return sw, made, asked


@needs_ffmpeg
def test_the_whole_stream_look_back_downloads_the_past_and_puts_its_moments_in_their_own_project(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch)
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 1000, "autoclip": 40, "buildup": 20})
    assert code == 201 and w["lookback"] == 1000
    done = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    assert asked["lookback"] == 0.0 and done["status"] == "recording"                    # the live recording itself does not rewind
    assert done["back"]["project"] and done["back"]["project"] != done["project"]
    assert "whole 1 h 30 min" in done["back"]["text"] and "found 3 moments" in done["back"]["text"]
    vids = [m for m in done["moments"] if m["source"] == "video"]
    assert len(vids) == 3 and all("before you joined" in m["time"] for m in vids)
    past = api.app.store.get(done["back"]["project"])
    assert past["title"].endswith("(before you joined)") and past["source"].endswith("past.mp4") and past["clips"]
    assert any("loud moment" in c["title"] for c in past["clips"]) and done["project"] is None            # the live recording has no clip, so no project
    assert made[0].stopped and [f.name for f in made[0].files()] == ["past.mp4"]            # the raw halves were cleaned up
    api.call("POST", f"/api/streams/{done['id']}/stop", {})


@needs_ffmpeg
def test_a_flagged_moment_from_the_past_is_clipped_into_the_past_project(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 1000, "autoclip": 100, "buildup": 20})   # nothing clips by itself
    done = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    flagged = [m for m in done["moments"] if m["state"] == "flagged"]
    assert flagged and not api.app.store.get(done["back"]["project"])["clips"]
    assert api.call("POST", f"/api/streams/{done['id']}/moments/{flagged[0]['n']}/clip", {})[0] == 200
    assert len(api.app.store.get(done["back"]["project"])["clips"]) == 1 and done["project"] is None
    api.call("POST", f"/api/streams/{done['id']}/stop", {})


@needs_ffmpeg
def test_a_failed_whole_stream_download_says_why_and_leaves_the_live_watch_running(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch, die=True)
    sw_procs = asked["procs"]
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 1000})
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "failed"), None))
    assert "not a bot" in w["back"]["text"] and "rewind" in w["back"]["text"] and made[0].discarded and made[0].files() == []
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "recording" and len(sw_procs) == 2), None))      # the recording starts again, now with the quick rewind
    assert asked["lookback"] == 1000 * 60.0 and w["back"]["state"] == "failed"                                   # it asks for as far back as you chose; the playlist gives what YouTube still keeps
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


@needs_ffmpeg
def test_stopping_the_watch_in_the_middle_of_the_big_download_throws_the_half_download_away(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch)
    sw.start_past = lambda url, work, quality: made.append(FakePast(work, steps=10 ** 9)) or made[-1]        # never finishes
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 1000})
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "rewinding" and "GB so far" in x["back"]["text"]), None))
    api.call("POST", f"/api/streams/{w['id']}/stop", {})
    wait_for(lambda: watches(api)[0]["status"] == "stopped")
    wait_for(lambda: made[0].discarded)
    assert made[0].files() == []


@needs_ffmpeg
def test_a_short_rewind_says_when_the_stream_only_allows_a_few_minutes(api, recording, monkeypatch):
    from test_streamclip import fake_loudness
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    sw, procs = fast_watch(api, recording)

    def start(url, work, quality, log, lookback=0.0):
        work.mkdir(parents=True, exist_ok=True)
        (work / "stream.mp4").write_bytes(recording.read_bytes())
        procs.append(RewoundProc(threading.Event(), 400.0, 400.0))                   # asked for 15 minutes, the stream allows 7
        return procs[-1]
    sw.start_recorder = start
    sw.rec_duration = lambda video: 1000.0
    sw.scan_sound = lambda video, limit: fake_loudness(int(limit))
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 15})
    w = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    assert "only lets this stream be rewound about 7 min" in w["back"]["text"] and "longer option" in w["back"]["text"]
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def probe_streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,codec_type,width,height", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


@pytest.fixture
def ts_recording(tmp_path):
    """What a live recording looks like while the stream is still on: an MPEG-TS file, which a browser cannot play."""
    f = tmp_path / "stream.ts"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=40", "-f", "lavfi", "-i", "sine=frequency=300:duration=40",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "mpegts", str(f)], check=True)
    return f


@needs_ffmpeg
def test_a_clip_of_a_stream_recording_can_be_previewed_in_a_browser(api, ts_recording):
    p = api.app.store.create(title="x", source=str(ts_recording), url=None, settings={}, export={})
    pid = p["id"]
    api.app.store.update(pid, lambda q: q.update(status="ready", duration=40.0, clips=[{"start": 5.0, "end": 20.0, "score": 50.0, "title": "t", "hook": "", "reason": "",
                                                                                      "scores": {}, "scorer": "chat", "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": 1}]))
    code, data, hdr = api.call("GET", f"/media/{pid}/clip-preview/0?t={api.token}", raw=True)
    assert code == 200 and hdr["Content-Type"] == "video/mp4" and len(data) > 1000
    f = next((api.app.store.dir(pid) / "previews").glob("*.mp4"))
    kinds = probe_streams(f)
    assert kinds["video"]["codec_name"] == "h264" and kinds["audio"]["codec_name"] == "aac" and kinds["video"]["height"] <= 480
    from wantedclip.media import probe
    assert abs(float(probe(str(f)).duration) - 15.0) < 1.0                        # just the clip, not the whole recording
    stamp = f.stat().st_mtime_ns
    assert api.call("GET", f"/media/{pid}/clip-preview/0?t={api.token}", headers={"Range": "bytes=0-99"}, raw=True)[0] == 206
    assert f.stat().st_mtime_ns == stamp                                          # made once, then reused
    assert api.call("GET", f"/media/{pid}/clip-preview/7?t={api.token}")[0] == 404
    ts_recording.unlink()
    api.app.store.update(pid, lambda q: q["clips"][0].update(end=22.0))           # a new cut would need the original again
    assert api.call("GET", f"/media/{pid}/clip-preview/0?t={api.token}")[0] == 404


@needs_ffmpeg
def test_a_clip_exported_from_a_stream_recording_is_a_clean_vertical_video(api, ts_recording):
    from wantedclip.gui.server import clean_options, export_from
    s = clean_options({"reframe": "action", "length": "short"}, api.app.store.settings())          # what a stream watch gives its project
    p = api.app.store.create(title="x", source=str(ts_recording), url=None, settings=s, export=export_from(s))
    pid = p["id"]
    (api.app.store.dir(pid) / "transcript.json").write_text(json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
    api.app.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, duration=40.0, clips=[
        {"start": 5.0, "end": 25.0, "score": 60.0, "title": "chat moment", "hook": "", "reason": "", "scores": {"chat": 60}, "scorer": "chat",
         "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": 1}]))
    assert api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})[0] == 200
    p = api.wait(pid, lambda q: q["clips"][0].get("render") in ("done", "error") and q["status"] == "ready", timeout=120)
    assert p["clips"][0]["render"] == "done", p["clips"][0].get("error")
    out = api.app.store.dir(pid) / p["clips"][0]["file"]
    kinds = probe_streams(out)
    assert kinds["video"]["codec_name"] == "h264" and kinds["audio"]["codec_name"] == "aac"
    assert kinds["video"]["height"] > kinds["video"]["width"]                          # vertical
    from wantedclip.media import probe
    assert abs(float(probe(str(out)).duration) - 20.0) < 1.5


@needs_ffmpeg
def test_clips_are_exported_by_themselves_and_the_button_exports_the_rest(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: (add(time.time(), "hello", "viewer"), stop.wait(30))[1] or 0)
    sw.default_auto_export = True                                              # what the app does for a new watch
    code, w, _ = api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    assert code == 201 and w["auto_export"] is True
    wait_for(lambda: next((x for x in watches(api) if x["status"] == "recording"), None))
    wid = watches(api)[0]["id"]
    sw.rec_duration = lambda video: 200.0
    assert api.call("POST", f"/api/streams/{wid}/clip-now", {})[0] == 200
    pid = watches(api)[0]["project"]
    p = api.wait(pid, lambda q: q["clips"] and q["clips"][0].get("render") == "done" and q["status"] == "ready", timeout=120)
    assert p["clips"][0]["file"] and p["clips"][0]["scorer"] == "chat"             # nobody pressed Export: it is a finished clip
    # switch it off: the next clip waits for you, and the card button exports what is waiting
    assert api.call("POST", f"/api/streams/{wid}/auto-export", {"on": False})[1] == {"auto_export": False, "queued": 0}
    assert api.call("POST", f"/api/streams/{wid}/clip-now", {})[0] == 200
    p = api.app.store.get(pid)
    assert len(p["clips"]) == 2 and p["clips"][1]["render"] == "none"
    code, body, _ = api.call("POST", f"/api/streams/{wid}/export-all", {})
    assert code == 200 and body["queued"] == 1
    p = api.wait(pid, lambda q: all(c.get("render") == "done" for c in q["clips"]) and q["status"] == "ready", timeout=120)
    assert api.call("POST", f"/api/streams/{wid}/export-all", {})[1]["queued"] == 0     # nothing left to export
    # turning it on again exports what is waiting, too
    assert api.call("POST", f"/api/streams/{wid}/clip-now", {})[0] == 200
    api.call("POST", f"/api/streams/{wid}/auto-export", {"on": True})
    api.wait(pid, lambda q: len(q["clips"]) == 3 and all(c.get("render") == "done" for c in q["clips"]) and q["status"] == "ready", timeout=120)
    api.call("POST", f"/api/streams/{wid}/stop", {})
    assert api.call("POST", "/api/streams/aaaaaaaaaa/export-all", {})[0] == 404


@needs_ffmpeg
def test_an_hour_goes_further_back_than_a_rewind_by_downloading_from_the_start_and_keeping_the_last_hour(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch, hours=3.0)          # the stream has been going for 3 hours
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 60, "autoclip": 40, "buildup": 20})
    done = wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    assert asked["lookback"] == 0.0 and len(made) == 1                                     # not the 15-minute rewind: the download from the start
    assert sw.trimmed == [3600.0]                                                          # and only the last hour of it is kept
    assert done["back"]["project"] and "Looked through the last" in done["back"]["text"]
    api.call("POST", f"/api/streams/{done['id']}/stop", {})


@needs_ffmpeg
def test_a_short_stream_is_not_trimmed_and_fifteen_minutes_stays_the_quick_rewind(api, recording, monkeypatch):
    sw, made, asked = whole_stream_watch(api, recording, monkeypatch, hours=1.0)           # an hour asked, an hour of stream: nothing to cut
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc", "lookback": 180})
    wait_for(lambda: next((x for x in watches(api) if x["back"]["state"] == "done"), None))
    assert sw.trimmed == [] and len(made) == 1
    api.call("POST", f"/api/streams/{watches(api)[0]['id']}/stop", {})


def test_the_look_back_menu_choices_map_to_the_right_method():
    assert st.HLS_MINUTES == 15 and st.WHOLE_STREAM == 1000


@needs_ffmpeg
def test_the_last_part_of_a_recording_can_be_cut_out_without_re_encoding(tmp_path):
    f = tmp_path / "past.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=30", "-f", "lavfi", "-i", "sine=frequency=300:duration=30",
                    "-c:v", "libx264", "-g", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    out = sc.trim_tail(f, 10.0)
    from wantedclip.media import probe
    assert out == f and f.exists() and not (tmp_path / "trim_past.mp4").exists()
    assert 9.0 < float(probe(str(f)).duration) < 12.0
    kinds = probe_streams(f)
    assert "video" in kinds and "audio" in kinds
    with pytest.raises(RuntimeError):
        sc.trim_tail(tmp_path / "missing.mp4", 10.0)


def test_the_downloader_can_be_updated_with_one_click(api, monkeypatch):
    from wantedclip.gui import server as srv
    calls = []

    class R:
        returncode, stdout, stderr = 0, "2026.11.1\n", ""
    monkeypatch.setattr(srv.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or R())
    code, body, _ = api.call("POST", "/api/streams/update-downloader", {})
    assert code == 200 and body == {"ok": True, "version": "2026.11.1"}
    assert calls[0][-3:] == ["install", "-U", "yt-dlp[default]"]

    class Bad:
        returncode, stdout, stderr = 1, "", "ERROR: No matching distribution"
    monkeypatch.setattr(srv.subprocess, "run", lambda cmd, **kw: Bad())
    code, body, _ = api.call("POST", "/api/streams/update-downloader", {})
    assert code == 500 and "Couldn't update it" in body["error"]


@needs_ffmpeg
def test_a_watch_has_no_project_until_its_first_clip(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: (add(time.time(), "hello", "viewer"), stop.wait(30))[1] or 0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "recording"), None))
    time.sleep(0.5)
    assert w["project"] is None and w["parts"] == [] and api.app.store.all() == []        # recording, but nothing to show yet
    sw.rec_duration = lambda video: 200.0
    assert api.call("POST", f"/api/streams/{w['id']}/clip-now", {})[0] == 200
    w = watches(api)[0]
    p = api.app.store.get(w["project"])
    assert len(api.app.store.all()) == 1 and len(w["parts"]) == 1 and w["parts"][0]["project"] == w["project"]
    assert p["stream"] is True and len(p["clips"]) == 1 and p["duration"] == 200.0
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_a_recording_nobody_clipped_is_deleted_but_one_with_moments_to_look_at_is_kept(api):
    sw = api.app.streams
    work = api.app.store.root / "streams" / "w1"
    work.mkdir(parents=True)
    ts = work / "stream.ts"
    ts.write_bytes(b"x" * 100)
    (work / "moments.csv").write_text("x", encoding="utf-8")
    sw._discard_recording({"cur": {"video": str(ts), "project": None}}, None)
    assert not ts.exists() and not (work / "moments.csv").exists()
    assert sw._clippable_later({"moments": [{"state": "flagged"}]}) and not sw._clippable_later({"moments": [{"state": "clipped"}]}) and not sw._clippable_later({"moments": []})


def test_empty_stream_projects_from_older_versions_can_be_deleted_in_one_click(api):
    store = api.app.store
    def make(title, stream, clips):
        p = store.create(title=title, source=None, url=None, settings={}, export={})
        store.update(p["id"], lambda q: q.update(stream=stream, clips=[{"title": "a clip"}] * clips))
        return p["id"]
    empty, with_clip, mine = make("empty stream", True, 0), make("stream with a clip", True, 1), make("my own video", False, 0)
    code, body, _ = api.call("POST", "/api/streams/clean-empty", {})
    assert code == 200 and body == {"removed": 1}
    assert store.get(empty) is None and store.get(with_clip) and store.get(mine)               # a video of your own is never touched
    assert api.call("POST", "/api/streams/clean-empty", {})[1] == {"removed": 0}


def test_the_clips_of_a_stream_take_the_format_you_chose(api):
    sw = api.app.streams
    store = api.app.store
    assert api.call("GET", "/api/status")[1]["stream_format"] == {"reframe": "facecam", "title_mode": "hook", "backdrop": "blur"}      # until you choose: face below, a title line from the speech, a blurred background
    p = sw._make_project({"name": "x"}, "/nowhere.ts", "x")
    e = store.get(p)["export"]
    assert e["reframe"] == "facecam" and store.get(p)["settings"]["reframe"] == "facecam" and e["title_mode"] == "hook" and e["hook"] is True and e["backdrop"] == "blur"
    code, body, _ = api.call("POST", "/api/settings", {"stream_format": {"reframe": "squash", "caption_style": "minimal", "title_mode": "hook", "format": "square", "res": "480", "junk": 1}})
    assert code == 200 and body["stream_format"] == {"reframe": "squash", "caption_style": "minimal", "title_mode": "hook", "format": "square"}
    assert api.call("GET", "/api/status")[1]["stream_format"] == body["stream_format"]
    q = store.get(sw._make_project({"name": "y"}, "/nowhere.ts", "y"))
    assert q["export"]["reframe"] == "squash" and q["settings"]["reframe"] == "squash"
    assert q["export"]["caption_style"] == "minimal" and q["export"]["title_mode"] == "hook" and q["export"]["format"] == "square"
    assert q["export"]["res"] == store.settings()["res"]                                      # what was not chosen follows the Settings
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "nonsense", "caption_style": "none"}})
    assert api.call("GET", "/api/status")[1]["stream_format"] == {"reframe": "facecam", "caption_style": "none"}      # a bad framing falls back; the rest is dropped


def test_changing_the_format_also_changes_the_projects_of_the_streams_being_watched_now(api):
    sw = api.app.streams
    store = api.app.store
    mine = store.create(title="a video of mine", source=None, url=None, settings={"reframe": "face"}, export={"reframe": "face"})["id"]
    watched = sw._make_project({"name": "w"}, "/nowhere.ts", "w")
    ended = sw._make_project({"name": "e"}, "/nowhere.ts", "e")
    sw._watches["live"] = {"id": "live", "status": "recording", "parts": [{"project": watched, "name": "w"}], "back": {}}
    sw._watches["done"] = {"id": "done", "status": "stopped", "parts": [{"project": ended, "name": "e"}], "back": {}}
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "format": "portrait"}})
    assert store.get(watched)["export"]["reframe"] == "facecam" and store.get(watched)["export"]["format"] == "portrait"
    assert store.get(watched)["settings"]["reframe"] == "facecam"
    assert store.get(ended)["export"]["reframe"] == "facecam" and store.get(mine)["export"]["reframe"] == "face"      # only running streams, never your own videos


def _bare_watch():
    import threading as th
    return {"url": "https://www.youtube.com/watch?v=abc", "stop": th.Event(), "log": [], "watcher": None}


def test_a_failed_check_is_not_the_end_of_the_stream(api):
    sw = api.app.streams
    sw.recheck_ended = 0
    w = _bare_watch()
    sw.is_live = lambda url: (sw._checks.__setitem__(url, ("error", "The check failed: certificate", time.time())), "")[1]
    assert sw._still_live(w) is True                                                     # "I could not ask" is not "it is over"
    def boom(url):
        raise RuntimeError("network down")
    sw.is_live = boom
    assert sw._still_live(w) is True


def test_a_stream_is_over_only_when_it_is_not_live_twice_in_a_row(api):
    sw = api.app.streams
    sw.recheck_ended = 0
    answers = iter([False, True])
    sw.is_live = lambda url: (sw._checks.__setitem__(url, ("offline", "It is not live right now.", time.time())), next(answers))[1]
    assert sw._still_live(_bare_watch()) is True                                         # one odd answer does not end it
    sw.is_live = lambda url: (sw._checks.__setitem__(url, ("ended", "That stream has ended.", time.time())), False)[1]
    w = _bare_watch()
    assert sw._still_live(w) is False and "Checked twice" in w["log"][-1]


@needs_ffmpeg
def test_a_recording_that_drops_while_the_check_fails_is_reconnected_not_ended(api, recording, monkeypatch):
    up = {"v": True}
    sw, procs = fast_watch(api, recording, live=lambda url: True if up["v"] else (api.app.streams._checks.__setitem__(url, ("error", "no network", time.time())), "")[1])
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    wait_for(lambda: procs and watches(api)[0]["status"] == "recording")
    up["v"] = False                                                                      # from now on nobody can tell whether it is still live
    procs[0].ended = True                                                                # ffmpeg stops
    w = wait_for(lambda: len(procs) == 2 and next((x for x in watches(api) if x["status"] == "recording"), None))
    assert w["status"] == "recording" and len(procs) == 2                                # recording again, not "The stream ended."
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_the_title_of_a_stream_clip_has_no_part_number_and_can_be_switched_off(api):
    from wantedclip.titles import video_label
    assert video_label("Typical Gamer (part 3)") == "Typical Gamer" and video_label("TGG (before you joined)") == "TGG"
    assert video_label("GTA VI Trailer 1 (Part 12)") == "GTA VI Trailer 1"
    sw, store = api.app.streams, api.app.store
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "title_mode": "none"}})
    p = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "Typical Gamer (part 3)"))
    assert p["export"]["hook"] is False and p["export"]["title_mode"] == "hook"                      # no title line at all
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "title_mode": "video"}})
    p = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "Typical Gamer (part 3)"))
    from wantedclip.gui.store import screen_title
    assert p["export"]["hook"] is True and screen_title(p["export"], p["title"]) == "Typical Gamer"
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "title_mode": "hook"}})
    p = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "x"))
    assert p["export"]["hook"] is True and p["export"]["title_mode"] == "hook"


def test_stream_clips_get_a_title_line_from_what_is_said_or_the_channel_name(api):
    store, jobs = api.app.store, api.app.manager
    p = store.create(title="Typical Gamer (part 3)", source=None, url=None, settings={}, export={})
    pid = p["id"]
    store.update(pid, lambda q: q.update(stream=True, clips=[
        {"start": 10.0, "end": 40.0, "hook": ""}, {"start": 50.0, "end": 80.0, "hook": ""}, {"start": 90.0, "end": 120.0, "hook": "Already has one"}]))
    words = [{"w": w, "s": 11.0 + i * 0.4, "e": 11.3 + i * 0.4} for i, w in enumerate("Bro look at that insane car jump right there".split())]
    jobs._stream_hooks(pid, store.get(pid), [0, 1, 2], words)
    clips = store.get(pid)["clips"]
    assert clips[0]["hook"].startswith("Bro look at that") and clips[1]["hook"] == "Typical Gamer" and clips[2]["hook"] == "Already has one"


def test_streams_are_recorded_in_1080p_unless_you_choose_otherwise_and_it_is_not_a_clip_setting(api):
    sw, store = api.app.streams, api.app.store
    sw.is_live = lambda url: False                                                           # just waiting: nothing is recorded
    sw.poll_live_every = 0.05
    assert api.call("POST", "/api/streams", {"url": "https://www.youtube.com/@a/live"})[0] == 201
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "quality": 720}})
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/@b/live"})
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "quality": 999}})                # not one of the choices: dropped
    assert "quality" not in api.call("GET", "/api/status")[1]["stream_format"]
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "quality": True}})
    assert "quality" not in api.call("GET", "/api/status")[1]["stream_format"]
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "squash", "quality": 2160}})
    assert api.call("GET", "/api/status")[1]["stream_format"] == {"reframe": "squash", "quality": 2160}
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/@c/live"})
    heights = {w["url"][-7:]: w["quality"] for w in sw._watches.values()}
    assert heights == {"@a/live": 1080, "@b/live": 720, "@c/live": 2160}
    q = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "x"))
    assert "quality" not in q["export"] and "quality" not in q["settings"]                                      # it is about the recording, not about how a clip looks
    for w in list(sw._watches.values()):
        api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_the_loose_pieces_of_a_download_are_not_joined_in_and_a_missing_first_part_is_explained(tmp_path):
    work = tmp_path / "past"
    work.mkdir()
    for name in ("past.f299.mp4", "past.f140.m4a", "past.f299.mp4.part-Frag4521", "past.f299.mp4.part", "past.f299.mp4.ytdl", "past.f140.m4a.temp", "past_ytdlp.log"):
        (work / name).write_bytes(b"x" * 10)
    past = sc.PastDownload.__new__(sc.PastDownload)
    past.work, past.log_path = work, work / "past_ytdlp.log"
    assert [f.name for f in past.files()] == ["past.f140.m4a", "past.f299.mp4"]                        # only the finished picture and sound
    assert past.size() == 60                                                                            # but the loose pieces still count as disk used
    past.proc = types.SimpleNamespace(poll=lambda: 0)
    past.discard()
    assert [f.name for f in work.iterdir()] == ["past_ytdlp.log"]                                      # and all of them are cleaned away
    said = sc.plain_past_error("ERROR: [youtube] fragment 1 not found, unable to continue")
    assert "no longer has the first part" in said and "not found" not in said


def test_an_age_restricted_stream_stops_with_what_to_do_instead_of_trying_forever(api, monkeypatch):
    sw = api.app.streams
    sw.is_live = lambda url: True
    sw.sleep = lambda s: time.sleep(0.003)
    sw.poll_live_every, sw.error_wait = 0.01, 0.01

    def start(url, work, quality, log, lookback=0.0):
        raise RuntimeError("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users.")
    sw.start_recorder = start
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if x["status"] == "error"), None))
    assert "age-restricted" in w["message"] and "Settings" in w["message"]                              # says what to do
    time.sleep(0.3)
    assert watches(api)[0]["status"] == "error" and len(sw._watches) == 1                              # it does not go back to retrying
    from wantedclip.gui.ytauth import is_permanent
    assert is_permanent("Sign in to confirm your age") and is_permanent("Join this channel to get access to members-only content")
    assert not is_permanent("Sign in to confirm you're not a bot") and not is_permanent("HTTP Error 503")


def test_putting_a_choice_back_to_same_as_my_settings_really_resets_the_projects(api):
    sw, store = api.app.streams, api.app.store
    watched = sw._make_project({"name": "w"}, "/nowhere.ts", "w")
    sw._watches["live"] = {"id": "live", "status": "recording", "parts": [{"project": watched, "name": "w"}], "back": {}}
    mine = store.settings()
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "squash", "format": "square", "title_mode": "none", "caption_style": "none"}})
    e = store.get(watched)["export"]
    assert e["format"] == "square" and e["hook"] is False and e["caption_style"] == "none" and e["reframe"] == "squash"
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam"}})                       # every other choice back to "Same as my Settings"
    e, st_ = store.get(watched)["export"], store.get(watched)["settings"]
    assert e["format"] == mine["format"] and e["caption_style"] == mine["caption_style"] and e["title_mode"] == mine["title_mode"]
    assert e["hook"] is bool(mine["hook"]) and e["reframe"] == "facecam" and st_["hook"] is bool(mine["hook"])


def test_stream_clips_are_cut_to_the_talking_and_given_real_titles(api):
    store, jobs = api.app.store, api.app.manager
    p = store.create(title="Typical Gamer (part 3)", source=None, url=None, settings={"llm": "none"}, export={})
    pid = p["id"]
    generic = "Typical Gamer: chat moment at 0:04:37"
    store.update(pid, lambda q: q.update(stream=True, clips=[
        {"start": 100.0, "end": 150.0, "hook": "", "title": generic},
        {"start": 300.0, "end": 330.0, "hook": "", "title": "My own title"}]))
    words = [{"w": w, "s": 112.0 + i * 0.4, "e": 112.3 + i * 0.4} for i, w in enumerate(("Bro look at that insane car jump right there. I cannot believe it. " * 4).split())]
    jobs._stream_hooks(pid, store.get(pid), [0, 1], words)
    a, b = store.get(pid)["clips"]
    assert 107.0 <= a["start"] <= 110.0 and a["end"] < 150.0 and a["end"] - a["start"] >= 29.9               # opens a moment before the first word, not 12 s early; at most 40% is taken off
    assert a["hook"].startswith("Bro look at that") and a["title"].startswith("Typical Gamer: ") and a["title"] != generic
    assert b["start"] == 300.0 and b["end"] == 330.0 and b["title"] == "My own title" and b["hook"] == "Typical Gamer"     # no speech: left alone; the name is the title line
    before = dict(a)
    jobs._stream_hooks(pid, store.get(pid), [0, 1], words)
    assert store.get(pid)["clips"][0] == before                                                              # once only: later edits are not overwritten


def test_a_clip_made_by_hand_is_rated_by_the_chat_in_its_seconds():
    w = sc.LiveWatcher("/nowhere", rec_duration=lambda: 600.0, cut=lambda *a: None, on_clip=lambda plan: None, log=lambda *_: None)
    w.t0 = 1000.0
    for sec in range(0, 600):                                                                                  # a calm chat: one message every 3 s
        if sec % 3 == 0:
            w.chat.append((float(sec), "just chatting"))
    for k in range(120):                                                                                      # then the last 30 s go wild: 4 messages a second
        for j in range(4):
            w.chat.append((570.0 + k / 4.0, "LOL NO WAY" if j else "omg"))
    w.chat.sort()
    plan = w.clip_now(1000.0 + 600.0 + w.latency, 45.0)
    assert plan["manual"] and plan["n_messages"] >= 100 and plan["ratio"] > 3 and plan["rating"] >= 40
    assert plan["top"] and plan["top"][0][0].upper() in ("LOL", "NO", "WAY")
    calm = w.window_stats(0.0, 45.0)
    assert calm["ratio"] < 1.5 and calm["rating"] < 25
    assert w.window_stats(1000.0, 1010.0)["rating"] == 0                                                      # no chat there: nothing to rate


def test_one_list_of_the_clips_from_all_streams_with_skip_and_a_hint_about_the_same_moment(api):
    store = api.app.store
    now = time.time()

    def stream_project(title, clips):
        p = store.create(title=title, source=None, url=None, settings={}, export={})
        store.update(p["id"], lambda q: q.update(stream=True, clips=clips))
        return p["id"]

    def clip(title, made, render="none", score=60.0):
        return {"start": 10.0, "end": 40.0, "score": score, "title": title, "hook": "A hook", "reason": "Chat went 3x faster", "render": render, "file": "c.mp4" if render == "done" else None,
                "uid": 1, "made": made}
    a = stream_project("TGG (part 2)", [clip("TGG: first", now - 30, "done"), clip("TGG: old", now - 7200)])
    b = stream_project("Typical Gamer", [clip("Typical Gamer: same thing", now - 60)])
    mine = store.create(title="my own video", source=None, url=None, settings={}, export={})
    store.update(mine["id"], lambda q: q.update(clips=[clip("not a stream clip", now)]))
    code, body, _ = api.call("GET", "/api/clips/day")
    rows = body["clips"]
    assert code == 200 and [r["title"] for r in rows] == ["TGG: first", "Typical Gamer: same thing", "TGG: old"]        # newest first; your own videos are not in it
    assert rows[0]["streamer"] == "TGG" and rows[0]["ready"] is True and rows[1]["ready"] is False and rows[0]["rating"] == 60
    assert rows[0]["similar"]["streamer"] == "Typical Gamer" and rows[1]["similar"]["streamer"] == "TGG" and "similar" not in rows[2]      # two streamers, 30 s apart
    assert api.call("POST", f"/api/projects/{a}/clips/1/skip", {"skip": True})[1] == {"skipped": True}
    assert [r["skipped"] for r in api.call("GET", "/api/clips/day")[1]["clips"]] == [False, False, True]
    assert api.call("POST", f"/api/projects/{a}/clips/1/skip", {"skip": False})[1] == {"skipped": False}
    assert api.call("POST", f"/api/projects/{a}/clips/9/skip", {})[0] == 404


@needs_ffmpeg
def test_a_recording_file_is_closed_and_a_new_one_started_after_the_keep_time(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    sw.roll_seconds = lambda: 0.4                                                       # a new file every 0.4 s instead of every 2 hours
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    w = wait_for(lambda: next((x for x in watches(api) if len(procs) >= 3 and x["status"] == "recording"), None))
    assert w["project"] is None and api.app.store.all() == []                           # nothing was clipped: nothing is kept, and no empty project either
    assert not any("dropped" in x["message"].lower() for x in watches(api))             # a planned new file is not reported as a problem
    api.call("POST", f"/api/streams/{w['id']}/stop", {})


def test_the_disk_is_watched_for_how_long_it_will_last_and_the_radar_will_not_start_into_a_full_disk(api):
    sw = api.app.streams
    sw._watches["a"] = {"id": "a", "status": "recording", "rate": 2_000_000.0}           # 2 MB/s each = 7.2 GB an hour
    sw._watches["b"] = {"id": "b", "status": "recording", "rate": 2_000_000.0}
    sw._watches["c"] = {"id": "c", "status": "stopped", "rate": 9_000_000.0}             # a stopped watch does not count
    info = sw.disk_info()
    assert info["rate_per_hour"] == 14_400_000_000 and info["free"] > 0
    assert info["hours_left"] == round(info["free"] / 14_400_000_000, 1)
    for w in sw._watches.values():
        w["rate"] = 0.0                                                                  # not measured yet: a typical speed for the quality is used
    sw._watches["a"]["quality"], sw._watches["b"]["quality"] = 720, 2160
    assert sw.disk_info()["rate_per_hour"] == int((450_000 + 2_500_000) * 3600)
    for w in sw._watches.values():
        w["status"] = "stopped"
    assert sw.disk_info()["hours_left"] is None                                          # nothing recording: no estimate
    sw._watches.clear()
    assert set(api.call("GET", "/api/streams")[1]["disk"]) == {"free", "rate_per_hour", "hours_left"}                # the page gets it with the list of watches
    from wantedclip.gui.server import clean_stream_format, stream_options
    assert clean_stream_format({"keep_minutes": 240})["keep_minutes"] == 240 and clean_stream_format({"keep_minutes": 0})["keep_minutes"] == 0
    assert "keep_minutes" not in clean_stream_format({"keep_minutes": 7}) and "keep_minutes" not in clean_stream_format({"keep_minutes": True})
    assert "keep_minutes" not in stream_options({"reframe": "facecam", "keep_minutes": 60, "quality": 720})


def test_a_new_recording_file_takes_the_quality_chosen_now(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    asked = []
    original = sw.start_recorder

    def start(url, work, quality, log, lookback=0.0):
        asked.append(quality)
        return original(url, work, quality, log)
    sw.start_recorder = start
    sw.roll_seconds = lambda: 0.4
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    wait_for(lambda: asked and watches(api)[0]["status"] == "recording")
    assert asked[0] == 1080                                                              # the default for a new watch
    api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "quality": 720}})
    wait_for(lambda: len(asked) >= 3)
    assert 720 in asked[1:] and asked[-1] == 720                                         # the next files use the new choice, without pressing Watch it again
    api.call("POST", f"/api/streams/{watches(api)[0]['id']}/stop", {})


def test_a_clip_title_can_be_changed_before_it_is_posted(api):
    store = api.app.store
    p = store.create(title="TGG", source=None, url=None, settings={}, export={})
    store.update(p["id"], lambda q: q.update(stream=True, duration=100.0, clips=[{"start": 10.0, "end": 40.0, "score": 60.0, "title": "TGG: chat moment at 0:00:10", "hook": "", "render": "none", "uid": 1}]))
    code, body, _ = api.call("POST", f"/api/projects/{p['id']}/clips/0", {"title": "TGG finds the secret in GTA 6", "hook": "He did not expect that"})
    assert code == 200
    c = store.get(p["id"])["clips"][0]
    assert c["title"] == "TGG finds the secret in GTA 6" and c["hook"] == "He did not expect that" and c["start"] == 10.0 and c["end"] == 40.0
    row = api.call("GET", "/api/clips/day")[1]["clips"][0]
    assert row["title"] == c["title"] and row["hook"] == c["hook"]


def test_every_stream_clip_that_is_still_waiting_for_an_export_gets_queued(api, tmp_path):
    store, sw = api.app.store, api.app.streams
    queued = []
    def submit(pid, idx, background=False):                                                         # like the real one: the clips are marked as queued
        queued.append((pid, list(idx)))
        store.update(pid, lambda q: [q["clips"][i].update(render="queued") for i in idx])
    sw.manager = types.SimpleNamespace(busy=lambda pid: pid in busy, submit_render=submit)
    video = tmp_path / "rec.mp4"
    video.write_bytes(b"x" * 10)
    busy = set()

    def project(title, clips, stream=True, source=str(video)):
        p = store.create(title=title, source=source, url=None, settings={}, export={})
        store.update(p["id"], lambda q: q.update(stream=stream, clips=clips))
        return p["id"]
    c = lambda render, **k: {"start": 1.0, "end": 9.0, "score": 1.0, "title": "t", "hook": "", "render": render, "uid": 1, **k}      # noqa: E731
    a = project("TGG (part 1)", [c("none"), c("done"), c("queued"), c("none", skipped=True), c("rendering"), c("none")])
    b = project("TGG (part 2)", [c("error", uid=7)])
    mine = project("my own video", [c("none")], stream=False)                                    # never touched
    gone = project("lost recording", [c("none")], source=str(tmp_path / "missing.mp4"))          # its recording is gone: nothing to export from
    held = project("busy right now", [c("none")])
    busy.add(held)
    assert sw.sweep_exports() == 3
    assert (a, [0, 5]) in queued and (b, [0]) in queued and not any(pid in (mine, gone, held) for pid, _ in queued)
    queued.clear()
    assert sw.sweep_exports() == 0 and queued == []                                               # nothing is queued twice
    store.update(b, lambda q: q["clips"][0].update(render="error"))                              # it failed
    assert sw.sweep_exports() == 1 and queued == [(b, [0])]                                       # tried again ...
    queued.clear()
    store.update(b, lambda q: q["clips"][0].update(render="error"))
    assert sw.sweep_exports() == 0 and queued == []                                               # ... but only twice
    sw._watches["w"] = {"id": "w", "status": "recording", "auto_export": False, "parts": [{"project": a, "name": "x"}], "back": {}}
    store.update(a, lambda q: q["clips"][0].update(render="none"))
    assert sw.sweep_exports() == 0                                                                # a watch told not to export by itself is respected


def test_a_streams_projects_are_marked_so_the_pages_can_group_them(api):
    store = api.app.store
    p = store.create(title="TGG (part 3)", source=None, url=None, settings={}, export={})
    store.update(p["id"], lambda q: q.update(stream=True))
    q2 = store.create(title="my own video", source=None, url=None, settings={}, export={})
    rows = {r["id"]: r for r in api.call("GET", "/api/projects")[1]}
    assert rows[p["id"]]["stream"] is True and rows[p["id"]]["streamer"] == "TGG"
    assert rows[q2["id"]]["stream"] is False and rows[q2["id"]]["streamer"] == ""


def test_a_sleeping_computer_and_a_recording_that_stopped_growing_are_noticed(api):
    sw = api.app.streams
    w = {"size": 0, "log": [], "stop": None}
    state = {"tick": 1000.0, "size": 0, "grew": 1000.0}
    assert sw.check_alive(w, state, 1001.0) == ""                                           # a normal tick, nothing grows yet
    w["size"] = 5_000_000
    assert sw.check_alive(w, state, 1004.0) == "" and state["size"] == 5_000_000            # it grew
    state.update(tick=2000.0, grew=2000.0)
    assert sw.check_alive(w, state, 2000.0 + sw.stall_seconds - 10) == ""                   # no growth, but not for long enough yet
    state.update(tick=2000.0 + sw.stall_seconds - 10)
    assert sw.check_alive(w, state, 2000.0 + sw.stall_seconds + 20) == "stalled" and "had not grown" in w["log"][-1]
    state.update(tick=3000.0, grew=3000.0)
    assert sw.check_alive(w, state, 3000.0 + 700) == "asleep"                               # 11 minutes away: the computer slept
    assert w["catch_up"] == 700.0 and "asleep" in w["log"][-1]                              # it looks back at exactly the minutes it missed
    state.update(tick=4000.0, grew=4000.0)
    assert sw.check_alive(w, state, 4000.0 + 3 * 3600) == "asleep" and w["catch_up"] == 15 * 60.0   # a night asleep: look back as far as a rewind reaches


@needs_ffmpeg
def test_a_recording_that_stops_growing_is_opened_again_and_a_sleep_looks_back_at_what_was_missed(api, recording, monkeypatch):
    sw, procs = fast_watch(api, recording)
    monkeypatch.setattr(sc, "read_chat", lambda url, add, stop, log=None, on_open=None, **kw: stop.wait(30) or 0)
    asked = []
    original = sw.start_recorder

    def start(url, work, quality, log, lookback=0.0):
        asked.append(lookback)
        return original(url, work, quality, log)
    sw.start_recorder = start
    sw.stall_seconds = 0.5                                                                   # the (static) fake recording "stops growing" at once
    api.call("POST", "/api/streams", {"url": "https://www.youtube.com/watch?v=abc"})
    wait_for(lambda: len(asked) >= 3 and watches(api)[0]["status"] == "recording")           # again and again: it never just sits there
    assert not any("dropped" in x["message"] and x["status"] == "stopped" for x in watches(api))
    sw.stall_seconds = 1e9
    first = len(asked)
    slept = {"done": False}
    real = sw.check_alive

    def sleepy(w, state, now):
        if not slept["done"]:
            slept["done"] = True
            w["catch_up"] = 300.0
            return "asleep"
        return real(w, state, now)
    sw.check_alive = sleepy
    wait_for(lambda: len(asked) > first and asked[-1] >= 360.0)                              # the next recording takes back the 5 minutes (and a minute more)
    api.call("POST", f"/api/streams/{watches(api)[0]['id']}/stop", {})


def test_your_phone_hears_about_new_clips_without_being_flooded_and_about_problems_without_nagging(api):
    sw, store = api.app.streams, api.app.store
    sent = []
    sw.alert = lambda kind, title, text, url="": sent.append((kind, title, text))
    sw.manager = types.SimpleNamespace(busy=lambda pid: False, submit_render=lambda pid, idx, background=False: None)
    w = {"id": "w1", "name": "TGG", "url": "https://www.youtube.com/watch?v=abc", "auto_export": True, "project": None, "cur": {"video": "/nowhere.ts", "title": "TGG", "project": None},
         "parts": [], "lock": threading.RLock(), "moments": [], "status": "recording"}
    plan = lambda n: {"rec_start": 100.0 * n, "rec_end": 100.0 * n + 35.0, "rating": 70, "ratio": 3.0, "top": [("LOL", 9)], "time": 30.0 + n, "n": n, "manual": False}      # noqa: E731  (a different moment each time)
    sw._add_clip(w, plan(1))
    assert sent == [("clip", "New clip from TGG", sent[0][2])] and sent[0][2].startswith("Rating 70: TGG: chat moment")
    for n in (2, 3, 4):                                                                      # a burst of clips: one message, then the rest are counted
        sw._add_clip(w, plan(n))
    assert len(sent) == 1
    sw._alerts["clip_at"] -= 100                                                             # 90 seconds later
    sw._add_clip(w, plan(5))
    assert len(sent) == 2 and "+3 more since" in sent[1][2]
    sent.clear()
    sw._problem(w, "The recording keeps dropping.")
    sw._problem(w, "The recording keeps dropping.")                                          # not twice in a row
    assert [k for k, *_ in sent] == ["problem"] and sent[0][1] == "TGG: needs you"
    w["_problem_at"] -= 1300
    sw._problem(w, "again")
    assert len(sent) == 2
    sw.alert = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no phone"))
    sw._problem(w, "x", every=0.0)                                                           # a phone that cannot be reached never disturbs the watch


def test_phone_messages_need_a_phone_name_and_each_kind_can_be_switched_off(tmp_path):
    from wantedclip.gui.radar import Radar
    from wantedclip.gui.store import Store
    r = Radar(Store(tmp_path / "home"), types.SimpleNamespace(list=lambda: []))
    r.alert_async = False
    got = []
    r.send_phone = lambda topic, title, text, url: got.append((topic, title, text))
    r.alert("clip", "New clip", "text")
    assert got == []                                                                         # no phone name: nothing is sent
    r.save({"ntfy": "my-secret-topic-123"})
    r.alert("clip", "New clip", "text")
    r.alert("problem", "Needs you", "text")
    assert [g[1] for g in got] == ["New clip", "Needs you"] and got[0][0] == "my-secret-topic-123"
    r.save({"alert_clips": False})
    r.alert("clip", "New clip", "again")
    r.alert("problem", "Needs you", "again")
    assert [g[1] for g in got] == ["New clip", "Needs you", "Needs you"]                     # clips off, problems still on
    r.save({"alert_problems": False})
    r.alert("problem", "Needs you", "third")
    assert len(got) == 3


def test_a_waiting_or_exporting_clip_says_what_it_is_doing(api):
    store = api.app.store
    p = store.create(title="TGG", source=None, url=None, settings={}, export={})
    clips = [{"start": 1.0, "end": 31.0, "score": 50.0, "title": f"c{i}", "hook": "", "render": r, "uid": i + 1, "made": 100.0 - i, "pct": pct}
             for i, (r, pct) in enumerate([("queued", 0), ("rendering", 0.4), ("rendering", 0)])]
    store.update(p["id"], lambda q: q.update(stream=True, clips=clips, message="Waiting to export: 2 other jobs first (a watched stream's clips may be exporting)..."))
    say = {r["title"]: r["say"] for r in api.call("GET", "/api/clips/day")[1]["clips"]}
    assert say["c0"].startswith("Waiting its turn: 2 other jobs first") and say["c1"] == "Exporting 40%"
    store.update(p["id"], lambda q: q.update(message="Listening to clip 1 of 3 for captions (first time takes a little longer)..."))
    assert {r["title"]: r["say"] for r in api.call("GET", "/api/clips/day")[1]["clips"]}["c1"].startswith("Listening to clip 1 of 3")
