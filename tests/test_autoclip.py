"""The auto-clipper: reads a list of videos, clips each with a different recipe per clip, and tidies up."""
from pathlib import Path

from freeopusclip import autoclip, notes
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)


def test_it_reads_links_and_inbox_videos_and_ignores_comments(tmp_path):
    links = tmp_path / "links.txt"
    links.write_text("# my list\n\nhttps://youtu.be/aaa\nnot a link\n  https://youtu.be/bbb  \n", encoding="utf-8")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "b.mp4").write_bytes(b"x")
    (inbox / "notes.txt").write_text("ignore me")
    got = autoclip.read_sources(links, inbox)
    assert got[:2] == ["https://youtu.be/aaa", "https://youtu.be/bbb"] and got[2].endswith("b.mp4") and len(got) == 3
    assert autoclip.read_sources(tmp_path / "missing.txt", tmp_path / "none") == []


def test_a_finished_link_or_file_comes_off_the_list_and_is_remembered(tmp_path):
    links, inbox, done = tmp_path / "links.txt", tmp_path / "inbox", tmp_path / "done.txt"
    links.write_text("# keep\nhttps://youtu.be/aaa\nhttps://youtu.be/bbb\n", encoding="utf-8")
    inbox.mkdir()
    f = inbox / "clip.mp4"
    f.write_bytes(b"x")
    autoclip.mark_done("https://youtu.be/aaa", links, inbox, done)
    autoclip.mark_done(str(f), links, inbox, done)
    assert "aaa" not in links.read_text() and "bbb" in links.read_text() and "# keep" in links.read_text()
    assert (inbox / "done" / "clip.mp4").is_file() and not f.exists()
    text = done.read_text()
    assert "https://youtu.be/aaa" in text and "clip.mp4" in text


def test_the_recipes_are_different_from_each_other():
    """A to D are used for the usual four clips; E (squeezed to fit) only joins when more are kept."""
    assert [n for n, _ in autoclip.RECIPES] == ["A", "B", "C", "D", "E"]
    assert len({tuple(sorted(r.items())) for _, r in autoclip.RECIPES}) == 5
    assert len({r["reframe"] for _, r in autoclip.RECIPES}) == 5 and autoclip.RECIPES[4][1]["reframe"] == "squash"


def test_a_video_is_clipped_with_a_different_recipe_per_clip_and_notes_are_written(api, video, tmp_path):
    export = tmp_path / "ReadyToPost"
    api.app.store.save_settings({"export_folder": str(export), "export_subfolder": "date", "length": "short", "reframe": "center"})
    result = autoclip.process_source(api.app.store, api.app.manager, str(video), keep=2, find=2,
                                     recipes=autoclip.RECIPES[:2], timeout=120, tick=0.3, log=lambda *_: None)
    assert result["error"] == "" and result["clips"], result
    p = api.app.store.get(result["project"])
    done = [c for c in p["clips"] if c.get("render") == "done"]
    assert done and all(c.get("file") for c in done)
    recipes = {c["recipe"] for c in done}
    assert all("framing" in r for r in recipes)
    if len(done) >= 2:
        assert len(recipes) == 2                                                    # different clips, different recipes
    assert list(export.glob("*/*.mp4"))                                            # copied into today's folder in the export folder
    text = (api.app.store.dir(result["project"]) / notes.NOTES_NAME).read_text(encoding="utf-8")
    assert "RECIPE:" in text and "FORMAT:" in text and "TITLE:" in text


def test_a_video_with_no_clips_is_reported_not_crashed(api, tmp_path):
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"not a video")
    result = autoclip.process_source(api.app.store, api.app.manager, str(bad), keep=2, find=2, timeout=60, tick=0.3, log=lambda *_: None)
    assert result["clips"] == [] and result["error"]
