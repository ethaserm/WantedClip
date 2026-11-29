"""Stream watches: add a channel, walk away. The app waits for it to go live, records it, reads the chat, and clips the moments
the chat goes wild. Every clip goes into an ordinary project, so it can be exported like any other clip (your usual format,
export folder and day folder, end card, own music...). Watches live in memory: closing the app ends them, but the
recordings and projects stay."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from .. import streamclip as sc
from ..action import loudness_per_second
from ..highlights import Clip

MAX_WATCHES = 12            # streams watched at once (each recording copies the stream as it is: light on the processor, heavy on disk and network)
ACTIVE = ("waiting", "recording", "stopping", "retrying")        # a watch in one of these states is still running
MIN_FREE_BYTES = 2 * 1024 ** 3     # a recording is stopped when the disk has less than this left
HLS_MINUTES = 15            # a normal rewind of a live stream reaches back about this far; more needs the download from the start
DEFAULT_KEEP_MINUTES = 120    # a recording file with no clips in it is closed (and deleted) after this long
DEFAULT_RATE = {720: 450_000.0, 1080: 900_000.0, 2160: 2_500_000.0}   # bytes a second a recording grows by, until its real speed has been measured
DEFAULT_QUALITY = 1080     # recordings are made in this height (a facecam is only a small part of the picture, so 720p makes it blurry)
WHOLE_STREAM = 1000        # the look back value (minutes) that means "from the very start of the stream"
MAX_MISSED_MOMENTS = 40    # how many moments a whole-stream look back keeps (the strongest)
MAX_RETRIES = 5            # after this many drops in a row the card turns red ("Trying again"); it still never gives up by itself


SAME_MOMENT = 0.6          # two clips of one stream that share this much of the shorter one's length are the same moment


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    """How much of the shorter of two time windows the other one covers (0 to 1)."""
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    return inter / max(1e-6, min(a1 - a0, b1 - b0))


def _is_manual(c: dict) -> bool:
    return bool(c.get("manual")) or bool(c.get("keep_both")) or str(c.get("reason") or "").startswith("You pressed Clip now")


def channel_name(url: str) -> str:
    """A short readable name from a channel link (twitch.tv/name, youtube.com/@name)."""
    m = re.search(r"twitch\.tv/([\w-]+)", url) or re.search(r"kick\.com/([\w-]+)", url) or re.search(r"youtube\.com/(@[\w.-]+)", url)
    if m:
        return m.group(1)
    m = re.search(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1) if m else "stream"


def ago(seconds: float) -> str:
    """"37 min" or "1 h 05 min" for a number of seconds."""
    m = int(round(max(0.0, seconds) / 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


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
        self._checks: dict[str, tuple[str, str, float]] = {}      # url -> (state, note, when) of the last check, so the card can say why it waits
        self.is_live = self._check_live
        self.start_recorder = lambda url, work, quality, log, lookback=0.0: sc.start_recording(url, work, quality, log, extra=self._ytdlp_extra(), lookback=lookback)
        self.start_past = lambda url, work, quality: sc.PastDownload(url, work, quality, self._ytdlp_extra())      # the stream from its very start
        self.merge_past = sc.merge_past
        self.trim_past = sc.trim_tail
        self.scan_sound = lambda video, limit: loudness_per_second(video, 0, limit)           # dB for each second of the first `limit` seconds
        self.find_recording = sc.find_recording
        self.chat_source = self._chat_loop
        self.chat_retry = (5.0, 60.0)                 # first and longest wait before the chat reconnects
        self.min_free = MIN_FREE_BYTES
        self._export_retries: dict = {}
        self.alert = None                              # alert(kind, title, text): a message to your phone (set by the app)
        self._alerts = {"clip_at": 0.0, "pending": 0, "disk_at": 0.0}
        self.default_auto_export = True                 # new watches export their clips by themselves unless told not to
        self.retry_wait = 10.0                        # wait before a dropped recording is reconnected (longer each time, up to retry_cap)
        self.error_wait, self.retry_cap = 20.0, 300.0     # a stream that cannot be opened is tried again after error_wait x the number of failures
        self.rec_duration = sc.probe_duration
        self.clock = time.time
        self.sleep = time.sleep
        self._saved_at = 0.0                           # when the list of running watches was last written to disk (see _persist)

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
            return sum(1 for w in self._watches.values() if w["status"] in ACTIVE)

    def start(self, url: str, *, name: str = "", sensitivity: int = 75, autoclip: int = 60, buildup: int = 15,
              auto_export: bool = False, quality: int | None = None, lookback: int = 0, source: str = "") -> dict:
        if quality is None:                                # the recording quality chosen on the Streams tab (a small facecam needs the sharper 1080p)
            from .server import clean_stream_format
            quality = clean_stream_format(self.store.settings().get("stream_format")).get("quality", DEFAULT_QUALITY)
        if self.active_count() >= MAX_WATCHES:
            raise ValueError(f"You can watch up to {MAX_WATCHES} streams at once. Stop one first.")
        wid = uuid.uuid4().hex[:10]
        auto_name = not name.strip() and channel_name(url) in ("youtube.com", "twitch.tv", "kick.com", "stream")
        w = {"id": wid, "url": url, "name": (name or channel_name(url))[:60], "auto_name": auto_name, "status": "waiting", "message": "Waiting for it to go live...",
             "started": time.time(), "source": str(source)[:20], "project": None, "moments": [], "sensitivity": int(sensitivity), "autoclip": int(autoclip),
             "buildup": max(5, min(600, int(buildup))), "auto_export": bool(auto_export), "quality": int(quality),
             "size": 0, "free": 0, "lookback": max(0, min(WHOLE_STREAM, int(lookback))), "back": {"state": "off", "text": "", "pct": 0},
             "stop": threading.Event(), "watcher": None, "lock": threading.RLock(), "log": [], "parts": [], "cur": None,
             "chat": {"state": "none", "text": ""}, "chat_count": 0}
        with self._lock:
            self._watches[wid] = w
        threading.Thread(target=self._run, args=(w,), daemon=True, name=f"stream-{wid}").start()
        self._persist(force=True)
        return self._public(w)

    def stop(self, wid: str) -> None:
        w = self._get(wid)
        if w["status"] in ("waiting", "recording", "retrying"):
            w["status"], w["message"] = "stopping", "Finishing up..."
        w["stop"].set()
        self._persist(force=True)                          # you stopped it: it must not come back when the app is started again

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

    def _projects_of(self, w: dict) -> list[str]:
        """Every project this watch has put clips in: the live recording (and its reconnected parts) and the earlier part."""
        pids = [p["project"] for p in w["parts"]] + ([w["back"]["project"]] if w["back"].get("project") else [])
        return list(dict.fromkeys(pids))

    def apply_format(self) -> int:
        """Give the projects of the streams being watched now the format chosen for stream clips (clips already exported show as out of
        date and can be exported again). New projects take it when they are made. Returns how many projects were changed."""
        pids = self.running_projects()
        for pid in pids:
            self.apply_format_to(pid)
        return len(pids)

    def running_projects(self) -> list[str]:
        with self._lock:
            return list(dict.fromkeys(pid for w in self._watches.values() if w["status"] in ACTIVE for pid in self._projects_of(w)))

    def apply_format_to(self, pid: str) -> None:
        """Give one project the format chosen for stream clips (what is not chosen goes back to your Settings, and the Editor's layout and text
        styling replace what was there)."""
        from .server import clean_options, clean_stream_format, export_from, stream_options
        settings = self.store.settings()
        chosen = clean_stream_format(settings.get("stream_format"))
        s = clean_options({"length": "short", **stream_options(chosen)}, settings)
        fmt = {k: v for k, v in export_from(s).items() if k in ("reframe", "caption_style", "format", "title_mode", "hook", "backdrop")}

        look = (self.store.brand().get("looks") or {}).get(chosen.get("look", ""))

        def change(q):
            if look:
                from .server import export_with_look
                from .store import DEFAULTS
                q["export"] = export_with_look(look, {**DEFAULTS, **q.get("settings", {}), **q.get("export", {})}, self.store.brand())
            q.setdefault("export", {}).update(fmt)
            if chosen.get("campaign"):                                    # the campaign the streams' clips are made for
                q["export"]["campaign"] = chosen["campaign"]
            else:
                q["export"].pop("campaign", None)
            if chosen.get("editor"):
                q["export"]["layout"], q["export"]["design"] = chosen.get("layout", {}), chosen.get("design", {})
            q.setdefault("settings", {}).update({k: fmt[k] for k in ("reframe", "hook") if k in fmt})
        self.store.update(pid, change)

    def roll_seconds(self) -> float:
        """How long one recording file may grow before a new one is started (0 = never). A file with no clips in it is deleted when it is
        closed, so footage nobody clipped never stays for more than this long."""
        from .server import clean_stream_format
        return 60.0 * clean_stream_format(self.store.settings().get("stream_format")).get("keep_minutes", DEFAULT_KEEP_MINUTES)

    def disk_info(self) -> dict:
        """Free space, how fast the recordings are growing (all together, measured) and how many hours until the disk is full at that speed."""
        with self._lock:
            rate = sum(float(w.get("rate") or DEFAULT_RATE.get(int(w.get("quality") or DEFAULT_QUALITY), 900_000.0))
                       for w in self._watches.values() if w["status"] == "recording")
        try:
            free = shutil.disk_usage(self.store.root).free
        except OSError:
            free = 0
        per_hour = int(rate * 3600)
        return {"free": int(free), "rate_per_hour": per_hour, "hours_left": round(free / (rate * 3600), 1) if rate > 100_000 else None}

    def sweep_exports(self) -> int:
        """Queue the export of every stream clip that is still waiting for one. A clip is normally exported the moment it is made, but a job
        does not survive the app being closed, an export can fail, and a long queue can fall behind, so this goes through every stream
        project now and then and picks up what was missed. Clips you skipped, projects whose watch has "export by itself" switched off, and
        projects whose recording has gone are left alone. Clips that failed are tried again up to twice. Returns how many were queued."""
        with self._lock:
            manual = {pid for w in self._watches.values() if w["status"] in ACTIVE and not w["auto_export"] for pid in self._projects_of(w)}
        queued = 0
        for p in self.store.all():
            pid = p["id"]
            if not p.get("stream") or pid in manual or self.manager.busy(pid):
                continue
            if not (p.get("source") and Path(p["source"]).is_file()):
                continue
            todo = []
            for i, c in enumerate(p.get("clips", [])):
                if c.get("skipped"):
                    continue
                state = c.get("render", "none")
                if state == "none":
                    todo.append(i)
                elif state == "error":
                    key = (pid, c.get("uid"))
                    if self._export_retries.get(key, 0) < 2:
                        self._export_retries[key] = self._export_retries.get(key, 0) + 1
                        todo.append(i)
            if todo:
                self.manager.submit_render(pid, todo, background=True)
                queued += len(todo)
        return queued

    def sweep_footage(self) -> int:
        """With "When a stream is done: delete the recording, keep the clips" on: once a recording is closed (the stream is over, or the file was
        rolled over to a new one) and every clip made from it has been exported (or skipped), delete the recording and keep the project with its
        exported clips. A recording still being written, a project that is exporting, a look-back still working, and a clip that is not exported
        (yet, or because it failed) keep the footage. Returns how many recordings were deleted."""
        from .server import clean_stream_format
        if clean_stream_format(self.store.settings().get("stream_format")).get("after") != "delete":
            return 0
        with self._lock:
            keep = set()
            for w in self._watches.values():
                cur = w.get("cur")
                if w["status"] in ACTIVE and cur and cur.get("project"):
                    keep.add(cur["project"])                                                # still being recorded
                if w["back"].get("state") in ("rewinding", "scanning", "merging") and w["back"].get("project"):
                    keep.add(w["back"]["project"])                                          # a look-back is still working on it
        removed = 0
        for p in self.store.all():
            pid = p["id"]
            if not p.get("stream") or pid in keep or self.manager.busy(pid):
                continue
            src = p.get("source")
            clips = p.get("clips", [])
            if not (src and Path(src).is_file()) or not clips:
                continue
            if any(c.get("render") != "done" and not c.get("skipped") for c in clips):
                continue                                                                    # a clip still needs the recording
            self.store._drop_recording(src)
            self.store.update(pid, lambda q: q.update(source=None, footage_deleted=True))
            removed += 1
        return removed

    def merge_duplicates(self) -> int:
        """Put aside the extra clips of one moment (clips of a stream that cover the same stretch, which one burst of chat can make): the best
        one stays (a posted one first, then the highest rating, then the longest) and the others are skipped, so they leave "To post". Clips
        you made by hand with Clip now, clips already posted, and clips being exported are never put aside. Returns how many were."""
        n = 0
        for p in self.store.all():
            if not p.get("stream"):
                continue
            clips = p.get("clips", [])
            order = sorted((i for i, c in enumerate(clips) if not c.get("skipped")),
                           key=lambda i: (not clips[i].get("youtube"), not _is_manual(clips[i]), -float(clips[i].get("score") or 0),
                                          -(float(clips[i]["end"]) - float(clips[i]["start"])), i))
            kept, drop = [], {}
            for i in order:
                c = clips[i]
                twin = next((j for j in kept if not clips[j].get("keep_both")                    # a clip you brought back on purpose is kept, and so is its twin
                             and overlap(float(c["start"]), float(c["end"]), float(clips[j]["start"]), float(clips[j]["end"])) >= SAME_MOMENT), None)
                if twin is not None and not c.get("youtube") and not _is_manual(c) and c.get("render") not in ("queued", "rendering"):
                    drop[i] = twin
                else:
                    kept.append(i)
            if drop:
                def apply(q, drop=drop):
                    for i, j in drop.items():
                        if i < len(q["clips"]) and not q["clips"][i].get("skipped"):
                            q["clips"][i].update(skipped=True, skipped_why=f"Same moment as clip {j + 1}")
                self.store.update(p["id"], apply)
                n += len(drop)
        return n

    def start_export_sweeper(self, every: float = 20.0) -> None:
        """Run sweep_exports in the background for as long as the app runs."""
        def loop():
            time.sleep(5)                                                       # the first look comes soon after the app starts (a restart drops queued exports)
            while True:
                try:
                    self.merge_duplicates()
                    self.sweep_exports()
                    self.sweep_footage()
                except Exception:  # noqa: BLE001 - a sweep must never take the app down
                    pass
                time.sleep(every)
        threading.Thread(target=loop, daemon=True, name="export-sweeper").start()

    def clean_empty(self) -> int:
        """Delete the stream projects that have no clips (older versions made one for every watch, clips or not), with their recordings.
        The projects of a watch that is still running are left alone. Returns how many were removed."""
        with self._lock:
            keep = {pid for w in self._watches.values() if w["status"] in ACTIVE for pid in self._projects_of(w)}
        removed = 0
        for p in self.store.all():
            if p.get("stream") and not p.get("clips") and p["id"] not in keep:
                self.store.delete(p["id"])
                removed += 1
        return removed

    def export_all(self, wid: str) -> int:
        """Export every clip of this watch that is not exported yet, in your usual format. Returns how many were queued."""
        w = self._get(wid)
        queued = 0
        for pid in self._projects_of(w):
            p = self.store.get(pid) or {}
            todo = [i for i, c in enumerate(p.get("clips", [])) if c.get("render") not in ("done", "queued", "rendering")]
            if todo:
                self.manager.submit_render(pid, todo, background=True)
                queued += len(todo)
        return queued

    def set_auto_export(self, wid: str, on: bool) -> int:
        """Switch "export every clip by itself" on or off while the watch runs. Turning it on also exports the clips made so far."""
        w = self._get(wid)
        w["auto_export"] = bool(on)
        return self.export_all(wid) if on else 0

    def remove(self, wid: str) -> None:
        w = self._get(wid)
        if w["status"] in ACTIVE:
            raise ValueError("Stop it first.")
        cur = w.get("cur")
        if cur and not cur["project"]:                                     # a recording nobody made a clip from has no project to delete it
            self.store._drop_recording(cur["video"])
        with self._lock:
            self._watches.pop(wid, None)
        self._persist(force=True)

    # ------------------------------------------------------------------ remembering what is being watched
    @property
    def memory(self) -> Path:
        return self.store.root / "watches.json"

    def _persist(self, force: bool = False) -> None:
        """Write down which watches are running, so closing the app (or the window, or a crash) does not forget them. A watch you stopped,
        or one that ended, is not written. Called often and throttled: at most every 20 seconds unless `force`."""
        now = time.time()
        if not force and now - self._saved_at < 20.0:
            return
        self._saved_at = now
        with self._lock:
            entries = [{"url": w["url"], "name": w["name"], "sensitivity": w["sensitivity"], "autoclip": w["autoclip"], "buildup": w["buildup"],
                        "auto_export": w["auto_export"], "quality": w["quality"], "lookback": w["lookback"], "source": w.get("source", ""),
                        "recording": w["status"] == "recording", "last_seen": now}
                       for w in sorted(self._watches.values(), key=lambda w: w["started"])
                       if w["status"] in ACTIVE and not w["stop"].is_set()]
        try:
            tmp = self.memory.with_suffix(".tmp")
            tmp.write_text(json.dumps({"watches": entries, "saved": now}, indent=1), encoding="utf-8")
            tmp.replace(self.memory)
        except OSError:
            pass

    def resume(self) -> int:
        """Start again every watch that was running when the app was closed. A stream that was being recorded is also looked back at for
        the minutes missed while the app was off (as far as YouTube lets a stream be rewound), so those moments are not lost.
        Returns how many were started."""
        try:
            entries = json.loads(self.memory.read_text(encoding="utf-8")).get("watches", [])
        except (OSError, ValueError, AttributeError):
            return 0
        started = 0
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, dict) or not re.match(r"https?://", str(e.get("url") or "")):
                continue
            gap = time.time() - float(e.get("last_seen") or 0)
            look = 0
            if e.get("recording") and gap < (HLS_MINUTES - 1) * 60:
                look = max(2, min(HLS_MINUTES, int(gap // 60) + 2))
            try:
                w = self.start(e["url"], name=str(e.get("name") or ""), sensitivity=int(e.get("sensitivity", 75)), autoclip=int(e.get("autoclip", 60)),
                               buildup=int(e.get("buildup", 15)), auto_export=bool(e.get("auto_export", True)),
                               lookback=look, source=str(e.get("source") or ""))
            except (ValueError, TypeError):
                break
            self._log(self._get(w["id"]), "Picked up again after the app was closed" + (f" (also looking back {look} min for what was missed)." if look else "."))
            started += 1
        self._persist(force=True)
        return started

    # ------------------------------------------------------------------ internals
    def _get(self, wid: str) -> dict:
        with self._lock:
            w = self._watches.get(wid)
        if w is None:
            raise KeyError(wid)
        return w

    @staticmethod
    def _moment_public(m: dict) -> dict:
        video = m.get("source") == "video"
        return {"n": m["n"], "time": m.get("label") or sc.hms(m["time"]), "rating": m["rating"], "ratio": round(m["ratio"], 1),
                "top": list(m.get("top", [])) if video else [f"{k} ×{v}" for k, v in m.get("top", [])], "state": m.get("state", "flagged"),
                "clip": m.get("clip_index"), "manual": bool(m.get("manual")), "source": "video" if video else "chat"}

    def _sync_moments(self, w: dict) -> None:
        watcher = w["watcher"]
        w["moments"] = [self._moment_public(m) for m in (watcher.all_moments() if watcher else [])]

    def _public(self, w: dict) -> dict:
        elapsed = (w["began"] and (self.clock() - w["began"])) if w.get("began") else 0
        return {"id": w["id"], "url": w["url"], "name": w["name"], "status": w["status"], "message": w["message"], "source": w.get("source", ""), "started": w["started"],
                "project": w["project"], "moments": list(w["moments"]), "elapsed": int(elapsed or 0),
                "clips": sum(1 for m in w["moments"] if m["state"] == "clipped"),
                "sensitivity": w["sensitivity"], "autoclip": w["autoclip"], "buildup": w["buildup"], "auto_export": w["auto_export"],
                "log": w["log"][-8:], "parts": list(w["parts"]),
                "chat": {**w["chat"], "count": w["chat_count"]}, "lookback": w["lookback"], "back": dict(w["back"]), "size": w["size"], "free": w["free"]}

    def _log(self, w: dict, text: str) -> None:
        w.setdefault("log", [])
        if w["log"] and w["log"][-1] == text:                 # the same problem again and again is one line, not thirty
            return
        w["log"].append(text)
        w["log"] = w["log"][-30:]

    def _sleep_until(self, w: dict, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not w["stop"].is_set():
            self.sleep(min(1.0, max(0.0, end - time.time())))

    def _make_project(self, w: dict, video: str, title: str = "") -> str:
        from .server import clean_options, clean_stream_format, export_from, stream_options
        fmt = clean_stream_format(self.store.settings().get("stream_format"))
        s = clean_options({"length": "short", **stream_options(fmt)}, self.store.settings())
        export = export_from(s)
        look = (self.store.brand().get("looks") or {}).get(fmt.get("look", ""))
        if look:                                                                                                    # a saved look (Design, Looks): everything in it, logo and the rest too
            from .server import export_with_look
            export = export_with_look(look, {**self.store.settings(), **s}, self.store.brand())
        if fmt.get("editor"):                                                                                       # the Editor's look for stream clips
            export["layout"], export["design"] = fmt.get("layout", {}), fmt.get("design", {})
        p = self.store.create(title=title or w["name"], source=video, url=None, settings=s, export=export)
        pid = p["id"]
        (self.store.dir(pid) / "transcript.json").write_text(
            json.dumps({"language": "", "duration": 0, "model": "", "words": []}), encoding="utf-8")
        self.store.update(pid, lambda q: q.update(status="ready", stage="done", progress=1.0, message="Live stream: clips are added as chat spikes",
                                                  error="", stream=True))      # stream=True: its clips get their captions made when they are exported
        return pid

    def _notify(self, kind: str, title: str, text: str, url: str = "") -> None:
        if self.alert is not None:
            try:
                self.alert(kind, title, text[:240], url)
            except Exception:  # noqa: BLE001 - a phone that cannot be reached must never disturb a watch
                pass

    def _problem(self, w: dict, text: str, every: float = 1200.0) -> None:
        """Tell your phone a recording needs you (at most once every 20 minutes for each watch, so it does not nag)."""
        now = time.time()
        if now - float(w.get("_problem_at", 0.0)) >= every:
            w["_problem_at"] = now
            self._notify("problem", f"{w.get('name', 'A stream')}: needs you", text, w.get("url", ""))

    def _ensure_project(self, w: dict) -> str:
        """The project of the recording being made now. A watch has none until it makes its first clip, so watching a stream that
        never produces a clip leaves no empty project behind."""
        with w["lock"]:
            cur = w.get("cur")
            if not cur:
                raise RuntimeError("There is no recording to put the clip in.")
            if not cur["project"]:
                pid = self._make_project(w, cur["video"], cur["title"])
                cur["project"] = pid
                w["project"] = pid
                w["parts"].append({"project": pid, "name": cur["title"]})
                self._touch_duration(w, cur["video"])
            return cur["project"]

    def _add_clip(self, w: dict, plan: dict) -> None:
        pid = plan.get("project") or self._ensure_project(w)      # moments from before the watch began live in their own project
        if plan.get("source") == "video":
            title = f"{w['name']}: loud moment, {plan.get('label', sc.hms(plan['time']))}"
            reason = f"Before you joined: the sound got {plan['ratio']:.0f} dB louder than the stream's normal level ({plan.get('label', '')}). Rating {plan['rating']}."
        else:
            title = f"{w['name']}: chat moment at {sc.hms(plan['time'])}"
            top = ", ".join(f"{k} x{v}" for k, v in plan.get("top", []))
            if plan.get("manual"):
                reason = "You pressed Clip now." + (
                    f" Chat sent {plan['n_messages']} messages in these seconds, {plan['ratio']:.1f}x its normal speed" + (f" ({top})" if top else "") + f". Rating {plan['rating']}."
                    if plan.get("n_messages") else " There was no chat in these seconds to rate it by.")
            else:
                reason = f"Chat went {plan['ratio']:.1f}x faster than normal" + (f" ({top})" if top else "") + f". Rating {plan['rating']}."
        clip = Clip(start=float(plan["rec_start"]), end=float(plan["rec_end"]), score=float(plan["rating"]), title=title, hook="",
                    reason=reason, scores={"chat": plan["rating"]}, scorer="chat")
        index = {}

        def add(q):
            for i, c in enumerate(q["clips"]):                                   # one burst of chat can set off two spikes: the same moment is one clip, not two
                if plan.get("manual") or overlap(clip.start, clip.end, float(c["start"]), float(c["end"])) < SAME_MOMENT:
                    continue
                better = float(plan["rating"]) > float(c.get("score") or 0) + 5 and c.get("render") == "none" and not c.get("skipped") and not _is_manual(c) and not c.get("youtube")
                if better:                                                       # a stronger look at a clip that was not exported yet: the clip becomes that
                    start, end = min(clip.start, float(c["start"])), max(clip.end, float(c["end"]))
                    if end - start > 60:
                        start, end = clip.start, clip.end
                    c.update({**clip.to_dict(), "start": start, "end": end, "title": title, "reason": reason, "hook": c.get("hook", "")})
                index["i"], index["dupe"] = i, not better
                return
            uid = max((c.get("uid") or 0 for c in q["clips"]), default=0) + 1
            q["clips"].append({**clip.to_dict(), "render": "none", "pct": 0, "file": None, "layout": None, "error": "", "uid": uid, "made": time.time(),
                               **({"manual": True} if plan.get("manual") else {})})
            index["i"], index["dupe"] = len(q["clips"]) - 1, False
        self.store.update(pid, add)
        plan["clip_index"] = index["i"]
        if index.get("dupe"):
            self._log(w, f"Same moment as clip {index['i'] + 1}: not added again.")
            return
        if w["auto_export"]:
            self.manager.submit_render(pid, [index["i"]], background=True)
        a, now = self._alerts, time.time()                                       # a phone message for the first clip, then one at most every 90 seconds ("+3 more")
        if now - a["clip_at"] >= 90.0:
            more = f" (+{a['pending']} more since)" if a["pending"] else ""
            self._notify("clip", f"New clip from {w['name']}", f"Rating {plan['rating']}: {title}{more}", w["url"])
            a["clip_at"], a["pending"] = now, 0
        else:
            a["pending"] += 1

    # ------------------------------------------------------------------ the watch itself
    def _chat_loop(self, url: str, feed, stop, log) -> None:
        """Keep the chat connected for as long as the recording runs. A dropped or refused chat connection never ends the
        watch: it is tried again, and the card says plainly what is wrong."""
        first, longest = self.chat_retry
        delay, failures = first, 0
        while not stop.is_set():
            got, reason = 0, ""
            try:
                feed.note("connecting", "Connecting to the chat ...")
                got = sc.read_chat(url, feed.add, stop, log, on_open=lambda: feed.note("connected", ""),
                                    work=getattr(feed, "work", None), extra=self._ytdlp_extra())
                reason = "The chat connection ended."
            except sc.ChatUnavailable as e:
                reason = str(e)
                if e.permanent:
                    feed.note("missing", reason)
                    log("! " + reason)
                    return
            except Exception as e:  # noqa: BLE001
                reason = f"The chat connection failed: {type(e).__name__}: {str(e)[:150]}"
            if stop.is_set():
                return
            failures = 0 if got else failures + 1
            delay = first if got else min(longest, delay * 2)
            log("Chat: " + reason)
            feed.note("failed" if failures >= 4 else "retrying", f"{reason.rstrip('.')}. Trying again in {int(delay)} s.")
            stop.wait(delay)

    def _check_live(self, url: str) -> str:
        state, title, note = sc.live_state(url, extra=self._ytdlp_extra())
        self._checks[url] = (state, note, time.time())
        return title if state == "live" else ""

    @staticmethod
    def _is_one_video(url: str) -> bool:
        """A link to one particular stream or video (it cannot go live again once it has ended), not a channel."""
        return bool(re.search(r"youtube\.com/(?:watch|live/)|youtu\.be/|twitch\.tv/videos/", url))

    def _wait_live(self, w: dict) -> bool:
        """Wait until the channel is live. False if the watch was stopped first, or if the link is a stream that has already ended."""
        while not w["stop"].is_set():
            if self.is_live(w["url"]):
                return True
            state, note, when = self._checks.get(w["url"], ("", "", 0.0))
            if note:
                clock = time.strftime("%H:%M", time.localtime(when))
                w["message"] = f"Last check ({clock}): {note}"
                self._log(w, f"Checked {clock}: {note}")
                if state == "ended" and self._is_one_video(w["url"]):
                    w["status"], w["message"] = "stopped", ("That stream has already ended, so there is nothing to record. Paste the channel link "
                                                           "to catch its next stream, or use the Downloader for the recording.")
                    return False
            self._sleep_until(w, self.poll_live_every)
        return False

    def _run(self, w: dict) -> None:
        """Watch until YOU press Stop (or the stream is over, for a link to one stream). A recording that cannot be opened, or that keeps
        dropping, is tried again and again, waiting a little longer each time (up to 5 minutes), and says why on the card."""
        part, failures = 0, 0
        how = "stopped"
        reconnect = False                                                           # after a drop: record again at once, do not wait for a check that may fail
        try:
            while not w["stop"].is_set():
                if not reconnect and not self._wait_live(w):
                    break
                reconnect = False
                began = time.time()
                if part > 0:                                                         # a new recording file: use the quality chosen on the Streams card now
                    from .server import clean_stream_format
                    w["quality"] = clean_stream_format(self.store.settings().get("stream_format")).get("quality", DEFAULT_QUALITY)
                how = self._record_part(w, part + 1)
                if how == "error" and w.get("fatal"):                              # age-restricted / members-only: trying again can never work
                    self._log(w, "Not trying again: this stream needs a signed-in account (see Settings → YouTube login).")
                    self._problem(w, "It cannot be recorded: it needs a signed-in account (Settings, YouTube login).", every=0.0)
                    break
                if how == "error":                                                  # could not be opened at all: no new part was made
                    failures += 1
                    wait = min(self.retry_cap, self.error_wait * failures)
                    reason = w["message"]
                    w["status"], w["message"] = "retrying", f"{reason} Trying again in {int(wait)} s ({failures})."
                    if failures >= 2:
                        self._problem(w, f"{reason[:150]} Still trying.")
                    self._sleep_until(w, wait)
                    continue
                part += 1
                if how in ("stopped", "ended"):
                    break
                if how == "rolled":                                                # a planned new file: no waiting, nothing went wrong
                    reconnect, failures = True, 0
                    continue
                failures = failures + 1 if time.time() - began < 120 else 1       # "dropped": the recording stopped but the stream is still live
                wait = min(self.retry_cap, self.retry_wait * min(failures, 30))
                w["status"], w["message"] = "retrying" if failures > MAX_RETRIES else "waiting", (
                    f"The recording dropped. Reconnecting in {int(wait)} s (try {failures}) ...")
                if failures > MAX_RETRIES:
                    self._problem(w, "The recording keeps dropping. The app keeps trying.")
                self._sleep_until(w, wait)
                if not w["stop"].is_set() and not self._still_live(w):                # it ended while we were reconnecting
                    how = "ended"
                    break
                reconnect = True
            if w["status"] in ACTIVE and w.get("fatal"):
                w["status"] = "error"                                               # the message already says what to do
            elif w["status"] in ACTIVE:
                if how == "ended":
                    w["status"], w["message"] = "stopped", "The stream ended."
                else:
                    w["status"], w["message"] = "stopped", "Stopped before it went live." if not part else "Stopped."
        except Exception as e:  # noqa: BLE001 - one broken watch must never take the app down
            w["status"], w["message"] = "error", f"Something went wrong: {str(e)[:150]}"
        finally:
            self._persist(force=True)

    def _record_part(self, w: dict, part: int) -> str:
        """Record one stretch of the stream into its own project. Returns how it ended:
        "stopped" (you pressed Stop), "ended" (the stream is over), "dropped" (the recording stopped but the stream is still live,
        so it can be reconnected) or "error" (it could not be recorded at all)."""
        rec = None
        w["cur"] = None                               # the recording of this part (and its project, once there is a clip)
        part_stop = threading.Event()                 # set when this part is over; the chat thread listens to it
        how = "ended"
        try:
            work = self.store.root / "streams" / w["id"] / (f"part{part}" if part > 1 else "")
            self._log(w, "It is live: recording ..." if part == 1 else f"Reconnecting to the live stream (part {part}) ...")
            try:
                lookback = w["lookback"] * 60.0 if part == 1 and 0 < w["lookback"] <= HLS_MINUTES else 0.0                 # only the first part looks back; a reconnect carries on live
                if w.pop("rewind_next", False):                                                                          # the whole-stream download failed: rewind as far as you asked, as far as YouTube still keeps
                    lookback = float(max(HLS_MINUTES, min(w["lookback"], WHOLE_STREAM))) * 60.0
                catch_up = float(w.pop("catch_up", 0.0))
                if catch_up:                                                                                             # the computer was asleep: take back the minutes that were missed
                    lookback = max(lookback, catch_up + 60.0)
                if lookback:
                    rec = self.start_recorder(w["url"], work, w["quality"], lambda t: self._log(w, t), lookback=lookback)
                else:
                    rec = self.start_recorder(w["url"], work, w["quality"], lambda t: self._log(w, t))
            except Exception as e:  # noqa: BLE001 - yt-dlp could not open the stream
                from .ytauth import download_message, is_permanent
                raw = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR:", "").strip()
                reason = download_message(str(e), self.store.settings().get("cookies_browser", ""))[:400]
                self._log(w, "Could not record. What yt-dlp said: " + raw[:500])
                if is_permanent(e):
                    w["fatal"] = True                                       # no point trying again: it needs a signed-in adult account
                if part > 1 and not w.get("fatal"):
                    return "dropped"
                w["status"], w["message"] = "error", f"Could not record the stream. {reason} (yt-dlp said: {raw[:160]})"
                return "error"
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
                if w["stop"].is_set():
                    return "stopped"
                err = ""
                try:
                    err = (rec.stderr.read() if rec.poll() is not None and rec.stderr else "")[-200:]
                except Exception:  # noqa: BLE001
                    pass
                reason = err.strip() or "Is it live, and is the link right?"
                self._log(w, "Could not record: " + reason)
                if part > 1:
                    return "dropped"
                w["status"], w["message"] = "error", "Could not record the stream. " + reason
                return "error"
            title = w["name"] if part == 1 else f"{w['name']} (part {part})"
            w["cur"] = {"video": video, "title": title, "project": None}            # no project yet: the first clip makes it (see _ensure_project)
            part_began = time.time()
            alive = {"tick": part_began, "size": 0, "grew": part_began}                  # for noticing a sleep or a recording that has stopped growing
            w.setdefault("began", None)
            w["began"] = w["began"] or self.clock()
            w["moments"] = []
            watcher = sc.LiveWatcher(
                work, min_score=min_score_for(w["sensitivity"]), auto_rating=w["autoclip"], lead=float(w["buildup"]),
                warmup=300.0, rec_duration=lambda: self.rec_duration(video), log=lambda t: self._log(w, t),
                on_clip=lambda plan: self._add_clip(w, plan), on_flag=lambda plan: None)
            w["watcher"] = watcher
            w["status"], w["message"] = "recording", "Recording and watching chat"
            self._persist(force=True)
            preroll = float(getattr(rec, "preroll", 0.0) or 0.0)
            if part == 1 and w["lookback"] > HLS_MINUTES:                        # further back than a rewind reaches: the download from the start
                threading.Thread(target=self._look_back_all, args=(w, watcher, part_stop), daemon=True).start()
            elif preroll > 0:                                                       # the file starts before we joined: look at that part too
                joined = self.clock()
                watcher.behind = lambda now, rec_len: rec_len < preroll + (now - joined) - 90      # still catching up with the live stream
                threading.Thread(target=self._look_back, args=(w, watcher, video, rec, preroll, part_stop), daemon=True).start()
            elif part == 1 and w["lookback"] > 0:
                if getattr(rec, "window", 0.0) > 0:
                    w["back"] = {"state": "none", "text": "There was nothing to look back at: the stream had only just started.", "pct": 0}
                else:
                    w["back"] = {"state": "unavailable", "text": "This stream does not let anyone rewind it, so it is watched from now on.", "pct": 0}

            chat_dir = work / "chat"

            class Feed:                                                           # the chat thread talks to the watcher through a lock
                work = chat_dir

                def add(_self, wall, text="", author=""):
                    with w["lock"]:
                        w["chat_count"] += 1
                        watcher.add(wall, text, author)

                def note(_self, state, text=""):
                    w["chat"] = {"state": state, "text": text}
            threading.Thread(target=self.chat_source, args=(w["url"], Feed(), part_stop, lambda t: self._log(w, t)), daemon=True).start()
            while (not w["stop"].is_set() and not part_stop.is_set() and rec.poll() is None and not w.get("restart_part") and not w.get("roll_part")
                   and not w.get("stall_part")):
                self.sleep(self.step_every)
                with w["lock"]:
                    watcher.step(self.clock())
                    self._sync_moments(w)
                self._touch_duration(w, video)
                self._watch_disk(w, video, work)
                self._persist()
                roll = self.roll_seconds()
                if roll and time.time() - part_began > roll and not w["stop"].is_set():
                    w["roll_part"] = True                                                   # time for a fresh file: see _run
                problem = self.check_alive(w, alive, time.time())
                if problem:
                    w["stall_part"] = problem
            chat_ended, exited = part_stop.is_set(), rec.poll() is not None
            restart = bool(w.pop("restart_part", False))
            rolled = bool(w.pop("roll_part", False))
            stalled = w.pop("stall_part", None)
            part_stop.set()
            with w["lock"]:
                watcher.step(self.clock(), final=True)
                self._sync_moments(w)
            if w["stop"].is_set():
                how = "stopped"
            elif stalled:
                how = "dropped"                                                            # reconnect (check_alive already said why in the log)
            elif rolled:
                self._log(w, f"Started a new recording file (every {int(self.roll_seconds() // 60)} min) to keep disk use down: a file with no clips in it is deleted.")
                how = "rolled"
            elif restart:
                self._log(w, "Starting the recording again, so it can look back as far as YouTube still allows (the download from the very start was not possible).")
                how = "dropped"
            elif exited and not chat_ended and self._still_live(w):
                tail = ""
                try:
                    tail = rec.stderr.read()[-160:].strip() if rec.stderr else ""
                except Exception:  # noqa: BLE001
                    pass
                self._log(w, "The recording dropped while the stream is still live" + (f": {tail}" if tail else ""))
                how = "dropped"
            return how
        finally:
            part_stop.set()
            if rec is not None:
                try:
                    if rec.poll() is None:
                        rec.terminate()
                except Exception:  # noqa: BLE001
                    pass
            cur = w.get("cur")
            if cur and cur["project"]:
                self._finish_recording({"project": cur["project"]})
            elif cur and w["watcher"] and (how in ("dropped", "rolled") or not self._clippable_later(w)):
                self._discard_recording(w, rec)                              # nothing was clipped: no project, and no recording left lying about

    def _look_back(self, w: dict, watcher, video: str, rec, preroll: float, part_stop) -> None:
        """Find moments in the stretch of the recording from before the watch began. YouTube keeps no chat for it, so this goes by
        sound: it waits for that part of the recording to be downloaded, then finds where the sound jumped far above normal."""
        try:
            w["back"] = {"state": "rewinding", "text": f"Downloading the {ago(preroll)} you missed ...", "pct": 0}
            while not part_stop.is_set():
                have = float(self.rec_duration(video))
                w["back"]["pct"] = int(min(99, 100 * have / preroll))
                if have >= preroll - 5:
                    break
                if rec.poll() is not None:
                    raise RuntimeError("the recording stopped before the missed part was downloaded")
                self.sleep(3)
            if part_stop.is_set():
                return
            limit = min(preroll, float(self.rec_duration(video)) - 3.0)
            w["back"] = {"state": "scanning", "text": f"Listening to the {ago(preroll)} you missed ...", "pct": 100}
            loud = self.scan_sound(video, limit)
            plans = sc.plan_clips(sc.find_loud_moments(loud, min_score=min_score_for(w["sensitivity"])), limit, lead=float(w["buildup"]), tail=12.0)
            for p in plans:
                p.update(rec_start=p["start"], rec_end=p["end"], label=f"{ago(preroll - p['time'])} before you joined")
            with w["lock"]:
                done = watcher.add_backlog(plans)
                self._sync_moments(w)
            limited = getattr(rec, "window", 0.0) and getattr(rec, "window", 0.0) < w["lookback"] * 60 * 0.9
            w["back"] = {"state": "done", "pct": 100, "text": (
                f"Found {len(plans)} moment{'' if len(plans) == 1 else 's'} in the {ago(preroll)} before you joined"
                + (f" and clipped {len(done)}." if done else ".") if plans else f"Nothing stood out in the {ago(preroll)} before you joined.")
                + (f" YouTube only lets this stream be rewound about {ago(rec.window)}. To look further back, choose a longer option." if limited else "")}
        except Exception as e:  # noqa: BLE001 - looking back is a bonus: it must never end the live watch
            w["back"] = {"state": "failed", "pct": 0, "text": f"Could not look back: {str(e)[:150]}"}
            self._log(w, "Look back failed: " + str(e)[:200])

    def _look_back_all(self, w: dict, watcher, part_stop) -> None:
        """Look back at the WHOLE stream: download it from its very start in a separate download (YouTube only lets the normal recording
        rewind a few minutes), join picture and sound, find the loud moments, and put the clips in their own project."""
        past, work = None, self.store.root / "streams" / w["id"] / "past"
        try:
            w["back"] = {"state": "rewinding", "text": "Starting the download of the stream from its very start ...", "pct": 0}
            past = self.start_past(w["url"], work, w["quality"])
            self._log(w, "Downloading the whole stream from its start (this can take a while and use many GB) ...")
            while not part_stop.is_set():
                w["back"] = {"state": "rewinding", "pct": int(past.fraction() * 99),
                             "text": f"Downloading the stream from its start (YouTube only allows that) ... {past.size() / 1e9:.1f} GB so far."}
                if past.done():
                    break
                free = shutil.disk_usage(work).free
                if free < self.min_free:
                    raise RuntimeError(f"only {free / 1e9:.1f} GB of space is left on this computer")
                if not past.alive():
                    raise RuntimeError(sc.plain_past_error(past.error()))
                self.sleep(3)
            if part_stop.is_set():
                past.discard()                                                    # the watch ended first: half a download is no use
                return
            past.stop()
            raw = past.files()
            w["back"] = {"state": "merging", "text": "Putting the picture and sound together ...", "pct": 100}
            out = self.merge_past(raw, work, lambda t: self._log(w, t))
            for f in raw:
                if Path(f) != Path(out):
                    try:
                        Path(f).unlink()
                    except OSError:
                        pass
            duration = float(self.rec_duration(str(out)))
            keep = w["lookback"] * 60.0 if w["lookback"] < WHOLE_STREAM else 0.0
            if keep and duration > keep + 120:                                   # "the last hour": cut that out of everything that was downloaded
                w["back"] = {"state": "merging", "text": f"Keeping the last {ago(keep)} of the {ago(duration)} downloaded ...", "pct": 100}
                out = self.trim_past(out, keep, lambda t: self._log(w, t))
                duration = float(self.rec_duration(str(out)))
            w["back"] = {"state": "scanning", "text": f"Listening to the {ago(duration)} before you joined ...", "pct": 100}
            found = sc.find_loud_moments(self.scan_sound(str(out), None), min_score=min_score_for(w["sensitivity"]))
            kept = sorted(found, key=lambda m: -m["rating"])[:MAX_MISSED_MOMENTS]
            plans = sc.plan_clips(sorted(kept, key=lambda m: m["time"]), duration, lead=float(w["buildup"]), tail=12.0)
            pid = self._make_project(w, str(out), f"{w['name']} (before you joined)") if plans else None
            for p in plans:
                p.update(rec_start=p["start"], rec_end=p["end"], project=pid, label=f"{ago(duration - p['time'])} before you joined")
            with w["lock"]:
                done = watcher.add_backlog(plans)
                self._sync_moments(w)
            more = f" (the {len(kept)} strongest of {len(found)})" if len(found) > len(kept) else ""
            what = f"Looked through the {'last ' if keep else 'whole '}{ago(duration)} before you joined"
            if not plans:
                self.store._drop_recording(str(out))                         # nothing stood out: no project and no big file kept
            w["back"] = {"state": "done", "pct": 100, "project": pid, "text": (
                f"{what}: found {len(plans)} moment{'' if len(plans) == 1 else 's'}{more}" + (f" and clipped {len(done)}." if done else ".")
                if plans else f"{what}: nothing stood out.")}
        except Exception as e:  # noqa: BLE001 - looking back is a bonus: it must never end the live watch
            w["back"] = {"state": "failed", "pct": 0, "text": f"Could not look back from the very start: {str(e)[:300]} Trying a rewind instead: as far back as YouTube still keeps."}
            self._log(w, "Whole-stream look back failed: " + str(e)[:300])
            if past is not None:
                past.discard()
            if not part_stop.is_set() and not w["stop"].is_set():
                w["rewind_next"], w["restart_part"] = True, True                 # restart the recording with the quick rewind, so the earlier minutes are not lost

    stall_seconds = 150.0                # a recording that has not grown for this long is not recording: it is closed and opened again
    sleep_gap = 90.0                     # a pause in the watching this long means the computer was asleep (or frozen)

    def check_alive(self, w: dict, state: dict, now: float) -> str:
        """Called every few seconds while recording. Returns "asleep" when the computer was away (the recording is stale: reconnect, and take back
        the minutes that were missed), "stalled" when the recording file has stopped growing (a dead connection that never closed: reconnect),
        else "". `state` holds the last tick, the last size and when it last grew."""
        gap = now - state["tick"]
        state["tick"] = now
        if gap > max(self.sleep_gap, self.step_every * 20):
            w["catch_up"] = min(gap, HLS_MINUTES * 60.0)
            self._log(w, f"The computer was asleep (or frozen) for {int(gap // 60)} min {int(gap % 60)} s: opening the stream again and looking back at what was missed.")
            self._problem(w, f"The computer was asleep for {int(gap // 60)} min, so nothing was recorded then. It is watching again.", every=3600.0)
            return "asleep"
        size = int(w.get("size") or 0)
        if size > state["size"]:
            state["size"], state["grew"] = size, now
        elif now - state["grew"] > self.stall_seconds:
            self._log(w, f"The recording had not grown for {int(now - state['grew'])} s (the connection died without saying so): opening the stream again.")
            return "stalled"
        return ""

    recheck_ended = 45.0                 # seconds between the two looks that must both say "not live" before a stream counts as over

    def _still_live(self, w: dict) -> bool:
        """False only when the platform clearly says the stream is over, twice in a row. A check that fails (no network, a certificate
        problem, YouTube's robot check) is not an answer: the watch then assumes the stream is still on and reconnects, so a hiccup
        never ends the watch of a stream that is still going."""
        note = ""
        for attempt in range(2):
            began = time.time()
            try:
                if self.is_live(w["url"]):
                    return True
            except Exception:  # noqa: BLE001 - could not even ask
                return True
            state, note, when = self._checks.get(w["url"], ("", "", 0.0))
            if state == "error" and when >= began:
                return True
            if attempt == 0:
                self._sleep_until(w, self.recheck_ended)
                if w["stop"].is_set():
                    return True
        self._log(w, "Checked twice: it is not live any more" + (f" ({note})" if note else "") + ".")
        return False

    def _watch_disk(self, w: dict, video: str, work: Path) -> None:
        """Keep an eye on how big the recording is and how much room the disk has: a long stream must not fill the computer up."""
        try:
            w["size"] = Path(video).stat().st_size
            w["free"] = shutil.disk_usage(work).free
        except OSError:
            return
        now, before = time.time(), w.get("_rate_point")
        if before and now > before[0] and w["size"] >= before[1]:                  # how fast the file is growing (smoothed)
            inst = (w["size"] - before[1]) / (now - before[0])
            w["rate"] = inst if not w.get("rate") else 0.7 * w["rate"] + 0.3 * inst
        w["_rate_point"] = (now, w["size"])
        if w["free"] < 30 * 1024 ** 3 and time.time() - self._alerts["disk_at"] > 3600:
            self._alerts["disk_at"] = time.time()
            self._notify("problem", "Disk space is low", f"Only {w['free'] / 1e9:.0f} GB is left on the computer that is recording. Stop a stream, or choose 720p.")
        if w["free"] < self.min_free and not w["stop"].is_set():
            note = (f"Stopped to protect your computer: only {w['free'] / 1e9:.1f} GB of space is left. "
                    "The clips found so far are kept.")
            self._log(w, note)
            w["status"], w["message"] = "stopped", note
            w["stop"].set()

    def _clippable_later(self, w: dict) -> bool:
        """True while a moment that was only flagged could still be clipped by hand (that needs the recording)."""
        return any(m.get("state", "flagged") not in ("clipped", "failed") for m in w["moments"])

    def _discard_recording(self, w: dict, rec) -> None:
        cur = w.get("cur")
        for _ in range(10):                                                   # let the recorder let go of the file first
            if rec is None or rec.poll() is not None:
                break
            self.sleep(0.5)
        if cur:
            self.store._drop_recording(cur["video"])

    def _touch_duration(self, w: dict, video: str) -> None:
        pid = (w.get("cur") or {}).get("project")
        if not pid:
            return
        try:
            d = float(self.rec_duration(video))
            self.store.update(pid, lambda q: q.update(duration=d))
        except Exception:  # noqa: BLE001
            pass

    def _finish_recording(self, w: dict) -> None:
        """Make the recording playable (a .ts file is not, in a browser) and let the project point to it."""
        pid = w["project"]
        p = self.store.get(pid) or {}
        src = p.get("source")
        if not src or not Path(src).is_file() or Path(src).suffix.lower() == ".mp4":
            return
        from .server import clean_stream_format
        if clean_stream_format(self.store.settings().get("stream_format")).get("after") == "delete":
            return                                                                          # it is going to be deleted once the clips are exported: no second copy
        out = Path(src).with_suffix(".mp4")
        try:
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-c", "copy", "-movflags", "+faststart", str(out)],
                               capture_output=True, text=True, errors="replace")
            if r.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                self.store.update(pid, lambda q: q.update(source=str(out)))
                try:
                    Path(src).unlink()                                         # the .mp4 is a full copy: keeping both would double the space used
                except OSError:
                    pass
        except OSError:
            pass
