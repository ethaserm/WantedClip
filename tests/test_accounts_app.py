"""The app with accounts switched on (a fake Supabase running the real database rules behind it): nothing works until a good account is signed in, signing up
from the page, the switches and limits of the owner, the counting, and the owner's dashboard routes."""
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

import pgsupabase as pg
from fakesupabase import KEY, FakeSupabase
from test_gui import make_words, video  # noqa: F401  (the video fixture lives in test_gui.py)

from wantedclip import account as acc, licence, pipeline
from wantedclip.gui import server as srv
from wantedclip.gui.store import Store

pytestmark = pytest.mark.skipif(not pg.available(), reason="no PostgreSQL on this computer")


@pytest.fixture(scope="module")
def cluster():
    c = pg.Cluster()
    c.start()
    yield c
    c.stop()


class Page:
    """The browser's side: calls the app's own web address."""

    def __init__(self, app, port):
        self.app, self.port = app, port

    def call(self, method, path, body=None):
        h = {"X-Token": self.app.token, "Content-Type": "application/json"}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def world(cluster, tmp_path, monkeypatch):
    conn = pg.fresh_database(cluster)
    fake = FakeSupabase(conn)
    monkeypatch.setenv("WANTEDCLIP_SUPABASE_URL", fake.url)
    monkeypatch.setenv("WANTEDCLIP_SUPABASE_KEY", KEY)
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 14.0, "model": "base", "words": make_words(13)})
    monkeypatch.setattr(acc.Account, "run_forever", lambda self, first_delay=5.0: None)                       # the checks are asked for by hand here
    made = []

    def computer(name):
        monkeypatch.setattr(acc, "device_code", lambda: "code-" + name)
        app = srv.App(Store(tmp_path / name))
        app.account.device = lambda: "code-" + name
        server = srv.make_server(app, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return Page(app, server.server_address[1])

    class World:
        pass
    w = World()
    w.computer, w.conn, w.fake = computer, conn, fake
    yield w
    for s in made:
        s.shutdown()
    fake.close()
    conn.close()
    acc.set_current(None)


def test_nothing_works_until_a_good_account_is_signed_in_but_signing_in_and_updating_do(world):
    page = world.computer("pc")
    code, st = page.call("GET", "/api/status")
    assert code == 200 and st["account"]["configured"] is True and st["account"]["ok"] is False and st["account"]["code"] == "not_signed_in"
    assert st["stats"]["ask"] is False                                                     # the usage prompt is not needed: accounts count the usage
    for path in ("/api/projects", "/api/settings", "/api/clips/day", "/api/music"):
        code, body = page.call("GET", path)
        assert code == 403 and body["code"] == "account_required" and body["account"]["code"] == "not_signed_in", path
    assert page.call("GET", "/api/account")[0] == 200 and page.call("GET", "/api/update")[0] == 200            # these still answer
    code, body = page.call("POST", "/api/account/sign-up", {"email": "a@example.com", "password": "longpassword", "consent": True})
    assert code == 200 and body["ok"] is True
    assert page.call("GET", "/api/projects")[0] == 200


def test_the_sign_up_form_says_what_is_wrong(world):
    page = world.computer("pc")
    for body, word in (({"email": "x", "password": "longpassword", "consent": True}, "email address"), ({"email": "a@example.com", "password": "short", "consent": True}, "8 characters"),
                       ({"email": "a@example.com", "password": "longpassword"}, "Tick the box")):
        code, r = page.call("POST", "/api/account/sign-up", body)
        assert code == 400 and word in r["error"]
    assert page.call("POST", "/api/account/sign-in", {"email": "a@example.com", "password": "nope"})[1]["error"] == "Wrong email or password."
    page.call("POST", "/api/account/sign-up", {"email": "a@example.com", "password": "longpassword", "consent": True})
    assert page.call("POST", "/api/account/sign-out", {})[1]["signed_in"] is False
    assert page.call("GET", "/api/projects")[0] == 403
    assert page.call("POST", "/api/account/sign-in", {"email": "a@example.com", "password": "longpassword"})[1]["ok"] is True
    assert page.call("POST", "/api/account/delete", {})[0] == 400                          # deleting asks for a confirmation
    assert page.call("POST", "/api/account/delete", {"confirm": True})[1]["signed_in"] is False
    assert world.conn.execute("select count(*) from public.profiles").fetchone()[0] == 0


def test_the_owners_switch_and_limit_reach_the_app_and_the_export_check(world):
    owner, friend = world.computer("owner-pc"), world.computer("friend-pc")
    owner.call("POST", "/api/account/sign-up", {"email": "owner@example.com", "password": "longpassword", "consent": True})
    world.conn.execute("update public.profiles set is_admin = true where email = 'owner@example.com'")
    owner.call("POST", "/api/account/check", {})
    friend.call("POST", "/api/account/sign-up", {"email": "friend@example.com", "password": "longpassword", "consent": True})
    fid = str(world.conn.execute("select id from public.profiles where email = 'friend@example.com'").fetchone()[0])
    acc.set_current(friend.app.account)
    assert licence.allowed() is True
    assert owner.call("POST", "/api/admin/limit", {"user": fid, "limit": 2})[0] == 200
    licence.add_export(1)
    friend.call("POST", "/api/account/check", {})
    assert licence.allowed() is True
    licence.add_export(1)                                                                  # the second clip: the limit is reached (what is waiting counts)
    assert licence.allowed() is False and "2 clips" in licence.limit_message()
    assert owner.call("POST", "/api/admin/limit", {"user": fid, "limit": ""})[0] == 200
    friend.call("POST", "/api/account/check", {})
    assert licence.allowed() is True
    assert owner.call("POST", "/api/admin/disable", {"user": fid, "disabled": True, "reason": "not linking my channel"})[0] == 200
    code, st = friend.call("POST", "/api/account/check", {})
    assert st["ok"] is False and st["disabled"] is True
    code, body = friend.call("GET", "/api/projects")
    assert code == 403 and "not linking my channel" in body["error"] and body["account"]["code"] == "disabled"           # the whole app is shut for that account
    assert licence.allowed() is False and "not linking my channel" in licence.limit_message()
    assert owner.call("POST", "/api/admin/disable", {"user": fid, "disabled": False})[0] == 200
    friend.call("POST", "/api/account/check", {})
    assert friend.call("GET", "/api/projects")[0] == 200


def test_only_the_owner_can_open_the_dashboard_routes(world):
    owner, friend = world.computer("owner-pc"), world.computer("friend-pc")
    owner.call("POST", "/api/account/sign-up", {"email": "owner@example.com", "password": "longpassword", "consent": True})
    world.conn.execute("update public.profiles set is_admin = true where email = 'owner@example.com'")
    owner.call("POST", "/api/account/check", {})
    friend.call("POST", "/api/account/sign-up", {"email": "friend@example.com", "password": "longpassword", "consent": True})
    fid = str(world.conn.execute("select id from public.profiles where email = 'friend@example.com'").fetchone()[0])
    for method, path, body in (("GET", "/api/admin/users", None), ("POST", "/api/admin/disable", {"user": fid, "disabled": True}), ("POST", "/api/admin/limit", {"user": fid, "limit": 1}),
                               ("POST", "/api/admin/reset-device", {"user": fid}), ("GET", "/api/admin/downloads", None)):
        code, r = friend.call(method, path, body)
        assert code == 403 and "owner" in r["error"].lower(), path
    code, r = owner.call("GET", "/api/admin/users")
    assert code == 200 and {u["email"] for u in r["users"]} == {"owner@example.com", "friend@example.com"} and r["summary"]["accounts"] == 2
    assert [u["email"] for u in owner.call("GET", "/api/admin/users?search=friend")[1]["users"]] == ["friend@example.com"]
    assert owner.call("POST", "/api/admin/limit", {"user": fid, "limit": "many"})[0] == 400
    assert owner.call("POST", "/api/admin/reset-device", {"user": fid})[0] == 200
    assert world.conn.execute("select device_id from public.profiles where email = 'friend@example.com'").fetchone()[0] is None


def test_projects_and_exports_are_counted_and_the_rule_facts_are_sent(world, video, monkeypatch):
    from wantedclip import watermark
    monkeypatch.setattr(watermark, "active", lambda: True)                                  # (the test setup normally switches the mark off)
    page = world.computer("pc")
    page.call("POST", "/api/account/sign-up", {"email": "a@example.com", "password": "longpassword", "consent": True})
    page.app.store.save_settings({"credit_line": False})
    code, p = page.call("POST", "/api/projects", {"path": str(video), "title": "Talk", "options": {"reframe": "center", "length": "short", "n": 1, "auto_render": False}})
    assert code == 201
    end = time.time() + 60
    while time.time() < end and page.call("GET", f"/api/projects/{p['id']}")[1]["status"] != "ready":
        time.sleep(0.3)
    assert page.call("POST", f"/api/projects/{p['id']}/export", {"indexes": [0]})[0] == 200
    end = time.time() + 90
    while time.time() < end and page.call("GET", f"/api/projects/{p['id']}")[1]["clips"][0]["render"] != "done":
        time.sleep(0.3)
    st = page.call("POST", "/api/account/check", {})[1]
    assert st["used_month"] == 1
    assert world.conn.execute("select projects, clips_exported from public.usage_daily").fetchone() == (1, 1)
    facts = world.conn.execute("select status from public.profiles").fetchone()[0]
    assert facts["credit_line"] is False and facts["mark_on"] is True and facts["code"] == "none" and facts["os"] in ("linux", "win", "mac") and "channel" not in facts


def test_the_downloads_route_reads_the_release_counts_from_github(world, monkeypatch):
    owner = world.computer("owner-pc")
    owner.call("POST", "/api/account/sign-up", {"email": "owner@example.com", "password": "longpassword", "consent": True})
    world.conn.execute("update public.profiles set is_admin = true where email = 'owner@example.com'")
    owner.call("POST", "/api/account/check", {})
    body = json.dumps([{"tag_name": "v0.20.0", "published_at": "2026-12-03T10:00:00Z", "assets": [{"name": "WantedClip.zip", "download_count": 41}, {"name": "WantedClip-Setup.exe", "download_count": 9}, {"name": "notes.txt", "download_count": 99}]}]).encode()
    real = urllib.request.urlopen

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return body
    monkeypatch.setattr(srv.urllib.request, "urlopen", lambda req, *a, **k: Reply() if "api.github.com" in getattr(req, "full_url", str(req)) else real(req, *a, **k))
    code, r = owner.call("GET", "/api/admin/downloads")
    assert code == 200 and r["releases"] == [{"tag": "v0.20.0", "published": "2026-12-03", "files": [{"name": "WantedClip.zip", "downloads": 41}, {"name": "WantedClip-Setup.exe", "downloads": 9}]}]
