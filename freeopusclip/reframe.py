"""Auto-reframe: keep the speaker in a 9:16 window with smooth, camera-operator-style panning."""
from __future__ import annotations

import subprocess
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .media import VideoInfo
from .winpath import ascii_path

YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
CACHE_DIR = Path.home() / ".cache" / "freeopusclip"


@dataclass
class Face:
    cx: float
    cy: float
    w: float
    h: float
    score: float = 1.0


# --------------------------------------------------------------------------- detection

def _ensure_yunet() -> Path:
    path = CACHE_DIR / "face_detection_yunet_2023mar.onnx"
    if path.exists() and path.stat().st_size > 100_000:
        return path
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    deadline = time.time() + 30                      # a stalled connection must not freeze the whole export
    with urllib.request.urlopen(YUNET_URL, timeout=10) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(16384):
            fh.write(chunk)
            if time.time() > deadline:
                raise RuntimeError("the download took too long")
    if tmp.stat().st_size < 100_000:  # an error page or a git-lfs pointer, not the model
        tmp.unlink()
        raise RuntimeError("downloaded face model looks wrong")
    tmp.replace(path)
    return path


class FaceDetector:
    """YuNet (accurate, ~230 KB download on first use) with OpenCV's built-in Haar as fallback."""

    def __init__(self, backend: str = "auto", log=print):
        import cv2

        self.cv2 = cv2
        self.kind = ""
        if backend in ("auto", "yunet"):
            try:
                self._yunet = cv2.FaceDetectorYN.create(ascii_path(_ensure_yunet()), "", (320, 320), 0.7, 0.3, 5000)
                self.kind = "yunet"
            except Exception as e:  # noqa: BLE001
                log(f"  (YuNet face model unavailable: {e}; using the built-in Haar detector instead)")
        if not self.kind:
            haar = cv2.CascadeClassifier(ascii_path(
                getattr(getattr(cv2, "data", None), "haarcascades", "") + "haarcascade_frontalface_default.xml"))
            if haar.empty():  # e.g. OpenCV 5 wheels don't ship the cascade files
                raise RuntimeError("no face detector available (YuNet download failed and the Haar "
                                   "cascade files are missing)")
            self._haar, self.kind = haar, "haar"

    def detect(self, bgr: np.ndarray) -> list[Face]:
        h, w = bgr.shape[:2]
        faces: list[Face] = []
        if self.kind == "yunet":
            self._yunet.setInputSize((w, h))
            _, rows = self._yunet.detect(bgr)
            for r in rows if rows is not None else []:
                x, y, fw, fh = (float(v) for v in r[:4])
                faces.append(Face(x + fw / 2, y + fh / 2, fw, fh, float(r[-1])))
        else:
            gray = self.cv2.cvtColor(bgr, self.cv2.COLOR_BGR2GRAY)
            min_size = max(24, w // 20)
            for (x, y, fw, fh) in self._haar.detectMultiScale(gray, 1.1, 5, minSize=(min_size, min_size)):
                faces.append(Face(x + fw / 2, y + fh / 2, float(fw), float(fh)))
        return faces


def sample_faces(src: str, info: VideoInfo, start: float, dur: float, detector: FaceDetector,
                 sample_fps: float = 4.0, width: int = 640):
    """Detect faces ~4x/second. Returns [(t_seconds, [Face in source pixels]), ...]."""
    sw = min(width, info.width) // 2 * 2
    sh = max(2, int(round(info.height * sw / info.width / 2)) * 2)
    scale = info.width / sw
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src, "-an",
           "-vf", f"fps={sample_fps},scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    nbytes, out, i = sw * sh * 3, [], 0
    try:
        while True:
            buf = proc.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(sh, sw, 3)
            faces = [Face(f.cx * scale, f.cy * scale, f.w * scale, f.h * scale, f.score)
                     for f in detector.detect(frame)]
            out.append((i / sample_fps, faces))
            i += 1
    finally:
        proc.stdout.close()
        proc.wait()
    return out


# --------------------------------------------------------------------------- planning

def crop_size(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[int, int]:
    """Largest window with the output's aspect ratio that fits inside the source (even numbers)."""
    target = out_w / out_h
    if src_w / src_h >= target:
        ch, cw = src_h, int(round(src_h * target))
    else:
        cw, ch = src_w, int(round(src_w / target))
    return max(2, cw - cw % 2), max(2, ch - ch % 2)


def choose_targets(samples, crop_w: float, axis: str = "x"):
    """Pick the subject per sample: the biggest face, sticky to the previous choice, and frame
    nearby faces together when they fit in the window. Returns [(t, centre or None)]."""
    targets, prev = [], None
    for t, faces in samples:
        if not faces:
            targets.append((t, None))
            continue
        key = (lambda f: f.cx) if axis == "x" else (lambda f: f.cy)
        size = (lambda f: f.h)
        span = max(max(f.cx for f in faces), 1.0)

        def rank(f):
            sticky = 1.0 if prev is None else 0.5 + 0.5 * np.exp(-abs(key(f) - prev) / (0.3 * span))
            return size(f) * sticky

        main = max(faces, key=rank)
        group = [main]
        for f in faces:
            if f is main:
                continue
            lo = min(key(g) - (g.w if axis == "x" else g.h) / 2 for g in group + [f])
            hi = max(key(g) + (g.w if axis == "x" else g.h) / 2 for g in group + [f])
            if hi - lo <= 0.85 * crop_w:
                group.append(f)
        lo = min(key(g) - (g.w if axis == "x" else g.h) / 2 for g in group)
        hi = max(key(g) + (g.w if axis == "x" else g.h) / 2 for g in group)
        prev = (lo + hi) / 2
        targets.append((t, prev))
    return targets


def smooth_path(targets, n_frames: int, fps: float, crop_len: float, lo: float, hi: float,
                start_centre: float | None = None) -> np.ndarray:
    """Turn sparse targets into a per-frame crop-centre path.

    Holds still while the subject stays near the middle (dead zone), eases toward them when
    they drift, and cuts instantly when they jump far (a different speaker / camera angle)."""
    known = [(t, c) for t, c in targets if c is not None]
    if not known:
        return np.full(n_frames, start_centre if start_centre is not None else (lo + hi) / 2)
    times = np.array([t for t, _ in known])
    vals = np.array([c for _, c in known])
    frame_t = np.arange(n_frames) / fps
    want = np.interp(frame_t, times, vals)

    pos = float(want[0])
    path = np.empty(n_frames)
    moving = False
    enter, leave, snap = 0.18 * crop_len, 0.03 * crop_len, 0.6 * crop_len
    max_step = 0.035 * crop_len
    for i in range(n_frames):
        d = float(want[i]) - pos
        if abs(d) > snap:
            # a cut: land on where the subject ends up (look ~0.3 s ahead), not mid-ramp
            pos, moving = float(want[min(n_frames - 1, i + int(0.3 * fps))]), False
        else:
            if abs(d) > enter:
                moving = True
            elif abs(d) < leave:
                moving = False
            if moving:
                pos += max(-max_step, min(max_step, d * 0.12))
        path[i] = pos
    return np.clip(path, lo, hi)


@dataclass
class CropPlan:
    mode: str            # "face" | "center" | "fit" | "letterbox"
    cw: int
    ch: int
    x0: np.ndarray       # per-frame top-left of the crop window (source pixels)
    y0: np.ndarray
    face_coverage: float = 0.0


def plan_reframe(src: str, info: VideoInfo, start: float, dur: float, fps: int, out_size: tuple[int, int],
                 mode: str, detector: FaceDetector | None, log=print) -> CropPlan:
    out_w, out_h = out_size
    n = max(1, int(round(dur * fps)))
    cw, ch = crop_size(info.width, info.height, out_w, out_h)
    cx0, cy0 = (info.width - cw) // 2, (info.height - ch) // 2
    static = CropPlan("center", cw, ch, np.full(n, cx0), np.full(n, cy0))

    if mode in ("fit", "letterbox"):
        return CropPlan(mode, cw, ch, static.x0, static.y0)
    if mode == "center" or (info.width - cw < 4 and info.height - ch < 4):
        return static
    if detector is None:  # asked for face tracking but no detector could be loaded
        return CropPlan("fit", cw, ch, static.x0, static.y0)

    samples = sample_faces(src, info, start, dur, detector)
    coverage = sum(1 for _, f in samples if f) / max(1, len(samples))
    if mode == "auto" and coverage < 0.3:
        log(f"    no clear speaker face ({coverage:.0%} of frames) -> blurred 'fit' layout")
        return CropPlan("fit", cw, ch, static.x0, static.y0, coverage)

    axis = "x" if info.width - cw >= info.height - ch else "y"
    crop_len = cw if axis == "x" else ch
    targets = choose_targets(samples, crop_len, axis)
    if axis == "x":
        path = smooth_path(targets, n, fps, cw, cw / 2, info.width - cw / 2, info.width / 2)
        x0 = np.round(path - cw / 2).astype(int)
        y0 = np.full(n, cy0)
    else:
        path = smooth_path(targets, n, fps, ch, ch / 2, info.height - ch / 2, info.height / 2)
        y0 = np.round(path - ch / 2).astype(int)
        x0 = np.full(n, cx0)
    return CropPlan("face", cw, ch, x0, y0, coverage)
