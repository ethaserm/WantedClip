"""Keeping the installed app up to date: look for a newer version on GitHub, download its installer and run it.

The installer (WantedClip-Setup.exe) is built by the "Windows installer" workflow and attached to a GitHub release (a tag such as v0.2.1).
The app only ever asks about the newest release of its own project and only downloads the file called WantedClip-Setup.exe from it. If the
project is private, GitHub needs a token (a free "fine-grained" one that may only read the project's contents), pasted once in Settings.

Updating runs the installer silently: it stops the running app, replaces the program files (your projects, clips and settings live in your
WantedClip folder and are not touched), and starts the app again.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__

REPO = "ethaserm/FreeOpusClip"
ASSET = "WantedClip-Setup.exe"
API = "https://api.github.com"
CHECK_EVERY = 6 * 3600.0                      # how often the app looks for a newer version by itself
MAX_SIZE = 1_500_000_000                      # an installer bigger than this is not ours


class UpdateError(Exception):
    """Something to tell the user in plain words."""


def parse_version(text) -> tuple[int, ...]:
    m = re.match(r"\s*v?(\d+(?:\.\d+){0,3})", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def is_newer(latest, current) -> bool:
    a, b = parse_version(latest), parse_version(current)
    if not a:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _headers(token: str, accept: str = "application/vnd.github+json") -> dict:
    h = {"Accept": accept, "User-Agent": "WantedClip-updater", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = "Bearer " + token
    return h


def _explain(code: int, token: str) -> str:
    if code == 404 and not token:
        return "GitHub does not show this project to the app because it is private. Paste a GitHub token under Settings, Updates (the steps are there)."
    if code == 404:
        return "GitHub found no release yet, or the token cannot see the project. Make sure the token may read this project's contents."
    if code == 401:
        return "GitHub did not accept the token. It may have run out: make a new one and paste it again."
    if code == 403:
        return "GitHub said no. The token may be missing the permission to read the project's contents, or there were too many tries. Try again later."
    return f"GitHub answered with error {code}."


def test_release():
    """For the build's own check of the update path: WANTEDCLIP_UPDATE_TEST_FILE (an installer on this computer) and WANTEDCLIP_UPDATE_TEST_VERSION
    stand in for a newer release. Not used otherwise."""
    path, version = os.environ.get("WANTEDCLIP_UPDATE_TEST_FILE"), os.environ.get("WANTEDCLIP_UPDATE_TEST_VERSION")
    if not (path and version and Path(path).is_file()):
        return None
    return {"version": version, "tag": "v" + version, "notes": "Test release.", "asset": {"name": ASSET, "size": Path(path).stat().st_size, "url": Path(path).as_uri()}}


def latest_release(token: str = "", repo: str = REPO, api: str = API, opener=None) -> dict:
    """The newest published release that has the installer attached: {"version", "tag", "notes", "asset": {"name", "size", "url"}}."""
    fake = test_release()
    if fake:
        return fake
    req = urllib.request.Request(f"{api}/repos/{repo}/releases/latest", headers=_headers(token))
    try:
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise UpdateError(_explain(e.code, token)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"Could not reach GitHub ({getattr(e, 'reason', e)}).") from None
    tag = str(data.get("tag_name") or "")
    asset = next((a for a in data.get("assets") or [] if a.get("name") == ASSET and a.get("state", "uploaded") == "uploaded"), None)
    if not parse_version(tag) or asset is None or not asset.get("url"):
        raise UpdateError("The newest release has no installer attached yet. Try again in a few minutes.")
    return {"version": ".".join(str(x) for x in parse_version(tag)), "tag": tag, "notes": str(data.get("body") or "")[:1500],
            "asset": {"name": ASSET, "size": int(asset.get("size") or 0), "url": str(asset["url"])}}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def download(asset: dict, token: str, dest: Path, progress=None) -> Path:
    """Fetch the installer into `dest`. GitHub answers the first request with a redirect to a signed address; that second request must not carry the token."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    url, want = str(asset["url"]), int(asset.get("size") or 0)
    if want > MAX_SIZE:
        raise UpdateError("The installer is much bigger than expected, so it was not downloaded.")
    try:
        if url.startswith("file:"):                                                         # the build's own check
            src = Path(urllib.request.url2pathname(urllib.parse.urlparse(url).path))
            total = src.stat().st_size
            with open(src, "rb") as fin, open(part, "wb") as out:
                done = 0
                while chunk := fin.read(1 << 20):
                    out.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        else:
            resp, location = None, ""
            try:
                resp = urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, headers=_headers(token, "application/octet-stream")), timeout=30)
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    location = e.headers["Location"]
                else:
                    raise UpdateError(_explain(e.code, token)) from None
            if resp is None:
                resp = urllib.request.urlopen(urllib.request.Request(location, headers={"User-Agent": "WantedClip-updater"}), timeout=60)
            with resp, open(part, "wb") as out:
                total = int(resp.headers.get("Content-Length") or want or 0)
                done = 0
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
                    done += len(chunk)
                    if done > MAX_SIZE:
                        raise UpdateError("The download is bigger than expected, so it was stopped.")
                    if progress:
                        progress(done, total)
        if want and part.stat().st_size != want:
            raise UpdateError("The download is not complete (the size is wrong). Try again.")
        if part.stat().st_size < 1_000_000:
            raise UpdateError("The download is too small to be the installer. Try again.")
        os.replace(part, dest)
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as e:
        part.unlink(missing_ok=True)
        raise UpdateError(_explain(e.code, token)) from None
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"The download stopped ({getattr(e, 'reason', e)}). Try again.") from None
    return dest


def can_self_update(root: Path | None = None, executable: str | None = None, platform: str | None = None) -> bool:
    """True in the app installed by WantedClip-Setup.exe (its own Python next to WantedClip.exe), the only copy that can replace itself."""
    if not (platform or sys.platform).startswith("win"):
        return False
    root = root or Path(__file__).resolve().parent.parent
    try:
        return (root / "WantedClip.exe").is_file() and Path(executable or sys.executable).resolve().parent == (root / "python").resolve()
    except OSError:
        return False


def launch_installer(path: Path) -> None:
    """Start the installer silently, on its own: it must outlive the app, which it stops and starts again."""
    args = [str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", f"/LOG={path.with_name('setup.log')}"]      # the log says what happened if it fails
    base = 0x00000008 | 0x00000200                                       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):                              # first out of the app's job (see winjob.py), then plainly
        try:
            subprocess.Popen(args, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except (OSError, ValueError):
            continue
    raise UpdateError("Windows would not start the installer.")


class Updater:
    """What the app knows about updates, and the work of checking and installing (the pieces it uses can be swapped, for tests)."""

    def __init__(self, store, current: str = __version__, *, fetch=latest_release, fetch_file=download, launch=launch_installer,
                 can_install=can_self_update, folder: Path | None = None, clock=time.time, sleep=time.sleep, wait_for_installer: float = 180.0):
        self.store, self.current = store, current
        self.fetch, self.fetch_file, self.launch, self.can_install = fetch, fetch_file, launch, can_install
        self.folder = folder or Path(tempfile.gettempdir()) / "WantedClip-update"
        self.clock, self.sleep, self.wait_for_installer = clock, sleep, wait_for_installer
        self._lock = threading.RLock()
        self._busy = False
        self.state = {"checked": 0.0, "latest": None, "error": "", "phase": "idle", "pct": 0}

    # -- what is saved in Settings
    def _token(self) -> str:
        return str(self.store.settings().get("update_token") or "")

    def auto(self) -> bool:
        return bool(self.store.settings().get("update_auto", True))

    # -- looking
    def check(self) -> dict:
        try:
            rel = self.fetch(self._token())
            with self._lock:
                self.state.update(latest=rel, error="", checked=self.clock())
        except UpdateError as e:
            with self._lock:
                self.state.update(error=str(e), checked=self.clock())
        return self.public()

    def available(self) -> bool:
        latest = self.state.get("latest")
        return bool(latest and is_newer(latest["version"], self.current))

    def public(self) -> dict:
        with self._lock:
            latest = self.state.get("latest") or {}
            return {"current": self.current, "available": self.available(), "version": latest.get("version", "") if self.available() else "",
                    "notes": latest.get("notes", "") if self.available() else "", "can_install": bool(self.can_install()), "token_set": bool(self._token()),
                    "auto": self.auto(), "checked": self.state["checked"], "error": self.state["error"], "phase": self.state["phase"], "pct": self.state["pct"], "repo": REPO}

    def run_forever(self, first_delay: float = 90.0) -> None:
        """The background look: soon after the app starts, then every few hours (only when "look for updates by itself" is on)."""
        def loop():
            self.sleep(first_delay)
            while True:
                try:
                    if self.auto() and self.state["phase"] == "idle":
                        self.check()
                except Exception:  # noqa: BLE001 - a look for updates must never take the app down
                    pass
                self.sleep(CHECK_EVERY)
        threading.Thread(target=loop, daemon=True, name="update-check").start()

    # -- installing
    def install(self) -> None:
        if not self.can_install():
            raise UpdateError("The app can only update itself when it was installed with WantedClip-Setup.exe.")
        with self._lock:
            if self._busy:
                raise UpdateError("An update is already on its way.")
            if not self.available():
                raise UpdateError("There is no newer version to install. Press Check now first.")
            self._busy = True
            self.state.update(phase="downloading", pct=0, error="")
        threading.Thread(target=self._run, daemon=True, name="update-install").start()

    def _progress(self, done: int, total: int) -> None:
        self.state["pct"] = int(100 * done / total) if total else 0

    def _run(self) -> None:
        try:
            latest = self.state["latest"]
            path = self.fetch_file(latest["asset"], self._token(), self.folder / ASSET, self._progress)
            with self._lock:
                self.state.update(phase="installing", pct=100)
            self.launch(path)                              # from here the installer stops this app, replaces its files and starts it again
            self.sleep(self.wait_for_installer)            # still here after this long: the installer did not take over
            raise UpdateError(f"The installer did not start the update. You can run it yourself: {path}")
        except UpdateError as e:
            with self._lock:
                self.state.update(error=str(e), phase="idle", pct=0)
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self.state.update(error=f"The update failed: {e}", phase="idle", pct=0)
        finally:
            with self._lock:
                self._busy = False
