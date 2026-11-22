"""A single still frame of what a clip will look like: the real crop, captions and hook box."""
from __future__ import annotations

import subprocess
import tempfile
from functools import lru_cache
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
                     layout: dict | None = None, trace: list | None = None) -> np.ndarray:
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
            return _compose_facecam(frame, out_w, out_h, found[0], mode == "facecam_up", backdrop, layout, trace)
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
    """A made-up widescreen "game with a facecam" picture for the Editor's preview when there is no real clip to look at: a city street with
    a skyline, palm trees, a car and the player in the middle, a minimap, health bars, money and wanted stars, and a webcam box with a person in
    the bottom-left corner. Always the same. (Drawn at twice the size and shrunk, so the edges are smooth.)"""
    return _sample_frame_cached().copy()


@lru_cache(maxsize=1)
def _sample_frame_cached() -> np.ndarray:
    S = 2
    w, h = 1280 * S, 720 * S
    img = np.zeros((h, w, 3), np.uint8)
    aa = cv2.LINE_AA
    for y in range(h):                                                   # a sunset sky: deep blue at the top into orange at the horizon
        t = y / (h * 0.62)
        t = min(1.0, t)
        img[y, :] = (int(150 + 55 * t), int(95 + 100 * t), int(40 + 190 * t))                    # B, G, R
    cv2.circle(img, (int(w * 0.72), int(h * 0.50)), 120 * S, (150, 215, 255), -1, aa)               # the sun
    cv2.circle(img, (int(w * 0.72), int(h * 0.50)), 170 * S, (120, 170, 235), 6 * S, aa)
    for k, (cx, hh, col) in enumerate(((120, 180, (120, 80, 90)), (420, 230, (130, 90, 100)), (760, 200, (125, 85, 95)), (1100, 250, (135, 95, 105)))):   # far hills
        pts = np.array([[(cx - 340) * S, int(h * 0.62)], [cx * S, int(h * 0.62) - hh * S], [(cx + 340) * S, int(h * 0.62)]], np.int32)
        cv2.fillPoly(img, [pts], col, aa)
    skyline = ((30, 120, 330), (160, 100, 420), (270, 150, 360), (440, 90, 470), (550, 130, 300), (690, 110, 400), (810, 160, 340), (960, 100, 450), (1070, 140, 380), (1200, 100, 320))
    for k, (bx, bw, bh) in enumerate(skyline):                           # the skyline: glass towers with lit windows
        x0, x1, top = bx * S, (bx + bw) * S, (int(720 * 0.62) - bh) * S
        shade = 70 + (k * 23) % 60
        cv2.rectangle(img, (x0, top), (x1, int(h * 0.62)), (shade + 40, shade + 25, shade + 35), -1)
        cv2.rectangle(img, (x0, top), (x1, int(h * 0.62)), (shade + 15, shade + 5, shade + 10), 3 * S, aa)
        for wy in range(top + 24 * S, int(h * 0.62) - 14 * S, 34 * S):
            for wx in range(x0 + 14 * S, x1 - 22 * S, 30 * S):
                lit = ((wx // S + wy // S) * 7 + k) % 5 != 0
                cv2.rectangle(img, (wx, wy), (wx + 14 * S, wy + 20 * S), (150, 225, 250) if lit else (90, 80, 95), -1)
    ground = int(h * 0.62)
    cv2.rectangle(img, (0, ground), (w, h), (92, 90, 98), -1)                      # the road, in perspective
    cv2.rectangle(img, (0, ground), (w, ground + 26 * S), (160, 165, 170), -1)      # a pavement along the far side
    for lane in range(1, 6):
        x_far = int(w * (0.28 + 0.088 * lane))
        x_near = int(w * (-0.45 + 0.37 * lane))
        cv2.line(img, (x_far, ground + 26 * S), (x_near, h), (225, 225, 225), 5 * S, aa)
    for tx in (90, 520, 1010, 1210):                                     # palm trees
        bx = tx * S
        cv2.line(img, (bx, ground), (bx + 14 * S, ground - 190 * S), (60, 90, 110), 9 * S, aa)
        for ang in range(-70, 90, 32):
            ex = int(bx + 14 * S + 95 * S * np.sin(np.radians(ang)))
            ey = int(ground - 190 * S + 40 * S * abs(np.cos(np.radians(ang))) - 30 * S)
            cv2.line(img, (bx + 14 * S, ground - 190 * S), (ex, ey), (55, 150, 70), 7 * S, aa)
    car = np.array([[470, 548], [510, 505], [585, 478], [700, 478], [775, 505], [820, 548]], np.int32) * S      # a red sports car
    cv2.fillPoly(img, [car], (45, 55, 215), aa)
    cv2.rectangle(img, (440 * S, 538 * S), (845 * S, 585 * S), (40, 50, 200), -1)
    cv2.rectangle(img, (440 * S, 538 * S), (845 * S, 585 * S), (25, 30, 130), 3 * S, aa)
    cv2.fillPoly(img, [np.array([[545, 505], [590, 486], [645, 486], [650, 538], [535, 538]], np.int32) * S], (210, 190, 120), aa)    # windows
    cv2.fillPoly(img, [np.array([[665, 486], [705, 486], [765, 506], [775, 538], [665, 538]], np.int32) * S], (200, 180, 110), aa)
    for wx in (520, 760):
        cv2.circle(img, (wx * S, 590 * S), 36 * S, (22, 22, 22), -1, aa)
        cv2.circle(img, (wx * S, 590 * S), 20 * S, (170, 170, 175), -1, aa)
        cv2.circle(img, (wx * S, 590 * S), 7 * S, (60, 60, 60), -1, aa)
    cv2.rectangle(img, (830 * S, 545 * S), (846 * S, 560 * S), (120, 235, 255), -1)      # a headlight
    cv2.ellipse(img, (640 * S, 612 * S), (240 * S, 14 * S), 0, 0, 360, (55, 52, 60), -1, aa)      # its shadow
    px, py = 905 * S, 470 * S                                            # the player stands next to it: legs, jacket, head, hair
    cv2.rectangle(img, (px - 16 * S, py + 60 * S), (px - 2 * S, py + 130 * S), (70, 50, 40), -1)
    cv2.rectangle(img, (px + 2 * S, py + 60 * S), (px + 16 * S, py + 130 * S), (70, 50, 40), -1)
    cv2.rectangle(img, (px - 26 * S, py), (px + 26 * S, py + 66 * S), (50, 150, 70), -1)
    cv2.rectangle(img, (px - 26 * S, py), (px + 26 * S, py + 66 * S), (30, 90, 40), 3 * S, aa)
    cv2.circle(img, (px, py - 20 * S), 20 * S, (150, 185, 235), -1, aa)
    cv2.ellipse(img, (px, py - 30 * S), (21 * S, 14 * S), 0, 180, 360, (30, 40, 70), -1, aa)
    cv2.circle(img, (1180 * S, 150 * S), 82 * S, (25, 25, 25), -1, aa)                      # the minimap with streets and an arrow
    cv2.circle(img, (1180 * S, 150 * S), 74 * S, (120, 160, 120), -1, aa)
    for a, b in (((1130, 120), (1230, 175)), ((1160, 85), (1190, 220)), ((1115, 170), (1240, 130))):
        cv2.line(img, (a[0] * S, a[1] * S), (b[0] * S, b[1] * S), (190, 200, 190), 5 * S, aa)
    cv2.fillPoly(img, [np.array([[1180, 128], [1166, 162], [1180, 154], [1194, 162]], np.int32) * S], (40, 40, 220), aa)
    cv2.rectangle(img, (1090 * S, 252 * S), (1275 * S, 266 * S), (30, 30, 30), -1)           # health and armour
    cv2.rectangle(img, (1092 * S, 254 * S), (1092 * S + int(181 * S * 0.82), 264 * S), (60, 200, 90), -1)
    cv2.rectangle(img, (1090 * S, 272 * S), (1275 * S, 286 * S), (30, 30, 30), -1)
    cv2.rectangle(img, (1092 * S, 274 * S), (1092 * S + int(181 * S * 0.55), 284 * S), (230, 170, 60), -1)
    cv2.putText(img, "$ 1,250", (1105 * S, 318 * S), cv2.FONT_HERSHEY_DUPLEX, 0.9 * S, (255, 255, 255), 2 * S, aa)
    for star in range(5):                                                # wanted stars, three lit
        sx = (1100 + 36 * star) * S
        pts = np.array([[sx, 330 * S], [sx + 5 * S, 345 * S], [sx + 20 * S, 345 * S], [sx + 8 * S, 355 * S], [sx + 13 * S, 372 * S], [sx, 361 * S], [sx - 13 * S, 372 * S], [sx - 8 * S, 355 * S], [sx - 20 * S, 345 * S], [sx - 5 * S, 345 * S]], np.int32)
        cv2.fillPoly(img, [pts], (255, 255, 255) if star < 3 else (95, 95, 95), aa)
    cv2.putText(img, "SAMPLE GAMEPLAY", (440 * S, 96 * S), cv2.FONT_HERSHEY_DUPLEX, 1.5 * S, (255, 255, 255), 3 * S, aa)
    x0, y0, x1, y1 = (v * S for v in SAMPLE_FACE_BOX)                    # the webcam: a room, a shelf, a person with a headset
    cv2.rectangle(img, (x0, y0), (x1, y1), (62, 46, 50), -1)
    cv2.rectangle(img, (x0 + 14 * S, y0 + 20 * S), (x1 - 14 * S, y0 + 30 * S), (90, 110, 150), -1)     # a shelf behind the head
    for k in range(5):
        cv2.rectangle(img, (x0 + (28 + 52 * k) * S, y0 + 4 * S), (x0 + (60 + 52 * k) * S, y0 + 20 * S), (80 + 25 * k, 120, 190 - 20 * k), -1)
    cx = (x0 + x1) // 2
    cv2.ellipse(img, (cx, y1 + 20 * S), (130 * S, 90 * S), 0, 180, 360, (120, 70, 40), -1, aa)         # shoulders in a hoodie
    cv2.ellipse(img, (cx, y1 - 2 * S), (36 * S, 14 * S), 0, 0, 360, (95, 55, 30), -1, aa)
    cv2.rectangle(img, (cx - 16 * S, y0 + 150 * S), (cx + 16 * S, y0 + 190 * S), (140, 165, 215), -1)  # neck
    cv2.ellipse(img, (cx, y0 + 112 * S), (52 * S, 62 * S), 0, 0, 360, (150, 180, 232), -1, aa)         # face
    cv2.ellipse(img, (cx, y0 + 70 * S), (55 * S, 38 * S), 0, 180, 360, (40, 60, 95), -1, aa)           # hair
    for ex in (-19, 19):
        cv2.ellipse(img, (cx + ex * S, y0 + 108 * S), (9 * S, 6 * S), 0, 0, 360, (255, 255, 255), -1, aa)
        cv2.circle(img, (cx + ex * S, y0 + 108 * S), 4 * S, (45, 30, 20), -1, aa)
        cv2.line(img, (cx + (ex - 9) * S, y0 + 96 * S), (cx + (ex + 9) * S, y0 + 93 * S), (40, 55, 85), 3 * S, aa)
    cv2.ellipse(img, (cx, y0 + 140 * S), (18 * S, 9 * S), 0, 10, 170, (50, 50, 150), 3 * S, aa)           # a smile
    cv2.ellipse(img, (cx, y0 + 96 * S), (62 * S, 66 * S), 0, 190, 350, (35, 35, 35), 8 * S, aa)         # headset band
    for side in (-1, 1):
        cv2.ellipse(img, (cx + side * 62 * S, y0 + 112 * S), (11 * S, 22 * S), 0, 0, 360, (30, 30, 30), -1, aa)
    cv2.line(img, (cx - 62 * S, y0 + 124 * S), (cx - 28 * S, y0 + 148 * S), (30, 30, 30), 5 * S, aa)      # the microphone arm
    cv2.circle(img, (cx - 26 * S, y0 + 149 * S), 7 * S, (30, 30, 30), -1, aa)
    cv2.rectangle(img, (x0, y0), (x1, y1), (255, 255, 255), 3 * S, aa)
    img = cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:720, 0:1280]
    dist = np.sqrt(((xx - 640) / 640.0) ** 2 + ((yy - 360) / 360.0) ** 2)
    return np.clip(img.astype(np.float32) * (1.0 - 0.22 * np.clip(dist - 0.6, 0, 1)[..., None]), 0, 255).astype(np.uint8)         # a soft dark edge, like a screen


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
                   title_text: str = "", layout: dict | None = None, frame: np.ndarray | None = None, mark: tuple | None = None,
                   guides: bool = False) -> bytes:
    """JPEG bytes of the clip at `t` seconds into it, with captions and hook exactly as they will export.
    frame: a picture to use instead of reading one from `src` (the Editor's sample picture). layout: the Editor's numbers (layout.py)."""
    if not ffmpeg_has_filter("ass"):
        raise RuntimeError("This copy of ffmpeg can't draw captions, so there's nothing to preview.")
    dur = clip.end - clip.start
    t = default_moment(words, clip) if t is None else max(0.0, min(float(t), dur - 0.05))
    trace: list = []
    frame = frame_for_layout(frame if frame is not None else _grab_frame(src, clip.start + t), size, mode, detector, backdrop, layout, trace)
    b = resolve_brand(brand) if brand else None
    if b and b["logo"] and logo and Path(logo).is_file():
        prepared = prepare_logo(logo, size, b)
        if prepared is not None:
            frame = apply_logo(frame, prepared)
    design, title_all_clip = layout_look(mode, design)
    show_captions = caption_style != "none"
    ass = build_ass(clip_words(words, clip.start, clip.end) if show_captions else [], dur, size,
                    caption_style if show_captions else "pop", font, hook=(title_text.strip() or clip.hook) if hook_on else "",
                    hook_seconds=dur if (title_all_clip or title_text.strip()) else 3.0, design=design, brand=b if (b and b["bar"]) else None,
                    watermark=bool(mark and mark[0]), mark_text=(mark[0] if mark else None), mark_pos=(mark[1] if mark else "top-right"))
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
        jpg = out.read_bytes()
    return draw_guides(jpg, trace, size) if guides and trace else jpg


def draw_guides(jpg: bytes, trace: list, size: tuple[int, int]) -> bytes:
    """Outlines and names of the panels on top of the preview picture, so what each part of the frame is can be seen (Game, Face)."""
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return jpg
    colors = {"Game": (80, 200, 90), "Face": (40, 150, 255)}
    total = sum(max(1, y1 - y0) for _, _, y0, _, y1 in trace)
    for name, x0, y0, x1, y1 in trace:
        color = colors.get(name, (255, 255, 255))
        cv2.rectangle(img, (x0 + 1, y0 + 1), (x1 - 2, y1 - 2), color, 2, cv2.LINE_AA)
        label = f"{name} {round(100 * (y1 - y0) / total)}%"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        cv2.rectangle(img, (x0 + 6, y0 + 6), (x0 + 14 + tw, y0 + 14 + th), color, -1)
        cv2.putText(img, label, (x0 + 10, y0 + 10 + th), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return enc.tobytes() if ok else jpg
