"""On-disk storage for the app: settings and projects. Everything lives in ~/FreeOpusClip."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

PID_RE = re.compile(r"^[0-9a-f]{10}$")

LENGTHS = {"short": (10, 30), "medium": (20, 60), "long": (45, 90), "extra": (75, 180)}
WHISPER = ("tiny", "base", "small", "medium", "large-v3")
CAPTION_STYLES = ("pop", "green", "minimal", "none")
REFRAMES = ("auto", "face", "center", "fit")
LLMS = ("auto", "groq", "none")
RESOLUTIONS = {"1080": (1080, 1920), "720": (720, 1280)}

DEFAULTS = {
    "whisper": "base", "llm": "auto", "language": "", "length": "medium", "n": 5,
    "caption_style": "pop", "reframe": "auto", "hook": True, "auto_render": True, "res": "1080",
    "groq_key": "",
}


def default_home() -> Path:
    return Path(os.environ.get("FREEOPUSCLIP_HOME") or (Path.home() / "FreeOpusClip"))


def render_signature(clip: dict, export: dict) -> dict:
    """What a rendered file was made from. If this changes, the clip needs re-exporting."""
    return {
        "start": round(float(clip["start"]), 2), "end": round(float(clip["end"]), 2),
        "hook": (clip.get("hook") or "") if export.get("hook") else "",
        "style": export.get("caption_style"), "reframe": export.get("reframe"), "res": export.get("res"),
    }


class Store:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root else default_home()
        self.projects_dir = self.root / "projects"
        self.uploads_dir = self.root / "uploads"
        for d in (self.projects_dir, self.uploads_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    # -- json helpers (all file access goes through the lock: Windows can't replace an open file)
    def _read(self, path: Path):
        with self.lock:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

    def _write(self, path: Path, data) -> None:
        with self.lock:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)

    # -- settings
    def settings(self) -> dict:
        data = self._read(self.root / "settings.json") or {}
        return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}

    def save_settings(self, patch: dict) -> dict:
        with self.lock:
            cur = self.settings()
            cur.update({k: v for k, v in patch.items() if k in DEFAULTS})
            self._write(self.root / "settings.json", cur)
            return cur

    # -- projects
    def dir(self, pid: str) -> Path:
        if not PID_RE.match(pid):
            raise ValueError("bad project id")
        return self.projects_dir / pid

    def get(self, pid: str) -> dict | None:
        if not PID_RE.match(pid):
            return None
        return self._read(self.dir(pid) / "project.json")

    def all(self) -> list[dict]:
        out = []
        with self.lock:
            for d in self.projects_dir.iterdir():
                p = self._read(d / "project.json") if PID_RE.match(d.name) else None
                if p:
                    out.append(p)
        return sorted(out, key=lambda p: p.get("created", 0), reverse=True)

    def create(self, *, title: str, source: str | None, url: str | None, settings: dict,
               export: dict) -> dict:
        pid = uuid.uuid4().hex[:10]
        p = {
            "id": pid, "title": title or "Untitled video", "source": source, "source_url": url,
            "created": time.time(), "status": "queued", "stage": "queued", "progress": 0.0,
            "message": "Waiting to start...", "error": "", "duration": 0, "settings": settings,
            "export": export, "clips": [],
        }
        self.dir(pid).mkdir(parents=True, exist_ok=True)
        self._write(self.dir(pid) / "project.json", p)
        return p

    def update(self, pid: str, fn) -> dict | None:
        """Load, apply fn(project), save. Returns the project, or None if it no longer exists."""
        with self.lock:
            p = self.get(pid)
            if p is None:
                return None
            fn(p)
            self._write(self.dir(pid) / "project.json", p)
            return p

    def delete(self, pid: str) -> None:
        with self.lock:
            shutil.rmtree(self.dir(pid), ignore_errors=True)
