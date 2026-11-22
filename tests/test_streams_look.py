"""Choosing a saved look (Design, Looks) for the clips streams make."""
from pathlib import Path

from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)


def a_look(api, name="Mine"):
    export = {"caption_style": "green", "reframe": "facecam_up", "hook": True, "res": "1080", "format": "vertical", "backdrop": "black", "title_mode": "hook",
              "design": {"hook_style": "box", "title_y": 40}, "layout": {"top": 20, "game_share": 70}, "brand": {"bar": True, "bar_color": "#00FF00"}}
    pid = api.app.store.create(title="my design", source=None, url=None, settings={}, export=export)["id"]
    assert api.call("POST", "/api/looks", {"name": name, "project": pid})[0] == 201
    return pid


def test_a_saved_look_is_used_for_the_clips_streams_make(api):
    a_look(api)
    sw, store = api.app.streams, api.app.store
    live = sw._make_project({"name": "w"}, "/nowhere.ts", "Live one")
    assert api.call("POST", "/api/streams/look", {"name": "nope"})[0] == 404
    code, body, _ = api.call("POST", "/api/streams/look", {"name": "Mine"})
    fmt = body["stream_format"]
    assert code == 200 and fmt["look"] == "Mine" and fmt["reframe"] == "facecam_up" and fmt["caption_style"] == "green" and fmt["backdrop"] == "black"
    assert fmt["design"] == {"hook_style": "box", "title_y": 40} and fmt["layout"] == {"top": 20, "game_share": 70} and fmt["editor"] is True
    assert api.call("GET", "/api/status")[1]["stream_format"]["look"] == "Mine"
    old = store.get(live)["export"]                                                        # the stream project that already exists follows it
    assert old["reframe"] == "facecam_up" and old["caption_style"] == "green" and old["design"]["hook_style"] == "box" and old["layout"]["game_share"] == 70
    assert old["brand"].get("bar") is True and old["brand"]["bar_color"] == "#00FF00"       # and the rest of the look (the progress bar) too
    new = store.get(sw._make_project({"name": "x"}, "/nowhere.ts", "x"))["export"]          # so does the next one
    assert new["reframe"] == "facecam_up" and new["layout"]["top"] == 20 and new["brand"].get("bar") is True and new["design"]["title_y"] == 40


def test_the_look_goes_when_you_change_the_format_by_hand_and_the_campaign_stays(api):
    a_look(api)
    sw = api.app.streams
    live = sw._make_project({"name": "w"}, "/nowhere.ts", "Live one")
    camp = api.call("POST", "/api/campaigns", {"name": "C"})[1]["saved"]
    api.call("POST", "/api/campaigns/stream", {"campaign": camp})
    api.call("POST", "/api/streams/look", {"name": "Mine"})
    fmt = api.call("GET", "/api/status")[1]["stream_format"]
    assert fmt["look"] == "Mine" and fmt["campaign"] == camp and api.app.store.get(live)["export"]["campaign"] == camp         # a campaign and a look go together
    body = api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "caption_style": "pop"}})[1]             # what the format card sends
    assert "look" not in body["stream_format"] and body["stream_format"]["campaign"] == camp
    api.call("POST", "/api/streams/look", {"name": "Mine"})
    api.call("POST", "/api/editor/apply", {"target": "streams", "reframe": "facecam", "layout": {"top": 10}})                    # the Editor's Update is a change by hand too
    assert "look" not in api.call("GET", "/api/status")[1]["stream_format"]
    api.call("POST", "/api/streams/look", {"name": "Mine"})
    code, body, _ = api.call("POST", "/api/streams/look", {"name": ""})                                                        # "none" lets go of it
    assert code == 200 and "look" not in body["stream_format"] and body["stream_format"]["campaign"] == camp


def test_the_streams_page_offers_the_saved_designs():
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "'My custom design'" in js and "'/api/streams/look'" in js


def test_what_the_editor_shows_can_be_saved_under_a_name_and_used_for_streams(api):
    store, sw = api.app.store, api.app.streams
    body = {"name": "  Streamer on top ", "reframe": "facecam_up", "caption_style": "green", "format": "vertical", "backdrop": "black", "title_mode": "none",
            "layout": {"game_share": 66, "game_x": -33, "face_focus": 12, "bogus": 1}, "design": {"hook_style": "box", "title_y": 30}}
    assert api.call("POST", "/api/looks/editor", {**body, "name": "  "})[0] == 400
    code, info, _ = api.call("POST", "/api/looks/editor", body)
    assert code == 201 and info["looks"] == ["Streamer on top"]                                # it shows in the list of looks, by name
    snap = store.brand()["looks"]["Streamer on top"]
    assert snap["reframe"] == "facecam_up" and snap["hook"] is False and snap["layout"] == {"game_share": 66, "game_x": -33, "face_focus": 12}
    assert "brand" not in snap and snap["design"] == {"hook_style": "box", "title_y": 30}
    # used for the clips streams make
    live = sw._make_project({"name": "w"}, "/nowhere.ts", "Live one")
    code, out, _ = api.call("POST", "/api/streams/look", {"name": "Streamer on top"})
    assert code == 200 and out["stream_format"]["reframe"] == "facecam_up" and out["stream_format"]["title_mode"] == "none" and out["stream_format"]["look"] == "Streamer on top"
    e = store.get(live)["export"]
    assert e["reframe"] == "facecam_up" and e["layout"]["game_share"] == 66 and e["design"]["hook_style"] == "box" and e["hook"] is False
    # used for a project: its logo and bar stay
    pid = store.create(title="mine", source=None, url=None, settings={}, export={"caption_style": "pop", "reframe": "facecam", "hook": True, "res": "1080", "brand": {"bar": True, "bar_color": "#00FF00"}})["id"]
    code, p, _ = api.call("POST", f"/api/projects/{pid}/apply-look", {"name": "Streamer on top"})
    assert code == 200 and p["export"]["reframe"] == "facecam_up" and p["export"]["layout"]["game_share"] == 66
    assert p["export"]["brand"].get("bar") is True and p["export"]["brand"]["bar_color"] == "#00FF00"            # a design from the Editor says nothing about the bar
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "'Save as my design'" in js and "'/api/looks/editor'" in js
