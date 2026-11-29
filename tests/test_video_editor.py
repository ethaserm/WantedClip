"""The video editor: its documents, the export, and the routes (clips from the app, downloads, files from this computer, uploads)."""
import shutil
import subprocess
import threading
import time

import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editdoc, editrender
from wantedclip.gui import edits as edits_mod
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def make_video(path, size="640x360", seconds=6, audio=True, rate=30, codec="libx264"):
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", codec, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def doc_with(tmp_path, specs):
    """A doc whose media are the given (name, kwargs) videos, with one whole piece each."""
    doc = editdoc.new_doc("Test")
    for name, kw in specs:
        f = make_video(tmp_path / name, **kw)
        i = probe(str(f))
        mid = editdoc.new_media_id(doc)
        doc["media"][mid] = editdoc.media_entry(mid, name, f, owned=False, duration=i.duration, width=i.width, height=i.height, fps=i.fps, audio=i.has_audio)
        doc["main"].append(editdoc.piece_for(doc, mid))
    return doc


# ---------------------------------------------------------------- the document

def test_the_browser_can_only_change_what_it_should():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "a.mp4", "/secret/a.mp4", owned=False, duration=10, width=1280, height=720, fps=30, audio=True)
    raw = {"name": "  My <edit>/1 ", "format": "wide", "res": "720", "fit": "fill", "id": "ffffffff", "created": 1, "media": {"m000002": {"path": "/etc/passwd"}},
           "main": [{"id": "c000001", "media": "m000001", "in": -5, "out": 99, "volume": 5, "path": "/etc/passwd"},
                    {"id": "c000001", "media": "m000001", "in": 4, "out": 4.01, "volume": "loud"},          # a repeated id, a piece shorter than the minimum, a volume that is not a number
                    {"media": "m999999", "in": 0, "out": 1}, "junk", {"media": ["m000001"]}]}
    out = editdoc.clean_doc(raw, doc, now=5.0)
    assert (out["id"], out["created"], out["updated"]) == (doc["id"], doc["created"], 5.0) and list(out["media"]) == ["m000001"] and out["media"]["m000001"]["path"] == "/secret/a.mp4"
    assert (out["name"], out["format"], out["res"], out["fit"]) == ("My edit1", "wide", "720", "fill")
    a, b = out["main"]
    assert (a["media"], a["in"], a["out"], a["volume"]) == ("m000001", 0.0, 10.0, 2.0) and a["id"] == "c000001"
    assert b["id"] != "c000001" and b["id"].startswith("c") and b["out"] - b["in"] >= editdoc.MIN_LEN - 1e-9 and b["volume"] == 1.0 and len(out["main"]) == 2
    bad = editdoc.clean_doc({"format": "round", "res": "4k", "fit": "x", "name": ""}, doc)
    assert (bad["format"], bad["res"], bad["fit"], bad["name"]) == ("vertical", "1080", "blur", "New video")
    assert len(editdoc.clean_doc({"main": [{"media": "m000001", "in": 0, "out": 1}] * 500}, doc)["main"]) == editdoc.MAX_CLIPS
    assert "path" not in editdoc.public_doc(out)["media"]["m000001"] and editdoc.public_doc(out)["duration"] == pytest.approx(10.0 + 0.1, abs=0.01)


def test_a_piece_and_the_length_of_an_edit():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "a.mp4", "/a.mp4", owned=False, duration=8.0, width=640, height=360, fps=30, audio=True)
    p = editdoc.piece_for(doc, "m000001")
    assert (p["in"], p["out"]) == (0.0, 8.0) and editdoc.piece_for(doc, "nope") is None
    q = editdoc.piece_for(doc, "m000001", 7.99, 20)
    assert q["out"] == 8.0 and q["in"] <= 8.0 - editdoc.MIN_LEN + 1e-9
    doc["main"] = [p, editdoc.piece_for(doc, "m000001", 2, 4.5)]
    assert editdoc.duration(doc) == pytest.approx(10.5) and editdoc.summary(doc)["pieces"] == 2 and editdoc.summary(doc)["thumb"] == {"media": "m000001", "t": 0.0, "strip": None}


# ---------------------------------------------------------------- the export

@needs_ffmpeg
@pytest.mark.parametrize("fit", ["blur", "fill", "black"])
def test_the_export_joins_the_pieces_in_the_shape_of_the_canvas(tmp_path, fit):
    doc = doc_with(tmp_path, [("wide.mp4", {}), ("tall.mp4", {"size": "360x640", "seconds": 4, "audio": False, "rate": 25})])
    m1, m2 = list(doc["media"])
    doc["main"] = [editdoc.piece_for(doc, m1, 1.0, 3.5), editdoc.piece_for(doc, m2, 0.5, 2.5), editdoc.piece_for(doc, m1, 4.0, 5.0)]
    doc["fit"] = fit
    doc["main"][0]["volume"] = 0.5
    seen = []
    out = editrender.export(doc, tmp_path / "out" / "r.mp4", on_progress=seen.append)
    info = probe(str(out))
    assert (info.width, info.height) == (1080, 1920) and info.has_audio and abs(info.duration - 5.5) < 0.2
    assert seen and seen[-1] == 1.0 and all(0 <= f <= 1 for f in seen) and not list((tmp_path / "out").glob("*.part*"))
    doc["format"], doc["res"] = "wide", "720"
    assert probe(str(editrender.export(doc, tmp_path / "w.mp4"))).width == 1280


@needs_ffmpeg
def test_a_long_graph_goes_through_a_file_and_nothing_to_export_is_said_plainly(tmp_path, monkeypatch):
    doc = doc_with(tmp_path, [("a.mp4", {"seconds": 3})])
    mid = list(doc["media"])[0]
    doc["main"] = [editdoc.piece_for(doc, mid, k * 0.2, k * 0.2 + 0.2) for k in range(5)]
    monkeypatch.setattr(editrender, "INLINE_LIMIT", 10)                                  # force the filter-script path
    out = editrender.export(doc, tmp_path / "s.mp4")
    assert abs(probe(str(out)).duration - 1.0) < 0.2
    with pytest.raises(editrender.ExportError, match="nothing on the timeline"):
        editrender.build({**doc, "main": []}, "x.mp4")
    (tmp_path / "a.mp4").unlink()
    with pytest.raises(editrender.ExportError, match="not on this computer"):
        editrender.build(doc, "x.mp4")


@needs_ffmpeg
def test_an_export_can_be_cancelled(tmp_path):
    doc = doc_with(tmp_path, [("a.mp4", {"seconds": 30, "size": "1280x720"})])
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(editrender.ExportError, match="Cancelled"):
        editrender.export(doc, tmp_path / "c.mp4", cancel=cancel)
    assert not (tmp_path / "c.mp4").exists() and not list(tmp_path.glob("*.part*"))


# ---------------------------------------------------------------- the routes

def wait_for(fn, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.3)
    raise AssertionError("timed out")


def clip_project(api, tmp_path, title="Rocket launch"):
    store = api.app.store
    p = store.create(title="gamer", source=None, url=None, settings=store.settings(), export={})
    make_video(store.dir(p["id"]) / "clip_01.mp4", size="360x640", seconds=5)
    clip = {"start": 5.0, "end": 10.0, "score": 60.0, "title": title, "hook": "", "reason": "", "scores": {}, "scorer": "chat", "render": "done", "pct": 0,
            "file": "clip_01.mp4", "layout": None, "error": "", "uid": 1}
    store.update(p["id"], lambda q: q.update(status="ready", clips=[clip]))
    return p["id"]


@needs_ffmpeg
def test_make_an_edit_from_a_clip_of_the_app_and_export_it(api, tmp_path):
    pid = clip_project(api, tmp_path)
    lib = api.call("GET", "/api/videoeditor/library")[1]
    assert [(c["pid"], c["idx"], c["title"], c["seconds"]) for c in lib["clips"]] == [(pid, 0, "Rocket launch", 5.0)] and lib["downloads"] == []
    code, body, _ = api.call("POST", "/api/videoeditor", {"name": "My first edit", "add": {"clip": {"pid": pid, "idx": 0}}})
    doc = body["doc"]
    assert code == 201 and doc["name"] == "My first edit" and len(doc["main"]) == 1 and doc["duration"] == pytest.approx(5.0, abs=0.2)
    eid, (mid, m) = doc["id"], next(iter(doc["media"].items()))
    assert "path" not in m and m["owned"] is True and (m["w"], m["h"]) == (360, 640) and m["audio"] is True
    assert api.call("GET", "/api/videoeditor")[1]["edits"][0]["id"] == eid
    # the video plays through its own route, with Range; the strip of small pictures appears in the background
    code, data, hdr = api.call("GET", f"/media/edit/{eid}/{mid}?t={api.token}", raw=True)
    assert code == 200 and data[4:8] == b"ftyp"
    wait_for(lambda: api.call("GET", f"/media/edit/{eid}/{mid}/strip?t={api.token}", raw=True)[0] == 200)
    assert api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["media"][mid]["strip"]["n"] >= 8
    # cut the clip in two, drop the middle, save
    piece = doc["main"][0]
    left = {**piece, "out": 1.5}
    right = {**piece, "id": "c0000aa", "in": 3.5}
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}", {"main": [left, right], "format": "square", "fit": "black", "name": "Cut"})
    saved = body["doc"]
    assert code == 200 and saved["format"] == "square" and [(p["in"], p["out"]) for p in saved["main"]] == [(0.0, 1.5), (3.5, 5.0)] and saved["duration"] == pytest.approx(3.0, abs=0.1)
    # export it
    assert api.call("GET", f"/api/videoeditor/{eid}/export")[1] == {"state": "none"}
    assert api.call("GET", f"/media/edit/{eid}/export?t={api.token}")[0] == 400
    assert api.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "done" and st["file"] == "Cut.mp4" and st["pct"] == 1.0
    code, data, hdr = api.call("GET", f"/media/edit/{eid}/export?t={api.token}&dl=1", raw=True)
    assert code == 200 and "attachment" in hdr["Content-Disposition"]
    out = tmp_path / "result.mp4"
    out.write_bytes(data)
    info = probe(str(out))
    assert (info.width, info.height) == (1080, 1080) and abs(info.duration - 3.0) < 0.3 and info.has_audio
    # deleting the edit deletes everything of it, but not the clip it came from
    assert api.call("DELETE", f"/api/videoeditor/{eid}")[0] == 200 and not (api.app.store.root / "edits" / eid).exists()
    assert api.call("GET", f"/api/videoeditor/{eid}")[0] == 404 and (api.app.store.dir(pid) / "clip_01.mp4").is_file()


@needs_ffmpeg
def test_a_copy_is_saved_into_the_export_folder_when_one_is_chosen(api, tmp_path):
    pid = clip_project(api, tmp_path)
    folder = tmp_path / "OneDrive"
    api.app.store.save_settings({"export_folder": str(folder)})
    eid = api.call("POST", "/api/videoeditor", {"name": "Copy me", "add": {"clip": {"pid": pid, "idx": 0}}})[1]["doc"]["id"]
    api.call("POST", f"/api/videoeditor/{eid}/export", {})
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "done" and st["saved_to"] and (folder / "Copy me.mp4").is_file() or any(folder.rglob("Copy me.mp4"))


@needs_ffmpeg
def test_videos_from_this_computer_downloads_and_uploads(api, tmp_path):
    eid = api.call("POST", "/api/videoeditor", {})[1]["doc"]["id"]
    mkv = make_video(tmp_path / "stream.mkv", seconds=4)
    # a file chosen on this computer is used where it is; a format a browser can't play gets a small preview copy made for it
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(mkv)})
    m = body["media"]
    assert code == 201 and m["owned"] is False and m["proxy"] == "pending" and m["duration"] == pytest.approx(4.0, abs=0.2)
    assert api.call("GET", f"/media/edit/{eid}/{m['id']}?t={api.token}")[0] == 400            # not ready yet: said plainly, not a broken video
    wait_for(lambda: api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["media"][m["id"]]["proxy"] == "ready")
    code, data, _ = api.call("GET", f"/media/edit/{eid}/{m['id']}?t={api.token}", raw=True)
    assert code == 200 and data[4:8] == b"ftyp" and mkv.is_file()
    for bad in ({"path": "relative.mp4"}, {"path": str(tmp_path / "nope.mp4")}, {"path": str(tmp_path / "x.txt")}, {}, {"clip": {"pid": "0123456789", "idx": 0}}, {"download": "zzz"}):
        (tmp_path / "x.txt").write_text("hi")
        assert api.call("POST", f"/api/videoeditor/{eid}/media", bad)[0] in (400, 404), bad
    # a file that is not a video is refused and leaves nothing behind
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video at all")
    assert api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(junk)})[0] == 400
    # an upload is kept in the edit's folder; removing the medium takes its pieces out of the timeline and deletes the copy
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/upload?name=dragged%20in.mp4", make_video(tmp_path / "u.mp4", seconds=3).read_bytes())
    up = body["media"]
    assert code == 201 and up["owned"] is True and up["name"] == "dragged in" and api.call("POST", f"/api/videoeditor/{eid}/upload?name=x.txt", b"hello")[0] == 400
    piece = editdoc.piece_for({"media": {up["id"]: {**up, "path": "x"}}}, up["id"])
    api.call("POST", f"/api/videoeditor/{eid}", {"main": [piece]})
    folder = api.app.store.root / "edits" / eid / "media"
    assert len([f for f in folder.glob("up_*")]) == 1
    code, body, _ = api.call("DELETE", f"/api/videoeditor/{eid}/media/{up['id']}")
    assert code == 200 and up["id"] not in body["doc"]["media"] and body["doc"]["main"] == [] and not list(folder.glob("up_*")) and mkv.is_file()
    assert api.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 400                    # nothing on the timeline
    assert "nothing on the timeline" in api.call("POST", f"/api/videoeditor/{eid}/export", {})[1]["error"]


@needs_ffmpeg
def test_a_finished_download_can_be_added_and_the_routes_need_the_token(api, tmp_path):
    f = api.app.fetcher
    d = f.dir / "abc1234567"
    d.mkdir(parents=True)
    make_video(d / "stream.mp4", seconds=3)
    with f.lock:
        f._items.append({"id": "abc1234567", "url": "https://x", "quality": "best", "status": "done", "progress": 1.0, "message": "", "error": "", "title": "A stream", "file": "stream.mp4",
                         "size": 1, "created": time.time(), "minutes": 0, "live": False})
    assert [x["title"] for x in api.call("GET", "/api/videoeditor/library")[1]["downloads"]] == ["A stream"]
    code, body, _ = api.call("POST", "/api/videoeditor", {"add": {"download": "abc1234567"}})
    doc = body["doc"]
    assert code == 201 and next(iter(doc["media"].values()))["name"] == "A stream" and next(iter(doc["media"].values()))["owned"] is False
    api.call("DELETE", f"/api/videoeditor/{doc['id']}")
    assert (d / "stream.mp4").is_file()                                                         # the download itself is never touched
    assert api.call("GET", "/api/videoeditor", token=False)[0] in (401, 403)
    assert api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": "0123456789", "idx": 0}}})[0] == 404
    assert api.call("GET", "/api/videoeditor")[1]["edits"] == []                                # a failed first add leaves no empty edit behind


def test_a_browser_can_only_play_what_it_can_play(tmp_path):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not installed")
    assert edits_mod.browser_can_play(make_video(tmp_path / "a.mp4", seconds=1)) is True
    assert edits_mod.browser_can_play(make_video(tmp_path / "b.mkv", seconds=1)) is False            # not a container a browser plays
    assert edits_mod.browser_can_play(make_video(tmp_path / "c.mp4", seconds=1, codec="mpeg4")) is False     # a codec it does not play
    assert edits_mod.browser_can_play(tmp_path / "missing.mp4") is False


def test_the_video_editor_page_is_wired_into_the_app(api):
    from pathlib import Path
    static = Path(srv_static())
    page, app_js, ve_js = (static / "index.html").read_text(encoding="utf-8"), (static / "app.js").read_text(encoding="utf-8"), (static / "videoeditor.js").read_text(encoding="utf-8")
    assert page.index("/static/videoeditor.js") < page.index("/static/app.js") and 'href="#/video" id="nav-video"' in page      # its script comes first, and it has its sidebar link
    assert "videoPage" in app_js and "WantedVideoEditor" in app_js and "openInVideoEditor" in app_js and "window.WantedVideoEditor" in ve_js
    code, data, hdr = api.call("GET", "/static/videoeditor.js", raw=True)
    assert code == 200 and b"WantedVideoEditor" in data and "javascript" in hdr["Content-Type"]


def srv_static():
    from wantedclip.gui import server as srv
    return srv.STATIC


def test_a_clip_opened_in_the_video_editor_gets_its_title_back_as_text_you_can_change(api, video):
    from test_gui import create
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"screen_text": "WATCH THIS CAR"})[0] == 200
    code, d, _ = api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}, "untitled": True}})
    assert code in (200, 201)
    doc = d["doc"]
    assert len(doc["main"]) == 1
    texts = [o for o in doc["overlays"] if o["kind"] == "text"]
    assert len(texts) == 1 and texts[0]["text"] == "WATCH THIS CAR" and texts[0]["start"] == 0 and texts[0]["end"] > 1
    # without asking for it (or when nothing is written on the clip) the clip comes as it is, with no extra text
    code, d, _ = api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})
    assert code in (200, 201) and d["doc"]["overlays"] == []


def test_a_clip_already_in_an_edit_can_get_its_title_as_text_you_can_change(api, video):
    from test_gui import create
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"screen_text": "OLD EDIT TITLE"})[0] == 200
    code, d, _ = api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})      # an edit made the old way: the title is in the picture
    eid, doc = d["doc"]["id"], d["doc"]
    old = doc["main"][0]["media"]
    code, r, _ = api.call("POST", f"/api/videoeditor/{eid}/media/{old}/untitle", {})
    assert code == 200
    new_doc = r["doc"]
    assert old not in new_doc["media"] and new_doc["main"][0]["media"] != old and len(new_doc["main"]) == 1
    texts = [o for o in new_doc["overlays"] if o["kind"] == "text"]
    assert len(texts) == 1 and texts[0]["text"] == "OLD EDIT TITLE" and texts[0]["start"] == 0 and texts[0]["end"] > 1
    assert api.call("POST", f"/api/videoeditor/{eid}/media/{new_doc['main'][0]['media']}/untitle", {})[0] == 400     # no longer a copy of an exported clip


def test_when_the_original_is_gone_the_old_title_is_covered_with_a_bar_and_the_new_words_go_on_it(api, video):
    from test_gui import create
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    api.call("POST", f"/api/projects/{pid}/clips/0", {"screen_text": "GONE"})
    d = api.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})[1]
    api.app.store.update(pid, lambda q: q.update(footage_deleted=True, source=str(video) + ".missing"))
    eid, mid = d["doc"]["id"], d["doc"]["main"][0]["media"]
    code, r, _ = api.call("POST", f"/api/videoeditor/{eid}/media/{mid}/untitle", {})
    assert code == 200 and r["covered"] is True
    ov = r["doc"]["overlays"]
    assert [o["kind"] for o in ov] == ["image", "text"] and ov[1]["text"] == "GONE" and ov[0]["size"] == 100 and ov[0]["start"] == 0
    assert r["doc"]["main"][0]["media"] == mid                                    # the clip itself is untouched
