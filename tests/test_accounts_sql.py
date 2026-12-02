"""supabase/schema.sql run for real in a PostgreSQL that looks like Supabase: who can see and change what, one account per computer, switching accounts off,
limits, usage and the owner's dashboard."""
import json

import pytest

import pgsupabase as pg

pytestmark = pytest.mark.skipif(not pg.available(), reason="no PostgreSQL on this computer")


@pytest.fixture(scope="module")
def cluster():
    c = pg.Cluster()
    c.start()
    yield c
    c.stop()


@pytest.fixture
def db(cluster):
    conn = pg.fresh_database(cluster)
    yield conn
    conn.close()


def check_in(conn, uid, device="dev-A", version="0.20.0", status=None, projects=0, clips=0, consent=True):
    with pg.acting_as(conn, uid):
        row = conn.execute("select public.wc_check_in(%s, %s, %s::jsonb, %s, %s, %s)", (device, version, json.dumps(status or {}), projects, clips, consent)).fetchone()[0]
    return row


def make_owner(conn, email="owner@example.com"):
    uid = pg.add_user(conn, email)
    conn.execute("update public.profiles set is_admin = true where id = %s", (uid,))
    return uid


def test_the_schema_can_be_run_again_without_harm(db):
    db.execute(pg.SCHEMA.read_text(encoding="utf-8"))
    uid = pg.add_user(db, "a@example.com")
    assert check_in(db, uid)["ok"] is True


def test_a_new_account_gets_a_profile_and_the_check_in_keeps_the_rule_checks_and_the_usage(db):
    uid = pg.add_user(db, "a@example.com")
    assert db.execute("select email, disabled, is_admin from public.profiles where id = %s", (uid,)).fetchone() == ("a@example.com", False, False)
    r = check_in(db, uid, status={"credit_line": True, "mark_on": False, "code": "none", "channel": "Tom Clips", "os": "win", "evil": "x", "is_admin": True}, projects=2, clips=3)
    assert r["ok"] is True and r["used_month"] == 3 and r["limit"] is None and r["is_admin"] is False and r["email"] == "a@example.com"
    r = check_in(db, uid, projects=1, clips=4)
    assert r["used_month"] == 7                                                            # the counts add up, they are not replaced
    status, version, seen, consent = db.execute("select status, app_version, last_seen is not null, consent_at is not null from public.profiles where id = %s", (uid,)).fetchone()
    assert status == {"credit_line": True, "mark_on": False, "code": "none", "channel": "Tom Clips", "os": "win"}      # only the known facts, nothing else
    assert version == "0.20.0" and seen and consent
    assert db.execute("select projects, clips_exported from public.usage_daily where user_id = %s", (uid,)).fetchone() == (3, 7)


def test_odd_numbers_and_odd_facts_are_cut_down_and_never_break_the_check_in(db):
    uid = pg.add_user(db, "a@example.com")
    r = check_in(db, uid, status={"credit_line": "yes", "channel": 5, "code": "x" * 100}, projects=-5, clips=10**6)
    assert r["ok"] is True and r["used_month"] == 2000
    assert db.execute("select status from public.profiles where id = %s", (uid,)).fetchone()[0] == {"code": "x" * 20}


def test_nobody_can_read_or_change_other_peoples_rows_or_their_own_flags(db):
    a, b = pg.add_user(db, "a@example.com"), pg.add_user(db, "b@example.com")
    check_in(db, a, device="dev-A", clips=5)
    check_in(db, b, device="dev-B", clips=1)
    with pg.acting_as(db, a):
        rows = db.execute("select email from public.profiles").fetchall()
        assert rows == [("a@example.com",)]                                               # only my own row
        for sql in ("update public.profiles set disabled = false", "update public.profiles set is_admin = true where id = '%s'" % a,
                    "update public.profiles set export_limit_month = null", "delete from public.profiles", "insert into public.profiles (id) values (gen_random_uuid())",
                    "select * from public.usage_daily", "update public.usage_daily set clips_exported = 0", "select * from public.audit_log", "insert into public.audit_log (action) values ('x')"):
            with pytest.raises(Exception) as e:
                db.execute(sql)
            assert "permission denied" in str(e.value), sql


def test_the_public_key_alone_can_do_nothing(db):
    uid = pg.add_user(db, "a@example.com")
    with pg.acting_as(db, None, role="anon"):
        for sql in ("select * from public.profiles", "select public.wc_check_in('d', 'v', '{}'::jsonb, 0, 0, true)", "select public.wc_admin_users('')", "select public.wc_delete_me()"):
            with pytest.raises(Exception) as e:
                db.execute(sql)
            assert "permission denied" in str(e.value), sql
    with pg.acting_as(db, None):                                                         # signed in with no person behind it
        with pytest.raises(Exception) as e:
            db.execute("select public.wc_check_in('d', 'v', '{}'::jsonb, 0, 0, true)")
        assert "not signed in" in str(e.value)


def test_one_account_for_each_computer_and_one_computer_for_each_account(db):
    a, b = pg.add_user(db, "a@example.com"), pg.add_user(db, "b@example.com")
    assert check_in(db, a, device="dev-A")["ok"] is True
    r = check_in(db, b, device="dev-A")
    assert r["ok"] is False and r["code"] == "device_taken"                              # a second account on the same computer
    assert check_in(db, b, device="dev-B")["ok"] is True
    r = check_in(db, a, device="dev-B")
    assert r["ok"] is False and r["code"] == "other_device"                              # the same account on another computer
    assert check_in(db, a, device="dev-A")["ok"] is True                                 # and its own computer still works
    r = check_in(db, a, device="")
    assert r["ok"] is False and r["code"] == "no_device"                                 # a computer that cannot be recognised is never let through


def test_a_computer_nobody_can_name_is_refused_for_new_accounts(db):
    c = pg.add_user(db, "c@example.com")
    r = check_in(db, c, device="")
    assert r["ok"] is False and r["code"] == "no_device"


def test_the_owner_may_use_any_number_of_computers(db):
    o = make_owner(db)
    for dev in ("pc", "laptop", ""):
        assert check_in(db, o, device=dev)["ok"] is True
    other = pg.add_user(db, "x@example.com")
    assert check_in(db, other, device="pc")["ok"] is True                                # the owner's computers are not taken from anyone


def test_the_owner_switches_an_account_off_and_on_and_sets_limits(db):
    o, a = make_owner(db), pg.add_user(db, "friend@example.com")
    assert check_in(db, a, clips=2)["used_month"] == 2
    with pg.acting_as(db, o):
        db.execute("select public.wc_admin_set_disabled(%s, true, 'not linking my channel')", (a,))
    r = check_in(db, a, clips=5)
    assert r["ok"] is False and r["code"] == "disabled" and r["reason"] == "not linking my channel" and "not linking my channel" in r["message"]
    assert db.execute("select sum(clips_exported) from public.usage_daily where user_id = %s", (a,)).fetchone()[0] == 2        # nothing is counted while it is off
    with pg.acting_as(db, o):
        db.execute("select public.wc_admin_set_disabled(%s, false, '')", (a,))
        db.execute("select public.wc_admin_set_limit(%s, 10)", (a,))
    r = check_in(db, a)
    assert r["ok"] is True and r["limit"] == 10 and r["used_month"] == 2
    with pg.acting_as(db, o):
        db.execute("select public.wc_admin_set_limit(%s, null)", (a,))
    assert check_in(db, a)["limit"] is None
    assert db.execute("select array_agg(action order by id) from public.audit_log where user_id = %s", (a,)).fetchone()[0] == ["disable", "enable", "limit", "limit"]


def test_the_owner_cannot_be_switched_off_and_nobody_else_can_use_the_owners_buttons(db):
    o, a, b = make_owner(db), pg.add_user(db, "a@example.com"), pg.add_user(db, "b@example.com")
    with pg.acting_as(db, o):
        with pytest.raises(Exception) as e:
            db.execute("select public.wc_admin_set_disabled(%s, true, 'oops')", (o,))
        assert "owner account" in str(e.value)
    for sql in ("select public.wc_admin_users('')", "select public.wc_admin_summary()", "select public.wc_admin_set_disabled('%s', true, 'x')" % b,
                "select public.wc_admin_set_limit('%s', 0)" % b, "select public.wc_admin_reset_device('%s')" % b):
        with pg.acting_as(db, a):
            with pytest.raises(Exception) as e:
                db.execute(sql)
            assert "not allowed" in str(e.value), sql
    assert db.execute("select disabled from public.profiles where id = %s", (b,)).fetchone()[0] is False


def test_a_person_who_changed_computer_can_be_reset_by_the_owner(db):
    o, a = make_owner(db), pg.add_user(db, "a@example.com")
    check_in(db, a, device="old-pc")
    assert check_in(db, a, device="new-pc")["code"] == "other_device"
    with pg.acting_as(db, o):
        db.execute("select public.wc_admin_reset_device(%s)", (a,))
    assert check_in(db, a, device="new-pc")["ok"] is True


def test_the_dashboard_lists_everyone_with_their_usage_and_rule_checks_and_can_search(db):
    o, a, b = make_owner(db), pg.add_user(db, "tom@example.com"), pg.add_user(db, "ann@example.com")
    check_in(db, a, device="dev-A", status={"credit_line": False, "channel": "Tom Clips", "mark_on": False, "code": "owner"}, projects=1, clips=6)
    check_in(db, b, device="dev-B", status={"credit_line": True, "mark_on": True, "code": "none"}, clips=2)
    db.execute("insert into public.usage_daily (user_id, day, clips_exported) values (%s, current_date - 20, 4), (%s, current_date - 60, 9)", (a, a))
    with pg.acting_as(db, o):
        rows = db.execute("select public.wc_admin_users('')").fetchone()[0]
        tom = next(r for r in rows if r["email"] == "tom@example.com")
        assert {r["email"] for r in rows} == {"owner@example.com", "tom@example.com", "ann@example.com"}
        assert tom["clips_total"] == 19 and tom["clips_7d"] == 6 and tom["clips_30d"] == 10 and tom["projects"] == 1       # today, the last week, the last month
        assert tom["status"]["channel"] == "Tom Clips" and tom["status"]["credit_line"] is False and tom["device"] == "dev-A" and tom["disabled"] is False
        assert [r["email"] for r in db.execute("select public.wc_admin_users('tom clips')").fetchone()[0]] == ["tom@example.com"]        # by channel name
        assert [r["email"] for r in db.execute("select public.wc_admin_users('ANN')").fetchone()[0]] == ["ann@example.com"]
        s = db.execute("select public.wc_admin_summary()").fetchone()[0]
        assert s["accounts"] == 3 and s["active_7d"] == 2 and s["disabled"] == 0 and s["new_7d"] == 3 and s["clips_30d"] == 12


def test_delete_my_account_removes_the_sign_in_the_profile_and_the_usage(db):
    a, b = pg.add_user(db, "a@example.com"), pg.add_user(db, "b@example.com")
    check_in(db, a, device="dev-A", clips=3)
    check_in(db, b, device="dev-B", clips=3)
    with pg.acting_as(db, a):
        db.execute("select public.wc_delete_me()")
    assert db.execute("select count(*) from auth.users where id = %s", (a,)).fetchone()[0] == 0
    assert db.execute("select count(*) from public.profiles where id = %s", (a,)).fetchone()[0] == 0
    assert db.execute("select count(*) from public.usage_daily where user_id = %s", (a,)).fetchone()[0] == 0
    assert db.execute("select count(*) from public.profiles where id = %s", (b,)).fetchone()[0] == 1                       # nobody else is touched
    c = pg.add_user(db, "c@example.com")
    assert check_in(db, c, device="dev-A")["ok"] is True                                                                       # and the computer is free again
