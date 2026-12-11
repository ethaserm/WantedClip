"""Web server for the WantedClip app.

By default it only answers to this computer. Started on a public address (the website version) it
refuses to run without a password (APP_PASSWORD) and requires a login for everything.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import hmac
import importlib.util
import json
import mimetypes
import os
import re
import secrets
import socket
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import __version__, media
from ..highlights import Clip, build_units, fmt_ts
from ..llm import LLMError, OllamaLLM, make_llm
from ..brand import clean_brand
from .. import account as account_mod, campaigns, editdoc, hwenc, overlay, promo, revoked as revoked_codes
from .. import stats as stats_mod
from ..captions import CAPTION_FONTS, DEFAULT_HOOK_STYLE, HOOK_STYLES, SIZE_SCALE, STYLES, clean_design
from ..layout import LIMITS as LAYOUT_LIMITS, clean_layout
from ..presets import output_size
from ..preview import render_preview
from .. import preview as preview_mod
from .. import notes, ytupload
from . import musicfetch
from .edits import AUDIO_EXT as EDIT_AUDIO_EXT, Edits, EditError, IMAGE_EXT as EDIT_IMAGE_EXT, MAX_AUDIO_BYTES, VIDEO_EXT as EDIT_VIDEO_EXT
from .. import updater as updater_mod
from ..posttext import PLATFORMS, clean_description, clean_hashtags, clean_tags, clean_title, rule_based_post, write_post_text_with_fallbacks, FALLBACK_MODELS
from ..titles import clip_text, make_hook, make_title, polish_text
from ..transcript_edit import in_range, merge_override, retime_words, words_text
from ..moments import moment_around, search_words
from ..media import ffmpeg_has_filter, grab_frame, make_clip_preview, make_thumb, probe, probe_audio
from ..subtitles import build_cues, to_srt, to_vtt
from ..tighten import caption_timeline
from . import addons, jobs
from . import radar as radar_mod
from . import streamerlook as streamerlook_mod
from . import selfcheck
from .. import newffmpeg
from .. import licence as licence_mod
from .. import outro as outro_mod
from .. import power as power_mod
from ..keepawake import KeepAwake
from .. import sfx as sfx_mod
from . import streams as streams_mod
from .fetcher import Fetcher, QUALITIES
from .ytauth import RUNTIMES, find_runtime
from .jobs import friendly as _jobs_friendly
from .store import AUTO_MUSICS, BACKDROPS, ENDINGS, FADES, GRADES, MUSIC_DUCKS, SOUNDS, TITLE_MODES, export_subfolder_name
from .store import (CAPTION_STYLES, DEFAULTS, FORMATS, LENGTHS, LLMS, REFRAMES, RESOLUTIONS, TIGHTEN, WHISPER, ZOOMS,
                    SONG_ID, Store, pick_song, render_signature, screen_title, song_file, songs, user_songs)

STATIC = Path(__file__).parent / "static"
PID = r"([0-9a-f]{10})"
MAX_JSON = 1_000_000
EXPORT_KEYS = ("campaign", "caption_style", "reframe", "hook", "res", "format", "tighten", "zoom", "backdrop", "grade", "fade", "ending", "end_text", "title_mode", "sound", "auto_music", "normalize", "music", "music_track", "music_volume", "music_duck")
MAX_CLIPS = 60
PICKS = ("auto", "text", "action")
COOKIE_BROWSERS = ("", "chrome", "edge", "firefox", "brave", "opera", "vivaldi")
MUSIC_TYPES = (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".oga", ".flac", ".opus")
MAX_MUSIC = 60 * 1024 * 1024
SOUND_FROM_VIDEO = (".mp4", ".mkv", ".mov", ".webm", ".m4v", ".avi", ".flv", ".ts")        # a video's sound can be a song too (the whole sound is taken out)
MAX_MUSIC_VIDEO = 2 * 1024 * 1024 * 1024
MAX_SONGS = 40
LOGO_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_LOGO = 8 * 1024 * 1024
MAX_LOOKS = 30
LOOK_KEYS = ("caption_style", "reframe", "hook", "res", "format", "tighten", "zoom", "backdrop", "grade", "fade", "ending", "end_text", "title_mode", "sound", "auto_music", "normalize", "music", "music_track", "music_volume", "music_duck")


def _gpu_found() -> bool:
    """Is there an NVIDIA graphics card that speech recognition can use?"""
    from ..transcribe import _cuda_available
    return _cuda_available()


class ApiError(Exception):
    def __init__(self, code: int, message: str, extra: dict | None = None):
        super().__init__(message)
        self.code = code
        self.extra = extra or {}


# ---------------------------------------------------------------------------- app state

COOKIE = "foc_session"
SESSION_DAYS = 30
LOGIN_TRIES, LOGIN_WINDOW = 10, 300  # at most 10 wrong passwords per 5 minutes per address


class App:
    def __init__(self, store: Store | None = None, password: str | None = None, public: bool = False,
                 max_upload_mb: int | None = None, tools: bool = False, remote: bool = False):
        self.store = store or Store()
        self.manager = jobs.Manager(self.store)
        self.account = account_mod.Account(self.store.root, url="", key="") if public else account_mod.Account(self.store.root, version=__version__, status=self._account_facts)
        account_mod.set_current(self.account)
        if self.account.configured:
            self.account.run_forever()                                                           # checks the account when the app starts and every 20 minutes
        hwenc.set_mode("auto" if self.store.settings().get("hw_encode", True) else "off")
        if not public:
            revoked_codes.run_forever()                                                          # the list of codes the owner switched off (see revoked.py)
            threading.Thread(target=hwenc.detect, daemon=True, name="video-chip").start()      # looked for once, in the background, so the first export does not wait for it
        self.clip_preview_lock = threading.Lock()
        self.fetcher = Fetcher(self.store)
        self.edits = Edits(self.store.root)                  # the video editor's edits (your own computer only)
        self.streams = None if public and not tools else streams_mod.StreamWatches(self.store, self.manager)   # stream watches: your own computer only
        self.radar = radar_mod.Radar(self.store, self.streams) if self.streams is not None else None     # looks for big live streams (your own computer only)
        self.ffmpeg_fetch = newffmpeg.Fetch()                                  # downloads a newer ffmpeg when the computer only has a very old one
        self.stats = None if public else stats_mod.Stats(self.store)        # counts how the app is used, only after you said yes (and only once a form to send to is set up)
        self.streamer = streamerlook_mod.StreamerLook(self.store) if self.streams is not None else None     # looks a streamer up: live now, streamed lately, posted lately
        if self.streams is not None and self.radar is not None:
            self.streams.alert = self.radar.alert          # clips and problems reach your phone through the radar's phone name (ntfy)
        self.keepawake = KeepAwake(self._needs_awake)           # started by main(): keeps the computer awake while streams are watched
        self.updater = None if public else updater_mod.Updater(self.store)      # looks for a newer version on GitHub and installs it (the installed app only)
        self.youtube = ytupload.Account(self.store.root / "youtube")          # your channel's login: your own computer only, never in a zip
        self.uploads = ytupload.UploadQueue(self.youtube, on_done=self._youtube_saved)
        self.extensions: list[dict] = []          # filled in by make_server
        self.addon_routes: list = []              # routes added by this app's own add-ons (never shared between apps)
        self.token = secrets.token_urlsafe(16)
        self.password = password or None
        self.password_hashed = False                  # True when `password` is the salted hash saved by the Settings row (remote access), not the password itself
        self.public = bool(public)
        self.remote = bool(remote)                    # your own computer, also reachable from your phone and other devices, with a login: every feature stays
        self.port = 0
        # tools: a password-protected app on your OWN machine that you reach through a link (Colab): keep the website's
        # safety rules, but allow the Downloader and your private add-on tabs, which only you can reach
        self.tools = bool(tools)
        # 0 = no limit (your own computer); the website version caps uploads so the disk can't fill up
        self.max_upload = (max_upload_mb if max_upload_mb is not None else (4096 if public else 0)) * 1024 * 1024
        self._cookie_key = (os.environ.get("APP_SECRET") or secrets.token_hex(32)).encode()
        self._attempts: dict[str, list[float]] = {}
        self._attempts_lock = threading.Lock()
        self._status: tuple[float, dict] | None = None

    # -- login (only when a password is set)
    def make_session(self) -> str:
        expires = int(time.time()) + SESSION_DAYS * 86400
        sig = hmac.new(self._cookie_key, str(expires).encode(), "sha256").hexdigest()
        return f"{expires}.{sig}"

    def valid_session(self, value: str) -> bool:
        try:
            expires, sig = value.split(".", 1)
            good = hmac.new(self._cookie_key, expires.encode(), "sha256").hexdigest()
            return int(expires) > time.time() and hmac.compare_digest(sig, good)
        except (ValueError, AttributeError):
            return False

    def check_password(self, given: str) -> bool:
        if self.password and self.password_hashed:
            return check_hashed(given, self.password)
        return bool(self.password) and hmac.compare_digest(given.encode(), self.password.encode())

    def too_many_tries(self, who: str, record: bool = False) -> bool:
        now = time.time()
        with self._attempts_lock:
            recent = [t for t in self._attempts.get(who, []) if now - t < LOGIN_WINDOW]
            if record:
                recent.append(now)
            self._attempts[who] = recent
            return len(recent) >= LOGIN_TRIES

    # -- what the UI shows about this computer
    def status(self) -> dict:
        if self._status and time.time() - self._status[0] < 8:
            return self._status[1]
        ollama = {"ok": False, "model": None, "error": None}
        try:
            llm = OllamaLLM()
            llm.ensure_ready(timeout=1.5)
            ollama.update(ok=True, model=llm.model)
        except LLMError as e:
            ollama["error"] = str(e)
        data = {
            "version": __version__, "ffmpeg": shutil.which("ffmpeg") is not None,
            "js_runtime": next((n for n in RUNTIMES if find_runtime(n)), ""),      # what YouTube downloads need (deno, node, ...)
            "captions": shutil.which("ffmpeg") is not None and ffmpeg_has_filter("ass"),
            "ollama": ollama, "groq_key": bool(self.store.settings().get("groq_key")), "gpu": _gpu_found(),
            "cookies_browser": self.store.settings().get("cookies_browser", ""),
            "export_folder": self.store.settings().get("export_folder", ""),
            "export_subfolder": self.store.settings().get("export_subfolder", ""),
            "export_day_start": self.store.settings().get("export_day_start", ""),
            "autoclip_folder": self.store.settings().get("autoclip_folder", ""), "autoclip_keep": self.store.settings().get("autoclip_keep", 8),
            "ignore_certs": bool(self.store.settings().get("ignore_certs")),
            "hw_encode": bool(self.store.settings().get("hw_encode", True)), "video_chip": hwenc.status(),
            "stream_format": clean_stream_format(self.store.settings().get("stream_format")),
            "translate": bool(self.store.settings().get("translate", True)),
            "update": {"available": bool(self.updater and self.updater.available()), "version": (self.updater.public()["version"] if self.updater else ""),
                       "phase": self.updater.state["phase"] if self.updater else "idle"},
            "remote": self.remote,
            "home": "" if self.public else str(self.store.root), "public": self.public, "tools": self.tools, "streams": self.streams is not None,
            "chat_helper": importlib.util.find_spec("chat_downloader") is not None,
            "promo": promo.public(self.store.settings()), "mark_removed": False if self.public else not self._mark_on(),
            "code_switched_off": False if self.public else __import__("wantedclip.watermark", fromlist=["x"]).code_was_switched_off(),
            "plan": None if self.public else licence_mod.plan(),
            "outro": None if self.public else self.outro_public(),
            "account": self.account.state(),
            "stats": self.stats.state() if self.stats is not None and not self.account.configured else {"configured": False, "choice": None, "name": "", "ask": False},       # with accounts, the usage counts come from them
        }
        self._status = (time.time(), data)
        return data

    def _account_facts(self) -> dict:
        """What the owner's rule checks need, and nothing else: is the credit line on, is the watermark on, is a code in, which channel is connected."""
        from .. import watermark
        facts = {"credit_line": self.store.settings().get("credit_line", True) is not False, "mark_on": bool(watermark.active()),
                 "code": "friend" if watermark.has_friend_code() else "none", "os": "win" if sys.platform.startswith("win") else "mac" if sys.platform == "darwin" else "linux"}
        try:
            st = self.youtube.status()
            if st.get("connected"):
                facts["channel"] = str((st.get("channel") or {}).get("title") or "connected")
        except Exception:  # noqa: BLE001 - a fact that cannot be read is left out
            pass
        return facts

    def outro_public(self) -> dict:
        s = self.store.settings()
        has_file = bool(s.get("outro_file")) and (self.store.brand_dir / str(s.get("outro_file"))).is_file()
        return {"mode": s.get("outro") if s.get("outro") in outro_mod.MODES else "off", "title": s.get("outro_title") or "", "name": s.get("outro_name") or "", "line": s.get("outro_line") or "",
                "seconds": outro_mod.clean_seconds(s.get("outro_seconds")), "has_file": has_file, "file_name": s.get("outro_file_name") or "", "rev": s.get("outro_rev") or 0,
                "defaults": {"title": outro_mod.DEFAULT_TITLE, "name": outro_mod.DEFAULT_NAME, "line": outro_mod.DEFAULT_LINE}, "limit_mb": overlay.MAX_BYTES // (1024 * 1024),
                "types": list(outro_mod.VIDEO_TYPES)}

    @staticmethod
    def _mark_on() -> bool:
        from .. import watermark
        return watermark.active()

    def _needs_awake(self) -> bool:
        """True while a stream is being watched (or waited for), or the radar is switched on and looking."""
        try:
            return bool((self.streams is not None and self.streams.active_count() > 0)
                        or (self.radar is not None and self.radar.settings()["on"]))
        except Exception:  # noqa: BLE001
            return False

    def _youtube_saved(self, job: dict, video: dict) -> None:
        """A clip reached YouTube: remember where, so the clip shows it (and isn't uploaded twice by mistake)."""
        vid = job["video_id"]
        channel = (self.youtube.status().get("channel") or {}).get("title", "")

        def apply(q):
            for c in q["clips"]:
                if c.get("uid") == job["uid"]:
                    c["youtube"] = {"id": vid, "url": f"https://www.youtube.com/shorts/{vid}", "studio": f"https://studio.youtube.com/video/{vid}/edit",
                                    "privacy": job["privacy"], "asked": job["asked"], "restricted": job["restricted"],
                                    "publish_at": job["publish_at"], "uploaded": time.time(), "channel": channel, "sent": job.get("sent_text") or {}}
        self.store.update(job["pid"], apply)

    def writing_llm(self):
        """An AI for writing titles: Groq if a key is saved, otherwise a local Ollama. Raises LLMError."""
        key = self.store.settings().get("groq_key")
        if key:
            return make_llm("groq", api_key=key)
        try:
            llm = make_llm("ollama")
            llm.ensure_ready(timeout=3)
            return llm
        except LLMError:
            raise LLMError("No AI is set up yet. Add your Groq key in Settings (top right), then try again.")

    # -- shaping data for the browser
    def serialize(self, p: dict) -> dict:
        out = dict(p)
        exp = p.get("export", {})
        brand = self.store.brand()
        clips = []
        from .. import watermark
        mark = watermark.effective(self.store.settings().get("watermark_text"), self.store.settings().get("watermark_pos"))
        items = self.store.campaigns()
        for c in p.get("clips", []):
            c = dict(c)
            camp = campaigns.effective(c, exp, items)
            c["stale"] = bool(c.get("render") == "done" and c.get("rendered_with") != render_signature(c, exp, brand, screen_title(exp, p.get("title", ""), c), mark, camp, None if camp else outro_mod.signature(outro_mod.config(self.store.settings(), self.store.brand_dir), self.store.settings())))
            if p.get("edit"):
                c["stale"] = False                                          # made in the video editor: there is no original to export it from again
            c.pop("rendered_with", None)
            c["campaign_id"] = camp["id"] if camp else ""                  # the campaign it is really in ("" = not a campaign clip)
            if camp:
                c["checks"] = self.campaign_checks(p, c, camp)
                if isinstance(c.get("post"), dict) and c["post"]:           # text written before the campaign was chosen still shows (and copies) with its title words, lines and hashtags
                    shown = campaigns.apply_required(c["post"], camp)
                    c["post"] = {**c["post"], **{k: v for k, v in shown.items() if k in ("title", "description", "hashtags")}}
            c["captions_edited"] = c.pop("words_override", None) is not None
            c.pop("override_range", None)
            clips.append(c)
        out["clips"] = clips
        name = None
        if p.get("source"):
            f = Path(p["source"])
            name = f.name
            if f.parent == self.store.uploads_dir.resolve():  # drop the internal "ab12cd34_" prefix
                name = re.sub(r"^[0-9a-f]{8}_", "", name)
        out["source_name"] = name
        out.pop("source", None)
        return out

    def campaign_checks(self, p: dict, clip: dict, camp: dict) -> list[dict]:
        """The checklist of a clip in a campaign: the rules against the text that would be posted."""
        fields = ytupload.clip_fields(clip, p.get("title", ""), None, self.store.settings().get("base_tags", ""), streamer=_streamer_of(p))
        fields = campaigns.apply_required(fields, camp)
        return campaigns.checks(fields, clip, camp, clip.get("rules_done") or [],
                                exported_with_banner=clip.get("render") == "done" and not clip.get("stale"))

    def summary(self, p: dict) -> dict:
        clips = p.get("clips", [])
        from ..titles import video_label
        return {
            "stream": bool(p.get("stream")), "streamer": (video_label(p["title"]) or p["title"]) if p.get("stream") else "",
            "id": p["id"], "title": p["title"], "status": p["status"], "stage": p.get("stage"),
            "progress": p.get("progress", 0), "message": p.get("message", ""), "error": p.get("error", ""),
            "duration": p.get("duration", 0), "created": p.get("created", 0), "clips": len(clips),
            "exported": sum(1 for c in clips if c.get("render") == "done"),
            "best": max((c["score"] for c in clips), default=None),
            "thumb_start": clips[0]["start"] if clips else None,
        }


def clean_options(o: dict, base: dict) -> dict:
    """Validate what the browser sent; anything odd falls back to the saved default."""
    s = {k: v for k, v in base.items() if k not in ("groq_key", "remote_pw", "update_token")}
    for key, allowed in (("whisper", WHISPER), ("llm", LLMS), ("caption_style", CAPTION_STYLES),
                         ("reframe", REFRAMES), ("length", LENGTHS), ("res", RESOLUTIONS), ("format", FORMATS),
                         ("tighten", TIGHTEN), ("music_duck", MUSIC_DUCKS), ("zoom", ZOOMS), ("pick", PICKS), ("backdrop", BACKDROPS), ("grade", GRADES), ("fade", FADES), ("ending", ENDINGS), ("title_mode", TITLE_MODES), ("sound", SOUNDS), ("auto_music", AUTO_MUSICS)):
        if o.get(key) in allowed:
            s[key] = o[key]
    if isinstance(o.get("n"), (int, float)) and not isinstance(o.get("n"), bool):
        s["n"] = int(max(1, min(20, o["n"])))
    if isinstance(o.get("music_volume"), (int, float)) and not isinstance(o.get("music_volume"), bool):
        s["music_volume"] = int(max(5, min(60, o["music_volume"])))
    for key in ("hook", "auto_render", "normalize", "music", "translate"):
        if isinstance(o.get(key), bool):
            s[key] = o[key]
    if isinstance(o.get("music_track"), str) and (o["music_track"] == "" or SONG_ID.fullmatch(o["music_track"])):
        s["music_track"] = o["music_track"]                    # which song of the library plays ("" = the default one)
    if isinstance(o.get("campaign"), str) and (o["campaign"] == "" or campaigns.ID_RE.fullmatch(o["campaign"])):
        s["campaign"] = o["campaign"]                          # a campaign for the clips ("" = none)
    s["end_text"] = ""                                         # the end card was removed
    if s.get("ending") in ("card", "both"):
        s["ending"] = "loop" if s["ending"] == "both" else "off"
    if isinstance(o.get("base_tags"), str):
        s["base_tags"] = ", ".join(clean_tags(o["base_tags"], 8))
    if isinstance(o.get("vocabulary"), str):
        s["vocabulary"] = re.sub(r"\s+", " ", o["vocabulary"]).strip()[:300]
    if isinstance(o.get("language"), str):
        s["language"] = re.sub(r"[^a-zA-Z-]", "", o["language"])[:8]
    s["find"] = str(o.get("find") or "").strip()[:200]
    s["min_s"], s["max_s"] = LENGTHS[s["length"]]
    return s


def clean_stream_format(d) -> dict:
    """How the clips of a stream look: the framing always (default "follow the action"), and the caption style, the shape and the
    title only when they were chosen; what is not chosen follows the Settings."""
    d = d if isinstance(d, dict) else {}
    out = {"reframe": d.get("reframe") if d.get("reframe") in REFRAMES else "facecam"}
    for key, allowed in (("caption_style", CAPTION_STYLES), ("format", FORMATS), ("title_mode", TITLE_MODES + ("none",)), ("backdrop", BACKDROPS)):
        if d.get(key) in allowed:
            out[key] = d[key]
    if isinstance(d.get("campaign"), str) and campaigns.ID_RE.fullmatch(d["campaign"]):                    # the campaign the clips of streams are made for
        out["campaign"] = d["campaign"]
    if isinstance(d.get("look"), str) and 0 < len(d["look"].strip()) <= 40:                                 # a saved look (Design, Looks) the clips of streams use
        out["look"] = d["look"].strip()
    if d.get("after") == "delete":                                                                          # when a stream is done: delete the recording (after every clip is exported), keep the clips
        out["after"] = "delete"
    if not isinstance(d.get("quality"), bool) and d.get("quality") in (720, 1080, 2160):       # how sharp the recording is (not part of how a clip looks)
        out["quality"] = int(d["quality"])
    if not isinstance(d.get("keep_minutes"), bool) and d.get("keep_minutes") in (0, 60, 120, 240, 480):     # how long a recording file grows before a new one starts
        out["keep_minutes"] = int(d["keep_minutes"])
    layout, design = clean_layout(d.get("layout")), clean_design(d.get("design"))                         # the Editor's numbers and text styling
    if d.get("editor") is True:                                                                            # the Editor has been used: it owns the layout and the text styling of stream clips
        out["editor"] = True
    if layout:
        out["layout"] = layout
    if design:
        out["design"] = design
    return out


VIDEO_TYPES = "mp4 mov mkv avi webm m4v flv wmv mpg mpeg".split()
_WINDOWS_PICKER = (
    "Add-Type -AssemblyName System.Windows.Forms; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "$o = New-Object System.Windows.Forms.Form; $o.TopMost = $true; $o.Opacity = 0; $o.ShowInTaskbar = $false; $o.Show(); $o.Activate(); "
    "$d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = 'Choose a video'; "
    "$d.Filter = 'Videos|" + ";".join("*." + t for t in VIDEO_TYPES) + "|All files|*.*'; "
    "if ($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }; $o.Close()"
)
_TK_PICKER = (
    "import tkinter as tk\n"
    "from tkinter import filedialog\n"
    "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
    "print(filedialog.askopenfilename(title='Choose a video', filetypes=[('Videos', '" + " ".join("*." + t for t in VIDEO_TYPES) + "'), ('All files', '*.*')]))\n"
)


MUSIC_PICK_TYPES = "mp3 m4a aac wav ogg flac opus mp4 mkv mov webm m4v avi".split()
_WINDOWS_MUSIC_PICKER = (
    "Add-Type -AssemblyName System.Windows.Forms; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "$o = New-Object System.Windows.Forms.Form; $o.TopMost = $true; $o.Opacity = 0; $o.ShowInTaskbar = $false; $o.Show(); $o.Activate(); "
    "$d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = 'Choose songs or videos'; $d.Multiselect = $true; "
    "$d.Filter = 'Songs and videos|" + ";".join("*." + t for t in MUSIC_PICK_TYPES) + "|All files|*.*'; "
    "if ($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK) { $d.FileNames | ForEach-Object { Write-Output $_ } }; $o.Close()"
)
_TK_MUSIC_PICKER = (
    "import tkinter as tk\n"
    "from tkinter import filedialog\n"
    "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
    "for f in filedialog.askopenfilenames(title='Choose songs or videos', filetypes=[('Songs and videos', '" + " ".join("*." + t for t in MUSIC_PICK_TYPES) + "'), ('All files', '*.*')]):\n"
    "    print(f)\n"
)


def browse_commands(kind: str = "video") -> list[list[str]]:
    """The programs that can show a "choose a video" (or "choose songs") window here, best first: on Windows its own dialog (through
    PowerShell, so the app does not depend on Python's tkinter, which a bundled Python may not have, and the browser's own picker, which can
    freeze on a long list of file types, is not needed), then tkinter."""
    music = kind == "music"
    cmds = []
    if os.name == "nt":
        cmds.append(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", _WINDOWS_MUSIC_PICKER if music else _WINDOWS_PICKER])
    cmds.append([sys.executable, "-c", _TK_MUSIC_PICKER if music else _TK_PICKER])
    return cmds


def _preview_pixels(body: dict) -> int:
    """How tall a preview picture is: small (the gallery), normal, or large (the Editor)."""
    return {"small": 400, "large": 960}.get(body.get("size"), 640)


def stream_options(fmt: dict) -> dict:
    """The stream format as export settings: "no title" is the title line switched off."""
    o = {k: v for k, v in fmt.items() if k not in ("quality", "keep_minutes", "layout", "design", "editor", "look", "after")}
    o["campaign"] = fmt.get("campaign", "")
    if o.get("title_mode") == "none":
        o["title_mode"], o["hook"] = "hook", False
    elif "title_mode" in o:
        o["hook"] = True
    return o


def _streamer_of(p: dict) -> str:
    """The streamer a stream project's clips come from (for crediting them), or "" for any other project."""
    if not p.get("stream"):
        return ""
    from ..titles import video_label
    return video_label(p.get("title", ""))


def export_from(s: dict) -> dict:
    return {"caption_style": s["caption_style"], "reframe": s["reframe"], "hook": bool(s["hook"]),
            "res": s["res"], "format": s.get("format", "vertical"), "tighten": s.get("tighten", "off"),
            "zoom": s.get("zoom", "off"), "backdrop": s.get("backdrop", "black"), "grade": s.get("grade", "off"), "fade": s.get("fade", "off"), "title_mode": s.get("title_mode", "hook"), "sound": s.get("sound", "keep"), "auto_music": s.get("auto_music", "auto"), "ending": s.get("ending", "off"), "end_text": s.get("end_text", ""), "normalize": bool(s.get("normalize")), "music": bool(s.get("music")),
            **({"music_track": s["music_track"]} if s.get("music_track") else {}),
            "music_volume": int(s.get("music_volume", 20)), "music_duck": s.get("music_duck", "off") if s.get("music_duck") in MUSIC_DUCKS else "off",
            "brand": clean_brand(s.get("brand")), "design": clean_design(s.get("design")),
            "layout": clean_layout(s.get("layout")), **({"campaign": s["campaign"]} if s.get("campaign") else {})}


def stream_format_from_look(look: dict) -> dict:
    """What a saved look says about the clips of streams: the framing, captions, shape, background, title, layout and text design."""
    out: dict = {}
    if look.get("reframe") in REFRAMES:
        out["reframe"] = look["reframe"]
    for key, allowed in (("caption_style", CAPTION_STYLES), ("format", FORMATS), ("backdrop", BACKDROPS)):
        if look.get(key) in allowed:
            out[key] = look[key]
    if look.get("hook") is False:
        out["title_mode"] = "none"
    elif look.get("title_mode") in TITLE_MODES:
        out["title_mode"] = look["title_mode"]
    out["layout"], out["design"], out["editor"] = clean_layout(look.get("layout")), clean_design(look.get("design")), True
    return out


def look_snapshot(export: dict) -> dict:
    """The part of a project's export settings that makes up its look."""
    snap = {k: export[k] for k in LOOK_KEYS if k in export}
    snap["design"] = clean_design(export.get("design"))
    snap["brand"] = clean_brand(export.get("brand"))
    snap["layout"] = clean_layout(export.get("layout"))
    return snap


def export_with_look(look: dict, base: dict, brand_store: dict) -> dict:
    """Export settings with a saved look applied. Music / logo are only switched on if they exist."""
    merged = clean_options({k: look[k] for k in LOOK_KEYS if k in look}, base)
    merged["design"] = clean_design(look.get("design"))
    if "brand" in look:                                      # a design saved from the Editor says nothing about the logo and the bar: they stay as they are
        merged["brand"] = clean_brand(look.get("brand"))
    merged["layout"] = clean_layout(look.get("layout"))
    new = export_from(merged)
    if not brand_store.get("logo") and new["brand"].get("logo"):
        new["brand"] = {**new["brand"], "logo": False}
    return new


def _clock(value) -> float:
    """Seconds from 83.5, "83.5", "1:23" or "1:02:03"."""
    try:
        if isinstance(value, str) and ":" in value:
            v = 0.0
            for part in value.strip().split(":"):
                v = v * 60 + float(part)
        else:
            v = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, "That time isn't a number. Use something like 1:23 or 83.5")
    if v != v or v < 0 or v > 24 * 3600:
        raise ApiError(400, "That time is out of range.")
    return v


# ---------------------------------------------------------------------------- HTTP handler

class Handler(BaseHTTPRequestHandler):
    app: App

    def log_message(self, *args):  # keep the console quiet
        pass

    # -- plumbing
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_JSON:
            raise ApiError(413, "Request too large.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise ApiError(400, "Bad request.")
        return data if isinstance(data, dict) else {}

    def _host_ok(self) -> bool:
        if self.app.public or self.app.remote:  # reached through an address of its own (a website, or your phone); the login is what protects it
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost")

    def _signed_in(self) -> bool:
        if not self.app.password:
            return True
        try:
            cookie = SimpleCookie(self.headers.get("Cookie") or "")
        except Exception:  # noqa: BLE001 - malformed cookie header
            return False
        morsel = cookie.get(COOKIE)
        return bool(morsel and self.app.valid_session(morsel.value))

    def _client(self) -> str:
        forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return forwarded or self.client_address[0]

    def _login(self) -> None:
        who = self._client()
        if self.app.too_many_tries(who):
            raise ApiError(429, "Too many wrong passwords. Wait a few minutes and try again.")
        body = self._body()
        if not self.app.password or not self.app.check_password(str(body.get("password") or "")):
            self.app.too_many_tries(who, record=True)
            raise ApiError(401, "That password isn't right.")
        secure = (self.headers.get("X-Forwarded-Proto") or "").lower().startswith("https")
        cookie = (f"{COOKIE}={self.app.make_session()}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; "
                  + ("Secure; SameSite=None" if secure else "SameSite=Lax"))
        self._send(200, b'{"ok": true}', "application/json", {"Set-Cookie": cookie})

    def _authorized(self, qs: dict) -> bool:
        sent = self.headers.get("X-Token") or (qs.get("t") or [""])[0]
        return secrets.compare_digest(sent, self.app.token)

    def _project(self, pid: str) -> dict:
        p = self.app.store.get(pid)
        if p is None:
            raise ApiError(404, "That project doesn't exist any more.")
        return p

    def _clip_index(self, p: dict, idx: str) -> int:
        i = int(idx)
        if not 0 <= i < len(p.get("clips", [])):
            raise ApiError(404, "No such clip.")
        return i

    # -- dispatch
    def do_GET(self):
        self._dispatch("GET")

    do_HEAD = do_GET

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        try:
            if not self._host_ok():
                raise ApiError(403, "Not allowed.")
            u = urllib.parse.urlsplit(self.path)
            path, qs = urllib.parse.unquote(u.path), urllib.parse.parse_qs(u.query)
            if method in ("GET", "HEAD"):
                if path == "/":
                    return self._index()
                if path == "/ping":
                    return self._send(200, b"wantedclip", "text/plain")
                if path.startswith("/static/"):
                    return self._static(path[len("/static/"):])
            if method == "POST" and path == "/login":
                return self._login()
            if not path.startswith(("/api/", "/media/")):
                raise ApiError(404, "Not found.")
            if not self._signed_in():
                self.close_connection = True
                raise ApiError(401, "Please sign in.")
            if not self._authorized(qs):
                self.close_connection = True
                raise ApiError(403, "This page is out of date. Reload it.")
            self._account_gate(path)
            for m, rx, fn in (*ROUTES, *self.app.addon_routes):
                if (m == method or (m == "GET" and method == "HEAD")) and (hit := rx.fullmatch(path)):
                    if self.app.stats is not None:
                        self.app.stats.note(method, path)                         # counted only for people who said yes (see stats.py)
                    return fn(self, qs, *hit.groups())
            raise ApiError(404, "Not found.")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except ApiError as e:
            self._json({"error": str(e), **e.extra}, e.code)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            try:
                self._json({"error": "Something went wrong inside the app. Check the black window for details."}, 500)
            except OSError:
                pass

    OPEN_WITHOUT_ACCOUNT = ("/api/account", "/api/status", "/api/update")             # what still works when there is no signed-in account: signing in, the page's status, updating the app

    def _account_gate(self, path: str) -> None:
        """When accounts are set up, nothing else works until a good account is signed in (see account.py)."""
        a = self.app.account
        if not a.configured or path.startswith(self.OPEN_WITHOUT_ACCOUNT):
            return
        st = a.state()
        if not st["ok"]:
            raise ApiError(403, st["message"] or "Sign in to use WantedClip.", {"code": "account_required", "account": st})

    # -- pages
    def _index(self) -> None:
        if not self._signed_in():  # the page carries the session token, so only show it after login
            return self._send(200, (STATIC / "login.html").read_bytes(), "text/html; charset=utf-8")
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        html = html.replace("__TOKEN__", self.app.token).replace("__VERSION__", __version__)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _static(self, name: str) -> None:
        f = (STATIC / name).resolve()
        if STATIC.resolve() not in f.parents or not f.is_file():
            raise ApiError(404, "Not found.")
        ctype = ("font/woff2" if f.suffix == ".woff2" else mimetypes.guess_type(f.name)[0]) or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        st = f.stat()
        etag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)                  # the page's own files: the browser keeps them and only asks "changed?" (a 304 costs nothing)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        body = None
        for attempt in range(5):                                         # a virus scanner can hold a file for a moment right after an update: wait for it, do not fail
            try:
                body = f.read_bytes()
                break
            except OSError:
                time.sleep(0.2 * (attempt + 1))
        if body is None:
            raise ApiError(503, "The app's files are busy. Reload the page in a few seconds.")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, path: Path, ctype: str | None = None, download: str | None = None,
                   cache: str = "no-store") -> None:
        """Serve a file with Range support (the browser needs it to scrub through videos)."""
        size = path.stat().st_size
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng and (m := re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())):
            a, b = m.groups()
            if a == "" and b != "":
                start = max(0, size - int(b))
            elif a != "":
                start = int(a)
                end = min(int(b), size - 1) if b else size - 1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            code = 206
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", cache)
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    # -- api: status & settings
    def h_status(self, qs):
        self._json(self.app.status())

    # -- api: updates (the installed app replaces itself with the newest version from GitHub)
    def _updater(self):
        if self.app.updater is None:
            raise ApiError(501, "Updates are only for the app on your own computer.")
        return self.app.updater

    def h_update_get(self, qs):
        self._json(self._updater().public())

    def h_update_check(self, qs):
        if qs.get("bg"):                                              # the page's own quiet looks: answer at once, look in the background
            return self._json(self._updater().check_in_background())
        self._json(self._updater().check())
        self.app._status = None

    def h_update_install(self, qs):
        try:
            self._updater().install()
        except updater_mod.UpdateError as e:
            raise ApiError(400, str(e))
        self.app._status = None
        self._json(self._updater().public())

    def h_settings_get(self, qs):
        s = dict(self.app.store.settings())
        s["groq_key_set"] = bool(s.pop("groq_key", ""))
        s["remote_password_set"] = bool(s.pop("remote_pw", ""))          # the saved hash is never sent anywhere
        s["update_token_set"] = bool(s.pop("update_token", ""))          # nor is the token for updates
        s["remote_running"] = self.app.remote
        s["remote_addresses"] = my_addresses(self.app.port or 8795) if s.get("remote_access") and not self.app.public else []
        s["drive_suggestion"] = "" if self.app.public else drive_folder_suggestion()
        self._json(s)

    def h_settings_post(self, qs):
        body = self._body()
        patch = {}
        if isinstance(body.get("groq_key"), str):
            patch["groq_key"] = body["groq_key"].strip()[:200]
        if isinstance(body.get("update_token"), str):             # the free GitHub token that lets the app see its private project (an empty one removes it)
            patch["update_token"] = re.sub(r"[^\w\-]", "", body["update_token"])[:255]
        if isinstance(body.get("update_auto"), bool):
            patch["update_auto"] = body["update_auto"]
        if isinstance(body.get("translate"), bool):                 # captions in English, whatever language is spoken
            patch["translate"] = body["translate"]
        if isinstance(body.get("export_folder"), str):
            folder = body["export_folder"].strip().strip('"')[:400]
            if folder:
                if self.app.public:
                    raise ApiError(400, "Saving to a folder isn't available on the website version.")
                f = Path(folder)
                if not f.is_absolute():
                    raise ApiError(400, "Paste the full folder path, e.g. C:\\Users\\you\\OneDrive\\Clips.")
                try:
                    f.mkdir(parents=True, exist_ok=True)
                    probe_file = f / ".foc_write_test"
                    probe_file.write_text("ok")
                    probe_file.unlink()
                except OSError as e:
                    raise ApiError(400, f"The app can't write to that folder: {e}")
            patch["export_folder"] = folder
        if body.get("export_subfolder") in ("", "date", "day"):
            patch["export_subfolder"] = body["export_subfolder"]
        if isinstance(body.get("export_day_start"), str):
            start = body["export_day_start"].strip()
            try:
                if start:
                    import datetime
                    datetime.date.fromisoformat(start)
            except ValueError:
                raise ApiError(400, "Write the start date like 2026-11-12 (year-month-day).")
            patch["export_day_start"] = start
        if isinstance(body.get("options"), dict):           # the start screen's choices: remembered the moment they change
            kept = {**self.app.store.settings(), **patch}
            s = clean_options(body["options"], kept)
            own = ("groq_key", "update_token", "update_auto", "export_folder", "export_subfolder", "export_day_start", "cookies_browser", "autoclip_folder", "autoclip_keep", "ignore_certs", "remote_access", "remote_pw", "watermark_text", "watermark_pos", "outro", "outro_title", "outro_name", "outro_line", "outro_seconds", "outro_file", "outro_rev", "outro_file_name")      # the Settings window's own boxes
            patch.update({k: v for k, v in s.items() if k in DEFAULTS and k not in own})
        now = self.app.store.settings()
        if patch.get("export_subfolder", now.get("export_subfolder")) == "day" and not patch.get("export_day_start", now.get("export_day_start")):
            import datetime
            patch["export_day_start"] = datetime.date.today().isoformat()          # today is Day 01
        if body.get("cookies_browser") in COOKIE_BROWSERS:
            patch["cookies_browser"] = body["cookies_browser"]
        if isinstance(body.get("autoclip_folder"), str):          # the folder Auto Clip takes videos from (your Google Drive folder, say)
            videos = body["autoclip_folder"].strip().strip('"')[:400]
            if videos:
                if self.app.public:
                    raise ApiError(400, "Auto Clip isn't available on the website version.")
                f = Path(videos)
                if not f.is_absolute() or not f.is_dir():
                    raise ApiError(400, "That folder wasn't found. Paste its full path, e.g. G:\\My Drive\\Videos to clip (and make sure Google Drive for desktop is running).")
            patch["autoclip_folder"] = videos
        if isinstance(body.get("ignore_certs"), bool):
            patch["ignore_certs"] = body["ignore_certs"]
        if isinstance(body.get("credit_line"), bool):               # the line about the channel at the end of YouTube descriptions (see promo.py)
            patch["credit_line"] = body["credit_line"]
        if isinstance(body.get("hw_encode"), bool):                 # make videos with the video chip when there is one (see hwenc.py)
            patch["hw_encode"] = body["hw_encode"]
            hwenc.set_mode("auto" if body["hw_encode"] else "off")
        if "watermark_text" in body or "watermark_pos" in body:        # the animated mark on every clip: type what it should say
            from .. import watermark
            if "watermark_text" in body:
                patch["watermark_text"] = watermark.clean_text(body["watermark_text"])
            if watermark.clean_pos(body.get("watermark_pos")):
                patch["watermark_pos"] = watermark.clean_pos(body["watermark_pos"])
        if any(k in body for k in ("outro", "outro_title", "outro_name", "outro_line", "outro_seconds")):      # the end card after every clip (see outro.py)
            if body.get("outro") in outro_mod.MODES:
                patch["outro"] = body["outro"]
            for key, limit in (("outro_title", 60), ("outro_name", 24), ("outro_line", 60)):
                if key in body:
                    patch[key] = outro_mod.clean_text(body[key], limit)          # empty = the app's own words
            if "outro_seconds" in body:
                patch["outro_seconds"] = outro_mod.clean_seconds(body["outro_seconds"])
        if "remote_access" in body or "remote_password" in body:       # open the app from your phone and other devices (needs a restart)
            if self.app.public:
                raise ApiError(501, "This is only for the app on your own computer.")
            pw = body.get("remote_password")
            if isinstance(pw, str) and pw.strip():
                if len(pw.strip()) < 8:
                    raise ApiError(400, "Use a password of at least 8 characters: anyone who knows it can use your app.")
                patch["remote_pw"] = hash_password(pw.strip())
            if isinstance(body.get("remote_access"), bool):
                patch["remote_access"] = body["remote_access"]
            if patch.get("remote_access") and not (patch.get("remote_pw") or self.app.store.settings().get("remote_pw")):
                raise ApiError(400, "Choose a password first (at least 8 characters).")
        if isinstance(body.get("stream_format"), dict):          # how the clips of streams look (Streams tab)
            patch["stream_format"] = clean_stream_format(body["stream_format"])
            kept = clean_stream_format(self.app.store.settings().get("stream_format")).get("campaign")
            if kept and "campaign" not in body["stream_format"]:   # the format card does not know about campaigns: it must not forget the one chosen
                patch["stream_format"]["campaign"] = kept
        keep = body.get("autoclip_keep")
        if isinstance(keep, int) and not isinstance(keep, bool) and 1 <= keep <= 12:
            patch["autoclip_keep"] = keep
        self.app.store.save_settings(patch)
        self.app._status = None
        if "stream_format" in patch and self.app.streams is not None:
            self.app.streams.apply_format()                       # the streams being watched now use it too
        self.h_settings_get(qs)

    # -- api: picking a video
    def h_browse(self, qs):
        if self.app.public:  # a file picker on the server would be useless to someone on the website
            raise ApiError(501, "No file picker on the website version. Drag your video into the box instead.")
        r = None
        kind = (qs.get("kind") or ["video"])[0]
        for cmd in browse_commands("music" if kind == "music" else "video"):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            except subprocess.TimeoutExpired:
                raise ApiError(408, "The file picker was left open too long.")
            except OSError:
                r = None
                continue
            if r.returncode == 0 or [ln for ln in r.stdout.splitlines() if ln.strip()]:
                break
        if r is None:
            raise ApiError(501, "Couldn't open the file picker on this computer. Drag your video into the box instead.")
        lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
        if r.returncode != 0 and not lines:
            raise ApiError(501, "Couldn't open the file picker on this computer. Drag your video into the box instead.")
        if kind == "music":
            self._json({"paths": [ln.strip() for ln in lines if ln.strip()]})
            return
        self._json({"path": lines[-1].strip() if lines else ""})

    def h_upload(self, qs):
        name = re.sub(r"[^\w.\- ]+", "_", (qs.get("name") or ["video"])[0])[-120:] or "video"
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if self.app.max_upload and length > self.app.max_upload:
            self.close_connection = True
            raise ApiError(413, f"That file is too big for this site (the limit is "
                                f"{self.app.max_upload // (1024 * 1024)} MB). Try a shorter or smaller video.")
        dest = self.app.store.uploads_dir / f"{uuid.uuid4().hex[:8]}_{name}"
        left = length
        with open(dest, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left > 0:
            dest.unlink(missing_ok=True)
            raise ApiError(400, "The upload was cut off. Try again.")
        self._json({"path": str(dest), "name": name})

    def h_open_root(self, qs):
        if self.app.public:
            raise ApiError(501, "There's no folder to open on the website version. Download your clips instead.")
        _open_folder(self.app.store.root)
        self._json({"ok": True})

    # -- api: brand kit (the song library, the logo and saved looks)
    def _brand_info(self) -> dict:
        b = self.app.store.brand()
        m, lg = pick_song(b), b.get("logo")
        return {"music": {"name": m["name"], "duration": m["duration"], "id": m["id"]} if m else None,
                "songs": [{"id": x["id"], "name": x["name"], "duration": x["duration"], "default": bool(m and x["id"] == m["id"]),
                           **({"builtin": True, "about": x.get("about", "")} if x.get("builtin") else {})} for x in songs(b)],
                "logo": {"name": lg["name"], "w": lg["w"], "h": lg["h"]} if lg else None,
                "looks": sorted((b.get("looks") or {}), key=str.lower)}

    def h_brand_get(self, qs):
        self._json(self._brand_info())

    # -- sound effects: built-in ones made by the app, and sounds you add
    def _sfx_dirs(self):
        return self.app.store.brand_dir / "sfx", self.app.store.brand_dir / "sfx_custom"

    def _sfx_custom(self) -> list[str]:
        d = self._sfx_dirs()[1]
        return sorted(f.name for f in d.iterdir() if f.is_file()) if d.is_dir() else []

    def _sfx_public(self) -> dict:
        return {"library": [{"name": k, "label": v, "group": sfx_mod.group_of(k)} for k, v in sfx_mod.LIBRARY.items()], "custom": self._sfx_custom()}

    def h_sfx_list(self, qs):
        self._json(self._sfx_public())

    def h_sfx_upload(self, qs):
        """Add a sound of your own (a short sound file) to the effects you can pick."""
        name = sfx_mod.custom_name((qs.get("name") or ["sound"])[0])
        ext = Path(name).suffix.lower()
        from_video = ext in SOUND_FROM_VIDEO                                   # a short video: only its sound is kept (as an mp3, at most 15 seconds)
        if ext not in sfx_mod.CUSTOM_TYPES and not from_video:
            raise ApiError(400, "Use a sound file (mp3, wav, m4a, aac, ogg, flac) or a short video.")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        limit = sfx_mod.MAX_CUSTOM_VIDEO_BYTES if from_video else sfx_mod.MAX_CUSTOM_BYTES
        if length > limit or (self.app.max_upload and length > self.app.max_upload):
            self.close_connection = True
            raise ApiError(413, f"That {'video' if from_video else 'sound'} is too big (the limit is {limit // (1024 * 1024)} MB). Effects are short.")
        d = self._sfx_dirs()[1]
        d.mkdir(parents=True, exist_ok=True)
        dest = d / name
        tmp = d / (name + ".part")
        left = length
        with open(tmp, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left > 0:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, "The upload was cut off. Try again.")
        if from_video:
            dest = d / (Path(name).stem + ".mp3")
            made = d / (dest.name + ".part.mp3")
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(tmp), "-vn", "-t", f"{sfx_mod.MAX_SECONDS:g}", "-c:a", "libmp3lame", "-q:a", "4", str(made)], capture_output=True)
            tmp.unlink(missing_ok=True)
            if r.returncode != 0 or not made.is_file():
                made.unlink(missing_ok=True)
                raise ApiError(400, "That video has no sound the app can read.")
            tmp = made
        seconds = probe_audio(tmp)
        if seconds is None or seconds <= 0:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, "That doesn't look like a sound file.")
        if seconds > sfx_mod.MAX_SECONDS and not from_video:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, f"That sound is {seconds:.0f} seconds long. Sound effects should be under {sfx_mod.MAX_SECONDS:g} seconds (use Background music for songs).")
        os.replace(tmp, dest)
        self._json({"name": "custom:" + dest.name, **self._sfx_public()}, 201)

    def h_sfx_search(self, qs):
        """Look for a sound effect on YouTube by its name (or look up a pasted link): the results are listed, nothing is downloaded yet."""
        self._local_only()
        try:
            self._json({"results": musicfetch.search(self.app.store, str(self._body().get("q") or ""))})
        except musicfetch.MusicFetchError as e:
            raise ApiError(400, str(e))

    def h_sfx_from_link(self, qs):
        """Take the sound of a short YouTube video into your sound effects (downloaded here, on this computer; the first 12 seconds are kept)."""
        self._local_only()
        url = str(self._body().get("url") or "").strip()
        store = self.app.store
        d = self._sfx_dirs()[1]
        d.mkdir(parents=True, exist_ok=True)
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="yt_", dir=store.brand_dir))
        try:
            try:
                f, title = musicfetch.fetch_audio(store, url, work, max_seconds=sfx_mod.FIND_MAX_VIDEO_SECONDS)
            except musicfetch.MusicFetchError as e:
                raise ApiError(400, str(e))
            stem = sfx_mod.custom_name(re.sub(r"\s+", " ", title)).strip("._") or "sound"
            dest, n = d / f"{stem}.mp3", 2
            while dest.exists():
                dest, n = d / f"{stem}-{n}.mp3", n + 1
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(f), "-vn", "-t", f"{sfx_mod.FIND_KEEP_SECONDS:g}", "-af", "afade=t=out:st=11:d=1", "-c:a", "libmp3lame", "-q:a", "4", str(dest)], capture_output=True)
            if r.returncode != 0 or not dest.is_file():
                dest.unlink(missing_ok=True)
                raise ApiError(400, "That video's sound could not be cut to a sound effect. Try another one.")
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self._json({"name": "custom:" + dest.name, **self._sfx_public()}, 201)

    # -- one long recording with many sounds ("top 20 meme sounds"): cut into pieces at the quiet gaps, then you choose which to keep
    def _sfx_pending_dir(self) -> Path:
        d = self.app.store.brand_dir / "sfx_pending"
        d.mkdir(parents=True, exist_ok=True)
        for old in d.iterdir():                                          # what nobody finished is cleared after a few hours
            try:
                if old.is_dir() and time.time() - old.stat().st_mtime > 6 * 3600:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
        return d

    def _sfx_pending(self, sid: str) -> tuple[Path, dict]:
        if not re.fullmatch(r"[0-9a-f]{12}", str(sid or "")):
            raise ApiError(404, "That recording is gone. Start again.")
        d = self._sfx_pending_dir() / sid
        meta = self.app.store._read(d / "meta.json") if d.is_dir() else None
        if not meta or not (d / "audio.mp3").is_file():
            raise ApiError(404, "That recording is gone. Start again.")
        return d, meta

    def _sfx_pieces_json(self, sid: str, d: Path, title: str, level: str) -> dict:
        seconds = probe_audio(d / "audio.mp3") or 0.0
        pieces = sfx_mod.detect_pieces(d / "audio.mp3", level, seconds)
        return {"id": sid, "title": title, "seconds": round(seconds, 1), "level": level, "pieces": pieces[:200], "max": sfx_mod.MAX_SECONDS}

    def h_sfx_split_link(self, qs):
        """Download a YouTube video's sound (up to 15 minutes) and find the separate sounds in it."""
        self._local_only()
        url = str(self._body().get("url") or "").strip()
        sid = secrets.token_hex(6)
        d = self._sfx_pending_dir() / sid
        work = d / "dl"
        try:
            try:
                f, title = musicfetch.fetch_audio(self.app.store, url, work, max_seconds=sfx_mod.SPLIT_MAX_VIDEO_SECONDS)
            except musicfetch.MusicFetchError as e:
                raise ApiError(400, str(e))
            shutil.move(str(f), str(d / "audio.mp3"))
            shutil.rmtree(work, ignore_errors=True)
            self.app.store._write(d / "meta.json", {"title": title})
            self._json(self._sfx_pieces_json(sid, d, title, "normal"), 201)
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise

    def h_sfx_split_file(self, qs):
        """The same for a long sound file (or a video) of your own: it is sent here, its sound is taken out and the separate sounds are found."""
        self._local_only()
        name = sfx_mod.custom_name((qs.get("name") or ["recording"])[0])
        ext = Path(name).suffix.lower()
        if ext not in sfx_mod.CUSTOM_TYPES and ext not in SOUND_FROM_VIDEO:
            raise ApiError(400, "Use a sound file or a video.")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if length > sfx_mod.MAX_SPLIT_FILE_BYTES or (self.app.max_upload and length > self.app.max_upload):
            self.close_connection = True
            raise ApiError(413, f"That file is too big (the limit is {sfx_mod.MAX_SPLIT_FILE_BYTES // (1024 * 1024)} MB).")
        sid = secrets.token_hex(6)
        d = self._sfx_pending_dir() / sid
        d.mkdir(parents=True)
        try:
            raw = d / ("raw" + ext)
            left = length
            with open(raw, "wb") as fh:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    fh.write(chunk)
                    left -= len(chunk)
            if left > 0:
                raise ApiError(400, "The upload was cut off. Try again.")
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(raw), "-vn", "-t", str(sfx_mod.SPLIT_MAX_VIDEO_SECONDS), "-c:a", "libmp3lame", "-q:a", "4", str(d / "audio.mp3")], capture_output=True)
            raw.unlink(missing_ok=True)
            if r.returncode != 0 or not (d / "audio.mp3").is_file():
                raise ApiError(400, "That file has no sound the app can read.")
            title = Path(name).stem.replace("_", " ")
            self.app.store._write(d / "meta.json", {"title": title})
            self._json(self._sfx_pieces_json(sid, d, title, "normal"), 201)
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise

    def h_sfx_split_detect(self, qs):
        """Look for the pieces again with another sensitivity (fewer, normal or more pieces)."""
        self._local_only()
        body = self._body()
        d, meta = self._sfx_pending(body.get("id"))
        level = body.get("level") if body.get("level") in sfx_mod.LEVELS else "normal"
        self._json(self._sfx_pieces_json(d.name, d, meta.get("title", ""), level))

    def h_media_sfx_pending(self, qs, sid):
        self._local_only()
        d, _meta = self._sfx_pending(sid)
        self._send_file(d / "audio.mp3", "audio/mpeg", cache="no-store")

    def h_sfx_split_save(self, qs):
        """Keep the chosen pieces of a recording as separate sound effects."""
        self._local_only()
        body = self._body()
        d, meta = self._sfx_pending(body.get("id"))
        wanted = body.get("pieces") if isinstance(body.get("pieces"), list) else []
        total = probe_audio(d / "audio.mp3") or 0.0
        out = self._sfx_dirs()[1]
        out.mkdir(parents=True, exist_ok=True)
        base = sfx_mod.custom_name(re.sub(r"\s+", " ", str(meta.get("title") or "sound"))).strip("._")[:30] or "sound"
        added, problems = [], []
        for n, it in enumerate(wanted[:80], 1):
            try:
                a, b = max(0.0, float(it["start"])), min(total, float(it["end"]))
            except (KeyError, TypeError, ValueError):
                continue
            if b - a < sfx_mod.MIN_PIECE or b - a > sfx_mod.MAX_PIECE + 0.01:
                problems.append(f"#{n}: a sound must be between {sfx_mod.MIN_PIECE:g} and {sfx_mod.MAX_PIECE:g} seconds.")
                continue
            given = str(it.get("name") or "").strip()
            stem = (sfx_mod.custom_name(given).strip("._") if given else "") or f"{base}_{n:02d}"
            stem = Path(stem).stem if Path(stem).suffix.lower() in (".mp3", ".wav") else stem
            dest, k = out / f"{stem}.mp3", 2
            while dest.exists():
                dest, k = out / f"{stem}-{k}.mp3", k + 1
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(d / "audio.mp3"), "-af", f"afade=t=in:d=0.004,afade=t=out:st={max(0.0, b - a - 0.03):.3f}:d=0.03",
                                "-c:a", "libmp3lame", "-q:a", "4", str(dest)], capture_output=True)
            if r.returncode != 0 or not dest.is_file():
                dest.unlink(missing_ok=True)
                problems.append(f"#{n}: could not be cut.")
                continue
            added.append(dest.name)
        shutil.rmtree(d, ignore_errors=True)
        if not added:
            raise ApiError(400, " ".join(problems) or "Nothing was chosen.")
        self._json({"added": added, "problems": problems, **self._sfx_public()}, 201)

    def h_sfx_split_cancel(self, qs):
        self._local_only()
        sid = str(self._body().get("id") or "")
        if re.fullmatch(r"[0-9a-f]{12}", sid):
            shutil.rmtree(self._sfx_pending_dir() / sid, ignore_errors=True)
        self._json({"ok": True})

    def h_sfx_rename(self, qs):
        """Give one of your sounds another name. The clips that use it keep using it (and are not marked as edited)."""
        body = self._body()
        d = self._sfx_dirs()[1]
        old = sfx_mod.custom_name(str(body.get("name") or ""))
        src = d / old
        if not src.is_file():
            raise ApiError(404, "That sound isn't there any more.")
        typed = re.sub(r"\s+", " ", str(body.get("to") or "")).strip()
        stem = sfx_mod.custom_name(typed).strip("._") if typed else ""
        if not stem:
            raise ApiError(400, "Type a name for the sound.")
        new = stem[:60] + src.suffix.lower()
        if new != old:
            dest = d / new
            if dest.exists() and new.lower() != old.lower():          # only the capitals changed: the same file, so that is fine
                raise ApiError(400, "You already have a sound with that name.")
            os.replace(src, dest)
            tag = "custom:" + old
            for p in self.app.store.all():
                if tag in json.dumps([[c.get("sfx"), (c.get("rendered_with") or {}).get("sfx")] for c in p.get("clips", [])]):
                    self.app.store.update(p["id"], lambda q: sfx_mod.rename_references(q, old, new))
        self._json({"renamed": new, **self._sfx_public()})

    def h_sfx_delete(self, qs):
        name = sfx_mod.custom_name((qs.get("name") or [""])[0])
        (self._sfx_dirs()[1] / name).unlink(missing_ok=True)
        self._json(self._sfx_public())

    def h_media_sfx(self, qs, name):
        """A built-in effect as a sound file, for the little play button."""
        if name not in sfx_mod.LIBRARY:
            raise ApiError(404, "No such sound.")
        self._send_file(sfx_mod.ensure(self._sfx_dirs()[0], name), "audio/wav", cache="private, max-age=3600")

    def h_media_sfx_custom(self, qs, name):
        f = self._sfx_dirs()[1] / sfx_mod.custom_name(name)
        if not f.is_file():
            raise ApiError(404, "No such sound.")
        self._send_file(f, cache="private, max-age=60")

    def h_clip_sfx(self, qs, pid, idx):
        """Save the list of sound effects of one clip ([{name, at, vol}]). They are mixed in when the clip is exported."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        if p["clips"][i].get("render") in ("queued", "rendering"):
            raise ApiError(409, "That clip is being exported. Wait for it to finish, then change its sound effects.")
        c = p["clips"][i]
        items = sfx_mod.clean_items(self._body().get("items"), float(c["end"]) - float(c["start"]), set(self._sfx_custom()))
        self.app.store.update(pid, lambda q: q["clips"][i].update(sfx=items) if items else q["clips"][i].pop("sfx", None))
        self._json(self.app.serialize(self.app.store.get(pid))["clips"][i])

    def _new_song(self, source: Path, name: str, *, video: bool, keep_source: bool = False) -> dict:
        """Put a sound (or the whole sound of a video, as an mp3) into the library. `name` is what it is called. Raises ApiError."""
        store = self.app.store
        if len(user_songs(store.brand())) >= MAX_SONGS:
            raise ApiError(400, f"The library holds {MAX_SONGS} songs. Remove one to add another.")
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        rev = int(time.time() * 1000)
        ext = ".mp3" if video else (source.suffix.lower() or ".mp3")
        dest = store.brand_dir / f"music_{rev}{ext}"
        while dest.exists():
            rev += 1
            dest = store.brand_dir / f"music_{rev}{ext}"
        try:
            if video:                                                 # the whole sound of the video: no picture, nothing cut
                r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(source), "-vn", "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "192k", str(dest)],
                                   capture_output=True, text=True, errors="replace", timeout=1800)
                if r.returncode != 0 or not dest.is_file():
                    raise ApiError(400, "There is no sound in that video, or it could not be read.")
                name = re.sub(r"\s*\[[A-Za-z0-9_-]{6,}\]", "", Path(name).stem).strip() + ".mp3"        # no [video id] in the name
            elif keep_source:
                shutil.copyfile(source, dest)
            else:
                os.replace(source, dest)
            duration = probe_audio(dest)
            if duration is None or duration < 5:
                raise ApiError(400, "That doesn't look like a music file (or it is shorter than 5 seconds).")
        except (ApiError, subprocess.SubprocessError, OSError) as e:
            dest.unlink(missing_ok=True)
            if isinstance(e, ApiError):
                raise
            raise ApiError(400, f"The sound could not be taken out of that file: {e}")
        finally:
            if not keep_source:
                source.unlink(missing_ok=True)
        entry = {"id": f"s{rev}", "file": dest.name, "name": name, "duration": round(duration, 1), "rev": rev}

        def add(b):
            b["songs"] = user_songs(b) + [entry]
            if not b.get("music"):
                b["music"] = entry
        store.update_brand(add)
        return entry

    def h_music_post(self, qs):
        """Add a song to the library (it is shared by every project). The first song added becomes the default one.
        A video works too: its whole sound is taken out and kept as the song."""
        name = re.sub(r"[^\w.\- \[\]]+", "_", (qs.get("name") or ["music"])[0])[-120:] or "music"
        ext = Path(name).suffix.lower()
        video = ext in SOUND_FROM_VIDEO
        if ext not in MUSIC_TYPES and not video:
            raise ApiError(400, "Use a sound file (mp3, m4a, wav, ogg, flac, aac) or a video (mp4, mkv, mov, webm): its sound is taken out.")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        limit = MAX_MUSIC_VIDEO if video else MAX_MUSIC
        if length > limit or (self.app.max_upload and length > self.app.max_upload):
            self.close_connection = True
            raise ApiError(413, f"That file is too big (the limit is {limit // (1024 * 1024)} MB).")
        store = self.app.store
        if len(user_songs(store.brand())) >= MAX_SONGS:
            self.close_connection = True
            raise ApiError(400, f"The library holds {MAX_SONGS} songs. Remove one to add another.")
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        tmp = store.brand_dir / f"upload_{int(time.time() * 1000)}_{secrets.token_hex(3)}{ext}"
        left = length
        with open(tmp, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left > 0:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, "The upload was cut off. Try again.")
        entry = self._new_song(tmp, name, video=video)
        self._json({**self._brand_info(), "added": entry["id"]}, 201)

    def h_music_from_paths(self, qs):
        """Add songs (or the sound of videos) straight from files on this computer: nothing is uploaded, the app reads them where they are."""
        self._local_only()
        if self.app.public:
            raise ApiError(501, "Adding from a folder is only available in the version on your own computer.")
        added, problems = [], []
        for raw in (self._body().get("paths") or [])[:40]:
            f = Path(str(raw).strip().strip('"'))
            ext = f.suffix.lower()
            if not f.is_absolute() or not f.is_file():
                problems.append(f"{f.name or raw}: the file was not found.")
            elif ext not in MUSIC_TYPES and ext not in SOUND_FROM_VIDEO:
                problems.append(f"{f.name}: use a sound file (mp3, m4a, wav, ogg, flac, aac) or a video (mp4, mkv, mov, webm).")
            else:
                try:
                    added.append(self._new_song(f, f.name, video=ext in SOUND_FROM_VIDEO, keep_source=True)["id"])
                except ApiError as e:
                    problems.append(f"{f.name}: {e}")
        if not added:
            raise ApiError(400, " ".join(problems) or "Nothing was added.")
        self._json({**self._brand_info(), "added": added[-1], "added_ids": added, "problems": problems}, 201)

    def h_music_search(self, qs):
        """Look for a song on YouTube by its name (or look up a pasted link): the results are listed, nothing is downloaded yet."""
        self._local_only()
        try:
            self._json({"results": musicfetch.search(self.app.store, str(self._body().get("q") or ""))})
        except musicfetch.MusicFetchError as e:
            raise ApiError(400, str(e))

    def h_music_from_link(self, qs):
        """Take the sound of a YouTube video into the music library (downloaded here, on this computer)."""
        self._local_only()
        url = str(self._body().get("url") or "").strip()
        store = self.app.store
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="yt_", dir=store.brand_dir))
        try:
            try:
                f, title = musicfetch.fetch_audio(store, url, work)
            except musicfetch.MusicFetchError as e:
                raise ApiError(400, str(e))
            entry = self._new_song(f, (re.sub(r"\s+", " ", re.sub(r"[^\w.\-\[\] ]+", " ", title)).strip() or "song") + ".mp3", video=False)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self._json({**self._brand_info(), "added": entry["id"]}, 201)

    def h_download_music(self, qs, did):
        """Take the sound of a finished download (a video, or an mp3) into the music library."""
        self._download_item(did)
        f = self.app.fetcher.file_path(did)
        if f is None:
            raise ApiError(404, "That download isn't finished or the file is gone.")
        entry = self._new_song(f, f.name, video=f.suffix.lower() in SOUND_FROM_VIDEO, keep_source=True)
        self._json({**self._brand_info(), "added": entry["id"]}, 201)

    def _song(self, qs) -> dict:
        sid = (qs.get("id") or [""])[0]
        found = next((x for x in songs(self.app.store.brand()) if x["id"] == sid), None)
        if not found:
            raise ApiError(404, "That song is not in the library.")
        return found

    def h_music_delete(self, qs):
        """Take a song out of the library (without an id: the default one). Projects that played it fall back to the default song."""
        store = self.app.store
        if (qs.get("id") or [""])[0]:
            gone = self._song(qs)
        else:
            gone = pick_song(store.brand())
        if gone and gone.get("builtin"):
            raise ApiError(400, "The built-in music stays. Remove only the songs you added.")
        if gone:
            def drop(b):
                rest = [x for x in user_songs(b) if x["id"] != gone["id"]]
                b["songs"] = rest
                if (b.get("music") or {}).get("file") == gone["file"]:
                    if rest:
                        b["music"] = rest[0]
                    else:
                        b.pop("music", None)
            store.update_brand(drop)
            (store.brand_dir / gone["file"]).unlink(missing_ok=True)
        self._json(self._brand_info())

    def h_music_default(self, qs):
        """The song the streams and every project without its own choice play."""
        pick = self._song(qs)

        def put(b):
            b["songs"] = user_songs(b)
            b["music"] = pick
        self.app.store.update_brand(put)
        self._json(self._brand_info())

    def h_media_music(self, qs, sid):
        """A song of the library, for the play button."""
        found = next((x for x in songs(self.app.store.brand()) if x["id"] == sid), None)
        f = song_file(self.app.store.brand_dir, found)
        if not f or not f.is_file():
            raise ApiError(404, "No such song.")
        self._send_file(f, cache="private, max-age=60")

    def _logo_path(self) -> str | None:
        lg = self.app.store.brand().get("logo")
        f = self.app.store.brand_dir / lg["file"] if lg else None
        return str(f) if f and f.is_file() else None

    def h_logo_post(self, qs):
        """Upload your logo (PNG with a transparent background looks best). One logo, shared by all projects."""
        import cv2
        import numpy as np
        name = re.sub(r"[^\w.\- ]+", "_", (qs.get("name") or ["logo"])[0])[-120:] or "logo"
        if Path(name).suffix.lower() not in LOGO_TYPES:
            raise ApiError(400, "Use a picture file: png, jpg or webp (png with a transparent background is best).")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if length > MAX_LOGO:
            self.close_connection = True
            raise ApiError(413, f"That picture is too big (the limit is {MAX_LOGO // (1024 * 1024)} MB).")
        data = self.rfile.read(length)
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED) if len(data) == length else None
        if img is None or img.ndim < 2 or min(img.shape[:2]) < 8:
            raise ApiError(400, "That doesn't look like a picture the app can read.")
        if max(img.shape[:2]) > 1000:                       # no need to keep a huge file around
            f = 1000 / max(img.shape[:2])
            img = cv2.resize(img, (max(8, int(img.shape[1] * f)), max(8, int(img.shape[0] * f))), interpolation=cv2.INTER_AREA)
        ok, png = cv2.imencode(".png", img)
        if not ok:
            raise ApiError(400, "Couldn't use that picture.")
        store = self.app.store
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        rev = int(time.time() * 1000)
        dest = store.brand_dir / f"logo_{rev}.png"
        dest.write_bytes(png.tobytes())
        old = (store.brand().get("logo") or {}).get("file")
        store.update_brand(lambda b: b.update(logo={"file": dest.name, "name": name, "w": int(img.shape[1]),
                                                    "h": int(img.shape[0]), "rev": rev}))
        if old and old != dest.name:
            (store.brand_dir / old).unlink(missing_ok=True)
        self._json(self._brand_info(), 201)

    # -- api: campaigns (a banner picture and the rules of a post, several at once)
    def _campaign_view(self, c: dict, used: dict) -> dict:
        b = c.get("banner")
        return {"id": c["id"], "name": c.get("name", ""), "banner": {"name": b["name"], "w": b["w"], "h": b["h"], "rev": b["rev"], "moving": bool(b.get("video")), "key": b.get("key") or ""} if b else None,
                "banner_pos": c.get("banner_pos", "bottom-right"), "banner_pct": c.get("banner_pct", 40), "banner_opacity": c.get("banner_opacity", 100),
                "banner_x": c.get("banner_x"), "banner_y": c.get("banner_y"),
                "rules": c.get("rules") or {}, "clips": used.get(c["id"], 0)}

    def _campaign_list(self) -> dict:
        items = self.app.store.campaigns()
        used: dict = {}
        for p in self.app.store.all():
            for clip in p.get("clips", []):
                camp = campaigns.effective(clip, p.get("export", {}), items)
                if camp:
                    used[camp["id"]] = used.get(camp["id"], 0) + 1
        stream = clean_stream_format(self.app.store.settings().get("stream_format")).get("campaign", "")
        return {"campaigns": [self._campaign_view(c, used) for c in items], "stream": stream if campaigns.find(items, stream) else ""}

    def h_campaigns_get(self, qs):
        self._json(self._campaign_list())

    def _campaign(self, cid: str) -> dict:
        c = campaigns.find(self.app.store.campaigns(), cid)
        if c is None:
            raise ApiError(404, "That campaign doesn't exist any more.")
        return c

    def h_campaign_create(self, qs):
        body = self._body()
        new = campaigns.clean_campaign(body)
        if not new["name"]:
            raise ApiError(400, "Give the campaign a name.")
        if len(self.app.store.campaigns()) >= campaigns.MAX_CAMPAIGNS:
            raise ApiError(400, f"That is the most campaigns the app keeps ({campaigns.MAX_CAMPAIGNS}). Delete one you have finished.")
        new["id"], new["created"] = uuid.uuid4().hex[:8], time.time()
        self.app.store.update_campaigns(lambda items: items.append(new))
        self.app._status = None
        self._json({**self._campaign_list(), "saved": new["id"]}, 201)

    def h_campaign_update(self, qs, cid):
        self._campaign(cid)
        body = self._body()
        if "name" in body and not campaigns.clean_campaign({"name": body["name"]})["name"]:
            raise ApiError(400, "Give the campaign a name.")

        def apply(items):
            for i, c in enumerate(items):
                if c["id"] == cid:
                    items[i] = campaigns.clean_campaign(body, c)
        self.app.store.update_campaigns(apply)
        self._json({**self._campaign_list(), "saved": cid})

    def h_campaign_delete(self, qs, cid):
        c = self._campaign(cid)
        store = self.app.store
        store.update_campaigns(lambda items: items.remove(c))
        for f in campaigns.banner_files(c):
            (store.brand_dir / f).unlink(missing_ok=True)
        fmt = clean_stream_format(store.settings().get("stream_format"))
        if fmt.get("campaign") == cid:                                  # the streams were making clips for it
            fmt.pop("campaign")
            store.save_settings({"stream_format": fmt})
            if self.app.streams is not None:
                self.app.streams.apply_format()
                for p in store.all():
                    if p.get("stream"):
                        self.app.streams.apply_format_to(p["id"])
        self.app._status = None
        self._json(self._campaign_list())

    def h_campaign_stream(self, qs):
        """Which campaign the clips the streams make by themselves are for ("" = none). The streams being watched now follow it."""
        body = self._body()
        store = self.app.store
        cid = body.get("campaign") or ""
        if cid and campaigns.find(store.campaigns(), cid) is None:
            raise ApiError(404, "That campaign doesn't exist any more.")
        fmt = clean_stream_format(store.settings().get("stream_format"))
        if cid:
            fmt["campaign"] = cid
        else:
            fmt.pop("campaign", None)
        store.save_settings({"stream_format": fmt})
        self.app._status = None
        if self.app.streams is not None:
            self.app.streams.apply_format()
            for p in store.all():
                if p.get("stream"):
                    self.app.streams.apply_format_to(p["id"])
        self._json(self._campaign_list())

    def h_campaign_banner_post(self, qs, cid):
        """The campaign's banner picture (png with a transparent background is best)."""
        import cv2
        import numpy as np
        self._campaign(cid)
        name = re.sub(r"[^\w.\- ]+", "_", (qs.get("name") or ["banner"])[0])[-120:] or "banner"
        if Path(name).suffix.lower() in overlay.VIDEO_TYPES:
            return self._campaign_video_post(qs, cid, name)
        if Path(name).suffix.lower() not in LOGO_TYPES:
            raise ApiError(400, "Use a picture (png, jpg, webp) or a moving watermark (mp4, mov, webm, gif).")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if length > MAX_LOGO:
            self.close_connection = True
            raise ApiError(413, f"That picture is too big (the limit is {MAX_LOGO // (1024 * 1024)} MB).")
        data = self.rfile.read(length)
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED) if len(data) == length else None
        if img is None or img.ndim < 2 or min(img.shape[:2]) < 8:
            raise ApiError(400, "That doesn't look like a picture the app can read.")
        if max(img.shape[:2]) > 1400:
            f = 1400 / max(img.shape[:2])
            img = cv2.resize(img, (max(8, int(img.shape[1] * f)), max(8, int(img.shape[0] * f))), interpolation=cv2.INTER_AREA)
        ok, png = cv2.imencode(".png", img)
        if not ok:
            raise ApiError(400, "Couldn't use that picture.")
        store = self.app.store
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        rev = int(time.time() * 1000)
        dest = store.brand_dir / f"campaign_{cid}_{rev}.png"
        dest.write_bytes(png.tobytes())
        old: list = []

        def apply(items):
            for c in items:
                if c["id"] == cid:
                    old.extend(campaigns.banner_files(c))
                    c["banner"] = {"file": dest.name, "name": name, "w": int(img.shape[1]), "h": int(img.shape[0]), "rev": rev}
        store.update_campaigns(apply)
        for f in old:
            if f != dest.name:
                (store.brand_dir / f).unlink(missing_ok=True)
        self._json({**self._campaign_list(), "saved": cid}, 201)

    def _campaign_video_post(self, qs, cid, name):
        """A moving watermark for the campaign: a video or gif (usually on a green background). The video is kept as it is and a still picture of it,
        with the green cut out, is made for the previews. On every clip the video plays in a loop from the first frame to the last."""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if length > overlay.MAX_BYTES or (self.app.max_upload and length > self.app.max_upload):
            self.close_connection = True
            raise ApiError(413, f"That video is too big for a watermark (the limit is {overlay.MAX_BYTES // (1024 * 1024)} MB).")
        store = self.app.store
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        rev = int(time.time() * 1000)
        ext = Path(name).suffix.lower()
        video = store.brand_dir / f"campaign_{cid}_{rev}{ext}"
        poster = store.brand_dir / f"campaign_{cid}_{rev}.png"
        left = length
        with open(video, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left > 0:
            video.unlink(missing_ok=True)
            raise ApiError(400, "The upload was cut off. Try again.")
        want = (qs.get("key") or ["auto"])[0]                                    # auto = cut the green out when the picture has a green screen
        try:
            key = "green" if want == "green" or (want == "auto" and overlay.looks_green(video)) else ""
            w, h = overlay.make_poster(video, poster, key)
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            video.unlink(missing_ok=True)
            poster.unlink(missing_ok=True)
            raise ApiError(400, str(e) if isinstance(e, ValueError) else "That doesn't look like a video or gif the app can read.") from e
        old: list = []

        def apply(items):
            for c in items:
                if c["id"] == cid:
                    old.extend(campaigns.banner_files(c))
                    c["banner"] = {"file": poster.name, "video": video.name, "key": key, "name": name, "w": w, "h": h, "rev": rev}
        store.update_campaigns(apply)
        for f in old:
            if f not in (poster.name, video.name):
                (store.brand_dir / f).unlink(missing_ok=True)
        self._json({**self._campaign_list(), "saved": cid}, 201)

    def h_campaign_banner_video_get(self, qs, cid):
        c = self._campaign(cid)
        f = campaigns.banner_video(c)
        path = self.app.store.brand_dir / f if f else None
        if path is None or not path.is_file():
            raise ApiError(404, "No moving watermark.")
        self._send_file(path, cache="private, max-age=60")

    def h_campaign_banner_get(self, qs, cid):
        c = self._campaign(cid)
        f = campaigns.banner_file(c)
        path = self.app.store.brand_dir / f if f else None
        if path is None or not path.is_file():
            raise ApiError(404, "No banner yet.")
        self._send_file(path, "image/png", cache="private, max-age=60")

    def h_campaign_banner_delete(self, qs, cid):
        c = self._campaign(cid)
        self.app.store.update_campaigns(lambda items: [x.pop("banner", None) for x in items if x["id"] == cid])
        for f in campaigns.banner_files(c):
            (self.app.store.brand_dir / f).unlink(missing_ok=True)
        self._json({**self._campaign_list(), "saved": cid})

    def _campaign_look(self, choice, clip: dict | None, export: dict, brand_cfg: dict, logo_path):
        """(brand, logo file) a preview should use: the banner of the chosen campaign (or the clip's own) instead of the brand logo."""
        items = self.app.store.campaigns()
        if choice is not None and choice not in ("", "none") and not isinstance(choice, str):
            choice = None
        if choice is None:
            camp = campaigns.effective(clip or {}, export or {}, items)
        else:
            camp = campaigns.find(items, choice) if choice not in ("", "none") else None
        f = campaigns.banner_file(camp)
        if f and (self.app.store.brand_dir / f).is_file():
            return {**(brand_cfg or {}), **campaigns.banner_brand(camp)}, str(self.app.store.brand_dir / f)
        return brand_cfg, logo_path

    def h_logo_get(self, qs):
        path = self._logo_path()
        if not path:
            raise ApiError(404, "No logo yet.")
        self._send_file(Path(path), "image/png", cache="no-store")

    def h_logo_delete(self, qs):
        store = self.app.store
        old = (store.brand().get("logo") or {}).get("file")
        store.update_brand(lambda b: b.pop("logo", None))
        if old:
            (store.brand_dir / old).unlink(missing_ok=True)
        self._json(self._brand_info())

    # -- api: saved looks (your caption design, logo, bar, audio and format settings under a name)
    def h_look_save(self, qs):
        body = self._body()
        name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:40]
        if not name:
            raise ApiError(400, "Give the look a name.")
        p = self._project(str(body.get("project") or ""))
        store = self.app.store
        if name not in (store.brand().get("looks") or {}) and len(store.brand().get("looks") or {}) >= MAX_LOOKS:
            raise ApiError(400, f"That's a lot of looks (the limit is {MAX_LOOKS}). Delete some first.")
        snap = look_snapshot(p["export"])
        store.update_brand(lambda b: b.setdefault("looks", {}).__setitem__(name, snap))
        self._json(self._brand_info(), 201)

    def h_look_save_editor(self, qs):
        """Save what the Editor shows (framing, captions, shape, background, title, the panel numbers and the text design) under a name, so it can be
        picked later for the clips streams make (Streams, My custom design) or for a project (Looks). Changes no clip."""
        body = self._body()
        name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:40]
        if not name:
            raise ApiError(400, "Give the design a name.")
        store = self.app.store
        if name not in (store.brand().get("looks") or {}) and len(store.brand().get("looks") or {}) >= MAX_LOOKS:
            raise ApiError(400, f"That's a lot of looks (the limit is {MAX_LOOKS}). Delete some first.")
        merged = clean_options({k: body[k] for k in ("reframe", "caption_style", "format", "backdrop") if k in body}, dict(DEFAULTS))
        snap = {k: merged[k] for k in ("reframe", "caption_style", "format", "backdrop")}
        mode = body.get("title_mode")
        snap["hook"], snap["title_mode"] = mode != "none", (mode if mode in TITLE_MODES else "hook")
        snap["design"], snap["layout"] = clean_design(body.get("design")), clean_layout(body.get("layout"))
        store.update_brand(lambda b: b.setdefault("looks", {}).__setitem__(name, snap))
        self._json(self._brand_info(), 201)

    def h_look_delete(self, qs):
        name = (qs.get("name") or [""])[0]
        store = self.app.store
        if name not in (store.brand().get("looks") or {}):
            raise ApiError(404, "No look with that name.")
        store.update_brand(lambda b: b["looks"].pop(name, None))
        self._json(self._brand_info())

    def h_streams_look(self, qs):
        """Use a saved look (Design, Looks) for the clips streams make by themselves: its framing, captions, title, shape, text design, layout,
        logo and the rest. "" = no look. The streams being watched now and their projects follow it."""
        store = self.app.store
        name = str(self._body().get("name") or "")
        fmt = clean_stream_format(store.settings().get("stream_format"))
        if name:
            look = (store.brand().get("looks") or {}).get(name)
            if look is None:
                raise ApiError(404, "No look with that name.")
            fmt.update(stream_format_from_look(look))
            fmt["look"] = name
        else:
            fmt.pop("look", None)
        store.save_settings({"stream_format": clean_stream_format(fmt)})
        self.app._status = None
        if self.app.streams is not None:
            self.app.streams.apply_format()
            for p in store.all():
                if p.get("stream"):
                    self.app.streams.apply_format_to(p["id"])
        self._json({"stream_format": clean_stream_format(store.settings().get("stream_format"))})

    def h_project_apply_look(self, qs, pid):
        p = self._project(pid)
        name = str(self._body().get("name") or "")
        store = self.app.store
        brand_store = store.brand()
        look = (brand_store.get("looks") or {}).get(name)
        if look is None:
            raise ApiError(404, "No look with that name.")
        new = export_with_look(look, {**DEFAULTS, **p["settings"], **p["export"]}, brand_store)
        store.update(pid, lambda q: q.update(export=new))
        self._json(self.app.serialize(store.get(pid)))

    # -- api: the downloader (save a video or its sound from a link; nothing is clipped)
    def _local_only(self) -> None:
        if self.app.public and not self.app.tools:
            raise ApiError(501, "The downloader is only available in the version on your own computer.")

    def h_extensions(self, qs):
        self._json(self.app.extensions)

    def h_extension_file(self, qs, name, filename):
        f = addons.file_for(self.app, name, filename)
        if f is None:
            raise ApiError(404, "Not found.")
        self._send_file(f, "text/javascript; charset=utf-8" if f.suffix == ".js" else "text/css; charset=utf-8", cache="no-store")

    def h_downloads_list(self, qs):
        self._local_only()
        items = self.app.fetcher.items()
        for it in items:
            it["path"] = str(self.app.fetcher.dir / it["id"] / it["file"]) if it["status"] == "done" and it["file"] else ""
        self._json({"items": items, "folder": str(self.app.fetcher.dir),
                    "qualities": list(QUALITIES)})

    def h_downloads_add(self, qs):
        self._local_only()
        body = self._body()
        urls = body.get("urls") if isinstance(body.get("urls"), list) else [body.get("url")]
        urls = [u for u in urls if isinstance(u, str)]
        added = self.app.fetcher.add(urls, str(body.get("quality") or "best"), body.get("minutes", 30))
        if not added:
            raise ApiError(400, "Paste a link that starts with https:// (one per line, up to 10).")
        self._json({"items": self.app.fetcher.items()}, 201)

    # -- api: stream watches (add a channel, it clips live)
    def _streams(self):
        self._local_only()
        if self.app.streams is None:
            raise ApiError(404, "Stream watching isn't available on the website version.")
        return self.app.streams

    # -- stream radar: finds big live streams, tells you, and starts watching them
    def _radar(self):
        self._streams()
        return self.app.radar

    # -- look a streamer up (live now, streamed lately, posted lately) and clip what was found
    def h_streamer_look(self, qs):
        self._streams()
        query = str(self._body().get("query") or "").strip()
        if not query:
            raise ApiError(400, "Type a streamer's name, or paste the link of their channel.")
        try:
            self._json(self.app.streamer.look(query))
        except ValueError as e:
            raise ApiError(400, str(e))

    def h_streamer_watch(self, qs):
        self._streams()
        body = self._body()
        url = str(body.get("url") or "").strip()
        if not re.match(r"https?://", url):
            raise ApiError(400, "That is not a link.")
        try:
            self._json(self.app.radar.watch_url(url, str(body.get("name") or "")), 201)
        except ValueError as e:
            raise ApiError(400, str(e))

    # -- the app's maker: the licence code that takes the WantedClip mark off, and the (optional) usage count
    def h_licence_set(self, qs):
        """Type the free code to take the WantedClip mark off the clips; an empty box puts the mark back."""
        self._local_only()
        from .. import watermark as wm
        code = str(self._body().get("code") or "").strip()[:80]
        files = wm.key_files()
        if not code:
            for f in files:
                f.unlink(missing_ok=True)
        else:
            if not wm.matches(code):
                raise ApiError(400, "That code is not right. Check it and try again (capitals and dashes do not matter).")
            files[0].parent.mkdir(parents=True, exist_ok=True)
            files[0].write_text(code + "\n", encoding="utf-8")
        self.app._status = None
        self._json({"mark_removed": not wm.active()})

    def h_outro_file_post(self, qs):
        """Your own end card: a video or gif of up to 10 seconds. It is kept as it is and fitted to each clip when the clip is exported."""
        self._local_only()
        name = re.sub(r"[^\w.\- ]+", "_", (qs.get("name") or ["end-card"])[0])[-100:] or "end-card"
        ext = Path(name).suffix.lower()
        if ext not in outro_mod.VIDEO_TYPES:
            raise ApiError(400, "Use a video or gif (mp4, mov, webm, gif).")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if length > overlay.MAX_BYTES:
            self.close_connection = True
            raise ApiError(413, f"That file is too big for an end card (the limit is {overlay.MAX_BYTES // (1024 * 1024)} MB).")
        store = self.app.store
        store.brand_dir.mkdir(parents=True, exist_ok=True)
        rev = int(time.time() * 1000)
        dest = store.brand_dir / f"outro_{rev}{ext}"
        left = length
        with open(dest, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left > 0:
            dest.unlink(missing_ok=True)
            raise ApiError(400, "The upload was cut off. Try again.")
        try:
            info = probe(str(dest))
            if info.duration <= 0.2:
                raise ValueError("That has no length the app can read.")
        except (RuntimeError, ValueError, OSError) as e:
            dest.unlink(missing_ok=True)
            raise ApiError(400, "That doesn't look like a video or gif the app can read.") from e
        old = str(store.settings().get("outro_file") or "")
        store.save_settings({"outro_file": dest.name, "outro_rev": rev, "outro_file_name": name, "outro": "custom"})
        if old and old != dest.name:
            (store.brand_dir / old).unlink(missing_ok=True)
        self.app._status = None
        self._json({**self.app.outro_public(), "seconds_of_file": round(info.duration, 1), "trimmed": info.duration > outro_mod.CUSTOM_MAX}, 201)

    def h_outro_file_get(self, qs):
        self._local_only()
        name = str(self.app.store.settings().get("outro_file") or "")
        f = self.app.store.brand_dir / name if name else None
        if not f or not f.is_file():
            raise ApiError(404, "No end card file.")
        self._send_file(f, cache="no-store")

    def h_outro_file_delete(self, qs):
        self._local_only()
        store = self.app.store
        old = str(store.settings().get("outro_file") or "")
        patch = {"outro_file": "", "outro_file_name": "", "outro_rev": int(time.time() * 1000)}
        if store.settings().get("outro") == "custom":
            patch["outro"] = "builtin"
        store.save_settings(patch)
        if old:
            (store.brand_dir / old).unlink(missing_ok=True)
        self.app._status = None
        self._json(self.app.outro_public())

    def h_outro_preview(self, qs):
        """A picture of the end card the app draws, with the words as they are now (the page sends them, so the picture follows the boxes while you type)."""
        self._local_only()
        s = self.app.store.settings()
        def pick(key, limit, default):
            return outro_mod.clean_text((qs.get(key) or [s.get(f"outro_{key}") or ""])[0], limit) or default
        cfg = {"mode": "builtin", "title": pick("title", 60, outro_mod.DEFAULT_TITLE), "name": pick("name", 24, outro_mod.DEFAULT_NAME), "line": pick("line", 60, outro_mod.DEFAULT_LINE), "seconds": 3.0}
        work = Path(tempfile.mkdtemp(prefix="wc_outro_"))
        try:
            jpg = outro_mod.preview_jpg((540, 960), cfg, work)
        except RuntimeError as e:
            raise ApiError(501, "This computer's ffmpeg can't draw the preview.") from e
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self._send(200, jpg, "image/jpeg")

    def h_plan_get(self, qs):
        self._local_only()
        self._json(licence_mod.plan())

    def h_plan_set(self, qs):
        """Paste the licence key from the receipt email (it is checked with Gumroad); an empty key takes the subscription off this computer."""
        self._local_only()
        key = licence_mod.clean_key(self._body().get("key"))
        try:
            data = licence_mod.activate(key) if key else licence_mod.remove()
        except licence_mod.LicenceError as e:
            raise ApiError(400, str(e))
        self.app._status = None
        self._json(data)

    def h_ffmpeg_get(self, qs):
        self._local_only()
        self._json(self.app.ffmpeg_fetch.state())

    def h_ffmpeg_update(self, qs):
        self._local_only()
        started = self.app.ffmpeg_fetch.start()
        self._json({**self.app.ffmpeg_fetch.state(), "started": started}, 202)

    def h_stats_get(self, qs):
        self._local_only()
        self._json(self.app.stats.state())

    def h_stats_set(self, qs):
        self._local_only()
        body = self._body()
        if not isinstance(body.get("choice"), bool):
            raise ApiError(400, "Say yes or no.")
        state = self.app.stats.choose(body["choice"], str(body.get("name") or ""))
        self.app._status = None
        if body["choice"]:
            self.app.stats.start()
        self._json(state)

    def h_radar_get(self, qs):
        self._json(self._radar().state())

    def h_radar_save(self, qs):
        try:
            self._json(self._radar().save(self._body()))
        except ValueError as e:
            raise ApiError(400, str(e))

    def h_radar_check(self, qs):
        r = self._radar()
        r.check_async()
        self._json(r.state())

    def h_radar_top(self, qs):
        """The most watched live streams right now (Twitch and YouTube), no words needed."""
        self._json(self._radar().top_live(fresh=bool(qs.get("fresh"))))

    def h_radar_watch(self, qs):
        r = self._radar()
        key = str(self._body().get("key") or "")
        try:
            w = r.watch_now(key)
        except KeyError:
            raise ApiError(404, "That stream isn't live any more, or the list is out of date. Press Look now.")
        except ValueError as e:
            raise ApiError(400, str(e))
        self._json(w, 201)

    def h_radar_events(self, qs):
        try:
            since = int((qs.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        self._json(self._radar().events_since(since))

    def h_streams_list(self, qs):
        st = self._streams()
        self._json({"watches": st.list(), "disk": st.disk_info()})

    def _preview_mark(self, body: dict) -> tuple:
        """The watermark a preview shows: the one in the request (being edited), else the saved one."""
        from .. import watermark
        st = self.app.store.settings()
        return watermark.effective(body["watermark_text"] if "watermark_text" in body else st.get("watermark_text"),
                                   body["watermark_pos"] if "watermark_pos" in body else st.get("watermark_pos"))

    def h_editor_state(self, qs):
        """What the Editor tab needs: the limits of every number, the saved look of stream clips, and clips to look at."""
        st = self.app.store
        fmt = clean_stream_format(st.settings().get("stream_format"))
        samples, projects = [], []
        for p in st.all():
            if not (p.get("source") and Path(p["source"]).is_file()):
                continue
            clips = p.get("clips", [])
            if clips:
                projects.append({"id": p["id"], "title": p.get("title", ""), "clips": len(clips), "stream": bool(p.get("stream"))})
            for i, c in enumerate(clips[:6]):
                samples.append({"pid": p["id"], "idx": i, "label": f"{p.get('title', '')}: {c.get('title', '')}"[:80], "seconds": round(float(c["end"]) - float(c["start"]), 1)})
        self._json({"limits": {k: {"min": lo, "max": hi, "default": d, "label": text} for k, (lo, hi, d, text) in LAYOUT_LIMITS.items()},
                    "stream": fmt, "samples": samples[:40], "projects": projects[:40], "fonts": list(CAPTION_FONTS),
                    "hook_styles": {k: v["label"] for k, v in HOOK_STYLES.items()}, "settings": {k: st.settings().get(k) for k in ("caption_style", "format", "backdrop", "title_mode", "hook", "watermark_text", "watermark_pos")}})

    def h_editor_sample_preview(self, qs):
        """The preview of the Editor with its made-up picture (when there is no real clip to look at). Nothing is saved."""
        body = self._body()
        style = body["caption_style"] if body.get("caption_style") in CAPTION_STYLES else "pop"
        fmt = body["format"] if body.get("format") in FORMATS else "vertical"
        mode = body["reframe"] if body.get("reframe") in REFRAMES else "facecam"
        backdrop = body["backdrop"] if body.get("backdrop") in BACKDROPS else "blur"
        layout = clean_layout(body.get("layout"))
        if "face_box" not in layout and mode in ("facecam", "facecam_up"):
            x0, y0, x1, y1 = preview_mod.SAMPLE_FACE_BOX
            layout["face_box"] = [round(x0 / 12.8, 1), round(y0 / 7.2, 1), round(x1 / 12.8, 1), round(y1 / 7.2, 1)]
        title = str(body.get("title_text") or "").strip()[:80]
        full_w, full_h = output_size("1080", fmt)
        scale = _preview_pixels(body) / max(full_w, full_h)
        size = (int(round(full_w * scale / 2) * 2), int(round(full_h * scale / 2) * 2))
        sample_brand, sample_logo = self._campaign_look(body.get("campaign") or "none", None, {}, {}, None)        # a campaign's banner, when one is chosen to look at
        try:
            t = body.get("t")
            jpg = render_preview("", preview_mod._SampleClip(), preview_mod.sample_words(), t=float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else 1.6,
                                 size=size, mode=mode, caption_style=style,
                                 design=clean_design(body.get("design")), hook_on=bool(body.get("hook", True)), backdrop=backdrop, title_text=title,
                                 layout=layout, frame=preview_mod.sample_frame(), mark=self._preview_mark(body), guides=bool(body.get("guides")),
                                 brand=sample_brand, logo=sample_logo)
        except RuntimeError as e:
            raise ApiError(501, str(e))
        self._send(200, jpg, "image/jpeg")

    def h_editor_ask(self, qs):
        """Talk to the Editor: a sentence in, a short reply and a list of checked changes out. Nothing is saved here; the browser applies them."""
        from .. import editorchat
        body = self._body()
        message = editorchat.clean_message(body.get("message"))
        if not message:
            raise ApiError(400, "Type what you want changed first.")
        try:
            llm = self.app.writing_llm()
            self._json(editorchat.ask(llm, message, body.get("state"), body.get("history")))
        except LLMError as e:
            text = str(e)
            if text.startswith("No AI is set up"):
                raise ApiError(400, text)
            raise ApiError(502, f"The AI couldn't answer right now: {text[:200]}")

    def h_editor_apply(self, qs):
        """The Update button. target "streams": the look every stream clip gets from now on, and the streams being watched now; "all-streams":
        also every stream project already in your list; or one project's id. reexport: make the clips that were already exported again."""
        body = self._body()
        st, streams = self.app.store, self.app.streams
        target = str(body.get("target") or "streams")
        current = clean_stream_format(st.settings().get("stream_format"))
        wanted = {k: body[k] for k in ("reframe", "caption_style", "format", "backdrop", "title_mode") if k in body}
        if "watermark_text" in body or "watermark_pos" in body:         # the watermark is the same on every clip: saved once for everything
            from .. import watermark
            mark_patch = {}
            if "watermark_text" in body:
                mark_patch["watermark_text"] = watermark.clean_text(body["watermark_text"])
            if watermark.clean_pos(body.get("watermark_pos")):
                mark_patch["watermark_pos"] = watermark.clean_pos(body["watermark_pos"])
            st.save_settings(mark_patch)
        pids: list[str] = []
        if target in ("streams", "all-streams"):
            if streams is None:
                raise ApiError(400, "Streams aren't available here.")
            new = clean_stream_format({**{k: v for k, v in current.items() if k in ("quality", "keep_minutes", "campaign", "after")}, **wanted,
                                       "layout": body.get("layout"), "design": body.get("design"), "editor": True})
            st.save_settings({"stream_format": new})
            self.app._status = None
            streams.apply_format()
            if target == "all-streams":
                pids = [p["id"] for p in st.all() if p.get("stream")]
                for pid in pids:
                    streams.apply_format_to(pid)
            else:
                pids = streams.running_projects()
        else:
            p = self._project(target)
            merged = clean_options(wanted, {**DEFAULTS, **p["settings"], **p["export"]})
            new_export = export_from(merged)
            new_export["design"] = clean_design(body.get("design")) if "design" in body else clean_design(p["export"].get("design"))
            new_export["layout"] = clean_layout(body.get("layout")) if "layout" in body else clean_layout(p["export"].get("layout"))
            new_export["brand"] = clean_brand(p["export"].get("brand"))
            st.update(target, lambda q: q.update(export=new_export))
            pids = [target]
        queued = 0
        if body.get("reexport"):
            for pid in pids:
                p = st.get(pid) or {}
                todo = [i for i, c in enumerate(p.get("clips", [])) if c.get("render") == "done"]
                if todo:
                    self.app.manager.submit_render(pid, todo)
                    queued += len(todo)
        self._json({"projects": len(pids), "queued": queued})

    # -- accounts (see account.py) and the owner's dashboard
    def _acct(self, fn):
        try:
            out = fn()
        except account_mod.AccountError as e:
            raise ApiError(400, str(e))
        self.app._status = None
        return out

    def h_account_get(self, qs):
        self._json(self.app.account.state())

    def h_account_sign_up(self, qs):
        b = self._body()
        self._json(self._acct(lambda: self.app.account.sign_up(str(b.get("email") or ""), str(b.get("password") or ""), bool(b.get("consent")))))

    def h_account_sign_in(self, qs):
        b = self._body()
        self._json(self._acct(lambda: self.app.account.sign_in(str(b.get("email") or ""), str(b.get("password") or ""))))

    def h_account_sign_out(self, qs):
        self._json(self._acct(self.app.account.sign_out))

    def h_account_check(self, qs):
        self._json(self._acct(self.app.account.check_in))

    def h_account_delete(self, qs):
        if self._body().get("confirm") is not True:
            raise ApiError(400, "Confirm that you want your account and its data deleted.")
        self._json(self._acct(self.app.account.delete_account))

    def _owner_only(self) -> None:
        if not self.app.account.state().get("is_admin"):
            raise ApiError(403, "Only the owner can open this.")

    def h_admin_users(self, qs):
        self._owner_only()
        self._json({"users": self._acct(lambda: self.app.account.admin_users((qs.get("search") or [""])[0])), "summary": self._acct(self.app.account.admin_summary)})

    def h_admin_disable(self, qs):
        self._owner_only()
        b = self._body()
        self._acct(lambda: self.app.account.admin_disable(str(b.get("user") or ""), bool(b.get("disabled")), str(b.get("reason") or "")))
        self._json({"ok": True})

    def h_admin_limit(self, qs):
        self._owner_only()
        b = self._body()
        try:
            self._acct(lambda: self.app.account.admin_limit(str(b.get("user") or ""), b.get("limit")))
        except (TypeError, ValueError):
            raise ApiError(400, "The limit must be a whole number of clips a month, or empty for none.")
        self._json({"ok": True})

    def h_admin_reset_device(self, qs):
        self._owner_only()
        self._acct(lambda: self.app.account.admin_reset_device(str(self._body().get("user") or "")))
        self._json({"ok": True})

    def h_admin_downloads(self, qs):
        """How many times each release file was downloaded (GitHub counts it, nothing about who)."""
        self._owner_only()
        now = time.time()
        cached = getattr(self.app, "_downloads", None)
        if cached and now - cached[0] < 600:
            return self._json({"releases": cached[1]})
        from .. import updater
        try:
            from ..net import relaxed_context
            req = urllib.request.Request(f"{updater.API}/repos/{updater.REPO}/releases?per_page=12", headers={"User-Agent": "WantedClip", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=15, context=relaxed_context()) as r:
                data = json.loads(r.read(2_000_000).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - GitHub did not answer: the numbers are simply not there this time
            raise ApiError(502, "GitHub did not answer. Try again in a minute.")
        rel = [{"tag": x.get("tag_name", ""), "published": (x.get("published_at") or "")[:10],
                "files": [{"name": a.get("name", ""), "downloads": int(a.get("download_count") or 0)} for a in (x.get("assets") or []) if a.get("name", "").lower().endswith((".zip", ".exe"))]}
               for x in data if isinstance(x, dict)]
        self.app._downloads = (now, rel)
        self._json({"releases": rel})

    def h_jobs(self, qs):
        """What the exporter is doing right now (the Clips page shows it while clips are waiting)."""
        self._json(self.app.manager.snapshot())

    def h_clips_day(self, qs):
        """Every clip the streams have made, newest first, from all projects: one list to look through, post or skip."""
        from ..titles import video_label
        rows = []
        for p in self.app.store.all():
            if not (p.get("stream") or p.get("edit")):                      # clips of streams, and videos you made in the video editor
                continue
            streamer = "Video editor" if p.get("edit") else (video_label(p.get("title", "")) or p.get("title", ""))
            for i, c in enumerate(p.get("clips", [])):
                ready = c.get("render") == "done" and bool(c.get("file"))
                say = ""
                if c.get("render") == "queued":
                    say = "Waiting its turn" + (": " + p["message"].split(": ", 1)[1] if str(p.get("message", "")).startswith("Waiting to export: ") else "")
                elif c.get("render") == "rendering":
                    msg = str(p.get("message") or "")
                    say = msg if msg.startswith("Listening") else f"Exporting {int(float(c.get('pct') or 0) * 100)}%"
                mine = campaigns.effective(c, p.get("export") or {}, self.app.store.campaigns())
                rows.append({"pid": p["id"], "idx": i, "uid": c.get("uid"), "say": say, "campaign": (mine or {}).get("id", ""), "campaign_own": c.get("campaign") or "", "title": c.get("title", ""), "hook": c.get("hook", ""),
                             "rating": int(round(float(c.get("score") or 0))), "reason": c.get("reason", ""), "streamer": streamer,
                             "made": float(c.get("made") or p.get("created") or 0), "render": c.get("render", "none"), "ready": ready,
                             "error": c.get("error", ""), "youtube": c.get("youtube") if self._on_this_channel(c) else None, "skipped": bool(c.get("skipped")),
                             "other_channel": (c.get("youtube") or {}).get("channel", "") if c.get("youtube") and not self._on_this_channel(c) else "",
                             "seconds": round(float(c["end"]) - float(c["start"]), 1), "start": c["start"], "file": c.get("file")})
        rows.sort(key=lambda r: -r["made"])
        rows = rows[:200]
        for r in rows:                                             # two streamers' clips made within two minutes of each other are probably the same moment
            for o in rows:
                if o["pid"] != r["pid"] and abs(o["made"] - r["made"]) <= 120 and o["streamer"].lower() != r["streamer"].lower():
                    r["similar"] = {"streamer": o["streamer"], "title": o["title"], "seconds": int(abs(o["made"] - r["made"]))}
                    break
        self._json({"clips": rows})

    def h_clip_skip(self, qs, pid, idx):
        """Mark a clip as skipped (not going to be posted) or bring it back."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        skip = bool(self._body().get("skip", True))
        def apply(q):
            c = q["clips"][i]
            if skip:
                c["skipped"] = True
            else:                                                  # you brought it back on purpose: it is never put aside again as "the same moment"
                c.pop("skipped", None)
                c.pop("skipped_why", None)
                c["keep_both"] = True
        self.app.store.update(pid, apply)
        self._json({"skipped": skip})

    def h_streams_install_helper(self, qs):
        """One click for the live chat helper (pip install chat-downloader), so nobody has to type a command."""
        self._streams()
        try:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "chat-downloader"], capture_output=True, text=True, timeout=300,
                               errors="replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ApiError(500, f"Couldn't install it: {e}")
        if r.returncode != 0:
            raise ApiError(500, "Couldn't install it: " + (r.stderr or r.stdout)[-300:])
        importlib.invalidate_caches()
        self.app._status = None
        self._json({"ok": True})

    def _power_state(self) -> dict:
        lid = power_mod.lid_state()
        return {"supported": power_mod.supported(), "keeping_awake": bool(self.app.keepawake.keeping), "lid": lid,
                "lid_sleeps": bool(lid and (lid["ac"] != power_mod.DO_NOTHING or lid["dc"] != power_mod.DO_NOTHING)), "needs_awake": self.app._needs_awake()}

    def h_power_get(self, qs):
        self._local_only()
        self._json(self._power_state())

    def h_power_lid(self, qs):
        """Closing the lid: "keep" = do nothing (the streams keep being watched), "normal" = sleep again."""
        self._local_only()
        mode = self._body().get("mode")
        if mode not in ("keep", "normal"):
            raise ApiError(400, "Choose keep or normal.")
        try:
            power_mod.set_lid(power_mod.DO_NOTHING if mode == "keep" else power_mod.SLEEP)
        except RuntimeError as e:
            raise ApiError(400, str(e))
        self._json(self._power_state())

    def h_selfcheck(self, qs):
        """Try everything the app depends on and say what works. A link to try opening can be given (a live stream is best);
        otherwise it uses the biggest live YouTube stream the radar found, or an ordinary video."""
        self._local_only()
        url = str(self._body().get("url") or "").strip()
        if url and not re.match(r"https?://", url):
            raise ApiError(400, "Paste a link that starts with https://")
        if not url and self.app.radar is not None:
            live = [i for i in self.app.radar.found.values() if i.get("platform") == "youtube"]
            if live:
                url = max(live, key=lambda i: i.get("viewers") or 0)["url"]
        rows = selfcheck.run_checks(self.app, url)
        self._json({"rows": rows, "report": selfcheck.report(rows), "tried": url or selfcheck.ZOO})

    def h_streams_update_downloader(self, qs):
        """One click to update yt-dlp (the part that opens YouTube streams) when YouTube changed and recordings fail."""
        self._streams()
        try:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"], capture_output=True, text=True, timeout=600, errors="replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ApiError(500, f"Couldn't update it: {e}")
        if r.returncode != 0:
            raise ApiError(500, "Couldn't update it: " + (r.stderr or r.stdout)[-300:])
        try:
            v = subprocess.run([sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"], capture_output=True, text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            v = ""
        self._json({"ok": True, "version": v})

    def h_streams_start(self, qs):
        st = self._streams()
        body = self._body()
        url = str(body.get("url") or "").strip()
        if not re.match(r"https?://", url):
            raise ApiError(400, "Paste the link of a channel or a live stream (it starts with https://).")

        def num(key, lo, hi, default):
            v = body.get(key, default)
            return int(max(lo, min(hi, v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else default
        try:
            w = st.start(url, name=str(body.get("name") or "").strip(), sensitivity=num("sensitivity", 50, 95, 75),
                         autoclip=num("autoclip", 0, 100, 60), buildup=num("buildup", 5, 600, 15),
                         auto_export=bool(body.get("auto_export", st.default_auto_export)), lookback=num("lookback", 0, 1000, 0))
        except ValueError as e:
            raise ApiError(400, str(e))
        self._json(w, 201)

    def _stream_call(self, fn, *args):
        try:
            return fn(*args)
        except KeyError:
            raise ApiError(404, "No such stream watch.")
        except ValueError as e:
            raise ApiError(400, str(e))

    def h_streams_clean_empty(self, qs):
        st = self._streams()
        self._json({"removed": self._stream_call(st.clean_empty)})

    def h_stream_stop(self, qs, wid):
        st = self._streams()
        self._stream_call(st.stop, wid)
        self._json({"ok": True})

    def h_stream_clip_now(self, qs, wid):
        st = self._streams()
        secs = self._body().get("seconds", 45)
        m = self._stream_call(st.clip_now, wid, float(max(10, min(180, secs))) if isinstance(secs, (int, float)) else 45.0)
        self._json({"moment": m})

    def h_stream_export_all(self, qs, wid):
        st = self._streams()
        self._json({"queued": self._stream_call(st.export_all, wid)})

    def h_stream_auto_export(self, qs, wid):
        st = self._streams()
        on = bool(self._body().get("on"))
        self._json({"auto_export": on, "queued": self._stream_call(st.set_auto_export, wid, on)})

    def h_stream_moment_clip(self, qs, wid, n):
        st = self._streams()
        self._json({"moment": self._stream_call(st.clip_moment, wid, int(n))})

    def h_stream_delete(self, qs, wid):
        st = self._streams()
        self._stream_call(st.remove, wid)
        self._json({"ok": True})

    def _download_item(self, did: str) -> dict:
        self._local_only()
        it = self.app.fetcher.get(did)
        if it is None:
            raise ApiError(404, "No such download.")
        return it

    def h_download_cancel(self, qs, did):
        self._download_item(did)
        self.app.fetcher.cancel(did)
        self._json({"ok": True})

    def h_download_stop(self, qs, did):
        self._download_item(did)
        self.app.fetcher.finish(did)
        self._json({"ok": True})

    def h_download_delete(self, qs, did):
        self._download_item(did)
        self.app.fetcher.remove(did, delete_file=(qs.get("file") or [""])[0] == "1")
        self._json({"items": self.app.fetcher.items()})

    def h_download_open(self, qs, did):
        self._download_item(did)
        if self.app.public:
            raise ApiError(501, "There's no folder to open here. Use the save button to get the file.")
        _open_folder(self.app.fetcher.dir / did)
        self._json({"ok": True})

    def h_media_download(self, qs, did):
        self._download_item(did)
        f = self.app.fetcher.file_path(did)
        if f is None:
            raise ApiError(404, "That download isn't finished or the file is gone.")
        self._send_file(f, download=f.name, cache="no-store")

    # -- api: the video editor (edits made of clips: timeline, preview, export)
    def _edits(self) -> Edits:
        self._local_only()
        return self.app.edits

    def _ve(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except EditError as e:
            raise ApiError(404 if "does not exist" in str(e) else 400, str(e))

    def h_ve_list(self, qs):
        ed = self._edits()
        self._json({"edits": [editdoc.summary(d) for d in ed.all()]})

    def h_ve_library(self, qs):
        """What can be added to an edit: the exported clips of every project, and the finished downloads."""
        self._edits()
        store, clips = self.app.store, []
        from ..titles import video_label
        for p in store.all():
            for i, c in enumerate(p.get("clips", [])):
                if c.get("render") == "done" and c.get("file") and (store.dir(p["id"]) / c["file"]).is_file():
                    clips.append({"pid": p["id"], "idx": i, "title": c.get("title") or f"Clip {i + 1}", "project": video_label(p.get("title", "")) or p.get("title", ""),
                                  "seconds": round(float(c["end"]) - float(c["start"]), 1), "made": float(c.get("made") or p.get("created") or 0)})
        clips.sort(key=lambda r: -r["made"])
        downloads = [{"id": it["id"], "title": it.get("title") or it["id"], "size": it.get("size", 0)} for it in self.app.fetcher.items() if it["status"] == "done" and it["file"]]
        library = [{"id": x["id"], "name": x.get("name") or x["id"], "about": x.get("about", ""), "builtin": bool(x.get("builtin")), "seconds": x.get("duration")} for x in songs(store.brand())]
        effects = self._sfx_public()
        self._json({"clips": clips[:300], "downloads": downloads[:100], "songs": library, "sfx": effects, "translate": bool(store.settings().get("translate", True))})

    def _clip_panels(self, p: dict, c: dict, f: Path) -> dict | None:
        """Where the camera and the gameplay sit in an exported clip (its two panels), worked out the way the export placed them, so the video editor can move
        them. None for a clip that is not made of two panels (follow the player, whole screen, a video you made in the editor), or one with the dynamic zoom."""
        exp = p.get("export") or {}
        mode = c.get("layout")
        if mode not in ("facecam", "facecam_up") or exp.get("zoom", "off") != "off":
            return None
        try:
            info = media.probe(str(f))
            import numpy as np
            from .. import render as render_mod
            trace: list = []
            render_mod._compose_facecam(np.zeros((180, 320, 3), np.uint8), info.width, info.height, (240, 120, 316, 176), mode == "facecam_up", exp.get("backdrop", "black"),
                                        {**(exp.get("layout") or {}), **(c.get("framing") or {})}, trace)
        except Exception:  # noqa: BLE001 - no panels: the clip is simply not offered the controls
            return None
        rects = {str(name).lower(): [int(x0), int(y0), int(x1), int(y1)] for name, x0, y0, x1, y1 in trace}
        return {"w": info.width, "h": info.height, "game": rects["game"], "face": rects["face"]} if "game" in rects and "face" in rects else None

    FRAMING_KEYS = ("game_zoom", "game_x", "game_y", "face_zoom", "face_pan_x", "face_pan_y")        # what the video editor can frame again from the recording

    def _clip_origin(self, p: dict, idx: int, titled: bool) -> dict | None:
        """Where a video of the editor came from, so its picture can be made again from the original recording: only for a clip made of two panels whose cut is the
        recording's own time (not tightened)."""
        exp, c = p.get("export") or {}, p["clips"][idx]
        if c.get("layout") not in ("facecam", "facecam_up") or exp.get("tighten", "off") != "off" or not c.get("uid"):
            return None
        return {"pid": p["id"], "idx": idx, "uid": c["uid"], "start": round(float(c["start"]), 3), "titled": bool(titled),
                "layout": clean_layout({**(exp.get("layout") or {}), **(c.get("framing") or {})})}

    def _origin_of(self, eid: str, mid: str):
        ed = self._edits()
        doc = self._ve(ed.get, eid)
        m = doc["media"].get(mid)
        o = (m or {}).get("origin")
        if not o:
            raise ApiError(400, "This video doesn't come from one of your clips with the camera and the gameplay, so it can't be framed again.")
        p = self.app.store.get(o["pid"])
        if not p or not 0 <= o["idx"] < len(p["clips"]) or p["clips"][o["idx"]].get("uid") != o.get("uid"):
            raise ApiError(404, "The clip this video came from is gone.")
        src = p.get("source")
        if not (src and Path(src).is_file()):
            raise ApiError(404, "The original recording is gone (it was deleted), so the picture can't be framed again from it.")
        return ed, doc, m, o, p

    def _framing_layout(self, o: dict, wanted) -> dict:
        """The layout of the clip with what you chose for the six framing numbers (every one of them, so a slider back at its start really goes back)."""
        from .. import layout as lay
        wanted = wanted if isinstance(wanted, dict) else {}
        base = {k: v for k, v in (o.get("layout") or {}).items() if k not in self.FRAMING_KEYS}
        return clean_layout({**base, **{k: wanted.get(k, lay.default(k)) for k in self.FRAMING_KEYS}})

    def h_ve_reframe_preview(self, qs, eid, mid):
        """A picture from the original recording with the camera and the gameplay framed the way the sliders say, at second t of this video (nothing is saved)."""
        ed, doc, m, o, p = self._origin_of(eid, mid)
        body = self._body()
        try:
            t = max(0.0, min(float(m["duration"]), float(body.get("t") or 0.0)))
        except (TypeError, ValueError):
            t = 0.0
        jpg = self._preview_for(p, {"clip": o["idx"], "t": round(o["start"] + t, 3), "layout": self._framing_layout(o, body.get("layout")), "hook": bool(o.get("titled")), "size": "small"})
        self._send(200, jpg, "image/jpeg")

    def h_ve_reframe(self, qs, eid, mid):
        """Make one part of the timeline again from the original recording with the camera and the gameplay framed the way you chose. The sound of the video stays as it is."""
        ed, doc, m, o, p = self._origin_of(eid, mid)
        body = self._body()
        piece = next((x for x in doc["main"] if x["id"] == body.get("piece") and x["media"] == mid), None)
        if not piece:
            raise ApiError(404, "That part is not on the timeline any more.")
        a, b = float(piece["in"]), float(piece["out"])
        mix = self._framing_layout(o, body.get("layout"))
        folder = ed.dir(eid) / "media"
        tmp = folder / f"again_{secrets.token_hex(3)}"
        try:
            made = self.app.manager.render_range(o["pid"], o["idx"], tmp, o["start"] + a, o["start"] + b, mix, bool(o.get("titled")))
        except ValueError as e:
            raise ApiError(400, f"The part couldn't be made again: {e}")
        except Exception as e:  # noqa: BLE001 - shown to you, with the real reason
            shutil.rmtree(tmp, ignore_errors=True)
            raise ApiError(500, f"The part couldn't be made again: {_jobs_friendly(e)}")
        copy = folder / f"clip_{int(time.time() * 1000)}_{secrets.token_hex(2)}.mp4"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", made, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(m["path"]), "-map", "0:v:0", "-map", "1:a:0?",
                            "-c", "copy", "-shortest", "-movflags", "+faststart", str(copy)], capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or not copy.is_file():                    # the sound could not be put under it: the new part keeps the sound it was made with
            shutil.move(made, copy)
        shutil.rmtree(tmp, ignore_errors=True)
        new = self._ve(ed.add_media, eid, copy, m["name"], owned=True)
        if m.get("panels"):
            ed.set_panels(eid, new["id"], m["panels"])
        ed.set_origin(eid, new["id"], {**o, "start": round(o["start"] + a, 3), "layout": mix})
        doc = ed.get(eid)
        length = round(min(float(doc["media"][new["id"]]["duration"]), b - a), 3)
        main = [{**x, "media": new["id"], "in": 0.0, "out": length} if x["id"] == piece["id"] else x for x in doc["main"]]
        ed.save(eid, {"main": main})
        self._json({"doc": editdoc.public_doc(ed.get(eid)), "media": editdoc.public_media(ed.get(eid)["media"][new["id"]])})

    def _ve_add_from(self, eid: str, body: dict) -> dict:
        """Add a video to the edit from what the browser asked for: a clip of the app, a finished download, or a file on this computer. Returns the medium."""
        ed, store = self.app.edits, self.app.store
        if isinstance(body.get("clip"), dict):
            p = self._project(str(body["clip"].get("pid") or ""))
            c = p["clips"][self._clip_index(p, str(body["clip"].get("idx")))]
            f = store.dir(p["id"]) / (c.get("file") or "-")
            if not c.get("file") or not f.is_file():
                raise ApiError(404, "This clip hasn't been exported yet.")
            folder = ed.dir(eid) / "media"
            folder.mkdir(parents=True, exist_ok=True)
            copy = folder / f"clip_{int(time.time() * 1000)}_{secrets.token_hex(2)}{f.suffix}"
            title_text = ""
            if body.get("untitled") and not body.get("as_sound"):        # the clip again without its words on the picture: they come back as a text you can change
                title_text = screen_title(p["export"], p.get("title", ""), c) or (c.get("hook") or "") if p["export"].get("hook") else ""
                made = None
                try:
                    made = self.app.manager.render_untitled(p["id"], self._clip_index(p, str(body["clip"].get("idx"))), folder / f"plain_{secrets.token_hex(2)}")
                except Exception:  # noqa: BLE001 - if it can't be made again, the exported clip is used as it is
                    made = None
                if made and Path(made).is_file():
                    copy = copy.with_suffix(".mp4")
                    shutil.move(made, copy)
                    shutil.rmtree(Path(made).parent, ignore_errors=True)
                else:
                    title_text = ""
                    shutil.copy2(f, copy)
            else:
                shutil.copy2(f, copy)                                    # the edit keeps its own copy: re-exporting the clip later must not change it
            if not body.get("as_sound"):
                camp = campaigns.effective(c, p["export"], store.campaigns())
                ed.remember_campaign(eid, camp["id"] if camp else "")        # the finished video is for the campaign of the first clip in it
            try:
                if body.get("as_sound"):
                    return self._ve(ed.add_audio, eid, copy, c.get("title") or f.stem, move=True)
                medium = self._ve(ed.add_media, eid, copy, c.get("title") or f.stem, owned=True)
                panels = self._clip_panels(p, c, f)                          # the camera and the gameplay can be moved when the clip is made of two panels
                if panels:
                    ed.set_panels(eid, medium["id"], panels)
                    medium = {**medium, "panels": panels}
                origin = self._clip_origin(p, self._clip_index(p, str(body["clip"].get("idx"))), titled=not title_text)      # and framed again from the recording while it is still there
                if origin:
                    ed.set_origin(eid, medium["id"], origin)
                    medium = {**medium, "origin": origin}
                if title_text:
                    medium = {**medium, "title_text": title_text}
                return medium
            except ApiError:
                copy.unlink(missing_ok=True)
                raise
        if body.get("download"):
            f = self.app.fetcher.file_path(str(body["download"]))
            if f is None:
                raise ApiError(404, "That download isn't finished or the file is gone.")
            it = self.app.fetcher.get(str(body["download"])) or {}
            if body.get("as_sound"):                                       # only the sound of it, as music (no picture, no gameplay)
                return self._ve(ed.add_audio, eid, f, it.get("title") or f.stem)
            return self._ve(ed.add_media, eid, f, it.get("title") or f.stem, owned=False)
        if body.get("song"):
            found = next((x for x in songs(store.brand()) if x["id"] == str(body["song"])), None)
            f = song_file(store.brand_dir, found)
            if not found or not f or not f.is_file():
                raise ApiError(404, "No such song.")
            return self._ve(ed.add_audio, eid, f, found.get("name") or "Song")
        if body.get("sfx") or body.get("sfxc"):
            if body.get("sfx"):
                name = str(body["sfx"])
                if name not in sfx_mod.LIBRARY:
                    raise ApiError(404, "No such sound.")
                f, label = sfx_mod.ensure(self._sfx_dirs()[0], name), name.capitalize()
            else:
                f = self._sfx_dirs()[1] / sfx_mod.custom_name(str(body["sfxc"]))
                label = Path(f.name).stem
                if not f.is_file():
                    raise ApiError(404, "No such sound.")
            return self._ve(ed.add_audio, eid, f, label)
        if body.get("path"):
            if self.app.public:
                raise ApiError(501, "Adding a file from the computer is only available in the version on your own computer.")
            f = Path(str(body["path"]).strip().strip('"'))
            if not f.is_absolute() or not f.is_file():
                raise ApiError(404, "That file was not found.")
            if f.suffix.lower() not in EDIT_VIDEO_EXT:
                raise ApiError(400, "Use a video file (mp4, mov, mkv, webm...).")
            if body.get("as_sound"):
                return self._ve(ed.add_audio, eid, f, f.stem)
            return self._ve(ed.add_media, eid, f, f.stem, owned=False)
        raise ApiError(400, "Choose a clip, a download or a file to add.")

    def h_ve_create(self, qs):
        ed = self._edits()
        body = self._body()
        doc = self._ve(ed.create, str(body.get("name") or "New video"))
        if isinstance(body.get("add"), dict):
            try:
                medium = self._ve_add_from(doc["id"], body["add"])
                fresh = ed.get(doc["id"])
                piece = editdoc.piece_for(fresh, medium["id"])
                if piece:
                    change = {"main": [piece]}
                    if medium.get("title_text"):                         # the words that were on the picture are now a text on the timeline
                        change["overlays"] = [{"id": "o" + secrets.token_hex(3), "kind": "text", "text": medium["title_text"], "start": 0, "end": round(piece["out"] - piece["in"], 3),
                                               "x": 50, "y": 14, "size": 6.5, "font": "Arial", **{k: v for k, v in editdoc.TEXT_LOOKS["pop"].items() if k != "size"}}]
                    doc = ed.save(doc["id"], change)
                else:
                    doc = fresh
            except ApiError:
                ed.delete(doc["id"])                                     # nothing was added: don't leave an empty edit behind
                raise
        self._json({"doc": editdoc.public_doc(doc)}, 201)

    def _find_origins(self, eid: str, doc: dict) -> dict:
        """Videos that were put in the edit before the editor remembered where they came from: find the clip each one is a copy of (the same file size and time),
        so its camera and gameplay can be moved and framed again too. Looked at once for each video."""
        ed = self._edits()
        todo = [m for m in doc["media"].values() if editdoc.kind_of(m) == "video" and m.get("owned") and not m.get("origin") and not m.get("origin_checked")]
        if not todo:
            return doc
        store = self.app.store
        clips = [(p, i, c) for p in store.all() for i, c in enumerate(p.get("clips") or []) if c.get("file")]
        for m in todo:
            found = None
            try:
                want = Path(m["path"]).stat()
            except OSError:
                want = None
            for p, i, c in clips if want else []:
                try:
                    have = (store.dir(p["id"]) / c["file"]).stat()
                except OSError:
                    continue
                if have.st_size == want.st_size and abs(have.st_mtime - want.st_mtime) < 2:
                    found = (p, i, c)
                    break
            panels = origin = None
            if found:
                p, i, c = found
                panels = m.get("panels") or self._clip_panels(p, c, store.dir(p["id"]) / c["file"])
                origin = self._clip_origin(p, i, titled=True)                  # the clip is as it was exported, with its title on the picture

            def put(d, mid=m["id"], panels=panels, origin=origin):
                if mid in d["media"]:
                    d["media"][mid]["origin_checked"] = True
                    if panels:
                        d["media"][mid]["panels"] = panels
                    if origin:
                        d["media"][mid]["origin"] = origin
            ed._change(eid, put)
        return ed.get(eid)

    def h_ve_get(self, qs, eid):
        doc = self._ve(self._edits().get, eid)
        self._json({"doc": editdoc.public_doc(self._find_origins(eid, doc))})

    def h_ve_save(self, qs, eid):
        self._json({"doc": editdoc.public_doc(self._ve(self._edits().save, eid, self._body()))})

    def h_ve_delete(self, qs, eid):
        self._ve(self._edits().delete, eid)
        self._json({"ok": True})

    def h_ve_media_add(self, qs, eid):
        ed = self._edits()
        self._ve(ed.get, eid)
        medium = self._ve_add_from(eid, self._body())
        self._json({"media": editdoc.public_media(medium), "doc": editdoc.public_doc(ed.get(eid))}, 201)

    def h_ve_upload(self, qs, eid):
        """A video dragged into the editor: it is kept in the edit's own folder."""
        ed = self._edits()
        self._ve(ed.get, eid)
        name = re.sub(r"[^\w.\- ]+", "_", (qs.get("name") or ["video"])[0])[-120:] or "video"
        ext = Path(name).suffix.lower()
        picture = ext in EDIT_IMAGE_EXT
        sound = not picture and ((qs.get("as") or [""])[0] == "sound" or (ext in EDIT_AUDIO_EXT and ext not in EDIT_VIDEO_EXT))      # a recording made by the browser is a .webm that is only sound
        if sound and ext not in EDIT_AUDIO_EXT and ext not in EDIT_VIDEO_EXT:          # a music video is fine: only its sound is kept
            raise ApiError(400, "Use a sound file (mp3, wav, m4a, ogg, flac...).")
        if not picture and not sound and ext not in EDIT_VIDEO_EXT:
            raise ApiError(400, "Use a video (mp4, mov, mkv, webm...), a picture (png, jpg, webp) or a sound (mp3, wav, m4a...).")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "Empty upload.")
        if picture and length > 30 * 1024 * 1024:
            self.close_connection = True
            raise ApiError(413, "That picture is too big (the limit is 30 MB).")
        if sound and ext in EDIT_AUDIO_EXT and length > MAX_AUDIO_BYTES:
            self.close_connection = True
            raise ApiError(413, f"That sound is too big (the limit is {MAX_AUDIO_BYTES // (1024 * 1024)} MB).")
        if self.app.max_upload and length > self.app.max_upload:
            self.close_connection = True
            raise ApiError(413, "That file is too big.")

        def read_into(fh):
            left = length
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
            if left > 0:
                raise EditError("The upload was cut off. Try again.")
        dest = None
        try:
            dest = self._ve(ed.store_upload, eid, name, read_into)
            if picture:
                medium = self._ve(ed.add_image, eid, dest, Path(name).stem)
                dest.unlink(missing_ok=True)                              # the picture was kept as a png of its own
            elif sound:
                medium = self._ve(ed.add_audio, eid, dest, Path(name).stem, move=True)        # the sound is kept in the edit's folder as it is, or as an .m4a
            else:
                medium = self._ve(ed.add_media, eid, dest, Path(name).stem, owned=True)
        except ApiError:
            if dest is not None:
                dest.unlink(missing_ok=True)
            raise
        self._json({"media": editdoc.public_media(medium), "doc": editdoc.public_doc(ed.get(eid))}, 201)

    def h_ve_untitle(self, qs, eid, mid):
        """A clip put in this edit before the title was a text of its own: find the clip it was copied from (same size and date), make it again without the
        words on the picture and swap it in, with those words on the timeline as a text that can be changed."""
        ed = self._edits()
        doc = self._ve(ed.get, eid)
        m = doc["media"].get(mid)
        if not m or editdoc.kind_of(m) != "video":
            raise ApiError(404, "That video isn't in this edit.")
        try:
            want = Path(m["path"]).stat()
        except OSError:
            raise ApiError(404, "The file of this video is gone.")
        found = None
        for p in self.app.store.all():
            for i, c in enumerate(p.get("clips", [])):
                f = self.app.store.dir(p["id"]) / (c.get("file") or "-")
                if c.get("file") and f.is_file() and f.stat().st_size == want.st_size and abs(f.stat().st_mtime - want.st_mtime) < 2:
                    found = (p, i, c)
                    break
            if found:
                break
        if not found:
            raise ApiError(400, "This video isn't one of your exported clips (or it was exported again since), so its title can't be separated.")
        p, i, c = found
        text = (screen_title(p["export"], p.get("title", ""), c) or (c.get("hook") or "")) if p["export"].get("hook") else ""
        if not text:
            raise ApiError(400, "This clip has no title on its picture.")
        folder = ed.dir(eid) / "media"
        try:
            made = self.app.manager.render_untitled(p["id"], i, folder / f"plain_{secrets.token_hex(2)}")
        except ValueError:                                              # the original video is gone: cover the old title with a bar and put the new words on it
            return self._cover_title(eid, mid, m, text, p, c)
        except Exception as e:  # noqa: BLE001 - shown to you, with the real reason
            raise ApiError(500, f"The clip couldn't be made again: {_jobs_friendly(e)}")
        if not made or not Path(made).is_file():
            raise ApiError(400, "The clip couldn't be made again: it has no title on its picture.")
        copy = folder / f"clip_{int(time.time() * 1000)}_{secrets.token_hex(2)}.mp4"
        shutil.move(made, copy)
        shutil.rmtree(Path(made).parent, ignore_errors=True)
        new = self._ve(ed.add_media, eid, copy, m["name"], owned=True)
        panels = m.get("panels") or self._clip_panels(p, c, copy)           # the new copy has the same two panels as the one it replaces
        if panels:
            ed.set_panels(eid, new["id"], panels)
            new = {**new, "panels": panels}
        origin = self._clip_origin(p, i, titled=False)
        if origin:
            ed.set_origin(eid, new["id"], origin)
            new = {**new, "origin": origin}
        doc = ed.get(eid)
        main, at, start, end = [], 0.0, None, 0.0
        for piece in doc["main"]:
            length = editdoc.piece_seconds(piece)
            if piece["media"] == mid:
                piece = {**piece, "media": new["id"]}
                start = at if start is None else start
                end = at + length
            main.append(piece)
            at += length
        overlays = list(doc.get("overlays", []))
        if start is not None and end - start >= 0.2:
            overlays.append({"id": "o" + secrets.token_hex(3), "kind": "text", "text": text, "start": round(start, 3), "end": round(end, 3), "x": 50, "y": 14, "size": 6.5, "font": "Arial",
                             **{k: v for k, v in editdoc.TEXT_LOOKS["pop"].items() if k != "size"}})
        ed.save(eid, {"main": main, "overlays": overlays})
        self._json({"doc": editdoc.public_doc(self._ve(ed.remove_media, eid, mid)), "media": editdoc.public_media(new)})

    def _cover_title(self, eid: str, mid: str, m: dict, text: str, p: dict | None = None, c: dict | None = None) -> None:
        """When the clip can't be made again, the title stays in its pixels, so a bar is laid over exactly where the app drew it (the same sums as the
        export: the layout, the title's place and size, how long it shows) and the words are written on the bar, so they can be changed."""
        import cv2
        import numpy as np
        from .. import captions as captions_mod
        from ..render import layout_look
        ed = self._edits()
        w, h = int(m.get("w") or 1080), int(m.get("h") or 1920)
        exp, c = (p or {}).get("export") or {}, c or {}
        design, whole = layout_look(c.get("reframe") or exp.get("reframe") or "", exp.get("design") or None)
        try:
            top, bottom = captions_mod.title_area((w, h), exp.get("caption_style") or "pop", design, text)
        except Exception:  # noqa: BLE001 - an odd old design: fall back to the usual place near the top
            top, bottom = int(h * 0.06), int(h * 0.23)
        seconds = None if (whole or (p and screen_title(exp, p.get("title", ""), c))) else 3.0   # a hook line shows for the first 3 seconds only
        bar_h = max(16, bottom - top)
        ok, png = cv2.imencode(".png", np.zeros((bar_h, max(16, w), 4), np.uint8) + np.array([0, 0, 0, 255], np.uint8))
        folder = ed.dir(eid) / "media"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"bar_{secrets.token_hex(2)}.png"
        tmp.write_bytes(png.tobytes())
        try:
            bar = self._ve(ed.add_image, eid, tmp, "Title bar")
        finally:
            tmp.unlink(missing_ok=True)
        doc = ed.get(eid)
        overlays, at = list(doc.get("overlays", [])), 0.0
        y = round((top + bar_h / 2) / h * 100, 1)
        for piece in doc["main"]:                                        # every piece that plays this clip, where its title is on screen (the clip's own seconds)
            length = editdoc.piece_seconds(piece)
            if piece["media"] == mid:
                a, b = float(piece["in"]), float(piece["out"])
                lo, hi = max(a, 0.0), min(b, seconds if seconds is not None else b)
                speed = max(editdoc.SPEED[0], float(piece.get("speed") or 1.0))
                if hi - lo >= 0.2:
                    start, end = round(at + (lo - a) / speed, 3), round(at + (hi - a) / speed, 3)
                    overlays.append({"id": "o" + secrets.token_hex(3), "kind": "image", "media": bar["id"], "start": start, "end": end, "x": 50, "y": y, "size": 100, "anim": "none"})
                    overlays.append({"id": "o" + secrets.token_hex(3), "kind": "text", "text": text, "start": start, "end": end, "x": 50, "y": y, "size": 6.5, "font": "Arial",
                                     **{k: v for k, v in editdoc.TEXT_LOOKS["pop"].items() if k != "size"}})
            at += length
        doc = ed.save(eid, {"overlays": overlays})
        self._json({"doc": editdoc.public_doc(doc), "media": editdoc.public_media(bar), "covered": True})

    def h_ve_media_remove(self, qs, eid, mid):
        self._json({"doc": editdoc.public_doc(self._ve(self._edits().remove_media, eid, mid))})

    def h_ve_media(self, qs, eid, mid):
        f = self._ve(self._edits().media_path, eid, mid)
        self._send_file(f, cache="private, max-age=60")

    def h_ve_strip(self, qs, eid, mid):
        f = self._ve(self._edits().strip_path, eid, mid)
        if f is None:
            raise ApiError(404, "No strip yet.")
        self._send_file(f, "image/jpeg", cache="private, max-age=300")

    def h_ve_export_start(self, qs, eid):
        ed = self._edits()

        def copy_to(out: Path) -> str:                                   # also save a copy into the folder chosen in Settings
            settings = self.app.store.settings()
            folder = (settings.get("export_folder") or "").strip()
            if not folder:
                return ""
            dest = Path(folder) / export_subfolder_name(settings)
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out, dest / out.name)
            return str(dest / out.name)
        from .. import licence
        if not licence.allowed():
            raise ApiError(402, licence.limit_message())
        started = self._ve(ed.start_export, eid, copy_to)
        licence.add_export()
        self._json(started, 202)

    def h_ve_ask(self, qs, eid):
        """Talk to the video editor: a sentence and a short description of the edit in, a reply and a list of checked operations out. Nothing is changed here;
        the browser does the operations as one change that can be undone."""
        from .. import editchat
        ed = self._edits()
        self._ve(ed.get, eid)
        body = self._body()
        message = editchat.clean_message(body.get("message"))
        if not message:
            raise ApiError(400, "Type what you want done first.")
        try:
            llm = self.app.writing_llm()
            self._json(editchat.ask(llm, message, body.get("state"), body.get("history"), tuple(self._sfx_custom())))
        except LLMError as e:
            text = str(e)
            if text.startswith("No AI is set up"):
                raise ApiError(400, text)
            raise ApiError(502, f"The AI couldn't answer right now: {text[:200]}")

    def h_ve_captions_start(self, qs, eid):
        """Listen to the speech of the clips on the timeline and write it as caption lines (in the background)."""
        ed = self._edits()
        self._ve(ed.get, eid)
        body = self._body()
        st = self.app.store.settings()
        translate = body["translate"] if isinstance(body.get("translate"), bool) else bool(st.get("translate", True))
        model = st.get("whisper", "base")
        if model not in WHISPER or WHISPER.index(model) < WHISPER.index("small"):
            model = "small"                                            # game sound and a shouting streamer: the "base" model hears far too much wrong
        from ..transcribe import speech_hints
        self._json(self._ve(ed.start_captions, eid, model=model, language=st.get("language") or None, device=os.environ.get("WANTEDCLIP_DEVICE", "auto"),
                            translate=translate, hints=speech_hints(st.get("vocabulary", ""), ""), transcribe_fn=getattr(self.app, "caption_transcribe", None)), 202)

    def h_ve_captions_status(self, qs, eid):
        ed = self._edits()
        self._ve(ed.get, eid)
        self._json(ed.captions_status(eid))

    def h_ve_export_status(self, qs, eid):
        ed = self._edits()
        self._ve(ed.get, eid)
        self._json(ed.export_status(eid))

    def h_ve_export_cancel(self, qs, eid):
        ed = self._edits()
        self._ve(ed.get, eid)
        ed.cancel_export(eid)
        self._json(ed.export_status(eid))

    def h_ve_export_file(self, qs, eid):
        f = self._ve(self._edits().export_file, eid)
        self._send_file(f, "video/mp4", download=f.name if (qs.get("dl") or [""])[0] == "1" else None, cache="no-store")

    def h_ve_send(self, qs, eid):
        """Put the finished video of an edit among your own clips: a project with one clip that is already exported, so it shows on the Clips page and can be
        posted, named, put in a campaign and uploaded like any other clip. Sending again before it was posted updates the same clip."""
        ed = self._edits()
        doc = self._ve(ed.get, eid)
        f = self._ve(ed.export_file, eid)                                  # "has not been exported yet" when there is no finished video
        store = self.app.store
        try:
            seconds = round(float(media.probe(str(f)).duration), 2)
        except (RuntimeError, ValueError, OSError):
            seconds = round(float(editdoc.duration(doc)), 2)
        name = (doc.get("name") or "My edit")[:120]
        pid = (doc.get("sent") or {}).get("pid") or ""
        p = store.get(pid) if pid else None
        again = bool(p and p.get("edit") and p.get("clips") and not p["clips"][0].get("youtube"))                  # not on YouTube yet: the same clip gets the newest video
        if not again:
            s = clean_options({}, store.settings())
            p = store.create(title=name, source=None, url=None, settings=s, export=export_from(s))
            pid = p["id"]
        folder = store.dir(pid)
        shutil.copy2(f, folder / "clip_01.mp4")
        caps = (doc.get("captions") or {}) if (doc.get("captions") or {}).get("lines") else {}
        from .. import editcaptions
        words = editcaptions.all_words(caps) if caps else []
        (folder / "transcript.json").write_text(json.dumps({"language": "", "duration": seconds, "model": "", "words": words}, ensure_ascii=False), encoding="utf-8")        # what is said, so the post text can be written from it

        camp = campaigns.find(store.campaigns(), doc.get("campaign"))          # still there? (it may have been deleted since)

        def apply(q):
            q["title"], q["duration"], q["status"], q["stage"], q["progress"], q["message"], q["edit"] = name, seconds, "ready", "done", 1.0, "", {"id": eid}
            if camp:                                                          # posted with the campaign's rules (title words, lines, hashtags) like any campaign clip
                q["export"] = {**(q.get("export") or {}), "campaign": camp["id"]}
            if again:
                q["clips"][0].update(end=seconds, title=name, render="done", pct=1.0, file="clip_01.mp4", error="", made=time.time())
                q["created"] = time.time()                                    # the newest video is at the top of the Projects list again
            else:
                q["clips"] = [{"start": 0.0, "end": seconds, "score": 100.0, "title": name, "hook": "", "reason": "Made by you in the video editor", "scores": {}, "scorer": "edit", "render": "done",
                               "pct": 1.0, "file": "clip_01.mp4", "layout": None, "error": "", "uid": 1, "made": time.time()}]
        store.update(pid, apply)
        ed.remember_sent(eid, pid)
        self._json({"pid": pid, "idx": 0, "title": name, "again": again, "campaign": (camp or {}).get("name", "")}, 201)

    def h_ve_open_folder(self, qs, eid):
        ed = self._edits()
        self._ve(ed.get, eid)
        if self.app.public:
            raise ApiError(501, "There's no folder to open here.")
        f = self._ve(ed.export_file, eid)
        _open_folder(f.parent)
        self._json({"ok": True})

    # -- api: projects
    def h_projects_list(self, qs):
        self._json([self.app.summary(p) for p in self.app.store.all()])

    def h_projects_create(self, qs):
        body = self._body()
        store = self.app.store
        path, url = str(body.get("path") or "").strip(), str(body.get("url") or "").strip()
        if path:
            f = Path(path)
            if not f.is_file():
                raise ApiError(400, "That video file wasn't found.")
            allowed = [store.uploads_dir.resolve()] + ([self.app.fetcher.dir.resolve()] if self.app.tools else [])
            if self.app.public and not any(d in f.resolve().parents for d in allowed):
                # on the website, only files you uploaded may be used (never other files on the server)
                raise ApiError(400, "Upload your video with the upload box first.")
            source, title = str(f.resolve()), (str(body.get("title") or "") or f.stem)
        elif re.match(r"https?://", url):
            source, title = None, str(body.get("title") or "Video from link")
        else:
            raise ApiError(400, "Choose a video file or paste a link first.")
        options = body.get("options") if isinstance(body.get("options"), dict) else {}
        s = clean_options(options, store.settings())
        saved = {k: v for k, v in s.items() if k in DEFAULTS}
        store.save_settings(saved)  # remember these as the next defaults (the topic prompt isn't kept)
        export = export_from(s)
        look = (store.brand().get("looks") or {}).get(str(options.get("look") or ""))
        if look is not None:                                 # start from one of your saved looks
            export = export_with_look(look, s, store.brand())
        p = store.create(title=title[:120], source=source, url=url or None, settings=s, export=export)
        self.app.manager.submit_analyze(p["id"])
        self.app.account.note("projects")                                            # counted for the owner's dashboard (only the number)
        self._json(self.app.serialize(store.get(p["id"])), 201)

    def h_project_get(self, qs, pid):
        self._json(self.app.serialize(self._project(pid)))

    def h_project_delete(self, qs, pid):
        self._project(pid)
        self.app.manager.cancel(pid)
        for _ in range(50):
            if not self.app.manager.busy(pid):
                break
            time.sleep(0.2)
        self.app.store.delete(pid)
        self._json({"ok": True})

    def h_project_retry(self, qs, pid):
        self._project(pid)
        self.app.manager.submit_analyze(pid)
        self._json(self.app.serialize(self.app.store.get(pid)))

    def h_project_cancel(self, qs, pid):
        self._project(pid)
        self.app.manager.cancel(pid)
        self._json({"ok": True})

    def h_project_open(self, qs, pid):
        self._project(pid)
        if self.app.public:
            raise ApiError(501, "There's no folder to open on the website version. Download your clips instead.")
        _open_folder(self.app.store.dir(pid))
        self._json({"ok": True})

    def h_project_log(self, qs, pid):
        self._project(pid)
        f = self.app.store.dir(pid) / "log.txt"
        text = f.read_text(encoding="utf-8", errors="replace")[-20000:] if f.exists() else ""
        self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")

    def h_project_export_settings(self, qs, pid):
        p = self._project(pid)
        body = self._body()
        merged = clean_options({k: body[k] for k in EXPORT_KEYS if k in body},
                               {**DEFAULTS, **p["settings"], **p["export"]})   # anything invalid keeps today's value
        if merged.get("music") and not songs(self.app.store.brand()):
            raise ApiError(400, "Add a song first (use \"Add songs\"), then switch the music on.")
        new = export_from(merged)
        new["design"] = clean_design(body["design"]) if "design" in body else clean_design(p["export"].get("design"))
        new["layout"] = clean_layout(body["layout"]) if "layout" in body else clean_layout(p["export"].get("layout"))
        new["brand"] = clean_brand(body["brand"]) if "brand" in body else clean_brand(p["export"].get("brand"))
        if new["brand"].get("logo") and not self.app.store.brand().get("logo"):
            raise ApiError(400, "Add your logo first (use \"Choose logo\"), then switch it on.")
        self.app.store.update(pid, lambda q: q.update(export=new))
        self._json(self.app.serialize(self.app.store.get(pid)))

    def h_clip_patch(self, qs, pid, idx):
        p = self._project(pid)
        i = self._clip_index(p, idx)
        body = self._body()
        c = p["clips"][i]
        start = _clock(body["start"]) if "start" in body else c["start"]
        end = _clock(body["end"]) if "end" in body else c["end"]
        if p.get("duration"):
            end = min(end, float(p["duration"]))
        if end - start < 3:
            raise ApiError(400, "A clip needs to be at least 3 seconds long.")
        if end - start > 300:
            raise ApiError(400, "Clips can be at most 5 minutes long.")
        layout = c.get("reframe") or ""
        if "reframe" in body:                            # a layout for this clip only ("" = same as the project)
            if body["reframe"] in ("", None):
                layout = ""
            elif body["reframe"] in REFRAMES:
                layout = body["reframe"]
            else:
                raise ApiError(400, "That isn't a layout this app has.")
        title = str(body["title"])[:120] if "title" in body else c.get("title", "")
        hook = str(body["hook"])[:120] if "hook" in body else c.get("hook", "")
        screen_text = str(body["screen_text"]).strip()[:80] if "screen_text" in body else c.get("screen_text", "")     # the title shown on the picture for the whole clip ("" = none of your own)
        camp = c.get("campaign")                         # None = follows the project, "none" = not a campaign clip, or a campaign's id
        if "campaign" in body:
            camp = campaigns.choice(body["campaign"], self.app.store.campaigns())
            if camp is None:
                raise ApiError(400, "That campaign doesn't exist any more.")
        done = c.get("rules_done") or []
        if isinstance(body.get("rules_done"), list):     # the rules only you can check ("posted at 6pm"), ticked off
            done = [str(x)[:60] for x in body["rules_done"] if isinstance(x, str)][:40]
        framing = clean_layout(body["framing"]) if "framing" in body else (c.get("framing") or {})      # this clip's own panel moves and zooms ({} = the project's)
        track = c.get("music_track") or ""
        if "music_track" in body:                       # "" = the project's song, "none" = no music on this clip, or one song of the library
            want = body["music_track"]
            if want in ("", None):
                track = ""
            elif want == "none" or (isinstance(want, str) and SONG_ID.fullmatch(want) and any(x["id"] == want for x in songs(self.app.store.brand()))):
                track = want
            else:
                raise ApiError(400, "That song is not in your library.")

        def apply(q):
            q["clips"][i].update(start=round(start, 2), end=round(end, 2), title=title, hook=hook)
            if layout:
                q["clips"][i]["reframe"] = layout
            else:
                q["clips"][i].pop("reframe", None)
            if camp:
                q["clips"][i]["campaign"] = camp
            else:
                q["clips"][i].pop("campaign", None)
            if done:
                q["clips"][i]["rules_done"] = done
            else:
                q["clips"][i].pop("rules_done", None)
            if framing:
                q["clips"][i]["framing"] = framing
            else:
                q["clips"][i].pop("framing", None)
            if screen_text:
                q["clips"][i]["screen_text"] = screen_text
            else:
                q["clips"][i].pop("screen_text", None)
            if track:
                q["clips"][i]["music_track"] = track
            else:
                q["clips"][i].pop("music_track", None)
        self.app.store.update(pid, apply)
        if title != c.get("title", ""):
            self.app.manager.sync_names(pid)            # the exported file takes the new name too
        out = self.app.serialize(self.app.store.get(pid))
        self._json(out["clips"][i])

    def h_project_rename(self, qs, pid):
        """Rename the video (the project). Exported copies in your clips folder are renamed to match."""
        self._project(pid)
        title = re.sub(r"\s+", " ", str(self._body().get("title") or "")).strip()[:120]
        if not title:
            raise ApiError(400, "Give it a name.")
        self.app.store.update(pid, lambda q: q.update(title=title))
        self.app.manager.sync_names(pid)
        self._json(self.app.serialize(self.app.store.get(pid)))

    def h_write_text(self, qs, pid):
        """Have the AI write a better title and hook for some or all clips (the moments stay the same)."""
        p = self._project(pid)
        if not p["clips"]:
            raise ApiError(400, "There are no clips to write titles for yet.")
        body = self._body()
        n = len(p["clips"])
        wanted = body.get("indexes")
        idxs = list(range(n)) if wanted is None else [i for i in wanted if isinstance(i, int) and 0 <= i < n]
        if not idxs:
            raise ApiError(400, "Choose at least one clip.")
        try:
            llm = self.app.writing_llm()
            transcript = json.loads((self.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))
        except LLMError as e:
            raise ApiError(400, str(e))
        except (OSError, ValueError):
            raise ApiError(400, "This project's transcript is missing, so the AI has nothing to read.")
        clips = [Clip.from_dict(c) for c in p["clips"]]
        try:
            done = polish_text(clips, transcript["words"], llm, only=idxs, context=p.get("title", ""))
        except LLMError as e:
            raise ApiError(502, f"The AI couldn't write the titles: {e}")
        if not done:
            raise ApiError(502, "The AI didn't give any usable titles. Try again in a moment.")

        def apply(q):
            for i in idxs:
                q["clips"][i].update(title=clips[i].title, hook=clips[i].hook)
        self.app.store.update(pid, apply)
        self._json(self.app.serialize(self.app.store.get(pid)))

    def _auto_text(self, pid: str, start: float, end: float) -> tuple[str, str]:
        """A title and hook for a clip you cut yourself, from what is said in it (best effort)."""
        try:
            words = json.loads((self.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError):
            return "", ""
        inside = [w for w in words if w["e"] > start and w["s"] < end]
        if not inside:
            return "", ""
        texts = [u["text"] for u in build_units(inside)]
        return make_title(texts), make_hook(texts)

    def h_clip_add(self, qs, pid):
        """Add a clip you choose yourself (start/end), for a moment the AI didn't pick."""
        p = self._project(pid)
        if p["status"] in ("queued", "analyzing"):
            raise ApiError(409, "Still finding clips. Try again in a moment.")
        if len(p["clips"]) >= MAX_CLIPS:
            raise ApiError(400, f"That's a lot of clips already (the limit is {MAX_CLIPS}). Remove some first.")
        body = self._body()
        start, end = _clock(body.get("start")), _clock(body.get("end"))
        if p.get("duration"):
            end = min(end, float(p["duration"]))
        if end - start < 3:
            raise ApiError(400, "A clip needs to be at least 3 seconds long.")
        if end - start > 300:
            raise ApiError(400, "Clips can be at most 5 minutes long.")
        title, hook = self._auto_text(pid, start, end)
        title = (str(body.get("title") or "").strip() or title or "Custom clip")[:120]

        def add(q):
            uid = max((c.get("uid") or 0 for c in q["clips"]), default=0) + 1
            q["clips"].append({
                "start": round(start, 2), "end": round(end, 2), "score": 0, "title": title, "hook": hook,
                "reason": "Added by you.", "scores": {}, "scorer": "manual", "render": "none", "pct": 0,
                "file": None, "layout": None, "error": "", "uid": uid})
        self.app.store.update(pid, add)
        self._json(self.app.serialize(self.app.store.get(pid)), 201)

    def _transcript_words(self, pid: str) -> list[dict]:
        try:
            return json.loads((self.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError):
            raise ApiError(400, "This project's transcript is missing, so its words can't be edited.")

    def h_search(self, qs, pid):
        """Where is this said? Each hit comes with a clip-sized stretch you could make from it."""
        p = self._project(pid)
        q = str(self._body().get("q") or "").strip()[:100]
        if len(q) < 2:
            raise ApiError(400, "Type a word or phrase to look for.")
        words = self._transcript_words(pid)
        s = p["settings"]
        lo, hi, total = float(s.get("min_s", 20)), float(s.get("max_s", 60)), float(p.get("duration") or 0)
        results = search_words(words, q)
        for hit in results:
            a, b = moment_around(words, hit["start"], hit["end"], lo, hi, total)
            hit["clip"] = [round(a, 2), round(b, 2)]
        self._json({"results": results})

    def h_find_more(self, qs, pid):
        """Look for more clips (optionally about a topic) without redoing the transcript."""
        p = self._project(pid)
        if p["status"] in ("queued", "analyzing", "rendering"):
            raise ApiError(409, "Wait for the current job to finish first.")
        body = self._body()
        room = MAX_CLIPS - len(p["clips"])
        if room <= 0:
            raise ApiError(400, f"That's a lot of clips already (the limit is {MAX_CLIPS}). Remove some first.")
        n = body.get("n")
        n = int(max(1, min(10, n))) if isinstance(n, (int, float)) and not isinstance(n, bool) else 3
        self.app.manager.submit_more(pid, str(body.get("find") or "").strip()[:200], min(n, room))
        self._json(self.app.serialize(self.app.store.get(pid)))

    def h_clip_text_get(self, qs, pid, idx):
        """The words that will appear as captions in this clip (the transcript, or your edited version)."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        c = p["clips"][i]
        words = self._transcript_words(pid)
        if c.get("words_override") is not None:
            a, b = c.get("override_range") or (c["start"], c["end"])
            words = merge_override(words, c["words_override"], a, b)
        self._json({"text": words_text(in_range(words, c["start"], c["end"])),
                    "edited": c.get("words_override") is not None})

    def h_clip_text_post(self, qs, pid, idx):
        """Save corrected caption text for a clip. The timing is worked out from the original words."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        if p["clips"][i].get("render") in ("queued", "rendering"):
            raise ApiError(409, "That clip is being exported. Wait for it to finish, then edit its captions.")
        body = self._body()
        c = p["clips"][i]
        if body.get("reset"):
            def clear(q):
                q["clips"][i].pop("words_override", None)
                q["clips"][i].pop("override_range", None)
            self.app.store.update(pid, clear)
        else:
            text = body.get("text")
            if not isinstance(text, str) or len(text) > 8000:
                raise ApiError(400, "Send the caption text as plain text (up to 8000 characters).")
            original = in_range(self._transcript_words(pid), c["start"], c["end"])
            same = [t for t in text.split()] == [w["w"] for w in original]
            new = None if same else retime_words(original, text)

            def apply(q):
                if new is None:
                    q["clips"][i].pop("words_override", None)
                    q["clips"][i].pop("override_range", None)
                else:
                    q["clips"][i]["words_override"] = new
                    q["clips"][i]["override_range"] = [c["start"], c["end"]]
            self.app.store.update(pid, apply)
        self._json(self.app.serialize(self.app.store.get(pid))["clips"][i])

    def h_post_text(self, qs, pid):
        """Write a description and hashtags per clip, ready to paste into TikTok / Reels / Shorts.

        Uses the AI when one is set up, otherwise falls back to a simple rule-based version."""
        p = self._project(pid)
        if not p["clips"]:
            raise ApiError(400, "There are no clips to write posts for yet.")
        body = self._body()
        platform = body.get("platform") if body.get("platform") in PLATFORMS else "tiktok"
        n = len(p["clips"])
        wanted = body.get("indexes")
        idxs = list(range(n)) if wanted is None else [i for i in dict.fromkeys(wanted) if isinstance(i, int) and 0 <= i < n]
        if not idxs:
            raise ApiError(400, "Choose at least one clip.")
        words = self._transcript_words(pid)
        clips = [Clip.from_dict(c) for c in p["clips"]]
        written: dict[int, dict] = {}
        ai_error = ""
        try:
            llm = self.app.writing_llm()
            key = self.app.store.settings().get("groq_key")
            make = (lambda model: make_llm("groq", model=model, api_key=key)) if key else (lambda model: llm)
            written = write_post_text_with_fallbacks(clips, words, make, platform=platform, only=idxs, context=p.get("title", ""),
                                                     base_tags=self.app.store.settings().get("base_tags", ""),
                                                     models=FALLBACK_MODELS if key else (None,))
        except LLMError as e:
            ai_error = str(e)
        posts = {}
        for i in idxs:
            c = clips[i]
            if i in written:
                posts[i] = {**written[i], "ai": True}
            else:
                post = rule_based_post(c.title, c.hook, clip_text(words, c.start, c.end), platform, p.get("title", ""), self.app.store.settings().get("base_tags", ""))
                posts[i] = {**post, "ai": False}
            posts[i]["platform"] = platform
            camp = campaigns.effective(p["clips"][i], p["export"], self.app.store.campaigns())
            if camp:                                                               # the campaign's required hashtags and lines go in by themselves
                posts[i].update({k: v for k, v in campaigns.apply_required(posts[i], camp).items() if k in ("title", "description", "hashtags")})

        def apply(q):
            for i, post in posts.items():
                if post.get("title"):
                    post["for_title"] = q["clips"][i].get("title", "")               # so a later rename of the clip wins
                q["clips"][i]["post"] = post
        self.app.store.update(pid, apply)
        self.app.manager.write_notes(pid)
        out = self.app.serialize(self.app.store.get(pid))
        out["_used_ai"] = sum(1 for v in posts.values() if v["ai"])
        out["_ai_error"] = ai_error if not written else ""
        self._json(out)

    def h_submit_windows(self, qs):
        """The clips that were uploaded to YouTube and wait to be submitted to a campaign that only takes a post for a while after posting:
        [{pid, idx, title, url, campaign, link, minutes, deadline}] (open ones, and ones that closed in the last 10 minutes), and the time now."""
        now, out = time.time(), []
        if not self.app.public:
            items = self.app.store.campaigns()
            for p in self.app.store.all():
                for idx, clip in enumerate(p.get("clips", [])):
                    yt = clip.get("youtube") or {}
                    camp = campaigns.effective(clip, p.get("export", {}), items)
                    mins = int(((camp or {}).get("rules") or {}).get("submit_minutes") or 0)
                    if not (mins and yt.get("uploaded") and yt.get("url")) or clip.get("submitted"):
                        continue
                    deadline = float(yt["uploaded"]) + mins * 60
                    if deadline > now - 600:
                        out.append({"pid": p["id"], "idx": idx, "title": clip.get("title") or "Clip", "url": yt["url"], "campaign": camp.get("name", ""),
                                    "link": (camp.get("rules") or {}).get("link", ""), "minutes": mins, "deadline": deadline})
        out.sort(key=lambda w: w["deadline"])
        self._json({"now": now, "windows": out[:10]})

    def h_clip_submitted(self, qs, pid, idx):
        """Mark a clip as submitted to its campaign (done: false takes the mark off), so its countdown goes away."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        done = self._body().get("done", True) is not False
        self.app.store.update(pid, lambda q: q["clips"][i].update(submitted=time.time()) if done else q["clips"][i].pop("submitted", None))
        self._json({"ok": True})

    def h_clip_post(self, qs, pid, idx):
        """Save your own edits to a clip's description / hashtags."""
        p = self._project(pid)
        i = self._clip_index(p, idx)
        body = self._body()
        old = p["clips"][i].get("post") or {}
        platform = body.get("platform") if body.get("platform") in PLATFORMS else old.get("platform", "tiktok")
        if "description" in body and not isinstance(body["description"], str):
            raise ApiError(400, "The description must be text.")
        desc = clean_description(body["description"], 1500) if "description" in body else old.get("description", "")
        tags = clean_hashtags(body["hashtags"], 30) if "hashtags" in body else old.get("hashtags", [])
        camp = campaigns.effective(p["clips"][i], p["export"], self.app.store.campaigns())
        if camp:                                                                   # what the campaign requires cannot be edited away
            req = campaigns.apply_required({"description": desc, "hashtags": tags}, camp)
            desc, tags = clean_description(req["description"], 1500), clean_hashtags(req["hashtags"], 30)
        changed = desc != old.get("description", "") or tags != old.get("hashtags", [])
        title = clean_title(body["title"]) if isinstance(body.get("title"), str) else old.get("title", "")
        kw = clean_tags(body["tags"]) if "tags" in body else old.get("tags", [])
        changed = changed or title != old.get("title", "") or kw != old.get("tags", [])
        post = {"description": desc, "hashtags": tags, "platform": platform,
                "ai": bool(old.get("ai")) and not changed}
        if title:
            post["title"] = title
            if title != old.get("title", ""):
                post["title_locked"] = True                                         # you typed it: keep it even if the clip is renamed
            elif old.get("title_locked"):
                post["title_locked"] = True
            if old.get("for_title") is not None:
                post["for_title"] = old["for_title"]
        if kw:
            post["tags"] = kw
        if changed or old.get("edited"):
            post["edited"] = True

        def apply(q):
            q["clips"][i]["post"] = post
        self.app.store.update(pid, apply)
        self.app.manager.write_notes(pid)
        self._json(self.app.serialize(self.app.store.get(pid))["clips"][i])

    def h_clip_delete(self, qs, pid, idx):
        p = self._project(pid)
        i = self._clip_index(p, idx)
        if p["clips"][i].get("render") in ("queued", "rendering"):
            raise ApiError(409, "That clip is being exported. Wait for it to finish, then remove it.")
        gone = p["clips"][i].get("file")
        self.app.store.update(pid, lambda q: q["clips"].pop(i))
        if gone:
            try:
                (self.app.store.dir(pid) / gone).unlink()
            except OSError:
                pass
        self._json(self.app.serialize(self.app.store.get(pid)))

    def _spoken_words(self, pid: str, c: dict) -> list[dict]:
        """The transcript words for a clip, with the user's caption edits applied."""
        words = self._transcript_words(pid)
        if c.get("words_override") is not None:
            a, b = c.get("override_range") or (c["start"], c["end"])
            words = merge_override(words, c["words_override"], a, b)
        return words

    def _file_stem(self, c: dict) -> str:
        return Path(c["file"]).stem if c.get("file") else f"clip_{c.get('uid') or 0:02d}"

    def _caption_cues(self, pid: str, p: dict, c: dict) -> list:
        """Subtitle lines timed to the exported video (edited words and Tighten included)."""
        fps = 30
        src = p.get("source")
        if src and Path(src).is_file():
            try:
                info = probe(src)
                fps = 30 if info.fps >= 29 else max(1, int(round(info.fps)))
            except (RuntimeError, OSError, ValueError):
                pass
        _, words, _ = caption_timeline(self._spoken_words(pid, c), c["start"], c["end"],
                                       p["export"].get("tighten", "off"), fps)
        return build_cues(words)

    def h_media_captions(self, qs, pid, idx):
        """A .srt or .vtt file with the clip's captions."""
        p = self._project(pid)
        c = p["clips"][self._clip_index(p, idx)]
        kind = "vtt" if (qs.get("fmt") or ["srt"])[0] == "vtt" else "srt"
        cues = self._caption_cues(pid, p, c)
        if not cues:
            raise ApiError(404, "This clip has no captions (no speech in it).")
        text = to_vtt(cues) if kind == "vtt" else to_srt(cues)
        self._send(200, text.encode("utf-8"), "text/vtt; charset=utf-8" if kind == "vtt" else "application/x-subrip; charset=utf-8",
                   {"Content-Disposition": f'attachment; filename="{self._file_stem(c)}.{kind}"'})

    def _cover_bytes(self, pid: str, c: dict) -> bytes:
        f = self.app.store.dir(pid) / (c.get("file") or "-")
        if c.get("render") != "done" or not c.get("file") or not f.is_file():
            raise ApiError(404, "Export this clip first, then its cover image can be made.")
        jpg = grab_frame(f, 0.8)                         # the hook title is on screen at this point
        if not jpg:
            raise ApiError(500, "Couldn't make a cover image from this clip.")
        return jpg

    def h_media_cover(self, qs, pid, idx):
        p = self._project(pid)
        c = p["clips"][self._clip_index(p, idx)]
        extra = {"Content-Disposition": f'attachment; filename="{self._file_stem(c)}_cover.jpg"'} if (qs.get("dl") or [""])[0] == "1" else None
        self._send(200, self._cover_bytes(pid, c), "image/jpeg", extra)

    def h_media_zip(self, qs, pid):
        """Every exported clip in one zip, plus clips.txt with each clip's title, hook and times."""
        p = self._project(pid)
        folder = self.app.store.dir(pid)
        ready = [(i, c) for i, c in enumerate(p["clips"])
                 if c.get("render") == "done" and c.get("file") and (folder / c["file"]).is_file()]
        if not ready:
            raise ApiError(404, "Nothing has been exported yet.")
        lines = [f"{p['title']}\n{'=' * len(p['title'])}\n"]
        target = folder / "clips.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
            for i, c in ready:
                z.write(folder / c["file"], c["file"])
                stem = Path(c["file"]).stem
                try:
                    cues = self._caption_cues(pid, p, c)
                    if cues:
                        z.writestr(f"{stem}.srt", to_srt(cues))
                except ApiError:
                    pass                                   # no transcript to make captions from
                try:
                    z.writestr(f"{stem}_cover.jpg", self._cover_bytes(pid, c))
                except ApiError:
                    pass
                entry = (f"{c['file']}\n  Title: {c.get('title', '')}\n  Hook: {c.get('hook', '')}\n"
                         f"  From {fmt_ts(c['start'])} to {fmt_ts(c['end'])}  (score {c.get('score', 0):.0f})\n")
                post = c.get("post")
                if post and (post.get("description") or post.get("hashtags")):
                    where = PLATFORMS.get(post.get("platform"), PLATFORMS["tiktok"])["name"]
                    desc = post.get("description", "").replace("\n", "\n    ")
                    entry += f"  Post ({where}):\n    {desc}\n    {' '.join(post.get('hashtags', []))}\n"
                lines.append(entry)
            z.writestr("clips.txt", "\n".join(lines))
            z.writestr(notes.NOTES_NAME, notes.merge("", [notes.entry_for(c, c["file"], p["title"], p.get("export")) for _, c in ready]))
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", p["title"]).strip("_")[:40] or "WantedClip"
        self._send_file(target, "application/zip", download=f"{name}_clips.zip", cache="no-store")

    def h_caption_styles(self, qs):
        """What the caption designer needs: each preset's settings, the fonts, and the size steps."""
        self._json({"presets": {name: dataclasses.asdict(st) for name, st in STYLES.items()},
                    "fonts": list(CAPTION_FONTS), "sizes": list(SIZE_SCALE),
                    "hook_styles": HOOK_STYLES, "hook_default": DEFAULT_HOOK_STYLE})

    def h_preview(self, qs, pid):
        """A picture of a clip with the captions and hook as they'd really look (nothing is saved)."""
        self._send(200, self._preview_for(self._project(pid), self._body()), "image/jpeg")

    def _preview_for(self, p: dict, body: dict) -> bytes:
        pid = p["id"]
        try:
            i = int(body.get("clip", 0))
        except (TypeError, ValueError):
            i = -1
        if not 0 <= i < len(p["clips"]):
            raise ApiError(404, "No such clip.")
        src = p.get("source")
        if not src or not Path(src).is_file():
            raise ApiError(404, "The original video is gone.")
        try:
            words = json.loads((self.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError):
            raise ApiError(400, "This project's transcript is missing.")
        exp = p["export"]
        style = body["caption_style"] if body.get("caption_style") in CAPTION_STYLES else exp["caption_style"]
        fmt = body["format"] if body.get("format") in FORMATS else exp.get("format", "vertical")
        mode = body["reframe"] if body.get("reframe") in REFRAMES else (p["clips"][i].get("reframe") or exp["reframe"])
        design = clean_design(body["design"]) if "design" in body else clean_design(exp.get("design"))
        layout = clean_layout(body["layout"]) if "layout" in body else clean_layout(exp.get("layout"))
        backdrop = body["backdrop"] if body.get("backdrop") in BACKDROPS else exp.get("backdrop", "black")
        hook_on = body["hook"] if isinstance(body.get("hook"), bool) else bool(exp.get("hook"))
        brand_cfg = clean_brand(body["brand"]) if "brand" in body else clean_brand(exp.get("brand"))
        logo_path = self._logo_path()
        brand_cfg, logo_path = self._campaign_look(body["campaign"] if isinstance(body.get("campaign"), str) else None, p["clips"][i], exp, brand_cfg, logo_path)
        title_text = screen_title({**exp, "title_mode": body.get("title_mode", exp.get("title_mode"))}, p.get("title", ""), p["clips"][i])
        t = body.get("t")
        t = None if t is None else _clock(t)
        full_w, full_h = output_size("1080", fmt)
        scale = _preview_pixels(body) / max(full_w, full_h)    # the preview is a third of the real size (or the size asked for)
        size = (int(round(full_w * scale / 2) * 2), int(round(full_h * scale / 2) * 2))
        mark = self._preview_mark(body)
        manager = self.app.manager
        detector = manager.preview_detector(mode)
        try:
            if detector is not None:
                with manager.preview_lock:
                    jpg = render_preview(src, Clip.from_dict(p["clips"][i]), words, t=t, size=size, mode=mode,
                                         caption_style=style, design=design, hook_on=hook_on, detector=detector,
                                         brand=brand_cfg, logo=logo_path, backdrop=backdrop, title_text=title_text, layout=layout,
                                         mark=mark, guides=bool(body.get("guides")))
            else:
                jpg = render_preview(src, Clip.from_dict(p["clips"][i]), words, t=t, size=size, mode=mode,
                                     caption_style=style, design=design, hook_on=hook_on,
                                     brand=brand_cfg, logo=logo_path, backdrop=backdrop, title_text=title_text, layout=layout,
                                     mark=mark, guides=bool(body.get("guides")))
        except RuntimeError as e:
            raise ApiError(501, str(e))
        return jpg

    def h_export(self, qs, pid):
        p = self._project(pid)
        if p["status"] in ("queued", "analyzing"):
            raise ApiError(409, "Still finding clips. Try again in a moment.")
        body = self._body()
        if any(k in body for k in EXPORT_KEYS):
            merged = clean_options({k: body[k] for k in EXPORT_KEYS if k in body},
                                   {**DEFAULTS, **p["settings"], **p["export"]})
            self.app.store.update(pid, lambda q: q.update(export=export_from(merged)))
        n = len(p["clips"])
        wanted = body.get("indexes")
        idxs = list(range(n)) if wanted is None else [i for i in wanted if isinstance(i, int) and 0 <= i < n]
        busy = {i for i, c in enumerate(p["clips"]) if c.get("render") in ("queued", "rendering")}
        idxs = [i for i in dict.fromkeys(idxs) if i not in busy]
        if idxs:
            self.app.manager.submit_render(pid, idxs)
        self._json(self.app.serialize(self.app.store.get(pid)))

    # -- YouTube: connect a channel, upload clips with their details
    def _yt(self):
        if self.app.public:
            raise ApiError(403, "Uploading to YouTube only works in the app on your own computer.")
        return self.app.youtube

    def _yt_status(self) -> dict:
        return {**self._yt().status(), "uploads": self.app.uploads.states(), "categories": ytupload.CATEGORIES, "credit": promo.credit_for(self.app.store.settings())}

    def h_yt_status(self, qs):
        self._json(self._yt_status())

    def h_yt_client(self, qs):
        acct = self._yt()
        text = self._body().get("json")
        if not isinstance(text, str) or len(text) > 20000:
            raise ApiError(400, "Choose the key file you downloaded from Google.")
        try:
            acct.save_client(text)
        except ytupload.YouTubeError as e:
            raise ApiError(400, str(e))
        self._json(self._yt_status())

    def h_yt_forget(self, qs):
        self.app.uploads.cancel()
        self._yt().forget_client()
        self._json(self._yt_status())

    def h_yt_connect(self, qs):
        try:
            url = self._yt().connect(open_browser=True)
        except ytupload.YouTubeError as e:
            raise ApiError(400, str(e))
        self._json({**self._yt_status(), "url": url})

    def h_yt_finish(self, qs):
        """Finish the sign-in with the address Google sent the browser to (when the browser is on another device, like your phone)."""
        try:
            self._yt().finish_from_url(str(self._body().get("url") or ""))
        except ytupload.YouTubeError as e:
            raise ApiError(400, str(e))
        self._json(self._yt_status())

    def h_yt_disconnect(self, qs):
        self.app.uploads.cancel()
        self._yt().disconnect()
        self._json(self._yt_status())

    def h_yt_prefs(self, qs):
        body = self._body()
        self._yt().save_prefs(body.get("privacy"), body.get("category"))
        self._json(self._yt_status())

    def h_yt_cancel(self, qs):
        self._yt()
        body = self._body()
        uid = body.get("uid")
        self.app.uploads.cancel(body.get("pid") if isinstance(body.get("pid"), str) else None, uid if isinstance(uid, int) and not isinstance(uid, bool) else None)
        self._json(self._yt_status())

    def _yt_ready(self, pid: str, c: dict) -> Path | None:
        """The exported video of a clip, when it exists."""
        folder = self.app.store.dir(pid).resolve()
        if c.get("render") != "done" or not c.get("file"):
            return None
        f = (folder / c["file"]).resolve()
        return f if f.parent == folder and f.is_file() else None

    def _yt_words(self, pid: str) -> list[dict]:
        try:
            return json.loads((self.app.store.dir(pid) / "transcript.json").read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError):
            return []

    def h_yt_plan(self, qs, pid):
        """What would be uploaded for each clip of this project, and where each one stands."""
        acct = self._yt()
        p = self._project(pid)
        words, tags = self._yt_words(pid), self.app.store.settings().get("base_tags", "")
        states = {s["uid"]: s for s in self.app.uploads.states(pid)}
        prefs = acct.prefs()
        shown = self.app.serialize(p)["clips"]
        clips = []
        for i, c in enumerate(p["clips"]):
            f = ytupload.clip_fields(c, p.get("title", ""), words, tags, streamer=_streamer_of(p))
            meta = ytupload.video_metadata(f, category=prefs["category"], seconds=float(c["end"]) - float(c["start"]))
            clips.append({"idx": i, "uid": c.get("uid"), "ready": self._yt_ready(pid, c) is not None, "stale": bool(shown[i].get("stale")),
                          "title": meta["snippet"]["title"], "description": meta["snippet"]["description"], "tags": meta["snippet"].get("tags", []),
                          "basic": f["basic"], "seconds": round(float(c["end"]) - float(c["start"]), 1),
                          "youtube": c.get("youtube") if self._on_this_channel(c) else None,
                          "other_channel": (c.get("youtube") or {}).get("channel", "") if c.get("youtube") and not self._on_this_channel(c) else "",
                          "state": states.get(c.get("uid"))})
        self._json({**self._yt_status(), "clips": clips})

    def _on_this_channel(self, c: dict) -> bool:
        """Is this clip already on the channel that is connected now? A clip posted to an OLD channel (before you switched) can be posted again."""
        y = c.get("youtube")
        if not y:
            return False
        mine = (self.app.youtube.status().get("channel") or {}).get("title", "")
        return not y.get("channel") or not mine or y["channel"] == mine

    def h_yt_upload(self, qs, pid):
        """Queue clips for upload. items: [{idx, publish_at?}]. Each clip's own post text, hashtags and tags go with it."""
        acct = self._yt()
        if not acct.status()["connected"]:
            raise ApiError(400, "Connect your YouTube channel first.")
        p = self._project(pid)
        body = self._body()
        prefs = acct.prefs()
        privacy = body.get("privacy") if body.get("privacy") in ytupload.PRIVACIES else prefs["privacy"]
        category = body.get("category") if body.get("category") in ytupload.CATEGORIES else prefs["category"]
        items = body.get("items")
        if not isinstance(items, list) or not items:
            raise ApiError(400, "Choose at least one clip.")
        acct.save_prefs(privacy, category)
        words, base_tags = self._yt_words(pid), self.app.store.settings().get("base_tags", "")
        queued, skipped, seen, used = 0, [], set(), []
        for it in items[:60]:
            idx = it.get("idx") if isinstance(it, dict) else None
            if not isinstance(idx, int) or isinstance(idx, bool) or not 0 <= idx < len(p["clips"]) or idx in seen:
                continue
            seen.add(idx)
            c = p["clips"][idx]
            name = f"Clip {idx + 1}"
            f = self._yt_ready(pid, c)
            if f is None:
                skipped.append({"idx": idx, "reason": f"{name} isn't exported yet."})
                continue
            if self.app.uploads.busy(pid, c["uid"]):
                skipped.append({"idx": idx, "reason": f"{name} is already being uploaded."})
                continue
            if self._on_this_channel(c) and not body.get("again"):
                skipped.append({"idx": idx, "reason": f"{name} is already on YouTube."})
                continue
            when = None
            if it.get("publish_at"):
                try:
                    when = ytupload.parse_publish_at(it["publish_at"])
                except ytupload.YouTubeError as e:
                    raise ApiError(400, f"{name}: {e}")
            camp = campaigns.effective(c, p["export"], self.app.store.campaigns())
            fields = ytupload.clip_fields(c, p.get("title", ""), words, base_tags, streamer=_streamer_of(p), credit=promo.credit_for(self.app.store.settings(), camp))
            fields = campaigns.apply_required(fields, camp)
            meta = ytupload.video_metadata(fields, category=category, privacy=privacy, publish_at=when, seconds=float(c["end"]) - float(c["start"]))
            self.app.uploads.submit(pid, c["uid"], f, meta, title=meta["snippet"]["title"])
            queued += 1
            if camp and camp.get("name") not in used:
                used.append(camp.get("name"))
        if not queued and not skipped:
            raise ApiError(400, "Choose at least one clip.")
        self._json({**self._yt_status(), "queued": queued, "skipped": skipped, "campaigns": used})

    # -- media
    def h_media_source(self, qs, pid):
        p = self._project(pid)
        f = Path(p.get("source") or "")
        if not f.is_file():
            raise ApiError(404, "The original video is gone.")
        self._send_file(f)

    def h_media_clip(self, qs, pid, idx):
        p = self._project(pid)
        c = p["clips"][self._clip_index(p, idx)]
        f = self.app.store.dir(pid) / (c.get("file") or "-")
        if not c.get("file") or not f.is_file():
            raise ApiError(404, "This clip hasn't been exported yet.")
        dl = f.name if (qs.get("dl") or [""])[0] == "1" else None
        self._send_file(f, "video/mp4", download=dl, cache="private, max-age=60")

    def h_media_clip_thumb(self, qs, pid, idx):
        """The first picture of an exported clip, taken from the clip itself (what its card shows before it plays; the recording it came from may be gone)."""
        p = self._project(pid)
        c = p["clips"][self._clip_index(p, idx)]
        f = self.app.store.dir(pid) / (c.get("file") or "-")
        if not c.get("file") or not f.is_file():
            raise ApiError(404, "No thumbnail.")
        out = self.app.store.dir(pid) / "thumbs" / f"clip_{f.stem}_{int(f.stat().st_mtime)}.jpg"            # a new export has a new name, so it gets a new picture
        if not out.exists() and not make_thumb(str(f), min(1.0, max(0.0, (float(c["end"]) - float(c["start"])) / 2)), out):
            raise ApiError(404, "No thumbnail.")
        self._send_file(out, "image/jpeg", cache="private, max-age=3600")

    def h_media_clip_preview(self, qs, pid, idx):
        """The "Preview cut" video when the original cannot be played by a browser: a small mp4 of just this clip, made on demand."""
        p = self._project(pid)
        c = p["clips"][self._clip_index(p, idx)]
        src = p.get("source")
        if not src or not Path(src).is_file():
            raise ApiError(404, "The original video is gone.")
        f = self.app.store.dir(pid) / "previews" / f"{int(float(c['start']) * 10)}-{int(float(c['end']) * 10)}.mp4"
        if not f.is_file():
            with self.app.clip_preview_lock:
                if not f.is_file() and not make_clip_preview(src, float(c["start"]), float(c["end"]), f):
                    raise ApiError(500, "Could not make a preview of this clip. Exporting still works.")
        self._send_file(f, "video/mp4", cache="private, max-age=60")

    def h_media_thumb(self, qs, pid):
        p = self._project(pid)
        s = _clock((qs.get("s") or ["0"])[0])
        src, at = p.get("source"), s + 1.0
        if p.get("edit") and p.get("clips"):                               # made in the video editor: there is no original, the picture comes from the video itself
            src, at = str(self.app.store.dir(pid) / (p["clips"][0].get("file") or "-")), min(s + 1.0, max(0.0, float(p["clips"][0]["end"]) / 2))
        if not src or not Path(src).is_file():
            raise ApiError(404, "No thumbnail.")
        f = self.app.store.dir(pid) / "thumbs" / f"{int(s * 10)}.jpg"
        if not f.exists() and not make_thumb(src, at, f):
            raise ApiError(404, "No thumbnail.")
        self._send_file(f, "image/jpeg", cache="private, max-age=3600")


ROUTES = [
    ("GET", re.compile(r"/api/status"), Handler.h_status),
    ("POST", re.compile(r"/api/selfcheck"), Handler.h_selfcheck),
    ("GET", re.compile(r"/api/power"), Handler.h_power_get),
    ("POST", re.compile(r"/api/power/lid"), Handler.h_power_lid),
    ("GET", re.compile(r"/api/settings"), Handler.h_settings_get),
    ("POST", re.compile(r"/api/settings"), Handler.h_settings_post),
    ("POST", re.compile(r"/api/browse"), Handler.h_browse),
    ("POST", re.compile(r"/api/upload"), Handler.h_upload),
    ("POST", re.compile(r"/api/open-folder"), Handler.h_open_root),
    ("GET", re.compile(r"/api/extensions"), Handler.h_extensions),
    ("GET", re.compile(r"/media/x/([a-z0-9_-]{1,40})/([A-Za-z0-9_.-]{1,80})"), Handler.h_extension_file),
    ("POST", re.compile(r"/api/licence"), Handler.h_licence_set),
    ("POST", re.compile(r"/api/outro/file"), Handler.h_outro_file_post),
    ("GET", re.compile(r"/api/outro/file"), Handler.h_outro_file_get),
    ("DELETE", re.compile(r"/api/outro/file"), Handler.h_outro_file_delete),
    ("GET", re.compile(r"/api/outro/preview"), Handler.h_outro_preview),
    ("GET", re.compile(r"/api/plan"), Handler.h_plan_get),
    ("POST", re.compile(r"/api/plan"), Handler.h_plan_set),
    ("GET", re.compile(r"/api/ffmpeg"), Handler.h_ffmpeg_get),
    ("POST", re.compile(r"/api/ffmpeg/update"), Handler.h_ffmpeg_update),
    ("GET", re.compile(r"/api/stats"), Handler.h_stats_get),
    ("POST", re.compile(r"/api/stats"), Handler.h_stats_set),
    ("POST", re.compile(r"/api/streamer/look"), Handler.h_streamer_look),
    ("POST", re.compile(r"/api/streamer/watch"), Handler.h_streamer_watch),
    ("GET", re.compile(r"/api/radar"), Handler.h_radar_get),
    ("POST", re.compile(r"/api/radar"), Handler.h_radar_save),
    ("POST", re.compile(r"/api/radar/check"), Handler.h_radar_check),
    ("POST", re.compile(r"/api/radar/watch"), Handler.h_radar_watch),
    ("GET", re.compile(r"/api/radar/events"), Handler.h_radar_events),
    ("GET", re.compile(r"/api/radar/top"), Handler.h_radar_top),
    ("GET", re.compile(r"/api/streams"), Handler.h_streams_list),
    ("POST", re.compile(r"/api/streams"), Handler.h_streams_start),
    ("POST", re.compile(r"/api/streams/install-helper"), Handler.h_streams_install_helper),
    ("POST", re.compile(r"/api/streams/update-downloader"), Handler.h_streams_update_downloader),
    ("POST", re.compile(r"/api/streams/clean-empty"), Handler.h_streams_clean_empty),
    ("POST", re.compile(rf"/api/streams/{PID}/stop"), Handler.h_stream_stop),
    ("POST", re.compile(rf"/api/streams/{PID}/clip-now"), Handler.h_stream_clip_now),
    ("POST", re.compile(rf"/api/streams/{PID}/export-all"), Handler.h_stream_export_all),
    ("POST", re.compile(rf"/api/streams/{PID}/auto-export"), Handler.h_stream_auto_export),
    ("POST", re.compile(rf"/api/streams/{PID}/moments/(\d+)/clip"), Handler.h_stream_moment_clip),
    ("DELETE", re.compile(rf"/api/streams/{PID}"), Handler.h_stream_delete),
    ("GET", re.compile(r"/api/downloads"), Handler.h_downloads_list),
    ("POST", re.compile(r"/api/downloads"), Handler.h_downloads_add),
    ("POST", re.compile(rf"/api/downloads/{PID}/cancel"), Handler.h_download_cancel),
    ("POST", re.compile(rf"/api/downloads/{PID}/stop"), Handler.h_download_stop),
    ("POST", re.compile(rf"/api/downloads/{PID}/open-folder"), Handler.h_download_open),
    ("DELETE", re.compile(rf"/api/downloads/{PID}"), Handler.h_download_delete),
    ("GET", re.compile(rf"/media/downloads/{PID}/file"), Handler.h_media_download),
    ("GET", re.compile(r"/api/videoeditor"), Handler.h_ve_list),
    ("POST", re.compile(r"/api/videoeditor"), Handler.h_ve_create),
    ("GET", re.compile(r"/api/videoeditor/library"), Handler.h_ve_library),
    ("GET", re.compile(r"/api/videoeditor/([0-9a-f]{8})"), Handler.h_ve_get),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})"), Handler.h_ve_save),
    ("DELETE", re.compile(r"/api/videoeditor/([0-9a-f]{8})"), Handler.h_ve_delete),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/media"), Handler.h_ve_media_add),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/upload"), Handler.h_ve_upload),
    ("DELETE", re.compile(r"/api/videoeditor/([0-9a-f]{8})/media/(m[0-9a-f]{6})"), Handler.h_ve_media_remove),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/media/(m[0-9a-f]{6})/untitle"), Handler.h_ve_untitle),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/media/(m[0-9a-f]{6})/reframe-preview"), Handler.h_ve_reframe_preview),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/media/(m[0-9a-f]{6})/reframe"), Handler.h_ve_reframe),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/ask"), Handler.h_ve_ask),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/captions"), Handler.h_ve_captions_start),
    ("GET", re.compile(r"/api/videoeditor/([0-9a-f]{8})/captions"), Handler.h_ve_captions_status),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/export"), Handler.h_ve_export_start),
    ("GET", re.compile(r"/api/videoeditor/([0-9a-f]{8})/export"), Handler.h_ve_export_status),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/export/cancel"), Handler.h_ve_export_cancel),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/send"), Handler.h_ve_send),
    ("POST", re.compile(r"/api/videoeditor/([0-9a-f]{8})/open-folder"), Handler.h_ve_open_folder),
    ("GET", re.compile(r"/media/edit/([0-9a-f]{8})/export"), Handler.h_ve_export_file),
    ("GET", re.compile(r"/media/edit/([0-9a-f]{8})/(m[0-9a-f]{6})/strip"), Handler.h_ve_strip),
    ("GET", re.compile(r"/media/edit/([0-9a-f]{8})/(m[0-9a-f]{6})"), Handler.h_ve_media),
    ("GET", re.compile(r"/api/youtube"), Handler.h_yt_status),
    ("POST", re.compile(r"/api/youtube/client"), Handler.h_yt_client),
    ("DELETE", re.compile(r"/api/youtube/client"), Handler.h_yt_forget),
    ("POST", re.compile(r"/api/youtube/connect"), Handler.h_yt_connect),
    ("POST", re.compile(r"/api/youtube/disconnect"), Handler.h_yt_disconnect),
    ("POST", re.compile(r"/api/youtube/finish"), Handler.h_yt_finish),
    ("POST", re.compile(r"/api/youtube/prefs"), Handler.h_yt_prefs),
    ("POST", re.compile(r"/api/youtube/cancel"), Handler.h_yt_cancel),
    ("GET", re.compile(rf"/api/projects/{PID}/youtube"), Handler.h_yt_plan),
    ("POST", re.compile(rf"/api/projects/{PID}/youtube"), Handler.h_yt_upload),
    ("POST", re.compile(r"/api/sfx/split/link"), Handler.h_sfx_split_link),
    ("POST", re.compile(r"/api/sfx/split/file"), Handler.h_sfx_split_file),
    ("POST", re.compile(r"/api/sfx/split/detect"), Handler.h_sfx_split_detect),
    ("POST", re.compile(r"/api/sfx/split/save"), Handler.h_sfx_split_save),
    ("POST", re.compile(r"/api/sfx/split/cancel"), Handler.h_sfx_split_cancel),
    ("GET", re.compile(r"/media/sfxpending/([0-9a-f]{12})"), Handler.h_media_sfx_pending),
    ("POST", re.compile(r"/api/sfx/search"), Handler.h_sfx_search),
    ("POST", re.compile(r"/api/sfx/from-link"), Handler.h_sfx_from_link),
    ("GET", re.compile(r"/api/sfx"), Handler.h_sfx_list),
    ("POST", re.compile(r"/api/sfx"), Handler.h_sfx_upload),
    ("POST", re.compile(r"/api/sfx/rename"), Handler.h_sfx_rename),
    ("DELETE", re.compile(r"/api/sfx"), Handler.h_sfx_delete),
    ("GET", re.compile(r"/media/sfx/([a-z]{1,20})"), Handler.h_media_sfx),
    ("GET", re.compile(r"/media/sfxc/([A-Za-z0-9._-]{1,60})"), Handler.h_media_sfx_custom),
    ("GET", re.compile(r"/media/music/([A-Za-z0-9_-]{1,40})"), Handler.h_media_music),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)/sfx"), Handler.h_clip_sfx),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)/skip"), Handler.h_clip_skip),
    ("GET", re.compile(r"/api/jobs"), Handler.h_jobs),
    ("GET", re.compile(r"/api/account"), Handler.h_account_get),
    ("POST", re.compile(r"/api/account/sign-up"), Handler.h_account_sign_up),
    ("POST", re.compile(r"/api/account/sign-in"), Handler.h_account_sign_in),
    ("POST", re.compile(r"/api/account/sign-out"), Handler.h_account_sign_out),
    ("POST", re.compile(r"/api/account/check"), Handler.h_account_check),
    ("POST", re.compile(r"/api/account/delete"), Handler.h_account_delete),
    ("GET", re.compile(r"/api/admin/users"), Handler.h_admin_users),
    ("POST", re.compile(r"/api/admin/disable"), Handler.h_admin_disable),
    ("POST", re.compile(r"/api/admin/limit"), Handler.h_admin_limit),
    ("POST", re.compile(r"/api/admin/reset-device"), Handler.h_admin_reset_device),
    ("GET", re.compile(r"/api/admin/downloads"), Handler.h_admin_downloads),
    ("GET", re.compile(r"/api/clips/day"), Handler.h_clips_day),
    ("GET", re.compile(r"/api/editor"), Handler.h_editor_state),
    ("POST", re.compile(r"/api/editor/sample-preview"), Handler.h_editor_sample_preview),
    ("POST", re.compile(r"/api/editor/ask"), Handler.h_editor_ask),
    ("POST", re.compile(r"/api/editor/apply"), Handler.h_editor_apply),
    ("GET", re.compile(r"/api/brand"), Handler.h_brand_get),
    ("POST", re.compile(rf"/api/downloads/{PID}/music"), Handler.h_download_music),
    ("POST", re.compile(r"/api/music/from-paths"), Handler.h_music_from_paths),
    ("POST", re.compile(r"/api/music/search"), Handler.h_music_search),
    ("POST", re.compile(r"/api/music/from-link"), Handler.h_music_from_link),
    ("POST", re.compile(r"/api/music/default"), Handler.h_music_default),
    ("POST", re.compile(r"/api/music"), Handler.h_music_post),
    ("DELETE", re.compile(r"/api/music"), Handler.h_music_delete),
    ("GET", re.compile(r"/api/update"), Handler.h_update_get),
    ("POST", re.compile(r"/api/update/check"), Handler.h_update_check),
    ("POST", re.compile(r"/api/update/install"), Handler.h_update_install),
    ("GET", re.compile(r"/api/campaigns"), Handler.h_campaigns_get),
    ("POST", re.compile(r"/api/campaigns"), Handler.h_campaign_create),
    ("POST", re.compile(r"/api/campaigns/stream"), Handler.h_campaign_stream),
    ("POST", re.compile(r"/api/campaigns/([0-9a-f]{8})"), Handler.h_campaign_update),
    ("DELETE", re.compile(r"/api/campaigns/([0-9a-f]{8})"), Handler.h_campaign_delete),
    ("GET", re.compile(r"/api/campaigns/([0-9a-f]{8})/banner"), Handler.h_campaign_banner_get),
    ("GET", re.compile(r"/api/campaigns/([0-9a-f]{8})/banner-video"), Handler.h_campaign_banner_video_get),
    ("POST", re.compile(r"/api/campaigns/([0-9a-f]{8})/banner"), Handler.h_campaign_banner_post),
    ("DELETE", re.compile(r"/api/campaigns/([0-9a-f]{8})/banner"), Handler.h_campaign_banner_delete),
    ("GET", re.compile(r"/api/brand/logo"), Handler.h_logo_get),
    ("POST", re.compile(r"/api/logo"), Handler.h_logo_post),
    ("DELETE", re.compile(r"/api/logo"), Handler.h_logo_delete),
    ("POST", re.compile(r"/api/streams/look"), Handler.h_streams_look),
    ("POST", re.compile(r"/api/looks/editor"), Handler.h_look_save_editor),
    ("POST", re.compile(r"/api/looks"), Handler.h_look_save),
    ("DELETE", re.compile(r"/api/looks"), Handler.h_look_delete),
    ("POST", re.compile(rf"/api/projects/{PID}/apply-look"), Handler.h_project_apply_look),
    ("GET", re.compile(r"/api/projects"), Handler.h_projects_list),
    ("POST", re.compile(r"/api/projects"), Handler.h_projects_create),
    ("GET", re.compile(rf"/api/projects/{PID}"), Handler.h_project_get),
    ("DELETE", re.compile(rf"/api/projects/{PID}"), Handler.h_project_delete),
    ("POST", re.compile(rf"/api/projects/{PID}/retry"), Handler.h_project_retry),
    ("POST", re.compile(rf"/api/projects/{PID}/cancel"), Handler.h_project_cancel),
    ("POST", re.compile(rf"/api/projects/{PID}/rename"), Handler.h_project_rename),
    ("POST", re.compile(rf"/api/projects/{PID}/open-folder"), Handler.h_project_open),
    ("GET", re.compile(rf"/api/projects/{PID}/log"), Handler.h_project_log),
    ("POST", re.compile(rf"/api/projects/{PID}/export-settings"), Handler.h_project_export_settings),
    ("GET", re.compile(r"/api/caption-styles"), Handler.h_caption_styles),
    ("POST", re.compile(rf"/api/projects/{PID}/preview"), Handler.h_preview),
    ("POST", re.compile(rf"/api/projects/{PID}/write-text"), Handler.h_write_text),
    ("POST", re.compile(rf"/api/projects/{PID}/post-text"), Handler.h_post_text),
    ("POST", re.compile(rf"/api/projects/{PID}/search"), Handler.h_search),
    ("POST", re.compile(rf"/api/projects/{PID}/find-more"), Handler.h_find_more),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)/post"), Handler.h_clip_post),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)/submitted"), Handler.h_clip_submitted),
    ("GET", re.compile(r"/api/submit-windows"), Handler.h_submit_windows),
    ("POST", re.compile(rf"/api/projects/{PID}/export"), Handler.h_export),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)"), Handler.h_clip_patch),
    ("GET", re.compile(rf"/api/projects/{PID}/clips/(\d+)/text"), Handler.h_clip_text_get),
    ("POST", re.compile(rf"/api/projects/{PID}/clips/(\d+)/text"), Handler.h_clip_text_post),
    ("DELETE", re.compile(rf"/api/projects/{PID}/clips/(\d+)"), Handler.h_clip_delete),
    ("POST", re.compile(rf"/api/projects/{PID}/clips"), Handler.h_clip_add),
    ("GET", re.compile(rf"/media/{PID}/zip"), Handler.h_media_zip),
    ("GET", re.compile(rf"/media/{PID}/source"), Handler.h_media_source),
    ("GET", re.compile(rf"/media/{PID}/clip-preview/(\d+)"), Handler.h_media_clip_preview),
    ("GET", re.compile(rf"/media/{PID}/clip/(\d+)/captions"), Handler.h_media_captions),
    ("GET", re.compile(rf"/media/{PID}/clip/(\d+)/cover"), Handler.h_media_cover),
    ("GET", re.compile(rf"/media/{PID}/clip/(\d+)"), Handler.h_media_clip),
    ("GET", re.compile(rf"/media/{PID}/thumb"), Handler.h_media_thumb),
    ("GET", re.compile(rf"/media/{PID}/clipthumb/(\d+)"), Handler.h_media_clip_thumb),
]


def _open_folder(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        raise ApiError(501, f"Couldn't open the folder. It is here: {path}")


# ---------------------------------------------------------------------------- startup

class _Server(ThreadingHTTPServer):
    """On Windows a normal listening socket may SHARE a port that another program already uses, so the app
    could think it owned the port while something else answered the browser. Make the port exclusive there:
    if it is taken, binding fails and the app moves on to the next port."""
    request_queue_size = 128                      # the default of 5 makes Windows refuse ("connection reset") the page's files when the app is busy and several are asked for at once
    if sys.platform.startswith("win"):
        allow_reuse_address = False

    def server_bind(self):
        if sys.platform.startswith("win") and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(app: App, host: str = "127.0.0.1", port: int = 8795) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    app.extensions = addons.load(app, app.addon_routes)
    server = _Server((host, port), handler)
    server.daemon_threads = True
    return server


def _already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=0.7) as r:
            return r.read() == b"wantedclip"
    except Exception:  # noqa: BLE001
        return False


def _running_version(port: int) -> str | None:
    """The version the WantedClip on this port says it is (its page carries it), "0" for one too old to say, None when nothing answers."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            page = r.read(300_000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r'data-version="([^"_][^"]*)"', page)
    return m.group(1) if m else "0"


def _stop_running(port: int, wait: float = 12.0) -> bool:
    """Close the WantedClip that holds this port (Windows). True when nothing answers on the port afterwards."""
    if os.name != "nt":
        return False
    script = (f"Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue | "
              "ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }")
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    end = time.time() + wait
    while time.time() < end:
        if not _already_running(port):
            return True
        time.sleep(0.4)
    return False


def _take_over(port: int, log=print) -> bool:
    """After an update the old copy is easy to forget: it keeps the port, and starting the new one only opens the old one again.
    A newer WantedClip closes an older one that is still running. True when it did (the port is free), False to keep the old behaviour."""
    old = _running_version(port)
    if old is None:
        return False
    if not updater_mod.is_newer(__version__, old):
        return False
    log(f"An older WantedClip (version {old if old != '0' else 'unknown'}) is still running. Closing it so version {__version__} can start...")
    if _stop_running(port):
        time.sleep(1.0)
        return True
    log("Could not close it by itself. Close its window (or restart the computer) and start WantedClip again.")
    return False


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def hash_password(password: str, salt: str | None = None) -> str:
    """A salted hash of a password ("salt$hash"): what is saved, so the password itself is never written to a file."""
    salt = salt or secrets.token_hex(8)
    return f"{salt}${hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 150_000).hex()}"


def check_hashed(password: str, stored: str) -> bool:
    try:
        salt = stored.split("$", 1)[0]
    except (AttributeError, ValueError):
        return False
    return "$" in stored and hmac.compare_digest(hash_password(password, salt), stored)


def my_addresses(port: int) -> list[str]:
    """The addresses a phone on the same Wi-Fi (or on Tailscale) can use to open the app on this computer."""
    import socket
    found: list[str] = []

    def add(ip: str) -> None:
        if ip and not ip.startswith(("127.", "169.254.")) and ip not in found:
            found.append(ip)
    try:                                                           # the address used to reach the internet: the one on your home network
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))                    # nothing is sent: it only makes the system pick the right network
            add(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    tailscale = shutil.which("tailscale") or next((p for p in (r"C:\Program Files\Tailscale\tailscale.exe",) if Path(p).is_file()), None)
    if tailscale:
        try:
            out = subprocess.run([tailscale, "ip", "-4"], capture_output=True, text=True, timeout=4).stdout.split()
            for ip in out:
                add(ip)
        except (OSError, subprocess.SubprocessError):
            pass
    return [f"http://{ip}:{port}/" for ip in found]


def drive_folder_suggestion() -> str:
    """Where Google Drive for desktop shows your Drive on this computer (G:\\My Drive, or a My Drive folder in your user folder), plus a folder name for clips. "" if not found."""
    candidates: list[Path] = []
    if os.name == "nt":
        candidates += [Path(f"{letter}:/My Drive") for letter in "GHIJKLMNOPQRSTUVWXYZ"]
    home = Path.home()
    candidates += [home / "My Drive", home / "Google Drive" / "My Drive", home / "Google Drive"]
    for c in candidates:
        try:
            if c.is_dir():
                return str(c / "WantedClip clips")
        except OSError:
            continue
    return ""


def _crash_note(fh, text: str) -> None:
    if fh is not None:
        try:
            fh.write(text + "\n")
            fh.flush()
        except (OSError, ValueError):
            pass


ALIVE_EVERY = 30.0                      # seconds between the "still here" marks (alive.txt)
_CONSOLE_HANDLERS: list = []            # kept alive for as long as the app runs


def _wall(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t))


def _previous_run_note(root) -> str:
    """If the run before this one never wrote "stopped cleanly", what is known about when it ended: the last time it was seen alive."""
    try:
        text = (Path(root) / "crash.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    runs = re.split(r"(?m)^--- started ", text)[1:]
    if not runs or "--- stopped cleanly ---" in runs[-1]:
        return ""
    try:
        seen = f" It was last seen alive at {_wall(float((Path(root) / 'alive.txt').read_text().strip()))}."
    except (OSError, ValueError):
        seen = ""
    return ("The run before this one ended without saying goodbye (the black window was closed with its X, the program was ended in Task Manager or with "
            f"Stop WantedClip.bat, the computer lost power or restarted, or it crashed so hard nothing could be written).{seen}")


def _heartbeat_step(root, fh, last: float, now: float, every: float = ALIVE_EVERY) -> float:
    """One tick of the "still here" mark. A gap much longer than the tick means the computer was asleep (or the app frozen): say so, with the times."""
    if now - last > every * 3:
        _crash_note(fh, f"The computer was asleep, or the app was frozen, from {_wall(last)} to {_wall(now)} ({int((now - last) // 60)} min). "
                        "Recordings stop while the computer sleeps.")
    try:
        (Path(root) / "alive.txt").write_text(str(now), encoding="utf-8")
    except OSError:
        pass
    return now


def _start_heartbeat(root, fh) -> None:
    def beat():
        last = time.time()
        while True:
            time.sleep(ALIVE_EVERY)
            last = _heartbeat_step(root, fh, last, time.time())
    threading.Thread(target=beat, daemon=True, name="alive-mark").start()


def _log_console_events(fh) -> None:
    """Windows tells the app when its black window is closed, when you sign out and when the computer shuts down: write that down."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        routine = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        names = {0: "Ctrl+C", 1: "Ctrl+Break", 2: "the black window was closed", 5: "you signed out", 6: "the computer is shutting down"}

        def handler(event):
            _crash_note(fh, f"--- {_wall(time.time())}: {names.get(event, 'console event ' + str(event))} ---")
            return 0                                                   # carry on with Windows' own handling (the app ends)
        _CONSOLE_HANDLERS.append(routine(handler))
        ctypes.windll.kernel32.SetConsoleCtrlHandler(_CONSOLE_HANDLERS[-1], 1)
    except Exception:  # noqa: BLE001
        pass


def _start_crash_log(root):
    """crash.log in your WantedClip folder: a line each time the app starts and stops, any uncaught error from a background thread, and,
    if the program itself crashes (not just an error), the stack at that moment. It also says when the black window was closed, when the
    computer slept, and when the run before this one was last seen alive. "Check my setup" reads it."""
    try:
        import faulthandler
        previous = _previous_run_note(root)
        fh = open(Path(root) / "crash.log", "a", buffering=1, encoding="utf-8", errors="replace")
        fh.write(f"--- started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        if previous:
            fh.write(previous + "\n")
        faulthandler.enable(file=fh, all_threads=True)
        _start_heartbeat(root, fh)
        _log_console_events(fh)
    except Exception:  # noqa: BLE001 - a log must never stop the app
        return None

    def thread_error(args):
        if args.exc_type is SystemExit:
            return
        _crash_note(fh, f"UNCAUGHT error in thread {getattr(args.thread, 'name', '?')} at {time.strftime('%H:%M:%S')}:\n"
                        + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))[-1500:])
        traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = thread_error
    return fh


def remote_plan(want: bool, saved: dict, env: dict, local: bool, public_password: str | None) -> tuple[bool, str | None, bool, str]:
    """Should the app also listen to other devices? Returns (remote, password to check, that password is a hash, a warning to print).
    Switched on by --remote or the Settings row (a saved hash), or on a server by WANTEDCLIP_PASSWORD in the environment (a plain password)."""
    from_env = env.get("WANTEDCLIP_PASSWORD") or None
    if not ((want or saved.get("remote_access") or from_env) and local and not public_password):
        return False, None, False, ""
    if from_env:
        return True, from_env, False, ""
    if not saved.get("remote_pw"):
        return False, None, False, ("Opening from other devices is switched on, but no password is set yet. Set one in Settings first. "
                                    "The app stays on this computer only.")
    return True, saved["remote_pw"], True, ""


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wantedclip.gui", description="Open the WantedClip app.")
    ap.add_argument("--port", type=int, default=8795)
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on. Anything other than this computer makes it a public website "
                         "and requires the APP_PASSWORD environment variable")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    ap.add_argument("--remote", action="store_true", help="also let your phone and other devices open the app (the password set in Settings is needed)")
    args = ap.parse_args(argv)
    if os.environ.get("WANTEDCLIP_NO_BROWSER"):             # WantedClip.exe opens the page itself (it is allowed to bring the browser to the front)
        args.no_browser = True

    local = args.host in LOOPBACK
    password = os.environ.get("APP_PASSWORD") or None
    store = Store()
    saved = store.settings()
    remote, remote_password, hashed, warning = remote_plan(args.remote, saved, os.environ, local, password)
    if warning:
        print("\n  " + warning)
    if not local and not password:
        sys.exit("Refusing to start on a public address without a password.\n"
                 "Set the APP_PASSWORD environment variable (on Hugging Face: Settings > Secrets), then try again.")

    if local and _already_running(args.port) and not _take_over(args.port):
        print("WantedClip is already running; opening it in your browser.")
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
        return

    try:
        max_mb = int(os.environ["WANTEDCLIP_MAX_UPLOAD_MB"]) if os.environ.get("WANTEDCLIP_MAX_UPLOAD_MB") else None
    except ValueError:
        max_mb = None
    app = App(store=store, password=remote_password if remote else password, public=not local, max_upload_mb=max_mb, remote=remote)
    app.password_hashed = hashed
    crash_log = _start_crash_log(app.store.root)
    from .. import winjob
    winjob.kill_children_on_exit()                  # when the app ends, the recorders and helpers it started end with it (no files left locked)
    server = None
    for port in (range(args.port, args.port + 20) if local else [args.port]):  # a website must use its port
        try:
            server = make_server(app, host="0.0.0.0" if remote else args.host, port=port)
            app.port = port
            break
        except OSError:
            continue
    if server is None:
        sys.exit(f"Couldn't start: port {args.port} is not available.")
    url = f"http://{'127.0.0.1' if local else args.host}:{port}/"
    if local and port != args.port:
        print(f"\n  (Port {args.port} is used by another program, so WantedClip is using {port} instead.)")
    if local:
        app.keepawake.start()                       # the computer is kept awake while streams are watched
        if app.updater is not None:
            app.updater.run_forever()               # looks for a newer version now and then (Settings can switch that off)
    if app.streams is not None:
        app.streams.start_export_sweeper()          # every stream clip gets exported, even ones a restart or a failure left behind
        picked = app.streams.resume()               # the streams that were being watched when the app was closed are watched again
        if picked:
            print(f"\n  Picked up {picked} stream watch{'es' if picked != 1 else ''} from last time.")
    if app.radar is not None:
        app.radar.resume()                          # the stream radar carries on if you left it switched on
    if not app.public:
        licence_mod.ENFORCE = True                  # the clip limit of the plans only counts in the real app (see licence.py)
        licence_mod.start()                         # asks Gumroad again every few days whether the subscription still runs
    if app.stats is not None:
        app.stats.start()                           # a note about how the app is used, once a day, only if you said yes (nothing happens before that)
    print(f"\n  WantedClip is running at {url}" + ("" if local else "  (password protected)"))
    if remote:
        print("  Open it on your phone or another device (sign in with your password):")
        for address in my_addresses(port) or ["(no network address found)"]:
            print(f"      {address}")
        print("  If Windows asks, allow WantedClip through the firewall on private networks.")
    print(f"  Your projects are saved in: {app.store.root}")
    if media.LOCAL_FFMPEG:
        print(f"  Using the ffmpeg found in: {media.LOCAL_FFMPEG}")
    if shutil.which("ffmpeg") is None:
        print("\n  WARNING: ffmpeg was not found. Download https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip,"
              "\n  unzip it into your Downloads folder, then start this again.")
    if local:
        print("\n  Leave this window open while you use the app. Close it to stop.\n")
    sys.stdout.flush()
    if local and not args.no_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        _crash_note(crash_log, "--- stopped cleanly ---")
