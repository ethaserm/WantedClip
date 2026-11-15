"""Stream watches: add a channel, walk away. The app waits for it to go live, records it, reads the chat, and clips the moments
the chat goes wild. Every clip goes into an ordinary project, so it can be exported like any other clip (your usual format,
export folder and day folder, end card, own music...). Watches live in memory: closing the app ends them, but the
recordings and projects stay."""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path

from .. import streamclip as sc
from ..highlights import Clip

MAX_WATCHES = 3


def channel_name(url: str) -> str:
    """A short readable name from a channel link (twitch.tv/name, youtube.com/@name)."""
    m = re.search(r"twitch\.tv/([\w-]+)", url) or re.search(r"kick\.com/([\w-]+)", url) or re.search(r"youtube\.com/(@[\w.-]+)", url)
    if m:
        return m.group(1)
    m = re.search(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1) if m else "stream"


def min_score_for(sensitivity: int) -> float:
    """Sensitivity 50 (fewer, bigger moments) to 95 (more moments) as how far above normal chat speed counts as a spike."""
    s = max(50, min(95, int(sensitivity)))
    return round(6.5 - (s - 50) * (4.0 / 45.0), 2)


class StreamWatches:
    def __init__(self, store, manager, *, step_every: float = 10.0, poll_live_every: float = 60.0):
        self.store, self.manager = store, manager
        self.step_every, self.poll_live_every = step_every, poll_live_every
        self._watches: dict[str, dict] = {}
        self._lock = threading.RLock()
        # the parts that touch the network are attributes, so tests can swap them for fakes
        self.is_live = lambda url: sc.check_live(url, extra=self._ytdlp_extra())
        self.start_recorder = lambda url, work, quality, log: sc.start_recording(url, work, quality, log, extra=self._ytdlp_extra())
        self.find_recording = sc.find_recording
        self.chat_source = sc._chat_feed
        self.rec_duration = sc.probe_duration
        self.clock = time.time
        self.sleep = time.sleep

    def _ytdlp_extra(self) -> dict:
        """The same YouTube helper settings the Downloader uses: the JavaScript runtime and your login, if any."""
        from .ytauth import auth_options
        try:
            return auth_options(self.store)[0]
        except Exception:  # noqa: BLE001
            return {}

    # ------------------------------------------------------------------ public
    def list(self) -> list[dict]:
        with self._lock:
            return [self._public(w) for w in sorted(self._watches.values(), key=lambda w: -w["started"])]

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for w in self._watches.values() if w["status"] in ("waiting", "recording", "stopping"))

    def start(self, url: str, *, name: str = "", sensitivity: int = 75, autoclip: int = 60, buildup: int = 15,
              auto_export: bool = False, quality: int = 720) -> dict:
        if self.active_count() >= MAX_WATCHES:
            raise ValueError(f"You can watch up to {MAX_WATCHES} streams at once. Stop one first.")
        wid = uuid.uuid4().hex[:10]
        auto_name = not name.strip() and channel_name(url) in ("youtube.com", "twitch.tv", "kick.com", "stream")
        w = {"id": wid, "url": url, "name": (name or channel_name(url))[:60], "auto_name": auto_name, "status": "waiting", "message": "Waiting for it to go live...",
             "started": time.time(), "project": None, "moments": [], "sensitivity": int(sensitivity), "autoclip": int(autoclip),
             "buildup": max(5, min(600, int(buildup))), "auto_export": bool(auto_export), "quality": int(quality),
             "stop": threading.Event(), "watcher": None, "lock": threading.RLock(), "log": []}
        with self._lock:
            self._watches[wid] = w
        threading.Thread(target=self._run, args=(w,), daemon=True, name=f"stream-{wid}").start()
        return self._public(w)

    def stop(self, wid: str) -> None:
        w = self._get(wid)
        if w["status"] in ("waiting", "recording"):
            w["status"], w["message"] = "stopping", "Finishing up..."
        w["stop"].set()

    def clip_now(self, wid: str, seconds: float = 45.0) -> dict | None:
        w = self._get(wid)
        if not w["watcher"]:
            raise ValueError("It is not recording yet.")
        with w["lock"]:
            plan = w["watcher"].clip_now(self.clock(), seconds)
        if plan is None:
            raise ValueError("There is not enough recording to clip yet.")
        self._sync_moments(w)
        return self._moment_public(plan)

    def clip_moment(self, wid: str, n: int) -> dict:
        w = self._get(wid)
        if not w["watcher"]:
            raise ValueError("It is not recording yet.")
        with w["lock"]:
            plan = w["watcher"].clip_flagged(int(n))
        if plan is None:
            raise ValueError("That moment can't be clipped (it may already be a clip).")
        self._sync_moments(w)
        return self._moment_public(plan)

    def remove(self, wid: str) -> None:
        w = self._get(wid)
        if w["status"] in ("waiting", "recording", "stopping"):
            raise ValueError("Stop it first.")
        with self._lock:
            self._watches.pop(wid, None)

    # ------------------------------------------------------------------ internals
    def _get(self, wid: str) -> dict:
        with self._lock:
            w = self._watches.get(wid)
        if w is None:
            raise KeyError(wid)
        return w

    @staticmethod
    def _moment_public(m: dict) -> dict:
        return {"n": m["n"], "time": sc.hms(m["time"]), "rating": m["rating"], "ratio": round(m["ratio"], 1),
                "top": [f"{k} ×{v}" for k, v in m.get("top", [])], "state": m.get("state", "flagged"),
                "clip": m.get("clip_index"), "manual": bool(m.get("manual"))}

    def _sync_moments(self, w: dict) -> None:
        watcher = w["watcher"]
        w["moments"] = [self._moment_public(m) for m in (watcher.all_moments() if watcher else [])]

    def _public(self, w: dict) -> dict:
        elapsed = (w["began"] and (self.clock() - w["began"])) if w.get("began") else 0
        return {"id": w["id"], "url": w["url"], "name": w["name"], "status": w["status"], "message": w["message"],
                "project": w["project"], "moments": list(w["moments"]), "elapsed": int(elapsed or 0),
                "clips": sum(1 for m in w["moments"] if m["state"] == "clipped"),
                "sensitivity": w["sensitivity"], "autoclip": w["autoclip"], "buildup": w["buildup"], "auto_export": w["auto_export"],
                "log": w["log"][-6:]}

    def _log(self, w: dict, text: str) -> None:
        w["log"].append(text)
        w["log"] = w["log"][-30:]

    def _sleep_until(self, w: dict, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not w["stop"].is_set():
            self.sleep(min(1.0, max(0.0, end - time.time())))

    def _make_project(self, w: dict, video: str) -> str:
        from .server import clean_options, export_from
        s = clean_options({"reframe": "action", "length": "short"}, self.store.settings())
        p = self.store.create(title=w["name"], source=video, url=None, settings=s, export=export_from(s))
        pid = p["id"]
        (self.store.dir(pid) / "transcript.json").write_text(
            json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
        self.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, message="Live stream: clips are added as chat spikes",
                                                  error=""))
        return pid

    def _add_clip(self, w: dict, plan: dict) -> None:
        pid = w["project"]
        title = f"{w['name']}: chat moment at {sc.hms(plan['time'])}"
        top = ", ".join(f"{k} x{v}" for k, v in plan.get("top", []))
        reason = ("You pressed Clip now." if plan.get("manual") else
                  f"Chat went {plan['ratio']:.1f}x faster than normal" + (f" ({top})" if top else "") + f". Rating {plan['rating']}.")
        clip = Clip(start=float(plan["rec_start"]), end=float(plan["rec_end"]), score=float(plan["rating"]), title=title, hook="",
                    reason=reason, scores={"chat": plan["rating"]}, scorer="chat")
        index = {}

        def add(q):
            uid = max((c.get("uid") or 0 for c in q["clips"]), default=0) + 1
            q["clips"].append({**clip.to_dict(), "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": uid})
            index["i"] = len(q["clips"]) - 1
        self.store.update(pid, add)
        plan["clip_index"] = index["i"]
        if w["auto_export"]:
            self.manager.submit_render(pid, [index["i"]])

    def _run(self, w: dict) -> None:
        rec = None
        try:
            while not w["stop"].is_set():                                         # 1. wait for the channel to go live
                if self.is_live(w["url"]):
                    break
                self._sleep_until(w, self.poll_live_every)
            if w["stop"].is_set():
                w["status"], w["message"] = "stopped", "Stopped before it went live."
                return
            work = self.store.root / "streams" / w["id"]
            self._log(w, "It is live: recording ...")
            try:
                rec = self.start_recorder(w["url"], work, w["quality"], lambda t: self._log(w, t))
            except Exception as e:  # noqa: BLE001 - yt-dlp could not open the stream
                from .ytauth import download_message
                w["status"], w["message"] = "error", "Could not record the stream. " + download_message(str(e), "")[:300]
                return
            if w.get("auto_name") and getattr(rec, "title", ""):
                w["name"] = rec.title[:60]
            video, began = None, time.time()
            while video is None and time.time() - began < 180 and not w["stop"].is_set():
                video = self.find_recording(work)
                if video is None:
                    if rec.poll() is not None:
                        break
                    self.sleep(2)
            if video is None:
                err = ""
                try:
                    err = (rec.stderr.read() if rec.poll() is not None and rec.stderr else "")[-200:]
                except Exception:  # noqa: BLE001
                    pass
                w["status"], w["message"] = "error", "Could not record the stream. " + (err.strip() or "Is it live, and is the link right?")
                return
            w["project"] = self._make_project(w, video)
            w["began"] = self.clock()
            watcher = sc.LiveWatcher(
                self.store.dir(w["project"]), min_score=min_score_for(w["sensitivity"]), auto_rating=w["autoclip"], lead=float(w["buildup"]),
                warmup=300.0, rec_duration=lambda: self.rec_duration(video), log=lambda t: self._log(w, t),
                on_clip=lambda plan: self._add_clip(w, plan), on_flag=lambda plan: None)
            w["watcher"] = watcher
            w["status"], w["message"] = "recording", "Recording and watching chat"

            class Feed:                                                           # the chat thread talks to the watcher through a lock
                def add(_self, wall, text="", author=""):
                    with w["lock"]:
                        watcher.add(wall, text, author)
            threading.Thread(target=self.chat_source, args=(w["url"], Feed(), w["stop"], lambda t: self._log(w, t)), daemon=True).start()
            while not w["stop"].is_set() and rec.poll() is None:
                self.sleep(self.step_every)
                with w["lock"]:
                    watcher.step(self.clock())
                    self._sync_moments(w)
                self._touch_duration(w, video)
            with w["lock"]:
                watcher.step(self.clock(), final=True)
                self._sync_moments(w)
            w["status"], w["message"] = "stopped", "The stream ended." if rec.poll() is not None else "Stopped."
        except Exception as e:  # noqa: BLE001 - one broken watch must never take the app down
            w["status"], w["message"] = "error", f"Something went wrong: {str(e)[:150]}"
        finally:
            if rec is not None:
                try:
                    if rec.poll() is None:
                        rec.terminate()
                except Exception:  # noqa: BLE001
                    pass
            if w.get("project") and w["watcher"]:
                self._finish_recording(w)
            if w["status"] in ("waiting", "recording", "stopping"):
                w["status"], w["message"] = "stopped", "Stopped."

    def _touch_duration(self, w: dict, video: str) -> None:
        try:
            d = float(self.rec_duration(video))
            self.store.update(w["project"], lambda q: q.update(duration=d))
        except Exception:  # noqa: BLE001
            pass

    def _finish_recording(self, w: dict) -> None:
        """Make the recording playable (a .ts file is not, in a browser) and let the project point to it."""
        pid = w["project"]
        p = self.store.get(pid) or {}
        src = p.get("source")
        if not src or not Path(src).is_file() or Path(src).suffix.lower() == ".mp4":
            return
        out = Path(src).with_suffix(".mp4")
        try:
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-c", "copy", "-movflags", "+faststart", str(out)],
                               capture_output=True, text=True, errors="replace")
            if r.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                self.store.update(pid, lambda q: q.update(source=str(out)))
        except OSError:
            pass
