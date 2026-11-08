"""Background worker: runs one analyze/export job at a time so a laptop isn't overloaded."""
from __future__ import annotations

import json
import os
import queue
import shutil
import re
import threading
import time
import traceback
from pathlib import Path

from .. import pipeline
from ..highlights import Clip
from ..llm import LLMError
from .. import moments
from ..media import make_thumb, probe
from ..transcript_edit import merge_override
from ..pipeline import Cancelled
from ..presets import output_size
from .store import Store, render_signature

# where each engine stage sits on the project's 0-1 progress bar
RANGES = {"download": (0.0, 0.08), "transcribe": (0.08, 0.72), "highlights": (0.72, 0.99)}


def download_message(raw: str, browser: str = "") -> str:
    """A plain-words reason for a failed download (yt-dlp's own text is full of codes and colours)."""
    text = re.sub(r"\x1b\[[0-9;]*m|\[[0-9;]*m", "", raw).replace("ERROR:", "").strip()
    low = text.lower()
    if "confirm your age" in low or "age-restricted" in low or "sign in to confirm" in low:
        if browser == "cookies.txt":
            return ("This video is age-restricted. The app used your cookies.txt, but YouTube still said no. The usual "
                    "reasons: the file is out of date (YouTube retires exported logins within hours or days), or this "
                    "YouTube account isn't age-verified, so even Chrome can't play the video. Check that the video plays "
                    "in Chrome while signed in. Then export a new cookies.txt from a Private (Incognito) window where you "
                    "just signed in to YouTube, replace the old file, and try again. Or drag in a video file instead.")
        if browser:
            return (f"This video is age-restricted. The app tried your {browser} login but it didn't work. Close "
                    f"{browser} completely and try again, or pick another browser in Settings, or download the video "
                    "yourself and drag the file into the app.")
        return ("This video is age-restricted, so YouTube wants you signed in. Open Settings and choose the browser "
                "where you are signed in to YouTube (\"YouTube login\"), then press Try again. Or download the video "
                "yourself and drag the file into the app.")
    if "cookie database" in low or "cookies" in low and "copy" in low or "dpapi" in low or "decrypt" in low:
        return ("The app couldn't read your browser's saved login (Chrome and Edge lock it while they are open, and "
                "newer versions encrypt it). Easiest fix: sign in to YouTube in Firefox and choose Firefox in Settings. "
                "Or export a cookies.txt file with a cookies-export browser extension and save it as cookies.txt in "
                "your FreeOpusClip folder; the app uses it automatically.")
    if "private video" in low or "members-only" in low or "join this channel" in low:
        return "This video is private or members-only, so it can't be downloaded."
    if "not available" in low or "unavailable" in low:
        return "YouTube says this video isn't available (removed, or blocked in your country)."
    return "The download failed: " + text[:300]


def friendly(e: BaseException) -> str:
    if isinstance(e, SystemExit):
        return str(e.code)
    if isinstance(e, ModuleNotFoundError):
        return f"A required package is missing ({e.name}). Close this window and run Start FreeOpusClip again."
    return f"{type(e).__name__}: {e}"


class Manager:
    def __init__(self, store: Store):
        self.store = store
        self.q: queue.Queue = queue.Queue()
        self._events: dict[str, threading.Event] = {}
        self._pending_cancel: set[str] = set()
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self._detector = None
        self._detector_kind: str | None = None
        self._recover()
        threading.Thread(target=self._loop, daemon=True, name="jobs").start()

    # ------------------------------------------------------------------ public
    def submit_analyze(self, pid: str) -> None:
        self.store.update(pid, lambda p: p.update(
            status="queued", stage="queued", progress=0.0, message="Waiting to start...", error=""))
        self.q.put(("analyze", pid, None))

    def submit_more(self, pid: str, find: str, n: int) -> None:
        """Look for more clips in a project that already has some (the transcript is reused)."""
        self.store.update(pid, lambda p: p.update(
            status="queued", stage="highlights", progress=0.0, message="Waiting to start...", error=""))
        self.q.put(("more", pid, {"find": find, "n": n}))

    def submit_render(self, pid: str, indexes: list[int]) -> None:
        def mark(p):
            for i in indexes:
                p["clips"][i].update(render="queued", pct=0, error="")
            p.update(status="rendering", stage="render", progress=0.0, message="Waiting to export...", error="")
        self.store.update(pid, mark)
        self.q.put(("render", pid, list(indexes)))

    def cancel(self, pid: str) -> None:
        with self._lock:
            ev = self._events.get(pid)
            if ev is not None:
                ev.set()
            else:
                self._pending_cancel.add(pid)

    def busy(self, pid: str) -> bool:
        with self._lock:
            return pid in self._events

    # ------------------------------------------------------------------ internals
    def _recover(self) -> None:
        """Jobs can't survive a restart: tidy anything that was in flight."""
        for p in self.store.all():
            if p["status"] not in ("queued", "analyzing", "rendering"):
                continue

            def fix(q):
                for c in q.get("clips", []):
                    if c.get("render") in ("queued", "rendering"):
                        c.update(render="none", pct=0)
                if q.get("clips"):
                    q.update(status="ready", stage="done", progress=1.0)
                else:
                    q.update(status="error", error="This was interrupted when the app closed. Click Try again.")
            self.store.update(p["id"], fix)

    def _loop(self) -> None:
        while True:
            kind, pid, arg = self.q.get()
            ev = threading.Event()
            with self._lock:
                self._events[pid] = ev
                if pid in self._pending_cancel:
                    self._pending_cancel.discard(pid)
                    ev.set()
            try:
                if ev.is_set():
                    raise Cancelled()
                if kind == "analyze":
                    self._analyze(pid, ev)
                elif kind == "more":
                    self._more(pid, arg, ev)
                else:
                    self._render(pid, arg, ev)
            except Cancelled:
                self._on_cancel(pid)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                self._log(pid, traceback.format_exc())
                self._on_error(pid, friendly(e))
            finally:
                with self._lock:
                    self._events.pop(pid, None)

    def _log(self, pid: str, text: str) -> None:
        try:
            with open(self.store.dir(pid) / "log.txt", "a", encoding="utf-8") as fh:
                fh.write(f"[{time.strftime('%H:%M:%S')}] {text.rstrip()}\n")
        except OSError:
            pass

    def _set(self, pid: str, force: bool = False, **fields) -> None:
        now = time.time()
        if not force and now - self._last.get(pid, 0) < 0.4:
            return
        self._last[pid] = now
        self.store.update(pid, lambda p: p.update(fields))

    def _on_cancel(self, pid: str) -> None:
        def fix(p):
            for c in p.get("clips", []):
                if c.get("render") in ("queued", "rendering"):
                    c.update(render="none", pct=0)
            if p.get("clips"):
                p.update(status="ready", stage="done", progress=1.0, message="", error="")
            else:
                p.update(status="cancelled", message="Cancelled.", error="")
        self.store.update(pid, fix)

    def _on_error(self, pid: str, msg: str) -> None:
        def fix(p):
            for c in p.get("clips", []):
                if c.get("render") in ("queued", "rendering"):
                    c.update(render="error", error=msg, pct=0)
            p.update(status="error" if not p.get("clips") else "ready", error=msg, message="")
        self.store.update(pid, fix)

    def preview_detector(self, reframe: str):
        """A face detector reserved for preview images (with its own lock). None if unavailable."""
        if reframe not in ("auto", "face"):
            return None
        if getattr(self, "_preview_det", None) is None and not getattr(self, "_preview_failed", False):
            self._preview_det = pipeline.get_detector(reframe, lambda *_: None)
            self._preview_failed = self._preview_det is None
            self.preview_lock = threading.Lock()
        return self._preview_det

    def _get_detector(self, reframe: str, log):
        if reframe not in ("auto", "face"):
            return None
        if self._detector is None and self._detector_kind != "failed":
            self._detector = pipeline.get_detector(reframe, log)
            if self._detector is None:
                self._detector_kind = "failed"
        return self._detector

    # ------------------------------------------------------------------ jobs
    def _download(self, pid: str, url: str, ev: threading.Event, log):
        try:
            import yt_dlp
        except ImportError:
            raise SystemExit("Downloading from a link needs yt-dlp. Run:  pip install yt-dlp")
        dest = self.store.dir(pid) / "source"
        dest.mkdir(exist_ok=True)

        def hook(d):
            if ev.is_set():
                raise Cancelled()
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                frac = (d.get("downloaded_bytes") or 0) / total if total else 0
                lo, hi = RANGES["download"]
                self._set(pid, stage="download", progress=lo + (hi - lo) * frac,
                          message=f"Downloading the video ({int(frac * 100)}%)")

        opts = {"format": "bv*[height<=1080]+ba/b[height<=1080]/b", "merge_output_format": "mp4",
                "outtmpl": str(dest / "%(title).80s [%(id)s].%(ext)s"), "noplaylist": True,
                "restrictfilenames": True, "progress_hooks": [hook], "quiet": True, "noprogress": True}
        browser = self.store.settings().get("cookies_browser") or ""
        cookie_file = self.store.root / "cookies.txt"
        used = "cookies.txt" if cookie_file.is_file() else browser
        log(f"Download login: {used or 'none'} (looked for {cookie_file})")
        if cookie_file.is_file():       # an exported cookies.txt is the most reliable way to be "signed in"
            opts["cookiefile"] = str(cookie_file)
        elif browser:                   # otherwise borrow a browser's YouTube login
            opts["cookiesfrombrowser"] = (browser,)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
        except yt_dlp.utils.DownloadError as e:
            raise SystemExit(download_message(str(e), used)) from e
        if not path.exists():
            files = sorted(dest.glob("*"), key=lambda f: f.stat().st_size, reverse=True)
            if not files:
                raise SystemExit("The download finished but no video file was found.")
            path = files[0]
        return str(path), info.get("title") or ""

    def _provider(self, s: dict) -> tuple[str, str | None]:
        """Which AI picks clips, from a project's settings: (provider name, key)."""
        provider, key = "ollama", None
        if s.get("llm") == "none":
            provider = "none"
        elif s.get("llm") == "groq":
            provider, key = "groq", self.store.settings().get("groq_key") or None
            if not key:
                raise SystemExit("Add your Groq key in Settings (top right) first, or pick another highlight finder.")
        return provider, key

    def _more(self, pid: str, arg: dict, ev: threading.Event) -> None:
        def log(text: str) -> None:
            self._log(pid, text)

        p = self.store.get(pid)
        s, out = p["settings"], self.store.dir(pid)
        self._set(pid, True, status="analyzing", stage="highlights", progress=0.0,
                  message="Looking for more clips...", error="")
        words = json.loads((out / "transcript.json").read_text(encoding="utf-8"))["words"]
        provider, key = self._provider(s)
        llm = None
        try:
            llm = pipeline.make_llm(provider, None, None, key)
            if llm is not None:
                llm.ensure_ready()
        except LLMError as e:
            log(f"! AI unavailable: {e}. Using the built-in scorer.")
            llm = None

        def progress(frac: float) -> None:
            if ev.is_set():
                raise Cancelled()
            self._set(pid, progress=0.05 + 0.9 * frac, message="Asking the AI about more moments")

        found = moments.more_clips(words, [Clip.from_dict(c) for c in p["clips"]], p.get("duration") or 0,
                                   arg["n"], s["min_s"], s["max_s"], llm, arg["find"], log, progress)
        if ev.is_set():
            raise Cancelled()
        for c in found:
            make_thumb(p["source"], c.start + 1.0, out / "thumbs" / f"{int(c.start * 10)}.jpg")

        first_new = len(p["clips"])

        def add(q):
            uid = max((c.get("uid") or 0 for c in q["clips"]), default=0)
            for c in found:
                uid += 1
                q["clips"].append({**c.to_dict(), "render": "none", "pct": 0, "file": None, "layout": None,
                                   "error": "", "uid": uid})
            q.update(status="ready", stage="done", progress=1.0, message="", error="")
        self.store.update(pid, add)
        if found and s.get("auto_render"):
            self.submit_render(pid, list(range(first_new, first_new + len(found))))

    def _analyze(self, pid: str, ev: threading.Event) -> None:
        def log(text: str) -> None:
            self._log(pid, text)

        p = self.store.get(pid)
        s, out = p["settings"], self.store.dir(pid)
        self._set(pid, True, status="analyzing", stage="transcribe", progress=0.0,
                  message="Getting ready...", error="")

        src = p.get("source")
        if not (src and Path(src).is_file()):
            if not p.get("source_url"):
                raise SystemExit("The video file isn't there any more. It may have been moved or deleted.")
            self._set(pid, True, stage="download", message="Downloading the video...")
            src, title = self._download(pid, p["source_url"], ev, log)

            def got_video(q):
                q["source"] = src
                if title and q.get("title") in (None, "", "Video from link"):
                    q["title"] = title[:120]
            self.store.update(pid, got_video)
        if ev.is_set():
            raise Cancelled()

        info = probe(src)
        self.store.update(pid, lambda q: q.update(duration=info.duration, width=info.width, height=info.height))

        def progress(stage: str, frac: float, msg: str = "") -> None:
            if ev.is_set():
                raise Cancelled()
            lo, hi = RANGES.get(stage, (0.0, 1.0))
            self._set(pid, stage=stage, progress=lo + (hi - lo) * frac, message=msg, force=frac in (0.0, 1.0))

        provider, key = self._provider(s)

        _, _, clips = pipeline.analyze(
            src, str(out), n=s["n"], min_s=s["min_s"], max_s=s["max_s"], find=s.get("find", ""),
            whisper_model=s["whisper"], language=s.get("language") or None,
            device=os.environ.get("FREEOPUSCLIP_DEVICE", "auto"), llm_provider=provider,
            llm_api_key=key, log=log, progress=progress)

        dicts = [{**c.to_dict(), "render": "none", "pct": 0, "file": None, "layout": None, "error": "",
                  "uid": i + 1} for i, c in enumerate(clips)]
        for c in dicts:  # thumbnails are nice-to-have
            make_thumb(src, c["start"] + 1.0, out / "thumbs" / f"{int(c['start'] * 10)}.jpg")
        self._set(pid, True, status="ready", stage="done", progress=1.0, message="", clips=dicts)
        if s.get("auto_render"):
            self.submit_render(pid, list(range(len(dicts))))

    def _copy_to_folder(self, pid: str, idx: int, out: Path, log) -> None:
        """Also save the finished clip into the folder chosen in Settings (e.g. a OneDrive folder)."""
        folder = (self.store.settings().get("export_folder") or "").strip()
        p = self.store.get(pid) or {}
        if not folder or idx >= len(p.get("clips", [])):
            return
        c = p["clips"][idx]
        title = re.sub(r"[^A-Za-z0-9]+", "_", p.get("title") or "video").strip("_")[:40] or "video"
        name = f"{title}_{c['file']}"
        try:
            dest_dir = Path(folder)
            dest_dir.mkdir(parents=True, exist_ok=True)
            old = c.get("saved_to")
            if old and Path(old).name != name and Path(old).parent == dest_dir:
                Path(old).unlink(missing_ok=True)          # the copy we made earlier under another name
            shutil.copy2(out / c["file"], dest_dir / name)
            saved, err = str(dest_dir / name), ""
        except OSError as e:
            log(f"! couldn't copy the clip to {folder}: {e}")
            saved, err = "", f"Couldn't copy to {folder}: {e}"
        self.store.update(pid, lambda q: q["clips"][idx].update(saved_to=saved, copy_error=err))

    def _render(self, pid: str, indexes: list[int], ev: threading.Event) -> None:
        def log(text: str) -> None:
            self._log(pid, text)

        p = self.store.get(pid)
        out, exp, src = self.store.dir(pid), p["export"], p.get("source")
        if not (src and Path(src).is_file()):
            raise SystemExit("The video file isn't there any more. It may have been moved or deleted.")
        info = probe(src)
        words = json.loads((out / "transcript.json").read_text(encoding="utf-8"))["words"]
        def give_ids(q):  # projects made by older versions have no clip ids yet
            used = {c["uid"] for c in q["clips"] if c.get("uid")}
            nxt = max(used, default=0) + 1
            for c in q["clips"]:
                if not c.get("uid"):
                    c["uid"], nxt = nxt, nxt + 1
        p = self.store.update(pid, give_ids) or p
        clips = [Clip.from_dict(c) for c in p["clips"]]
        names = [f"clip_{c['uid']:02d}" for c in p["clips"]]
        if exp["reframe"] in ("auto", "face") and self._detector is None and self._detector_kind != "failed":
            self._set(pid, True, status="rendering", stage="render", progress=0.0,
                      message="Getting the face finder ready (first time only)...")
        detector = self._get_detector(exp["reframe"], log)
        brand = self.store.brand()
        music_path = None
        if exp.get("music") and brand.get("music"):
            candidate = self.store.brand_dir / brand["music"]["file"]
            music_path = str(candidate) if candidate.is_file() else None
        logo_path = None
        if (exp.get("brand") or {}).get("logo") and brand.get("logo"):
            candidate = self.store.brand_dir / brand["logo"]["file"]
            logo_path = str(candidate) if candidate.is_file() else None
        total = len(indexes)
        self._set(pid, True, status="rendering", stage="render", progress=0.0,
                  message=f"Exporting clip 1 of {total}")

        for k, idx in enumerate(indexes):
            if ev.is_set():
                raise Cancelled()
            self.store.update(pid, lambda q, idx=idx: q["clips"][idx].update(render="rendering", pct=0, error=""))

            def progress(stage, frac, msg="", k=k, idx=idx):
                if ev.is_set():
                    raise Cancelled()
                now = time.time()
                if now - self._last.get(pid, 0) < 0.4 and frac < 1.0:
                    return
                self._last[pid] = now
                overall = (k + frac) / total
                self.store.update(pid, lambda q: (
                    q.update(progress=overall, message=f"Exporting clip {k + 1} of {total}"),
                    q["clips"][idx].update(pct=frac)))

            try:
                now = (self.store.get(pid) or {}).get("clips", [])
                mine = now[idx] if idx < len(now) else {}
                spoken = words
                if mine.get("words_override") is not None:   # the user fixed this clip's caption text
                    a, b = mine.get("override_range") or (mine["start"], mine["end"])
                    spoken = merge_override(words, mine["words_override"], a, b)
                res = pipeline.render_clips(
                    src, info, spoken, clips, str(out), [idx], reframe=exp["reframe"],
                    size=output_size(exp.get("res", "1080"), exp.get("format", "vertical")),
                    caption_style=exp["caption_style"], hook=bool(exp["hook"]), detector=detector,
                    log=log, progress=progress, names=names, design=exp.get("design") or None,
                    tighten=exp.get("tighten", "off"), normalize=bool(exp.get("normalize")),
                    music=music_path, music_volume=int(exp.get("music_volume", 20)),
                    brand=exp.get("brand") or None, logo=logo_path,
                    zoom=exp.get("zoom", "off"))[0]
            except Cancelled:
                raise
            except (Exception, SystemExit) as e:  # noqa: BLE001 - one bad clip shouldn't stop the rest
                self._log(pid, traceback.format_exc())
                msg = friendly(e)
                self.store.update(pid, lambda q, idx=idx, msg=msg: q["clips"][idx].update(
                    render="error", error=msg, pct=0))
                continue

            def done(q, idx=idx, res=res):
                c = q["clips"][idx]
                old_file = c.get("file")
                c.update(render="done", pct=1.0, file=res["file"], layout=res["layout"], error="",
                         tightened=res.get("removed", 0),
                         rendered_with=render_signature(c, q["export"], brand))
                if old_file and old_file != res["file"]:
                    try:
                        (out / old_file).unlink()
                    except OSError:
                        pass
            self.store.update(pid, done)
            self._copy_to_folder(pid, idx, out, log)

        self._set(pid, True, status="ready", stage="done", progress=1.0, message="")
