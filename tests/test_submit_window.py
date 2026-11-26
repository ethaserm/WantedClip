"""Campaigns that only take a post for a while after it was posted: the rule, the list of open windows, and marking a clip as submitted."""
import time

from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import campaigns


def test_the_submit_within_rule_is_kept_only_when_it_is_a_sensible_number_of_minutes():
    assert campaigns.clean_rules({"submit_minutes": 30})["submit_minutes"] == 30
    assert campaigns.clean_rules({"submit_minutes": 1440})["submit_minutes"] == 1440
    for bad in (0, -5, 1441, "30", None, True, 2.5e9):
        assert "submit_minutes" not in campaigns.clean_rules({"submit_minutes": bad}), bad
    assert campaigns.clean_rules({"submit_minutes": 12.7})["submit_minutes"] == 12


def make_clip_project(api, campaign_id, uploaded, minutes_rule=True):
    store = api.app.store
    p = store.create(title="gamer", source=None, url=None, settings=store.settings(), export={})
    clip = {"start": 5.0, "end": 25.0, "score": 60.0, "title": "Rocket launch", "hook": "", "reason": "", "scores": {}, "scorer": "chat", "render": "done", "pct": 0,
            "file": "c.mp4", "layout": None, "error": "", "uid": 1, "campaign": campaign_id,
            "youtube": {"id": "abc", "url": "https://www.youtube.com/shorts/abc", "studio": "x", "privacy": "public", "uploaded": uploaded, "channel": "me"}}
    store.update(p["id"], lambda q: q.update(status="ready", clips=[clip]))
    return p["id"]


def test_a_clip_uploaded_to_a_campaign_with_a_time_limit_gets_a_countdown_until_it_is_marked_done(api):
    code, body, _ = api.call("POST", "/api/campaigns", {"name": "ClipUp", "rules": {"submit_minutes": 30, "link": "https://clipup.example/campaign"}})
    cid = body["saved"]
    assert code == 201 and [c for c in body["campaigns"] if c["id"] == cid][0]["rules"]["submit_minutes"] == 30
    now = time.time()
    pid = make_clip_project(api, cid, now - 10 * 60)                                             # posted ten minutes ago
    _, body, _ = api.call("GET", "/api/submit-windows")
    w = body["windows"][0]
    assert len(body["windows"]) == 1 and abs(body["now"] - now) < 5
    assert (w["pid"], w["idx"], w["title"], w["campaign"], w["minutes"]) == (pid, 0, "Rocket launch", "ClipUp", 30)
    assert w["url"] == "https://www.youtube.com/shorts/abc" and w["link"] == "https://clipup.example/campaign" and abs(w["deadline"] - (now - 600 + 1800)) < 5

    assert api.call("POST", f"/api/projects/{pid}/clips/0/submitted", {})[0] == 200                  # "Done, I submitted it"
    assert api.call("GET", "/api/submit-windows")[1]["windows"] == []
    api.call("POST", f"/api/projects/{pid}/clips/0/submitted", {"done": False})                      # taken back
    assert len(api.call("GET", "/api/submit-windows")[1]["windows"]) == 1
    assert api.call("POST", f"/api/projects/{pid}/clips/7/submitted", {})[0] in (400, 404)
    assert api.call("POST", "/api/projects/0123456789/clips/0/submitted", {})[0] == 404


def test_a_closed_window_is_shown_for_ten_minutes_then_goes_and_clips_without_a_limit_never_show(api):
    cid = api.call("POST", "/api/campaigns", {"name": "Limited", "rules": {"submit_minutes": 30}})[1]["saved"]
    plain = api.call("POST", "/api/campaigns", {"name": "No limit", "rules": {}})[1]["saved"]
    now = time.time()
    make_clip_project(api, cid, now - 35 * 60)                                                       # closed five minutes ago: still listed, so it can say "time is up"
    assert [w["deadline"] < now for w in api.call("GET", "/api/submit-windows")[1]["windows"]] == [True]
    make_clip_project(api, cid, now - 9 * 3600)                                                      # the one in the screenshot: posted 9 hours ago, nothing to show
    make_clip_project(api, plain, now - 60)                                                          # a campaign without a time limit
    make_clip_project(api, "", now - 60)                                                             # no campaign at all
    assert len(api.call("GET", "/api/submit-windows")[1]["windows"]) == 1


def test_the_windows_are_listed_soonest_deadline_first(api):
    cid = api.call("POST", "/api/campaigns", {"name": "Limited", "rules": {"submit_minutes": 60}})[1]["saved"]
    now = time.time()
    late = make_clip_project(api, cid, now - 5 * 60)
    soon = make_clip_project(api, cid, now - 50 * 60)
    assert [w["pid"] for w in api.call("GET", "/api/submit-windows")[1]["windows"]] == [soon, late]
