"""Background worker: runs one analyze/export job at a time so a laptop isn't overloaded."""
from __future__ import annotations

import itertools
import json
import os
import queue
import shutil
import re
import sys
import threading
import time
import traceback
from pathlib import Path

from .. import pipeline
from ..transcribe import speech_hints
from ..highlights import Clip
from ..llm import LLMError, make_llm
from .. import campaigns, notes
from ..posttext import write_post_text_with_fallbacks, rule_based_post, write_post_text
from ..titles import clip_text, polish_text, video_label
from .. import moments
from .. import outro as outro_mod
from ..media import make_thumb, probe
from ..transcript_edit import merge_override
from ..pipeline import Cancelled
from ..presets import NEEDS_FACES, WHISPER, output_size
from .store import Store, clip_song, export_subfolder_name, render_signature, screen_title, song_file
from .ytauth import ONE_PIECE, auth_options, download_message, is_forbidden, is_join_error, retry_other_clients  # noqa: F401  (download_message is re-exported)

# where each engine stage sits on the project's 0-1 progress bar
RANGES = {"download": (0.0, 0.08), "transcribe": (0.08, 0.72), "highlights": (0.72, 0.99)}


def friendly(e: BaseException) -> str:
    if isinstance(e, SystemExit):
        return str(e.code)
    if isinstance(e, FileNotFoundError) and not getattr(e, "filename", None):      # a program that was not found (no file named)
        return ("A program the app needs (ffmpeg or ffprobe) was not found. Install ffmpeg so that both are there "
                "(Windows: run  winget install Gyan.FFmpeg ), then close and restart WantedClip.")
    if isinstance(e, ModuleNotFoundError):
        return f"A required package is missing ({e.name}). Close this window and run Start WantedClip again."
    return f"{type(e).__name__}: {e}"


class Manager:
    def __init__(self, store: Store):
        self.store = store
        self.q: queue.PriorityQueue = queue.PriorityQueue()        # what you start comes before the clips of watched streams that are waiting to be exported
        self._seq = itertools.count()
        self._events: dict[str, threading.Event] = {}
        self._pending_cancel: set[str] = set()
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self._detector = None
        self._detector_kind: str | None = None
        self.current: dict | None = None                           # what the worker is doing right now: {pid, kind, since}
        self._idle_since: float | None = None
        self._recover()
        self._thread = None
        self._start_worker()

    def _start_worker(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jobs")
        self._thread.start()

    def _ensure_worker(self) -> bool:
        """The worker that does the jobs one by one is started again if it ever stopped (nothing would be made again until the app was restarted). True if it had to be."""
        t = getattr(self, "_thread", False)
        if t is False or (t is not None and t.is_alive()):
            return False
        self._start_worker()
        return True

    def snapshot(self) -> dict:
        """For the Clips page: is the worker alive, what is it busy with and for how long, and where in the code it is right now (so a stuck job can be named).
        Clips that say they are waiting when nothing is running and nothing is queued are put back to "not exported" (a job that was lost)."""
        restarted = self._ensure_worker()
        t, cur, now = getattr(self, "_thread", None), self.current, time.time()
        out: dict = {"alive": bool(t and t.is_alive()), "restarted": restarted, "waiting": self.q.qsize(), "current": None, "healed": 0}
        if cur:
            self._idle_since = None
            title = (self.store.get(cur["pid"]) or {}).get("title", "")
            out["current"] = {"title": title, "kind": cur["kind"], "seconds": int(now - cur["since"])}
            frame = sys._current_frames().get(t.ident) if t is not None else None
            if frame is not None:
                out["where"] = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_stack(frame)[-5:]]
        elif not out["waiting"]:
            self._idle_since = self._idle_since or now
            if now - self._idle_since > 8:                          # idle for a while, yet clips still say they wait: that work was lost
                def fix(q):
                    n = 0
                    for c in q.get("clips", []):
                        if c.get("render") in ("queued", "rendering"):
                            c.update(render="none", pct=0)
                            n += 1
                    if n and q.get("status") in ("queued", "rendering"):
                        q.update(status="ready", stage="done", progress=1.0, message="")
                    return n
                for q in self.store.all():
                    if any(c.get("render") in ("queued", "rendering") for c in q.get("clips", [])):
                        got = [0]
                        self.store.update(q["id"], lambda x, got=got: got.__setitem__(0, fix(x)))
                        out["healed"] += got[0]
        else:
            self._idle_since = None
        return out

    # ------------------------------------------------------------------ public
    def _put(self, background: bool, item: tuple) -> None:
        self.q.put((1 if background else 0, next(self._seq), *item))
        self._ensure_worker()

    def _wait_text(self, what: str, background: bool = False) -> str:
        """"Waiting to start..." with how many jobs are in front, so a project that waits behind a stream's clips does not look stuck."""
        with self._lock:
            running = len(self._events)
        ahead = running + (self.q.qsize() if background else sum(1 for e in list(self.q.queue) if e[0] == 0))
        if not ahead:
            return f"Waiting to {what}..."
        return f"Waiting to {what}: {ahead} other job{'s' if ahead != 1 else ''} first (a watched stream's clips may be exporting)..."

    def submit_analyze(self, pid: str) -> None:
        text = self._wait_text("start")
        self.store.update(pid, lambda p: p.update(
            status="queued", stage="queued", progress=0.0, message=text, error=""))
        self._put(False, ("analyze", pid, None))

    def submit_more(self, pid: str, find: str, n: int) -> None:
        """Look for more clips in a project that already has some (the transcript is reused)."""
        text = self._wait_text("start")
        self.store.update(pid, lambda p: p.update(
            status="queued", stage="highlights", progress=0.0, message=text, error=""))
        self._put(False, ("more", pid, {"find": find, "n": n}))

    def submit_render(self, pid: str, indexes: list[int], background: bool = False) -> None:
        """background=True: the clips of a watched stream (they wait behind anything you started yourself)."""
        text = self._wait_text("export", background)
        def mark(p):
            for i in indexes:
                p["clips"][i].update(render="queued", pct=0, error="")
            p.update(status="rendering", stage="render", progress=0.0, message=text, error="")
        self.store.update(pid, mark)
        self._put(background, ("render", pid, list(indexes)))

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
    MAX_RESUMES = 2                      # a project that was in the middle of something when the app closed carries on by itself this many times an hour

    def _may_resume(self, p: dict) -> bool:
        now = time.time()
        return len([t for t in (p.get("resumed") or []) if isinstance(t, (int, float)) and now - t < 3600]) < self.MAX_RESUMES

    def _recover(self) -> None:
        """A job cannot survive the app closing (an update, a restart, a crash), but the project can carry on: what was in flight is started again by itself
        (at most twice an hour, so something that crashes the app cannot loop); anything else is tidied up."""
        for p in self.store.all():
            if p["status"] not in ("queued", "analyzing", "rendering"):
                continue
            pid, clips = p["id"], p.get("clips") or []
            source = p.get("source")
            can_analyze = not clips and p["status"] in ("queued", "analyzing") and (p.get("source_url") or (source and Path(source).is_file()))
            todo = [i for i, c in enumerate(clips) if c.get("render") in ("queued", "rendering")]
            if not p.get("stream") and self._may_resume(p) and (can_analyze or (clips and todo and source and Path(source).is_file())):
                stamp = [t for t in (p.get("resumed") or []) if isinstance(t, (int, float)) and time.time() - t < 3600] + [time.time()]
                self.store.update(pid, lambda q, stamp=stamp: q.update(resumed=stamp))
                if can_analyze:
                    self.submit_analyze(pid)
                else:
                    self.submit_render(pid, todo)
                self.store.update(pid, lambda q: q.update(message="The app was restarted, so this carries on by itself..."))
                continue

            def fix(q):
                for c in q.get("clips", []):
                    if c.get("render") in ("queued", "rendering"):
                        c.update(render="none", pct=0)
                if q.get("clips"):
                    q.update(status="ready", stage="done", progress=1.0)
                else:
                    q.update(status="error", error="This was interrupted when the app closed. Click Try again.")
            self.store.update(pid, fix)

    def _loop(self) -> None:
        while True:
            prio, _n, kind, pid, arg = self.q.get()
            ev = threading.Event()
            with self._lock:
                self._events[pid] = ev
                self.current = {"pid": pid, "kind": kind, "since": time.time()}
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
                    self._render(pid, arg, ev, background=prio == 1)
            except Cancelled:
                self._safely(self._on_cancel, pid)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                self._log(pid, traceback.format_exc())
                self._safely(self._on_error, pid, friendly(e))
            finally:
                with self._lock:
                    self._events.pop(pid, None)
                    self.current = None

    def _safely(self, fn, *args) -> None:
        """Tidying up after a job must never stop the worker."""
        try:
            fn(*args)
        except Exception:  # noqa: BLE001
            self._log(args[0], traceback.format_exc())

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
        if reframe not in NEEDS_FACES:
            return None
        if getattr(self, "_preview_det", None) is None and not getattr(self, "_preview_failed", False):
            self._preview_det = pipeline.get_detector(reframe, lambda *_: None)
            self._preview_failed = self._preview_det is None
            self.preview_lock = threading.Lock()
        return self._preview_det

    def _get_detector(self, reframe: str, log):
        if reframe not in NEEDS_FACES:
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
        extra, used = auth_options(self.store)
        opts.update(extra)
        log(f"Download login: {used or 'none'}")
        try:
            def whole(more=None):
                with yt_dlp.YoutubeDL({**opts, **(more or {})}) as ydl:
                    got = ydl.extract_info(url, download=True)
                    return got, Path(ydl.prepare_filename(got)).with_suffix(".mp4")

            def clear():
                for left in dest.glob("*"):
                    left.unlink(missing_ok=True)
            try:
                info, path = whole()
            except yt_dlp.utils.DownloadError as e:
                if is_forbidden(str(e)):                           # YouTube refused this kind of app: ask the way other apps do
                    info, path = retry_other_clients(url, e, whole, say=lambda m: log(m), clean=clear, should_stop=ev.is_set)
                elif is_join_error(str(e)):
                    # joining the picture and sound failed: try again with a single ready-made file (nothing to join)
                    log("Joining picture and sound failed; trying a one-piece download instead.")
                    clear()
                    info, path = whole({"format": ONE_PIECE})
                else:
                    raise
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

        finder = None
        if p.get("source") and pipeline.resolve_pick(s.get("pick", "auto"), words, p.get("duration") or 0):
            from ..action import find_action_clips      # a video with little talking: look for more exciting moments
            finder = lambda want: find_action_clips(p["source"], p.get("duration") or 0, want, s["min_s"], s["max_s"], words, log=log)  # noqa: E731
        loud = None
        if p.get("source") and Path(p["source"]).is_file():
            from ..action import safe_loudness
            loud = safe_loudness(p["source"], p.get("duration") or 0)
        found = moments.more_clips(words, [Clip.from_dict(c) for c in p["clips"]], p.get("duration") or 0,
                                   arg["n"], s["min_s"], s["max_s"], llm, arg["find"], log, progress, finder=finder, loud=loud)
        if ev.is_set():
            raise Cancelled()
        self._ai_titles(pid, found, s, log)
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

    def _ai_titles(self, pid: str, clips: list, s: dict, log) -> None:
        """When the simple picker named the clips (after a line of speech, like "You see her"), have the AI write proper
        titles and hooks instead, if a Groq key is saved. Never stops a job: the old titles stay if anything goes wrong."""
        todo = [i for i, c in enumerate(clips) if c.scorer in ("heuristic", "action")]
        key = self.store.settings().get("groq_key")
        if not todo or not key or s.get("llm") == "none":
            return
        try:
            p = self.store.get(pid) or {}
            words = json.loads((self.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError) as e:
            log(f"  (no transcript to write titles from: {e})")
            return
        last = None
        for model in (None, "openai/gpt-oss-20b", "qwen/qwen3-32b"):      # free-tier model names change: try a few
            try:
                done = polish_text(clips, words, make_llm("groq", model=model, api_key=key), only=todo, log=log, context=p.get("title", ""))
                log(f"The AI wrote titles for {done} clip(s).")
                return
            except Exception as e:  # noqa: BLE001
                last = e
        log(f"  (the AI couldn't write titles, so the simple ones stay: {last})")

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
            whisper_model=s["whisper"], language=s.get("language") or None, translate=bool(s.get("translate")),
            device=os.environ.get("WANTEDCLIP_DEVICE", "auto"), llm_provider=provider,
            llm_api_key=key, pick=s.get("pick", "auto"), vocabulary=s.get("vocabulary", ""), log=log, progress=progress)
        self._ai_titles(pid, clips, s, log)

        dicts = [{**c.to_dict(), "render": "none", "pct": 0, "file": None, "layout": None, "error": "",
                  "uid": i + 1} for i, c in enumerate(clips)]
        for c in dicts:  # thumbnails are nice-to-have
            make_thumb(src, c["start"] + 1.0, out / "thumbs" / f"{int(c['start'] * 10)}.jpg")
        self._set(pid, True, status="ready", stage="done", progress=1.0, message="", clips=dicts)
        if s.get("auto_render"):
            self.submit_render(pid, list(range(len(dicts))))

    @staticmethod
    def _copy_name(project_title: str, file: str) -> str:
        title = re.sub(r"[^A-Za-z0-9]+", "_", project_title or "video").strip("_")[:40] or "video"
        return f"{title}_{file}"

    def sync_names(self, pid: str) -> None:
        """After a clip or the video is renamed: rename the exported files (and their copies in your folder)
        to match. No re-export is needed. Clips that are still being exported are left for later."""
        p = self.store.get(pid)
        if not p:
            return
        out = self.store.dir(pid)
        changes: dict[int, tuple[str, str]] = {}
        for i, c in enumerate(p["clips"]):
            if c.get("render") != "done" or not c.get("file"):
                continue
            file = c["file"]
            want = f"clip_{c['uid']:02d}_{pipeline._slug(c.get('title') or '')}.mp4"
            if want != file and (out / file).is_file() and not (out / want).exists():
                try:
                    (out / file).rename(out / want)
                    file = want
                except OSError:
                    pass
            saved = c.get("saved_to") or ""
            if saved and Path(saved).is_file():
                target = Path(saved).parent / self._copy_name(p.get("title", ""), file)
                if str(target) != saved and not target.exists():
                    try:
                        Path(saved).rename(target)
                        saved = str(target)
                    except OSError:
                        pass
            if file != c["file"] or saved != (c.get("saved_to") or ""):
                changes[i] = (file, saved)
        if changes:
            def apply(q):
                for i, (file, saved) in changes.items():
                    if i < len(q["clips"]) and q["clips"][i].get("file") == p["clips"][i]["file"]:
                        q["clips"][i].update(file=file, saved_to=saved)
            self.store.update(pid, apply)
            self.write_notes(pid)

    def _copy_to_folder(self, pid: str, idx: int, out: Path, log) -> None:
        """Also save the finished clip into the folder chosen in Settings (e.g. a OneDrive folder)."""
        folder = (self.store.settings().get("export_folder") or "").strip()
        p = self.store.get(pid) or {}
        if not folder or idx >= len(p.get("clips", [])):
            return
        c = p["clips"][idx]
        name = self._copy_name(p.get("title", ""), c["file"])
        try:
            dest_dir = Path(folder) / export_subfolder_name(self.store.settings())      # today's folder, if that is switched on
            dest_dir.mkdir(parents=True, exist_ok=True)
            old = c.get("saved_to")
            if old and Path(old).parent == dest_dir and Path(old).name != name:
                Path(old).unlink(missing_ok=True)          # the copy we made earlier under another name
            shutil.copy2(out / c["file"], dest_dir / name)
            saved, err = str(dest_dir / name), ""
        except OSError as e:
            log(f"! couldn't copy the clip to {folder}: {e}")
            saved, err = "", f"Couldn't copy to {folder}: {e}"
        self.store.update(pid, lambda q: q["clips"][idx].update(saved_to=saved, copy_error=err))

    def write_notes(self, pid: str, generate: bool = False, log=lambda *_: None) -> None:
        """Save 'post notes.txt' (title, description, tags of every exported clip) in the project folder and next to the
        copies in your export folder. With generate, clips that have no description yet get one first (the AI when a
        Groq key is saved, otherwise a simple version made from the clip's own words). Never stops an export."""
        try:
            p = self.store.get(pid)
            if not p:
                return
            done = [(i, c) for i, c in enumerate(p.get("clips", [])) if c.get("render") == "done" and c.get("file")]
            if not done:
                return
            if generate:
                ai_on = bool(self.store.settings().get("groq_key"))
                need = [i for i, c in done if not (c.get("post") or {}).get("description")
                        or (ai_on and not (c.get("post") or {}).get("ai") and not (c.get("post") or {}).get("edited"))]   # upgrade template text
                self._fill_posts(pid, p, need, log)
                p = self.store.get(pid) or p
            out = self.store.dir(pid)
            title = p.get("title", "")
            clips = p.get("clips", [])
            notes.write(out, [notes.entry_for(clips[i], clips[i]["file"], title, p.get("export")) for i, _ in done if i < len(clips)])
            by_folder: dict[Path, list[tuple[str, str]]] = {}
            for i, _ in done:
                saved = clips[i].get("saved_to") if i < len(clips) else ""
                if saved and Path(saved).is_file():
                    by_folder.setdefault(Path(saved).parent, []).append(notes.entry_for(clips[i], Path(saved).name, title, p.get("export")))
            for folder, entries in by_folder.items():
                notes.write(folder, entries)
        except Exception as e:  # noqa: BLE001  (the notes are a bonus: an export must never fail because of them)
            log(f"! couldn't write post notes.txt: {e}")

    def _fill_posts(self, pid: str, p: dict, idxs: list[int], log) -> None:
        """A YouTube Shorts description and hashtags for these clips (AI if available, else a simple rule-based one)."""
        if not idxs:
            return
        try:
            words = json.loads((self.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError):
            words = []
        clips = [Clip.from_dict(c) for c in p["clips"]]
        written: dict[int, dict] = {}
        key = self.store.settings().get("groq_key")
        if key:                                    # the AI writes every description, even when the clip has no speech
            try:
                written = write_post_text_with_fallbacks(
                    clips, words, lambda model: make_llm("groq", model=model, api_key=key), platform="shorts", only=idxs, log=log,
                    context=p.get("title", ""), base_tags=self.store.settings().get("base_tags", ""))
            except Exception as e:  # noqa: BLE001
                log(f"  (no AI description for the notes: {e})")
        posts = {}
        for i in idxs:
            c = clips[i]
            if i in written:
                posts[i] = {**written[i], "ai": True, "platform": "shorts"}
            else:
                posts[i] = {**rule_based_post(c.title, c.hook, clip_text(words, c.start, c.end), "shorts", p.get("title", ""), self.store.settings().get("base_tags", "")), "ai": False, "platform": "shorts"}

        def apply(q):
            for i, post in posts.items():
                old = (q["clips"][i].get("post") or {}) if i < len(q["clips"]) else {}
                if i < len(q["clips"]) and not old.get("edited") and (not old.get("description") or (post.get("ai") and not old.get("ai"))):
                    if post.get("title"):
                        post["for_title"] = q["clips"][i].get("title", "")           # so a later rename of the clip wins
                    q["clips"][i]["post"] = post
        self.store.update(pid, apply)

    def _caption_stream_clips(self, pid: str, p: dict, indexes: list[int], src: str, ev: threading.Event, log) -> None:
        """Turn the speech in each clip of a stream recording into words (only the clips being exported, only once each)."""
        from . import clipasr
        out, s = self.store.dir(pid), p["settings"]
        translate = bool(self.store.settings().get("translate", True))        # captions in English: what Settings says now, not when the stream was added
        for k, idx in enumerate(indexes):
            if ev.is_set():
                raise Cancelled()
            c = (self.store.get(pid) or {}).get("clips", [])[idx]
            if not clipasr.needs_words(c, translate):
                continue
            self._set(pid, True, status="rendering", stage="render", progress=k / max(1, len(indexes)),
                      message=f"Listening to clip {k + 1} of {len(indexes)} for captions (first time takes a little longer)...")
            try:
                start, end = float(c["start"]), float(c["end"])
                model = s.get("whisper", "base")
                if model not in WHISPER or WHISPER.index(model) < WHISPER.index("small"):
                    model = "small"                                # game sound and a shouting streamer: the "base" model hears far too much wrong
                lang = s.get("language") or (self.store.get(pid) or {}).get("heard_language") or None       # a stream speaks one language: worked out on its first clip
                heard: dict = {}
                words = clipasr.words_for_range(src, start, end, out, model=model, language=lang, translate=translate, heard=heard,
                                                device=os.environ.get("WANTEDCLIP_DEVICE", "auto"), hints=speech_hints(s.get("vocabulary", ""), video_label(p.get("title", ""))), log=log)
                with self.store.lock:
                    clipasr.save_transcript(out / "transcript.json", words, start, end)
                self.store.update(pid, lambda q, idx=idx, a=start, b=end: q["clips"][idx].update(asr=[a, b], asr_en=translate))
                if not lang and heard.get("language"):
                    self.store.update(pid, lambda q, found=heard["language"]: q.update(heard_language=found))
                log(f"  captions: {len(words)} words in clip {k + 1}")
            except (SystemExit, Exception) as e:  # noqa: BLE001 - no captions is better than no clip
                log(f"! Could not make captions for clip {k + 1}: {e}. It is exported without them.")

    GENERIC_TITLE = re.compile(r"chat moment at|loud moment,|^you pressed", re.I)

    def _mark(self) -> tuple:
        """The watermark exports get now: (words, corner)."""
        from .. import watermark
        s = self.store.settings()
        return watermark.effective(s.get("watermark_text"), s.get("watermark_pos"))

    def _stream_hooks(self, pid: str, p: dict, indexes: list[int], words: list[dict]) -> None:
        """Make stream clips ready to post, once each, now that the clip's own words are known. The clips of a stream are cut by chat speed, so
        until now nothing had written them a title: (1) the cut is tightened to where the talking is (no dead air at the start or end), (2) the
        title line shown at the start of the clip is written from what is said (by the AI when a Groq key is saved, else from the strongest
        opening phrase, else the streamer's name) and (3) a title like "TGG: chat moment at 0:04:37" becomes a real one."""
        from ..titles import clip_text, make_hook, make_title, speech_bounds, video_label
        label = video_label(p.get("title", ""))
        changes: dict[int, dict] = {}
        for idx in indexes:
            c = p["clips"][idx]
            if c.get("titled"):
                continue
            start, end = float(c["start"]), float(c["end"])
            units = [u for u in re.split(r"(?<=[.!?])\s+", clip_text(words, start, end)) if len(u.split()) >= 3]
            row: dict = {"titled": True}
            if not c.get("natural"):
                a, b = speech_bounds(words, start, end)
                if (a, b) != (start, end):
                    row.update(start=a, end=b)
                row["natural"] = True
            if not (c.get("hook") or "").strip():
                row["hook"] = make_hook(units) or label
            if self.GENERIC_TITLE.search(c.get("title") or "") and units:
                row["title"] = f"{label}: {make_title(units)}" if label else make_title(units)
            changes[idx] = row
        ask = [i for i in changes if "hook" in changes[i] and len(clip_text(words, float(p["clips"][i]["start"]), float(p["clips"][i]["end"])).split()) >= 8]
        key = self.store.settings().get("groq_key")
        if ask and key and (p.get("settings") or {}).get("llm") != "none":
            clips = [Clip.from_dict(c) for c in p["clips"]]
            last = None
            for model in (None, "openai/gpt-oss-20b", "qwen/qwen3-32b"):               # free-tier model names change: try a few
                try:
                    polish_text(clips, words, make_llm("groq", model=model, api_key=key), only=ask, log=lambda t: self._log(pid, t), context=label)
                    for i in ask:
                        if clips[i].hook:
                            changes[i]["hook"] = clips[i].hook
                        if "title" in changes[i] and clips[i].title:
                            changes[i]["title"] = clips[i].title
                    self._log(pid, f"The AI wrote titles for {len(ask)} stream clip(s).")
                    break
                except Exception as e:  # noqa: BLE001 - the simple titles stay
                    last = e
            else:
                self._log(pid, f"  (the AI couldn't write titles, so the simple ones are used: {last})")
        if changes:
            def apply(q):
                for idx, row in changes.items():
                    q["clips"][idx].update(row)
            self.store.update(pid, apply)

    def render_untitled(self, pid: str, idx: int, out_dir: Path) -> str | None:
        """One clip made again without the words on the picture (the hook / on-screen title), into out_dir, for the video editor: there the title is a text you can
        change. Returns the file's path, or None when the clip has no source, no transcript or no words on the picture (the exported file is fine as it is)."""
        p = self.store.get(pid)
        if not p:
            return None
        exp, mine = p["export"], p["clips"][idx]
        if not exp.get("hook") or not (screen_title(exp, p.get("title", ""), mine) or mine.get("hook")):
            return None
        return self._make_again(pid, idx, out_dir)

    def render_range(self, pid: str, idx: int, out_dir: Path, start: float, end: float, layout: dict | None = None, titled: bool = False) -> str:
        """Part of a clip (start to end, seconds of the original recording) made again from the original with a layout of its own, for the video editor (a face moved to
        the middle, the gameplay moved down). `layout` is the whole layout to use; `titled` keeps the title on the picture. Returns the file's path."""
        return self._make_again(pid, idx, out_dir, start=start, end=end, layout=layout, titled=titled)

    def _make_again(self, pid: str, idx: int, out_dir: Path, *, start: float | None = None, end: float | None = None, layout: dict | None = None, titled: bool = False) -> str:
        p = self.store.get(pid)
        if not p:
            raise ValueError("this project is gone")
        exp, src, mine = p["export"], p.get("source"), p["clips"][idx]
        if not (src and Path(src).is_file()):                          # said out loud: the caller shows this to you
            raise ValueError("the recording of this stream was deleted when it ended, so the clip can't be made again" if p.get("footage_deleted")
                             else "the original video file isn't there any more (it was moved or deleted)")
        if not (self.store.dir(pid) / "transcript.json").is_file():
            raise ValueError("this project has no transcript to make the clip again from")
        log = lambda t: self._log(pid, t)  # noqa: E731
        words = json.loads((self.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        if mine.get("words_override") is not None:
            a, b = mine.get("override_range") or (mine["start"], mine["end"])
            words = merge_override(words, mine["words_override"], a, b)
        brand = self.store.brand()
        song = clip_song(brand, exp, mine)
        music = None
        if song:
            try:
                music = str(song_file(self.store.brand_dir, song))
            except Exception:  # noqa: BLE001 - no song: the clip is made without it
                music = None
        logo = None
        if (exp.get("brand") or {}).get("logo") and brand.get("logo"):
            cand = self.store.brand_dir / brand["logo"]["file"]
            logo = str(cand) if cand.is_file() else None
        mode = mine.get("reframe") or exp["reframe"]
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        clip_brand, overlay = exp.get("brand") or None, None
        camp = campaigns.effective(mine, exp, self.store.campaigns())            # a campaign clip keeps its banner (and moving watermark) when it is made again
        if camp and campaigns.banner_file(camp) and (self.store.brand_dir / campaigns.banner_file(camp)).is_file():
            clip_brand = {**(exp.get("brand") or {}), **campaigns.banner_brand(camp)}
            logo = str(self.store.brand_dir / campaigns.banner_file(camp))
            overlay = campaigns.overlay_for(camp, self.store.brand_dir)
        clips = [Clip.from_dict(c) for c in p["clips"]]
        if start is not None and end is not None:
            clips[idx] = Clip.from_dict({**mine, "start": float(start), "end": float(end)})
        from ..layout import clean_layout
        use_layout = (clean_layout(layout) if layout is not None else {**(exp.get("layout") or {}), **(mine.get("framing") or {})}) or None
        res = pipeline.render_clips(
            src, probe(src), words, clips, str(out_dir), [idx], reframe=mode,
            size=output_size(exp.get("res", "1080"), exp.get("format", "vertical")), caption_style=exp["caption_style"], hook=bool(titled and exp.get("hook")),
            detector=self._get_detector("auto" if mode in NEEDS_FACES else "center", log), log=log, names=[f"clip_{i + 1:02d}" for i in range(len(p["clips"]))],
            design=exp.get("design") or None, tighten="off" if start is not None else exp.get("tighten", "off"), normalize=bool(exp.get("normalize")), music=music, music_volume=int(exp.get("music_volume", 20)),
            brand=clip_brand, logo=logo, zoom=exp.get("zoom", "off"), backdrop=exp.get("backdrop", "black"), grade=exp.get("grade", "off"), fade=exp.get("fade", "off"),
            title_text=screen_title(exp, p.get("title", ""), mine) if titled else "", sound=exp.get("sound", "keep"), overlay=overlay, layout=use_layout,
            mark_text=self.store.settings().get("watermark_text") or None, mark_pos=self.store.settings().get("watermark_pos") or "top-right", duck=exp.get("music_duck", "strong"))
        return str(out_dir / res[0]["file"])

    def _user_waiting(self) -> bool:
        """True when something you started yourself is waiting for the worker."""
        return any(e[0] == 0 for e in list(self.q.queue))

    def _render(self, pid: str, indexes: list[int], ev: threading.Event, background: bool = False) -> None:
        def log(text: str) -> None:
            self._log(pid, text)

        p = self.store.get(pid)
        out, exp, src = self.store.dir(pid), p["export"], p.get("source")
        if not (src and Path(src).is_file()):
            if p.get("footage_deleted"):
                raise SystemExit("The recording of this stream was deleted when it ended (you chose that), so this clip can't be exported again. The clips already exported are kept.")
            raise SystemExit("The video file isn't there any more. It may have been moved or deleted.")
        info = probe(src)
        if p.get("stream") and exp.get("caption_style", "none") != "none":      # clips of a stream have no transcript yet: listen to just these clips
            self._caption_stream_clips(pid, p, indexes, src, ev, log)
        words = json.loads((out / "transcript.json").read_text(encoding="utf-8"))["words"]
        if p.get("stream"):
            self._stream_hooks(pid, p, indexes, words)                           # titles and a tight cut for stream clips, from what is said in them
            p = self.store.get(pid) or p
        def give_ids(q):  # projects made by older versions have no clip ids yet
            used = {c["uid"] for c in q["clips"] if c.get("uid")}
            nxt = max(used, default=0) + 1
            for c in q["clips"]:
                if not c.get("uid"):
                    c["uid"], nxt = nxt, nxt + 1
        p = self.store.update(pid, give_ids) or p
        clips = [Clip.from_dict(c) for c in p["clips"]]
        names = [f"clip_{c['uid']:02d}" for c in p["clips"]]
        # each clip can have its own layout; the face finder is only needed if one of them follows faces
        needs_faces = any((p["clips"][i].get("reframe") or exp["reframe"]) in NEEDS_FACES for i in indexes)
        if needs_faces and self._detector is None and self._detector_kind != "failed":
            self._set(pid, True, status="rendering", stage="render", progress=0.0,
                      message="Getting the face finder ready (first time only)...")
        detector = self._get_detector("auto" if needs_faces else "center", log)
        brand = self.store.brand()
        song_files: dict[str, str | None] = {}

        def song_path(song):                                           # the sound file of a song, made once for all the clips of this export
            if not song:
                return None
            key = str(song.get("id"))
            if key not in song_files:
                try:
                    candidate = song_file(self.store.brand_dir, song)
                except Exception:  # noqa: BLE001 - a built-in song that cannot be made must not stop the export
                    candidate = None
                song_files[key] = str(candidate) if candidate else None
            return song_files[key]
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
            if background and k > 0 and self._user_waiting():             # the clips of a watched stream step aside between two clips: what you started goes first, the rest follow after it
                self._put(True, ("render", pid, list(indexes[k:])))
                self.store.update(pid, lambda q: q.update(message="Waiting to export: your own jobs go first..."))
                return
            from .. import licence
            if not licence.allowed():                                   # this month's exports of the plan are used up (see licence.py)
                msg = licence.limit_message()
                self.store.update(pid, lambda q, idx=idx, msg=msg: q["clips"][idx].update(render="error", error=msg, pct=0))
                continue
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
                clip_music = song_path(clip_song(brand, exp, mine))       # the song of this clip (its own choice, else the project's)
                if not clip_music and exp.get("sound") == "off" and mine.get("music_track") != "none":        # the original sound is removed and no track was chosen: the app picks one
                    from .. import automusic
                    style = automusic.pick_style(exp.get("auto_music", "auto"), float(mine.get("score") or 0))
                    if style:
                        clip_music = str(automusic.ensure_track(self.store.brand_dir / "auto", style))
                        log(f"  music: built-in {style} track")
                from .. import sfx as sfx_mod
                effects = sfx_mod.resolve(mine.get("sfx"), self.store.brand_dir / "sfx", self.store.brand_dir / "sfx_custom")
                if effects:
                    log(f"  sound effects: {len(effects)}")
                clip_brand, clip_logo, clip_overlay = exp.get("brand") or None, logo_path, None
                camp = campaigns.effective(mine, exp, self.store.campaigns())          # a campaign clip carries the campaign's banner instead of the brand logo
                if camp and campaigns.banner_file(camp) and (self.store.brand_dir / campaigns.banner_file(camp)).is_file():
                    clip_brand = {**(exp.get("brand") or {}), **campaigns.banner_brand(camp)}
                    clip_logo = str(self.store.brand_dir / campaigns.banner_file(camp))
                    clip_overlay = campaigns.overlay_for(camp, self.store.brand_dir)    # a moving watermark plays over the whole clip
                    log(f"  campaign: {camp.get('name')}" + (" (moving watermark)" if clip_overlay else ""))
                res = pipeline.render_clips(
                    src, info, spoken, clips, str(out), [idx], reframe=(mine.get("reframe") or exp["reframe"]),
                    size=output_size(exp.get("res", "1080"), exp.get("format", "vertical")),
                    caption_style=exp["caption_style"], hook=bool(exp["hook"]), detector=detector,
                    log=log, progress=progress, names=names, design=exp.get("design") or None,
                    tighten=exp.get("tighten", "off"), normalize=bool(exp.get("normalize")),
                    music=clip_music, music_volume=int(exp.get("music_volume", 20)),
                    brand=clip_brand, logo=clip_logo,
                    zoom=exp.get("zoom", "off"), backdrop=exp.get("backdrop", "black"),
                    grade=exp.get("grade", "off"), fade=exp.get("fade", "off"),
                    ending=exp.get("ending", "off"), end_text=exp.get("end_text", ""),
                    title_text=screen_title(exp, p.get("title", ""), mine), sound=exp.get("sound", "keep"), sfx=effects or None,
                    layout={**(exp.get("layout") or {}), **(mine.get("framing") or {})} or None, mark_text=self.store.settings().get("watermark_text") or None,
                    mark_pos=self.store.settings().get("watermark_pos") or "top-right", overlay=clip_overlay, duck=exp.get("music_duck", "strong"),
                    outro=None if camp else outro_mod.config(self.store.settings(), self.store.brand_dir))[0]
            except Cancelled:
                raise
            except (Exception, SystemExit) as e:  # noqa: BLE001 - one bad clip shouldn't stop the rest
                self._log(pid, traceback.format_exc())
                msg = friendly(e)
                self.store.update(pid, lambda q, idx=idx, msg=msg: q["clips"][idx].update(
                    render="error", error=msg, pct=0))
                continue

            def done(q, idx=idx, res=res, camp=camp):
                c = q["clips"][idx]
                old_file = c.get("file")
                c.update(render="done", pct=1.0, file=res["file"], layout=res["layout"], error="",
                         tightened=res.get("removed", 0), recipe=notes.recipe_of(c, q["export"]),
                         rendered_with=render_signature(c, q["export"], brand, screen_title(q["export"], q.get("title", ""), c), self._mark(), camp,
                                                        None if camp else outro_mod.signature(outro_mod.config(self.store.settings(), self.store.brand_dir), self.store.settings())))
                if old_file and old_file != res["file"]:
                    try:
                        (out / old_file).unlink()
                    except OSError:
                        pass
            self.store.update(pid, done)
            licence.add_export()
            self._copy_to_folder(pid, idx, out, log)

        self.write_notes(pid, generate=True, log=log)
        self._set(pid, True, status="ready", stage="done", progress=1.0, message="")
