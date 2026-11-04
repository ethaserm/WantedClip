import os
import time

from freeopusclip import media


def make_ffmpeg_folder(path):
    path.mkdir(parents=True)
    exe = ".exe" if os.name == "nt" else ""
    for name in ("ffmpeg", "ffprobe"):
        (path / f"{name}{exe}").write_bytes(b"x")
    return path


def test_finds_an_unzipped_ffmpeg_in_downloads(tmp_path):
    bin_dir = make_ffmpeg_folder(tmp_path / "Downloads" / "ffmpeg-9.0.2-essentials_build" / "bin")
    assert media.find_local_ffmpeg([tmp_path / "Downloads"]) == bin_dir


def test_finds_it_one_folder_deeper(tmp_path):
    # Windows "Extract All" often makes ffmpeg-release-essentials/ffmpeg-x.y-essentials_build/bin
    bin_dir = make_ffmpeg_folder(tmp_path / "ffmpeg-release-essentials" / "ffmpeg-9.0-essentials_build" / "bin")
    assert media.find_local_ffmpeg([tmp_path]) == bin_dir


def test_finds_it_when_the_exes_sit_directly_in_the_folder(tmp_path):
    folder = make_ffmpeg_folder(tmp_path / "ffmpeg")
    assert media.find_local_ffmpeg([tmp_path]) == folder


def test_prefers_the_newest_copy(tmp_path):
    old = make_ffmpeg_folder(tmp_path / "ffmpeg-8.0-essentials_build" / "bin")
    time.sleep(0.05)
    new = make_ffmpeg_folder(tmp_path / "ffmpeg-9.0-essentials_build" / "bin")
    os.utime(old, (1, 1))
    assert media.find_local_ffmpeg([tmp_path]) == new


def test_ignores_folders_missing_ffprobe_and_missing_roots(tmp_path):
    incomplete = tmp_path / "ffmpeg-bad" / "bin"
    incomplete.mkdir(parents=True)
    (incomplete / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).write_bytes(b"x")
    assert media.find_local_ffmpeg([tmp_path, tmp_path / "does-not-exist"]) is None


def test_system_ffmpeg_is_left_alone(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: "/usr/bin/" + name)
    before = os.environ["PATH"]
    assert media.use_local_ffmpeg_if_needed() is None
    assert os.environ["PATH"] == before


def test_local_ffmpeg_is_added_to_path_when_none_installed(tmp_path, monkeypatch):
    bin_dir = make_ffmpeg_folder(tmp_path / "ffmpeg-9.0-essentials_build" / "bin")
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    monkeypatch.setattr(media, "find_local_ffmpeg", lambda roots=None: bin_dir)
    monkeypatch.setenv("PATH", "/somewhere")
    assert media.use_local_ffmpeg_if_needed() == bin_dir
    assert os.environ["PATH"].startswith(str(bin_dir) + os.pathsep)
