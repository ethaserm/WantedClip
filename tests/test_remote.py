"""Opening the app from a phone: a password, every feature kept, and nothing secret written or sent."""
import http.client
import json
import threading

import pytest

from wantedclip.gui import server as srv
from wantedclip.gui.store import Store
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)


def test_a_password_is_saved_as_a_salted_hash_and_checked_against_it():
    h = srv.hash_password("correct horse battery")
    assert h.count("$") == 1 and "correct" not in h and h != srv.hash_password("correct horse battery")      # different salt each time
    assert srv.check_hashed("correct horse battery", h) and not srv.check_hashed("wrong password!!", h)
    assert not srv.check_hashed("x", "") and not srv.check_hashed("x", "nodollar")


def test_the_settings_row_needs_a_real_password_and_never_sends_it_back(api):
    assert api.call("POST", "/api/settings", {"remote_access": True})[0] == 400                                  # no password yet
    assert api.call("POST", "/api/settings", {"remote_access": True, "remote_password": "short"})[0] == 400
    code, body, _ = api.call("POST", "/api/settings", {"remote_access": True, "remote_password": "a long enough one"})
    assert code == 200 and body["remote_access"] is True and body["remote_password_set"] is True and "remote_pw" not in body and body["remote_running"] is False
    saved = api.app.store.settings()["remote_pw"]
    assert saved and "long enough" not in saved and srv.check_hashed("a long enough one", saved)                 # only the hash is on disk
    text = json.dumps(api.call("GET", "/api/settings")[1]) + json.dumps(api.call("GET", "/api/status")[1])
    assert saved not in text and "a long enough one" not in text
                                                                                                                  # whatever happens, a project's own settings never get it
    assert saved not in json.dumps(srv.clean_options({}, api.app.store.settings()))
    assert api.call("POST", "/api/settings", {"remote_access": False})[1]["remote_access"] is False
    assert api.app.store.settings()["remote_pw"] == saved                                                        # switching it off keeps the password for next time


def _remote_app(tmp_path):
    store = Store(tmp_path / "home")
    app = srv.App(store, password=srv.hash_password("my phone password"), remote=True)
    app.password_hashed = True
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return app, server, server.server_address[1]


def _request(port, method, path, host, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Host": host, **(headers or {})}
    if body is not None:
        body = json.dumps(body)
        h["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=h)
    r = conn.getresponse()
    data = r.read()
    out = (r.status, data, r.getheader("Set-Cookie"))
    conn.close()
    return out


def test_a_phone_can_reach_the_app_only_after_the_password_and_with_every_feature(tmp_path):
    app, server, port = _remote_app(tmp_path)
    try:
        status, page, _ = _request(port, "GET", "/", "192.168.1.23:8795")
        assert status == 200 and b"password" in page.lower() and app.token.encode() not in page                  # the login page, no key to the app
        status, _, cookie = _request(port, "POST", "/login", "192.168.1.23:8795", {"password": "wrong password"})
        assert status == 401 and not cookie
        status, _, cookie = _request(port, "POST", "/login", "192.168.1.23:8795", {"password": "my phone password"})
        assert status == 200 and cookie.startswith(srv.COOKIE + "=")
        status, page, _ = _request(port, "GET", "/", "192.168.1.23:8795", headers={"Cookie": cookie.split(";")[0]})
        assert status == 200 and app.token.encode() in page                                                      # signed in: the page carries the key
        status, body, _ = _request(port, "GET", "/api/status", "192.168.1.23:8795", headers={"Cookie": cookie.split(";")[0], "X-Token": app.token})
        info = json.loads(body)
        assert status == 200 and info["remote"] is True and info["public"] is False and info["streams"] is True    # nothing is switched off for a phone
        assert _request(port, "GET", "/api/status", "192.168.1.23:8795", headers={"X-Token": app.token})[0] in (401, 403)      # the key alone is not enough
    finally:
        server.shutdown()


def test_without_remote_mode_only_this_computer_may_use_the_app(api):
    status, _, _ = _request(api.port, "GET", "/", "192.168.1.23:8795")
    assert status == 403                                                                                          # a stranger's address is refused
    assert _request(api.port, "GET", "/", "127.0.0.1:8795")[0] == 200


def test_the_addresses_to_type_on_a_phone_and_the_drive_suggestion(tmp_path, monkeypatch):
    found = srv.my_addresses(8795)
    assert all(a.startswith("http://") and a.endswith(":8795/") and "127.0.0.1" not in a for a in found)
    (tmp_path / "My Drive").mkdir()
    monkeypatch.setattr(srv.Path, "home", classmethod(lambda cls: tmp_path))
    suggestion = srv.drive_folder_suggestion()
    assert suggestion.endswith("WantedClip clips") and "My Drive" in suggestion
