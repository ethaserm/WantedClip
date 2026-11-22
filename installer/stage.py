#!/usr/bin/env python3
"""Builds the folder the Windows installer packs (the "stage" folder):

    WantedClip.exe          the icon you click (installer/launcher.cs)
    python\\                 its own Python with everything the app needs installed
    ffmpeg\\bin\\            ffmpeg and ffprobe (the app finds a folder like this next to itself)
    wantedclip\\, *.bat ...  the app, and the same helper files as the zip (Auto Clip.bat, Licence.bat, ...)

Used by .github/workflows/windows-installer.yml:  python installer/stage.py --out stage --python build/python --ffmpeg build/ffmpeg --launcher build/WantedClip.exe
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIRS = ("wantedclip", "freeopusclip")
APP_FILES = ("requirements.txt", "pyproject.toml", "README.md", "stop_wantedclip.ps1", "startup_shortcut.ps1", "schedule_autoclip.ps1", "make_pc_server.ps1")
# find_python.bat is replaced (the installed app carries its Python); "Update WantedClip.bat" replaces the app from a zip, which an installed copy does not do
SKIP_BAT = {"find_python.bat", "Update WantedClip.bat"}
PRUNE_DIRS = {"__pycache__", "test", "tests", "idlelib", "turtledemo", "Doc"}            # of the app and of the bundled Python: nothing the app needs


def _ignore(_dir, names):
    return [n for n in names if n in {"__pycache__"} or n.endswith((".pyc", ".pyo"))]


def prune(folder: Path, names=PRUNE_DIRS) -> int:
    """Delete folders the app never needs (cached bytecode, the Python test suite...). Returns how many."""
    n = 0
    for d in sorted((p for p in folder.rglob("*") if p.is_dir() and p.name in names), key=lambda p: -len(p.parts)):
        shutil.rmtree(d, ignore_errors=True)
        n += 1
    return n


def build(out: Path, python: Path, ffmpeg: Path, launcher: Path | None, version: str = "") -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for d in APP_DIRS:
        if (ROOT / d).is_dir():
            shutil.copytree(ROOT / d, out / d, ignore=_ignore)
    for f in APP_FILES:
        if (ROOT / f).is_file():
            shutil.copy2(ROOT / f, out / f)
    for bat in sorted(ROOT.glob("*.bat")):
        if bat.name not in SKIP_BAT:
            shutil.copy2(bat, out / bat.name)
    shutil.copy2(ROOT / "installer" / "find_python_installed.bat", out / "find_python.bat")
    shutil.copytree(python, out / "python", ignore=_ignore)
    prune(out / "python")
    shutil.copytree(ffmpeg, out / "ffmpeg")
    if launcher is not None:
        shutil.copy2(launcher, out / "WantedClip.exe")
    (out / "VERSION.txt").write_text((version or "unknown") + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--python", required=True, help="the folder holding python.exe with the app's packages installed")
    ap.add_argument("--ffmpeg", required=True, help="a folder that holds bin\\ffmpeg.exe and bin\\ffprobe.exe")
    ap.add_argument("--launcher", help="WantedClip.exe")
    ap.add_argument("--version", default="")
    a = ap.parse_args(argv)
    build(Path(a.out), Path(a.python), Path(a.ffmpeg), Path(a.launcher) if a.launcher else None, a.version)
    print("staged", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
