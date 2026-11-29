"""The app server end to end (real ffmpeg, fake Whisper so no model download is needed)."""
import http.client
import json
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

import pytest
from conftest import make_words

from wantedclip import pipeline
from wantedclip.gui import server as srv
from wantedclip.gui.store import Store

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture
def video(tmp_path):
    f = tmp_path / "talk.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=14",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=14",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {
        "language": "en", "duration": 14.0, "model": "base", "words": make_words(13)})
    app = srv.App(Store(tmp_path / "home"))
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    class Client:
        token = app.token

        def call(self, method, path, body=None, headers=None, token=True, raw=False):
            h = {"X-Token": app.token} if token else {}
            h.update(headers or {})
            data = None
            if body is not None:
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                h.setdefault("Content-Type", "application/json")
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    payload = r.read()
                    return r.status, (payload if raw else json.loads(payload or b"null")), r.headers
            except urllib.error.HTTPError as e:
                payload = e.read()
                try:
                    return e.code, json.loads(payload), e.headers
                except ValueError:
                    return e.code, payload, e.headers

        def wait(self, pid, pred, timeout=90):
            end = time.time() + timeout
            while time.time() < end:
                _, p, _ = self.call("GET", f"/api/projects/{pid}")
                if pred(p):
                    return p
                time.sleep(0.3)
            raise AssertionError(f"timed out; last state: {p['status']} {p.get('stage')} {p.get('error')}")

    c = Client()
    c.port, c.app = port, app
    yield c
    server.shutdown()


def create(api, video, **opts):
    opts = {"reframe": "center", "length": "short", "n": 2, **opts}
    code, p, _ = api.call("POST", "/api/projects", {"path": str(video), "title": "Talk", "options": opts})
    assert code == 201, p
    return p["id"]


# ---------------------------------------------------------------- security

def test_api_requires_the_token(api):
    assert api.call("GET", "/api/projects", token=False)[0] == 403
    assert api.call("GET", "/api/projects", headers={"X-Token": "nope"}, token=False)[0] == 403


def test_other_hostnames_are_refused(api):
    conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=5)
    conn.request("GET", "/", headers={"Host": "evil.example.com"})
    assert conn.getresponse().status == 403


def test_index_page_gets_the_token_and_static_cannot_escape(api):
    conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=5)
    conn.request("GET", "/")
    body = conn.getresponse().read().decode()
    assert api.token in body and "__TOKEN__" not in body
    for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/../../store.py"):
        conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=5)
        conn.request("GET", path)
        assert conn.getresponse().status == 404


# ---------------------------------------------------------------- validation

def test_bad_input_is_rejected_nicely(api, video):
    assert api.call("POST", "/api/projects", {"path": "/no/such/file.mp4"})[0] == 400
    assert api.call("POST", "/api/projects", {})[0] == 400
    assert api.call("GET", "/api/projects/0123456789")[0] == 404
    assert api.call("GET", "/api/projects/../../etc/passwd")[0] == 404
    pid = create(api, video)
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"start": 5, "end": 6})[0] == 400   # < 3 s
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"start": "abc"})[0] == 400
    assert api.call("POST", f"/api/projects/{pid}/clips/99", {"start": 1, "end": 9})[0] == 404


def test_options_are_clamped_and_secrets_stay_out_of_projects(api, video):
    api.call("POST", "/api/settings", {"groq_key": "gsk_secret"})
    pid = create(api, video, n=999, whisper="evil", length="medium")
    _, p, _ = api.call("GET", f"/api/projects/{pid}")
    assert p["settings"]["n"] == 20 and p["settings"]["whisper"] == "base"
    assert "groq_key" not in p["settings"] and "gsk_secret" not in json.dumps(p)
    assert "gsk_secret" not in json.dumps(api.call("GET", "/api/settings")[1])
    assert api.call("GET", "/api/settings")[1]["groq_key_set"] is True


# ---------------------------------------------------------------- the whole flow

def test_full_flow_analyze_export_edit_reexport_delete(api, video):
    pid = create(api, video)
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"]
                 and all(c["render"] == "done" for c in p["clips"]))       # auto-export is on by default
    assert 1 <= len(p["clips"]) <= 2
    c0 = p["clips"][0]
    assert c0["file"].endswith(".mp4") and c0["stale"] is False and c0["layout"] == "center"

    # the finished clip can be streamed and seeked (Range requests), and downloaded
    code, data, hdr = api.call("GET", f"/media/{pid}/clip/0?t={api.token}", raw=True)
    assert code == 200 and hdr["Accept-Ranges"] == "bytes" and len(data) > 1000
    code, part, hdr = api.call("GET", f"/media/{pid}/clip/0?t={api.token}", headers={"Range": "bytes=0-99"}, raw=True)
    assert code == 206 and len(part) == 100 and hdr["Content-Range"].startswith("bytes 0-99/")
    code, _, hdr = api.call("GET", f"/media/{pid}/clip/0?dl=1&t={api.token}", raw=True)
    assert "attachment" in hdr["Content-Disposition"]
    assert api.call("GET", f"/media/{pid}/thumb?s={c0['start']}&t={api.token}", raw=True)[2]["Content-Type"] == "image/jpeg"
    assert api.call("GET", f"/media/{pid}/source?t={api.token}", headers={"Range": "bytes=10-19"}, raw=True)[0] == 206

    # editing a clip marks it stale; re-exporting fixes that
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "Renamed", "start": c0["start"] + 0.5, "end": c0["end"]})
    assert code == 200 and c["title"] == "Renamed" and c["stale"] is True
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done")
    assert p["clips"][0]["stale"] is False

    # changing the caption style makes every exported clip stale
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"caption_style": "green"})
    assert all(c["stale"] for c in p["clips"] if c["render"] == "done")

    code, log, _ = api.call("GET", f"/api/projects/{pid}/log", raw=True)
    assert code == 200 and b"Rendering clip_01" in log
    assert api.call("DELETE", f"/api/projects/{pid}")[0] == 200
    assert api.call("GET", f"/api/projects/{pid}")[0] == 404
    assert api.call("GET", "/api/projects")[1] == []


def test_manual_export_when_auto_is_off(api, video):
    pid = create(api, video, auto_render=False)
    p = api.wait(pid, lambda p: p["status"] == "ready")
    assert all(c["render"] == "none" for c in p["clips"])
    assert api.call("GET", f"/media/{pid}/clip/0?t={api.token}")[0] == 404           # not exported yet
    api.call("POST", f"/api/projects/{pid}/export", {})
    api.wait(pid, lambda p: all(c["render"] == "done" for c in p["clips"]))


def test_errors_are_reported_in_plain_words(api, tmp_path):
    bad = tmp_path / "notavideo.mp4"
    bad.write_bytes(b"this is not a video")
    pid = create(api, bad)
    p = api.wait(pid, lambda p: p["status"] == "error")
    assert p["error"] and p["clips"] == []
    api.call("POST", f"/api/projects/{pid}/retry", {})        # retry works (and fails the same way)
    api.wait(pid, lambda p: p["status"] == "error")


def test_upload_saves_the_file(api):
    code, d, _ = api.call("POST", "/api/upload?name=my%20clip%3F.mp4", b"x" * 5000,
                          headers={"Content-Type": "application/octet-stream"})
    assert code == 200
    from pathlib import Path
    f = Path(d["path"])
    assert f.read_bytes() == b"x" * 5000 and f.parent == api.app.store.uploads_dir
    assert "?" not in f.name


def test_unfinished_jobs_are_cleaned_up_on_restart(tmp_path):
    store = Store(tmp_path / "home")
    p = store.create(title="x", source=None, url=None, settings={}, export={})
    store.update(p["id"], lambda q: q.update(status="analyzing"))
    srv.jobs.Manager(store)
    after = store.get(p["id"])
    assert after["status"] == "error" and "Try again" in after["error"]


# ---------------------------------------------------------------- AI-written titles and hooks

class FakeWriter:
    name = "fake-writer"

    def __init__(self, reply):
        self.reply = reply

    def complete_json(self, system, user):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_write_titles_needs_an_ai_and_then_keeps_the_same_moments(api, video, monkeypatch):
    from wantedclip import llm as llm_mod
    pid = create(api, video, auto_render=False)
    p = api.wait(pid, lambda p: p["status"] == "ready")
    before = [(c["start"], c["end"], c["score"]) for c in p["clips"]]

    # no AI set up (no Groq key, no Ollama): a plain-words explanation
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: (_ for _ in ()).throw(llm_mod.LLMError("nope")))
    code, body, _ = api.call("POST", f"/api/projects/{pid}/write-text", {})
    assert code == 400 and "Groq key" in body["error"]

    # with a key: titles and hooks change, moments and scores do not
    api.call("POST", "/api/settings", {"groq_key": "gsk_test"})
    reply = {"clips": [{"id": i, "title": f"Better title {i}", "hook": f"Better hook {i}?"} for i in range(5)]}
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(reply))
    code, p2, _ = api.call("POST", f"/api/projects/{pid}/write-text", {})
    assert code == 200
    assert [(c["start"], c["end"], c["score"]) for c in p2["clips"]] == before
    assert [c["title"] for c in p2["clips"]] == [f"Better title {i}" for i in range(len(p2["clips"]))]
    assert p2["clips"][0]["hook"] == "Better hook 0?"


def test_write_titles_for_one_clip_and_errors(api, video, monkeypatch):
    from wantedclip import llm as llm_mod
    pid = create(api, video, auto_render=False, n=2)
    p = api.wait(pid, lambda p: p["status"] == "ready")
    api.call("POST", "/api/settings", {"groq_key": "gsk_test"})
    old = [c["title"] for c in p["clips"]]
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(
        {"clips": [{"id": 0, "title": "Only the first", "hook": "Just one"}]}))
    _, p2, _ = api.call("POST", f"/api/projects/{pid}/write-text", {"indexes": [0]})
    assert p2["clips"][0]["title"] == "Only the first"
    assert [c["title"] for c in p2["clips"]][1:] == old[1:]

    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(llm_mod.LLMError("rate limited")))
    code, body, _ = api.call("POST", f"/api/projects/{pid}/write-text", {})
    assert code == 502 and "rate limited" in body["error"]
    assert api.call("POST", f"/api/projects/{pid}/write-text", {"indexes": [99]})[0] == 400


def test_new_hooks_mark_exported_clips_as_needing_a_re_export(api, video, monkeypatch):
    pid = create(api, video)                                             # exports automatically
    api.wait(pid, lambda p: p["status"] == "ready" and p["clips"] and all(c["render"] == "done" for c in p["clips"]))
    api.call("POST", "/api/settings", {"groq_key": "gsk_test"})
    reply = {"clips": [{"id": i, "title": f"Title number {i}", "hook": f"A brand new hook {i}"} for i in range(5)]}
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(reply))
    code, p, _ = api.call("POST", f"/api/projects/{pid}/write-text", {})
    assert code == 200, p
    assert all(c["stale"] for c in p["clips"])                           # the hook text is baked into the video


def test_a_busy_port_is_refused_instead_of_shared(tmp_path):
    """If another program already listens on the port, the app must not claim it too (it moves to the next one)."""
    import socket
    other = socket.socket()
    other.bind(("127.0.0.1", 0))
    other.listen()
    busy = other.getsockname()[1]
    try:
        with pytest.raises(OSError):
            srv.make_server(srv.App(Store(tmp_path / "home")), port=busy)
    finally:
        other.close()


def test_the_look_keeps_its_fonts_inside_the_app_and_fetches_nothing(api):
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "style.css").read_text(encoding="utf-8")
    assert "fonts.googleapis" not in css and "fonts.gstatic" not in css and "@import" not in css            # nothing is fetched from the internet to draw a page
    for name in ("geist.woff2", "geist-mono.woff2", "bricolage.woff2"):
        code, data, hdr = api.call("GET", f"/static/fonts/{name}", raw=True)
        assert code == 200 and hdr["Content-Type"] == "font/woff2" and data[:4] == b"wOF2", name
    assert "html:not([data-disguise])" in css and "html[data-disguise]" in css                              # disguise mode keeps its plain light look
