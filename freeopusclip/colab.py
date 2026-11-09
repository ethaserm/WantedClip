"""Helpers for the Google Colab notebook, kept here (not in the notebook) so they can be tested."""
from __future__ import annotations

import html
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

from . import pipeline
from .highlights import fmt_ts
from .presets import LENGTHS, RESOLUTIONS

LENGTH_CHOICES = {"Under 30 seconds": "short", "Up to 60 seconds": "medium",
                  "60 to 90 seconds": "long", "Up to 3 minutes": "extra"}


def colab_secret(name: str) -> str:
    """A value saved in Colab's Secrets panel (the key icon on the left), or "" if there isn't one."""
    try:
        from google.colab import userdata
        return (userdata.get(name) or "").strip()
    except Exception:  # noqa: BLE001 - not in Colab, no such secret, or notebook access not allowed
        return ""


def parse_clock(value) -> float:
    """83.5, '83.5', '1:23', '1:23.5' or '1:02:03' -> seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    parts = str(value).strip().split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise SystemExit(f"'{value}' isn't a time. Use something like 1:23 or 83.5")
    if not 1 <= len(nums) <= 3 or any(n < 0 for n in nums):
        raise SystemExit(f"'{value}' isn't a time. Use something like 1:23 or 83.5")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def get_video(how: str, link: str = "", drive_path: str = "", dest: str = "/content/videos") -> str:
    """Get the video into Colab: upload a file, download a link, or use a file in Google Drive."""
    Path(dest).mkdir(parents=True, exist_ok=True)

    if how.lower().startswith("paste"):
        if not link.strip():
            raise SystemExit("Paste a video link in the box first.")
        from .cli import _download
        try:
            return _download(link.strip(), Path(dest))
        except Exception as e:  # noqa: BLE001
            raise SystemExit(
                f"Couldn't download that link ({type(e).__name__}). Sites like YouTube often block Colab. "
                "Download the video on your computer and use 'Upload a file' instead.") from e

    if how.lower().startswith("google drive"):
        from google.colab import drive
        drive.mount("/content/drive")
        path = Path("/content/drive/MyDrive") / drive_path.strip().lstrip("/")
        if not path.is_file():
            raise SystemExit(f"Couldn't find that file in your Google Drive: {path}")
        return str(path)

    from google.colab import files
    uploaded = files.upload()  # shows a "Choose files" button; saves into the current folder
    if not uploaded:
        raise SystemExit("No file was uploaded. Run this cell again and choose a video.")
    name = next(iter(uploaded))
    target = Path(dest) / Path(name).name
    shutil.move(name, target)
    return str(target)


class Session:
    """One video's clips: find them, export them, tweak them, download them."""

    def __init__(self, video, out_dir, info, words, clips, opts, log=print):
        self.video, self.out_dir, self.info = video, str(out_dir), info
        self.words, self.clips, self.opts, self.log = words, clips, opts, log
        self.files: dict[int, str] = {}
        self.detector = pipeline.get_detector(opts["reframe"], log)

    def export(self, indexes=None) -> None:
        o = self.opts
        done = pipeline.render_clips(
            self.video, self.info, self.words, self.clips, self.out_dir, indexes,
            reframe=o["reframe"], size=RESOLUTIONS[o["res"]], caption_style=o["caption_style"],
            hook=o["hook"], detector=self.detector, log=self.log)
        for r in done:
            self.files[r["index"]] = r["file"]

    def trim(self, number: int, start, end) -> None:
        """Change clip #number's start/end (seconds or m:ss) and export it again."""
        if not 1 <= number <= len(self.clips):
            raise SystemExit(f"There is no clip #{number}. Choose 1 to {len(self.clips)}.")
        s, e = parse_clock(start), parse_clock(end)
        if self.info.duration:
            e = min(e, self.info.duration)
        if e - s < 3:
            raise SystemExit("A clip needs to be at least 3 seconds long.")
        if e - s > 300:
            raise SystemExit("Clips can be at most 5 minutes long.")
        clip = self.clips[number - 1]
        clip.start, clip.end = s, e
        self.export([number - 1])

    def path(self, index: int) -> Path:
        return Path(self.out_dir) / self.files[index]

    def show(self, only: list[int] | None = None, embed: bool = True) -> None:
        from IPython.display import HTML, Video, display

        for i, clip in enumerate(self.clips):
            if (only is not None and i not in only) or i not in self.files:
                continue
            title = html.escape(clip.title or f"Clip {i + 1}")
            why = html.escape(clip.reason or "")
            display(HTML(
                f"<div style='margin-top:18px'><b style='font-size:16px'>#{i + 1} &nbsp;{title}</b><br>"
                f"<span style='color:#888'>score {clip.score:.0f} &middot; {fmt_ts(clip.start)}&ndash;{fmt_ts(clip.end)}"
                f" &middot; {clip.duration:.0f}s</span><br><span style='color:#888'>{why}</span></div>"))
            p = self.path(i)
            if embed and p.stat().st_size < 40_000_000:
                display(Video(str(p), embed=True, width=300, html_attributes="controls"))
            else:
                print(f"  (saved as {p.name}; use the download cell below)")

    def zip(self) -> str:
        target = Path(self.out_dir).parent / "FreeOpusClip_clips.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
            for i in sorted(self.files):
                z.write(self.path(i), self.files[i])
        return str(target)

    def download(self) -> None:
        from google.colab import files
        files.download(self.zip())


def analyze(video: str, out_dir: str = "/content/output", *, clips: int = 5, length: str = "medium",
            find: str = "", whisper: str = "small", language: str = "", ai: str = "Basic (no AI)",
            groq_key: str = "", caption_style: str = "pop", reframe: str = "auto", hook: bool = True,
            res: str = "720", use_gpu: bool = True, log=print) -> Session:
    """Transcribe the video and pick the best clips. Call .export() on the result to render them."""
    length = LENGTH_CHOICES.get(length, length)
    if length not in LENGTHS:
        raise SystemExit(f"Unknown clip length '{length}'.")
    min_s, max_s = LENGTHS[length]
    provider, key = "none", None
    if ai.lower().startswith("groq"):
        groq_key = groq_key.strip() or colab_secret("GROQ_API_KEY")
        if not groq_key:
            raise SystemExit("Paste your free Groq key in the box (or save it once in Colab's Secrets as "
                             "GROQ_API_KEY), or choose 'Basic (no AI)'.")
        provider, key = "groq", groq_key.strip()
    info, words, picked = pipeline.analyze(
        video, out_dir, n=int(clips), min_s=min_s, max_s=max_s, find=find.strip(),
        whisper_model=whisper, language=re.sub(r"[^a-zA-Z-]", "", language) or None,
        device="auto" if use_gpu else "cpu",
        llm_provider=provider, llm_api_key=key, log=log)
    opts = {"reframe": reframe, "caption_style": caption_style, "hook": bool(hook), "res": res}
    return Session(video, out_dir, info, words, picked, opts, log)


# ---------------------------------------------------------------------------- the app, inside Colab

CLOUDFLARED_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
TUNNEL_URL = re.compile(r"https://[-a-z0-9]+\.trycloudflare\.com")
PASSWORD_CHARS = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes (0/o, 1/l/i)


def start_cloudflare_tunnel(port: int, binary: str | Path | None = None, timeout: float = 60):
    """Open a free public https link (trycloudflare.com) to a server on this machine.

    Returns (url, process). Raises RuntimeError if no link appears in time."""
    binary = Path(binary or "/content/cloudflared")
    if not binary.exists():
        binary.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(CLOUDFLARED_URL, binary)
        binary.chmod(0o755)
    proc = subprocess.Popen(
        [str(binary), "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate", "--protocol", "http2"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines: queue.Queue = queue.Queue()

    def drain():  # keep reading so the tunnel never stalls on a full pipe
        for line in proc.stdout:
            lines.put(line)

    threading.Thread(target=drain, daemon=True).start()
    deadline, seen = time.time() + timeout, []
    while time.time() < deadline:
        try:
            line = lines.get(timeout=0.5)
        except queue.Empty:
            if proc.poll() is not None:
                break
            continue
        seen.append(line.strip())
        found = TUNNEL_URL.search(line)
        if found:
            return found.group(0), proc
    proc.terminate()
    raise RuntimeError("no link appeared: " + " | ".join(seen[-3:]))


def _show_link(url: str, password: str) -> None:
    text = (f"\nFreeOpusClip is ready.\n  1. Open this link: {url}\n  2. Password: {password}\n"
            "Keep this notebook tab open while you use it. Press stop on this step to turn it off.\n")
    try:
        from IPython.display import HTML, display
        display(HTML(
            "<div style='font-family:Segoe UI,Arial,sans-serif;padding:18px 20px;border-radius:14px;"
            "background:#15151f;color:#f2f2f8;max-width:680px;border:1px solid #2a2a3c'>"
            "<div style='font-size:19px;font-weight:700;margin-bottom:10px'>FreeOpusClip is ready</div>"
            f"<div style='margin:8px 0'>1. Open this link: <a href='{html.escape(url)}' target='_blank' "
            f"style='color:#b5a3ff;font-size:16px'>{html.escape(url)}</a></div>"
            "<div style='margin:8px 0'>2. Password: "
            f"<code style='font-size:20px;background:#0a0a10;padding:3px 10px;border-radius:8px'>{html.escape(password)}</code></div>"
            "<div style='color:#9a9ab3;margin-top:12px;font-size:13px'>Keep this notebook tab open while you use the app. "
            "Press the stop button on this step to turn it off. Download your clips before you leave: "
            "everything here is deleted when the session ends.</div></div>"))
    except ImportError:
        print(text)


ADDON_NAME = re.compile(r"[a-z0-9_-]{1,40}")
ADDON_FILE = re.compile(r"[A-Za-z0-9_.-]{1,80}")
ADDON_TYPES = (".py", ".js", ".css", ".txt", ".json", ".ps1", ".bat")


def extract_addon_zip(data: bytes, extras_root: Path, max_bytes: int = 5_000_000) -> list[str]:
    """Unpack the add-on folders in a zip (like the Today installer) into <home>/extras/<name>/.

    Only plain files directly inside a folder with a simple name are kept: no sub-folders, no odd names or types,
    nothing that could land outside the extras folder. Returns the add-on names that were installed."""
    import io
    import zipfile
    names: set[str] = set()
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p]
            if info.is_dir() or len(parts) < 2 or any(p in (".", "..") for p in parts):
                continue
            name, fname = parts[-2], parts[-1]
            if not ADDON_NAME.fullmatch(name) or not ADDON_FILE.fullmatch(fname) or not fname.lower().endswith(ADDON_TYPES) \
                    or fname.startswith("."):
                continue
            total += info.file_size
            if total > max_bytes:
                raise ValueError("That zip is too big to be an add-on.")
            dest = Path(extras_root) / name / fname
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(info))
            names.add(name)
    return sorted(names)


def install_addons(home: str = "/content/freeopusclip_data", log=print) -> list[str]:
    """Upload an add-on zip (like the Today installer) and/or a cookies.txt from your computer into this session."""
    from google.colab import files
    home_dir = Path(home)
    installed: list[str] = []
    for name, data in files.upload().items():
        if name.lower().endswith(".zip"):
            try:
                found = extract_addon_zip(data, home_dir / "extras")
            except (ValueError, OSError, Exception) as e:  # noqa: BLE001
                log(f"! {name}: {e}")
                continue
            installed += found
            log(f"{name}: " + (f"installed {', '.join(found)}" if found else "no add-on folders were found inside"))
        elif name.lower() == "cookies.txt":
            home_dir.mkdir(parents=True, exist_ok=True)
            (home_dir / "cookies.txt").write_bytes(data)
            log("cookies.txt saved: the Downloader and Today will use that YouTube login.")
        else:
            log(f"! {name}: only .zip add-ons and cookies.txt are used here.")
    if installed:
        log("Now run step 3 (open the app). The new tab shows up in the app's top bar.")
    return installed


def serve_app(open_with: str = "Cloudflare link (recommended)", *, port: int = 8765, whisper: str = "small",
              groq_key: str = "", home: str | None = None, block: bool = True,
              cloudflared: str | None = None, tabs: bool = True, save_in_drive: bool = False,
              keep_originals: bool = False, log=print):
    """Run the FreeOpusClip app in this notebook and give you a link and a password for it.

    The app does its work on this machine (so it uses Colab's graphics card) while you use it in a normal
    browser tab. With block=True (the notebook default) this keeps running until you press stop.
    Returns an object with .url, .password and .stop() when block=False.
    """
    from .gui import server, store

    os.environ["FREEOPUSCLIP_DEFAULT_RES"] = "720"            # encoding runs on a small CPU: 720p is much quicker
    os.environ["FREEOPUSCLIP_DEFAULT_WHISPER"] = whisper
    key = groq_key.strip() or colab_secret("GROQ_API_KEY")
    if key:
        os.environ["GROQ_API_KEY"] = key
        log("Using your Groq key" + ("" if groq_key.strip() else " (saved in Colab Secrets)") + ".")

    password = "".join(secrets.choice(PASSWORD_CHARS) for _ in range(8))
    home = home or "/content/freeopusclip_data"
    sync = None
    if save_in_drive:
        try:
            drive_dir = mount_drive() / "FreeOpusClip"
            sync = DriveSync(Path(home), drive_dir, keep_originals=keep_originals, log=log)
            n = sync.restore()
            log(f"Google Drive connected. Brought back {n} saved files. Your work is copied to Drive in the 'FreeOpusClip' folder "
                f"(now {folder_mb(drive_dir):.0f} MB).")
        except Exception as e:  # noqa: BLE001  (no Drive access is not a reason to stop: carry on without it)
            sync = None
            log(f"! Couldn't connect Google Drive ({e}). Carrying on without it: your work will NOT be kept after this session.")
    # tabs: the Downloader and any add-on tabs you installed. Safe: the app is behind the password, on your own session.
    app = server.App(store.Store(home), password=password, public=True, tools=tabs)
    httpd = None
    for candidate in range(port, port + 20):
        try:
            httpd = server.make_server(app, host="127.0.0.1", port=candidate)
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit("Couldn't start the app: no free port. Run Runtime > Restart session, then try again.")
    port = httpd.server_address[1]
    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
    worker.start()
    if sync:
        sync.start()

    url, tunnel = None, None
    mode = open_with.lower()
    try:
        if mode.startswith("cloudflare"):
            try:
                url, tunnel = start_cloudflare_tunnel(port, cloudflared)
            except Exception as e:  # noqa: BLE001
                log(f"The Cloudflare link didn't work ({e}). Trying Colab's own link instead.")
                mode = "colab"
        if url is None and mode.startswith("colab"):
            from google.colab.output import eval_js
            url = eval_js(f"google.colab.kernel.proxyPort({port})")
    except BaseException:
        httpd.shutdown()
        httpd.server_close()
        if tunnel:
            tunnel.terminate()
        raise

    def stop():
        if sync:
            sync.stop()
            log(f"Saved to Google Drive ({folder_mb(sync.drive):.0f} MB used in the 'FreeOpusClip' folder).")
        httpd.shutdown()
        httpd.server_close()
        if tunnel:
            tunnel.terminate()

    if tunnel:  # Cloudflare's free links reject request bodies over ~100 MB: say so clearly instead
        app.max_upload = 95 * 1024 * 1024
    handle = SimpleNamespace(url=url or f"http://127.0.0.1:{port}/", password=password, stop=stop, port=port,
                             app=app)
    _show_link(handle.url, password)
    if not block:
        return handle
    try:
        while worker.is_alive():
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        stop()


# ---------------------------------------------------------------------------- keeping your work in Google Drive

DRIVE_DIRS = ("projects", "brand", "extras", "plans")                      # small things plus the finished clips
DRIVE_FILES = ("settings.json", "cookies.txt", "plan.json")
SKIP_NAMES = {".work", "__pycache__"}                                       # scratch space: never worth keeping


def _newer(src: Path, dst: Path) -> bool:
    return not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime + 2


def sync_tree(src: Path, dst: Path, delete: bool = False) -> int:
    """Copy what is new or changed from src to dst (never the scratch folders). With delete, remove from dst what is
    gone from src. Returns how many files were copied."""
    copied = 0
    if not src.is_dir():
        return 0
    dst.mkdir(parents=True, exist_ok=True)
    seen = set()
    for item in src.iterdir():
        if item.name in SKIP_NAMES or item.name.endswith((".tmp", ".part")):
            continue
        seen.add(item.name)
        target = dst / item.name
        if item.is_dir():
            copied += sync_tree(item, target, delete)
        elif item.is_file() and _newer(item, target):
            shutil.copy2(item, target)
            copied += 1
    if delete and dst.is_dir():
        for old in dst.iterdir():
            if old.name not in seen and old.name not in SKIP_NAMES:
                shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
    return copied


def folder_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file()) / 1e6 if Path(path).is_dir() else 0.0


class DriveSync:
    """Keeps this session's work in a folder in your Google Drive, so it is still there next time.

    The app works on Colab's own fast disk; every so often the changes are copied to Drive (and once more when you
    stop). The big original videos are NOT copied unless you ask, which keeps the Drive space used small."""

    def __init__(self, local: Path, drive: Path, keep_originals: bool = False, log=print):
        self.local, self.drive, self.log = Path(local), Path(drive), log
        self.dirs = DRIVE_DIRS + (("uploads", "downloads") if keep_originals else ())
        self.restored = False
        self._stop = threading.Event()
        self._thread = None

    def restore(self) -> int:
        """Bring back what was saved last time."""
        n = 0
        for d in self.dirs:
            n += sync_tree(self.drive / d, self.local / d)
        for f in DRIVE_FILES:
            src, dst = self.drive / f, self.local / f
            if src.is_file() and _newer(src, dst):
                shutil.copy2(src, dst)
                n += 1
        self.restored = True
        return n

    def push(self) -> int:
        """Copy what changed to Drive. Projects you deleted are removed from Drive too (only after a restore)."""
        if not self.restored:
            return 0
        n = 0
        for d in self.dirs:
            n += sync_tree(self.local / d, self.drive / d, delete=(d == "projects"))
        for f in DRIVE_FILES:
            src, dst = self.local / f, self.drive / f
            if src.is_file() and _newer(src, dst):
                shutil.copy2(src, dst)
                n += 1
        return n

    def start(self, every: float = 45.0) -> None:
        def loop():
            while not self._stop.wait(every):
                try:
                    self.push()
                except OSError as e:
                    self.log(f"(couldn't copy to Google Drive just now: {e})")
        self._thread = threading.Thread(target=loop, daemon=True, name="drive-sync")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.push()
        except OSError as e:
            self.log(f"! The last copy to Google Drive failed: {e}")


def mount_drive(path: str = "/content/drive") -> Path:
    """Connect your Google Drive (Google asks you to allow it). Returns the My Drive folder."""
    from google.colab import drive
    drive.mount(path)
    return Path(path) / "MyDrive"
