"""The website version of the app: password login and the extra safety rules."""
import http.client
import json
import shutil
import subprocess
import threading
import time

import pytest
from conftest import make_words

from wantedclip import pipeline
from wantedclip.gui import server as srv
from wantedclip.gui.store import Store

PASSWORD = "correct horse"


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {
        "language": "en", "duration": 14.0, "model": "base", "words": make_words(13)})
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = srv.App(Store(tmp_path / "home"), password=PASSWORD, public=True, max_upload_mb=1)
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    class Site:
        def __init__(self):
            self.port, self.app, self.cookie = port, app, None

        def call(self, method, path, body=None, headers=None, cookie=True, token=True, host="my-space.hf.space",
                 raw_body=None):
            h = {"Host": host, **(headers or {})}
            if cookie and self.cookie:
                h["Cookie"] = self.cookie
            if token:
                h["X-Token"] = app.token
            data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
            if data is not None:
                h["Content-Type"] = "application/json"
                h["Content-Length"] = str(len(data))
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                c.request(method, path, body=data, headers=h)
            except (BrokenPipeError, ConnectionResetError):
                pass          # the server answered (and hung up) before we finished sending a big body: read its answer
            r = c.getresponse()
            payload = r.read()
            try:
                parsed = json.loads(payload)
            except ValueError:
                parsed = payload
            return r.status, parsed, r

        def login(self, password=PASSWORD, **kw):
            code, body, resp = self.call("POST", "/login", {"password": password}, cookie=False, **kw)
            if code == 200:
                self.cookie = resp.getheader("Set-Cookie").split(";")[0]
            return code, body, resp

    s = Site()
    yield s
    server.shutdown()


# ---------------------------------------------------------------- login

def test_visitors_only_see_the_login_page(site):
    code, body, _ = site.call("GET", "/", cookie=False, token=False)
    assert code == 200 and b"Sign in" in body and site.app.token.encode() not in body


def test_every_api_and_media_route_needs_the_login(site):
    for path in ("/api/projects", "/api/status", "/api/settings", "/media/0123456789/source"):
        assert site.call("GET", path, cookie=False)[0] == 401, path
    assert site.call("POST", "/api/projects", {"url": "https://x.y/z"}, cookie=False)[0] == 401
    assert site.call("POST", "/api/upload?name=a.mp4", raw_body=b"x" * 10, cookie=False)[0] == 401


def test_wrong_password_is_refused_and_right_one_signs_in(site):
    assert site.login("nope")[0] == 401
    code, _, resp = site.login()
    cookie = resp.getheader("Set-Cookie")
    assert code == 200 and "HttpOnly" in cookie and "foc_session=" in cookie
    assert site.call("GET", "/api/projects")[0] == 200
    code, body, _ = site.call("GET", "/", token=False)
    assert code == 200 and site.app.token.encode() in body                    # the real app page, not login


def test_secure_cookie_flags_when_behind_https(site):
    _, _, resp = site.login(headers={"X-Forwarded-Proto": "https"})
    cookie = resp.getheader("Set-Cookie")
    assert "Secure" in cookie and "SameSite=None" in cookie                   # needed inside Hugging Face's frame


def test_forged_or_expired_sessions_are_rejected(site):
    site.login()
    good = site.cookie
    assert site.call("GET", "/api/projects")[0] == 200
    site.cookie = "foc_session=" + good.split("=", 1)[1][:-3] + "abc"           # tampered signature
    assert site.call("GET", "/api/projects")[0] == 401
    site.cookie = "foc_session=9999999999.deadbeef"
    assert site.call("GET", "/api/projects")[0] == 401
    expired = f"{int(time.time()) - 5}"
    import hmac
    sig = hmac.new(site.app._cookie_key, expired.encode(), "sha256").hexdigest()
    site.cookie = f"foc_session={expired}.{sig}"                               # correctly signed but old
    assert site.call("GET", "/api/projects")[0] == 401


def test_the_token_is_still_required_after_login(site):
    site.login()
    assert site.call("GET", "/api/projects", token=False)[0] == 403


def test_repeated_wrong_passwords_get_locked_out(site):
    for _ in range(srv.LOGIN_TRIES):
        assert site.login("wrong")[0] == 401
    code, body, _ = site.login(PASSWORD)                                       # even the right one now waits
    assert code == 429 and "Too many" in body["error"]


def test_any_hostname_works_on_the_website(site):
    assert site.login(host="some-name.hf.space")[0] == 200


# ---------------------------------------------------------------- website-specific rules

def test_status_says_public_and_hides_server_paths(site):
    site.login()
    _, st, _ = site.call("GET", "/api/status")
    assert st["public"] is True and st["home"] == ""


def test_no_file_picker_or_folder_opening_on_the_website(site):
    site.login()
    code, body, _ = site.call("POST", "/api/browse", {})
    assert code == 501 and "picker" in body["error"]                          # the page falls back to uploading
    assert site.call("POST", "/api/open-folder", {})[0] == 501


def test_only_uploaded_files_can_become_projects(site, tmp_path):
    site.login()
    secret = tmp_path / "secret.txt"
    secret.write_text("not for anyone")
    code, body, _ = site.call("POST", "/api/projects", {"path": str(secret)})
    assert code == 400 and "Upload" in body["error"]
    assert site.call("POST", "/api/projects", {"path": "/etc/passwd"})[0] == 400


def test_upload_size_limit(site):
    site.login()
    assert site.call("POST", "/api/upload?name=ok.mp4", raw_body=b"x" * 1000)[0] == 200
    code, body, _ = site.call("POST", "/api/upload?name=big.mp4", raw_body=b"x" * (2 * 1024 * 1024))
    assert code == 413 and "too big" in body["error"]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_uploaded_video_goes_through_the_whole_flow(site, tmp_path):
    video = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=14",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=14", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "24k", "-crf", "40", str(video)], check=True)
    site.app.max_upload = 0                                                    # the tiny test video is fine either way
    site.login()
    _, up, _ = site.call("POST", "/api/upload?name=talk.mp4", raw_body=video.read_bytes())
    code, p, _ = site.call("POST", "/api/projects", {"path": up["path"], "title": "talk", "options": {
        "reframe": "center", "length": "short", "n": 1, "auto_render": False}})
    assert code == 201
    end = time.time() + 60
    while time.time() < end:
        _, p, _ = site.call("GET", f"/api/projects/{p['id']}")
        if p["status"] == "ready":
            break
        time.sleep(0.3)
    assert p["status"] == "ready" and p["clips"] and p["source_name"] == "talk.mp4"


# ---------------------------------------------------------------- starting up

def test_refuses_to_start_on_a_public_address_without_a_password(monkeypatch, capsys):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    with pytest.raises(SystemExit) as e:
        srv.main(["--host", "0.0.0.0", "--port", "0"])
    assert "APP_PASSWORD" in str(e.value)


def test_local_mode_has_no_login_and_no_limits(tmp_path):
    app = srv.App(Store(tmp_path / "home"))
    assert app.password is None and app.public is False and app.max_upload == 0


# ---------------------------------------------------------------- settings from the environment

def test_groq_key_from_the_environment_is_used_but_never_written_to_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_from_env")
    store = Store(tmp_path / "home")
    s = store.settings()
    assert s["groq_key"] == "gsk_from_env" and s["llm"] == "groq"
    store.save_settings({"whisper": "small"})
    assert "gsk_from_env" not in (tmp_path / "home" / "settings.json").read_text()
    store.save_settings({"llm": "none"})                                       # the user's own choice wins
    assert store.settings()["llm"] == "none"


def test_default_export_size_can_be_set_by_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("WANTEDCLIP_DEFAULT_RES", "720")
    store = Store(tmp_path / "home")
    assert store.settings()["res"] == "720"
    store.save_settings({"res": "1080"})                                       # the user's own choice wins
    assert store.settings()["res"] == "1080"
    monkeypatch.setenv("WANTEDCLIP_DEFAULT_RES", "nonsense")
    assert Store(tmp_path / "other").settings()["res"] == "1080"


# ---------------------------------------------------------------- the newer features are locked down too

NEW_ROUTES = [
    ("GET", "/api/brand"), ("GET", "/api/submit-windows"), ("POST", "/api/projects/0123456789/clips/0/submitted"), ("GET", "/api/brand/logo"), ("POST", "/api/music?name=a.mp3"), ("DELETE", "/api/music"), ("POST", "/api/music/default?id=s1"), ("POST", "/api/music/from-paths"), ("POST", "/api/music/search"), ("POST", "/api/music/from-link"), ("GET", "/media/music/s1"),
    ("POST", "/api/logo?name=a.png"), ("DELETE", "/api/logo"), ("POST", "/api/looks"), ("DELETE", "/api/looks?name=x"),
    ("POST", "/api/projects/0123456789/apply-look"), ("POST", "/api/projects/0123456789/search"),
    ("POST", "/api/projects/0123456789/find-more"), ("POST", "/api/projects/0123456789/post-text"),
    ("POST", "/api/projects/0123456789/clips/0/post"), ("GET", "/media/0123456789/clip/0/captions"),
    ("GET", "/media/0123456789/clip/0/cover"), ("GET", "/media/0123456789/zip"),
]


def test_new_routes_need_the_login_and_the_token(site):
    for method, path in NEW_ROUTES:
        assert site.call(method, path, {}, cookie=False)[0] == 401, (method, path)
    site.login()
    for method, path in NEW_ROUTES:
        assert site.call(method, path, {}, token=False)[0] == 403, (method, path)


def test_music_and_logo_uploads_respect_the_site_size_limit(site, monkeypatch):
    site.login()
    monkeypatch.setattr(srv, "MAX_LOGO", 1000)                                  # a small limit keeps the test quick
    big = b"x" * (2 * 1024 * 1024)                                              # the test site allows 1 MB
    assert site.call("POST", "/api/music?name=a.mp3", raw_body=big)[0] == 413
    assert site.call("POST", "/api/logo?name=a.png", raw_body=b"y" * 5000)[0] == 413           # logos have their own, smaller, limit
    assert site.call("POST", "/api/logo?name=a.png", raw_body=b"not a picture")[0] == 400


def test_the_downloader_is_not_offered_on_the_website(site):
    site.login()
    assert site.call("GET", "/api/downloads")[0] == 501
    assert site.call("POST", "/api/downloads", {"urls": ["https://youtu.be/a"]})[0] == 501
    for method, path in (("GET", "/api/downloads"), ("POST", "/api/downloads"), ("DELETE", "/api/downloads/0123456789"),
                         ("GET", "/media/downloads/0123456789/file")):
        assert site.call(method, path, {}, cookie=False)[0] == 401, (method, path)
