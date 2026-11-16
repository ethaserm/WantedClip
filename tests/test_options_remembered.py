"""The choices on the start screen are remembered the moment they change (they used to spring back to the defaults when you
looked at another tab and came back, because they were only saved when 'Get clips' was pressed)."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from wantedclip.gui import server as srv
from wantedclip.gui.store import Store


@pytest.fixture
def client(tmp_path):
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
    call.app = app
    yield call
    server.shutdown()


def test_choosing_a_framing_is_remembered_without_starting_anything(client):
    assert client("GET", "/api/settings")[1]["reframe"] == "auto"
    code, now = client("POST", "/api/settings", {"options": {"reframe": "squash", "zoom": "dynamic", "caption_style": "green", "n": 7, "find": "car chases"}})
    assert code == 200 and now["reframe"] == "squash" and now["zoom"] == "dynamic" and now["caption_style"] == "green" and now["n"] == 7
    again = client("GET", "/api/settings")[1]                                  # what the page loads when you come back to the start screen
    assert (again["reframe"], again["zoom"], again["caption_style"], again["n"]) == ("squash", "dynamic", "green", 7)
    assert "find" not in again                                                 # the topic prompt is not a default


def test_nonsense_is_ignored_and_other_settings_are_untouched(client):
    client("POST", "/api/settings", {"export_folder": "", "cookies_browser": "firefox", "groq_key": "gsk_test", "options": {"reframe": "letterbox"}})
    code, now = client("POST", "/api/settings", {"options": {"reframe": "banana", "zoom": "dynamic", "cookies_browser": "chrome", "groq_key": "stolen", "n": "lots"}})
    assert code == 200 and now["reframe"] == "letterbox" and now["zoom"] == "dynamic"      # the bad one keeps what you had
    assert now["cookies_browser"] == "firefox" and now["groq_key_set"] is True and client.app.store.settings()["groq_key"] == "gsk_test"
    assert now["n"] == 5


def test_a_new_project_still_uses_what_you_chose(client, tmp_path):
    client("POST", "/api/settings", {"options": {"reframe": "facecam_up", "title_mode": "hook"}})
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    s = client.app.store.settings()
    assert s["reframe"] == "facecam_up" and s["title_mode"] == "hook"
