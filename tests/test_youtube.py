"""Connecting a YouTube channel and uploading clips, against a fake Google that speaks the real protocols."""
import base64
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from wantedclip import promo

from wantedclip import ytupload as yt
from wantedclip.ytupload import Account, Endpoints, UploadQueue, YouTubeError

CLIENT = {"installed": {"client_id": "cid.apps.googleusercontent.com", "client_secret": "sec", "project_id": "p"}}


class FakeGoogle:
    """The few Google addresses the app uses: sign-in token swap, channel lookup, and YouTube's resumable upload."""

    def __init__(self):
        self.challenge = ""
        self.insert_body = None
        self.insert_headers = {}
        self.buf = bytearray()
        self.total = 0
        self.fail = []                   # a status per chunk request, popped in order: 503 = refuse, ("store", 503) = keep the bytes but fail
        self.queries = 0
        self.chunks = 0
        self.final_privacy = None        # what YouTube says the video ended up as
        self.refresh_calls = 0
        self.revoked = False
        self.channels = [{"id": "UC123", "snippet": {"title": "WantedNews", "customUrl": "@thewantednews"}}]
        self.scope = " ".join(yt.SCOPES)
        self.insert_error = None         # (status, json) to answer the first request of an upload with
        self.expired_tokens = set()
        self.delay = 0                   # seconds each piece takes (to watch a progress bar)

        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj=None, headers=None):
                body = json.dumps(obj).encode() if obj is not None else b""
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def do_POST(self):
                path = urllib.parse.urlsplit(self.path).path
                data = self._read()
                if path == "/token":
                    f = {k: v[0] for k, v in urllib.parse.parse_qs(data.decode()).items()}
                    assert f["client_id"] == CLIENT["installed"]["client_id"] and f["client_secret"] == "sec"
                    if f["grant_type"] == "authorization_code":
                        digest = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                        if f["code"] != "good-code" or digest != outer.challenge:
                            return self._send(400, {"error": "invalid_grant", "error_description": "Bad code"})
                        return self._send(200, {"access_token": "at-0", "expires_in": 3600, "refresh_token": "rt-1",
                                                "scope": outer.scope, "token_type": "Bearer"})
                    outer.refresh_calls += 1
                    if f["refresh_token"] != "rt-1" or outer.revoked:
                        return self._send(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
                    return self._send(200, {"access_token": f"at-{outer.refresh_calls}", "expires_in": 3600})
                if path == "/revoke":
                    outer.revoked = True
                    return self._send(200, {})
                if path == "/upload":
                    if self.headers.get("Authorization") in {f"Bearer {t}" for t in outer.expired_tokens}:
                        return self._send(401, {"error": {"code": 401, "message": "Invalid Credentials", "errors": [{"reason": "authError"}]}})
                    outer.insert_body = json.loads(data)
                    outer.insert_headers = {k.lower(): v for k, v in self.headers.items()}
                    if outer.insert_error:
                        code, obj = outer.insert_error
                        return self._send(code, obj)
                    outer.buf = bytearray()
                    outer.total = int(self.headers["X-Upload-Content-Length"])
                    return self._send(200, {}, {"Location": f"http://127.0.0.1:{outer.port}/session/abc"})
                self._send(404, {})

            def do_GET(self):
                if urllib.parse.urlsplit(self.path).path == "/channels":
                    if self.headers.get("Authorization", "").split(" ")[-1] in outer.expired_tokens:
                        return self._send(401, {"error": {"code": 401, "message": "x", "errors": [{"reason": "authError"}]}})
                    return self._send(200, {"items": outer.channels})
                self._send(404, {})

            def do_PUT(self):
                data = self._read()
                time.sleep(outer.delay)
                m = re.fullmatch(r"bytes (?:(\d+)-(\d+)|\*)/(\d+)", self.headers["Content-Range"])
                if m.group(1) is None:                                  # "how much do you have?"
                    outer.queries += 1
                    return self._range()
                outer.chunks += 1
                a, b = int(m.group(1)), int(m.group(2))
                step = outer.fail.pop(0) if outer.fail else None
                if step == 503:
                    return self._send(503, {"error": {"code": 503, "message": "Backend Error", "errors": [{"reason": "backendError"}]}})
                assert a == len(outer.buf), f"chunk starts at {a} but the server has {len(outer.buf)}"
                assert len(data) == b - a + 1
                outer.buf += data
                if isinstance(step, tuple):
                    return self._send(step[1], {})
                if len(outer.buf) == outer.total:
                    return self._send(200, {"id": "vid123", "status": {"privacyStatus": outer.final_privacy or outer.insert_body["status"]["privacyStatus"],
                                                                      "uploadStatus": "uploaded"}})
                self._range()

            def _range(self):
                self._send(308, None, {"Range": f"bytes=0-{len(outer.buf) - 1}"} if outer.buf else {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def endpoints(self):
        return Endpoints(auth=self.base + "/auth", token=self.base + "/token", revoke=self.base + "/revoke",
                         channels=self.base + "/channels", upload=self.base + "/upload")

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def google():
    g = FakeGoogle()
    yield g
    g.stop()


@pytest.fixture
def account(tmp_path, google):
    a = Account(tmp_path / "yt", google.endpoints())
    a.save_client(json.dumps(CLIENT))
    return a


def sign_in(account, google, code="good-code", state=None, wait=True):
    url = account.connect(open_browser=False)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
    google.challenge = q["code_challenge"]
    hit = f"{q['redirect_uri']}?code={code}&state={state or q['state']}"
    try:
        with urllib.request.urlopen(hit, timeout=10) as r:
            r.read()
    except OSError:
        pass
    if wait:
        end = time.time() + 10
        while time.time() < end and account.status()["connecting"]:
            time.sleep(0.02)
    return q


def make_video(tmp_path, size=700_000):
    f = tmp_path / "clip_01.mp4"
    f.write_bytes(os.urandom(size))
    return f


FIELDS = {"title": "GTA 6 Trailer 2: Cops unite", "description": "Cops <join> forces.\n\nSubscribe for more.", "hashtags": ["#gta6", "#shorts"],
          "tags": ["gta 6", "shorts", "rockstar"]}


# ----------------------------------------------------------------------------- the key file

def test_the_key_file_must_be_a_desktop_key(tmp_path):
    a = Account(tmp_path / "yt")
    for text, word in (("not json", "key file"), ("[1]", "key file"), (json.dumps({"web": {"client_id": "x", "client_secret": "y"}}), "Desktop"),
                       (json.dumps({"type": "service_account"}), "service-account"), (json.dumps({"installed": {"client_id": "x"}}), "key file")):
        with pytest.raises(YouTubeError) as e:
            a.save_client(text)
        assert word in str(e.value)
    assert not a.status()["client"]
    a.save_client(json.dumps(CLIENT))
    assert a.status()["client"] and not a.status()["connected"]


def test_the_saved_key_and_login_are_private_files(tmp_path, google):
    a = Account(tmp_path / "yt", google.endpoints())
    a.save_client(json.dumps(CLIENT))
    sign_in(a, google)
    assert a.status()["connected"]
    if sys.platform != "win32":
        for name in ("client.json", "token.json"):
            assert (tmp_path / "yt" / name).stat().st_mode & 0o077 == 0
    assert json.loads((tmp_path / "yt" / "client.json").read_text()) == {"client_id": CLIENT["installed"]["client_id"], "client_secret": "sec"}


# ----------------------------------------------------------------------------- signing in

def test_connecting_a_channel(account, google):
    q = sign_in(account, google)
    assert q["scope"].split() == list(yt.SCOPES) and q["code_challenge_method"] == "S256" and q["access_type"] == "offline"
    assert q["redirect_uri"].startswith("http://127.0.0.1:")
    st = account.status()
    assert st["connected"] and not st["connecting"] and st["error"] == ""
    assert st["channel"] == {"id": "UC123", "title": "WantedNews", "handle": "@thewantednews"}


def test_a_stranger_on_the_sign_in_page_cannot_connect_anything(account, google):
    sign_in(account, google, state="wrong-state", wait=False)
    time.sleep(0.4)
    st = account.status()
    assert st["connecting"] and not st["connected"]
    account.cancel_connect()


def test_a_wrong_code_is_explained(account, google):
    sign_in(account, google, code="bad-code")
    st = account.status()
    assert not st["connected"] and "no longer accepts" in st["error"]


def test_saying_no_on_googles_page(account, google):
    url = account.connect(open_browser=False)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
    urllib.request.urlopen(f"{q['redirect_uri']}?error=access_denied&state={q['state']}", timeout=10).read()
    end = time.time() + 5
    while time.time() < end and account.status()["connecting"]:
        time.sleep(0.02)
    st = account.status()
    assert not st["connected"] and "Test users" in st["error"]


def test_the_upload_permission_must_be_ticked(account, google):
    google.scope = yt.SCOPES[1]
    sign_in(account, google)
    st = account.status()
    assert not st["connected"] and "tick" in st["error"]


def test_an_account_without_a_channel(account, google):
    google.channels = []
    sign_in(account, google)
    assert "no YouTube channel" in account.status()["error"] and not account.status()["connected"]


def test_the_login_refreshes_itself_and_can_be_removed(account, google):
    sign_in(account, google)
    assert account.access_token() == "at-0" and google.refresh_calls == 0
    now = time.time()
    account.clock = lambda: now + 7200
    assert account.access_token() == "at-1"
    assert account.access_token() == "at-1"                      # fresh again: no second refresh
    assert google.refresh_calls == 1
    account.disconnect()
    assert not account.status()["connected"] and google.revoked
    with pytest.raises(YouTubeError) as e:
        account.access_token()
    assert e.value.code == "reconnect"


def test_a_revoked_login_says_to_connect_again(account, google):
    sign_in(account, google)
    account.clock = lambda: time.time() + 7200
    google.revoked = True
    with pytest.raises(YouTubeError) as e:
        account.access_token()
    assert e.value.code == "reconnect" and "Connect channel" in str(e.value)


def test_a_new_key_file_drops_the_old_login(account, google):
    sign_in(account, google)
    account.save_client(json.dumps(CLIENT))
    assert account.status()["client"] and not account.status()["connected"]


# ----------------------------------------------------------------------------- what is sent

def test_the_video_details():
    m = yt.video_metadata(FIELDS, category="24", privacy="unlisted", seconds=30)
    sn, st = m["snippet"], m["status"]
    assert sn["title"] == "GTA 6 Trailer 2: Cops unite" and sn["categoryId"] == "24"
    assert "<" not in sn["description"] and ">" not in sn["description"]
    assert sn["description"].endswith("Subscribe for more.\n\n#gta6 #shorts")      # the hashtags go under the description
    assert sn["tags"] == ["gta 6", "shorts", "rockstar"]
    assert st == {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False, "embeddable": True}


def test_a_short_gets_the_shorts_hashtag_even_when_the_post_text_had_none():
    m = yt.video_metadata({**FIELDS, "hashtags": ["#gta6"]}, seconds=30)
    assert m["snippet"]["description"].endswith("#shorts #gta6")


def test_a_long_video_is_not_marked_as_a_short():
    m = yt.video_metadata({**FIELDS, "hashtags": ["#gta6"]}, seconds=600)
    assert "#shorts" not in m["snippet"]["description"]


def test_scheduling_makes_it_private_until_then():
    m = yt.video_metadata(FIELDS, privacy="public", publish_at="2030-01-01T18:00:00Z")
    assert m["status"]["privacyStatus"] == "private" and m["status"]["publishAt"] == "2030-01-01T18:00:00Z"


def test_publish_times():
    assert yt.parse_publish_at("2030-01-01T18:00:00Z") == "2030-01-01T18:00:00Z"
    assert yt.parse_publish_at("2030-01-01T19:00:00+01:00") == "2030-01-01T18:00:00Z"
    for bad in ("tomorrow", "2001-01-01T00:00:00Z"):
        with pytest.raises(YouTubeError):
            yt.parse_publish_at(bad)


def test_clip_fields_use_the_post_text_and_fill_gaps_with_a_basic_version():
    clip = {"start": 1.0, "end": 9.0, "title": "Cops unite", "hook": "They join forces",
            "post": {"title": "GTA 6 Trailer 2: Cops unite", "description": "Cops join forces.", "hashtags": ["#gta6"], "ai": True, "for_title": "Cops unite"}}
    f = yt.clip_fields(clip, "GTA 6 Trailer 2", [], "gta 6, rockstar")
    assert f["title"] == "GTA 6 Trailer 2: Cops unite" and f["description"] == "Cops join forces." and f["hashtags"] == ["#gta6"]
    assert f["tags"][0] == "shorts" and "gta 6" in f["tags"]               # the post had no tags: the basic ones fill in
    assert f["basic"] is False
    bare = yt.clip_fields({"start": 0, "end": 5, "title": "Cops unite", "hook": ""}, "GTA 6 Trailer 2", [], "gta 6")
    assert bare["title"].endswith("Cops unite") and bare["description"] and bare["basic"] is True


def test_renaming_a_clip_beats_an_old_post_title():
    clip = {"start": 0, "end": 5, "title": "New name", "hook": "", "post": {"title": "Old post title", "description": "d", "hashtags": ["#a1"], "for_title": "Old name"}}
    assert yt.clip_fields(clip)["title"] == "New name"
    clip["post"]["title_locked"] = True
    assert yt.clip_fields(clip)["title"] == "Old post title"


# ----------------------------------------------------------------------------- uploading

def test_an_upload_arrives_whole_with_its_details(account, google, tmp_path):
    sign_in(account, google)
    f = make_video(tmp_path, 700_000)
    meta = yt.video_metadata(FIELDS, privacy="private", seconds=20)
    seen = []
    video = yt.upload_video(account, f, meta, progress=lambda s, t: seen.append((s, t)), chunk=256 * 1024)
    assert video["id"] == "vid123"
    assert bytes(google.buf) == f.read_bytes() and google.chunks == 3
    assert google.insert_body == meta
    assert google.insert_headers["authorization"] == "Bearer at-0" and google.insert_headers["x-upload-content-type"] == "video/mp4"
    assert seen[0] == (0, 700_000) and [s for s, _ in seen] == sorted(s for s, _ in seen) and seen[-1][0] < 700_000


def test_a_small_clip_goes_in_one_piece(account, google, tmp_path):
    sign_in(account, google)
    f = make_video(tmp_path, 40_000)
    yt.upload_video(account, f, yt.video_metadata(FIELDS))
    assert google.chunks == 1 and bytes(google.buf) == f.read_bytes()


def test_a_dropped_chunk_is_resent(account, google, tmp_path):
    sign_in(account, google)
    f = make_video(tmp_path, 700_000)
    google.fail = [None, 503]                                   # the second piece is refused once
    sleeps = []
    yt.upload_video(account, f, yt.video_metadata(FIELDS), chunk=256 * 1024, sleep=sleeps.append)
    assert bytes(google.buf) == f.read_bytes() and sleeps == [2] and google.queries == 1


def test_a_chunk_that_arrived_but_was_not_acknowledged_is_not_sent_twice(account, google, tmp_path):
    sign_in(account, google)
    f = make_video(tmp_path, 700_000)
    google.fail = [None, ("store", 503)]
    yt.upload_video(account, f, yt.video_metadata(FIELDS), chunk=256 * 1024, sleep=lambda s: None)
    assert bytes(google.buf) == f.read_bytes() and google.queries == 1 and google.chunks == 3


def test_giving_up_after_many_failures(account, google, tmp_path):
    sign_in(account, google)
    google.fail = [503] * 40
    with pytest.raises(YouTubeError) as e:
        yt.upload_video(account, make_video(tmp_path, 40_000), yt.video_metadata(FIELDS), sleep=lambda s: None, retries=2)
    assert e.value.code == "other" and "YouTube said no (503)" in str(e.value)


def test_an_expired_token_is_refreshed_and_the_upload_goes_on(account, google, tmp_path):
    sign_in(account, google)
    google.expired_tokens = {"at-0"}
    f = make_video(tmp_path, 40_000)
    yt.upload_video(account, f, yt.video_metadata(FIELDS))
    assert google.insert_headers["authorization"] == "Bearer at-1" and bytes(google.buf) == f.read_bytes()


def test_cancelling_between_pieces(account, google, tmp_path):
    sign_in(account, google)
    calls = []
    with pytest.raises(YouTubeError) as e:
        yt.upload_video(account, make_video(tmp_path, 700_000), yt.video_metadata(FIELDS), chunk=256 * 1024,
                        progress=lambda s, t: calls.append(s), cancelled=lambda: len(calls) >= 2)
    assert e.value.code == "cancelled"


QUOTA = (403, {"error": {"code": 403, "message": "The request cannot be completed because you have exceeded your quota.", "errors": [{"reason": "quotaExceeded"}]}})


@pytest.mark.parametrize("answer,code,word", [
    (QUOTA, "quota", "allowance"),
    ((403, {"error": {"code": 403, "message": "x", "errors": [{"reason": "uploadLimitExceeded"}]}}), "limit", "upload limit"),
    ((403, {"error": {"code": 403, "message": "YouTube Data API v3 has not been used in project 1 before or it is disabled.", "errors": [{"reason": "accessNotConfigured"}]}}), "setup", "Enable"),
    ((403, {"error": {"code": 403, "message": "Insufficient Permission", "errors": [{"reason": "insufficientPermissions"}]}}), "reconnect", "permission"),
    ((400, {"error": {"code": 400, "message": "The request metadata specifies an invalid or empty video title.", "errors": [{"reason": "invalidTitle"}]}}), "bad", "title"),
    ((403, {"error": {"code": 403, "message": "Unauthorized", "errors": [{"reason": "youtubeSignupRequired"}]}}), "nochannel", "no YouTube channel"),
])
def test_what_google_says_in_plain_words(account, google, tmp_path, answer, code, word):
    sign_in(account, google)
    google.insert_error = answer
    with pytest.raises(YouTubeError) as e:
        yt.upload_video(account, make_video(tmp_path, 40_000), yt.video_metadata(FIELDS))
    assert e.value.code == code and word in str(e.value)


# ----------------------------------------------------------------------------- the queue

def finish(q):
    assert q.wait(30)


def test_the_queue_uploads_one_after_another_and_reports(account, google, tmp_path):
    sign_in(account, google)
    done = []
    q = UploadQueue(account, on_done=lambda job, video: done.append((job["uid"], video["id"], job["privacy"], job["restricted"])))
    q.chunk = 256 * 1024
    f = make_video(tmp_path, 400_000)
    q.submit("abc", 1, f, yt.video_metadata(FIELDS, privacy="private"))
    q.submit("abc", 2, f, yt.video_metadata(FIELDS, privacy="private"))
    finish(q)
    st = q.states("abc")
    assert [s["state"] for s in st] == ["done", "done"] and st[0]["video_id"] == "vid123" and st[0]["sent"] == st[0]["total"]
    assert done == [(1, "vid123", "private", False), (2, "vid123", "private", False)]
    assert q.states("other") == [] and not any(k.startswith("_") for k in st[0])


def test_youtube_keeping_a_video_private_is_noticed(account, google, tmp_path):
    sign_in(account, google)
    google.final_privacy = "private"                            # an unaudited Google project: YouTube locks the video
    q = UploadQueue(account)
    q.submit("abc", 1, make_video(tmp_path, 40_000), yt.video_metadata(FIELDS, privacy="public"))
    finish(q)
    st = q.states()[0]
    assert st["state"] == "done" and st["privacy"] == "private" and st["asked"] == "public" and st["restricted"] is True


def test_a_used_up_quota_stops_the_whole_batch(account, google, tmp_path):
    sign_in(account, google)
    google.insert_error = QUOTA
    q = UploadQueue(account)
    f = make_video(tmp_path, 40_000)
    for uid in (1, 2, 3):
        q.submit("abc", uid, f, yt.video_metadata(FIELDS))
    finish(q)
    st = q.states()
    assert [s["state"] for s in st] == ["error"] * 3 and st[0]["error_code"] == "quota" and st[2]["error"].startswith("Not tried:")


def test_a_failed_clip_does_not_stop_the_next(account, google, tmp_path):
    sign_in(account, google)
    q = UploadQueue(account)
    q.sleep = lambda s: None
    f = make_video(tmp_path, 40_000)
    q.submit("abc", 1, tmp_path / "missing.mp4", yt.video_metadata(FIELDS))     # a file that isn't there
    q.submit("abc", 2, f, yt.video_metadata(FIELDS))
    finish(q)
    st = q.states()
    assert st[0]["state"] == "error" and st[1]["state"] == "done"


def test_cancelling_queued_uploads(account, google, tmp_path):
    sign_in(account, google)
    q = UploadQueue(account)
    gate = threading.Event()
    real = yt.upload_video

    def slow(*a, **k):
        gate.wait(5)
        return real(*a, **k)
    yt.upload_video, f = slow, make_video(tmp_path, 40_000)
    try:
        q.submit("abc", 1, f, yt.video_metadata(FIELDS))
        q.submit("abc", 2, f, yt.video_metadata(FIELDS))
        time.sleep(0.2)
        assert q.busy("abc", 2) and q.cancel("abc", 2) == 1
        gate.set()
        finish(q)
    finally:
        yt.upload_video = real
    assert [s["state"] for s in q.states()] == ["done", "error"] and q.states()[1]["error"] == "Cancelled."


def test_uploading_the_same_clip_again_replaces_its_row(account, google, tmp_path):
    sign_in(account, google)
    q = UploadQueue(account)
    f = make_video(tmp_path, 40_000)
    q.submit("abc", 1, f, yt.video_metadata(FIELDS))
    finish(q)
    q.submit("abc", 1, f, yt.video_metadata(FIELDS))
    finish(q)
    assert len(q.states()) == 1


# ----------------------------------------------------------------------------- inside the app

from wantedclip.gui import server as srv  # noqa: E402
from wantedclip.gui.store import DEFAULTS, Store  # noqa: E402


@pytest.fixture
def app_api(tmp_path, google, monkeypatch):
    opened = []
    monkeypatch.setattr(yt.webbrowser, "open", lambda url: opened.append(url) or True)
    store = Store(tmp_path / "home")
    app = srv.App(store)
    app.youtube.endpoints = google.endpoints()
    app.uploads.chunk = 256 * 1024
    app.uploads.sleep = lambda s: None
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    class Client:
        def call(self, method, path, body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                         headers={"X-Token": app.token, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

    c = Client()
    c.app, c.store, c.opened = app, store, opened
    yield c
    server.shutdown()


def make_project(c, n_ready=2, extra=0):
    export = {k: v for k, v in DEFAULTS.items() if k != "groq_key"}
    p = c.store.create(title="GTA 6 Trailer 2", source=None, url=None, settings={}, export=export)
    pid = p["id"]
    clips = []
    for i in range(n_ready + extra):
        ready = i < n_ready
        name = f"clip_{i + 1:02d}_x.mp4"
        if ready:
            (c.store.dir(pid) / name).write_bytes(os.urandom(30_000))
        clips.append({"start": 10.0 * i, "end": 10.0 * i + 8, "score": 80, "title": f"Moment {i + 1}", "hook": "", "reason": "", "scores": {},
                      "scorer": "basic", "render": "done" if ready else "none", "pct": 0, "file": name if ready else None, "layout": "face",
                      "error": "", "uid": i + 1})
    c.store.update(pid, lambda q: q["clips"].extend(clips))
    return pid


def connect_in_app(c, google):
    assert c.call("POST", "/api/youtube/client", {"json": json.dumps(CLIENT)})[0] == 200
    code, st = c.call("POST", "/api/youtube/connect", {})
    assert code == 200 and st["url"] == c.opened[-1] and st["connecting"]
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(st["url"]).query).items()}
    google.challenge = q["code_challenge"]
    urllib.request.urlopen(f"{q['redirect_uri']}?code=good-code&state={q['state']}", timeout=10).read()
    end = time.time() + 10
    while time.time() < end:
        st = c.call("GET", "/api/youtube")[1]
        if st["connected"]:
            return st
        time.sleep(0.05)
    raise AssertionError(st)


def test_the_website_version_never_touches_youtube(tmp_path):
    app = srv.App(Store(tmp_path / "home"), password="pw", public=True)
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/youtube", headers={"X-Token": app.token, "Cookie": f"{srv.COOKIE}={app.make_session()}"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 403
    finally:
        server.shutdown()


def test_connecting_through_the_app(app_api, google):
    c = app_api
    st = c.call("GET", "/api/youtube")[1]
    assert st["client"] is False and st["connected"] is False and st["categories"]["20"] == "Gaming"
    code, err = c.call("POST", "/api/youtube/client", {"json": "nonsense"})
    assert code == 400 and "key file" in err["error"]
    assert c.call("POST", "/api/youtube/connect", {})[0] == 400            # no key file yet
    st = connect_in_app(c, google)
    assert st["channel"]["title"] == "WantedNews"
    assert c.call("POST", "/api/youtube/prefs", {"privacy": "unlisted", "category": "24"})[1]["prefs"] == {"privacy": "unlisted", "category": "24"}
    assert c.call("POST", "/api/youtube/prefs", {"privacy": "everyone", "category": "x"})[1]["prefs"] == {"privacy": "unlisted", "category": "24"}
    st = c.call("POST", "/api/youtube/disconnect", {})[1]
    assert st["connected"] is False and st["client"] is True
    st = c.call("DELETE", "/api/youtube/client")[1]
    assert st["client"] is False


def test_the_secret_files_are_never_sent_to_the_page(app_api, google):
    connect_in_app(app_api, google)
    text = json.dumps(app_api.call("GET", "/api/youtube")[1]) + json.dumps(app_api.call("GET", "/api/settings")[1])
    assert "rt-1" not in text and "at-0" not in text and '"sec"' not in text and "client_secret" not in text


def test_the_plan_shows_what_will_be_sent(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=2, extra=1)
    connect_in_app(c, google)
    plan = c.call("GET", f"/api/projects/{pid}/youtube")[1]
    assert [x["ready"] for x in plan["clips"]] == [True, True, False]
    first = plan["clips"][0]
    assert first["title"].startswith("GTA 6 Trailer 2") and "#shorts" in first["description"] and first["basic"] is True
    assert "gta 6" in first["tags"]


def test_uploading_from_the_app_saves_where_it_went(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=2, extra=1)
    connect_in_app(c, google)
    c.store.update(pid, lambda q: q["clips"][0].update(post={"title": "GTA 6 Trailer 2: Cops unite", "description": "Cops join forces.", "hashtags": ["#gta6"],
                                                             "tags": ["gta 6", "cops"], "platform": "shorts", "ai": True, "for_title": "Moment 1"}))
    code, r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}, {"idx": 1}, {"idx": 2}, {"idx": 9}], "privacy": "private", "category": "24"})
    assert code == 200 and r["queued"] == 2 and [s["idx"] for s in r["skipped"]] == [2] and "isn't exported" in r["skipped"][0]["reason"]
    assert c.app.uploads.wait(30)
    sent = google.insert_body
    assert sent["snippet"]["categoryId"] == "24" and sent["status"]["privacyStatus"] == "private"
    p = c.call("GET", f"/api/projects/{pid}")[1]
    y = p["clips"][0]["youtube"]
    assert y["id"] == "vid123" and y["privacy"] == "private" and y["restricted"] is False and y["channel"] == "WantedNews"
    assert y["url"] == "https://www.youtube.com/shorts/vid123" and y["studio"].endswith("/video/vid123/edit")
    assert "youtube" in p["clips"][1] and "youtube" not in p["clips"][2]
    plan = c.call("GET", f"/api/projects/{pid}/youtube")[1]
    assert plan["clips"][0]["state"]["state"] == "done" and plan["clips"][0]["youtube"]["id"] == "vid123"
    # not twice by accident
    code, r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})
    assert code == 200 and r["queued"] == 0 and "already on YouTube" in r["skipped"][0]["reason"]
    code, r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "again": True})
    assert r["queued"] == 1
    assert c.app.uploads.wait(30)


def test_the_first_clips_post_text_is_what_youtube_receives(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=1)
    connect_in_app(c, google)
    c.store.update(pid, lambda q: q["clips"][0].update(post={"title": "GTA 6 Trailer 2: Cops unite", "description": "Cops join forces.", "hashtags": ["#gta6"],
                                                             "tags": ["gta 6", "cops"], "platform": "shorts", "ai": True, "for_title": "Moment 1"}))
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})[0] == 200
    assert c.app.uploads.wait(30)
    sn = google.insert_body["snippet"]
    assert sn["title"] == "GTA 6 Trailer 2: Cops unite" and sn["tags"] == ["gta 6", "cops"]
    assert sn["description"] == "Cops join forces.\n\n" + promo.CREDIT_LINE + "\n\n#shorts #gta6"                 # the line about the channel ends the description (on unless switched off in Settings)
    c.app.store.save_settings({"credit_line": False})
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "again": True})[0] == 200
    assert c.app.uploads.wait(30)
    assert google.insert_body["snippet"]["description"] == "Cops join forces.\n\n#shorts #gta6"                   # switched off: as it was written


def test_a_locked_private_upload_is_remembered_on_the_clip(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=1)
    connect_in_app(c, google)
    google.final_privacy = "private"
    c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "privacy": "public"})
    assert c.app.uploads.wait(30)
    y = c.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["youtube"]
    assert y["restricted"] is True and y["privacy"] == "private" and y["asked"] == "public"


def test_scheduling_from_the_app(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=2)
    connect_in_app(c, google)
    code, err = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0, "publish_at": "2001-01-01T00:00:00Z"}]})
    assert code == 400 and "already passed" in err["error"]
    items = [{"idx": 0, "publish_at": "2031-05-01T18:00:00Z"}, {"idx": 1, "publish_at": "2031-05-02T18:00:00Z"}]
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": items, "privacy": "public"})[1]["queued"] == 2
    assert c.app.uploads.wait(30)
    assert google.insert_body["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "embeddable": True, "publishAt": "2031-05-02T18:00:00Z"}
    ys = [x["youtube"] for x in c.call("GET", f"/api/projects/{pid}")[1]["clips"]]
    assert [y["publish_at"] for y in ys] == ["2031-05-01T18:00:00Z", "2031-05-02T18:00:00Z"]


def test_uploading_needs_a_connected_channel_and_a_choice(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=1)
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})[0] == 400
    connect_in_app(c, google)
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": []})[0] == 400
    assert c.call("POST", f"/api/projects/{pid}/youtube", {})[0] == 400


def test_a_clip_file_outside_its_folder_is_never_uploaded(app_api, google, tmp_path):
    c = app_api
    pid = make_project(c, n_ready=1)
    connect_in_app(c, google)
    (tmp_path / "secret.mp4").write_bytes(b"x" * 1000)
    c.store.update(pid, lambda q: q["clips"][0].update(file="../../../secret.mp4"))
    r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})[1]
    assert r["queued"] == 0 and "isn't exported" in r["skipped"][0]["reason"]


def test_cancelling_from_the_app(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=1)
    connect_in_app(c, google)
    google.insert_error = QUOTA
    c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})
    assert c.app.uploads.wait(30)
    st = c.call("GET", "/api/youtube")[1]["uploads"][0]
    assert st["state"] == "error" and st["error_code"] == "quota"
    assert "youtube" not in c.call("GET", f"/api/projects/{pid}")[1]["clips"][0]
    assert c.call("POST", "/api/youtube/cancel", {"pid": pid, "uid": 1})[0] == 200


def test_a_title_never_carries_hashtags_and_a_post_never_has_more_than_three(tmp_path):
    from wantedclip import ytupload as yt
    meta = yt.video_metadata({"title": "TGG: First Looks at GTA #tgg #gamingchat #gta #shorts #viral #new", "description": "A clip.",
                              "hashtags": ["#tgg", "#gamingchat", "#gta", "#viral", "#new", "#shorts"], "tags": ["gta 6"]}, seconds=45)
    assert meta["snippet"]["title"] == "TGG: First Looks at GTA"
    assert meta["snippet"]["description"].count("#") == 3 and "#shorts" in meta["snippet"]["description"]            # #shorts first: it is what marks a Short
    assert yt.video_metadata({"title": "#viral #new", "description": ""}, seconds=45)["snippet"]["title"] == "Clip"
    long = yt.video_metadata({"title": "A long one", "description": "d", "hashtags": ["#alpha", "#bravo", "#charlie", "#delta"]}, seconds=600)
    assert long["snippet"]["description"].count("#") == 3 and "#shorts" not in long["snippet"]["description"]


def test_a_stream_clip_credits_the_streamer_once():
    from wantedclip import ytupload as yt
    clip = {"title": "TGG: He did it", "hook": "He did it", "start": 0.0, "end": 30.0, "post": {"title": "He did it", "description": "A great moment.", "hashtags": ["#gta6"], "tags": []}}
    one = yt.clip_fields(clip, "TGG (part 2)", [], "", streamer="TGG")
    assert one["description"].endswith("Clip from TGG's live stream. Go and watch them live.")
    again = yt.clip_fields({**clip, "post": {**clip["post"], "description": one["description"]}}, "TGG", [], "", streamer="TGG")
    assert again["description"].count("live stream") == 1                                                          # not added a second time
    assert "live stream" not in yt.clip_fields(clip, "my video", [], "")["description"]                           # a video of your own is not credited to anyone


def test_switching_to_a_new_channel_lets_clips_be_posted_again_and_the_old_ones_say_where_they_went(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=2, extra=0)
    connect_in_app(c, google)
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "privacy": "private"})[1]["queued"] == 1
    assert c.app.uploads.wait(30)
    assert c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})[1]["queued"] == 0                          # same channel: not twice by accident
    token = c.app.youtube._read("token.json")
    token["channel"] = {**(token.get("channel") or {}), "title": "A Brand New Channel"}                                          # you connected another channel
    c.app.youtube._write("token.json", token)
    plan = c.call("GET", f"/api/projects/{pid}/youtube")[1]["clips"][0]
    assert plan["youtube"] is None and plan["other_channel"] == "WantedNews"                                                      # shown as not posted here
    r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "privacy": "private"})[1]
    assert r["queued"] == 1 and r["skipped"] == []                                                                                # and it can go to the new channel
    assert c.app.uploads.wait(30)


def test_a_sign_in_can_be_finished_from_the_pasted_address_when_the_browser_is_on_another_device(app_api, google):
    c = app_api
    assert c.call("POST", "/api/youtube/client", {"json": json.dumps(CLIENT)})[0] == 200
    assert c.call("POST", "/api/youtube/finish", {"url": "http://127.0.0.1:1/?code=x&state=y"})[0] == 400          # nothing to finish yet
    st = c.call("POST", "/api/youtube/connect", {})[1]
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(st["url"]).query).items()}
    google.challenge = q["code_challenge"]
    mine = f"{q['redirect_uri']}?state={q['state']}&code=good-code&scope=x"                                           # what the phone's address bar shows
    code, err = c.call("POST", "/api/youtube/finish", {"url": f"{q['redirect_uri']}?state=somebody-else&code=good-code"})
    assert code == 400 and "different sign-in" in err["error"]
    code, err = c.call("POST", "/api/youtube/finish", {"url": f"{q['redirect_uri']}?state={q['state']}"})
    assert code == 400 and "no code" in err["error"].lower()
    code, st = c.call("POST", "/api/youtube/finish", {"url": f"  {mine}  "})
    assert code == 200 and st["connected"] is True and st["channel"]["title"] == "WantedNews" and not st["connecting"]
    assert c.call("POST", "/api/youtube/finish", {"url": mine})[0] == 400                                           # it can only be used once


def test_a_campaign_projects_upload_carries_every_rule(app_api, google):
    c = app_api
    pid = make_project(c, n_ready=1)
    connect_in_app(c, google)
    code, made = c.call("POST", "/api/campaigns", {"name": "Foltyn GTA 6", "rules": {"hashtags": ["#foltyn"], "add_text": "Clipped for Foltyn\nfoltyn.example/clips", "title_words": ["Foltyn", "GTA 6"]}})
    assert code in (200, 201), made
    cid = made["saved"]
    code, _ = c.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": cid})
    assert code == 200
    c.store.update(pid, lambda q: q["clips"][0].update(post={"title": "Cop follow #gta #gaming", "description": "Cops join forces.", "hashtags": ["#gta6"],
                                                             "tags": ["gta 6"], "platform": "shorts", "ai": True, "for_title": "Moment 1"}))
    code, r = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}]})
    assert code == 200 and r["queued"] == 1 and r["campaigns"] == ["Foltyn GTA 6"]
    assert c.app.uploads.wait(30)
    sn = google.insert_body["snippet"]
    assert sn["title"] == "Cop follow | Foltyn | GTA 6" or ("Foltyn" in sn["title"] and "GTA 6" in sn["title"])
    assert "Clipped for Foltyn" in sn["description"] and "foltyn.example/clips" in sn["description"] and "#foltyn" in sn["description"]
    assert promo.CREDIT_LINE not in sn["description"]                                  # a campaign clip carries the campaign's lines, not the app's credit
    saved = c.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["youtube"]["sent"]       # what was sent is kept on the clip, to compare with YouTube Studio
    assert saved["title"] == sn["title"] and saved["description"] == sn["description"]
