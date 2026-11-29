"""Plans and licence keys: what Gumroad's answer means, the monthly count, what the app does at the limit, and that the key is never shown back."""
import time

import pytest
from conftest import REAL_WATERMARK_ACTIVE
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import licence, watermark


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "wc"))
    monkeypatch.setattr(watermark, "active", REAL_WATERMARK_ACTIVE)                                  # the real check (the other tests run without the mark)
    monkeypatch.setattr(licence, "ENFORCE", False)
    monkeypatch.setattr(licence, "SELLING", True)
    watermark._is_the_code.cache_clear()
    yield


def good(variant="(Starter)", **extra):
    return {"success": True, "purchase": {"variants": variant, "product_name": "WantedClip", **extra}}


def test_what_gumrads_answer_means():
    now = time.time()
    assert licence.interpret(good("(Starter)"), now) == (True, "starter", "")
    assert licence.interpret(good("(Pro)"), now)[:2] == (True, "pro")
    assert licence.interpret(good("(Starter) (Monthly)"), now)[:2] == (True, "starter")
    assert licence.interpret({"success": False}, now)[0] is False                                   # no such key
    assert licence.interpret(good(refunded=True), now)[0] is False
    assert licence.interpret(good(chargebacked=True), now)[0] is False
    assert licence.interpret(good(subscription_ended_at="2026-01-01T00:00:00Z"), now)[0] is False
    assert licence.interpret(good(subscription_failed_at="2026-01-01T00:00:00Z"), now)[0] is False
    soon = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 5 * 86400))
    long_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 40 * 86400))
    assert licence.interpret(good(subscription_cancelled_at=soon), now)[0] is True                     # cancelled, still inside what was paid for
    assert licence.interpret(good(subscription_cancelled_at=long_ago), now)[0] is False


def test_a_good_key_turns_the_plan_on_and_is_never_shown_back():
    sent = []

    def send(url, fields):
        sent.append((url, fields))
        return good("(Pro)")
    p = licence.activate("ABCD1234-EFGH5678", send)
    assert p["plan"] == "pro" and p["limit"] is None and p["has_key"] and p["key_hint"] == "5678" and "ABCD1234" not in str(p)
    assert sent[0][0] == licence.VERIFY_URL and sent[0][1]["product_id"] == licence.PRODUCT_ID and sent[0][1]["increment_uses_count"] == "false"
    assert watermark.active() is False                                                              # a paid plan takes the mark off
    assert licence.remove()["plan"] == "free" and watermark.active() is True


def test_a_wrong_key_and_no_internet_are_said_in_plain_words():
    with pytest.raises(licence.LicenceError, match="not right"):
        licence.activate("WRONGKEY-1234", lambda u, f: {"success": False})
    with pytest.raises(licence.LicenceError, match="whole key"):
        licence.activate("abc", lambda u, f: good())

    def offline(u, f):
        raise licence.LicenceError("offline")
    with pytest.raises(licence.LicenceError, match="internet"):
        licence.activate("ABCD1234-EFGH5678", offline)
    assert licence.plan()["plan"] == "free"


def test_the_answer_is_asked_again_after_three_days_and_a_cancelled_key_stops():
    now = time.time()
    licence.activate("ABCD1234-EFGH5678", lambda u, f: good(), now)
    calls = []
    assert licence.recheck_if_due(lambda u, f: calls.append(1) or good(), now + 86400) is False and not calls           # not yet
    assert licence.paid(now + 86400) == "starter"
    assert licence.recheck_if_due(lambda u, f: good(subscription_ended_at="2026-01-01T00:00:00Z"), now + 4 * 86400) is True
    assert licence.paid(now + 4 * 86400) == ""                                                                          # said no: stops at once


def test_without_internet_the_last_good_answer_keeps_working_for_a_few_days_then_stops():
    now = time.time()
    licence.activate("ABCD1234-EFGH5678", lambda u, f: good(), now)

    def offline(u, f):
        raise licence.LicenceError("offline")
    licence.recheck_if_due(offline, now + 5 * 86400)
    assert licence.paid(now + 5 * 86400) == "starter"
    assert licence.paid(now + 9 * 86400) == "starter"                                                                    # 3 days + 7 days grace
    assert licence.paid(now + 11 * 86400) == ""
    assert licence.plan(now + 11 * 86400)["stale"] is True


def test_the_monthly_count_follows_the_plan_and_starts_again_next_month(monkeypatch):
    monkeypatch.setattr(licence, "ENFORCE", True)
    t = time.mktime((2026, 11, 15, 12, 0, 0, 0, 0, 0))
    for _ in range(10):
        assert licence.allowed(t)
        licence.add_export(1, t)
    assert licence.used(t) == 10 and licence.allowed(t) is False and "10 clip exports" in licence.limit_message(t)
    assert licence.allowed(t + 31 * 86400) is True                                                                        # next month
    licence.activate("ABCD1234-EFGH5678", lambda u, f: good("(Starter)"), t)
    assert licence.plan(t)["limit"] == 40 and licence.allowed(t) is True
    licence.activate("ABCD1234-EFGH5678", lambda u, f: good("(Pro)"), t)
    licence.add_export(500, t)
    assert licence.allowed(t) is True                                                                                     # Pro has no limit


def test_the_friend_pass_has_no_mark_and_no_limit(monkeypatch):
    monkeypatch.setattr(licence, "ENFORCE", True)
    monkeypatch.setattr(watermark, "has_friend_code", lambda: True)
    licence.add_export(999)
    assert licence.current() == "friend" and licence.allowed() is True and watermark.active() is False


def test_the_page_asks_and_sets_the_key(api, monkeypatch):
    code, p, _ = api.call("GET", "/api/plan")
    assert code == 200 and p["plan"] == "free" and p["limit"] == 10 and p["buy_url"].startswith("https://")
    assert api.call("GET", "/api/status")[1]["plan"]["plan"] == "free"
    monkeypatch.setattr(licence, "post", lambda u, f: good("(Pro)"))
    code, p, _ = api.call("POST", "/api/plan", {"key": "ABCD1234-EFGH5678"})
    assert code == 200 and p["plan"] == "pro" and "ABCD1234" not in str(api.call("GET", "/api/status")[1]["plan"])
    monkeypatch.setattr(licence, "post", lambda u, f: {"success": False})
    code, e, _ = api.call("POST", "/api/plan", {"key": "WRONGKEY-1234"})
    assert code == 400 and "not right" in e["error"]
    assert api.call("POST", "/api/plan", {"key": ""})[1]["plan"] == "free"


def test_at_the_limit_a_clip_is_not_exported_and_says_why(api, video, monkeypatch):
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    monkeypatch.setattr(licence, "ENFORCE", True)
    licence.add_export(10)
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["clips"][0]["render"] == "error")
    assert "10 clip exports" in p["clips"][0]["error"] and "Settings" in p["clips"][0]["error"]


def test_while_nothing_can_be_bought_the_free_plan_has_no_limit_and_the_page_hides_the_row(monkeypatch):
    monkeypatch.setattr(licence, "SELLING", False)
    monkeypatch.setattr(licence, "ENFORCE", True)
    licence.add_export(500)
    p = licence.plan()
    assert p["plan"] == "free" and p["limit"] is None and p["selling"] is False and licence.allowed() is True
    monkeypatch.setattr(licence, "SELLING", True)
    assert licence.plan()["limit"] == 10 and licence.allowed() is False
