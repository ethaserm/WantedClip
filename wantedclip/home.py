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
    return old if old.is_dir() and not new.exists() else new
