"""How the app signs in to YouTube (for age-restricted videos) and how it explains a failed download."""
from __future__ import annotations

import re


def auth_options(store) -> tuple[dict, str]:
    """yt-dlp options that carry the user's YouTube login, and a name for it ("cookies.txt", a browser, or "")."""
    cookie_file = store.root / "cookies.txt"
    browser = store.settings().get("cookies_browser") or ""
    if cookie_file.is_file():           # an exported cookies.txt is the most reliable way to be "signed in"
        return {"cookiefile": str(cookie_file)}, "cookies.txt"
    if browser:                         # otherwise borrow a browser's YouTube login
        return {"cookiesfrombrowser": (browser,)}, browser
    return {}, ""


ONE_PIECE = "b[height<=1080]/b"          # a single ready-made file: nothing to join, so ffmpeg's joining step is not needed


def is_join_error(raw: str) -> bool:
    """True when the video and sound downloaded but joining them (an ffmpeg step) failed."""
    low = re.sub(r"\x1b\[[0-9;]*m", "", str(raw)).lower()
    return "postprocessing" in low or ("ffmpeg" in low and ("merge" in low or "codec" in low or "not found" in low))


def download_message(raw: str, browser: str = "") -> str:
    """A plain-words reason for a failed download (yt-dlp's own text is full of codes and colours)."""
    text = re.sub(r"\x1b\[[0-9;]*m|\[[0-9;]*m", "", raw).replace("ERROR:", "").strip()
    low = text.lower()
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
                "your FreeOpusClip folder; the app uses it automatically.")
    if "player response" in low or "latest version" in low or "yt-dlp -u" in low or "unable to extract" in low:
        return ("The downloader inside the app is out of date (YouTube changes often). Double-click \"Update Downloader.bat\" "
                "in your FreeOpusClip folder, then start the app again and try again. If it still fails after that, your "
                "network may be blocking YouTube: then drag a video file into the app instead.")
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


