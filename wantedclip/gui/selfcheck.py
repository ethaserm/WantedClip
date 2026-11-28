"""Check my setup: tries every part the app depends on and says, in plain words, what works and what does not.

Most trouble is about the computer the app runs on (an old downloader, a missing helper, a blocked network, a full disk), which nobody
can see from outside. Each check gives {id, title, state, detail, fix}: state is "ok", "warn" or "bad"."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from ..net import relaxed_context

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"        # YouTube's first video: an ordinary, always-there video to test opening a link with


def _row(cid: str, title: str, state: str, detail: str, fix: str = "") -> dict:
    return {"id": cid, "title": title, "state": state, "detail": detail, "fix": fix}


def _plain(raw) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", str(raw)).replace("ERROR:", "").strip()


# ------------------------------------------------------------------------------------------- the individual checks

def check_ffmpeg() -> dict:
    exe = shutil.which("ffmpeg")
    if not exe:
        return _row("ffmpeg", "Video tools (ffmpeg)", "bad", "ffmpeg was not found, so no clip can be cut.",
                    "Download https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip, unzip it into your Downloads folder and start the app again.")
    try:
        first = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0]
        from ..media import ffmpeg_has_filter
        if not ffmpeg_has_filter("ass"):
            return _row("ffmpeg", "Video tools (ffmpeg)", "bad", f"{first}: it has no subtitle engine, so captions and titles cannot be drawn.",
                        "Use the 'release-essentials' ffmpeg build from gyan.dev (see the README).")
        return _row("ffmpeg", "Video tools (ffmpeg)", "ok", first[:80])
    except (OSError, subprocess.TimeoutExpired, IndexError) as e:
        return _row("ffmpeg", "Video tools (ffmpeg)", "bad", f"ffmpeg is there but did not run: {e}", "Install ffmpeg again.")


def check_parts() -> dict:
    missing = []
    for mod in ("faster_whisper", "cv2", "numpy", "yt_dlp"):
        try:
            __import__(mod)
        except Exception as e:  # noqa: BLE001
            missing.append(f"{mod} ({_plain(e)[:60]})")
    if missing:
        return _row("parts", "Program parts", "bad", "Missing or broken: " + ", ".join(missing),
                    "Close the app and double-click Start WantedClip.bat again: it installs what is missing.")
    return _row("parts", "Program parts", "ok", "Speech recognition, picture tools and the downloader are all there.")


def check_downloader() -> dict:
    try:
        import yt_dlp
        version = yt_dlp.version.__version__
    except Exception as e:  # noqa: BLE001
        return _row("ytdlp", "YouTube downloader (yt-dlp)", "bad", f"Not available: {_plain(e)[:80]}", "Double-click Update Downloader.bat.")
    try:
        y, m, d = (int(x) for x in version.split(".")[:3])
        age = (date.today() - date(y, m, d)).days
    except (ValueError, TypeError):
        return _row("ytdlp", "YouTube downloader (yt-dlp)", "ok", f"Version {version}.")
    if age > 60:
        return _row("ytdlp", "YouTube downloader (yt-dlp)", "bad", f"Version {version} is {age} days old. YouTube changes every week or two, so an old one stops working.",
                    "Double-click Update Downloader.bat (or start the app with Start WantedClip.bat: it updates by itself once a day).")
    if age > 21:
        return _row("ytdlp", "YouTube downloader (yt-dlp)", "warn", f"Version {version} is {age} days old.", "Double-click Update Downloader.bat if YouTube links fail.")
    return _row("ytdlp", "YouTube downloader (yt-dlp)", "ok", f"Version {version} ({age} days old).")


def check_js() -> dict:
    from .ytauth import RUNTIMES, find_runtime
    found = [(n, find_runtime(n)) for n in RUNTIMES if find_runtime(n)]
    if not found:
        return _row("js", "YouTube helper (a JavaScript program)", "bad", "None found. YouTube links cannot be opened without one.",
                    "Double-click Install Download Helper.bat (about 30 MB), then start the app again.")
    name, path = found[0]
    try:
        r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15)
        out = (r.stdout or r.stderr).strip().splitlines()[0][:60] if (r.stdout or r.stderr).strip() else ""
        if r.returncode != 0:
            raise OSError(out or f"exit code {r.returncode}")
    except (OSError, subprocess.TimeoutExpired, IndexError) as e:
        return _row("js", "YouTube helper (a JavaScript program)", "bad", f"{name} is installed but does not run: {_plain(e)[:80]}",
                    "Double-click Install Download Helper.bat to get one that works on this computer.")
    try:
        import yt_dlp_ejs  # noqa: F401
    except Exception:  # noqa: BLE001
        return _row("js", "YouTube helper (a JavaScript program)", "bad", f"{name} works ({out}), but yt-dlp's helper scripts are missing.",
                    "Double-click Update Downloader.bat.")
    return _row("js", "YouTube helper (a JavaScript program)", "ok", f"{name} {out} works, and yt-dlp's helper scripts are installed.")


def check_internet() -> dict:
    results = []
    for name, url in (("YouTube", "https://www.youtube.com/generate_204"), ("Google", "https://www.google.com/generate_204")):
        t0 = time.time()
        try:
            urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=10, context=relaxed_context()).read(10)
            results.append((name, True, f"{time.time() - t0:.1f} s"))
        except urllib.error.HTTPError as e:
            results.append((name, e.code < 500, f"answered {e.code}"))
        except OSError as e:
            results.append((name, False, _plain(getattr(e, "reason", e))[:60]))
    if all(ok for _, ok, _ in results):
        return _row("net", "Internet", "ok", "YouTube and Google both answered (" + ", ".join(f"{n} {d}" for n, _, d in results) + ").")
    bad = ", ".join(f"{n}: {d}" for n, ok, d in results if not ok)
    return _row("net", "Internet", "bad", f"Could not reach: {bad}.", "Check the connection. A school, work or VPN network can block YouTube: try another network or your phone's hotspot.")


def check_open(url: str, extra: dict) -> dict:
    """Ask yt-dlp to open a video (nothing is downloaded): the same step a recording starts with."""
    title = "Opening a YouTube link"
    try:
        import yt_dlp
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 20, "format": "best", **extra}
        from ..streamclip import _QuietLog
        opts["logger"] = _QuietLog()
        t0 = time.time()
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False) or {}
        took = time.time() - t0
        what = "the live stream" if info.get("is_live") else "the video"
        return _row("open", title, "ok", f"yt-dlp opened {what} \"{str(info.get('title') or '')[:50]}\" in {took:.1f} s.")
    except Exception as e:  # noqa: BLE001
        from .ytauth import plain_error
        raw = plain_error(e)
        try:
            from .ytauth import download_message
            friendly = download_message(str(e), "")
        except Exception:  # noqa: BLE001
            friendly = ""
        return _row("open", title, "bad", f"yt-dlp could not open it. It said: {raw[:260]}", friendly or "Try Update Downloader.bat.")


def check_disk(root: Path) -> dict:
    try:
        free = shutil.disk_usage(root).free / 1024 ** 3
    except OSError as e:
        return _row("disk", "Disk space", "warn", f"Could not read it: {e}")
    if free < 5:
        return _row("disk", "Disk space", "bad", f"Only {free:.1f} GB free where WantedClip keeps its files.", "Free some space: a stream recording takes 1 to 2.5 GB an hour.")
    if free < 20:
        return _row("disk", "Disk space", "warn", f"{free:.0f} GB free. A stream recording takes 1 to 2.5 GB an hour, and the radar will not start one under 15 GB.", "Free some space before a long stream.")
    return _row("disk", "Disk space", "ok", f"{free:.0f} GB free.")


def check_whisper(size: str) -> dict:
    cache = Path.home() / ".cache" / "huggingface" / "hub"
    have = cache.is_dir() and any(cache.glob(f"models--*faster-whisper-{size}*"))
    if have:
        return _row("whisper", "Speech recognition model", "ok", f"The '{size}' model is already on this computer.")
    return _row("whisper", "Speech recognition model", "warn", f"The '{size}' model is not downloaded yet: the first clip downloads it (about 150 MB for 'base'), so it needs the internet once and takes a few minutes.",
                "Make one clip while you have time, so later ones are quick.")


def check_faces() -> dict:
    try:
        import cv2
        if not hasattr(cv2, "CascadeClassifier"):
            return _row("faces", "Face finder", "warn", "This computer's OpenCV cannot find faces, so the facecam layouts fall back to the whole-screen look.",
                        "Optional: pip install opencv-python-headless")
        return _row("faces", "Face finder", "ok", "Faces can be found, so the facecam and face-following layouts work.")
    except Exception as e:  # noqa: BLE001
        return _row("faces", "Face finder", "warn", f"Not available: {_plain(e)[:80]}")


def check_folders(settings: dict) -> list[dict]:
    rows = []
    out = (settings.get("export_folder") or "").strip()
    if out:
        f = Path(out)
        try:
            f.mkdir(parents=True, exist_ok=True)
            probe = f / ".wantedclip_write_test"
            probe.write_text("ok")
            probe.unlink()
            rows.append(_row("export", "Folder for finished clips", "ok", f"{out} can be written to."))
        except OSError as e:
            rows.append(_row("export", "Folder for finished clips", "bad", f"{out}: {_plain(e)[:80]}", "Check the path in Settings, and that Google Drive for desktop is running if it is a Drive folder."))
    else:
        rows.append(_row("export", "Folder for finished clips", "warn", "Not set: clips stay inside the WantedClip folder only.", "Settings → 'Also save finished clips in this folder'."))
    src = (settings.get("autoclip_folder") or "").strip()
    if src:
        f = Path(src)
        if f.is_dir():
            from ..autoclip import videos_in
            waiting = len(videos_in(f, settle=0))
            rows.append(_row("autoclip", "Auto Clip videos folder", "ok", f"{src}: {waiting} video{'s' if waiting != 1 else ''} waiting."))
        else:
            rows.append(_row("autoclip", "Auto Clip videos folder", "bad", f"{src} was not found.", "Is Google Drive for desktop running? Check the path in Settings."))
    return rows


def check_account(app) -> dict:
    st = app.youtube.status()
    if st["connected"]:
        ch = (st.get("channel") or {}).get("title") or "your channel"
        return _row("youtube", "YouTube upload", "ok", f"Connected to {ch}.")
    if st["client"]:
        return _row("youtube", "YouTube upload", "warn", "The Google key is saved but no channel is connected.", "Settings → YouTube channel → Connect channel.")
    return _row("youtube", "YouTube upload", "warn", "Not set up yet (optional).", "Settings → YouTube channel.")


def check_power(app) -> dict | None:
    from .. import power
    if not power.supported():
        return None
    lid = power.lid_state()
    watching = app._needs_awake()
    if lid is None:
        return _row("power", "Sleep and the laptop lid", "ok", "This computer has no lid setting (a desktop): it only sleeps if Windows is set to, and the app keeps it awake while streams are watched.")
    if lid["ac"] == power.DO_NOTHING and lid["dc"] == power.DO_NOTHING:
        return _row("power", "Sleep and the laptop lid", "ok", "Closing the lid does nothing, so streams keep being watched. The app also keeps the computer awake while it watches.")
    return _row("power", "Sleep and the laptop lid", "warn" if watching else "ok",
                f"Closing the lid puts this laptop to sleep (plugged in: {lid['ac_name']}, on battery: {lid['dc_name']}), which stops every stream watch.",
                "Streams tab → \"Keep watching with the lid closed\" (keep it plugged in and not in a bag: it gets warm).")


def check_crashes(root: Path) -> dict | None:
    """Did the app stop by itself? crash.log has a line when it starts and when it stops cleanly (see server._start_crash_log)."""
    try:
        text = (Path(root) / "crash.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    runs = re.split(r"(?m)^--- started ", text)[1:]
    if not runs:
        return None
    last = runs[-1]
    fatal = [r for r in runs if re.search(r"Fatal Python error|Windows fatal exception|UNCAUGHT error", r)]
    unclean = sum(1 for r in runs[:-1] if "--- stopped cleanly ---" not in r)           # every earlier start that did not end cleanly (a closed window counts too)
    if fatal:
        tail = re.sub(r"\s+", " ", fatal[-1])[-400:]
        return _row("crash", "Did the app stop by itself?", "bad", f"Yes: it stopped with an error ({len(fatal)} time{'s' if len(fatal) != 1 else ''}). Last one: {tail}",
                    "Send this report: it names the cause. The app restarts by itself when started with Start WantedClip.bat.")
    if "ended without saying goodbye" in last:
        said = re.sub(r"\s+", " ", re.search(r"The run before this one ended without saying goodbye[^\n]*", last).group(0))[:420]
        return _row("crash", "Did the app stop by itself?", "warn", said + " If you did not close it yourself, send this report.",
                    "Look for \"asleep\" or \"black window was closed\" lines in crash.log: they say what happened.")
    if unclean >= 3:
        return _row("crash", "Did the app stop by itself?", "warn", f"It did not stop cleanly {unclean} times in the past (closing the black window or switching the computer off counts too).",
                    "If you did not close it yourself, send this report.")
    return _row("crash", "Did the app stop by itself?", "ok", "No crashes recorded.")


def check_radar(app) -> dict | None:
    r = getattr(app, "radar", None)
    if r is None:
        return None
    s, c = r.status, r.settings()
    if not s["last"]:
        return _row("radar", "Stream radar", "warn", "It has not looked yet.", "Streams tab → Look now.")
    line = f"YouTube: {s['youtube'] or '-'}; Twitch: {s['twitch'] or '-'}" + ("; switched ON" if c["on"] else "; switched off")
    bad = "couldn't look" in s["youtube"]
    return _row("radar", "Stream radar", "bad" if bad else "ok", line[:240], "Open Settings → YouTube login and pick your browser." if bad else "")


# ------------------------------------------------------------------------------------------- all of them

def run_checks(app, url: str = "") -> list[dict]:
    """Every check, in the order a person would think of them. `url`: a link to try opening (a live stream is best); blank = an ordinary video."""
    from .ytauth import auth_options
    settings = app.store.settings()
    try:
        extra = auth_options(app.store)[0]
    except Exception:  # noqa: BLE001
        extra = {}
    target = url.strip() or ZOO
    steps = [check_ffmpeg, check_parts, check_downloader, check_js, check_internet, lambda: check_open(target, extra),
             lambda: check_disk(app.store.root), lambda: check_whisper(str(settings.get("whisper") or "base")), check_faces,
             lambda: check_folders(settings), lambda: check_account(app), lambda: check_power(app), lambda: check_crashes(app.store.root), lambda: check_radar(app)]
    rows: list[dict] = []
    for step in steps:
        try:
            got = step()
        except Exception as e:  # noqa: BLE001 - a check that breaks is itself a finding
            got = _row("error", "A check failed", "bad", _plain(e)[:200])
        for r in got if isinstance(got, list) else [got]:
            if r:
                rows.append(r)
    return rows


def report(rows: list[dict]) -> str:
    """The results as plain text to paste into a message."""
    mark = {"ok": "OK  ", "warn": "WARN", "bad": "BAD "}
    lines = [f"WantedClip setup check  (python {sys.version.split()[0]}, {sys.platform})"]
    for r in rows:
        lines.append(f"{mark.get(r['state'], '?   ')} {r['title']}: {r['detail']}" + (f"  -> {r['fix']}" if r["fix"] and r["state"] != "ok" else ""))
    return "\n".join(lines)
