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


def sample_motion_focus(src: str, info: VideoInfo, start: float, dur: float, axis: str = "x",
                        sample_fps: float = 4.0, width: int = 96):
    """Where the action is, ~4x/second: the centre of whatever moves, in source pixels along `axis`.

    For gameplay and trailers (no talking face). The middle of the screen is favoured a little because the player's
    car or character usually sits there, and a hard cut or a still picture gives None (the crop then just stays put).
    Returns [(t_seconds, centre or None), ...]."""
    sw = min(width, info.width) // 2 * 2
    sh = max(2, int(round(info.height * sw / info.width / 2)) * 2)
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src, "-an",
           "-vf", f"fps={sample_fps},scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    nbytes, frames = sw * sh, []
    try:
        while True:
            buf = proc.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            frames.append(np.frombuffer(buf, np.uint8).reshape(sh, sw).astype(np.float32))
    finally:
        proc.stdout.close()
        proc.wait()
    n_axis, full = (sw, info.width) if axis == "x" else (sh, info.height)
    mid = (n_axis - 1) / 2
    coords = np.arange(n_axis, dtype=np.float32)
    diffs = [np.abs(frames[i] - frames[i - 1]) for i in range(1, len(frames))]
    means = np.array([float(d.mean()) for d in diffs]) if diffs else np.zeros(0)
    cut_bar = max(20.0, 4 * float(np.median(means))) if means.size else 0.0
    out = [(0.0, None)]
    for i, d in enumerate(diffs, 1):
        m = float(means[i - 1])
        if m < 1.2 or m > cut_bar:                          # nothing moving, or a cut (not real movement)
            out.append((i / sample_fps, None))
            continue
        d = np.where(d > 6.0, d, 0.0)                       # ignore noise and compression flicker
        w = (d ** 2).sum(axis=0 if axis == "x" else 1)
        if float(w.sum()) <= 0:
            out.append((i / sample_fps, None))
            continue
        centroid = float((w * coords).sum() / w.sum())
        c = 0.65 * centroid + 0.35 * mid                    # lean toward the middle of the screen
        out.append((i / sample_fps, (c + 0.5) / n_axis * full))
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
    mode: str            # "face" | "center" | "fit" | "letterbox" | "squash"
    cw: int
    ch: int
    x0: np.ndarray       # per-frame top-left of the crop window (source pixels)
    y0: np.ndarray
    face_coverage: float = 0.0


def _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis) -> CropPlan:
    targets = sample_motion_focus(src, info, start, dur, axis)
    coverage = sum(1 for _, c in targets if c is not None) / max(1, len(targets))
    if axis == "x":
        path = smooth_path(targets, n, fps, cw, cw / 2, info.width - cw / 2, info.width / 2)
        x0, y0 = np.round(path - cw / 2).astype(int), np.full(n, cy0)
    else:
        path = smooth_path(targets, n, fps, ch, ch / 2, info.height - ch / 2, info.height / 2)
        y0, x0 = np.round(path - ch / 2).astype(int), np.full(n, cx0)
    return CropPlan("action", cw, ch, x0, y0, coverage)


def plan_reframe(src: str, info: VideoInfo, start: float, dur: float, fps: int, out_size: tuple[int, int],
                 mode: str, detector: FaceDetector | None, log=print) -> CropPlan:
    out_w, out_h = out_size
    n = max(1, int(round(dur * fps)))
    cw, ch = crop_size(info.width, info.height, out_w, out_h)
    cx0, cy0 = (info.width - cw) // 2, (info.height - ch) // 2
    static = CropPlan("center", cw, ch, np.full(n, cx0), np.full(n, cy0))

    if mode in ("fit", "letterbox", "squash"):
        return CropPlan(mode, cw, ch, static.x0, static.y0)
    if mode == "center" or (info.width - cw < 4 and info.height - ch < 4):
        return static
    axis = "x" if info.width - cw >= info.height - ch else "y"
    if mode == "action":
        return _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis)
    if detector is None:  # asked for face tracking but no detector could be loaded
        return CropPlan("fit", cw, ch, static.x0, static.y0)

    axis = "x" if info.width - cw >= info.height - ch else "y"
    crop_len = cw if axis == "x" else ch
    samples = sample_faces(src, info, start, dur, detector)
    coverage = sum(1 for _, f in samples if f) / max(1, len(samples))
    if mode == "auto" and coverage < 0.3:
        log(f"    no clear speaker face ({coverage:.0%} of frames) -> blurred 'fit' layout")
        return CropPlan("fit", cw, ch, static.x0, static.y0, coverage)

    if mode == "face" and coverage < 0.3:
        log(f"    no clear speaker face ({coverage:.0%} of frames) -> following the action instead")
        return _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis)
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
