"""Auto-reframe: keep the speaker in a 9:16 window with smooth, camera-operator-style panning."""
from __future__ import annotations

import subprocess
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .media import VideoInfo
from .net import relaxed_context
from .winpath import ascii_path

YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
CACHE_DIR = Path.home() / ".cache" / "wantedclip"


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
    with urllib.request.urlopen(YUNET_URL, timeout=10, context=relaxed_context()) as resp, open(tmp, "wb") as fh:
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
            if not hasattr(cv2, "CascadeClassifier"):           # some OpenCV builds have no face-finding parts at all
                raise RuntimeError("no face detector available (YuNet is not available and this OpenCV has no Haar cascade support)")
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
           "-vf", f"fps={sample_fps},setpts=PTS-STARTPTS,scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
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


PLAYER_LEAN = 0.8          # "follow the player": how strongly the crop stays near the middle of the screen (the character of a third-person game sits there)


def sample_motion_focus(src: str, info: VideoInfo, start: float, dur: float, axis: str = "x",
                        sample_fps: float = 4.0, width: int = 96, lean: float = 0.35):
    """Where the action is, ~4x/second: the centre of whatever moves, in source pixels along `axis`.

    For gameplay and trailers (no talking face). The middle of the screen is favoured a little because the player's
    car or character usually sits there, and a hard cut or a still picture gives None (the crop then just stays put).
    Returns [(t_seconds, centre or None), ...]."""
    sw = min(width, info.width) // 2 * 2
    sh = max(2, int(round(info.height * sw / info.width / 2)) * 2)
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src, "-an",
           "-vf", f"fps={sample_fps},setpts=PTS-STARTPTS,scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"]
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
        c = (1.0 - lean) * centroid + lean * mid            # lean toward the middle of the screen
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
    mode: str            # "face" | "center" | "fit" | "letterbox" | "squash" | "facecam" | "facecam_up"
    cw: int
    ch: int
    x0: np.ndarray       # per-frame top-left of the crop window (source pixels)
    y0: np.ndarray
    face_coverage: float = 0.0
    box: tuple | None = None   # the streamer's facecam in source pixels (x0, y0, x1, y1), for the facecam layouts


def _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis, lean: float = 0.35) -> CropPlan:
    targets = sample_motion_focus(src, info, start, dur, axis, lean=lean)
    coverage = sum(1 for _, c in targets if c is not None) / max(1, len(targets))
    if axis == "x":
        path = smooth_path(targets, n, fps, cw, cw / 2, info.width - cw / 2, info.width / 2)
        x0, y0 = np.round(path - cw / 2).astype(int), np.full(n, cy0)
    else:
        path = smooth_path(targets, n, fps, ch, ch / 2, info.height - ch / 2, info.height / 2)
        y0, x0 = np.round(path - ch / 2).astype(int), np.full(n, cx0)
    return CropPlan("action", cw, ch, x0, y0, coverage)


FACECAM_ASPECT = 0.75      # the face panel is this tall for its width (4:3)
FACECAM_SPREAD = 3.3       # the facecam box is this many face-widths wide (it was 2.6, which showed little more than the face: a lot of zoom once it fills the panel)


def facecam_box(samples, src_w: int, src_h: int, aspect: float = FACECAM_ASPECT):
    """Where the streamer's facecam sits in a gameplay video: ((x0, y0, x1, y1) in source pixels, share of the samples that showed it),
    or None. A facecam is a SMALL face that stays put in the left or right third of the picture; a big face or a face in the
    middle is a talking-head video, not gameplay with a facecam."""
    faces = [f for _, fs in samples for f in fs if f.w <= 0.30 * src_w and (f.cx < 0.35 * src_w or f.cx > 0.65 * src_w)]
    if not faces:
        return None
    mx, my, mw = (float(np.median([getattr(f, a) for f in faces])) for a in ("cx", "cy", "w"))
    same = [f for f in faces if abs(f.cx - mx) < max(mw, 20) and abs(f.cy - my) < max(mw, 20)]       # the faces that stay in one place
    seen = sum(1 for _, fs in samples if any(abs(f.cx - mx) < max(mw, 20) and abs(f.cy - my) < max(mw, 20) for f in fs))
    coverage = seen / max(1, len(samples))
    if not same or coverage < 0.3:
        return None
    cx, cy, fw = (float(np.median([getattr(f, a) for f in same])) for a in ("cx", "cy", "w"))
    bw = min(0.5 * src_w, max(0.12 * src_w, FACECAM_SPREAD * fw))
    bh = bw * aspect
    x0, y0 = cx - bw / 2, cy - bh / 2
    x0, y0 = max(0.0, min(src_w - bw, x0)), max(0.0, min(src_h - bh, y0))      # keep it inside the picture: slide it, do not shrink it
    if x0 < 0.05 * src_w:                                                      # a facecam is usually pushed against the edge of the screen:
        x0 = 0.0                                                               # slide the box onto the edge (the shape stays 4:3)
    elif x0 + bw > 0.95 * src_w:
        x0 = src_w - bw
    if y0 < 0.05 * src_h:
        y0 = 0.0
    elif y0 + bh > 0.95 * src_h:
        y0 = src_h - bh
    x1, y1 = x0 + bw, y0 + bh
    return (int(x0) // 2 * 2, int(y0) // 2 * 2, int(x1) // 2 * 2, int(y1) // 2 * 2), coverage


def refine_facecam_box(frame: np.ndarray, box: tuple) -> tuple:
    """Snap each side of the estimated box to the facecam's real edge, when the picture shows one: an overlay has a hard straight
    border, so a column (or row) of strong edges close to where the side was guessed is that border. Sides against the screen edge
    are left alone, and if no clear edge is there the guess stays. Keeps the box between 2:3 and 6:5 so a stray line cannot ruin it."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx, gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)), np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    cols = gx[y0:y1, :].mean(axis=0)                      # how strong the vertical edges are, column by column, beside the face
    rows = gy[:, x0:x1].mean(axis=1)                      # and the horizontal ones, row by row

    def edge(profile, lo, hi, guess):
        lo, hi = int(max(2, lo)), int(min(len(profile) - 2, hi))
        if hi - lo < 4:
            return guess
        seg = profile[lo:hi]
        i = int(seg.argmax())
        typical = float(np.median(profile[max(0, lo - 40):min(len(profile), hi + 40)])) + 1.0
        return lo + i if seg[i] > 4.0 * typical else guess

    nx0 = x0 if x0 <= 4 else edge(cols, x0 - 0.15 * bw, x0 + 0.45 * bw, x0)
    nx1 = x1 if x1 >= w - 4 else edge(cols, x1 - 0.45 * bw, x1 + 0.15 * bw, x1)
    ny0 = y0 if y0 <= 4 else edge(rows, y0 - 0.15 * bh, y0 + 0.45 * bh, y0)
    ny1 = y1 if y1 >= h - 4 else edge(rows, y1 - 0.45 * bh, y1 + 0.15 * bh, y1)
    nw, nh = nx1 - nx0, ny1 - ny0
    if nw < 0.6 * bw or nh < 0.6 * bh or not 0.66 < nh / max(1, nw) < 1.2:
        return box
    return (int(nx0) // 2 * 2, int(ny0) // 2 * 2, int(nx1) // 2 * 2, int(ny1) // 2 * 2)


def plan_reframe(src: str, info: VideoInfo, start: float, dur: float, fps: int, out_size: tuple[int, int],
                 mode: str, detector: FaceDetector | None, log=print, layout: dict | None = None) -> CropPlan:
    out_w, out_h = out_size
    n = max(1, int(round(dur * fps)))
    cw, ch = crop_size(info.width, info.height, out_w, out_h)
    cx0, cy0 = (info.width - cw) // 2, (info.height - ch) // 2
    static = CropPlan("center", cw, ch, np.full(n, cx0), np.full(n, cy0))

    if mode in ("fit", "letterbox", "squash"):
        return CropPlan(mode, cw, ch, static.x0, static.y0)
    if mode in ("facecam", "facecam_up"):
        if out_w > 0.7 * out_h:
            log("    facecam layout needs a tall frame -> whole-screen layout")
            return CropPlan("letterbox", cw, ch, static.x0, static.y0)
        from .layout import face_box_px
        drawn = face_box_px(layout, info.width, info.height)
        if drawn:                                                 # the facecam box was drawn by hand in the Editor: no looking for it
            log(f"    facecam box set by hand: {drawn}")
            return CropPlan(mode, cw, ch, static.x0, static.y0, 1.0, drawn)
        found = facecam_box(sample_faces(src, info, start, dur, detector), info.width, info.height) if detector is not None else None
        if not found:
            log("    no facecam found (a small face that stays in one place) -> following the player instead")
            if info.width - cw < 4 and info.height - ch < 4:
                return static
            axis = "x" if info.width - cw >= info.height - ch else "y"
            return _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis, lean=PLAYER_LEAN)
        box = found[0]
        try:                                                    # look at one frame to snap the box to the overlay's real border
            from .media import grab_frame
            jpg = grab_frame(src, start + dur / 2)
            if jpg:
                box = refine_facecam_box(cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR), box)
        except Exception:  # noqa: BLE001 - the guess is good enough
            pass
        log(f"    facecam found at {box} ({found[1]:.0%} of frames)")
        return CropPlan(mode, cw, ch, static.x0, static.y0, found[1], box)
    if mode == "center" or (info.width - cw < 4 and info.height - ch < 4):
        return static
    axis = "x" if info.width - cw >= info.height - ch else "y"
    if mode in ("action", "player"):
        return _action_plan(src, info, start, dur, fps, n, cw, ch, cx0, cy0, axis, lean=PLAYER_LEAN if mode == "player" else 0.35)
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
