"""Sending a finished edit among your clips, and up to YouTube."""
import shutil
import subprocess
import time

import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)
from test_youtube import app_api, connect_in_app, google, make_project  # noqa: F401  (the app and the pretend Google live in test_youtube.py)

from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def wait_for(fn, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError("timed out")


def exported_edit(c, tmp_path, name="Cops unite", seconds=4):
    src = tmp_path / "talk.mp4"
    if not src.exists():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=blue:s=640x360:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=frequency=300:d={seconds}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    eid = c.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    c.call("POST", f"/api/videoeditor/{eid}", {"name": name, "captions": {"style": "pop", "lines": [{"start": 0.5, "end": 3.0, "text": "the cops join forces on the highway"}]}})
    assert c.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    st = wait_for(lambda: (s := c.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "done", st
    return eid


@needs_ffmpeg
def test_a_finished_edit_goes_among_the_clips_and_up_to_youtube(app_api, google, tmp_path):
    c = app_api
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=30:d=4", "-f", "lavfi", "-i", "sine=frequency=300:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    eid = c.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    c.call("POST", f"/api/videoeditor/{eid}", {"name": "Cops unite", "captions": {"style": "pop", "lines": [{"start": 0.5, "end": 3.0, "text": "the cops join forces on the highway"}]}})
    code, body = c.call("POST", f"/api/videoeditor/{eid}/send", {})
    assert code == 400 and "not been exported" in body["error"]                                  # nothing finished yet
    assert c.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    wait_for(lambda: c.call("GET", f"/api/videoeditor/{eid}/export")[1]["state"] == "done")
    code, r = c.call("POST", f"/api/videoeditor/{eid}/send", {})
    assert code == 201 and r["idx"] == 0 and r["title"] == "Cops unite" and r["again"] is False
    pid = r["pid"]
    # it is a normal project with one finished clip, never "out of date", that knows which edit it came from
    p = c.call("GET", f"/api/projects/{pid}")[1]
    clip = p["clips"][0]
    assert p["title"] == "Cops unite" and p["status"] == "ready" and p["edit"] == {"id": eid} and "source" not in p
    assert clip["render"] == "done" and clip["file"] == "clip_01.mp4" and clip["stale"] is False and clip["title"] == "Cops unite" and abs(clip["end"] - 4.0) < 0.4
    assert probe(str(c.store.dir(pid) / "clip_01.mp4")).width == 1080 and (c.store.dir(pid) / "transcript.json").is_file()
    # the Clips page lists it with the others
    rows = c.call("GET", "/api/clips/day")[1]["clips"]
    mine = [x for x in rows if x["pid"] == pid]
    assert len(mine) == 1 and mine[0]["streamer"] == "Video editor" and mine[0]["ready"] is True and mine[0]["title"] == "Cops unite"
    # what is said in it is used to write the post, and it goes to YouTube like any clip
    connect_in_app(c, google)
    plan = c.call("GET", f"/api/projects/{pid}/youtube")[1]["clips"][0]
    assert plan["ready"] is True and plan["title"].startswith("Cops unite") and plan["stale"] is False
    code, up = c.call("POST", f"/api/projects/{pid}/youtube", {"items": [{"idx": 0}], "privacy": "private"})
    assert code == 200 and up["queued"] == 1 and c.app.uploads.wait(30)
    assert google.insert_body["snippet"]["title"].startswith("Cops unite") and google.insert_body["status"]["privacyStatus"] == "private"
    y = c.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["youtube"]
    assert y["id"] == "vid123" and y["privacy"] == "private"
    # it is on YouTube now: sending the edit again makes a new clip instead of changing the one that was posted
    code, again = c.call("POST", f"/api/videoeditor/{eid}/send", {})
    assert code == 201 and again["again"] is False and again["pid"] != pid
    # deleting the edit leaves the clips alone
    assert c.call("DELETE", f"/api/videoeditor/{eid}")[0] == 200
    assert c.call("GET", f"/api/projects/{pid}")[0] == 200 and (c.store.dir(pid) / "clip_01.mp4").is_file()


@needs_ffmpeg
def test_sending_again_before_it_is_posted_updates_the_same_clip(app_api, tmp_path):
    c = app_api
    eid = exported_edit(c, tmp_path)
    first = c.call("POST", f"/api/videoeditor/{eid}/send", {})[1]
    c.call("POST", f"/api/projects/{first['pid']}/clips/0/post", {"title": "My own title", "description": "My own words"})          # you wrote the post text meanwhile
    c.call("POST", f"/api/videoeditor/{eid}", {"main": [{**c.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["main"][0], "out": 2.0}]})   # and made the video shorter
    c.call("POST", f"/api/videoeditor/{eid}/export", {})
    wait_for(lambda: (s := c.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] == "done" and s["seconds"] < 2.5)
    time.sleep(0.5)
    second = c.call("POST", f"/api/videoeditor/{eid}/send", {})[1]
    assert second["pid"] == first["pid"] and second["again"] is True
    p = c.call("GET", f"/api/projects/{first['pid']}")[1]
    assert len(p["clips"]) == 1 and abs(p["clips"][0]["end"] - 2.0) < 0.4 and p["clips"][0]["post"]["title"] == "My own title"          # the new video, the post text you wrote
    assert len(c.call("GET", "/api/projects")[1]) == 1


@needs_ffmpeg
def test_a_sent_clip_has_a_picture_on_the_clips_page_and_the_screen_has_the_buttons(api, tmp_path):
    from pathlib import Path
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=frequency=300:d=3", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    eid = api.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    api.call("POST", f"/api/videoeditor/{eid}/export", {})
    wait_for(lambda: api.call("GET", f"/api/videoeditor/{eid}/export")[1]["state"] == "done")
    pid = api.call("POST", f"/api/videoeditor/{eid}/send", {})[1]["pid"]
    code, data, _ = api.call("GET", f"/media/{pid}/thumb?s=0&t={api.token}", raw=True)              # there is no original video: the picture comes from the clip itself
    assert code == 200 and data[:2] == b"\xff\xd8"
    root = Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static"
    js, app_js = (root / "videoeditor.js").read_text(encoding="utf-8"), (root / "app.js").read_text(encoding="utf-8")
    assert "/send`" in js and "Add to my Clips" in js and "Post to YouTube (private)" in js and "p.edit ? h('a'" in app_js and "Open the edit" in app_js


@needs_ffmpeg
def test_an_edit_made_from_a_campaign_clip_is_sent_and_posted_in_that_campaign(app_api, google, tmp_path):
    c = app_api
    pid = make_project(c, n_ready=1)
    clip_file = c.store.dir(pid) / "clip_01_x.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=360x640:r=30:d=4", "-f", "lavfi", "-i", "sine=frequency=300:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip_file)], check=True)
    code, made = c.call("POST", "/api/campaigns", {"name": "Foltyn GTA 6", "rules": {"hashtags": ["#foltyn"], "add_text": "Clipped for Foltyn", "title_words": ["GTA 6"]}})
    cid = made["saved"]
    assert c.call("POST", f"/api/projects/{pid}/export-settings", {"campaign": cid})[0] == 200
    eid = c.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})[1]["doc"]["id"]
    assert c.call("POST", f"/api/videoeditor/{eid}", {"name": "Cop follow"})[0] == 200
    assert c.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    wait_for(lambda: c.call("GET", f"/api/videoeditor/{eid}/export")[1]["state"] == "done")
    code, r = c.call("POST", f"/api/videoeditor/{eid}/send", {})
    assert code == 201 and r["campaign"] == "Foltyn GTA 6"                                          # it came from a campaign clip, so it goes out for that campaign
    sent = c.call("GET", f"/api/projects/{r['pid']}")[1]
    assert sent["clips"][0]["campaign_id"] == cid
    connect_in_app(c, google)
    assert c.call("POST", f"/api/projects/{r['pid']}/youtube", {"items": [{"idx": 0}]})[1]["campaigns"] == ["Foltyn GTA 6"]
    assert c.app.uploads.wait(30)
    sn = google.insert_body["snippet"]
    assert "GTA 6" in sn["title"] and "Clipped for Foltyn" in sn["description"] and "#foltyn" in sn["description"]


@needs_ffmpeg
def test_an_edit_made_from_a_clip_with_no_campaign_stays_without_one(app_api, tmp_path):
    c = app_api
    pid = make_project(c, n_ready=1)
    clip_file = c.store.dir(pid) / "clip_01_x.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=360x640:r=30:d=3", "-f", "lavfi", "-i", "sine=frequency=300:d=3", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip_file)], check=True)
    c.call("POST", "/api/campaigns", {"name": "Other", "rules": {"add_text": "Other line"}})
    eid = c.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})[1]["doc"]["id"]
    assert c.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    wait_for(lambda: c.call("GET", f"/api/videoeditor/{eid}/export")[1]["state"] == "done")
    r = c.call("POST", f"/api/videoeditor/{eid}/send", {})[1]
    assert r["campaign"] == "" and c.call("GET", f"/api/projects/{r['pid']}")[1]["clips"][0]["campaign_id"] == ""


@needs_ffmpeg
def test_sending_an_edit_again_brings_its_project_to_the_top_of_the_projects_list(app_api, tmp_path):
    c = app_api
    eid = exported_edit(c, tmp_path)
    first = c.call("POST", f"/api/videoeditor/{eid}/send", {})[1]
    other = c.store.create(title="Another video", source=None, url=None, settings={}, export={})              # a project made after it
    c.store.update(other["id"], lambda q: q.update(created=time.time() + 5))
    assert [p["id"] for p in c.call("GET", "/api/projects")[1]][0] == other["id"]
    c.call("POST", f"/api/videoeditor/{eid}/export", {})
    wait_for(lambda: c.call("GET", f"/api/videoeditor/{eid}/export")[1]["state"] == "done")
    time.sleep(0.5)
    again = c.call("POST", f"/api/videoeditor/{eid}/send", {"again": True})[1]
    assert again["pid"] == first["pid"] and again["again"] is True
    assert c.store.get(first["pid"])["created"] > other_created(c, other["id"]) - 6                           # moved up to now
    c.store.update(other["id"], lambda q: q.update(created=time.time() - 100))
    assert [p["id"] for p in c.call("GET", "/api/projects")[1]][0] == first["pid"]


def other_created(c, pid):
    return c.store.get(pid)["created"]
