"""How the app signs in to YouTube (for age-restricted videos) and how it explains a failed download."""
from __future__ import annotations

import os
import re
import shutil
import sys
import sysconfig
from pathlib import Path

RUNTIMES = ("deno", "node", "bun", "quickjs")        # JavaScript runtimes yt-dlp can use (it prefers them in this order)


def _runtime_dirs() -> list[Path]:
    """Places a runtime installed with pip (or dropped next to the app) may be, even when they are not on the PATH."""
    dirs = [Path(sys.executable).parent, Path(sys.executable).parent / "Scripts"]
    for scheme in (None, "nt_user", "posix_user"):
        try:
            p = sysconfig.get_path("scripts", scheme) if scheme else sysconfig.get_path("scripts")
        except (KeyError, ValueError):
            continue
        if p:
            dirs.append(Path(p))
    dirs += [Path(__file__).resolve().parents[2] / "tools", Path(os.environ.get("WANTEDCLIP_TOOLS", "")) if os.environ.get("WANTEDCLIP_TOOLS") else Path("")]
    return [d for d in dirs if str(d) not in ("", ".")]


def find_runtime(name: str) -> str | None:
    """The full path of a JavaScript runtime program, or None if this computer doesn't have it."""
    found = shutil.which(name)
    if found:
        return found
    exe = name + (".exe" if os.name == "nt" else "")
    for d in _runtime_dirs():
        try:
            if (d / exe).is_file():
                return str(d / exe)
        except OSError:
            continue
    return None


def js_runtimes() -> dict:
    """The yt-dlp option that switches on every JavaScript runtime we can find. YouTube downloads need one nowadays:
    without it yt-dlp only gets a reduced set of video formats and often fails with "not available" or "sign in"."""
    out = {}
    for name in RUNTIMES:
        path = find_runtime(name)
        out[name] = {"path": path} if path else {}
    return out


def have_js_runtime() -> bool:
    return any(find_runtime(n) for n in RUNTIMES)


def network_options(store) -> dict:
    """yt-dlp options for any site that is not YouTube (Twitch ...): the computer's own list of trusted certificates, like the YouTube ones below. Without this
    the built-in certificate bundle is used, which a school or work network (or an antivirus program) makes fail."""
    opts: dict = {"compat_opts": ["no-certifi"]}
    if store.settings().get("ignore_certs"):
        opts["nocheckcertificate"] = True
    return opts


def auth_options(store) -> tuple[dict, str]:
    """yt-dlp options (the JavaScript runtime, and the user's YouTube login if there is one), and a name for the login
    ("cookies.txt", a browser, or "")."""
    # Use the computer's own list of trusted certificates (what the browser uses), not yt-dlp's built-in bundle: school and work networks and
    # antivirus programs replace YouTube's certificate with their own, which the built-in bundle rejects ("CERTIFICATE_VERIFY_FAILED").
    opts: dict = {"js_runtimes": js_runtimes(), "compat_opts": ["no-certifi"]}
    if store.settings().get("ignore_certs"):                    # an explicit choice in Settings, for a network that cannot be made to work otherwise
        opts["nocheckcertificate"] = True
    cookie_file = store.root / "cookies.txt"
    browser = store.settings().get("cookies_browser") or ""
    if cookie_file.is_file():           # an exported cookies.txt is the most reliable way to be "signed in"
        return {**opts, "cookiefile": str(cookie_file)}, "cookies.txt"
    if browser:                         # otherwise borrow a browser's YouTube login
        return {**opts, "cookiesfrombrowser": (browser,)}, browser
    return opts, ""


ONE_PIECE = "b[height<=1080]/b"          # a single ready-made file: nothing to join, so ffmpeg's joining step is not needed


def is_join_error(raw: str) -> bool:
    """True when the video and sound downloaded but joining them (an ffmpeg step) failed."""
    low = re.sub(r"\x1b\[[0-9;]*m", "", str(raw)).lower()
    return "postprocessing" in low or ("ffmpeg" in low and ("merge" in low or "codec" in low or "not found" in low))


NO_RUNTIME_HINT = (" This computer has no JavaScript runtime, which YouTube downloads need now: double-click "
                   "\"Install Download Helper.bat\" in the app folder (about 30 MB, it works on every Windows laptop), then start the app again.")


def download_message(raw: str, browser: str = "") -> str:
    """A plain-words reason for a failed download (yt-dlp's own text is full of codes and colours)."""
    msg = _download_message(raw, browser)
    youtube_trouble = re.search(r"not available|unavailable|sign in|player response|format is not available|nsig|signature",
                                re.sub(r"\x1b\[[0-9;]*m", "", str(raw)), re.I)
    return msg + NO_RUNTIME_HINT if youtube_trouble and not have_js_runtime() else msg


FORBIDDEN = re.compile(r"HTTP Error 403|403:? Forbidden|unable to download video data", re.I)
CLIENT_FALLBACKS = (["web_safari"], ["tv"], ["mweb"], ["android_vr"])      # YouTube treats each kind of app differently: if one is refused, another often works


def is_forbidden(raw) -> bool:
    """True when YouTube answered "403 Forbidden" to the video data itself (it knew the video, but would not hand it to this kind of app)."""
    return bool(FORBIDDEN.search(plain_error(raw)))


def retry_other_clients(url: str, error: Exception, run, say=lambda msg: None, clean=lambda: None, should_stop=lambda: False):
    """After a "403 Forbidden" from YouTube, ask again the way other apps do (web_safari, tv, mweb, android_vr), one after the other.
    `run(extra_options)` does the download and returns its result; the FIRST error is raised when none of them works."""
    if not is_forbidden(error) or not re.search(r"youtube\.com|youtu\.be", str(url)):
        raise error
    for n, clients in enumerate(CLIENT_FALLBACKS, 1):
        if should_stop():
            break
        say(f"YouTube said no. Trying another way ({n} of {len(CLIENT_FALLBACKS)})...")
        clean()
        try:
            return run({"extractor_args": {"youtube": {"player_client": list(clients)}}})
        except Exception:  # noqa: BLE001 - the next way may work
            continue
    raise error


PERMANENT = re.compile(r"confirm your age|age[- ]restricted|inappropriate for some users|members[- ]only|join this channel|private video", re.I)


def is_permanent(raw) -> bool:
    """True when trying again can never help until YOU change something (the video is age-restricted or members-only: it needs a signed-in
    account). "Prove you are not a bot" is not one of these: that one passes by itself."""
    return bool(PERMANENT.search(plain_error(raw)))


BOILERPLATE = re.compile(r";?\s*please report this issue.*$", re.I | re.S)       # yt-dlp adds this ("... confirm you are on the latest version") to almost every error
NETWORK = re.compile(r"unable to connect to proxy|tunnel connection failed|getaddrinfo|name or service not known|temporary failure in name resolution|"
                     r"network is unreachable|timed out|connection (reset|refused|aborted)|winerror 100(54|60|61)|ssl:|certificate verify|remote end closed", re.I)


def plain_error(raw) -> str:
    """yt-dlp's error without its colours and without the boilerplate sentence that makes every error look like "update me"."""
    text = re.sub(r"\x1b\[[0-9;]*m|\[[0-9;]*m", "", str(raw)).replace("ERROR:", "").strip()
    return BOILERPLATE.sub("", text).strip()


CERTIFICATE = re.compile(r"certificate_verify_failed|certificate verify failed|self[- ]signed certificate|unable to get local issuer", re.I)
CERTIFICATE_MESSAGE = ("This network (or an antivirus program) is replacing YouTube's security certificate, so the app does not trust the "
                       "connection. The app uses Windows' own list of trusted certificates, which usually fixes it: close the app and start it "
                       "again. If it still fails, try your phone's hotspot, or in Settings turn on \"Allow YouTube even if this network's "
                       "certificate can't be checked\" (only on a network you trust).")


def _download_message(raw: str, browser: str = "") -> str:
    text = plain_error(raw)
    low = text.lower()
    if CERTIFICATE.search(text):
        return CERTIFICATE_MESSAGE
    if NETWORK.search(text) and not re.search(r"sign in|age-restricted|private video", low):
        return ("Couldn't reach YouTube from this computer. Check the internet connection. A school or work network, a VPN or a firewall can block it: "
                "try another network (your phone's hotspot works), then try again.")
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
                "your WantedClip folder; the app uses it automatically.")
    if "player response" in low or "unable to extract" in low or "nsig" in low or "signature extraction" in low or "challenge solving" in low:
        return ("The downloader inside the app is out of date (YouTube changes often). Double-click \"Update Downloader.bat\" "
                "in your WantedClip folder, then start the app again and try again. If it still fails after that, your "
                "network may be blocking YouTube: then drag a video file into the app instead.")
    if FORBIDDEN.search(text):
        return ("YouTube would not hand over this video (403 Forbidden), even after the app tried four other ways. Usually an update fixes it: "
                "double-click \"Update Downloader.bat\", then start the app again. If it still fails, choose the browser you are signed in to "
                "YouTube with (Settings, YouTube login), or use \"Get it on YTDown instead\".")
    if is_join_error(text):
        return ("The video downloaded but joining its picture and sound failed (an ffmpeg problem on this computer). "
                "Drag a video file into the app instead, or try again later.")
    if "private video" in low or "members-only" in low or "join this channel" in low:
        return "This video is private or members-only, so it can't be downloaded."
    if "not available" in low or "unavailable" in low:
        return ("YouTube says this video isn't available to this computer. The video may be removed, but more often the network "
                "(school, work, or Colab) is being blocked by YouTube. Try the same link on another connection, or drag a video "
                "file into the app instead.")
    return "The download failed: " + text[:300]


