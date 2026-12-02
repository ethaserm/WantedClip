"""On-disk storage for the app: settings and projects. Everything lives in ~/WantedClip."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from ..presets import CAPTION_STYLES, FORMATS, LENGTHS, REFRAMES, RESOLUTIONS, TIGHTEN, WHISPER, ZOOMS  # noqa: F401
from ..presets import AUTO_MUSICS, BACKDROPS, ENDINGS, FADES, GRADES, SOUNDS, TITLE_MODES  # noqa: E402,F401

MUSIC_DUCKS = ("off", "gentle", "strong")        # whether the music is pressed down while someone speaks: never, a little, a lot

PID_RE = re.compile(r"^[0-9a-f]{10}$")

LLMS = ("auto", "groq", "none")

DEFAULTS = {
    "whisper": "base", "llm": "auto", "language": "", "translate": True, "vocabulary": "", "base_tags": "gta 6, gta vi, grand theft auto 6, rockstar games, gta 6 trailer", "length": "medium", "n": 5,
    "caption_style": "pop", "reframe": "auto", "hook": True, "auto_render": True, "res": "1080",
    "format": "vertical", "tighten": "off", "zoom": "off", "backdrop": "black", "grade": "off", "fade": "off", "ending": "loop", "sound": "keep", "auto_music": "auto", "title_mode": "video", "end_text": "", "normalize": False, "music": False, "music_track": "", "music_volume": 20, "cookies_browser": "", "export_folder": "", "export_subfolder": "", "export_day_start": "", "pick": "auto",
    "autoclip_folder": "", "autoclip_keep": 8, "ignore_certs": False, "credit_line": True, "hw_encode": True, "music_duck": "strong",
    "remote_access": False, "remote_pw": "", "watermark_text": "", "watermark_pos": "top-right",
    "outro": "off", "outro_title": "", "outro_name": "", "outro_line": "", "outro_seconds": 3.0, "outro_file": "", "outro_rev": 0, "outro_file_name": "",
    "stream_format": {"reframe": "facecam", "title_mode": "hook", "backdrop": "blur"},
    "groq_key": "", "update_token": "", "update_auto": True,
}


def default_home() -> Path:
    from ..home import default_home as home
    return home()


def export_subfolder_name(settings: dict, today=None) -> str:
    """The folder inside the export folder for today's clips: "" (none), the date ("2026-11-11"), or the plan day
    counted from a start date ("Day 03", where the start date itself is "Day 01")."""
    import datetime
    today = today or datetime.date.today()
    mode = settings.get("export_subfolder") or ""
    if mode == "date":
        return today.isoformat()
    if mode == "day":
        try:
            start = datetime.date.fromisoformat(str(settings.get("export_day_start") or ""))
        except ValueError:
            return today.isoformat()
        return f"Day {max(1, (today - start).days + 1):02d}"
    return ""


def screen_title(export: dict, project_title: str, clip: dict | None = None) -> str:
    """The text shown for the whole clip: the clip's own on-screen title if you typed one, else the video's short name
    (when the project shows that), or "" when the hook line is used instead."""
    own = str((clip or {}).get("screen_text") or "").strip()
    if own:
        return own
    if (export.get("title_mode") or "hook") != "video":
        return ""
    from ..titles import video_label
    return video_label(project_title)


SONG_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def user_songs(brand: dict | None) -> list[dict]:
    """The songs you added (oldest first). A track added before there was a library (only brand["music"]) counts as one of them."""
    brand = brand or {}
    out = [s for s in (brand.get("songs") or []) if isinstance(s, dict) and SONG_ID.fullmatch(str(s.get("id") or "")) and s.get("file")]
    m = brand.get("music")
    if isinstance(m, dict) and m.get("file") and not m.get("builtin") and not any(s["file"] == m["file"] for s in out):
        out.insert(0, {**m, "id": m.get("id") or f"m{m.get('rev', 0)}"})
    return out


def builtin_songs() -> list[dict]:
    """The music the app makes itself (see automusic.py): always there, nothing to download, nothing copyrighted."""
    from ..automusic import LENGTH, PRESETS, VERSION
    return [{"id": f"p-{k}", "file": f"presets/auto_{k}_v{VERSION}.wav", "name": name, "about": about, "duration": LENGTH[k], "rev": f"{k}{VERSION}", "builtin": True}
            for k, (name, about) in PRESETS.items()]


def songs(brand: dict | None) -> list[dict]:
    """Every song a project can play: the ones you added, then the built-in ones."""
    return user_songs(brand) + builtin_songs()


def song_file(brand_dir: Path, song: dict | None) -> Path | None:
    """The sound file of a song (a built-in one is made now if it is not there yet), or None when it is gone."""
    if not song:
        return None
    if song.get("builtin"):
        from ..automusic import ensure_track
        return ensure_track(Path(brand_dir) / "presets", str(song["id"])[2:])
    f = Path(brand_dir) / str(song["file"])
    return f if f.is_file() else None


def pick_song(brand: dict | None, export: dict | None = None) -> dict:
    """The song a project plays: the one it chose, else the default one, else the first of your songs (or the first built-in one)."""
    library = songs(brand)
    want = str((export or {}).get("music_track") or "")
    for s in library:
        if want and s["id"] == want:
            return s
    default = (brand or {}).get("music")
    for s in library:
        if isinstance(default, dict) and s["file"] == default.get("file"):
            return s
    return library[0]


def clip_song(brand: dict | None, export: dict | None, clip: dict | None) -> dict | None:
    """The song that plays on one clip: the one chosen for that clip (it plays even when the project's music is off), none when the clip says "none",
    otherwise the project's own song (when its music is on)."""
    want = str((clip or {}).get("music_track") or "")
    if want == "none":
        return None
    if want:
        for s in songs(brand):
            if s["id"] == want:
                return s                                        # (a song that was deleted since: the clip follows the project again)
    return pick_song(brand, export) if (export or {}).get("music") else None


def render_signature(clip: dict, export: dict, brand: dict | None = None, title_text: str = "", mark: tuple | None = None, campaign: dict | None = None, outro=None) -> dict:
    """What a rendered file was made from. If this changes, the clip needs re-exporting.

    Newer options only appear when they differ from the default, so clips exported by an older
    version are not wrongly flagged as edited."""
    sig = {
        "start": round(float(clip["start"]), 2), "end": round(float(clip["end"]), 2),
        "hook": (clip.get("hook") or "") if export.get("hook") else "",
        "style": export.get("caption_style"), "reframe": clip.get("reframe") or export.get("reframe"), "res": export.get("res"),
    }
    if (export.get("format") or "vertical") != "vertical":
        sig["format"] = export["format"]
    if title_text and export.get("hook"):
        sig["video_title"] = title_text
    if outro:                                                         # an end card changes the video (see outro.py)
        sig["outro"] = outro
    if (export.get("tighten") or "off") != "off":
        sig["tighten"] = export["tighten"]
    if (export.get("backdrop") or "black") != "black":
        sig["backdrop"] = export["backdrop"]
    if (export.get("zoom") or "off") != "off":
        sig["zoom"] = export["zoom"]
    for k in ("grade", "fade", "ending", "sound"):
        v = export.get(k) or "off"
        if k == "ending":
            v = {"card": "off", "both": "loop"}.get(v, v)             # the end card is gone: only the loop is left
        if v != "off":
            sig[k] = v
    brand = brand or {}
    from ..brand import render_relevant
    look = render_relevant(export.get("brand"))
    if look:
        sig["brand"] = look
        if look.get("logo") and brand.get("logo"):          # a different logo image means a different video
            sig["logo_rev"] = brand["logo"].get("rev")
    from .. import campaigns
    camp = campaigns.signature(campaign)                       # a campaign banner (picture, corner, size, strength) is part of the video
    if camp:
        sig["campaign"] = camp
    if export.get("normalize"):
        sig["normalize"] = True
    song = clip_song(brand, export, clip)
    if song:                                                # a different song or volume means a different video
        sig["music"] = [int(export.get("music_volume", 20)), song.get("rev")]
        if song.get("id") != (pick_song(brand, export) or {}).get("id") or not export.get("music"):
            sig["music"].append(song.get("id"))                 # a song chosen for this clip alone
        if (export.get("music_duck") or "strong") != "strong":
            sig["music"].append(export["music_duck"])           # changed from the usual full duck
    if export.get("sound") == "off" and not song and clip.get("music_track") != "none":           # the built-in music, when it is what plays
        from ..automusic import VERSION, pick_style
        style = pick_style(export.get("auto_music", "auto"), float(clip.get("score") or 0))
        if style:
            sig["auto_music"] = [style, VERSION]
    from .. import watermark
    words, corner = mark if mark is not None else watermark.effective()
    if words:                                                # the mark you typed, where you put it, or the app's own: changing any of it changes the video
        sig["mark"] = words if corner == "top-right" else [words, corner]
    if export.get("design"):
        sig["design"] = export["design"]
    if export.get("layout"):                                   # a panel moved or resized in the Editor means a different video
        sig["layout"] = export["layout"]
    if clip.get("framing"):                                    # this clip's own panel moves and zooms (Editor, "only this clip")
        sig["framing"] = clip["framing"]
    if clip.get("sfx"):                                        # a sound effect added or moved means a different video
        sig["sfx"] = [[e.get("name"), e.get("at"), e.get("vol")] for e in clip["sfx"]]
    if clip.get("words_override") is not None:
        from ..transcript_edit import fingerprint
        sig["captions"] = fingerprint(clip["words_override"])
    return sig


class Store:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root else default_home()
        self.projects_dir = self.root / "projects"
        self.brand_dir = self.root / "brand"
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

    # -- brand kit: the music track, logo and saved looks that are shared by all projects
    def brand(self) -> dict:
        return self._read(self.brand_dir / "brand.json") or {}

    def update_brand(self, fn) -> dict:
        with self.lock:
            data = self.brand()
            fn(data)
            self.brand_dir.mkdir(parents=True, exist_ok=True)
            self._write(self.brand_dir / "brand.json", data)
            return data

    # -- campaigns: banner pictures and posting rules, shared by all projects
    def campaigns(self) -> list[dict]:
        items = (self._read(self.brand_dir / "campaigns.json") or {}).get("items")
        return [c for c in items if isinstance(c, dict) and c.get("id")] if isinstance(items, list) else []

    def update_campaigns(self, fn) -> list[dict]:
        with self.lock:
            items = self.campaigns()
            fn(items)
            self.brand_dir.mkdir(parents=True, exist_ok=True)
            self._write(self.brand_dir / "campaigns.json", {"items": items})
            return items

    # -- settings
    def _saved(self) -> dict:
        data = self._read(self.root / "settings.json") or {}
        return {k: v for k, v in data.items() if k in DEFAULTS}

    def settings(self) -> dict:
        saved = self._saved()
        merged = {**DEFAULTS, **saved}
        # A hosted copy can be given its Groq key as a secret (GROQ_API_KEY) instead of typing it in.
        env_key = os.environ.get("GROQ_API_KEY", "").strip()
        if env_key and not merged["groq_key"]:
            merged["groq_key"] = env_key
            if "llm" not in saved:
                merged["llm"] = "groq"
        if merged.get("ending") in ("card", "both"):                      # the end card ("watch the full trailer") was removed: keep only the loop
            merged["ending"] = "loop" if merged["ending"] == "both" else "off"
        merged["end_text"] = ""
        # hosted copies can pick their own defaults (e.g. 720p exports, a bigger speech model on a GPU)
        for env_name, key, allowed in (("WANTEDCLIP_DEFAULT_RES", "res", RESOLUTIONS),
                                       ("WANTEDCLIP_DEFAULT_WHISPER", "whisper", WHISPER)):
            value = os.environ.get(env_name, "")
            if value in allowed and key not in saved:
                merged[key] = value
        return merged

    def save_settings(self, patch: dict) -> dict:
        with self.lock:
            saved = self._saved()  # only what was really saved, so an env-provided key never lands on disk
            saved.update({k: v for k, v in patch.items() if k in DEFAULTS})
            self._write(self.root / "settings.json", saved)
            return self.settings()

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
            src = (self.get(pid) or {}).get("source")
            shutil.rmtree(self.dir(pid), ignore_errors=True)
            self._drop_recording(src)

    def _drop_recording(self, src) -> None:
        """A stream project's recording lives in <home>/streams/..., outside the project folder, so deleting the project has to
        remove it too, or the disk fills up with recordings nobody can see any more. Files anywhere else are never touched."""
        try:
            f = Path(src).resolve() if src else None
            streams = (self.root / "streams").resolve()
            if f is None or streams not in f.parents:
                return
            for name in {f.name, "stream.ts", "stream.mp4", "ffmpeg.log", "past.mp4", "past.mkv", "past_ytdlp.log", "moments.txt", "moments.csv"}:
                try:
                    (f.parent / name).unlink()
                except OSError:
                    pass
            for sub in (f.parent / "chat",):
                shutil.rmtree(sub, ignore_errors=True)
            for d in (f.parent, f.parent.parent):                   # the part folder, then the watch folder, once they are empty
                if streams in d.parents:
                    try:
                        d.rmdir()
                    except OSError:
                        pass
        except (OSError, ValueError):
            pass
