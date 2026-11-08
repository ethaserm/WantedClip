"""The Downloader: save videos (or just the sound) from a link to your computer, without making clips.

Uses yt-dlp, the standard open-source downloader. Same limits as everywhere in the app: it can't fetch
private, members-only or (without a login) age-restricted videos.
"""
from __future__ import annotations

import json
import queue
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from .ytauth import auth_options, download_message

QUALITIES = {
    "best": "bv*[height<=1080]+ba/b[height<=1080]/b",
    "720": "bv*[height<=720]+ba/b[height<=720]/b",
    "480": "bv*[height<=480]+ba/b[height<=480]/b",
    "audio": "bestaudio/best",
}
MAX_LINKS = 10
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
    def add(self, urls: list[str], quality: str) -> list[dict]:
        quality = quality if quality in QUALITIES else "best"
        clean = []
        for u in urls[:MAX_LINKS]:
            u = str(u).strip()
            if re.match(r"https?://\S+$", u) and u not in clean:
                clean.append(u)
        added = []
        with self.lock:
            for u in clean:
                it = {"id": uuid.uuid4().hex[:10], "url": u, "quality": quality, "status": "queued", "progress": 0.0,
                      "message": "Waiting...", "error": "", "title": u, "file": "", "size": 0, "created": time.time()}
                self._items.append(it)
                added.append(dict(it))
            if len(self._items) > MAX_ITEMS:                       # keep the list from growing for ever
                done = [i for i in self._items if i["status"] not in ("queued", "downloading")]
                for old in done[:len(self._items) - MAX_ITEMS]:
                    self._items.remove(old)
            self._save()
        for it in added:
            self._stop[it["id"]] = threading.Event()
            self.q.put(it["id"])
        return added

    def cancel(self, did: str) -> None:
        ev = self._stop.get(did)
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
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(it["url"], download=True)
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
