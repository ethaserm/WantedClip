"""Which folder holds the person's projects: the old FreeOpusClip folder must not be hidden by a new WantedClip folder that only holds a downloaded tool."""
from pathlib import Path

import pytest

from wantedclip import home as home_mod


@pytest.fixture
def user(tmp_path, monkeypatch):
    monkeypatch.delenv("WANTEDCLIP_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_the_old_folder_with_projects_is_used_even_when_a_new_folder_only_has_tools(user):
    (user / "FreeOpusClip" / "projects" / "abc").mkdir(parents=True)
    (user / "WantedClip" / "tools" / "ffmpeg" / "bin").mkdir(parents=True)                 # made by "Get newer video tools"
    assert home_mod.default_home() == user / "FreeOpusClip"


def test_the_new_folder_wins_once_it_holds_work_of_its_own(user):
    (user / "FreeOpusClip" / "projects" / "abc").mkdir(parents=True)
    (user / "WantedClip" / "projects" / "def").mkdir(parents=True)
    assert home_mod.default_home() == user / "WantedClip"


def test_with_no_old_work_the_new_folder_is_used_once_it_exists(user):
    (user / "FreeOpusClip").mkdir()                                                         # an old folder with nothing in it
    (user / "WantedClip" / "tools").mkdir(parents=True)
    assert home_mod.default_home() == user / "WantedClip"


def test_the_tool_download_goes_to_the_same_folder_as_the_projects(user):
    (user / "FreeOpusClip" / "projects" / "abc").mkdir(parents=True)
    from wantedclip import newffmpeg
    assert newffmpeg.folder() == user / "FreeOpusClip" / "tools" / "ffmpeg" / "bin"


def test_empty_folders_the_app_makes_at_every_start_do_not_count_as_work(user):
    (user / "FreeOpusClip" / "projects" / "abc").mkdir(parents=True)
    (user / "WantedClip" / "projects").mkdir(parents=True)                                   # made empty by a start of the app in the new folder
    (user / "WantedClip" / "uploads").mkdir()
    assert home_mod.default_home() == user / "FreeOpusClip"
