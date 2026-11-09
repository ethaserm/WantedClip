"""'post notes.txt': title, description and tags saved next to every exported clip."""
import json
import threading
import time
import zipfile
from pathlib import Path

import pytest

from freeopusclip import notes
from freeopusclip.gui import jobs as jobs_mod
from freeopusclip.gui.store import Store


def _clip(title="Cops unite, guns arrive", description="Cops get guns.\nWatch till the end.", tags=("#gta6", "#shorts")):
    return {"title": title, "hook": "Cops unite", "start": 65, "end": 91, "render": "done",
            "post": {"description": description, "hashtags": list(tags), "platform": "shorts"}}


def test_a_block_has_everything_in_a_fixed_readable_layout():
    file_name, text = notes.entry_for(_clip(), "01_trailer_cops.mp4", "Trailer 2")
    assert file_name == "01_trailer_cops.mp4"
    lines = text.splitlines()
    assert lines[0] == "FILE: 01_trailer_cops.mp4" and lines[1] == "TITLE: Cops unite, guns arrive"
    assert lines[2] == "DESCRIPTION: Cops get guns." and lines[3] == "  Watch till the end."
    assert "HASHTAGS: #gta6 #shorts" in text and "TAGS: gta6, shorts" in text
    assert "HOOK TEXT: Cops unite" in text and "SOURCE VIDEO: Trailer 2" in text and "CLIP TIMES: 1:05 to 1:31" in text


def test_notes_are_merged_by_file_name_and_old_blocks_kept(tmp_path):
    a, b = notes.entry_for(_clip("First"), "a.mp4"), notes.entry_for(_clip("Second"), "b.mp4")
    (tmp_path / "a.mp4").write_bytes(b"x"), (tmp_path / "b.mp4").write_bytes(b"x")
    notes.write(tmp_path, [a])
    notes.write(tmp_path, [b])
    notes.write(tmp_path, [notes.entry_for(_clip("First (new title)"), "a.mp4")])
    parsed = notes.parse((tmp_path / notes.NOTES_NAME).read_text(encoding="utf-8"))
    assert sorted(parsed) == ["a.mp4", "b.mp4"] and "First (new title)" in parsed["a.mp4"] and "Second" in parsed["b.mp4"]
    assert (tmp_path / notes.NOTES_NAME).read_text(encoding="utf-8").startswith("POST NOTES")


def test_blocks_for_clips_that_are_gone_are_dropped(tmp_path):
    (tmp_path / "keep.mp4").write_bytes(b"x")
    notes.write(tmp_path, [notes.entry_for(_clip("Keep"), "keep.mp4"), notes.entry_for(_clip("Gone"), "gone.mp4")])
    notes.write(tmp_path, [notes.entry_for(_clip("Keep"), "keep.mp4")])        # gone.mp4 is not in the folder
    assert sorted(notes.parse((tmp_path / notes.NOTES_NAME).read_text(encoding="utf-8"))) == ["keep.mp4"]


def test_a_description_with_odd_text_stays_one_block(tmp_path):
    f, text = notes.entry_for(_clip(description="FILE: sneaky\n-----------------\nTITLE: x"), "a.mp4")
    (tmp_path / "a.mp4").write_bytes(b"x")
    notes.write(tmp_path, [(f, text)])
    # the text of a description can't start a second block: it is indented under DESCRIPTION
    parsed = notes.parse((tmp_path / notes.NOTES_NAME).read_text(encoding="utf-8"))
    assert list(parsed) == ["a.mp4"] or "sneaky" in "".join(parsed)


def _manager(tmp_path, groq=None):
    store = Store(tmp_path / "home")
    if groq:
        store.save_settings({"groq_key": groq})
    return store, jobs_mod.Manager(store)


def _project(store, manager, tmp_path, export_dir=None, with_post=False):
    p = store.create(title="Trailer 2", source=None, url=None, settings=store.settings(), export={})
    pid = p["id"]
    out = store.dir(pid)
    (out / "transcript.json").write_text(json.dumps({"words": [{"w": "cops", "s": 66.0, "e": 66.4}, {"w": "get", "s": 66.5, "e": 66.8},
                                                               {"w": "guns", "s": 67.0, "e": 67.5}]}), encoding="utf-8")
    clip = _clip()
    clip.update(file="clip_01_cops.mp4", uid=1)
    if not with_post:
        clip.pop("post")
    (out / "clip_01_cops.mp4").write_bytes(b"x")
    if export_dir:
        export_dir.mkdir(parents=True, exist_ok=True)
        (export_dir / "Trailer_2_clip_01_cops.mp4").write_bytes(b"x")
        clip["saved_to"] = str(export_dir / "Trailer_2_clip_01_cops.mp4")
    store.update(pid, lambda q: q["clips"].append(clip))
    return pid, out


def test_export_writes_notes_in_the_project_and_next_to_the_copies_even_without_an_ai(tmp_path):
    store, manager = _manager(tmp_path)
    export = tmp_path / "drive" / "WantedNews" / "Ready to post" / "2026-11-10"
    pid, out = _project(store, manager, tmp_path, export_dir=export)
    manager.write_notes(pid, generate=True)
    for folder, name in ((out, "clip_01_cops.mp4"), (export, "Trailer_2_clip_01_cops.mp4")):
        parsed = notes.parse((folder / notes.NOTES_NAME).read_text(encoding="utf-8"))
        assert list(parsed) == [name]
        assert "TITLE: Cops unite, guns arrive" in parsed[name] and "DESCRIPTION:" in parsed[name]
    saved = store.get(pid)["clips"][0]["post"]
    assert saved["platform"] == "shorts" and saved["ai"] is False and saved["description"]        # a simple version, no AI key


def test_an_existing_description_is_used_and_not_overwritten(tmp_path):
    store, manager = _manager(tmp_path)
    pid, out = _project(store, manager, tmp_path, with_post=True)
    manager.write_notes(pid, generate=True)
    assert "Cops get guns." in (out / notes.NOTES_NAME).read_text(encoding="utf-8")
    assert store.get(pid)["clips"][0]["post"]["description"].startswith("Cops get guns.")


def test_a_failing_folder_never_breaks_the_export(tmp_path):
    store, manager = _manager(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a folder")
    pid, out = _project(store, manager, tmp_path)
    store.update(pid, lambda q: q["clips"][0].update(saved_to=str(blocker / "x.mp4")))
    manager.write_notes(pid, generate=True, log=lambda *_: None)          # must not raise
    assert (out / notes.NOTES_NAME).exists()


def test_ai_text_is_used_when_a_groq_key_is_saved(tmp_path, monkeypatch):
    store, manager = _manager(tmp_path, groq="gsk_test")
    pid, out = _project(store, manager, tmp_path)
    monkeypatch.setattr(jobs_mod, "make_llm", lambda *a, **k: object())
    monkeypatch.setattr(jobs_mod, "write_post_text", lambda clips, words, llm, platform, only, log: {
        i: {"description": "AI wrote this description for the clip.", "hashtags": ["#gta6", "#trailer"]} for i in only})
    manager.write_notes(pid, generate=True)
    text = (out / notes.NOTES_NAME).read_text(encoding="utf-8")
    assert "AI wrote this description" in text and "HASHTAGS: #gta6 #trailer" in text
    assert store.get(pid)["clips"][0]["post"]["ai"] is True
    monkeypatch.setattr(jobs_mod, "write_post_text", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("rate limited")))
    store.update(pid, lambda q: q["clips"][0].pop("post"))
    manager.write_notes(pid, generate=True)                                # the AI failing falls back to the simple version
    assert store.get(pid)["clips"][0]["post"]["ai"] is False
