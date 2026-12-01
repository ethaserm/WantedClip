"""The video editor's storage and background work: edits on disk, videos added to them, a preview copy when a browser can't play the original,
a strip of small pictures for the timeline, and the export.

Layout on disk (inside the app's own folder):  edits/<id>/edit.json, edits/<id>/media/..., edits/<id>/exports/<name>.mp4
Only videos the app copied in (a clip of the app, an upload) live in the edit's folder and are deleted with it; a video chosen on this computer or taken
from the downloads is used where it is and is never touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .. import editcaptions, editdoc, editrender
from ..media import _ffmpeg_info, probe

PLAY_EXT = (".mp4", ".m4v", ".mov", ".webm")             # containers a browser plays
PLAY_VIDEO = ("h264", "vp8", "vp9", "av1")
PLAY_AUDIO = ("aac", "mp3", "opus", "vorbis")
VIDEO_EXT = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".flv", ".wmv", ".mpg", ".mpeg", ".ts", ".m2ts", ".3gp")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")           # pictures and stickers
MAX_PICTURE = 2000                                                  # the longest side kept, pixels
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".webm", ".wma", ".mka")
PLAY_AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac")      # sound files a browser plays as they are
MAX_AUDIO_BYTES = 80 * 1024 * 1024
STRIP_H = 64
MAX_EDITS = 200


class EditError(Exception):
    """Something to tell the user in plain words."""


def browser_can_play(path) -> bool:
    """True when a browser plays this file as it is (an mp4/mov/webm with H.264, VP8/9 or AV1 and ordinary sound)."""
    if Path(path).suffix.lower() not in PLAY_EXT:
        return False
    info = _ffmpeg_info(path)
    if not info or not info.get("video"):
        return False
    v = re.search(r"Video:\s*(\w+)", info["video"])
    if not v or v.group(1).lower() not in PLAY_VIDEO:
        return False
    audio = [ln for ln in (info.get("text") or "").splitlines() if ": Audio:" in ln]
    return all((re.search(r"Audio:\s*(\w+)", ln) or [None, ""])[1].lower() in PLAY_AUDIO for ln in audio)


def make_strip(src, duration: float, dest) -> dict | None:
    """One picture made of small frames side by side, evenly spread over the video: {"n": frames, "w": width of one, "h": height}. None if it failed."""
    import cv2
    import numpy as np
    n = int(max(8, min(40, duration / 2 + 1)))
    tiles = []
    for k in range(n):
        t = (k + 0.5) * duration / n
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", f"scale=-2:{STRIP_H}", "-q:v", "5",
                            "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, timeout=60)
        img = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR) if r.stdout else None
        tiles.append(img)
    good = [t for t in tiles if t is not None]
    if not good:
        return None
    w = good[0].shape[1]
    tiles = [t if t is not None and t.shape[1] == w else (good[min(i, len(good) - 1)] if t is None else cv2.resize(t, (w, STRIP_H))) for i, t in enumerate(tiles)]
    ok, jpg = cv2.imencode(".jpg", np.hstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 70])
    if not ok:
        return None
    Path(dest).write_bytes(jpg.tobytes())
    return {"n": n, "w": int(w), "h": STRIP_H}


def audio_seconds(path) -> float:
    """How long a sound file plays, read by ffmpeg (0 when it can't tell, which a recording made by a browser often can't)."""
    info = _ffmpeg_info(path)
    return float(info["duration"]) if info and info.get("has_audio") and info.get("duration") else 0.0


def make_sound_copy(src, dest) -> bool:
    """The sound of a file as a plain aac in an .m4a that every browser plays and whose length is known. True on success."""
    dest = Path(dest)
    tmp = dest.with_name(dest.stem + ".part.m4a")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(src), "-vn", "-c:a", "aac", "-b:a", "160k", str(tmp)], capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def make_wave(path, duration: float) -> list[int] | None:
    """The loudness of a sound along its length as small whole numbers 0..100 (about 20 a second), for drawing it on the timeline."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", "4000", "-f", "s16le", "-"], capture_output=True, timeout=300)
    data = np.frombuffer(r.stdout[: len(r.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768.0 if r.stdout else np.zeros(0, np.float32)
    if not len(data):
        return None
    n = int(max(20, min(4000, duration * 20)))
    edges = np.linspace(0, len(data), n + 1).astype(int)
    peaks = np.array([np.abs(data[a:b]).max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    top = float(peaks.max()) or 1.0
    return [int(round(v / top * 100)) for v in peaks]


def make_play_copy(src, dest, height: int = 540) -> bool:
    """A small H.264 + AAC mp4 of the whole video that any browser can play, for the preview. True on success."""
    dest = Path(dest)
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(src), "-vf", f"scale=-2:'min({height},ih)'", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "27", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def safe_file_name(name: str) -> str:
    return (re.sub(r"[^\w.\- ]+", "_", str(name or "")).strip(" ._")[:80] or "video")


class Edits:
    def __init__(self, home: Path):
        self.root = Path(home) / "edits"
        self.lock = threading.RLock()
        self.jobs: dict[str, dict] = {}                 # export jobs, by edit id
        self.cap_jobs: dict[str, dict] = {}             # jobs that listen to the speech for captions, by edit id

    # -- the documents
    def dir(self, eid: str) -> Path:
        if not editdoc.ID_RE.fullmatch(str(eid)):
            raise EditError("That edit does not exist.")
        return self.root / eid

    def _read(self, eid: str) -> dict | None:
        try:
            return json.loads((self.dir(eid) / "edit.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, EditError):
            return None

    def _write(self, doc: dict) -> None:
        d = self.dir(doc["id"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "edit.json.tmp"
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, d / "edit.json")

    def get(self, eid: str) -> dict:
        doc = self._read(eid)
        if doc is None:
            raise EditError("That edit does not exist (it may have been deleted).")
        return doc

    def all(self) -> list[dict]:
        out = []
        if self.root.is_dir():
            for d in self.root.iterdir():
                doc = self._read(d.name) if editdoc.ID_RE.fullmatch(d.name) else None
                if doc:
                    out.append(doc)
        return sorted(out, key=lambda x: x.get("updated", 0), reverse=True)

    def create(self, name: str = "New video") -> dict:
        with self.lock:
            if len(self.all()) >= MAX_EDITS:
                raise EditError(f"That is a lot of edits (the limit is {MAX_EDITS}). Delete some first.")
            doc = editdoc.new_doc(name)
            while self.dir(doc["id"]).exists():
                doc["id"] = editdoc.new_id()
            self._write(doc)
            return doc

    def save(self, eid: str, raw) -> dict:
        with self.lock:
            doc = editdoc.clean_doc(raw, self.get(eid))
            self._write(doc)
            return doc

    def delete(self, eid: str) -> None:
        with self.lock:
            job = self.jobs.pop(eid, None)
            self.cap_jobs.pop(eid, None)
            if job and job.get("cancel"):
                job["cancel"].set()
            shutil.rmtree(self.dir(eid), ignore_errors=True)

    def _change(self, eid: str, fn) -> dict:
        with self.lock:
            doc = self.get(eid)
            fn(doc)
            self._write(doc)
            return doc

    # -- videos added to an edit
    def add_media(self, eid: str, src, name: str, *, owned: bool) -> dict:
        """Register a video file in the edit: read it, remember what it is, and start the background work for the preview. Returns the medium (with its path)."""
        src = Path(src)
        if not src.is_file():
            raise EditError("That file was not found.")
        try:
            info = probe(str(src))
        except (RuntimeError, ValueError, OSError) as e:
            raise EditError("That doesn't look like a video the app can read.") from e
        if info.duration <= 0:
            raise EditError("That video has no length the app can read.")
        made: dict = {}

        def add(doc):
            mid = editdoc.new_media_id(doc)
            need_copy = not browser_can_play(src)
            doc["media"][mid] = editdoc.media_entry(mid, name or src.stem, str(src), owned=owned, duration=info.duration, width=info.width, height=info.height,
                                                    fps=info.fps, audio=info.has_audio, proxy="pending" if need_copy else "")
            made.update(doc["media"][mid])
        self._change(eid, add)
        threading.Thread(target=self._prepare, args=(eid, made["id"]), daemon=True).start()
        return made

    def add_image(self, eid: str, src, name: str) -> dict:
        """Add a picture (or a sticker) to the edit. It is read, made no bigger than it needs to be and kept as a png in the edit's own folder. Returns the medium."""
        import cv2
        import numpy as np
        src = Path(src)
        try:
            img = cv2.imdecode(np.fromfile(str(src), np.uint8), cv2.IMREAD_UNCHANGED)
        except (OSError, ValueError):
            img = None
        if img is None or img.ndim < 2 or min(img.shape[:2]) < 8:
            raise EditError("That doesn't look like a picture the app can read (use png, jpg or webp).")
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
        elif img.shape[2] == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
        if img.dtype != np.uint8:
            img = cv2.convertScaleAbs(img, alpha=255.0 / np.iinfo(img.dtype).max) if np.issubdtype(img.dtype, np.integer) else img.astype(np.uint8)
        if max(img.shape[:2]) > MAX_PICTURE:
            f = MAX_PICTURE / max(img.shape[:2])
            img = cv2.resize(img, (max(8, int(img.shape[1] * f)), max(8, int(img.shape[0] * f))), interpolation=cv2.INTER_AREA)
        ok, png = cv2.imencode(".png", img)
        if not ok:
            raise EditError("Couldn't use that picture.")
        folder = self.dir(eid) / "media"
        folder.mkdir(parents=True, exist_ok=True)
        made: dict = {}

        def add(doc):
            mid = editdoc.new_media_id(doc)
            dest = folder / f"{mid}_img.png"
            dest.write_bytes(png.tobytes())
            doc["media"][mid] = editdoc.media_entry(mid, name or src.stem, str(dest), owned=True, duration=0, width=img.shape[1], height=img.shape[0], fps=0, audio=False, kind="image")
            made.update(doc["media"][mid])
        self._change(eid, add)
        return made

    def add_audio(self, eid: str, src, name: str, *, move: bool = False) -> dict:
        """Add a sound (a song, an effect, an upload, a voice-over) to the edit. It is kept in the edit's own folder (so changing the Music page later never
        breaks an edit); a file a browser can't play, or one whose length is unknown (a recording), is turned into an .m4a first. Returns the medium."""
        src = Path(src)
        if not src.is_file():
            raise EditError("That sound was not found.")
        ext = src.suffix.lower()
        if ext not in AUDIO_EXT and ext not in VIDEO_EXT:
            raise EditError("Use a sound file (mp3, wav, m4a, ogg, flac...).")
        folder = self.dir(eid) / "media"
        folder.mkdir(parents=True, exist_ok=True)
        made: dict = {}

        def add(doc):
            mid = editdoc.new_media_id(doc)
            dest = folder / f"{mid}_sound{ext if ext in PLAY_AUDIO_EXT else '.m4a'}"
            seconds = audio_seconds(src) if ext in PLAY_AUDIO_EXT else 0.0
            if ext in PLAY_AUDIO_EXT and seconds > 0:
                (shutil.move if move else shutil.copy2)(str(src), str(dest))
            else:
                if not make_sound_copy(src, dest):
                    raise EditError("That doesn't look like a sound the app can read.")
                if move:
                    src.unlink(missing_ok=True)
                seconds = audio_seconds(dest)
            if seconds <= 0:
                dest.unlink(missing_ok=True)
                raise EditError("That sound has no length the app can read.")
            doc["media"][mid] = editdoc.media_entry(mid, name or src.stem, str(dest), owned=True, duration=seconds, width=0, height=0, fps=0, audio=True, kind="audio")
            made.update(doc["media"][mid])
        self._change(eid, add)
        threading.Thread(target=self._wave, args=(eid, made["id"]), daemon=True).start()
        return made

    def _wave(self, eid: str, mid: str) -> None:
        try:
            m = self.get(eid)["media"].get(mid)
            got = make_wave(m["path"], m["duration"]) if m else None
            if got:
                self._change(eid, lambda d: d["media"][mid].update(wave=got) if mid in d["media"] else None)
        except (EditError, OSError, subprocess.SubprocessError, ValueError):
            pass                                                              # the drawing of the sound is nice to have

    def _prepare(self, eid: str, mid: str) -> None:
        """In the background: a preview copy when a browser can't play the original, then the strip of small pictures."""
        try:
            doc = self.get(eid)
            m = doc["media"].get(mid)
            if not m:
                return
            folder = self.dir(eid) / "media"
            folder.mkdir(parents=True, exist_ok=True)
            if m["proxy"] == "pending":
                play = folder / f"{mid}_play.mp4"
                ok = make_play_copy(m["path"], play)

                def done(d):
                    if mid in d["media"]:
                        d["media"][mid].update(play=play.name if ok else "", proxy="ready" if ok else "error")
                self._change(eid, done)
            strip = folder / f"{mid}_strip.jpg"
            got = make_strip(m["path"], m["duration"], strip)
            self._change(eid, lambda d: d["media"][mid].update(strip=got) if mid in d["media"] and got else None)
        except (EditError, OSError, subprocess.SubprocessError, ValueError):
            pass                                                              # the preview and the strip are nice to have; the edit works without them

    def remove_media(self, eid: str, mid: str) -> dict:
        removed: dict = {}

        def drop(doc):
            m = doc["media"].pop(mid, None)
            if m:
                removed.update(m)
            doc["main"] = [p for p in doc["main"] if p["media"] != mid]
            doc["overlays"] = [o for o in doc.get("overlays", []) if o.get("media") != mid]
            doc["audio"] = [a for a in doc.get("audio", []) if a.get("media") != mid]
        doc = self._change(eid, drop)
        if removed:
            folder = self.dir(eid) / "media"
            for f in (removed.get("play"), f"{mid}_strip.jpg"):
                if f:
                    (folder / f).unlink(missing_ok=True)
            if removed.get("owned"):
                p = Path(removed["path"])
                if p.parent.resolve() == folder.resolve():
                    p.unlink(missing_ok=True)
        return doc

    def media_path(self, eid: str, mid: str) -> Path:
        """The file the preview plays: the copy made for the browser when there is one, otherwise the video itself."""
        m = self.get(eid)["media"].get(mid)
        if not m:
            raise EditError("That video is not in this edit.")
        if m.get("play"):
            f = self.dir(eid) / "media" / m["play"]
            if f.is_file():
                return f
        if m.get("proxy") == "pending":
            raise EditError("The preview of this video is still being made. Wait a moment.")
        f = Path(m["path"])
        if not f.is_file():
            raise EditError("That video is not on this computer any more.")
        return f

    def strip_path(self, eid: str, mid: str) -> Path | None:
        f = self.dir(eid) / "media" / f"{mid}_strip.jpg"
        return f if editdoc.MEDIA_RE.fullmatch(mid) and f.is_file() else None

    def store_upload(self, eid: str, name: str, read_into) -> Path:
        """A place for an uploaded file inside the edit's folder; read_into(file object) fills it."""
        self.get(eid)
        folder = self.dir(eid) / "media"
        folder.mkdir(parents=True, exist_ok=True)
        ext = Path(name).suffix.lower()
        dest = folder / f"up_{int(time.time() * 1000)}{ext if ext in VIDEO_EXT + IMAGE_EXT + AUDIO_EXT else '.mp4'}"
        with open(dest, "wb") as fh:
            read_into(fh)
        return dest

    # -- captions: listen to the sound of the timeline and write what is said
    def captions_status(self, eid: str) -> dict:
        job = self.cap_jobs.get(eid)
        return {k: job[k] for k in ("state", "message", "words") if k in job} if job else {"state": "none"}

    def start_captions(self, eid: str, *, model: str = "small", language: str | None = None, device: str = "auto", translate: bool = False, hints: str = "",
                       transcribe_fn=None) -> dict:
        """Listen to the sound of the clips on the timeline in the background and put what is said on the timeline as caption lines.
        The look of the captions (style, fonts, colours) is kept; the lines are replaced."""
        with self.lock:
            doc = self.get(eid)
            if self.cap_jobs.get(eid, {}).get("state") == "running":
                raise EditError("The speech is already being listened to.")
            if not doc["main"]:
                raise EditError("Add a clip to the timeline first, then make the captions.")
            job = {"state": "running", "message": "Getting the sound ready...", "words": 0}
            self.cap_jobs[eid] = job

        def run():
            wav = self.dir(eid) / "captions_listen.wav"
            try:
                total = editrender.speech_wav(doc, wav)
                job["message"] = "Listening to the speech (the first time the speech model is downloaded, which takes a little longer)..."
                fn = transcribe_fn
                if fn is None:
                    from ..transcribe import transcribe as fn
                result = fn(str(wav), model, language, device, lambda *_: None, hints=hints, **({"translate": True} if translate else {}))
                from . import clipasr
                words = clipasr.tidy(result.get("words", []), total)
                lines = editcaptions.lines_from_words(words)
                if not lines:
                    job.update(state="error", message="No speech was heard. Captions need someone talking in the clips.")
                    return

                def put(d):
                    old = d.get("captions") or {}
                    d["captions"] = editcaptions.clean_captions({**old, "on": True, "lines": lines})
                self._change(eid, put)
                job.update(state="done", message="Done.", words=len(words))
            except (SystemExit, Exception) as e:  # noqa: BLE001 - tell the user in plain words, never lose the thread silently
                job.update(state="error", message=str(e) if isinstance(e, (editrender.ExportError, EditError)) else f"Could not make the captions: {str(e)[:300]}")
            finally:
                wav.unlink(missing_ok=True)
        threading.Thread(target=run, daemon=True).start()
        return self.captions_status(eid)

    def set_panels(self, eid: str, mid: str, panels: dict | None) -> None:
        """Where the camera and the gameplay sit in this video (see Handler._clip_panels); nothing when it has no two panels."""
        def put(d):
            if mid in d["media"]:
                if panels:
                    d["media"][mid]["panels"] = panels
                else:
                    d["media"][mid].pop("panels", None)
        self._change(eid, put)

    def set_origin(self, eid: str, mid: str, origin: dict | None) -> None:
        """Which clip of the app (and which part of its recording) this video was made from, so its camera and gameplay can be framed again from the recording."""
        def put(d):
            if mid in d["media"]:
                if origin:
                    d["media"][mid]["origin"] = origin
                else:
                    d["media"][mid].pop("origin", None)
        self._change(eid, put)

    def remember_campaign(self, eid: str, cid: str) -> None:
        """The campaign of the first clip put in this edit ("" = none): what the finished video is posted for. Later clips do not change it."""
        def put(d):
            if "campaign" not in d:
                d["campaign"] = cid
        self._change(eid, put)

    def remember_sent(self, eid: str, pid: str) -> None:
        """Note which project got this edit's finished video, so sending again updates it instead of making a second one."""
        self._change(eid, lambda d: d.update(sent={"pid": pid}))

    # -- export
    def export_status(self, eid: str) -> dict:
        job = self.jobs.get(eid)
        if not job:
            return {"state": "none"}
        return {k: job[k] for k in ("state", "pct", "message", "file", "seconds", "saved_to") if k in job}

    def start_export(self, eid: str, copy_to=None) -> dict:
        """Start making the video in the background. copy_to(path) (optional) is called with the finished file and returns where a copy was saved."""
        with self.lock:
            doc = self.get(eid)
            if self.jobs.get(eid, {}).get("state") == "running":
                raise EditError("This edit is already being exported.")
            try:
                editrender.build(doc, "x.mp4")                                # fails now (with a plain message) when there is nothing to export or a file is gone
            except editrender.ExportError as e:
                raise EditError(str(e)) from e
            out = self.dir(eid) / "exports" / f"{safe_file_name(doc['name'])}.mp4"
            job = {"state": "running", "pct": 0.0, "message": "Exporting...", "file": "", "seconds": editdoc.duration(doc), "saved_to": "", "cancel": threading.Event()}
            self.jobs[eid] = job

        def run():
            try:
                notes: list = []
                editrender.export(doc, out, on_progress=lambda f: job.update(pct=float(f)), cancel=job["cancel"], notes=notes)
                saved = ""
                if copy_to:
                    try:
                        saved = copy_to(out) or ""
                    except OSError as e:
                        job["message"] = f"Exported, but the copy to your export folder failed: {e}"
                job.update(state="done", pct=1.0, file=out.name, saved_to=saved)
                if not job["message"].startswith("Exported, but"):
                    job["message"] = " ".join(["Done."] + notes)
            except editrender.ExportError as e:
                job.update(state="error" if str(e) != "Cancelled." else "cancelled", message=str(e))
            except Exception as e:  # noqa: BLE001 - tell the user, never crash the thread silently
                job.update(state="error", message=f"The export failed: {e}")
        threading.Thread(target=run, daemon=True).start()
        return self.export_status(eid)

    def cancel_export(self, eid: str) -> None:
        job = self.jobs.get(eid)
        if job and job.get("state") == "running":
            job["cancel"].set()

    def export_file(self, eid: str) -> Path:
        job = self.jobs.get(eid) or {}
        f = self.dir(eid) / "exports" / (job.get("file") or "-")
        if job.get("state") != "done" or not f.is_file():
            raise EditError("This edit has not been exported yet.")
        return f
