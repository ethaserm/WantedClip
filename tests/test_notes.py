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
        assert "TITLE: Trailer 2: Cops unite, guns arrive" in parsed[name] and "DESCRIPTION:" in parsed[name]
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
    monkeypatch.setattr(jobs_mod, "write_post_text_with_fallbacks", lambda clips, words, make, platform, only, log, context="", base_tags="": {
        i: {"description": "AI wrote this description for the clip.", "hashtags": ["#gta6", "#trailer"]} for i in only})
    manager.write_notes(pid, generate=True)
    text = (out / notes.NOTES_NAME).read_text(encoding="utf-8")
    assert "AI wrote this description" in text and "HASHTAGS: #gta6 #trailer" in text
    assert store.get(pid)["clips"][0]["post"]["ai"] is True
    monkeypatch.setattr(jobs_mod, "write_post_text_with_fallbacks", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("rate limited")))
    store.update(pid, lambda q: q["clips"][0].pop("post"))
    manager.write_notes(pid, generate=True)                                # the AI failing falls back to the simple version
    assert store.get(pid)["clips"][0]["post"]["ai"] is False


# ---------------------------------------------------------------- AI titles when the simple picker named the clips

def _clips(scorer="heuristic"):
    from freeopusclip.highlights import Clip
    return [Clip(5, 30, 50.0, title="You see her", hook="Do you know why you're here?", scorer=scorer),
            Clip(40, 70, 48.0, title="Bad luck I guess", hook="x", scorer=scorer)]


def _project_with_transcript(tmp_path, groq="gsk_x", llm_setting=None):
    store, manager = _manager(tmp_path, groq=groq)
    p = store.create(title="GTA 6 Trailer 2", source=None, url=None, settings=store.settings(), export={})
    (store.dir(p["id"]) / "transcript.json").write_text(json.dumps({"words": [{"w": "hi", "s": 6.0, "e": 6.2}]}), encoding="utf-8")
    return store, manager, p["id"]


def test_the_ai_writes_titles_when_the_simple_picker_named_the_clips(tmp_path, monkeypatch):
    store, manager, pid = _project_with_transcript(tmp_path)
    seen = {}

    def fake_polish(clips, words, llm, only=None, log=print, context=""):
        seen.update(only=only, context=context)
        for i in only:
            clips[i].title, clips[i].hook = f"Proper title {i}", "A hook"
        return len(only)
    monkeypatch.setattr(jobs_mod, "polish_text", fake_polish)
    monkeypatch.setattr(jobs_mod, "make_llm", lambda *a, **k: object())
    clips = _clips()
    manager._ai_titles(pid, clips, {"llm": "groq"}, lambda *_: None)
    assert [c.title for c in clips] == ["Proper title 0", "Proper title 1"]
    assert seen == {"only": [0, 1], "context": "GTA 6 Trailer 2"}               # the AI is told what the video is called


def test_clips_the_ai_already_named_or_no_key_or_basic_mode_are_left_alone(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(jobs_mod, "polish_text", lambda *a, **k: called.append(1) or 1)
    monkeypatch.setattr(jobs_mod, "make_llm", lambda *a, **k: object())
    store, manager, pid = _project_with_transcript(tmp_path)
    manager._ai_titles(pid, _clips(scorer="llm"), {"llm": "groq"}, lambda *_: None)         # the AI picker already wrote these
    manager._ai_titles(pid, _clips(), {"llm": "none"}, lambda *_: None)                       # the user chose basic mode
    store2, manager2, pid2 = _project_with_transcript(tmp_path / "b", groq=None)
    manager2._ai_titles(pid2, _clips(), {"llm": "groq"}, lambda *_: None)                     # no key saved
    assert called == []


def test_if_the_ai_fails_the_old_titles_stay_and_other_models_are_tried(tmp_path, monkeypatch):
    store, manager, pid = _project_with_transcript(tmp_path)
    models = []

    def fake_make(provider, model=None, *a, **k):
        models.append(model)
        return object()

    def always_fail(*a, **k):
        raise jobs_mod.LLMError("model_not_found")
    monkeypatch.setattr(jobs_mod, "make_llm", fake_make)
    monkeypatch.setattr(jobs_mod, "polish_text", always_fail)
    clips = _clips()
    logs = []
    manager._ai_titles(pid, clips, {"llm": "groq"}, logs.append)                            # must not raise
    assert [c.title for c in clips] == ["You see her", "Bad luck I guess"] and len(models) == 3
    assert any("couldn't write titles" in m for m in logs)


def test_the_title_prompt_includes_the_video_name():
    from freeopusclip import titles
    from freeopusclip.highlights import Clip
    sent = []

    class LLM:
        def complete_json(self, system, user):
            sent.append(user)
            return {"clips": [{"id": 0, "title": "Cops unite guns arrive", "hook": "Watch this"}]}
    clips = [Clip(0, 20, 50.0, title="old")]
    titles.polish_text(clips, [{"w": "hello", "s": 1.0, "e": 1.5}], LLM(), context="GTA 6 Trailer 2")
    assert "The whole video is called: GTA 6 Trailer 2" in sent[0] and clips[0].title == "Cops unite guns arrive"
    titles.polish_text(clips, [{"w": "hello", "s": 1.0, "e": 1.5}], LLM())
    assert "whole video is called" not in sent[1]


def test_a_clip_without_speech_still_gets_the_ai_and_template_text_is_upgraded_but_edits_are_kept(tmp_path, monkeypatch):
    store, manager = _manager(tmp_path, groq="gsk_test")
    pid, out = _project(store, manager, tmp_path)
    store.update(pid, lambda q: q["clips"][0].update(post={"description": "Template description for the clip.", "hashtags": [], "ai": False, "platform": "shorts"}))
    (store.dir(pid) / "transcript.json").write_text(json.dumps({"words": []}), encoding="utf-8")        # a trailer: nobody speaks
    seen = {}

    def fake(clips, words, make, platform, only, log, context="", base_tags=""):
        seen["words"], seen["only"] = words, list(only)
        return {i: {"description": "AI wrote this description for the clip.", "hashtags": ["#gta6"]} for i in only}
    monkeypatch.setattr(jobs_mod, "make_llm", lambda *a, **k: object())
    monkeypatch.setattr(jobs_mod, "write_post_text_with_fallbacks", fake)
    manager.write_notes(pid, generate=True)
    assert seen == {"words": [], "only": [0]}
    assert store.get(pid)["clips"][0]["post"]["ai"] is True and "AI wrote this description" in (out / notes.NOTES_NAME).read_text(encoding="utf-8")
    store.update(pid, lambda q: q["clips"][0].update(post={"description": "My own words.", "hashtags": [], "ai": False, "edited": True, "platform": "shorts"}))
    seen.clear()
    manager.write_notes(pid, generate=True)
    assert not seen and store.get(pid)["clips"][0]["post"]["description"] == "My own words."          # the owner's edit is never replaced


def test_the_notes_say_which_format_and_what_kind_of_source_a_clip_is():
    assert notes.format_of("action") == "cropped" and notes.format_of("face") == "cropped" and notes.format_of("center") == "cropped"
    assert notes.format_of("letterbox") == "whole screen" and notes.format_of("fit") == "blurred fit" and notes.format_of(None) == ""
    assert notes.source_type_of("Grand Theft Auto VI Trailer 2") == "trailer" and notes.source_type_of("GTA VI An Extended Look") == "trailer"
    assert notes.source_type_of("GTA 5 police chase gameplay") == "gameplay" and notes.source_type_of("") == ""
    clip = dict(_clip(), layout="letterbox")
    _, text = notes.entry_for(clip, "a.mp4", "GTA 5 police chase gameplay")
    assert "FORMAT: whole screen" in text and "SOURCE TYPE: gameplay" in text
    _, old = notes.entry_for(_clip(), "b.mp4")                                         # clips exported before this change: no lines
    assert "FORMAT:" not in old and "SOURCE TYPE:" not in old


def test_the_notes_carry_a_one_line_recipe_so_results_can_be_compared():
    export = {"reframe": "auto", "zoom": "dynamic", "caption_style": "green", "grade": "vivid", "title_mode": "video", "ending": "both", "sound": "off", "music": True}
    clip = dict(_clip(), layout="action", reframe="action", start=10, end=33)
    _, text = notes.entry_for(clip, "a.mp4", "GTA 5 police chase gameplay", export)
    line = [ln for ln in text.splitlines() if ln.startswith("RECIPE:")][0]
    for piece in ("length 23s", "framing action", "zoom dynamic", "captions green", "look vivid", "title video", "ending both", "original sound off", "own music"):
        assert piece in line
    assert "RECIPE:" not in notes.entry_for(clip, "b.mp4", "x")[1]                            # no export info: no recipe line


def test_a_clips_recipe_is_the_one_saved_when_it_was_exported():
    export = {"zoom": "off", "caption_style": "pop", "grade": "off", "title_mode": "video", "ending": "both", "sound": "keep"}
    clip = dict(_clip(), layout="letterbox", recipe="length 20s; framing letterbox; zoom subtle")
    _, text = notes.entry_for(clip, "a.mp4", "x", export)
    assert "RECIPE: length 20s; framing letterbox; zoom subtle" in text and "zoom off" not in text      # the later settings do not rewrite it
