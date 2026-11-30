"""The end card: a short animated closing scene added AFTER the last word of every clip ("Want to make clips like this? WantedClip. Free for Windows, link in bio").

Two kinds: one the app draws by itself (dark and warm like the website: the logo, two lines and a line that grows, arriving one after the other, with the words,
the link line and the length chosen in Settings), or a video you made yourself (mp4, mov, webm or gif, up to 10 seconds) which is fitted to the clip's size.
It is added at the end, so nothing in the clip is covered. It is made to match the clip (same size, same pictures a second, same sound settings) and joined
without touching the clip's own picture; if the two cannot be joined that way they are joined by making the video again. Never on a campaign clip."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .media import probe

MODES = ("off", "builtin", "custom")
DEFAULT_TITLE = "Want to make clips like this?"
DEFAULT_NAME = "WantedClip"
DEFAULT_LINE = "Free for Windows - link in bio"
SECONDS = (2.0, 6.0)
DEFAULT_SECONDS = 3.0
CUSTOM_MAX = 10.0
VIDEO_TYPES = (".mp4", ".mov", ".webm", ".gif", ".m4v", ".mkv")
ORANGE_BGR = (31, 106, 255)


def clean_text(text, limit: int) -> str:
    """One line, no braces or backslashes (they would be read as subtitle codes)."""
    return re.sub(r"[{}\\<>\x00-\x1f]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:limit]


def clean_seconds(v) -> float:
    return round(max(SECONDS[0], min(SECONDS[1], float(v))), 1) if isinstance(v, (int, float)) and not isinstance(v, bool) else DEFAULT_SECONDS


def config(settings: dict | None, brand_dir) -> dict | None:
    """What the renderer needs from the saved settings, or None when there is no end card."""
    s = settings or {}
    mode = s.get("outro") if s.get("outro") in MODES else "off"
    if mode == "off":
        return None
    out = {"mode": mode, "title": clean_text(s.get("outro_title"), 60) or DEFAULT_TITLE, "name": clean_text(s.get("outro_name"), 24) or DEFAULT_NAME,
           "line": clean_text(s.get("outro_line"), 60) or DEFAULT_LINE, "seconds": clean_seconds(s.get("outro_seconds"))}
    if mode == "custom":
        f = Path(brand_dir) / str(s.get("outro_file") or "-")
        if not f.is_file():
            return None                                   # a custom card that is gone: no card rather than a wrong one
        out["file"] = str(f)
    return out


def signature(cfg: dict | None, settings: dict | None = None):
    """What the end card changes in the video (None when there is none): a different card means the clip must be exported again."""
    if not cfg:
        return None
    if cfg["mode"] == "custom":
        return ["custom", (settings or {}).get("outro_rev")]
    return ["builtin", cfg["title"], cfg["name"], cfg["line"], cfg["seconds"]]


# ------------------------------------------------------------------------------------------------ the card the app draws
def background(w: int, h: int) -> np.ndarray:
    """The dark picture with the two warm glows of the website and the logo mark."""
    img = np.empty((h, w, 3), np.float32)
    img[:] = (10, 7, 7)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    big = float(max(w, h))
    for (cx, cy, color, strength, radius) in ((0.08, 0.04, (31, 106, 255), 0.3, 0.75), (0.98, 0.98, (10, 54, 184), 0.26, 0.70)):
        d2 = ((xx - cx * w) ** 2 + (yy - cy * h) ** 2) / (radius * big) ** 2
        g = np.exp(-d2 * 2.2)[..., None] * strength
        img += g * (np.array(color, np.float32) - img) * 0.9
    img = np.clip(img, 0, 255).astype(np.uint8)
    u = min(h, w * 1.78)
    size = int(u * 0.075)
    cx, cy = w // 2, int(h * 0.335)
    ss = 4                                                         # drawn four times bigger and shrunk: smooth edges
    tile = np.zeros((size * ss, size * ss, 4), np.uint8)
    cv2.rectangle(tile, (0, 0), (size * ss - 1, size * ss - 1), (*ORANGE_BGR, 255), -1)
    r = int(size * ss * 0.28)
    mask = np.zeros((size * ss, size * ss), np.uint8)
    cv2.rectangle(mask, (r, 0), (size * ss - r, size * ss), 255, -1)
    cv2.rectangle(mask, (0, r), (size * ss, size * ss - r), 255, -1)
    for (x, y) in ((r, r), (size * ss - r, r), (r, size * ss - r), (size * ss - r, size * ss - r)):
        cv2.circle(mask, (x, y), r, 255, -1)
    tile[..., 3] = mask
    tri = np.array([[size * ss * 0.38, size * ss * 0.27], [size * ss * 0.76, size * ss * 0.5], [size * ss * 0.38, size * ss * 0.73]], np.int32)
    cv2.fillConvexPoly(tile, tri, (255, 255, 255, 255))
    tile = cv2.resize(tile, (size, size), interpolation=cv2.INTER_AREA)
    x0, y0 = cx - size // 2, cy - size // 2
    a = tile[..., 3:4].astype(np.float32) / 255.0
    roi = img[y0:y0 + size, x0:x0 + size].astype(np.float32)
    img[y0:y0 + size, x0:x0 + size] = (roi * (1 - a) + tile[..., :3].astype(np.float32) * a).astype(np.uint8)
    return img


def _ts(sec: float) -> str:
    sec = max(0.0, sec)
    return f"{int(sec // 3600)}:{int(sec % 3600 // 60):02d}:{sec % 60:05.2f}"


def card_ass(w: int, h: int, seconds: float, title: str, name: str, line: str) -> str:
    """The words, arriving one after the other (rising from 90% size and from clear, the name with a small overshoot) and leaving together; a line grows under the name."""
    u = min(h, w * 1.78)
    cx = w // 2
    s_title, s_name, s_line = int(u * 0.036), int(u * 0.068), int(u * 0.03)
    y_title, y_name, y_bar, y_line = int(h * 0.435), int(h * 0.52), int(h * 0.595), int(h * 0.65)
    ms = int(seconds * 1000)
    out_at = max(900, ms - 450)
    margin = int(w * 0.08)

    def text(start, y, style, body, extra=""):
        return (f"Dialogue: 0,{_ts(0)},{_ts(seconds)},{style},,0,0,0,,{{\\an5\\pos({cx},{y})\\alpha&HFF&\\fscx90\\fscy90"
                f"\\t({start},{start + 450},0.5,\\alpha&H00&\\fscx100\\fscy100){extra}\\t({out_at},{ms},\\alpha&HFF&)}}{body}")
    bar_w = int(w * 0.22)
    lines = [
        text(150, y_title, "Title", title),
        text(450, y_name, "Name", name, f"\\t(450,700,\\fscx108\\fscy108)\\t(700,950,\\fscx100\\fscy100)"),
        (f"Dialogue: 1,{_ts(0)},{_ts(seconds)},Bar,,0,0,0,,{{\\an5\\pos({cx},{y_bar})\\fscx0\\1c&H1F6AFF&\\t(800,1300,0.4,\\fscx100)\\t({out_at},{ms},\\alpha&HFF&)\\p1}}"
         f"m 0 0 l {bar_w} 0 {bar_w} {max(4, int(u * 0.005))} 0 {max(4, int(u * 0.005))}{{\\p0}}"),
        text(1100, y_line, "Line", line),
    ]
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Title,Arial,{s_title},&H00F2F4F4,&H00F2F4F4,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,{margin},{margin},10,1\n"
            f"Style: Name,Arial,{s_name},&H001F6AFF,&H001F6AFF,&H00000000,&H00000000,-1,0,0,0,100,100,-1,0,1,0,0,5,{margin},{margin},10,1\n"
            f"Style: Line,Arial,{s_line},&H00AEA8A0,&H00AEA8A0,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,{margin},{margin},10,1\n"
            "Style: Bar,Arial,20,&H001F6AFF,&H001F6AFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    return head + "\n".join(lines) + "\n"


def _run(cmd: list[str], what: str) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"{what}: " + " ".join(r.stderr.strip().splitlines()[-2:])[:240])


def _audio_of(path) -> tuple[int, int]:
    """(sample rate, channels) of the clip's sound, so the card's sound is made the same way."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        rate, ch = r.stdout.strip().split(",")[:2]
        return int(rate), int(ch)
    except (ValueError, IndexError):
        return 48000, 2


def build_card(out: Path, work: Path, size: tuple[int, int], fps: float, cfg: dict, rate: int, channels: int) -> Path:
    w, h = size
    work.mkdir(parents=True, exist_ok=True)
    bg = work / "outro_bg.png"
    cv2.imwrite(str(bg), background(w, h))
    ass = work / "outro.ass"
    ass.write_text(card_ass(w, h, cfg["seconds"], cfg["title"], cfg["name"], cfg["line"]), encoding="utf-8")
    sec = cfg["seconds"]
    layout = "mono" if channels == 1 else "stereo"
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostdin", "-loop", "1", "-framerate", f"{fps:g}", "-i", str(bg), "-f", "lavfi", "-i", f"anullsrc=r={rate}:cl={layout}",
           "-vf", f"ass={ass.name},fade=t=in:st=0:d=0.15,format=yuv420p", "-t", f"{sec:.2f}", "-r", f"{fps:g}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", cwd=str(work))              # in the work folder: the subtitle file is found by its short name
    if r.returncode != 0:
        raise RuntimeError("the end card could not be made: " + " ".join(r.stderr.strip().splitlines()[-2:])[:240])
    return out


def fit_custom(src: str, out: Path, size: tuple[int, int], fps: float, rate: int, channels: int) -> Path:
    """Your own card, fitted to the clip: filling the picture (the middle is kept), at most CUSTOM_MAX seconds, with sound (silence when it has none)."""
    w, h = size
    layout = "mono" if channels == 1 else "stereo"
    has_sound = bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip())
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps:g},format=yuv420p"
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", src]
    if has_sound:
        cmd += ["-vf", vf, "-af", f"aresample={rate},aformat=channel_layouts={layout}", "-t", f"{CUSTOM_MAX:g}"]
    else:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={rate}:cl={layout}", "-vf", vf, "-map", "0:v:0", "-map", "1:a:0", "-t", f"{CUSTOM_MAX:g}", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out)]
    _run(cmd, "your end card could not be fitted")
    return out


def join(clip: Path, card: Path, out: Path, work: Path) -> None:
    """The clip and the card as one file: first without touching the clip (both were made the same way); if that gives something of the wrong length, by making both again."""
    want = probe(str(clip)).duration + probe(str(card)).duration
    lst = work / "outro_list.txt"
    lst.write_text(f"file '{clip.resolve().as_posix()}'\nfile '{card.resolve().as_posix()}'\n", encoding="utf-8")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)], capture_output=True, text=True, errors="replace")
    if r.returncode == 0 and out.is_file() and abs(probe(str(out)).duration - want) < 0.6:
        return
    out.unlink(missing_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(clip), "-i", str(card), "-filter_complex", "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)], "the end card could not be joined")


CACHE_KEEP = 8                                                   # cards kept ready (different sizes, sounds and wordings)


def cache_dir() -> Path:
    return Path(tempfile.gettempdir()) / "wantedclip-endcards"


def card_key(cfg: dict, size: tuple[int, int], fps: float, rate: int, channels: int) -> str:
    """What makes one card different from another: the card chosen in Settings and the picture and sound it has to match."""
    parts = [cfg["mode"], size[0], size[1], f"{fps:g}", rate, channels]
    if cfg["mode"] == "custom":
        f = Path(cfg["file"])
        parts += [str(f), f.stat().st_size, int(f.stat().st_mtime)]
    else:
        parts += [cfg["title"], cfg["name"], cfg["line"], cfg["seconds"]]
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:20]


def ready_card(cfg: dict, work: Path, size: tuple[int, int], fps: float, rate: int, channels: int) -> Path:
    """The card for these clips: made once, then reused for every clip that needs the same one (making it takes longer than joining it)."""
    try:
        cache = cache_dir()
        cache.mkdir(parents=True, exist_ok=True)
        kept = cache / f"{card_key(cfg, size, fps, rate, channels)}.mp4"
    except OSError:
        kept = None
    if kept is not None and kept.is_file() and kept.stat().st_size > 1000:
        return kept
    card = work / "card.mp4"
    if cfg["mode"] == "custom":
        fit_custom(cfg["file"], card, size, fps, rate, channels)
    else:
        build_card(card, work, size, fps, cfg, rate, channels)
    if kept is not None:
        try:
            tmp = kept.with_suffix(".part")
            shutil.copyfile(card, tmp)
            tmp.replace(kept)                                     # appears whole or not at all
            for old in sorted(cache.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)[CACHE_KEEP:]:
                old.unlink(missing_ok=True)
            return kept
        except OSError:
            pass
    return card


def attach(file, cfg: dict, work, log=print) -> bool:
    """Put the end card at the end of the finished clip `file` (replaced in place). True when it was added; the clip is left as it was when anything goes wrong."""
    clip, work = Path(file), Path(work) / "outro"
    if not cfg or cfg.get("mode") not in ("builtin", "custom") or not clip.is_file():
        return False
    try:
        info = probe(str(clip))
        if not info.has_audio:
            return False
        rate, channels = _audio_of(clip)
        work.mkdir(parents=True, exist_ok=True)
        card = ready_card(cfg, work, (info.width, info.height), info.fps, rate, channels)
        joined = work / "joined.mp4"
        join(clip, card, joined, work)
        joined.replace(clip)
        log("  end card added")
        return True
    except Exception as e:  # noqa: BLE001 - a clip without the card is better than no clip
        log(f"! The end card was left out of this clip: {e}")
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)


def preview_jpg(size: tuple[int, int], cfg: dict, work, at: float = 1.9) -> bytes:
    """One picture of the built-in card a moment after the words have arrived (for Settings)."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    card = work / "preview.mp4"
    build_card(card, work, size, 30.0, {**cfg, "seconds": max(cfg["seconds"], at + 0.6)}, 48000, 2)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(card), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("no preview")
    return r.stdout
