"""Making videos with the computer's own video chip (NVIDIA, Intel or AMD) instead of the processor, when it has one that works: several times faster.

The processor is what turns a clip into a video file, and it is busy with everything else too. Most laptops and PCs have a chip made for exactly this. It is
tried once with a one-second test video (the encoder has to start and finish); the first one that works is used. If the chip is missing, the test fails, the
switch in Settings is off, or a real export fails with it, the processor (libx264) does the job as before, and nothing is lost.
A chip makes a somewhat bigger file for the same looks, so a bitrate that matches the picture size is asked for instead of a quality number."""
from __future__ import annotations

import os
import subprocess
import threading

ENCODERS = (("h264_nvenc", "NVIDIA"), ("h264_qsv", "Intel"), ("h264_amf", "AMD"))
_lock = threading.Lock()
_state: dict = {"mode": os.environ.get("WANTEDCLIP_HWENC", "auto"), "checked": False, "found": None, "failed": ""}


class HardwareEncodeFailed(RuntimeError):
    """An export with the video chip did not finish: it is done again with the processor."""


def set_mode(mode) -> None:
    """"auto" (use the chip when there is one that works) or "off". Switching it on again also forgets an earlier failure."""
    with _lock:
        _state["mode"] = "off" if mode in ("off", False, "0") else "auto"
        if _state["mode"] == "auto":
            _state["failed"] = ""


def _works(encoder: str, ffmpeg: str = "ffmpeg") -> bool:
    cmd = [ffmpeg, "-y", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=1", "-c:v", encoder, "-b:v", "4M", "-pix_fmt", "yuv420p", "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=40).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def detect(ffmpeg: str = "ffmpeg") -> tuple[str, str] | None:
    """(encoder, who made the chip) of the first video chip that works, or None. Looked for once."""
    with _lock:
        if _state["checked"]:
            return _state["found"]
    found = next(((enc, who) for enc, who in ENCODERS if _works(enc, ffmpeg)), None)
    with _lock:
        _state.update(checked=True, found=found)
    return found


def active() -> tuple[str, str] | None:
    """The chip that will be used now, or None (the processor does it)."""
    with _lock:
        if _state["mode"] == "off" or _state["failed"]:
            return None
    return detect()


def mark_failed(reason: str = "") -> None:
    """A real export with the chip failed: the processor is used from now on (until the app is started again or the switch is turned off and on)."""
    with _lock:
        _state["failed"] = (reason or "failed")[-300:]


def clear_failed() -> None:
    """The retry on the processor failed too, so it was not the chip's fault: the chip may be used again."""
    with _lock:
        _state["failed"] = ""


def status() -> dict:
    """For Settings: what is switched on, what was found, and whether it has been looked for yet (looking takes a second or two, it is done once)."""
    with _lock:
        s = dict(_state)
    return {"mode": s["mode"], "checked": s["checked"], "using": (s["found"] or ("", ""))[1] if s["mode"] != "off" and not s["failed"] else "", "failed": s["failed"]}


def bitrate_k(size: tuple[int, int]) -> int:
    """A bitrate for the picture size that looks like quality 20 of the processor's encoder on a busy game picture (about 9 Mbit/s at 1080 x 1920)."""
    return max(3000, min(16000, int(9000 * (size[0] * size[1]) / (1080 * 1920))))


def video_args(size: tuple[int, int], preset: str = "veryfast", crf: int = 20) -> tuple[list[str], bool]:
    """(the encoder settings for an ffmpeg command, whether the chip is used). The processor's settings are the ones that were always used."""
    chip = active()
    if chip is None:
        return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"], False
    k = bitrate_k(size)
    return ["-c:v", chip[0], "-b:v", f"{k}k", "-maxrate", f"{int(k * 1.5)}k", "-bufsize", f"{k * 2}k", "-pix_fmt", "yuv420p"], True
