"""The Downloader: save videos (or just the sound) from a link to your computer, without making clips.

Uses yt-dlp, the standard open-source downloader. Same limits as everywhere in the app: it can't fetch
private, members-only or (without a login) age-restricted videos.
"""
from __future__ import annotations

import json
import queue
import subprocess
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from .ytauth import ONE_PIECE, auth_options, download_message, is_forbidden, is_join_error, retry_other_clients

QUALITIES = {
    "best": "bv*[height<=1080]+ba/b[height<=1080]/b",
    "720": "bv*[height<=720]+ba/b[height<=720]/b",
    "480": "bv*[height<=480]+ba/b[height<=480]/b",
    "audio": "bestaudio/best",
}
MAX_LINKS = 10
MAX_RECORD_MINUTES = 240
MAX_ITEMS = 100


class _Stop(Exception):
    pass


class Fetcher:
    def __init__(self, store):
        self.store = store
        self.dir = store.root / "downloads"
        self.path = store.root / "downloads.json"
        self.lock = threading.RLock()
        self.q: queue.Queue = queue.Queue()
        self._stop: dict[str, threading.Event] = {}
        self._finish: dict[str, threading.Event] = {}      # 'stop recording but keep what you have'
        self._items: list[dict] = self._load()
        for it in self._items:                       # anything that was running when the app closed is not any more
            if it["status"] in ("queued", "downloading"):
                it.update(status="error", error="This was interrupted when the app closed. Add the link again.")
        self._save()
        threading.Thread(target=self._loop, daemon=True, name="downloader").start()

    # ------------------------------------------------------------------ storage
    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self) -> None:
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._items, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def _update(self, did: str, **fields) -> None:
        with self.lock:
            for it in self._items:
                if it["id"] == did:
                    it.update(fields)
            self._save()

    def get(self, did: str) -> dict | None:
        with self.lock:
            return next((dict(it) for it in self._items if it["id"] == did), None)

    def items(self) -> list[dict]:
        with self.lock:
            return [dict(it) for it in reversed(self._items)]       # newest first

    # ------------------------------------------------------------------ actions
    def add(self, urls: list[str], quality: str, minutes: int = 30) -> list[dict]:
        quality = quality if quality in QUALITIES else "best"
        minutes = int(max(0, min(MAX_RECORD_MINUTES, minutes))) if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) else 30
        clean = []
        for u in urls[:MAX_LINKS]:
            u = str(u).strip()
            if re.match(r"https?://\S+$", u) and u not in clean:
                clean.append(u)
        added = []
        with self.lock:
            for u in clean:
                it = {"id": uuid.uuid4().hex[:10], "url": u, "quality": quality, "status": "queued", "progress": 0.0,
                      "message": "Waiting...", "error": "", "title": u, "file": "", "size": 0, "created": time.time(),
                      "minutes": minutes, "live": False}
                self._items.append(it)
                added.append(dict(it))
            if len(self._items) > MAX_ITEMS:                       # keep the list from growing for ever
                done = [i for i in self._items if i["status"] not in ("queued", "downloading")]
                for old in done[:len(self._items) - MAX_ITEMS]:
                    self._items.remove(old)
            self._save()
        for it in added:
            self._stop[it["id"]] = threading.Event()
            self._finish[it["id"]] = threading.Event()
            self.q.put(it["id"])
        return added

    def cancel(self, did: str) -> None:
        ev = self._stop.get(did)
        if ev is not None:
            ev.set()

    def finish(self, did: str) -> None:
        """Stop a live recording and keep everything recorded so far."""
        ev = self._finish.get(did)
        if ev is not None:
            ev.set()

    def remove(self, did: str, delete_file: bool = False) -> bool:
        it = self.get(did)
        if it is None:
            return False
        self.cancel(did)
        with self.lock:
            self._items = [i for i in self._items if i["id"] != did]
            self._save()
        if delete_file:
            shutil.rmtree(self.dir / did, ignore_errors=True)
        return True

    def file_path(self, did: str) -> Path | None:
        it = self.get(did)
        if not it or it["status"] != "done" or not it["file"]:
            return None
        f = self.dir / did / it["file"]
        return f if f.is_file() else None

    # ------------------------------------------------------------------ worker
    def _loop(self) -> None:
        while True:
            did = self.q.get()
            ev = self._stop.get(did)
            it = self.get(did)
            if it is None or ev is None or ev.is_set() or it["status"] != "queued":
                if it is not None and it["status"] == "queued":
                    self._update(did, status="cancelled", message="Cancelled.")
                continue
            try:
                self._run(it, ev)
            except _Stop:
                self._update(did, status="cancelled", message="Cancelled.")
                shutil.rmtree(self.dir / did, ignore_errors=True)
            except (Exception, SystemExit) as e:  # noqa: BLE001  (SystemExit carries our plain-words messages)
                self._update(did, status="error", error=str(e.code) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}")
            finally:
                self._stop.pop(did, None)
                self._finish.pop(did, None)

    def _run(self, it: dict, ev: threading.Event) -> None:
        did = it["id"]
        try:
            import yt_dlp
        except ImportError:
            raise SystemExit("Downloading from a link needs yt-dlp. Run:  pip install yt-dlp")
        folder = self.dir / did
        folder.mkdir(parents=True, exist_ok=True)
        self._update(did, status="downloading", message="Starting...")
        last = [0.0]

        def hook(d):
            if ev.is_set():
                raise _Stop()
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                frac = min(1.0, (d.get("downloaded_bytes") or 0) / total) if total else 0.0
                if time.time() - last[0] > 0.5:                        # don't write the file on every packet
                    last[0] = time.time()
                    self._update(did, progress=round(frac, 3), message=f"Downloading ({int(frac * 100)}%)")
            elif d.get("status") == "finished":
                self._update(did, progress=1.0, message="Finishing up...")

        opts = {"format": QUALITIES[it["quality"]], "outtmpl": str(folder / "%(title).80s [%(id)s].%(ext)s"),
                "noplaylist": True, "restrictfilenames": True, "progress_hooks": [hook], "quiet": True,
                "noprogress": True}
        if it["quality"] == "audio":
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
        else:
            opts["merge_output_format"] = "mp4"
        extra, used = auth_options(self.store)
        opts.update(extra)
        try:
            with yt_dlp.YoutubeDL({**opts, "format": "best[height<=1080]/best"}) as probe_ydl:
                probe = probe_ydl.extract_info(it["url"], download=False) or {}
            if probe.get("is_live") or probe.get("live_status") == "is_live":
                self._update(did, live=True, title=probe.get("title") or it["url"])
                self._record(it, ev, probe, folder)
                return
            def whole(more=None):
                with yt_dlp.YoutubeDL({**opts, **(more or {})}) as ydl:
                    return ydl.extract_info(it["url"], download=True)

            def clear():
                for left in folder.glob("*"):                      # the half-finished pieces would be picked up as the video
                    left.unlink(missing_ok=True)
            try:
                info = whole()
            except yt_dlp.utils.DownloadError as e:
                if ev.is_set():
                    raise
                if is_forbidden(str(e)):                           # YouTube refused this kind of app: ask the way other apps do
                    info = retry_other_clients(it["url"], e, whole, say=lambda m: self._update(did, message=m), clean=clear, should_stop=ev.is_set)
                elif it["quality"] != "audio" and is_join_error(str(e)):
                    self._update(did, message="Joining picture and sound failed. Trying a one-piece download...")
                    clear()
                    info = whole({"format": ONE_PIECE})
                else:
                    raise
        except yt_dlp.utils.DownloadError as e:
            if ev.is_set():
                raise _Stop() from e
            raise SystemExit(download_message(str(e), used)) from e
        files = sorted((f for f in folder.glob("*") if f.is_file() and f.suffix != ".part"),
                       key=lambda f: f.stat().st_size, reverse=True)
        if not files:
            raise SystemExit("The download finished but no file was found.")
        self._update(did, status="done", progress=1.0, message="Done", title=(info or {}).get("title") or it["url"],
                     file=files[0].name, size=files[0].stat().st_size, error="")

    # ------------------------------------------------------------------ live streams
    def _record_inputs(self, info: dict) -> list[str]:
        """ffmpeg arguments that open the live stream (a hook so tests can use a local file)."""
        args: list[str] = []
        headers = info.get("http_headers") or {}
        if headers:
            args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
        return args + ["-i", info["url"]]

    def _record(self, it: dict, ev: threading.Event, info: dict, folder: Path) -> None:
        """Record a live stream until the chosen length, or until Stop. What is recorded can then be clipped."""
        did = it["id"]
        finish = self._finish.setdefault(did, threading.Event())
        total = int(it.get("minutes") or 0) * 60
        ts = folder / "live.ts"                       # a format that survives being stopped half way
        cmd = ["ffmpeg", "-y", "-v", "error", *self._record_inputs(info)]
        if total:
            cmd += ["-t", str(total)]
        cmd += ["-c", "copy", "-f", "mpegts", str(ts)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        started, asked = time.time(), 0.0
        try:
            while proc.poll() is None:
                if ev.is_set():
                    raise _Stop()
                if finish.is_set() and not asked:
                    asked = time.time()
                    try:
                        proc.stdin.write(b"q")           # ffmpeg's way of saying "wrap up what you have"
                        proc.stdin.flush()
                    except OSError:
                        pass
                if asked and time.time() - asked > 20:
                    proc.kill()
                elapsed = time.time() - started
                m, s = divmod(int(elapsed), 60)
                self._update(did, progress=round(min(0.99, elapsed / total), 3) if total else 0.0,
                             message=f"Recording the live stream... {m}:{s:02d}" + (f" of {total // 60}:00" if total else " (press Stop when you have enough)"))
                time.sleep(0.5)
        finally:
            if proc.poll() is None:
                proc.kill()
        err = (proc.stderr.read() or b"").decode("utf-8", "replace")[-300:] if proc.stderr else ""
        if not ts.exists() or ts.stat().st_size < 1000:
            raise SystemExit("Couldn't record that live stream. " + (err.strip() or "It may have ended, or be private."))
        self._update(did, message="Saving the recording...")
        title = re.sub(r"[^A-Za-z0-9]+", "_", info.get("title") or "live").strip("_")[:60] or "live"
        out = folder / f"{title}_live_{time.strftime('%Y-%m-%d_%H%M')}.mp4"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(ts), "-c", "copy", "-movflags", "+faststart", str(out)],
                           capture_output=True)
        if r.returncode != 0 or not out.exists():
            raise SystemExit("The recording was made but couldn't be saved as a video file.")
        ts.unlink(missing_ok=True)
        self._update(did, status="done", progress=1.0, message="Done", file=out.name, size=out.stat().st_size, error="")
