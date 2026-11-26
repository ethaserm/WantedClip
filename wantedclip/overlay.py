"""An animated watermark for a campaign: a short video or gif that plays on top of the clip, over and over, from the first frame to the last.

Campaigns that ask for "our moving logo on the whole video" hand out a clip with a green background. The app cuts the green out, scales the
rest to the size the campaign says and lays it over every frame. The file is never turned into a long list of pictures: one ffmpeg keeps
playing it in a loop and the renderer takes one frame from it for every frame of the clip, so even a long loop costs almost no memory.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .brand import PreparedLogo, prepare_logo

VIDEO_TYPES = (".mp4", ".mov", ".webm", ".m4v", ".mkv", ".gif")
MAX_BYTES = 150 * 1024 * 1024                       # a watermark loop is small; this is only a guard
GREEN_KEY = "chromakey=0x00FF00:0.28:0.08,despill=type=green:mix=0.5:expand=0.0"
KEYS = {"": "", "green": GREEN_KEY}


def key_filter(key: str) -> str:
    return KEYS.get(key if isinstance(key, str) else "", "")


def _frame_png(video: Path, out: Path, at: float, vf: str = "") -> bool:
    """One frame of the video as a png (rgba). False if ffmpeg could not make it."""
    vf = (vf + "," if vf else "") + "format=rgba"
    for ss in (at, 0.0):
        out.unlink(missing_ok=True)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ss:.2f}", "-i", str(video), "-an", "-frames:v", "1", "-vf", vf, str(out)],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return True
    return False


def looks_green(video: Path) -> bool:
    """True when the edge of the picture is a flat green screen (so it needs cutting out). Anything with see-through parts is left alone."""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "first.png"
        if not _frame_png(video, png, 0.2):
            return False
        img = cv2.imread(str(png), cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim < 3 or img.shape[2] < 3:
        return False
    if img.shape[2] == 4 and float(img[:, :, 3].mean()) < 250:        # already has see-through parts
        return False
    h, w = img.shape[:2]
    m = max(2, min(h, w) // 12)
    edge = np.concatenate([img[:m, :, :3].reshape(-1, 3), img[-m:, :, :3].reshape(-1, 3), img[:, :m, :3].reshape(-1, 3), img[:, -m:, :3].reshape(-1, 3)])
    b, g, r = (float(np.median(edge[:, i])) for i in range(3))
    return g > 120 and g > r * 1.8 and g > b * 1.8


def make_poster(video: Path, out_png: Path, key: str) -> tuple[int, int]:
    """The still picture the previews use for this watermark (the green already cut out): (width, height). Raises ValueError if the file can't be read."""
    ok = _frame_png(video, out_png, 0.4, key_filter(key))
    img = cv2.imread(str(out_png), cv2.IMREAD_UNCHANGED) if ok else None
    if img is None or min(img.shape[:2]) < 8:
        out_png.unlink(missing_ok=True)
        raise ValueError("That doesn't look like a video or gif the app can read.")
    if max(img.shape[:2]) > 1400:                                             # a poster is only for looking at
        f = 1400 / max(img.shape[:2])
        img = cv2.resize(img, (max(8, int(img.shape[1] * f)), max(8, int(img.shape[0] * f))), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(out_png), img)
    return int(img.shape[1]), int(img.shape[0])


class AnimatedLogo:
    """Plays the watermark in step with the clip: next() gives what to lay over the next frame. close() when the clip is done."""

    def __init__(self, video, key: str, poster, out_size: tuple[int, int], brand: dict, fps: int):
        self.still: PreparedLogo | None = prepare_logo(poster, out_size, brand)      # where it goes and how big it is (the same rules as a picture)
        self.proc = None
        self.opacity = max(0.0, min(1.0, float((brand or {}).get("logo_opacity", 100)) / 100.0))
        if self.still is None:
            return
        self.h, self.w = self.still.inv_alpha.shape[:2]
        vf = ",".join(p for p in (f"fps={int(fps)}", f"scale={self.w}:{self.h}:flags=lanczos", key_filter(key), "format=rgba") if p)
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(video), "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.w * self.h * 4)
        self.last = self.still                              # shown if the player ever falls behind

    def next(self) -> PreparedLogo | None:
        if self.proc is None or self.still is None:
            return None
        need = self.w * self.h * 4
        buf = self.proc.stdout.read(need)
        if len(buf) == need:
            px = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 4).astype(np.float32)
            alpha = (px[:, :, 3:4] / 255.0) * self.opacity
            self.last = PreparedLogo(self.still.x, self.still.y, 1.0 - alpha, px[:, :, 2::-1] * alpha)       # rgba -> bgr, and already multiplied by its strength
        return self.last

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.stdout.close()
                self.proc.terminate()
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001 - nothing else to clean up
                pass
            self.proc = None
