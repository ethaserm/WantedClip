"""Keeps yt-dlp (the part that opens YouTube videos and streams) fresh.

YouTube changes something every week or two, and an old yt-dlp then stops recording streams ("the downloader is out of date").
`Start WantedClip.bat` and `Auto Clip.bat` run this first: it asks pip for a newer yt-dlp at most once every 20 hours (or 2 hours
after a failed try, for example with no internet) and never stops the app from starting (it gives up after 40 seconds, so a slow connection does not keep the app from opening)."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

STAMP = "yt-dlp-checked.json"
EVERY_OK, EVERY_FAILED = 20 * 3600, 2 * 3600


def due(home: Path, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    try:
        s = json.loads((Path(home) / STAMP).read_text(encoding="utf-8"))
        return now - float(s["t"]) > (EVERY_OK if s.get("ok") else EVERY_FAILED)
    except (OSError, ValueError, KeyError, TypeError):
        return True


def update(home: Path | None = None, run=subprocess.run, now: float | None = None, force: bool = False, log=print) -> str:
    """"fresh" (checked, nothing to do or updated), "failed" or "skipped" (checked recently)."""
    if home is None:
        from .home import default_home
        home = default_home()
    home = Path(home)
    if not force and not due(home, now):
        return "skipped"
    log("Checking for a newer YouTube downloader (yt-dlp) ...")
    ok = False
    try:
        r = run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]", "--quiet", "--disable-pip-version-check"],
                capture_output=True, text=True, timeout=40, errors="replace")
        ok = r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    try:
        home.mkdir(parents=True, exist_ok=True)
        (home / STAMP).write_text(json.dumps({"t": time.time() if now is None else now, "ok": ok}), encoding="utf-8")
    except OSError:
        pass
    log("The downloader is up to date." if ok else "Could not check (no internet?). Carrying on with the one that is installed.")
    return "fresh" if ok else "failed"


if __name__ == "__main__":
    try:
        update()
    except Exception:  # noqa: BLE001 - never stop the app from starting
        pass
