"""The app's account code (wantedclip/account.py) against a fake Supabase that runs the real database rules (supabase/schema.sql)."""
import json
import time

import pytest

import pgsupabase as pg
from fakesupabase import KEY, FakeSupabase

from wantedclip import account as acc

pytestmark = pytest.mark.skipif(not pg.available(), reason="no PostgreSQL on this computer")


@pytest.fixture(scope="module")
def cluster():
    c = pg.Cluster()
    c.start()
    yield c
    c.stop()


class World:
    """A fresh database, a fake Supabase in front of it, and any number of computers (each with its own folder and its own computer code)."""

    def __init__(self, cluster, tmp_path):
        self.conn = pg.fresh_database(cluster)
        self.fake = FakeSupabase(self.conn)
        self.tmp = tmp_path
        self.clock = [time.time()]

    def computer(self, name: str, facts=None, offline=False) -> acc.Account:
        def http(method, url, headers, body):
            import urllib.request, urllib.error
            if self.down:
                raise acc.Offline("no internet")
            req = urllib.request.Request(url, data=body, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        a = acc.Account(self.tmp / name, url=self.fake.url, key=KEY, http=http, now=lambda: self.clock[0], device=lambda: "code-" + name, status=lambda: facts or {}, version="0.20.0")
        return a

    down = False

    def make_owner(self, email="owner@example.com"):
        self.conn.execute("update public.profiles set is_admin = true where email = %s", (email,))

    def uid(self, email):
        return str(self.conn.execute("select id from public.profiles where email = %s", (email,)).fetchone()[0])


@pytest.fixture
def world(cluster, tmp_path):
    w = World(cluster, tmp_path)
    yield w
    w.fake.close()
    w.conn.close()


def test_without_accounts_set_up_nothing_is_required_and_nothing_is_counted(tmp_path):
    a = acc.Account(tmp_path, url="", key="")
    st = a.state()
    assert st["configured"] is False and st["required"] is False and st["ok"] is True and a.export_block() == ""
    a.note("clips", 5)
    assert not (tmp_path / "account_usage.json").exists()
    assert a.check_in()["ok"] is True


def test_signing_up_checks_the_form_and_then_works(world):
    pc = world.computer("pc")
    st = pc.state()
    assert st["required"] is True and st["ok"] is False and st["code"] == "not_signed_in"
    for email, pw, consent, word in (("nope", "longpassword", True, "email address"), ("a@example.com", "short", True, "8 characters"), ("a@example.com", "longpassword", False, "Tick the box")):
        with pytest.raises(acc.AccountError, match=word):
            pc.sign_up(email, pw, consent)
    st = pc.sign_up("A@Example.com", "longpassword", True)
    assert st["ok"] is True and st["email"] == "a@example.com" and st["signed_in"] is True and st["is_admin"] is False and st["limit"] is None
    row = world.conn.execute("select device_id, consent_at is not null, app_version from public.profiles where email = 'a@example.com'").fetchone()
    assert row == ("code-pc", True, "0.20.0")
    assert "password" not in json.dumps(pc._session()).lower()                            # only the login tokens are kept on the computer
    with pytest.raises(acc.AccountError, match="already has an account"):
        world.computer("pc2").sign_up("a@example.com", "longpassword", True)


def test_signing_in_and_out_and_a_wrong_password(world):
    pc = world.computer("pc")
    pc.sign_up("a@example.com", "longpassword", True)
    assert pc.sign_out()["signed_in"] is False and pc.state()["code"] == "not_signed_in"
    with pytest.raises(acc.AccountError, match="Wrong email or password"):
        pc.sign_in("a@example.com", "not-the-password")
    assert pc.sign_in("a@example.com", "longpassword")["ok"] is True


def test_usage_is_counted_on_the_computer_and_sent_with_the_check(world):
    pc = world.computer("pc", facts={"credit_line": True, "mark_on": False, "code": "none", "channel": "Tom Clips", "os": "win"})
    pc.sign_up("a@example.com", "longpassword", True)
    pc.note("projects")
    pc.note("clips", 3)
    pc.note("clips")
    pc.note("nonsense", 9)
    assert pc.state()["used_month"] == 4                                                  # what is waiting counts at once
    assert pc.check_in()["used_month"] == 4
    assert pc._pending() == {"projects": 0, "clips": 0}
    assert world.conn.execute("select projects, clips_exported from public.usage_daily").fetchone() == (1, 4)
    assert world.conn.execute("select status from public.profiles").fetchone()[0] == {"credit_line": True, "mark_on": False, "code": "none", "channel": "Tom Clips", "os": "win"}


def test_one_account_for_each_computer_both_ways(world):
    pc, laptop = world.computer("pc"), world.computer("laptop")
    pc.sign_up("a@example.com", "longpassword", True)
    st = laptop.sign_up("b@example.com", "longpassword", True)                             # a second account is fine on a computer of its own
    assert st["ok"] is True
    again = world.computer("pc")                                                           # a new account made on a computer that already has one
    st = again.sign_up("c@example.com", "longpassword", True)
    assert st["ok"] is False and st["code"] == "device_taken" and "already has an account" in st["message"]
    st = pc.sign_in("b@example.com", "longpassword")                                       # someone else's account on this computer
    assert st["ok"] is False and st["code"] == "other_device"
    pc.sign_out()
    assert pc.sign_in("a@example.com", "longpassword")["ok"] is True
    st = laptop.sign_in("a@example.com", "longpassword")                                   # nor can one account be used on two computers
    assert st["ok"] is False and st["code"] == "other_device"
    assert laptop.export_block() and "another computer" in laptop.export_block()


def test_the_owner_switches_an_account_off_and_it_stops_at_the_next_check_even_offline(world):
    owner, friend = world.computer("owner-pc"), world.computer("friend-pc")
    owner.sign_up("owner@example.com", "longpassword", True)
    world.make_owner()
    friend.sign_up("friend@example.com", "longpassword", True)
    friend.note("clips", 2)
    owner.check_in()
    assert owner.state()["is_admin"] is True and friend.export_block() == ""
    owner.admin_disable(world.uid("friend@example.com"), True, "not linking my channel")
    st = friend.check_in()
    assert st["ok"] is False and st["disabled"] is True and "not linking my channel" in st["message"]
    assert "not linking my channel" in friend.export_block()
    world.down = True                                                                      # going offline does not bring it back
    assert friend.state()["ok"] is False and friend.check_in()["ok"] is False
    world.down = False
    owner.admin_disable(world.uid("friend@example.com"), False)
    assert friend.check_in()["ok"] is True and friend.export_block() == ""
    assert world.conn.execute("select coalesce(sum(clips_exported), 0) from public.usage_daily").fetchone()[0] == 0          # nothing is counted for an account that is switched off
    friend.note("clips", 1)
    assert friend.check_in()["used_month"] == 1                                                                              # and counting carries on once it is back


def test_the_monthly_limit_is_set_by_the_owner_and_counts_what_is_waiting(world):
    owner, friend = world.computer("owner-pc"), world.computer("friend-pc")
    owner.sign_up("owner@example.com", "longpassword", True)
    world.make_owner()
    owner.check_in()
    friend.sign_up("friend@example.com", "longpassword", True)
    owner.admin_limit(world.uid("friend@example.com"), 5)
    friend.note("clips", 3)
    st = friend.check_in()
    assert st["limit"] == 5 and st["used_month"] == 3 and friend.export_block() == ""
    friend.note("clips", 2)                                                                # the fifth is not sent yet, but it counts
    assert "5 clips" in friend.export_block()
    owner.admin_limit(world.uid("friend@example.com"), None)                               # no limit again
    friend.check_in()
    assert friend.export_block() == ""


def test_no_internet_keeps_the_app_working_for_three_days_and_then_asks_to_connect(world):
    pc = world.computer("pc")
    pc.sign_up("a@example.com", "longpassword", True)
    world.down = True
    assert pc.check_in()["ok"] is True and pc.state()["offline"] is True
    world.clock[0] += 2.5 * 86400
    assert pc.state()["ok"] is True
    world.clock[0] += 1 * 86400
    st = pc.state()
    assert st["ok"] is False and st["code"] == "offline_expired" and "internet" in st["message"]
    world.down = False
    assert pc.check_in()["ok"] is True                                                     # and it carries on as soon as it can reach the service


def test_an_ended_login_means_signing_in_again_and_a_short_login_is_refreshed(world):
    pc = world.computer("pc")
    pc.sign_up("a@example.com", "longpassword", True)
    world.clock[0] += 3500                                                                 # the access token is about to run out
    before = pc._session()["access"]
    assert pc.check_in()["ok"] is True and pc._session()["access"] != before and any("refresh_token" in c for c in world.fake.calls)
    world.fake.revoke(world.uid("a@example.com"))                                          # the password was changed somewhere else
    world.clock[0] += 3500
    st = pc.check_in()
    assert st["signed_in"] is False and st["code"] == "not_signed_in"


def test_the_owners_dashboard_calls_and_that_nobody_else_can_make_them(world):
    owner, friend = world.computer("owner-pc"), world.computer("friend-pc")
    owner.sign_up("owner@example.com", "longpassword", True)
    world.make_owner()
    owner.check_in()
    friend.sign_up("friend@example.com", "longpassword", True)
    friend.note("clips", 6)
    friend.check_in()
    fid = world.uid("friend@example.com")
    rows = owner.admin_users()
    me = next(r for r in rows if r["email"] == "friend@example.com")
    assert me["clips_total"] == 6 and me["device"] == "code-fri" and me["disabled"] is False
    assert [r["email"] for r in owner.admin_users("friend")] == ["friend@example.com"]
    assert owner.admin_summary()["accounts"] == 2
    owner.admin_reset_device(fid)
    assert world.conn.execute("select device_id from public.profiles where email = 'friend@example.com'").fetchone()[0] is None
    with pytest.raises(acc.AccountError, match="Only the owner"):
        friend.admin_users()
    with pytest.raises(acc.AccountError, match="Only the owner"):
        friend.admin_disable(fid, True)
    friend._write(friend._file(), {**friend._session(), "result": {**friend._session()["result"], "is_admin": True}})              # even a copy that lies to itself gets nowhere
    with pytest.raises(acc.AccountError, match="Not allowed"):
        friend.admin_users()
    with pytest.raises(acc.AccountError, match="not a valid"):
        owner.admin_disable("not-an-id", True)


def test_deleting_my_account_removes_everything_and_frees_the_computer(world):
    pc = world.computer("pc")
    pc.sign_up("a@example.com", "longpassword", True)
    pc.note("clips", 2)
    pc.check_in()
    st = pc.delete_account()
    assert st["signed_in"] is False
    assert world.conn.execute("select count(*) from public.profiles").fetchone()[0] == 0 and world.conn.execute("select count(*) from public.usage_daily").fetchone()[0] == 0
    assert world.computer("pc").sign_up("b@example.com", "longpassword", True)["ok"] is True                                       # the same computer can have a new account
