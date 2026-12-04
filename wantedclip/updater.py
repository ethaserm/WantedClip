"""Keeping the app up to date: look for a newer version on GitHub, download it and put it in place.

The "Windows installer" workflow attaches two files to every GitHub release (a tag such as v0.2.1): WantedClip-Setup.exe (the installer) and
WantedClip.zip (the app's own files). The app only ever asks about the newest release of its own project and only downloads those two files. If
the project is private, GitHub needs a token (a free "fine-grained" one that may only read the project's contents), pasted once in Settings.

* The installed app (WantedClip-Setup.exe) runs the new installer silently: it stops the running app, replaces the program files and starts the
  app again.
* A copy unpacked from the zip downloads WantedClip.zip, installs any new parts the new version needs, copies the new files over its own folder,
  starts a small helper and ends; the helper waits until this app has ended (so its port is free), then starts the new copy.

Your projects, clips and settings live in your WantedClip folder (in your user folder) and are not touched by either.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__

REPO = "ethaserm/FreeOpusClip"
ASSET = "WantedClip-Setup.exe"
ZIP_ASSET = "WantedClip.zip"
KEEP_AS_IS = {"Start WantedClip.bat"}         # a batch file that is running must not be overwritten: the black window would read the new text at the old place
API = "https://api.github.com"
CHECK_EVERY = 30 * 60.0                      # how often the app looks for a newer version by itself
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


def _ssl_context() -> ssl.SSLContext:
    """The computer's own trusted certificates (what the browser uses), without Python 3.13's extra-strict fine-print check (see net.py)."""
    from .net import relaxed_context
    return relaxed_context()


def _is_certificate_problem(error: BaseException) -> bool:
    reason = getattr(error, "reason", error)
    return isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(error)


def powershell_download(url: str, dest: Path) -> None:
    """Download with Windows' own tool, which trusts exactly what Windows trusts (also what a school network or antivirus program adds)."""
    if os.name != "nt":
        raise OSError("no Windows download tool here")
    env = {**os.environ, "WC_URL": url, "WC_OUT": str(dest)}
    script = "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -UseBasicParsing -Uri $env:WC_URL -OutFile $env:WC_OUT"
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], env=env, capture_output=True, text=True, timeout=1800, errors="replace")
    if r.returncode != 0 or not dest.is_file():
        raise OSError((r.stderr or "Windows could not download it").strip()[-200:])


def _asset(data: dict, name: str) -> dict | None:
    a = next((a for a in data.get("assets") or [] if a.get("name") == name and a.get("state", "uploaded") == "uploaded" and a.get("url")), None)
    return {"name": name, "size": int(a.get("size") or 0), "url": str(a["url"])} if a else None


def latest_release(token: str = "", repo: str = REPO, api: str = API, opener=None) -> dict:
    """The newest published release that has something to install attached:
    {"version", "tag", "notes", "asset": the installer or None, "zip": the zip of the app's files or None}, each {"name", "size", "url"}."""
    fake = test_release()
    if fake:
        return fake
    req = urllib.request.Request(f"{api}/repos/{repo}/releases/latest", headers=_headers(token))
    try:
        with (opener or (lambda rq, timeout: urllib.request.urlopen(rq, timeout=timeout, context=_ssl_context())))(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise UpdateError(_explain(e.code, token)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"Could not reach GitHub ({getattr(e, 'reason', e)}).") from None
    tag = str(data.get("tag_name") or "")
    installer, zipped = _asset(data, ASSET), _asset(data, ZIP_ASSET)
    if not parse_version(tag) or (installer is None and zipped is None):
        raise UpdateError("The newest release has no installer attached yet. Try again in a few minutes.")
    return {"version": ".".join(str(x) for x in parse_version(tag)), "tag": tag, "notes": str(data.get("body") or "")[:1500], "asset": installer, "zip": zipped}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def download(asset: dict, token: str, dest: Path, progress=None, min_size: int = 1_000_000, fallback=powershell_download) -> Path:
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
            resp, location, by_windows = None, "", False
            ctx = _ssl_context()
            try:
                resp = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ctx)).open(urllib.request.Request(url, headers=_headers(token, "application/octet-stream")), timeout=30)
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    location = e.headers["Location"]
                else:
                    raise UpdateError(_explain(e.code, token)) from None
            if resp is None:
                try:
                    resp = urllib.request.urlopen(urllib.request.Request(location, headers={"User-Agent": "WantedClip-updater"}), timeout=60, context=ctx)
                except (urllib.error.URLError, OSError) as e:
                    if fallback is None or not _is_certificate_problem(e):
                        raise
                    fallback(location, part)                                                # this network's certificate is not one Python accepts: Windows' own tool does
                    by_windows = True
            if not by_windows:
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
            elif progress:
                progress(part.stat().st_size, part.stat().st_size)
        if want and part.stat().st_size != want:
            raise UpdateError("The download is not complete (the size is wrong). Try again.")
        if part.stat().st_size < min_size:
            raise UpdateError("The download is too small to be the update. Try again.")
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


def can_zip_update(root: Path | None = None, platform: str | None = None) -> bool:
    """True in a copy unpacked from the zip on Windows (the start script and the app's files are in this folder, and the folder can be written to)."""
    if not (platform or sys.platform).startswith("win"):
        return False
    root = root or Path(__file__).resolve().parent.parent
    try:
        return ((root / "Start WantedClip.bat").is_file() and (root / "requirements.txt").is_file() and (root / "wantedclip" / "__init__.py").is_file()
                and not (root / "WantedClip.exe").is_file() and os.access(root, os.W_OK))
    except OSError:
        return False


def install_kind() -> str:
    """"installer" (installed with WantedClip-Setup.exe), "zip" (unpacked from the zip, Windows) or "" (this copy cannot update itself)."""
    return "installer" if can_self_update() else "zip" if can_zip_update() else ""


def _safe_members(zf: zipfile.ZipFile) -> str:
    """The one folder every file of the update zip sits in ("WantedClip/"), or an UpdateError when the zip is not what the build makes."""
    names = [n for n in zf.namelist() if not n.endswith("/")]
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) != 1 or any(n.startswith(("/", "\\")) or ".." in n.split("/") or ":" in n.split("/")[0] for n in names):
        raise UpdateError("The update file is not what it should be, so it was not used.")
    top = tops.pop()
    for need in ("wantedclip/__init__.py", "Start WantedClip.bat", "requirements.txt"):
        if f"{top}/{need}" not in names:
            raise UpdateError("The update file is missing parts of the app, so it was not used.")
    if sum(i.file_size for i in zf.infolist()) > 300_000_000:
        raise UpdateError("The update file is much bigger than expected, so it was not used.")
    return top


def apply_zip(zip_path: Path, root: Path, run=subprocess.run, python: str | None = None) -> int:
    """Put the files of an update zip over the app's folder (only what the zip holds: nothing else in the folder is touched, nothing is
    deleted). New parts the new version needs (requirements.txt changed) are installed first, so a failure leaves the old version whole.
    Returns how many files were put in place."""
    root = Path(root)
    work = Path(tempfile.mkdtemp(prefix="wc-update-"))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            top = _safe_members(zf)
            zf.extractall(work)
        src = work / top
        new_req, old_req = src / "requirements.txt", root / "requirements.txt"
        if not old_req.is_file() or old_req.read_bytes().strip() != new_req.read_bytes().strip():
            try:
                r = run([python or sys.executable, "-m", "pip", "install", "-q", "-r", str(new_req)], capture_output=True, text=True, timeout=1800, errors="replace")
            except (OSError, subprocess.SubprocessError) as e:
                raise UpdateError(f"The new version needs some parts that could not be installed ({e}). Nothing was changed.") from None
            if getattr(r, "returncode", 0) != 0:
                raise UpdateError("The new version needs some parts that could not be installed (check the internet connection). Nothing was changed.")
        count = 0
        for f in sorted(p for p in src.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            rel = f.relative_to(src)
            if rel.as_posix() in KEEP_AS_IS:
                continue
            dest = root / rel
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
            except OSError as e:
                raise UpdateError(f"A file could not be replaced ({rel}: {e}). Close other windows of the app and try again.") from None
            count += 1
        return count
    except zipfile.BadZipFile:
        raise UpdateError("The update file could not be opened. Try again.") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)


# A little program that waits until the app that started it has ended (so its port is free and nothing has to be closed by force), then starts
# the start script in a minimised console of its own. It only needs Python itself.
_RESTART_HELPER = r"""
import ctypes, subprocess, sys, time
pid, bat, root = int(sys.argv[1]), sys.argv[2], sys.argv[3]
try:
    handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.WaitForSingleObject(handle, 180000)
        ctypes.windll.kernel32.CloseHandle(handle)
    else:
        time.sleep(10)
except Exception:
    time.sleep(10)
time.sleep(1.5)
info = subprocess.STARTUPINFO()
info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
info.wShowWindow = 7
subprocess.Popen(["cmd.exe", "/c", bat, "startup"], cwd=root, creationflags=0x00000010 | 0x00000200, startupinfo=info, close_fds=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
import urllib.request                                          # the new copy should answer within a few minutes; if not, say so (never silence)
end = time.time() + 240
while time.time() < end:
    for port in range(8795, 8805):
        try:
            if urllib.request.urlopen("http://127.0.0.1:%d/ping" % port, timeout=2).read() == b"wantedclip":
                sys.exit(0)
        except Exception:
            pass
    time.sleep(3)
try:
    ctypes.windll.user32.MessageBoxW(0, "WantedClip was updated but did not start by itself.\n\nOpen it again with Start WantedClip.bat (in its folder).", "WantedClip", 0x30)
except Exception:
    pass
"""


def restart_from_zip(root: Path | None = None, pid: int | None = None) -> None:
    """Start the helper that starts this folder's app again once the process `pid` (this app) has ended. It must outlive this app."""
    root = root or Path(__file__).resolve().parent.parent
    args = [sys.executable, "-c", _RESTART_HELPER, str(pid or os.getpid()), str(root / "Start WantedClip.bat"), str(root)]
    base = 0x08000000 | 0x00000200                                         # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    for flags in (base | 0x01000000, base):                                # first out of the app's job (see winjob.py), then plainly
        try:
            subprocess.Popen(args, cwd=str(root), creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except (OSError, ValueError):
            continue
    raise UpdateError("Windows would not start the new version.")


def end_this_app() -> None:
    """The app ends itself (the helper started by restart_from_zip then starts the new copy)."""
    os._exit(0)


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
                 can_install=lambda: bool(install_kind()), kind=install_kind, apply=apply_zip, restart=restart_from_zip, quit_app=end_this_app,
                 folder: Path | None = None, clock=time.time, sleep=time.sleep, wait_for_installer: float = 180.0, before_quit: float = 2.5):
        self.store, self.current = store, current
        self.fetch, self.fetch_file, self.launch, self.can_install = fetch, fetch_file, launch, can_install
        self.kind, self.apply, self.restart, self.quit_app, self.before_quit = kind, apply, restart, quit_app, before_quit
        self.folder = folder or Path(tempfile.gettempdir()) / "WantedClip-update"
        self.clock, self.sleep, self.wait_for_installer = clock, sleep, wait_for_installer
        self._lock = threading.RLock()
        self._busy = False
        self._looking = threading.Lock()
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

    def check_in_background(self) -> dict:
        """Look for a newer version WITHOUT making the caller wait (a slow or blocked network must never hold up the page): answers at once with what is known."""
        if not self._looking.acquire(blocking=False):
            return self.public()
        def run():
            try:
                self.check()
            except Exception:  # noqa: BLE001 - a look must never take the app down
                pass
            finally:
                self._looking.release()
        threading.Thread(target=run, daemon=True, name="update-look").start()
        return self.public()

    def available(self) -> bool:
        latest = self.state.get("latest")
        return bool(latest and is_newer(latest["version"], self.current))

    def public(self) -> dict:
        with self._lock:
            latest = self.state.get("latest") or {}
            return {"current": self.current, "available": self.available(), "version": latest.get("version", "") if self.available() else "",
                    "notes": latest.get("notes", "") if self.available() else "", "can_install": bool(self.can_install()), "kind": self.kind() if self.can_install() else "",
                    "token_set": bool(self._token()),
                    "auto": self.auto(), "checked": self.state["checked"], "error": self.state["error"], "phase": self.state["phase"], "pct": self.state["pct"], "repo": REPO}

    def run_forever(self, first_delay: float = 20.0) -> None:
        """The background look: soon after the app starts, then every half hour (only when "look for updates by itself" is on)."""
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
            raise UpdateError("The app can only update itself when it was installed with WantedClip-Setup.exe, or unpacked from the WantedClip zip on Windows.")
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
            if self.kind() == "zip":
                if not latest.get("zip"):
                    raise UpdateError("This release has no update file for copies from the zip yet. Try again in a few minutes.")
                path = self.fetch_file(latest["zip"], self._token(), self.folder / ZIP_ASSET, self._progress, min_size=50_000)
                with self._lock:
                    self.state.update(phase="installing", pct=100)
                self.apply(path, Path(__file__).resolve().parent.parent)        # the new files go over this folder (and any new parts are installed first)
                self.restart()                                                  # a helper that waits for this app to end, then starts the new copy
                self.sleep(self.before_quit)                                    # the page gets its last answer ("restarting") ...
                self.quit_app()                                                 # ... and this old copy ends, which frees its port for the new one
                raise UpdateError("The new version was put in place, but it did not start by itself. Close this window and start WantedClip again.")
            if not latest.get("asset"):
                raise UpdateError("This release has no installer attached yet. Try again in a few minutes.")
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
