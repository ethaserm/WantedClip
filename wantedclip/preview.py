"""A single still frame of what a clip will look like: the real crop, captions and hook box."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .brand import apply_logo, prepare_logo, resolve_brand
from .captions import build_ass, clip_words
from .media import ffmpeg_has_filter
from .reframe import choose_targets, crop_size, facecam_box
from .winpath import write_image
from .render import _compose_facecam, _compose_fit, _compose_letterbox, _compose_squash, layout_look


def _grab_frame(src: str, ts: float, max_width: int = 1280) -> np.ndarray:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, ts):.3f}", "-i", str(src), "-frames:v", "1",
         "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    frame = cv2.imdecode(np.frombuffer(proc.stdout, np.uint8), cv2.IMREAD_COLOR) if proc.stdout else None
    if frame is None:
        raise RuntimeError("Couldn't read a picture from the video at that point.")
    h, w = frame.shape[:2]
    if w > max_width:
        frame = cv2.resize(frame, (max_width, int(round(h * max_width / w))), interpolation=cv2.INTER_AREA)
    return frame


def frame_for_layout(frame: np.ndarray, size: tuple[int, int], mode: str, detector, backdrop: str = "black") -> np.ndarray:
    """Crop/arrange one frame like the exporter does (follow the face, centre, or blurred 'fit')."""
    out_w, out_h = size
    fh, fw = frame.shape[:2]
    cw, ch = crop_size(fw, fh, out_w, out_h)
    if mode == "letterbox":
        return _compose_letterbox(frame, out_w, out_h, backdrop)
    if mode == "squash":
        return _compose_squash(frame, out_w, out_h)
    if mode in ("facecam", "facecam_up"):
        found = facecam_box([(0.0, detector.detect(frame))], fw, fh) if detector is not None and out_w <= 0.7 * out_h else None
        if found:
            return _compose_facecam(frame, out_w, out_h, found[0], mode == "facecam_up", backdrop)
        mode = "player"                                      # no facecam: the exporter follows the player, which sits near the middle
    if mode == "fit":
        return _compose_fit(frame, out_w, out_h)
    x0, y0 = (fw - cw) // 2, (fh - ch) // 2
    movable = fw - cw >= 4 or fh - ch >= 4
    if mode in ("auto", "face") and movable:
        if detector is None:
            return _compose_fit(frame, out_w, out_h)
        faces = detector.detect(frame)
        if not faces and mode == "auto":
            return _compose_fit(frame, out_w, out_h)
        if faces:
            axis = "x" if fw - cw >= fh - ch else "y"
            centre = choose_targets([(0.0, faces)], cw if axis == "x" else ch, axis)[0][1]
            if centre is not None:
                if axis == "x":
                    x0 = int(round(min(max(centre - cw / 2, 0), fw - cw)))
                else:
                    y0 = int(round(min(max(centre - ch / 2, 0), fh - ch)))
    return cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (out_w, out_h), interpolation=cv2.INTER_AREA)


def default_moment(words: list[dict], clip) -> float:
    """A moment early in the clip when both the hook box (first 3 s) and a caption are on screen."""
    inside = [w for w in words if w["e"] > clip.start and w["s"] < clip.end]
    first = (max(inside[0]["s"], clip.start) - clip.start) if inside else 0.0
    return max(0.2, min(first + 0.35, 2.6, (clip.end - clip.start) - 0.1))


def render_preview(src: str, clip, words: list[dict], *, t: float | None, size: tuple[int, int], mode: str,
                   caption_style: str, design: dict | None, hook_on: bool, font: str = "Arial",
                   detector=None, brand: dict | None = None, logo: str | None = None, backdrop: str = "black",
                   title_text: str = "") -> bytes:
    """JPEG bytes of the clip at `t` seconds into it, with captions and hook exactly as they will export."""
    if not ffmpeg_has_filter("ass"):
        raise RuntimeError("This copy of ffmpeg can't draw captions, so there's nothing to preview.")
    dur = clip.end - clip.start
    t = default_moment(words, clip) if t is None else max(0.0, min(float(t), dur - 0.05))
    frame = frame_for_layout(_grab_frame(src, clip.start + t), size, mode, detector, backdrop)
    b = resolve_brand(brand) if brand else None
    if b and b["logo"] and logo and Path(logo).is_file():
        prepared = prepare_logo(logo, size, b)
        if prepared is not None:
            frame = apply_logo(frame, prepared)
    design, title_all_clip = layout_look(mode, design)
    show_captions = caption_style != "none"
    ass = build_ass(clip_words(words, clip.start, clip.end) if show_captions else [], dur, size,
                    caption_style if show_captions else "pop", font, hook=(title_text.strip() or clip.hook) if hook_on else "",
                    hook_seconds=dur if (title_all_clip or title_text.strip()) else 3.0, design=design, brand=b if (b and b["bar"]) else None)
    with tempfile.TemporaryDirectory(prefix="foc_preview_") as tmp:
        folder = Path(tmp)
        if not write_image(folder / "frame.png", frame):
            raise RuntimeError("Couldn't prepare the preview picture.")
        (folder / "preview.ass").write_text(ass, encoding="utf-8")
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-t", "1", "-i", "frame.png",
             "-vf", f"setpts=PTS+{t:.3f}/TB,ass=preview.ass", "-frames:v", "1", "-q:v", "3", "out.jpg"],
            cwd=tmp, capture_output=True)
        out = folder / "out.jpg"
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError("Couldn't draw the preview: " + proc.stderr.decode("utf-8", "replace")[-200:])
        return out.read_bytes()
