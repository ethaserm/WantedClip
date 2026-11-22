"""When a stream is done: delete the recording, keep the clips (only once every clip is exported)."""
import time
from pathlib import Path

from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)


def a_recording(api, wid="w1", clips=(("done", None),), name="stream.ts"):
    """A stream project with a recording file in the streams folder and clips in the given states; returns (pid, recording path, clip file)."""
    store = api.app.store
    rec = store.root / "streams" / wid / name
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_bytes(b"x" * 2048)
    pid = store.create(title="Streamer live", source=str(rec), url=None, settings={}, export={})["id"]
    items = []
    for i, (state, skip) in enumerate(clips):
        c = {"start": 1.0 + 20 * i, "end": 21.0 + 20 * i, "score": 50.0, "title": f"Clip {i}", "hook": "", "render": state, "uid": i + 1}
        if state == "done":
            f = store.dir(pid) / f"clip_{i + 1:02d}.mp4"
            f.write_bytes(b"video")
            c["file"] = f.name
        if skip:
            c["skipped"] = True
        items.append(c)
    store.update(pid, lambda q: q.update(stream=True, status="ready", clips=items))
    return pid, rec


def set_after(api, on=True):
    return api.call("POST", "/api/settings", {"stream_format": {"reframe": "facecam", **({"after": "delete"} if on else {})}})[1]["stream_format"]


def test_the_recording_goes_when_every_clip_is_exported_and_the_clips_stay(api):
    pid, rec = a_recording(api, clips=(("done", None), ("done", None), ("none", True)))              # two exported, one skipped
    sw = api.app.streams
    assert sw.sweep_footage() == 0 and rec.is_file()                                               # not switched on: nothing is touched
    assert set_after(api)["after"] == "delete"
    assert sw.sweep_footage() == 1 and not rec.exists()
    p = api.app.store.get(pid)
    assert p["footage_deleted"] is True and p["source"] is None and len(p["clips"]) == 2 + 1
    assert all((api.app.store.dir(pid) / c["file"]).is_file() for c in p["clips"] if c.get("file"))     # the exported clips are still there
    assert not rec.parent.exists()                                                                  # and the empty stream folder went with it
    assert sw.sweep_footage() == 0


def test_the_recording_stays_while_a_clip_still_needs_it_or_it_is_still_being_written(api):
    set_after(api)
    sw = api.app.streams
    waiting, rec1 = a_recording(api, "w1", clips=(("done", None), ("none", None)))                  # one clip not exported yet
    failed, rec2 = a_recording(api, "w2", clips=(("done", None), ("error", None)))                  # one failed: never throw away what could still fix it
    queued, rec3 = a_recording(api, "w3", clips=(("queued", None),))
    nothing, rec4 = a_recording(api, "w4", clips=())                                                # no clips at all: not this sweep's job
    live, rec5 = a_recording(api, "w5", clips=(("done", None),))
    sw._watches["w5"] = {"id": "w5", "status": "recording", "cur": {"project": live, "video": str(rec5)}, "back": {"state": "off"}, "parts": [{"project": live}]}
    back, rec6 = a_recording(api, "w6", clips=(("done", None),))
    sw._watches["w6"] = {"id": "w6", "status": "recording", "cur": None, "back": {"state": "scanning", "project": back}, "parts": []}
    assert sw.sweep_footage() == 0
    assert all(r.is_file() for r in (rec1, rec2, rec3, rec4, rec5, rec6))
    sw._watches["w5"]["status"] = "ended"                                                           # the stream is over: now it can go
    sw._watches["w6"]["back"] = {"state": "done", "project": back}
    assert sw.sweep_footage() == 2 and not rec5.exists() and not rec6.exists() and rec1.is_file() and rec2.is_file()
    store = api.app.store
    assert not store.get(waiting).get("footage_deleted") and store.get(live)["footage_deleted"] is True


def test_only_stream_recordings_are_ever_deleted_and_a_deleted_one_says_so_when_exporting(api):
    set_after(api)
    store, sw = api.app.store, api.app.streams
    mine = store.root / "uploads" / "my video.mp4"
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_bytes(b"x" * 100)
    pid = store.create(title="my video", source=str(mine), url=None, settings={}, export={})["id"]
    store.update(pid, lambda q: q.update(status="ready", clips=[{"start": 1.0, "end": 9.0, "score": 1.0, "title": "t", "hook": "", "render": "done", "file": "c.mp4", "uid": 1}]))
    assert sw.sweep_footage() == 0 and mine.is_file()                                               # a video of your own is not a stream recording
    gone, rec = a_recording(api, "w7", clips=(("done", None),))
    assert sw.sweep_footage() == 1
    code, _, _ = api.call("POST", f"/api/projects/{gone}/export", {"indexes": [0]})
    end = time.time() + 20
    while time.time() < end:
        c = api.call("GET", f"/api/projects/{gone}")[1]["clips"][0]
        if c["render"] == "error":
            break
        time.sleep(0.3)
    assert c["render"] == "error" and "recording of this stream was deleted" in c["error"] and "exported are kept" in c["error"]


def test_the_choice_is_kept_by_the_editor_and_shown_on_the_streams_card(api):
    set_after(api)
    api.call("POST", "/api/editor/apply", {"target": "streams", "reframe": "facecam", "layout": {"top": 10}})        # the Editor's Update does not forget it
    assert api.call("GET", "/api/status")[1]["stream_format"]["after"] == "delete"
    assert "after" not in set_after(api, on=False)                                                                  # "keep the recording" is the plain default
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "'When a stream is done'" in js and "'Delete the recording, keep the clips'" in js
