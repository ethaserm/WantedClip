"""A newer ffmpeg for computers that only have a very old one (some have a 2018 build) which cannot make every video the app asks for.

The app downloads the free "essentials" build from gyan.dev into its own folder (nothing else on the computer is changed) and uses it first from then on.
Only Windows is handled: elsewhere ffmpeg comes from the package manager."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from . import net

URLS = ("https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip", "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip")
OLD_BEFORE = 2021                                   # a build whose copyright ends before this year is too old for the editor's export


def home() -> Path:
    from .home import default_home                      # the same folder as the projects (an old FreeOpusClip folder is still used when it holds the work)
    return default_home()


def folder() -> Path:
    """Where the newer ffmpeg is: in the app's folder, or (if the folder moved after it was downloaded) in either default folder."""
    for base in (home(), Path.home() / "WantedClip", Path.home() / "FreeOpusClip"):
        found = base / "tools" / "ffmpeg" / "bin"
        if (found / f"ffmpeg{_exe()}").is_file() and (found / f"ffprobe{_exe()}").is_file():
            return found
    return home() / "tools" / "ffmpeg" / "bin"


def _exe() -> str:
    return ".exe" if os.name == "nt" else ""


def installed() -> bool:
    return (folder() / f"ffmpeg{_exe()}").is_file() and (folder() / f"ffprobe{_exe()}").is_file()


def use_if_installed() -> bool:
    """Put the app's own newer ffmpeg first on the search path (so it wins over an old one that is already on the computer). True when it is there."""
    if not installed():
        return False
    here = str(folder())
    if here not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = here + os.pathsep + os.environ.get("PATH", "")
    return True


def version_line() -> str:
    try:
        return subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, errors="replace", timeout=15).stdout.splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


def year_of(line: str) -> int:
    m = re.search(r"Copyright \(c\) \d{4}-(\d{4})", line or "")
    return int(m.group(1)) if m else 0


def is_old(line: str | None = None) -> bool:
    line = version_line() if line is None else line
    y = year_of(line)
    return bool(line) and 0 < y < OLD_BEFORE


class Fetch:
    """One download at a time, in the background; state() is what the page shows."""

    def __init__(self):
        self.lock = threading.Lock()
        self.busy = False
        self.message = ""
        self.error = ""

    def state(self) -> dict:
        line = version_line()
        return {"version": line[:80], "old": is_old(line), "own": installed(), "busy": self.busy, "message": self.message, "error": self.error, "windows": os.name == "nt"}

    def start(self) -> bool:
        with self.lock:
            if self.busy:
                return False
            self.busy, self.message, self.error = True, "Starting...", ""
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self) -> None:
        try:
            if os.name != "nt":
                raise RuntimeError("This is for Windows. On other systems update ffmpeg with your package manager.")
            work = Path(tempfile.mkdtemp(prefix="wc_ffmpeg_"))
            try:
                got = None
                for url in URLS:
                    try:
                        self.message = "Downloading (about 90 MB)..."
                        zpath = work / "ffmpeg.zip"
                        req = urllib.request.Request(url, headers={"User-Agent": "WantedClip"})
                        with urllib.request.urlopen(req, timeout=60, context=net.relaxed_context()) as r, open(zpath, "wb") as out:
                            total = int(r.headers.get("Content-Length") or 0)
                            done = 0
                            while True:
                                chunk = r.read(1 << 20)
                                if not chunk:
                                    break
                                out.write(chunk)
                                done += len(chunk)
                                if total:
                                    self.message = f"Downloading... {done * 100 // total}%"
                        got = zpath
                        break
                    except OSError:
                        continue
                if got is None:
                    raise RuntimeError("Could not download it. Check your internet connection and try again.")
                self.message = "Unpacking..."
                dest = folder()
                dest.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(got) as z:
                    names = {Path(n).name.lower(): n for n in z.namelist() if n.lower().endswith(("/ffmpeg.exe", "/ffprobe.exe")) and "/bin/" in n.lower()}
                    if "ffmpeg.exe" not in names or "ffprobe.exe" not in names:
                        raise RuntimeError("The download did not hold ffmpeg.")
                    for key in ("ffmpeg.exe", "ffprobe.exe"):
                        with z.open(names[key]) as src, open(dest / (key + ".new"), "wb") as dst:
                            shutil.copyfileobj(src, dst)
                    for key in ("ffmpeg.exe", "ffprobe.exe"):
                        os.replace(dest / (key + ".new"), dest / key)
                use_if_installed()
                self.message = "Done. The app now uses the newer video tools."
            finally:
                shutil.rmtree(work, ignore_errors=True)
        except Exception as e:  # noqa: BLE001 - said on the page
            self.error = str(e) or "It did not work."
            self.message = ""
        finally:
            self.busy = False
