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


def frame_for_layout(frame: np.ndarray, size: tuple[int, int], mode: str, detector, backdrop: str = "black",
                     layout: dict | None = None) -> np.ndarray:
    """Crop/arrange one frame like the exporter does (follow the face, centre, or blurred 'fit'). `layout` is the Editor's numbers (layout.py)."""
    from . import layout as lay
    out_w, out_h = size
    fh, fw = frame.shape[:2]
    cw, ch = crop_size(fw, fh, out_w, out_h)
    if mode == "letterbox":
        return _compose_letterbox(frame, out_w, out_h, backdrop, layout)
    if mode == "squash":
        return _compose_squash(frame, out_w, out_h)
    if mode in ("facecam", "facecam_up"):
        drawn = lay.face_box_px(layout, fw, fh) if out_w <= 0.7 * out_h else None
        found = ((drawn, 1.0) if drawn else None) or (facecam_box([(0.0, detector.detect(frame))], fw, fh) if detector is not None and out_w <= 0.7 * out_h else None)
        if found:
            return _compose_facecam(frame, out_w, out_h, found[0], mode == "facecam_up", backdrop, layout)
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
    zoom = lay.get(layout, "crop_zoom") / 100.0
    if zoom > 1.001 or lay.get(layout, "crop_x") or lay.get(layout, "crop_y"):          # the crop window zoomed and moved by hand, like the exporter does
        cw2, ch2 = max(8, int(round(cw / zoom))), max(8, int(round(ch / zoom)))
        x0 = max(0, min(fw - cw2, x0 + (cw - cw2) // 2 + int(round(lay.get(layout, "crop_x") / 100.0 * cw2))))
        y0 = max(0, min(fh - ch2, y0 + (ch - ch2) // 2 + int(round(lay.get(layout, "crop_y") / 100.0 * ch2))))
        cw, ch = cw2, ch2
    return cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (out_w, out_h), interpolation=cv2.INTER_AREA if cw >= out_w else cv2.INTER_CUBIC)


def sample_frame() -> np.ndarray:
    """A made-up widescreen "game with a facecam" picture for the Editor's preview when there is no real clip to look at: sky, road, a car and a
    player in the middle, a minimap, and a webcam box with a face in the bottom-left corner. Always the same."""
    w, h = 1280, 720
    img = np.zeros((h, w, 3), np.uint8)
    for y in range(h):                                                   # sky into sand
        t = y / h
        img[y, :] = (int(235 - 90 * t), int(190 - 20 * t), int(120 + 40 * t))
    cv2.rectangle(img, (0, 430), (w, h), (70, 70, 78), -1)               # the road
    for x in range(0, w, 160):
        cv2.rectangle(img, (x + 20, 560), (x + 110, 572), (230, 230, 230), -1)
    for i, (bx, bw, bh) in enumerate(((60, 150, 260), (240, 120, 330), (780, 160, 300), (990, 140, 380), (1140, 110, 240))):
        cv2.rectangle(img, (bx, 430 - bh), (bx + bw, 430), (90 + 25 * i, 100, 110 + 10 * i), -1)
        for wy in range(430 - bh + 20, 420, 46):
            for wx in range(bx + 14, bx + bw - 20, 36):
                cv2.rectangle(img, (wx, wy), (wx + 16, wy + 24), (200, 235, 245), -1)
    cv2.rectangle(img, (470, 470), (810, 560), (40, 60, 200), -1)         # a car
    cv2.rectangle(img, (540, 430), (740, 480), (50, 70, 210), -1)
    cv2.circle(img, (530, 565), 34, (25, 25, 25), -1)
    cv2.circle(img, (760, 565), 34, (25, 25, 25), -1)
    cv2.circle(img, (640, 330), 24, (140, 180, 235), -1)                  # the player: head, body, legs
    cv2.rectangle(img, (618, 354), (662, 420), (30, 140, 60), -1)
    cv2.rectangle(img, (618, 420), (662, 470), (60, 50, 40), -1)
    cv2.circle(img, (1180, 140), 70, (30, 30, 30), -1)                    # the minimap
    cv2.circle(img, (1180, 140), 62, (110, 150, 110), -1)
    cv2.putText(img, "SAMPLE GAMEPLAY", (440, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3, cv2.LINE_AA)
    x0, y0, x1, y1 = SAMPLE_FACE_BOX                                      # the webcam: a dark room, shoulders, a face, headphones
    cv2.rectangle(img, (x0, y0), (x1, y1), (48, 36, 38), -1)
    cv2.ellipse(img, ((x0 + x1) // 2, y1 + 10), (110, 70), 0, 180, 360, (140, 90, 40), -1)
    cv2.circle(img, ((x0 + x1) // 2, y0 + 105), 52, (150, 170, 220), -1)
    cv2.circle(img, ((x0 + x1) // 2 - 18, y0 + 98), 6, (30, 30, 30), -1)
    cv2.circle(img, ((x0 + x1) // 2 + 18, y0 + 98), 6, (30, 30, 30), -1)
    cv2.ellipse(img, ((x0 + x1) // 2, y0 + 125), (16, 8), 0, 0, 180, (40, 40, 140), 2)
    cv2.ellipse(img, ((x0 + x1) // 2, y0 + 92), (60, 62), 0, 180, 360, (40, 40, 40), 8)
    cv2.rectangle(img, (x0, y0), (x1, y1), (255, 255, 255), 2)
    return img


SAMPLE_FACE_BOX = (20, 468, 320, 700)                                      # where sample_frame() draws its webcam (pixels of the 1280x720 picture)


class _SampleClip:
    start, end, hook = 0.0, 12.0, "He can't believe this just happened"


def sample_words() -> list[dict]:
    text = "wait wait did you see that this is actually insane I cannot believe it".split()
    return [{"w": w, "s": 0.2 + i * 0.45, "e": 0.2 + i * 0.45 + 0.4} for i, w in enumerate(text)]


def default_moment(words: list[dict], clip) -> float:
    """A moment early in the clip when both the hook box (first 3 s) and a caption are on screen."""
    inside = [w for w in words if w["e"] > clip.start and w["s"] < clip.end]
    first = (max(inside[0]["s"], clip.start) - clip.start) if inside else 0.0
    return max(0.2, min(first + 0.35, 2.6, (clip.end - clip.start) - 0.1))


def render_preview(src: str, clip, words: list[dict], *, t: float | None, size: tuple[int, int], mode: str,
                   caption_style: str, design: dict | None, hook_on: bool, font: str = "Arial",
                   detector=None, brand: dict | None = None, logo: str | None = None, backdrop: str = "black",
                   title_text: str = "", layout: dict | None = None, frame: np.ndarray | None = None) -> bytes:
    """JPEG bytes of the clip at `t` seconds into it, with captions and hook exactly as they will export.
    frame: a picture to use instead of reading one from `src` (the Editor's sample picture). layout: the Editor's numbers (layout.py)."""
    if not ffmpeg_has_filter("ass"):
        raise RuntimeError("This copy of ffmpeg can't draw captions, so there's nothing to preview.")
    dur = clip.end - clip.start
    t = default_moment(words, clip) if t is None else max(0.0, min(float(t), dur - 0.05))
    frame = frame_for_layout(frame if frame is not None else _grab_frame(src, clip.start + t), size, mode, detector, backdrop, layout)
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
