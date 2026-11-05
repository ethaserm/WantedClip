"""Formats, download-all zip, adding and removing clips, stable file names."""
import io
import json
import zipfile

import pytest
from test_gui import api, create, video  # noqa: F401  (the fixtures live in test_gui.py)

from freeopusclip.gui.store import render_signature
from freeopusclip.media import probe
from freeopusclip.presets import output_size


@pytest.mark.parametrize("res,fmt,expected", [
    ("1080", "vertical", (1080, 1920)), ("720", "vertical", (720, 1280)),
    ("1080", "square", (1080, 1080)), ("720", "square", (720, 720)),
    ("1080", "portrait", (1080, 1350)), ("720", "portrait", (720, 900)),
    ("1080", "wide", (1920, 1080)), ("720", "wide", (1280, 720)),
    ("junk", "junk", (1080, 1920)),
])
def test_output_sizes(res, fmt, expected):
    w, h = output_size(res, fmt)
    assert (w, h) == expected and w % 2 == 0 and h % 2 == 0


def test_old_exports_are_not_flagged_as_edited_by_the_new_format_option():
    clip = {"start": 1.0, "end": 9.0, "hook": "hi"}
    old_export = {"hook": True, "caption_style": "pop", "reframe": "auto", "res": "720"}   # made before formats existed
    old_signature = {"start": 1.0, "end": 9.0, "hook": "hi", "style": "pop", "reframe": "auto", "res": "720"}
    assert render_signature(clip, old_export) == old_signature
    assert render_signature(clip, {**old_export, "format": "vertical"}) == old_signature
    assert render_signature(clip, {**old_export, "format": "square"}) != old_signature


def test_formats_render_at_the_right_size_and_changing_format_marks_clips_stale(api, video):
    pid = create(api, video, format="square", res="720")
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"] and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["format"] == "square"
    info = probe(str(api.app.store.dir(pid) / p["clips"][0]["file"]))
    assert (info.width, info.height) == (720, 720)

    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"format": "portrait"})
    assert p["export"]["format"] == "portrait" and all(c["stale"] for c in p["clips"])
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    info = probe(str(api.app.store.dir(pid) / p["clips"][0]["file"]))
    assert (info.width, info.height) == (720, 900)

    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"format": "bogus"})[1]["export"]["format"] == "portrait"


def test_download_all_zip(api, video):
    pid = create(api, video, auto_render=False)
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.call("GET", f"/media/{pid}/zip?t={api.token}")[0] == 404          # nothing exported yet
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    code, data, hdr = api.call("GET", f"/media/{pid}/zip?t={api.token}", raw=True)
    assert code == 200 and "attachment" in hdr["Content-Disposition"] and hdr["Content-Disposition"].endswith('.zip"')
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    assert "clips.txt" in names and sum(n.endswith(".mp4") for n in names) == len(p["clips"])
    listing = z.read("clips.txt").decode()
    assert p["clips"][0]["title"] in listing and p["clips"][0]["file"] in listing


def add_clip(api, pid, start, end, title=None):
    body = {"start": start, "end": end}
    if title:
        body["title"] = title
    return api.call("POST", f"/api/projects/{pid}/clips", body)


def test_adding_a_clip_by_hand(api, video):
    pid = create(api, video, auto_render=False, n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready")
    n = len(p["clips"])
    code, p2, _ = add_clip(api, pid, "0:02", "0:09", "My own moment")
    assert code == 201 and len(p2["clips"]) == n + 1
    new = p2["clips"][-1]
    assert new["title"] == "My own moment" and new["scorer"] == "manual" and new["render"] == "none"
    assert (new["start"], new["end"]) == (2.0, 9.0) and new["uid"] not in [c["uid"] for c in p2["clips"][:-1]]

    code, p3, _ = add_clip(api, pid, 3, 11)                                    # no title given: named from the speech
    assert code == 201 and p3["clips"][-1]["title"] not in ("", "Custom clip") and p3["clips"][-1]["hook"]

    assert add_clip(api, pid, 5, 6)[0] == 400                                  # under 3 seconds
    assert add_clip(api, pid, 13.5, 14)[0] == 400                              # runs past the end: clamped, then too short
    assert add_clip(api, pid, "abc", 9)[0] == 400
    code, p4, _ = add_clip(api, pid, 8, 500)                                   # clamped to the video's length
    assert code == 201 and p4["clips"][-1]["end"] == 14.0


def test_removing_clips_never_deletes_another_clips_video(api, video):
    pid = create(api, video, auto_render=False, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    add_clip(api, pid, 1, 6, "Second")
    _, p, _ = add_clip(api, pid, 7, 13, "Third")
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    folder = api.app.store.dir(pid)
    files = [c["file"] for c in p["clips"]]
    assert len(set(files)) == len(files) >= 3 and all((folder / f).is_file() for f in files)

    # remove the middle one: its video goes, the others stay
    _, p, _ = api.call("DELETE", f"/api/projects/{pid}/clips/1")
    assert len(p["clips"]) == len(files) - 1
    assert not (folder / files[1]).exists() and (folder / files[0]).is_file() and (folder / files[2]).is_file()

    # now add a new clip and export ONLY that one: the old third clip's video must survive
    add_clip(api, pid, 2, 8, "Fourth")
    last = len(p["clips"])                                                     # index of the new clip
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [last]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][last]["render"] == "done")
    assert (folder / files[2]).is_file(), "an unrelated clip's video was deleted"
    assert api.call("GET", f"/media/{pid}/clip/1?t={api.token}", raw=True)[0] == 200   # the old third clip, now #2
    assert p["clips"][last]["file"] not in (files[0], files[2])

    assert api.call("DELETE", f"/api/projects/{pid}/clips/99")[0] == 404


def test_re_exporting_replaces_the_old_file_instead_of_piling_up(api, video):
    pid = create(api, video, auto_render=False, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    api.wait(pid, lambda p: p["clips"][0]["render"] == "done")
    api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "A different title now"})
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    assert len(list(api.app.store.dir(pid).glob("clip_*.mp4"))) == 1
    assert (api.app.store.dir(pid) / p["clips"][0]["file"]).is_file()


# ---------------------------------------------------------------- editing caption text

def read_text(api, pid, i=0):
    return api.call("GET", f"/api/projects/{pid}/clips/{i}/text")


def test_fixing_caption_text_end_to_end(api, video):
    pid = create(api, video, reframe="center", res="720")
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"] and all(c["render"] == "done" for c in p["clips"]))
    code, data, _ = read_text(api, pid)
    original = data["text"]
    assert code == 200 and data["edited"] is False and len(original.split()) > 5
    assert p["clips"][0]["captions_edited"] is False and not p["clips"][0]["stale"]

    words = original.split()
    words[2] = "BANANAS"                                                    # fix one word
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": " ".join(words)})
    assert code == 200 and clip["captions_edited"] is True and clip["stale"] is True
    assert "words_override" not in clip and "override_range" not in clip     # the API doesn't ship every word around
    assert read_text(api, pid)[1] == {"text": " ".join(words), "edited": True}

    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    ass = (api.app.store.dir(pid) / ".work" / f"clip_{p['clips'][0]['uid']:02d}.ass").read_text()
    assert "BANANAS" in ass                                                 # the fix is on the real video

    # putting the original text back is the same as never editing
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": original})
    assert clip["captions_edited"] is False and clip["stale"] is True       # the video still has the old words
    api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": "totally new words"})
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/text", {"reset": True})
    assert clip["captions_edited"] is False and read_text(api, pid)[1]["text"] == original


def test_caption_edit_survives_trimming_and_validates_input(api, video):
    pid = create(api, video, auto_render=False, n=1, reframe="center")
    api.wait(pid, lambda p: p["status"] == "ready")
    original = read_text(api, pid)[1]["text"]
    api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": original.replace(original.split()[0], "ZED", 1)})
    clip = api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]
    api.call("POST", f"/api/projects/{pid}/clips/0", {"start": clip["start"], "end": min(clip["end"] + 1, 14)})
    text = read_text(api, pid)[1]["text"]
    assert text.startswith("ZED") and read_text(api, pid)[1]["edited"] is True       # still edited after a trim

    assert api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": 123})[0] == 400
    assert api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": "x " * 5000})[0] == 400
    assert api.call("POST", f"/api/projects/{pid}/clips/0/text", {})[0] == 400
    assert api.call("GET", f"/api/projects/{pid}/clips/99/text")[0] == 404
    assert api.call("POST", f"/api/projects/{pid}/clips/99/text", {"text": "a"})[0] == 404

    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": ""})   # no captions at all
    assert code == 200 and clip["captions_edited"] is True and read_text(api, pid)[1]["text"] == ""
