"""Counting how many people use the app, only for people who said yes.

The first time the app is opened it asks, in plain words, whether it may send a small note about how it is used, once a day, to the person who made it.
What is sent: a random number made on this computer (not linked to you), the app's version, the Windows version, a name only if you typed one, and how many times each
part of the app was used (projects started, clips exported, streams watched, videos edited, streamers looked up). Never a video, a link, a channel, a file name or
anything you typed. A "no" sends nothing, ever, and everything counted so far is thrown away. It can be changed in Settings at any time.

A collecting form is set up below (FORM_URL/FIELDS): with these empty, nothing is asked and nothing is sent, which is how a fork of this app without its own form stays quiet."""
from __future__ import annotations

import json
import platform
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid

FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSdG1J1hmBcKcB8-Ppmzm4tn9mzOWcfoL8Ab5sWX73feuz02rg/formResponse"
FIELDS = {"id": "entry.666610306", "version": "entry.286896404", "os": "entry.1515317687", "name": "entry.2089097576", "counts": "entry.268814057"}
EVERY = 20 * 3600        # a note at most once in this many seconds
CHECK = 1800             # how often a running app looks whether a note is due

ROUTES = [                # which actions are counted (nothing about what was in them)
    ("POST", re.compile(r"/api/projects"), "projects"),
    ("POST", re.compile(r"/api/projects/[0-9a-f]{10}/export"), "exports"),
    ("POST", re.compile(r"/api/streams"), "streams"),
    ("POST", re.compile(r"/api/streamer/watch"), "streams"),
    ("POST", re.compile(r"/api/videoeditor/[0-9a-f]{8}/export"), "editor_exports"),
    ("POST", re.compile(r"/api/streamer/look"), "streamer_lookups"),
]


LABELS = {"projects": "Projects started", "exports": "Clips exported", "streams": "Streams watched", "editor_exports": "Videos finished in the video editor",
          "streamer_lookups": "Streamers looked up"}


def readable(counts: dict) -> str:
    """The counts as plain words for the form, one per line: "Clips exported: 4". Nothing counted is said so (the app was only opened)."""
    lines = [f"{LABELS.get(k, k)}: {v}" for k, v in sorted(counts.items(), key=lambda kv: list(LABELS).index(kv[0]) if kv[0] in LABELS else 99) if v]
    total = sum(counts.values())
    return "\n".join(lines + [f"Total: {total}"]) if lines else "Opened the app, nothing else counted."


def configured() -> bool:
    return bool(FORM_URL and all(FIELDS.values()))


def clean_name(text) -> str:
    return re.sub(r"[<>{}\\]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:40]


def post_form(url: str, fields: dict) -> None:
    """One answer to the form. Errors are for the caller to ignore: a note that does not arrive is never a problem for the person using the app."""
    from .net import relaxed_context
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "WantedClip"})
    urllib.request.urlopen(req, timeout=10, context=relaxed_context()).read(64)


class Stats:
    def __init__(self, store, *, clock=time.time, send=post_form, version: str | None = None):
        self.path = store.root / "usage.json"
        self.clock, self.send = clock, send
        if version is None:
            from . import __version__ as version
        self.version = version
        self.lock = threading.RLock()
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- what is kept on this computer
    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        return {"id": d.get("id") if isinstance(d.get("id"), str) and re.fullmatch(r"[0-9a-f]{16}", d["id"]) else uuid.uuid4().hex[:16],
                "choice": d.get("choice") if isinstance(d.get("choice"), bool) else None, "name": clean_name(d.get("name")),
                "counts": {k: int(v) for k, v in (d.get("counts") or {}).items() if k in {e for _, _, e in ROUTES} and isinstance(v, int) and not isinstance(v, bool) and v >= 0},
                "last_sent": float(d["last_sent"]) if isinstance(d.get("last_sent"), (int, float)) and not isinstance(d.get("last_sent"), bool) else 0.0}

    def _save(self, d: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def state(self) -> dict:
        d = self._load()
        return {"configured": configured(), "choice": d["choice"], "name": d["name"], "ask": configured() and d["choice"] is None}

    def choose(self, yes: bool, name: str = "") -> dict:
        """Your answer. A "no" throws away the name and the counts and nothing is ever sent."""
        with self.lock:
            d = self._load()
            d["choice"] = bool(yes)
            d["name"] = clean_name(name) if yes else ""
            if not yes:
                d["counts"] = {}
            self._save(d)
        return self.state()

    # ---------------------------------------------------------------- counting and sending
    def note(self, method: str, path: str) -> None:
        """An action happened (called for every request; only the few listed in ROUTES, and only after a yes, are counted)."""
        if not configured():
            return
        for m, rx, event in ROUTES:
            if m == method and rx.fullmatch(path):
                with self.lock:
                    d = self._load()
                    if d["choice"] is True:
                        d["counts"][event] = d["counts"].get(event, 0) + 1
                        self._save(d)
                return

    def payload(self) -> dict:
        d = self._load()
        return {"id": d["id"], "version": self.version, "os": f"{platform.system()} {platform.release()}"[:40], "name": d["name"], "counts": d["counts"]}

    def due(self) -> bool:
        d = self._load()
        return configured() and d["choice"] is True and self.clock() - d["last_sent"] >= EVERY

    def send_if_due(self) -> bool:
        """Send the note when one is due. True when it was sent."""
        with self.lock:
            if not self.due():
                return False
            p = self.payload()
            try:
                self.send(FORM_URL, {FIELDS["id"]: p["id"], FIELDS["version"]: p["version"], FIELDS["os"]: p["os"], FIELDS["name"]: p["name"], FIELDS["counts"]: readable(p["counts"])})
            except Exception:  # noqa: BLE001 - no connection, the form is gone ...: try again later, say nothing
                return False
            d = self._load()
            d["counts"], d["last_sent"] = {}, self.clock()                      # what was sent is not sent again
            self._save(d)
            return True

    def start(self) -> None:
        """Look every half hour whether a note is due (and once now). Nothing runs when it was not set up or the answer was no."""
        if not configured() or (self._thread and self._thread.is_alive()):
            return

        def loop():
            while True:
                self.send_if_due()
                time.sleep(CHECK)
        self._thread = threading.Thread(target=loop, daemon=True, name="usage-note")
        self._thread.start()
