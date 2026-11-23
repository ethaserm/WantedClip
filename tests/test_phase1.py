"""Formats, download-all zip, adding and removing clips, stable file names."""
import io
import json
import subprocess
import zipfile
from pathlib import Path

import pytest
from test_gui import api, create, video  # noqa: F401  (the fixtures live in test_gui.py)

from wantedclip.gui.store import render_signature
from wantedclip.media import probe
from wantedclip.presets import output_size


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
    # every export also leaves "post notes.txt": title, description and tags of each clip (in the zip and in the project folder)
    zipped = z.read("post notes.txt").decode()
    on_disk = (api.app.store.dir(pid) / "post notes.txt").read_text(encoding="utf-8")
    for text in (zipped, on_disk):
        assert all(f"FILE: {c['file']}" in text and c['title'] in text for c in p["clips"])
        assert text.count("DESCRIPTION:") == len(p["clips"]) and "HASHTAGS:" in text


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


# ---------------------------------------------------------------- post-ready text

def test_post_text_works_without_an_ai_and_with_one(api, video, monkeypatch):
    from test_gui import FakeWriter

    from wantedclip import llm as llm_mod
    from wantedclip.gui import server as srv

    pid = create(api, video, auto_render=False, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    add_clip(api, pid, 1, 8, "Second")                                         # two clips to work with

    # no AI at all: the simple rule-based version still gives something usable
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: (_ for _ in ()).throw(llm_mod.LLMError("nope")))
    code, p, _ = api.call("POST", f"/api/projects/{pid}/post-text", {"platform": "instagram"})
    assert code == 200 and p["_used_ai"] == 0 and "Groq key" in p["_ai_error"]
    post = p["clips"][0]["post"]
    assert post["ai"] is False and post["platform"] == "instagram" and post["description"]
    assert all(t.startswith("#") for t in post["hashtags"]) and len(post["hashtags"]) <= 8

    # with an AI: its words are used, only for the clips asked about
    api.call("POST", "/api/settings", {"groq_key": "gsk_test"})
    reply = {"clips": [{"id": 0, "description": "A short and honest description of this clip.",
                        "hashtags": ["#Money", "#tips", "#money"]}]}
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(reply))
    code, p, _ = api.call("POST", f"/api/projects/{pid}/post-text", {"indexes": [0], "platform": "shorts"})
    assert code == 200 and p["_used_ai"] == 1
    post = p["clips"][0]["post"]
    assert post.pop("tags")[0] == "shorts"
    assert post == {"description": "A short and honest description of this clip.",
                    "hashtags": ["#money", "#tips"], "ai": True, "platform": "shorts"}
    assert p["clips"][1]["post"]["platform"] == "instagram"                    # untouched

    # an AI that fails still leaves a rule-based post instead of an error
    monkeypatch.setattr(srv, "make_llm", lambda provider, **k: FakeWriter(llm_mod.LLMError("rate limited")))
    code, p, _ = api.call("POST", f"/api/projects/{pid}/post-text", {"indexes": [1]})
    assert code == 200 and p["_used_ai"] == 0 and "rate limited" in p["_ai_error"] and p["clips"][1]["post"]["description"]

    assert api.call("POST", f"/api/projects/{pid}/post-text", {"indexes": [99]})[0] == 400
    assert api.call("POST", "/api/projects/0123456789/post-text", {})[0] == 404


def test_saving_post_edits_and_the_zip_includes_them(api, video):
    pid = create(api, video, auto_render=False, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post",
                             {"description": "My own words \U0001F525 #fyp", "hashtags": "#One, #two  #One", "platform": "tiktok"})
    assert code == 200
    assert clip["post"] == {"description": "My own words", "hashtags": ["#one", "#two"], "platform": "tiktok",
                           "ai": False, "edited": True}
    assert api.call("POST", f"/api/projects/{pid}/clips/0/post", {"description": 5})[0] == 400
    assert api.call("POST", f"/api/projects/{pid}/clips/99/post", {"description": "x"})[0] == 404

    _, p, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post", {"platform": "nonsense"})   # keeps the saved text
    assert p["post"]["description"] == "My own words" and p["post"]["platform"] == "tiktok"

    api.call("POST", f"/api/projects/{pid}/export", {})
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    _, data, _ = api.call("GET", f"/media/{pid}/zip?t={api.token}", raw=True)
    listing = zipfile.ZipFile(io.BytesIO(data)).read("clips.txt").decode()
    assert "My own words" in listing and "#one #two" in listing and "TikTok" in listing


def test_post_text_does_not_make_exported_clips_stale(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    _, p, _ = api.call("POST", f"/api/projects/{pid}/post-text", {})
    assert p["clips"][0]["post"]["description"] and not any(c["stale"] for c in p["clips"])


# ---------------------------------------------------------------- tighten (cut ums and pauses)

def test_old_exports_are_not_flagged_by_the_tighten_option():
    clip = {"start": 1.0, "end": 9.0, "hook": "hi"}
    old_export = {"hook": True, "caption_style": "pop", "reframe": "auto", "res": "720"}
    base = render_signature(clip, old_export)
    assert render_signature(clip, {**old_export, "tighten": "off"}) == base
    assert render_signature(clip, {**old_export, "tighten": "natural"}) != base
    assert render_signature(clip, {**old_export, "tighten": "natural"}) != render_signature(clip, {**old_export, "tighten": "tight"})


def test_tighten_setting_marks_clips_stale_and_ignores_junk(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"] and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["tighten"] == "off" and p["clips"][0]["tightened"] == 0 and not p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"tighten": "natural"})
    assert p["export"]["tighten"] == "natural" and p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"tighten": "extreme"})
    assert p["export"]["tighten"] == "natural"                                   # invalid value keeps today's


def test_exporting_with_tighten_makes_a_shorter_clip_with_matching_captions(api, video, monkeypatch):
    from wantedclip import pipeline
    speech = [{"w": w, "s": round(s, 2), "e": round(s + 0.35, 2)} for w, s in [
        ("here", 0.6), ("is", 1.0), ("the", 1.4), ("thing.", 1.8), ("People", 2.4), ("forget", 2.8),
        ("sleep", 8.6), ("matters", 9.0), ("most", 9.4), ("of", 9.8), ("all.", 10.2)]]
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 14.0, "model": "base",
                                                                  "words": speech})
    pid = create(api, video, auto_render=False, n=1, reframe="center", res="720", tighten="tight")
    p = api.wait(pid, lambda p: p["status"] == "ready")
    assert p["export"]["tighten"] == "tight"                                      # chosen when creating the project
    add_clip(api, pid, 0, 12, "Whole thing")
    i = len(p["clips"])                                                           # index of the new clip
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [i]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][i]["render"] == "done")
    c = p["clips"][i]
    assert 3 < c["tightened"] < 9 and not c["stale"]
    info = probe(str(api.app.store.dir(pid) / c["file"]))
    assert abs(info.duration - (12 - c["tightened"])) < 0.4

    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"tighten": "off"})
    assert p["clips"][i]["stale"]
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [i]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][i]["render"] == "done" and not p["clips"][i]["stale"])
    assert p["clips"][i]["tightened"] == 0
    assert abs(probe(str(api.app.store.dir(pid) / p["clips"][i]["file"])).duration - 12) < 0.4


def test_status_reports_whether_a_gpu_was_found(api, monkeypatch):
    from wantedclip.gui import server as srv
    api.app._status = None
    monkeypatch.setattr(srv, "_gpu_found", lambda: True)
    assert api.call("GET", "/api/status")[1]["gpu"] is True
    api.app._status = None
    monkeypatch.setattr(srv, "_gpu_found", lambda: False)
    assert api.call("GET", "/api/status")[1]["gpu"] is False


# ---------------------------------------------------------------- caption files and cover images

def test_caption_files_follow_the_edited_text(api, video):
    pid = create(api, video, auto_render=False, n=1, reframe="center")
    api.wait(pid, lambda p: p["status"] == "ready")
    code, data, hdr = api.call("GET", f"/media/{pid}/clip/0/captions?t={api.token}", raw=True)
    srt = data.decode()
    assert code == 200 and srt.startswith("1\n00:00:") and " --> " in srt and "," in srt.splitlines()[1]
    assert hdr["Content-Disposition"].startswith("attachment") and hdr["Content-Disposition"].endswith('.srt"')

    code, data, hdr = api.call("GET", f"/media/{pid}/clip/0/captions?t={api.token}&fmt=vtt", raw=True)
    assert code == 200 and data.decode().startswith("WEBVTT") and hdr["Content-Disposition"].endswith('.vtt"')

    original = read_text(api, pid)[1]["text"]
    api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": original.replace(original.split()[2], "BANANAS", 1)})
    assert "BANANAS" in api.call("GET", f"/media/{pid}/clip/0/captions?t={api.token}", raw=True)[1].decode()

    api.call("POST", f"/api/projects/{pid}/clips/0/text", {"text": ""})                  # captions switched off: nothing to write
    assert api.call("GET", f"/media/{pid}/clip/0/captions?t={api.token}")[0] == 404
    assert api.call("GET", f"/media/{pid}/clip/99/captions?t={api.token}")[0] == 404


def test_cover_image_needs_an_export_and_is_a_real_jpeg(api, video):
    pid = create(api, video, reframe="center", res="720", n=1, auto_render=False)
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.call("GET", f"/media/{pid}/clip/0/cover?t={api.token}")[0] == 404         # not exported yet
    api.call("POST", f"/api/projects/{pid}/export", {})
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    code, jpg, hdr = api.call("GET", f"/media/{pid}/clip/0/cover?t={api.token}&dl=1", raw=True)
    assert code == 200 and jpg[:2] == b"\xff\xd8" and hdr["Content-Disposition"].endswith('_cover.jpg"')
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[:2] == (1280, 720)                                                  # the real output size, not a thumbnail

    _, data, _ = api.call("GET", f"/media/{pid}/zip?t={api.token}", raw=True)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert any(n.endswith(".srt") for n in names) and any(n.endswith("_cover.jpg") for n in names)


# ---------------------------------------------------------------- audio: even out volume, background music

def _music_bytes(tmp_path, secs=12, ext="mp3"):
    f = tmp_path / f"song.{ext}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=800:duration={secs}", str(f)], check=True)
    return f.read_bytes()


def test_music_upload_is_validated_and_kept_in_a_library(api, tmp_path):
    assert api.call("GET", "/api/brand")[1]["music"]["name"] == "Hype"                        # nothing added yet: the built-in music is there
    assert api.call("POST", "/api/music?name=notes.txt", b"hello")[0] == 400                  # not a sound file type
    assert api.call("POST", "/api/music?name=fake.mp3", b"this is not audio at all")[0] == 400  # right name, not audio
    assert api.call("POST", "/api/music?name=short.mp3", _music_bytes(tmp_path, secs=2))[0] == 400   # too short to be a track
    assert api.call("POST", "/api/music?name=song.mp3", b"")[0] == 400

    code, body, _ = api.call("POST", "/api/music?name=My%20song.mp3", _music_bytes(tmp_path))
    assert code == 201 and body["music"]["name"] == "My song.mp3" and 11 < body["music"]["duration"] < 13
    assert len(list((api.app.store.brand_dir).glob("music_*"))) == 1

    api.call("POST", "/api/music?name=other.wav", _music_bytes(tmp_path, secs=8, ext="wav"))
    info = api.call("GET", "/api/brand")[1]
    assert [x["name"] for x in info["songs"] if not x.get("builtin")] == ["My song.mp3", "other.wav"] and info["music"]["name"] == "My song.mp3"   # both are kept; the first stays the default
    assert len(list(api.app.store.brand_dir.glob("music_*"))) == 2
    assert api.call("DELETE", "/api/music")[1]["music"]["name"] == "other.wav"                 # no id: the default one goes, the other takes over
    assert len(list(api.app.store.brand_dir.glob("music_*"))) == 1
    body = api.call("DELETE", "/api/music")[1]
    assert body["music"]["name"] == "Hype" and not [x for x in body["songs"] if not x.get("builtin")]   # none of yours left: the built-in music plays
    assert not list(api.app.store.brand_dir.glob("music_*"))
    assert api.call("DELETE", "/api/music")[0] == 400                                          # the built-in music stays


def test_audio_options_mark_clips_stale_and_music_plays_the_chosen_song(api, video, tmp_path):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["normalize"] is False and p["export"]["music"] is False and not p["clips"][0]["stale"]

    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"normalize": True})
    assert p["export"]["normalize"] is True and p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"normalize": False})
    assert not p["clips"][0]["stale"]                                                         # back to what was exported

    api.call("POST", "/api/music?name=song.mp3", _music_bytes(tmp_path))
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music": True, "music_volume": 999})
    assert p["export"]["music"] is True and p["export"]["music_volume"] == 60 and p["clips"][0]["stale"]   # volume is clamped
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_volume": "loud"})
    assert p["export"]["music_volume"] == 60                                                  # junk keeps the current value

    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    assert probe(str(api.app.store.dir(pid) / p["clips"][0]["file"])).has_audio

    added = api.call("POST", "/api/music?name=newer.mp3", _music_bytes(tmp_path, secs=9))[1]["added"]
    assert api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["stale"] is False            # a song in the library that this project does not play changes nothing
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_track": added})  # a different song: re-export needed
    assert p["export"]["music_track"] == added and p["clips"][0]["stale"] is True


# ---------------------------------------------------------------- dynamic zoom setting

def test_zoom_setting_is_validated_and_marks_clips_stale(api, video):
    old_export = {"hook": True, "caption_style": "pop", "reframe": "auto", "res": "720"}
    clip = {"start": 1.0, "end": 9.0, "hook": "hi"}
    assert render_signature(clip, {**old_export, "zoom": "off"}) == render_signature(clip, old_export)
    assert render_signature(clip, {**old_export, "zoom": "dynamic"}) != render_signature(clip, {**old_export, "zoom": "subtle"})

    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["zoom"] == "off" and not p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"zoom": "dynamic"})
    assert p["export"]["zoom"] == "dynamic" and p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"zoom": "wild"})
    assert p["export"]["zoom"] == "dynamic"                                      # junk keeps the current value
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    assert probe(str(api.app.store.dir(pid) / p["clips"][0]["file"])).duration > 5


# ---------------------------------------------------------------- also save finished clips in a folder of your choice

def test_finished_clips_are_also_copied_to_the_chosen_folder(api, video, tmp_path):
    target = tmp_path / "OneDrive" / "Channels" / "GTA6" / "Clips"
    assert api.call("POST", "/api/settings", {"export_folder": "relative/folder"})[0] == 400          # needs a full path
    blocker = tmp_path / "afile"
    blocker.write_text("x")
    assert api.call("POST", "/api/settings", {"export_folder": str(blocker / "sub")})[0] == 400       # can't be created
    assert api.call("POST", "/api/settings", {"export_folder": str(target)})[0] == 200
    api.app._status = None
    assert api.call("GET", "/api/status")[1]["export_folder"] == str(target)                          # created if it was missing

    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and c.get("saved_to") for c in p["clips"]))
    copy = sorted(target.glob("*.mp4"))[0]
    assert copy.is_file() and copy.stat().st_size == (api.app.store.dir(pid) / p["clips"][0]["file"]).stat().st_size
    assert p["clips"][0]["saved_to"] == str(copy) and not p["clips"][0]["copy_error"]
    notes_text = (target / "post notes.txt").read_text(encoding="utf-8")                              # the notes sit next to the copy
    assert f"FILE: {copy.name}" in notes_text and "TITLE:" in notes_text and "DESCRIPTION:" in notes_text

    # a new title means a new file name: the old copy is replaced, not left behind
    api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "A different name"})
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    api.wait(pid, lambda p: p["clips"][0].get("saved_to") != str(copy))
    assert len(list(target.glob("*.mp4"))) == 1
    renamed = (target / "post notes.txt").read_text(encoding="utf-8")                                 # the notes follow the new name
    assert renamed.count("FILE:") == 1 and "A different name" in renamed and copy.name not in renamed

    # if the folder stops working the export still succeeds, with a clear note
    api.call("POST", "/api/settings", {"export_folder": ""})
    api.call("POST", "/api/settings", {"export_folder": str(target)})
    import shutil
    shutil.rmtree(target)
    target.write_text("now a file, not a folder")
    api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "Third name"})
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    p = api.wait(pid, lambda p: p["clips"][0].get("copy_error"))
    assert p["clips"][0]["render"] == "done" and (api.app.store.dir(pid) / p["clips"][0]["file"]).is_file()


# ---------------------------------------------------------------- renaming clips and the video

def test_renaming_a_clip_or_the_video_renames_the_exported_files_and_copies(api, video, tmp_path):
    target = tmp_path / "Clips"
    api.call("POST", "/api/settings", {"export_folder": str(target)})
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and c.get("saved_to") for c in p["clips"]))
    folder = api.app.store.dir(pid)
    old_file, old_copy = p["clips"][0]["file"], p["clips"][0]["saved_to"]

    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "My Brand New Title!"})
    assert code == 200 and clip["file"].endswith("_my-brand-new-title.mp4") and clip["file"] != old_file
    assert (folder / clip["file"]).is_file() and not (folder / old_file).exists()            # renamed on disk, no re-export
    assert clip["render"] == "done" and not clip["stale"]
    assert api.call("GET", f"/media/{pid}/clip/0?t={api.token}", raw=True)[0] == 200          # and still playable
    assert not Path(old_copy).exists() and Path(clip["saved_to"]).is_file() and clip["saved_to"].endswith(clip["file"])
    assert len(list(target.glob("*.mp4"))) == 1                                              # the copy was renamed, not duplicated
    assert f"FILE: {Path(clip['saved_to']).name}" in (target / "post notes.txt").read_text(encoding="utf-8")   # and so was its note

    code, p2, _ = api.call("POST", f"/api/projects/{pid}/rename", {"title": "  GTA   6   trailer  "})
    assert code == 200 and p2["title"] == "GTA 6 trailer"
    assert Path(p2["clips"][0]["saved_to"]).name.startswith("GTA_6_trailer_") and Path(p2["clips"][0]["saved_to"]).is_file()
    assert len(list(target.glob("*.mp4"))) == 1
    assert (target / "post notes.txt").read_text(encoding="utf-8").count("FILE:") == 1             # no stale note for the old name

    assert api.call("POST", f"/api/projects/{pid}/rename", {"title": "   "})[0] == 400
    assert api.call("POST", "/api/projects/0123456789/rename", {"title": "x"})[0] == 404
    assert api.call("POST", f"/api/projects/{pid}/rename", {"title": "x" * 500})[1]["title"] == "x" * 120


def test_renaming_before_exporting_changes_nothing_on_disk(api, video):
    pid = create(api, video, auto_render=False, n=1)
    api.wait(pid, lambda p: p["status"] == "ready")
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"title": "Not exported yet"})
    assert code == 200 and clip["file"] is None and clip["title"] == "Not exported yet"
    assert api.call("POST", f"/api/projects/{pid}/rename", {"title": "New name"})[1]["title"] == "New name"


# ---------------------------------------------------------------- a layout for one clip only

def test_one_clip_can_have_its_own_layout(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert p["clips"][0].get("reframe") in (None, "") and p["clips"][0]["layout"] == "center" and not p["clips"][0]["stale"]
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"reframe": "letterbox"})
    assert code == 200 and clip["reframe"] == "letterbox" and clip["stale"]                    # needs a re-export to apply
    assert api.call("POST", f"/api/projects/{pid}/clips/0", {"reframe": "sideways"})[0] == 400
    assert api.call("GET", f"/api/projects/{pid}")[1]["export"]["reframe"] == "center"       # the project's own choice is untouched

    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    assert p["clips"][0]["layout"] == "letterbox"                                              # this clip really used its own layout
    info = probe(str(api.app.store.dir(pid) / p["clips"][0]["file"]))
    assert (info.width, info.height) == (720, 1280)

    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"reframe": ""})         # back to "same as the project"
    assert "reframe" not in clip or not clip["reframe"]
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][0]["render"] == "done" and not p["clips"][0]["stale"])
    assert p["clips"][0]["layout"] == "center"


def test_the_whole_screen_background_setting(api, video):
    pid = create(api, video, reframe="letterbox", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["backdrop"] == "black" and p["clips"][0]["layout"] == "letterbox" and not p["clips"][0]["stale"]
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"backdrop": "blur"})
    assert p["export"]["backdrop"] == "blur" and p["clips"][0]["stale"]
    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"backdrop": "rainbow"})[1]["export"]["backdrop"] == "blur"
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"backdrop": "black"})
    assert not p["clips"][0]["stale"]                                  # back to what was exported


# ---------------------------------------------------------------- Shorts title/tags editing and the names hint

def test_a_clips_title_and_tags_can_be_edited_and_are_kept(api, video):
    pid = create(api, video, auto_render=False)
    api.wait(pid, lambda p: p["status"] == "ready")
    code, clip, _ = api.call("POST", f"/api/projects/{pid}/clips/0/post",
                             {"title": "  Lucia and Jason on the run \U0001F525 ", "description": "Two people on the run.", "hashtags": "#GTA6 #trailer",
                              "tags": "GTA 6, gta vi trailer, #lucia, Gta 6", "platform": "shorts"})
    assert code == 200
    post = clip["post"]
    assert post["title"] == "Lucia and Jason on the run" and post["tags"] == ["gta 6", "gta vi trailer", "lucia"] and post["edited"] is True
    assert post["hashtags"] == ["#gta6", "#trailer"]


def test_names_you_type_are_remembered_and_cleaned(api):
    code, s, _ = api.call("POST", "/api/projects", {"options": {"vocabulary": "  Lucia,   Jason,\nVice City "}, "path": "/nonexistent.mp4"})
    code, saved, _ = api.call("GET", "/api/settings")
    assert "vocabulary" in saved


# ---------------------------------------------------------------- a folder for each day inside the export folder

def test_the_day_folder_is_named_from_the_date_or_counted_from_a_start_date():
    import datetime
    from wantedclip.gui.store import export_subfolder_name
    today = datetime.date(2026, 11, 14)
    assert export_subfolder_name({}, today) == "" and export_subfolder_name({"export_subfolder": ""}, today) == ""
    assert export_subfolder_name({"export_subfolder": "date"}, today) == "2026-11-14"
    assert export_subfolder_name({"export_subfolder": "day", "export_day_start": "2026-11-12"}, today) == "Day 03"
    assert export_subfolder_name({"export_subfolder": "day", "export_day_start": "2026-11-14"}, today) == "Day 01"
    assert export_subfolder_name({"export_subfolder": "day", "export_day_start": "2026-11-20"}, today) == "Day 01"      # before the start
    assert export_subfolder_name({"export_subfolder": "day", "export_day_start": "nonsense"}, today) == "2026-11-14"


def test_clips_go_into_a_folder_for_today_inside_the_export_folder(api, video, tmp_path):
    import datetime
    target = tmp_path / "Ready to post"
    assert api.call("POST", "/api/settings", {"export_subfolder": "day", "export_day_start": "12 November"})[0] == 400
    assert api.call("POST", "/api/settings", {"export_folder": str(target), "export_subfolder": "day",
                                              "export_day_start": (datetime.date.today() - datetime.timedelta(days=2)).isoformat()})[0] == 200
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and c.get("saved_to") for c in p["clips"]))
    copy = Path(p["clips"][0]["saved_to"])
    assert copy.parent == target / "Day 03" and copy.is_file()
    assert (target / "Day 03" / "post notes.txt").is_file() and not list(target.glob("*.mp4"))
    api.call("POST", "/api/settings", {"export_subfolder": "day", "export_day_start": ""})          # on with no date: today is Day 01
    api.app._status = None
    assert api.call("GET", "/api/status")[1]["export_day_start"] == datetime.date.today().isoformat()
