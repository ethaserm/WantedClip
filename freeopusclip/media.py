"""ffmpeg / ffprobe helpers."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class VideoInfo:
    path: str
    width: int  # display size (rotation already applied)
    height: int
    fps: float
    duration: float
    has_audio: bool


def _has_tools(folder: Path) -> bool:
    exe = ".exe" if os.name == "nt" else ""
    return (folder / f"ffmpeg{exe}").is_file() and (folder / f"ffprobe{exe}").is_file()


def find_local_ffmpeg(roots=None) -> Path | None:
    """Find an ffmpeg that was just unzipped somewhere obvious, so no PATH editing is needed.

    Looks for folders like `ffmpeg-9.0-essentials_build/bin` next to the app, in the user's
    home, Downloads, Desktop or Documents, and (on Windows) directly under C:\\.
    """
    if roots is None:
        home = Path.home()
        roots = [Path(__file__).resolve().parent.parent, home, home / "Downloads", home / "Desktop",
                 home / "Documents"]
        if os.name == "nt":
            roots += [Path("C:/"), Path("C:/Program Files")]
    found = []
    for root in roots:
        try:
            for pattern in ("ffmpeg*/bin", "ffmpeg*/*/bin", "ffmpeg*"):
                for folder in root.glob(pattern):
                    if folder.is_dir() and _has_tools(folder):
                        found.append(folder)
        except OSError:
            continue
    return max(found, key=lambda f: f.stat().st_mtime) if found else None


def use_local_ffmpeg_if_needed() -> Path | None:
    """If ffmpeg isn't installed system-wide, use an unzipped copy if we can find one."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return None
    folder = find_local_ffmpeg()
    if folder:
        os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
    return folder


LOCAL_FFMPEG = use_local_ffmpeg_if_needed()


def require_ffmpeg() -> None:
    missing = [t for t in ("ffmpeg", "ffprobe") if shutil.which(t) is None]
    if missing:
        raise SystemExit(
            f"Missing: {', '.join(missing)}. Install ffmpeg first.\n"
            "  Windows:  download https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip and unzip it\n"
            "            into your Downloads folder (it is found automatically), or: winget install Gyan.FFmpeg\n"
            "  macOS:    brew install ffmpeg\n"
            "  Linux:    sudo apt install ffmpeg"
        )


def ffmpeg_has_filter(name: str) -> bool:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True
    ).stdout
    return any(line.split()[1:2] == [name] for line in out.splitlines())


def grab_frame(src, t: float, width: int | None = None) -> bytes | None:
    """One frame of `src` at time `t` as JPEG bytes (full size unless width is given), or None."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src), "-frames:v", "1"]
    if width:
        cmd += ["-vf", f"scale={width}:-2"]
    out = subprocess.run(cmd + ["-q:v", "2", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True).stdout
    return out or None


def make_thumb(src: str, t: float, dest, width: int = 540) -> bool:
    """Save one frame of `src` at time `t` as a JPEG. Returns True on success."""
    from pathlib import Path

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src),
         "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(dest)],
        capture_output=True,
    )
    return dest.exists() and dest.stat().st_size > 0


def _fraction(text: str) -> float:
    try:
        if "/" in text:
            a, b = text.split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(text)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_audio(path) -> float | None:
    """Length in seconds of a sound file, or None if ffmpeg can't find any audio in it."""
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
        if not any(s.get("codec_type") == "audio" for s in data.get("streams", [])):
            return None
        return float(data["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        return None


MISSING_TOOL = ("ffprobe was not found. It comes with ffmpeg: install ffmpeg again so that BOTH ffmpeg and ffprobe are there "
                "(Windows: open a terminal and run  winget install Gyan.FFmpeg ), then close and restart FreeOpusClip.")


def probe(path: str) -> VideoInfo:
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_streams", "-show_format", str(path)],
            capture_output=True, text=True,
        )
    except FileNotFoundError as e:
        raise RuntimeError(MISSING_TOOL) from e
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe could not read {path}:\n{proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    video = next(
        (s for s in streams
         if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if video is None:
        raise RuntimeError(f"{path} has no video stream")

    width, height = int(video["width"]), int(video["height"])
    rotation = 0
    for side in video.get("side_data_list") or []:
        if "rotation" in side:
            rotation = int(side["rotation"])
    if not rotation:
        rotation = int((video.get("tags") or {}).get("rotate", 0) or 0)
    if abs(rotation) % 180 == 90:  # ffmpeg auto-rotates when decoding
        width, height = height, width

    fps = _fraction(video.get("avg_frame_rate") or "") or _fraction(video.get("r_frame_rate") or "")
    if not 1 <= fps <= 240:
        fps = 30.0
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return VideoInfo(str(path), width, height, fps, duration, has_audio)
