"""Where the app keeps its projects, settings and brand files."""
from __future__ import annotations

import os
from pathlib import Path


def default_home() -> Path:
    """~/WantedClip, or whatever WANTEDCLIP_HOME says. If you used the app under its old name (~/FreeOpusClip) and have not made the
    new folder yet, the old one keeps being used, so every project, setting and add-on is still there."""
    chosen = os.environ.get("WANTEDCLIP_HOME")
    if chosen:
        return Path(chosen)
    new, old = Path.home() / "WantedClip", Path.home() / "FreeOpusClip"
    if old.is_dir() and not new.exists():                       # the old folder, and no new one yet
        return old
    return old if has_data(old) and not has_data(new) else new          # a new folder with only a tool or empty folders in it must not hide the old one's work


def has_data(folder: Path) -> bool:
    """True when this folder holds the person's own work (a project, settings, music, a saved key...), not only tools the app put there or the empty folders it makes
    every time it starts. A WantedClip folder that holds only a downloaded ffmpeg and empty folders must not hide the projects of the old FreeOpusClip folder."""
    def filled(path: Path) -> bool:
        try:
            return path.is_file() or (path.is_dir() and any(path.iterdir()))
        except OSError:
            return False
    try:
        return folder.is_dir() and any(filled(folder / name) for name in ("projects", "uploads", "settings.json", "brand", "usage.json", "edits", "streams.json", "campaigns.json", "licence.json", "quota.json"))
    except OSError:
        return False
