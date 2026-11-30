"""Campaigns: several at once, each with a banner picture and posting rules; a clip is a campaign clip or not."""
import cv2
import numpy as np
from test_gui import api, create, video  # noqa: F401  (the fixtures live in test_gui.py)

from wantedclip import brand, campaigns as camp_mod
from wantedclip.gui.store import render_signature
from wantedclip.ytupload import video_metadata


def png_bytes(colour=(0, 0, 255, 255), size=(200, 50)):
    img = np.zeros((size[1], size[0], 4), np.uint8)
    img[:] = colour
    return cv2.imencode(".png", img)[1].tobytes()


def make(api, name="ClipUp", **more):
    code, body, _ = api.call("POST", "/api/campaigns", {"name": name, **more})
    assert code == 201
    return body["saved"], body


def stream_project(api, clips=2):
    store, sw = api.app.store, api.app.streams
    pid = sw._make_project({"name": "w"}, "/nowhere.ts", "Streamer live")
    done = [{"start": 1.0 + 20 * i, "end": 21.0 + 20 * i, "score": 50.0, "title": f"Clip {i}", "hook": "", "render": "none", "uid": i + 1} for i in range(clips)]
    store.update(pid, lambda q: q.update(clips=done))
    return pid


def test_the_rules_and_the_banner_settings_are_cleaned():
    got = camp_mod.clean_campaign({"name": "  Clip   Up  <b>", "banner_pos": "the moon", "banner_pct": 999, "banner_opacity": 1,
                                   "rules": {"hashtags": ["ClipUp", "#GTA 6", "x"], "add_text": " Clipped with <b>ClipUp</b>\n\n  clipup.live  ", "title_words": "GTA 6, GTA 6, Kai",
                                             "min_seconds": 50, "max_seconds": 10, "notes": ["Post before 6pm", "", "Post before 6pm"], "link": "javascript:alert(1)"}})
    assert got["name"] == "Clip Up b" and got["banner_pos"] == "bottom-right" and got["banner_pct"] == 60 and got["banner_opacity"] == 20
    assert got["rules"] == {"hashtags": ["#clipup", "#gta6"], "add_text": "Clipped with bClipUp/b\nclipup.live", "title_words": ["GTA 6", "Kai"],
                            "min_seconds": 50, "notes": ["Post before 6pm"]}                       # a maximum below the minimum, a link that is not http(s): dropped
    assert camp_mod.clean_rules({"link": "https://clipup.live/campaign/1"})["link"] == "https://clipup.live/campaign/1"
    assert camp_mod.clean_campaign({"name": "x"}, {"id": "ab12cd34", "name": "old", "banner": {"file": "f"}, "banner_pct": 30})["banner_pct"] == 30     # what you did not send stays
    assert camp_mod.clean_campaign({"id": "evil", "banner": {"file": "../../x"}}, {"id": "ab12cd34"})["id"] == "ab12cd34"                          # the browser cannot set the id or a file


def test_a_clip_is_in_a_campaign_by_its_own_choice_or_the_projects():
    items = [{"id": "aaaaaaaa", "name": "A"}, {"id": "bbbbbbbb", "name": "B"}]
    assert camp_mod.effective({}, {}, items) is None                                       # nothing chosen: not a campaign clip
    assert camp_mod.effective({}, {"campaign": "aaaaaaaa"}, items)["name"] == "A"          # the project's choice
    assert camp_mod.effective({"campaign": "bbbbbbbb"}, {"campaign": "aaaaaaaa"}, items)["name"] == "B"        # the clip's own choice wins
    assert camp_mod.effective({"campaign": "none"}, {"campaign": "aaaaaaaa"}, items) is None                   # "none": this clip is not a campaign clip
    assert camp_mod.effective({}, {"campaign": "cccccccc"}, items) is None                 # a deleted campaign is no campaign
    assert camp_mod.choice("", items) == "" and camp_mod.choice("none", items) == "none" and camp_mod.choice("zzzz", items) is None


def test_the_banner_is_as_wide_as_the_campaign_says_in_its_corner():
    img = np.zeros((50, 200, 4), np.uint8)
    img[:] = (0, 0, 255, 255)
    path = "banner_test.png"
    from wantedclip.winpath import read_image  # noqa: F401
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "b.png")
        cv2.imwrite(path, img)
        small = brand.prepare_logo(path, (1080, 1920), {"logo": True, "logo_pos": "bottom-right", "logo_pct": 20})
        big = brand.prepare_logo(path, (1080, 1920), {"logo": True, "logo_pos": "bottom-left", "logo_pct": 50})
        plain = brand.prepare_logo(path, (1080, 1920), {"logo": True, "logo_pos": "top-left", "logo_size": "large"})
    assert small.inv_alpha.shape[1] == int(1080 * 0.20) and big.inv_alpha.shape[1] == int(1080 * 0.50)      # any width, not just small, medium and large
    assert small.x > 1080 / 2 and big.x < 100 and small.y > 1920 / 2                                         # the corner it was put in
    assert plain.inv_alpha.shape[1] == int(1080 * 0.26)                                                      # the brand logo is as before
    assert brand.render_relevant({"logo": True, "logo_pct": 30})["logo_pct"] == 30 and "logo_pct" not in brand.render_relevant({"logo": True})


def test_required_hashtags_and_lines_are_added_once_and_the_checklist_says_what_is_met():
    camp = {"id": "aaaaaaaa", "name": "A", "banner": {"file": "x.png", "rev": 7}, "banner_pos": "bottom-right", "banner_pct": 40, "banner_opacity": 100,
            "rules": {"hashtags": ["#clipup", "#gta6"], "add_text": "Clipped with ClipUp\nclipup.live", "title_words": ["GTA 6"], "min_seconds": 20, "max_seconds": 40,
                      "notes": ["Post before 6pm"]}}
    fields = {"title": "Kai chose violence", "description": "Wild.", "hashtags": ["#gta6", "#viral"]}
    out = camp_mod.apply_required(fields, camp)
    assert out["hashtags"] == ["#clipup", "#gta6", "#viral"] and out["required_hashtags"] == ["#clipup", "#gta6"]
    assert out["description"] == "Wild.\n\nClipped with ClipUp\n\nclipup.live"
    assert camp_mod.apply_required(out, camp) == out                                        # again: nothing is added twice
    assert camp_mod.apply_required(fields, None) == fields
    assert out["title"] == "Kai chose violence | GTA 6"                                     # the title must say it: added at the end
    clip = {"start": 0.0, "end": 45.0, "title": "Kai chose violence"}
    got = {c["id"]: c["ok"] for c in camp_mod.checks(out, clip, camp, [], exported_with_banner=False)}
    assert got["tag:#clipup"] is True and got["text:clipup.live"] is True                    # added for you
    assert got["title:GTA 6"] is True and got["max"] is False and got["min"] is True         # the title says it now; 45 seconds is too long
    assert got["banner"] is False and got["note:Post before 6pm"] is None                   # not exported yet; a rule only you can check
    ticked = {c["id"]: c["ok"] for c in camp_mod.checks({**out, "title": "GTA 6: Kai chose violence"}, {**clip, "end": 30.0}, camp, ["note:Post before 6pm"], True)}
    assert all(v is True for v in ticked.values())
    meta = video_metadata(out, seconds=30)["snippet"]
    assert meta["description"].endswith("#clipup #gta6 #shorts") and "clipup.live" in meta["description"]            # the required hashtags are never dropped for the usual limit
    five = video_metadata({"title": "t", "description": "d", "hashtags": ["#a1", "#b1"], "required_hashtags": ["#r1", "#r2", "#r3", "#r4", "#r5"]}, seconds=30)["snippet"]["description"]
    assert five.endswith("#r1 #r2 #r3 #r4 #r5")


def test_campaigns_are_saved_edited_and_deleted_with_their_banner(api):
    assert api.call("GET", "/api/campaigns")[1] == {"campaigns": [], "stream": ""}
    assert api.call("POST", "/api/campaigns", {"name": "  "})[0] == 400                      # a campaign needs a name
    first, body = make(api, "ClipUp", banner_pct=45, rules={"hashtags": ["clipup"], "add_text": "Clipped with ClipUp"})
    second, body = make(api, "Other campaign")
    assert [c["name"] for c in body["campaigns"]] == ["ClipUp", "Other campaign"]
    one = next(c for c in body["campaigns"] if c["id"] == first)
    assert one["banner"] is None and one["banner_pct"] == 45 and one["rules"]["hashtags"] == ["#clipup"] and one["clips"] == 0
    code, body, _ = api.call("POST", f"/api/campaigns/{first}", {"name": "ClipUp live", "banner_pos": "top-left", "rules": {"hashtags": ["clipup", "gta6"]}})
    one = next(c for c in body["campaigns"] if c["id"] == first)
    assert code == 200 and one["name"] == "ClipUp live" and one["banner_pos"] == "top-left" and one["banner_pct"] == 45 and one["rules"] == {"hashtags": ["#clipup", "#gta6"]}
    assert api.call("POST", "/api/campaigns/00000000", {"name": "x"})[0] == 404
    # the banner picture
    assert api.call("POST", f"/api/campaigns/{first}/banner?name=b.txt", b"hello")[0] == 400
    assert api.call("POST", f"/api/campaigns/{first}/banner?name=b.png", b"not a picture")[0] == 400
    code, body, _ = api.call("POST", f"/api/campaigns/{first}/banner?name=hire%20clippers.png", png_bytes())
    one = next(c for c in body["campaigns"] if c["id"] == first)
    assert code == 201 and one["banner"]["name"] == "hire clippers.png" and (one["banner"]["w"], one["banner"]["h"]) == (200, 50)
    code, data, hdr = api.call("GET", f"/api/campaigns/{first}/banner?t={api.token}", raw=True)
    assert code == 200 and data[:4] == b"\x89PNG"
    api.call("POST", f"/api/campaigns/{first}/banner?name=b2.png", png_bytes((255, 0, 0, 255)))
    assert len(list(api.app.store.brand_dir.glob(f"campaign_{first}_*"))) == 1                # a new picture replaces the old file
    assert api.call("DELETE", f"/api/campaigns/{first}/banner")[0] == 200 and not list(api.app.store.brand_dir.glob(f"campaign_{first}_*"))
    api.call("POST", f"/api/campaigns/{first}/banner?name=b.png", png_bytes())
    code, body, _ = api.call("DELETE", f"/api/campaigns/{first}")
    assert code == 200 and [c["id"] for c in body["campaigns"]] == [second] and not list(api.app.store.brand_dir.glob(f"campaign_{first}_*"))
    assert api.call("GET", f"/api/campaigns/{first}/banner?t={api.token}")[0] == 404


def test_every_clip_is_a_campaign_clip_or_not_and_the_banner_makes_exports_out_of_date(api):
    a, _ = make(api, "A", rules={"hashtags": ["a1"], "title_words": ["Kai"], "notes": ["Post before 6pm"]})
    b, _ = make(api, "B")
    api.call("POST", f"/api/campaigns/{a}/banner?name=b.png", png_bytes())
    pid = stream_project(api, clips=3)
    store = api.app.store

    def clips():
        return api.call("GET", f"/api/projects/{pid}")[1]["clips"]
    assert all(c["campaign_id"] == "" and "checks" not in c for c in clips())                # nothing chosen: not campaign clips
    code, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": a})   # the project's default
    assert code == 200 and all(c["campaign_id"] == a for c in p["clips"]) and p["export"]["campaign"] == a
    assert any(row["id"] == "note:Post before 6pm" and row["ok"] is None for row in clips()[0]["checks"])
    code, c1, _ = api.call("POST", f"/api/projects/{pid}/clips/1", {"campaign": "none"})     # this clip is not a campaign clip
    assert code == 200 and c1["campaign_id"] == "" and c1["campaign"] == "none"
    api.call("POST", f"/api/projects/{pid}/clips/2", {"campaign": b})                         # this one is for another campaign
    assert [c["campaign_id"] for c in clips()] == [a, "", b]
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"campaign": "deadbeef"})[0] == 400
    api.call("POST", f"/api/projects/{pid}/clips/1", {"campaign": ""})                         # "" = follow the project again
    assert [c["campaign_id"] for c in clips()] == [a, a, b]
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"rules_done": ["note:Post before 6pm"]})[0] == 200
    assert next(r for r in clips()[0]["checks"] if r["id"] == "note:Post before 6pm")["ok"] is True
    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": ""})[1]["export"].get("campaign") is None
    assert [c["campaign_id"] for c in clips()] == ["", "", b]                                   # only clip 2 keeps its own choice
    # the banner is part of what an exported clip was made from
    clip, export = {"start": 1.0, "end": 20.0, "hook": "x"}, {"caption_style": "pop", "reframe": "facecam", "res": "1080", "hook": True}
    camp = store.campaigns()[0]
    plain, with_banner = render_signature(clip, export), render_signature(clip, export, None, "", None, camp)
    assert plain != with_banner and render_signature(clip, export, None, "", None, store.campaigns()[1]) == plain      # a campaign without a picture changes nothing
    bigger = {**camp, "banner_pct": 50}
    assert render_signature(clip, export, None, "", None, bigger) != with_banner


def test_the_post_text_of_a_campaign_clip_carries_the_required_hashtags_and_lines(api):
    a, _ = make(api, "A", rules={"hashtags": ["clipup"], "add_text": "Clipped with ClipUp"})
    pid = stream_project(api, clips=1)
    api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": a})
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post", {"description": "A wild moment.", "hashtags": ["gta6"]})
    assert code == 200 and c["post"]["hashtags"][0] == "#clipup" and c["post"]["description"].endswith("Clipped with ClipUp")
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post", {"description": "I removed it.", "hashtags": []})            # editing cannot take the requirements away
    assert "#clipup" in c["post"]["hashtags"] and "Clipped with ClipUp" in c["post"]["description"]
    api.call("POST", f"/api/projects/{pid}/clips/0", {"campaign": "none"})
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post", {"description": "Plain.", "hashtags": ["gta6"]})
    assert c["post"]["hashtags"] == ["#gta6"] and c["post"]["description"] == "Plain."          # not a campaign clip: left as you wrote it


def test_the_streams_make_their_clips_for_a_campaign_and_deleting_it_lets_them_go(api):
    a, _ = make(api, "A")
    pid = stream_project(api)
    code, body, _ = api.call("POST", "/api/campaigns/stream", {"campaign": a})
    assert code == 200 and body["stream"] == a and api.call("GET", "/api/status")[1]["stream_format"]["campaign"] == a
    assert api.app.store.get(pid)["export"]["campaign"] == a                                  # the stream projects follow it
    new = api.app.store.get(api.app.streams._make_project({"name": "x"}, "/nowhere.ts", "x"))
    assert new["export"]["campaign"] == a                                                     # and so do the next ones
    assert api.call("POST", "/api/campaigns/stream", {"campaign": "deadbeef"})[0] == 404
    api.call("POST", "/api/editor/apply", {"target": "streams", "reframe": "facecam", "layout": {"top": 20}})
    assert api.call("GET", "/api/status")[1]["stream_format"]["campaign"] == a              # the Editor's Update does not forget it
    api.call("DELETE", f"/api/campaigns/{a}")
    assert "campaign" not in api.call("GET", "/api/status")[1]["stream_format"] and "campaign" not in api.app.store.get(pid)["export"]
    assert api.call("POST", "/api/campaigns/stream", {"campaign": ""})[1]["stream"] == ""


def test_the_preview_shows_the_banner_of_a_campaign(api):
    a, _ = make(api, "A", banner_pos="bottom-right", banner_pct=50)
    api.call("POST", f"/api/campaigns/{a}/banner?name=b.png", png_bytes((0, 0, 255, 255)))

    def shot(**more):
        code, jpg, _ = api.call("POST", "/api/editor/sample-preview", {"size": "large", **more}, raw=True)
        assert code == 200
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    plain, withb = shot(), shot(campaign=a)
    h, w = plain.shape[:2]
    corner = (slice(int(h * 0.80), int(h * 0.95)), slice(int(w * 0.55), int(w * 0.95)))
    diff = np.abs(withb[corner].astype(int) - plain[corner].astype(int)).sum(axis=2)
    assert (diff > 200).mean() > 0.3                                                          # a big red banner sits in the bottom right corner
    top = (slice(0, int(h * 0.5)), slice(0, w))
    assert np.abs(withb[top].astype(int) - plain[top].astype(int)).mean() < 2                 # and the rest of the picture is the same
    assert np.abs(shot(campaign="none").astype(int) - plain.astype(int)).mean() < 1           # "none" is the plain picture


def test_a_real_export_carries_the_banner_of_its_campaign_and_only_for_campaign_clips(api, video):
    a, _ = make(api, "A", banner_pos="top-left", banner_pct=50)
    api.call("POST", f"/api/campaigns/{a}/banner?name=b.png", png_bytes((255, 0, 255, 255), (200, 100)))      # a magenta banner, BGR (255, 0, 255) too
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and len(p["clips"]) >= 1 and all(c["render"] == "done" for c in p["clips"]))
    first = p["clips"][0]
    start = first["end"] + 1 if first["end"] + 12 < p["duration"] else max(0.0, first["start"] - 12)           # a second clip of its own, away from the first
    assert api.call("POST", f"/api/projects/{pid}/clips", {"start": start, "end": start + 10})[0] == 201
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and len(p["clips"]) == 2 and all(c["render"] == "done" for c in p["clips"]))

    def cover(i):
        code, data, _ = api.call("GET", f"/media/{pid}/clip/{i}/cover?t={api.token}", raw=True)
        assert code == 200
        return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR).astype(int)

    def magenta(img):
        h, w = img.shape[:2]
        region = img[int(h * 0.06):int(h * 0.09), int(w * 0.06):int(w * 0.3)]                                  # inside the top-left banner
        return region[..., 0].mean() > 200 and region[..., 1].mean() < 60 and region[..., 2].mean() > 200
    assert not magenta(cover(0)) and not magenta(cover(1))
    api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": a})
    api.call("POST", f"/api/projects/{pid}/clips/1", {"campaign": "none"})                                       # the second clip is not a campaign clip
    p = api.call("GET", f"/api/projects/{pid}")[1]
    assert p["clips"][0]["stale"] and not p["clips"][1]["stale"]                                                 # only the campaign clip needs exporting again
    api.call("POST", f"/api/projects/{pid}/export", {})
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    assert magenta(cover(0)) and not magenta(cover(1))
    checks = api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["checks"]
    assert next(r for r in checks if r["id"] == "banner")["ok"] is True                                          # exported with the banner
    api.call("POST", f"/api/campaigns/{a}", {"banner_pos": "bottom-right"})                                      # moving the banner makes the export out of date
    assert api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["stale"]


def test_the_streams_format_card_does_not_forget_the_campaign(api):
    a, _ = make(api, "A")
    api.call("POST", "/api/campaigns/stream", {"campaign": a})
    code, body, _ = api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "caption_style": "pop"}})        # what the card sends: it knows nothing about campaigns
    assert code == 200 and body["stream_format"]["campaign"] == a and body["stream_format"]["caption_style"] == "pop"
    code, body, _ = api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", "campaign": ""}})               # saying "none" out loud is not forgetting
    assert "campaign" not in body["stream_format"]


def test_the_page_is_a_sidebar_with_every_page_in_it():
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static"
    page, js = (static / "index.html").read_text(encoding="utf-8"), (static / "app.js").read_text(encoding="utf-8")
    assert 'id="side"' in page and 'id="menu-btn"' in page and 'class="topnav"' not in page and 'id="status-chip"' in page and 'id="settings-btn"' in page
    ids = ["nav-home", "nav-projects", "nav-download", "nav-streams", "nav-clips", "nav-editor", "nav-campaigns"]
    for nav in ids:
        assert f'id="{nav}"' in page and f"{nav.replace('nav-', '')}: [" in js                                               # a link in the sidebar and an entry in the script
    for route in ("'#/download'", "'#/streams'", "'#/clips'", "'#/editor'", "'#/campaigns'"):
        assert route in js
    assert "function dashboardView" in js and "function campaignsView" in js and "'.topnav'" not in js
    assert "href: '#/' }" not in js and "location.hash = '#/'" not in js                                                         # "back to the projects" goes to the projects list, not the dashboard
    css = (static / "style.css").read_text(encoding="utf-8")
    assert ".side{" in css and ".shell.open .side" in css and "max-width:860px" in css                                           # a drawer on a phone


def test_the_banner_can_sit_anywhere_in_the_picture_and_not_only_in_a_corner(api):
    img = np.zeros((50, 200, 4), np.uint8)
    img[:] = (0, 0, 255, 255)
    import os, tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "b.png")
        cv2.imwrite(path, img)
        free = brand.prepare_logo(path, (1080, 1920), {"logo": True, "logo_pct": 20, "logo_x": 50, "logo_y": 50})
        edge = brand.prepare_logo(path, (1080, 1920), {"logo": True, "logo_pct": 20, "logo_x": 100, "logo_y": 100})
    tw, th = free.inv_alpha.shape[1], free.inv_alpha.shape[0]
    assert (free.x, free.y) == (540 - tw // 2, 960 - th // 2)                                        # the middle of the banner is in the middle of the picture
    assert edge.x == 1080 - tw and edge.y == 1920 - th                                                # asked for the edge: kept inside the picture
    assert brand.clean_brand({"logo_x": 150, "logo_y": -4}) == {"logo_x": 100.0, "logo_y": 0.0} and brand.clean_brand({"logo_x": 20}) == {}      # both or neither
    assert brand.render_relevant({"logo": True, "logo_x": 30, "logo_y": 40})["logo_x"] == 30.0
    # in a campaign
    a, _ = make(api, "A", banner_pct=30)
    code, body, _ = api.call("POST", f"/api/campaigns/{a}", {"banner_x": 33.33, "banner_y": 71})
    one = body["campaigns"][0]
    assert code == 200 and (one["banner_x"], one["banner_y"]) == (33.3, 71.0)
    assert camp_mod.banner_brand(api.app.store.campaigns()[0])["logo_x"] == 33.3
    assert api.call("POST", f"/api/campaigns/{a}", {"name": "A2"})[1]["campaigns"][0]["banner_x"] == 33.3        # what is not sent stays
    code, body, _ = api.call("POST", f"/api/campaigns/{a}", {"banner_pos": "top-left", "banner_x": None, "banner_y": None})   # back to a corner
    assert body["campaigns"][0]["banner_x"] is None and body["campaigns"][0]["banner_pos"] == "top-left"
    sig_corner = camp_mod.signature({"id": a, "banner": {"file": "x.png", "rev": 1}, "banner_pos": "top-left", "banner_pct": 30, "banner_opacity": 100})
    assert sig_corner != camp_mod.signature({"id": a, "banner": {"file": "x.png", "rev": 1}, "banner_pos": "top-left", "banner_pct": 30, "banner_opacity": 100, "banner_x": 10, "banner_y": 10})
    # and in the picture
    api.call("POST", f"/api/campaigns/{a}/banner?name=b.png", png_bytes((0, 0, 255, 255)))
    api.call("POST", f"/api/campaigns/{a}", {"banner_x": 50, "banner_y": 50, "banner_pct": 50})

    def shot(**more):
        code, jpg, _ = api.call("POST", "/api/editor/sample-preview", {"size": "large", **more}, raw=True)
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    plain, withb = shot(), shot(campaign=a)
    h, w = plain.shape[:2]
    middle = (slice(int(h * 0.47), int(h * 0.53)), slice(int(w * 0.30), int(w * 0.70)))
    assert np.abs(withb[middle].astype(int) - plain[middle].astype(int)).sum(axis=2).mean() > 100         # a red banner sits in the middle of the picture
    corner = (slice(int(h * 0.85), int(h * 0.95)), slice(int(w * 0.6), int(w * 0.95)))
    assert np.abs(withb[corner].astype(int) - plain[corner].astype(int)).mean() < 2                    # and not in the bottom right corner any more


def test_a_project_can_be_started_inside_a_campaign_from_the_start_screen(api, video):
    cid = api.call("POST", "/api/campaigns", {"name": "Clip Up"})[1]["saved"]
    code, p, _ = api.call("POST", "/api/projects", {"path": str(video), "title": "Talk", "options": {"reframe": "center", "length": "short", "n": 1, "campaign": cid}})
    assert code == 201
    assert api.call("GET", f"/api/projects/{p['id']}")[1]["export"]["campaign"] == cid               # every clip of it is a campaign clip
    code, q, _ = api.call("POST", "/api/projects", {"path": str(video), "title": "Talk", "options": {"reframe": "center", "length": "short", "n": 1, "campaign": ""}})
    assert code == 201 and not api.call("GET", f"/api/projects/{q['id']}")[1]["export"].get("campaign")  # "No campaign" means none
    assert "campaign" not in api.call("GET", "/api/settings")[1] or not api.call("GET", "/api/settings")[1].get("campaign")   # and it is not remembered for the next project
    js = (__import__("pathlib").Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Campaign (optional)" in js and "campaign: state.campaign" in js


def test_the_title_words_are_added_when_missing_and_the_title_stays_within_what_youtube_allows():
    camp = {"id": "aaaaaaaa", "name": "A", "rules": {"title_words": ["GTA 6", "Foltyn"]}}
    got = camp_mod.apply_required({"title": "Foltyn follows a cop to see where it leads #gta #gaming"}, camp)["title"]
    assert got == "Foltyn follows a cop to see where it leads | GTA 6"                       # "Foltyn" was already there (any case); hashtags are not part of a title
    assert camp_mod.apply_required({"title": got}, camp)["title"] == got                       # and nothing is added twice
    long = camp_mod.apply_required({"title": "x" * 120}, camp)["title"]
    assert len(long) <= 100 and long.endswith("| GTA 6 | Foltyn")                            # the clip's own words give way, the required ones stay
    assert camp_mod.apply_required({"title": "Anything"}, {"rules": {}})["title"] == "Anything"
    assert "title" not in camp_mod.apply_required({}, camp)                                    # text without a title is left without one
    assert camp_mod.apply_required({"title": ""}, camp)["title"] == "GTA 6 | Foltyn"


def test_the_clips_page_shows_and_sets_the_campaign_of_each_clip(api):
    a, _ = make(api, "A", rules={"title_words": ["GTA 6"]})
    pid = stream_project(api, clips=1)
    row = api.call("GET", "/api/clips/day")[1]["clips"][0]
    assert row["campaign"] == "" and row["campaign_own"] == ""                              # no campaign yet
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"campaign": a})[0] == 200      # chosen on the card
    row = api.call("GET", "/api/clips/day")[1]["clips"][0]
    assert row["campaign"] == a and row["campaign_own"] == a
    api.call("POST", f"/api/projects/{pid}/clips/0", {"campaign": ""})                      # back to following the project
    api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": a})
    row = api.call("GET", "/api/clips/day")[1]["clips"][0]
    assert row["campaign"] == a and row["campaign_own"] == ""                               # in it through the project
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"campaign": "deadbeef"})[0] == 400


def test_post_text_written_before_the_campaign_was_chosen_shows_with_the_rules(api):
    a, _ = make(api, "A", rules={"hashtags": ["clipup"], "add_text": "Clipped with ClipUp", "title_words": ["GTA 6"]})
    pid = stream_project(api, clips=1)
    api.app.store.update(pid, lambda q: q["clips"][0].update(post={"title": "Kai chose violence", "description": "A wild moment.", "hashtags": ["#gta6"]}))
    shown = api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["post"]
    assert shown["title"] == "Kai chose violence" and "Clipped with ClipUp" not in shown["description"]          # no campaign yet: as written
    api.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": a})
    shown = api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["post"]
    assert shown["title"] == "Kai chose violence | GTA 6" and shown["description"].endswith("Clipped with ClipUp") and shown["hashtags"][0] == "#clipup"
