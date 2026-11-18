"""The auto-clipper: reads a list of videos, clips each with a different recipe per clip, and tidies up."""
from pathlib import Path

from wantedclip import autoclip, notes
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
    """A to D are used for the usual four clips; E (squeezed to fit) and F to H only join when more are kept."""
    assert [n for n, _ in autoclip.RECIPES] == list("ABCDEFGH")
    assert len({tuple(sorted(r.items())) for _, r in autoclip.RECIPES}) == 8                 # no two the same
    assert len({r["reframe"] for _, r in autoclip.RECIPES[:5]}) == 5 and autoclip.RECIPES[4][1]["reframe"] == "squash"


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


# ---------------------------------------------------------------- a folder of videos (your Google Drive folder)

import os  # noqa: E402
import time  # noqa: E402


def old_video(path, age=3600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"video")
    t = time.time() - age
    os.utime(path, (t, t))
    return path


def test_every_video_in_the_folder_is_found_oldest_first_but_not_the_ones_still_syncing(tmp_path):
    drive = tmp_path / "My Drive" / "Videos to clip"
    new = old_video(drive / "b.mp4", age=600)
    old = old_video(drive / "a.MOV", age=7200)
    deep = old_video(drive / "Day 3" / "c.mkv", age=1800)
    old_video(drive / "syncing.mp4", age=5)                              # just arrived: may be half uploaded
    old_video(drive / "done" / "finished.mp4")                            # already done
    old_video(drive / "notes.txt")
    (drive / "empty.mp4").write_bytes(b"")                               # a placeholder with nothing in it
    got = autoclip.read_sources(tmp_path / "links.txt", tmp_path / "inbox", drive, tmp_path / "done.txt")
    assert got == [str(old), str(deep), str(new)]
    assert autoclip.read_sources(tmp_path / "links.txt", tmp_path / "inbox", tmp_path / "no such folder", None) == []


def test_a_finished_drive_video_moves_into_a_done_folder_and_is_never_taken_twice(tmp_path):
    drive, done = tmp_path / "Drive", tmp_path / "autoclip" / "done.txt"
    f = old_video(drive / "Day 3" / "c.mp4")
    autoclip.mark_done(str(f), tmp_path / "links.txt", tmp_path / "inbox", done, drive)
    assert (drive / "done" / "c.mp4").is_file() and not f.exists()
    again = old_video(drive / "c.mp4")                                    # the same name arrives again: it must not overwrite the first
    autoclip.mark_done(str(again), tmp_path / "links.txt", tmp_path / "inbox", done, drive)
    assert len(list((drive / "done").glob("c*.mp4"))) == 2
    stuck = old_video(drive / "locked.mp4")
    done.write_text(done.read_text() + f"2026-11-17 08:00  {stuck}\n")      # listed as done, even if it could not be moved
    assert autoclip.read_sources(tmp_path / "links.txt", tmp_path / "inbox", drive, done) == []


def test_the_whole_run_takes_the_folder_clips_each_video_and_gives_up_on_a_broken_one(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("WANTEDCLIP_HOME", str(home))
    drive = tmp_path / "Drive"
    good1, good2, broken = old_video(drive / "a.mp4", 9000), old_video(drive / "b.mp4", 8000), old_video(drive / "z.mp4", 7000)
    from wantedclip.gui.store import Store
    Store(home).save_settings({"autoclip_folder": str(drive), "autoclip_keep": 6})
    calls = []

    def fake(store, manager, source, *, keep, find, log, **kw):
        calls.append((Path(source).name, keep, find))
        return {"project": "p", "clips": [] if Path(source).name == "z.mp4" else [{"index": 0}], "error": "no clips were found" if Path(source).name == "z.mp4" else ""}
    monkeypatch.setattr(autoclip, "process_source", fake)
    args = ["--dir", str(tmp_path / "autoclip")]
    assert autoclip.main(args) == 0
    assert calls == [("a.mp4", 6, 12), ("b.mp4", 6, 12), ("z.mp4", 6, 12)]               # the Settings number of clips, looking for twice as many
    assert (drive / "done" / "a.mp4").is_file() and (drive / "done" / "b.mp4").is_file() and broken.exists()
    assert "no clips were found" in (tmp_path / "autoclip" / "failed.txt").read_text()
    calls.clear()
    autoclip.main(args)
    assert calls == [("z.mp4", 6, 12)]                                                   # the broken one gets one more try ...
    calls.clear()
    autoclip.main(args)
    assert calls == []                                                                   # ... and then it is left alone
    assert autoclip.main(["--dir", str(tmp_path / "autoclip"), "--keep", "3"]) == 0 and calls == []


def test_a_missing_folder_is_reported_in_plain_words_and_the_rest_still_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "home"))
    assert autoclip.main(["--dir", str(tmp_path / "autoclip"), "--folder", str(tmp_path / "G drive not connected")]) == 0
    log = (tmp_path / "autoclip" / "last-run.txt").read_text()
    assert "was not found" in log and "Google Drive for desktop" in log and "Nothing to do" in log


def test_the_settings_window_saves_the_folder_and_the_number_of_clips(api, tmp_path):
    drive = tmp_path / "Drive"
    drive.mkdir()
    code, r, _ = api.call("POST", "/api/settings", {"autoclip_folder": str(drive), "autoclip_keep": 10})
    assert code == 200 and r["autoclip_folder"] == str(drive) and r["autoclip_keep"] == 10
    code, err, _ = api.call("POST", "/api/settings", {"autoclip_folder": str(tmp_path / "nope")})
    assert code == 400 and "wasn't found" in err["error"] and "Google Drive" in err["error"]
    assert api.call("POST", "/api/settings", {"autoclip_folder": "relative/path"})[0] == 400
    assert api.call("POST", "/api/settings", {"autoclip_keep": 99})[1]["autoclip_keep"] == 10          # out of range: ignored
    assert api.call("POST", "/api/settings", {"autoclip_folder": ""})[1]["autoclip_folder"] == ""      # empty turns it off
    assert api.call("GET", "/api/status")[1]["autoclip_keep"] == 10


def test_the_certificate_choice_can_be_switched_in_settings(api):
    assert api.call("POST", "/api/settings", {"ignore_certs": True})[1]["ignore_certs"] is True
    assert api.call("GET", "/api/status")[1]["ignore_certs"] is True
    assert api.call("POST", "/api/settings", {"ignore_certs": "yes"})[1]["ignore_certs"] is True          # not a real on/off: ignored
    assert api.call("POST", "/api/settings", {"ignore_certs": False})[1]["ignore_certs"] is False
