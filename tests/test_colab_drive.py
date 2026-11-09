"""Keeping a Colab session's work in Google Drive (tested with plain folders standing in for Drive)."""
import os
import time

from freeopusclip.colab import DriveSync, folder_mb, sync_tree


def _write(path, text="x", age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if age:
        t = time.time() - age
        os.utime(path, (t, t))
    return path


def test_work_is_copied_to_drive_and_comes_back_next_session(tmp_path):
    local, drive = tmp_path / "local1", tmp_path / "drive"
    _write(local / "projects" / "p1" / "project.json", "{}")
    _write(local / "projects" / "p1" / "clip_01.mp4", "video")
    _write(local / "projects" / "p1" / ".work" / "scratch.ass", "junk")
    _write(local / "extras" / "today" / "plan.py", "code")
    _write(local / "settings.json", "{}")
    _write(local / "uploads" / "big.mp4", "BIG")
    s = DriveSync(local, drive)
    s.restore()
    assert s.push() >= 4
    assert (drive / "projects" / "p1" / "clip_01.mp4").read_text() == "video"
    assert (drive / "extras" / "today" / "plan.py").exists() and (drive / "settings.json").exists()
    assert not (drive / "projects" / "p1" / ".work").exists()               # scratch space is not kept
    assert not (drive / "uploads").exists()                                  # the big originals are not kept by default
    new_session = tmp_path / "local2"
    s2 = DriveSync(new_session, drive)
    assert s2.restore() >= 4
    assert (new_session / "projects" / "p1" / "clip_01.mp4").read_text() == "video" and (new_session / "settings.json").exists()


def test_originals_are_kept_only_when_asked(tmp_path):
    local, drive = tmp_path / "l", tmp_path / "d"
    _write(local / "uploads" / "big.mp4", "BIG")
    s = DriveSync(local, drive, keep_originals=True)
    s.restore()
    s.push()
    assert (drive / "uploads" / "big.mp4").exists()


def test_nothing_is_copied_twice_and_changes_are_picked_up(tmp_path):
    local, drive = tmp_path / "l", tmp_path / "d"
    f = _write(local / "projects" / "p" / "project.json", "v1", age=60)
    s = DriveSync(local, drive)
    s.restore()
    assert s.push() == 1 and s.push() == 0
    _write(f, "v2")
    assert s.push() == 1 and (drive / "projects" / "p" / "project.json").read_text() == "v2"


def test_a_deleted_project_is_removed_from_drive_but_only_after_a_restore(tmp_path):
    local, drive = tmp_path / "l", tmp_path / "d"
    _write(drive / "projects" / "old" / "project.json", "{}")
    _write(drive / "extras" / "today" / "plan.py", "code")
    s = DriveSync(local, drive)
    assert s.push() == 0 and (drive / "projects" / "old").exists()           # before restoring it never touches Drive
    s.restore()
    assert (local / "projects" / "old" / "project.json").exists()
    import shutil
    shutil.rmtree(local / "projects" / "old")                                # deleted in the app
    s.push()
    assert not (drive / "projects" / "old").exists() and (drive / "extras" / "today" / "plan.py").exists()


def test_a_newer_file_in_this_session_is_not_overwritten_by_the_old_saved_copy(tmp_path):
    local, drive = tmp_path / "l", tmp_path / "d"
    _write(drive / "extras" / "today" / "plan.py", "old", age=3600)
    _write(local / "extras" / "today" / "plan.py", "new")                    # just uploaded in step 1b
    s = DriveSync(local, drive)
    s.restore()
    assert (local / "extras" / "today" / "plan.py").read_text() == "new"
    s.push()
    assert (drive / "extras" / "today" / "plan.py").read_text() == "new"


def test_usage_and_missing_folders(tmp_path):
    _write(tmp_path / "a" / "f.bin", "x" * 2_000_000)
    assert 1.9 < folder_mb(tmp_path / "a") < 2.1 and folder_mb(tmp_path / "none") == 0.0
    assert sync_tree(tmp_path / "none", tmp_path / "x") == 0
