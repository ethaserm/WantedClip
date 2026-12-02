"""Cut, reframe and caption one clip in a single pass (one ffmpeg decode -> Python -> one encode)."""
from __future__ import annotations

import os
import queue
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .brand import apply_logo, prepare_logo, resolve_brand
from . import hwenc, watermark
from .captions import DEFAULT_HOOK_STYLE, build_ass
from .highlights import Clip
from .media import VideoInfo, grab_frame
from .reframe import FaceDetector, plan_reframe
from .tighten import caption_timeline
from .zoom import zoom_curve


@dataclass
class RenderOptions:
    size: tuple[int, int] = (1080, 1920)
    reframe: str = "auto"          # auto | face | center | fit
    caption_style: str = "pop"     # pop | green | minimal | none
    font: str = "Arial"
    hook: bool = True
    captions_available: bool = True  # False if ffmpeg has no libass
    design: dict | None = None     # caption/hook style overrides (font, colours, size, position...)
    tighten: str = "off"           # off | natural | tight: cut ums and long pauses
    normalize: bool = False        # even out the volume (about -14 LUFS, what the big platforms aim for)
    music: str | None = None       # path of a background music track, played quietly under the speech
    music_volume: int = 20         # percent
    duck: str = "strong"            # off | gentle | strong: whether the music is pressed down while someone speaks (strong is how it always worked; off: it never stops)
    brand: dict | None = None      # logo and progress bar settings (see brand.py)
    logo: str | None = None        # path of the logo image
    zoom: str = "off"              # off | subtle | dynamic: push in on the picture
    backdrop: str = "black"        # black | blur: behind the picture in the whole-screen (letterbox) layout
    grade: str = "off"             # a colour look (see GRADE_FILTERS)
    fade: str = "off"              # on = fade in from black and out to black
    ending: str = "off"            # off | card | loop | both: end card text and/or blend back into the first frame
    end_text: str = ""             # the words of the end card
    sound: str = "keep"            # keep | low | off: what happens to the video's own sound (off + music = only your music)
    title_text: str = ""           # shown for the whole clip in place of the hook line (e.g. the video's name)
    sfx: list | None = None        # sound effects to mix in: [(path of the sound file, seconds into the exported clip, gain 0..1)]
    layout: dict | None = None     # where things sit in the frame (see layout.py): panel sizes and places, crop zoom and shift
    mark_text: str | None = None   # the watermark you typed (None = the app's own name mark, unless the owner's licence turns it off)
    mark_pos: str = "top-right"    # its corner
    overlay: dict | None = None    # an animated watermark that plays over the whole clip: {"file": video or gif, "key": "green" or ""}; sits where the logo would (the logo path is its still picture)


@dataclass
class Rendered:
    mode: str                      # the layout that was used
    removed: float = 0.0           # seconds cut out by tightening


def _blurred_backdrop(frame: np.ndarray, out_w: int, out_h: int) -> np.ndarray:
    """A dimmed, blurred, zoomed copy of the picture that fills the whole tall frame (what shows around and behind the real picture)."""
    h, w = frame.shape[:2]
    target = out_w / out_h
    if w / h > target:
        cw, ch = int(h * target), h
    else:
        cw, ch = w, int(w / target)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    small = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (max(2, out_w // 8), max(2, out_h // 8)),
                       interpolation=cv2.INTER_AREA)
    small = cv2.convertScaleAbs(cv2.GaussianBlur(small, (0, 0), 3), alpha=0.55)   # dim the tiny picture, not the big one
    return cv2.resize(small, (out_w, out_h), interpolation=cv2.INTER_LINEAR)


def _compose_fit(frame: np.ndarray, out_w: int, out_h: int) -> np.ndarray:
    """Whole frame centred over a blurred, zoomed copy of itself (for content without a face)."""
    h, w = frame.shape[:2]
    target = out_w / out_h
    if w / h > target:
        cw, ch = int(h * target), h
    else:
        cw, ch = w, int(w / target)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    canvas = _blurred_backdrop(frame, out_w, out_h)
    fh = int(round(h * out_w / w))
    fg = cv2.resize(frame, (out_w, fh), interpolation=cv2.INTER_AREA if w > out_w else cv2.INTER_LINEAR)
    top = (out_h - fh) // 2
    if top >= 0:
        canvas[top:top + fh] = fg
    else:  # source narrower than the output: just centre-crop it
        canvas = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (out_w, out_h))
    return canvas


GRADE_FILTERS = {
    "vivid": "eq=saturation=1.35:contrast=1.06",
    "punchy": "eq=contrast=1.15:saturation=1.2,unsharp=5:5:0.6",
    "cinematic": "colorbalance=rs=0.06:bs=-0.05:rh=-0.04:bh=0.06,eq=contrast=1.1:saturation=0.9",
    "warm": "colorbalance=rs=0.08:bs=-0.08:rm=0.05:bm=-0.05",
    "cool": "colorbalance=rs=-0.06:bs=0.08:rm=-0.03:bm=0.05",
    "vintage": "eq=saturation=0.75:contrast=0.95,colorbalance=rs=0.08:bs=-0.08",
    "bw": "hue=s=0,eq=contrast=1.1",
}


END_CARD_S = 2.0      # the end card stays this long (never more than a third of the clip)
LOOP_S = 0.6          # the last frames blend back into the first frame so the clip loops without a jump


def end_card_frames(n: int, fps: float) -> int:
    return int(min(END_CARD_S * fps, n // 3)) if n >= 3 * fps else 0


def loop_frames(n: int, fps: float) -> int:
    return int(min(LOOP_S * fps, n // 4)) if n >= 3 * fps else 0


def end_effects(out: np.ndarray, idx: int, n: int, fps: float, card: bool, loop: bool, first: np.ndarray | None) -> np.ndarray:
    """The picture's last moments: dim it under the end-card text, and blend into the clip's first frame (a loop)."""
    cn = end_card_frames(n, fps) if card else 0
    if cn and idx >= n - cn:
        ramp = min(1.0, (idx - (n - cn) + 1) / max(1.0, 0.3 * fps))
        out = cv2.convertScaleAbs(out, alpha=1.0 - 0.5 * ramp)
    ln = loop_frames(n, fps) if loop else 0
    if ln and first is not None and idx >= n - ln:
        a = (idx - (n - ln) + 1) / ln
        out = cv2.addWeighted(out, 1.0 - a, first, a, 0)
    return out


def _finish_filters(grade: str, fade: bool, dur: float, ass: str | None, fade_out: bool = True) -> str | None:
    """The picture filters: the colour look, then the captions, then the fades (so the captions fade too)."""
    parts = [GRADE_FILTERS[grade]] if grade in GRADE_FILTERS else []
    if ass:
        parts.append(ass)
    if fade and dur >= 1.0:
        d = min(0.5, dur / 4)
        parts.append(f"fade=t=in:st=0:d={d:.2f}" + (f",fade=t=out:st={max(0.0, dur - d):.2f}:d={d:.2f}" if fade_out else ""))
    return ",".join(parts) or None


def _with_audio_fade(graph: str | None, has_audio: bool, fade: bool, dur: float) -> str | None:
    """Add a fade in and out to the end of the sound graph (or make one when the sound is used as it is)."""
    if not fade or dur < 1.0 or not has_audio:
        return graph
    d = min(0.5, dur / 4)
    tail = f"afade=t=in:st=0:d={d:.2f},afade=t=out:st={max(0.0, dur - d):.2f}:d={d:.2f}"
    if graph is None:
        return f"[1:a:0]{tail}[aout]"
    return graph[: graph.rindex("[aout]")] + f"[afin];[afin]{tail}[aout]"


DUCKS = {"gentle": "threshold=0.06:ratio=3:attack=80:release=700", "strong": "threshold=0.02:ratio=14:attack=10:release=300"}     # how the music is pressed down while someone speaks


def _audio_graph(pieces: list[tuple[float, float]], clip_start: float, tightened: bool, has_audio: bool,
                 normalize: bool, music_volume: int | None, dur: float, sound: str = "keep", sfx=None, duck: str = "strong") -> str | None:
    """The ffmpeg filter graph for the sound (ending in [aout]), or None when it can be used as it is.

    Input 1 is the source video (limited to this clip), input 2 the music track if there is one.
    Pieces are joined with tiny fades so cuts don't click. duck: "off" (the music plays at its own level all the time), "gentle" or "strong" (the music is pressed down while someone speaks).
    sfx: [(input number, seconds into the clip, gain)] sound effects, each delayed to its moment and mixed over everything else."""
    parts: list[str] = []
    speech = None
    if sound == "off":                      # the video's own sound is dropped: only the music (if any) is left
        has_audio = False
    if has_audio and (tightened or normalize or music_volume is not None or sound == "low"):
        if tightened:
            n = len(pieces)
            if n > 1:
                parts.append("[1:a:0]asplit=%d%s" % (n, "".join(f"[s{k}]" for k in range(n))))
            fade = 0.012
            for k, (a, b) in enumerate(pieces):
                ra, rb = a - clip_start, b - clip_start
                src = f"[s{k}]" if n > 1 else "[1:a:0]"
                parts.append(f"{src}atrim=start={ra:.4f}:end={rb:.4f},asetpts=PTS-STARTPTS,"
                             f"afade=t=in:d={fade},afade=t=out:st={max(0.0, rb - ra - fade):.4f}:d={fade}[a{k}]")
            parts.append("".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[sp0]")
        else:
            parts.append("[1:a:0]anull[sp0]")
        speech = "sp0"
        if normalize:   # loudnorm works at 192 kHz internally, so bring it back to 48 kHz afterwards
            parts.append("[sp0]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[sp1]")
            speech = "sp1"
        if sound == "low":
            parts.append(f"[{speech}]volume=0.3[splo]")
            speech = "splo"
    if music_volume is not None:
        fade = max(0.05, min(1.5, dur / 4))
        level = 0.9 if sound == "off" else music_volume / 100       # on its own the music is the whole sound: not the quiet "under the voice" level
        parts.append(f"[2:a:0]volume={level:.3f},atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fade:.2f},afade=t=out:st={max(0.0, dur - fade):.3f}:d={fade:.2f}[mus]")
        if speech and duck in DUCKS:
            parts.append(f"[{speech}]asplit=2[spa][spb]")
            parts.append(f"[mus][spb]sidechaincompress={DUCKS[duck]}[duck]")
            # amix halves what it mixes; volume=2 puts that back (this works on every ffmpeg version)
            parts.append("[spa][duck]amix=inputs=2:duration=first:dropout_transition=0,volume=2,alimiter=limit=0.95[aout]")
        elif speech:                                        # no ducking: the speech and the music are just mixed
            parts.append(f"[{speech}][mus]amix=inputs=2:duration=first:dropout_transition=0,volume=2,alimiter=limit=0.95[aout]")
        else:
            parts.append("[mus]anull[aout]")
    elif speech:
        parts.append(f"[{speech}]anull[aout]")
    if sfx:
        if parts:                                           # the sound built above becomes the base the effects are laid over
            parts[-1] = parts[-1][: parts[-1].rindex("[aout]")] + "[base]"
            base = "[base]"
        elif has_audio:                                     # the original sound as it is
            base = "[1:a:0]"
        else:
            base = None
        ins = []
        if base:
            parts.append(f"{base}apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[bs]")
            ins.append("[bs]")
        for k, (idx, at, gain) in enumerate(sfx):
            ms = int(round(max(0.0, at) * 1000))
            # every input is padded to the length of the clip, so none ends early (when one ends, amix would turn the others up)
            parts.append(f"[{idx}:a:0]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume={gain:.3f},"
                         f"apad,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[fx{k}]")
            ins.append(f"[fx{k}]")
        if len(ins) == 1:
            parts.append(f"{ins[0]}anull[aout]")
        else:
            parts.append("".join(ins) + f"amix=inputs={len(ins)}:duration=first:dropout_transition=0,volume={len(ins)},alimiter=limit=0.95[aout]")
    return ";".join(parts) if parts else None


SQUASH_RATIO = 1.0      # the squeezed picture is this wide for its height (1.0 = a square: a 16:9 picture squeezed in from the sides)
SQUASH_CENTRE = 0.47    # where the middle of the picture sits, from the top (a little above the middle: the title above, captions over it)


def _compose_squash(frame: np.ndarray, out_w: int, out_h: int) -> np.ndarray:
    """The whole picture, nothing cropped, stretched to fill the full width of a tall frame: a widescreen picture squeezed in from
    the sides into a square (the look of "Jynxi moments" Shorts). Black above and below, for the title and the captions."""
    h, w = frame.shape[:2]
    nh = max(2, min(out_h, int(round(out_w / SQUASH_RATIO))))
    canvas = np.zeros((out_h, out_w, 3), np.uint8)
    y = max(0, min(out_h - nh, int(round(out_h * SQUASH_CENTRE - nh / 2))))
    canvas[y:y + nh, :] = cv2.resize(frame, (out_w, nh), interpolation=cv2.INTER_AREA if (out_w < w or nh < h) else cv2.INTER_LINEAR)
    return canvas


GAME_SQUISH = 0.9           # when the corner box is cut out of the game picture, the rest is squeezed to fit a panel a little SHORTER than the whole picture would have had


def game_crop(box: tuple, w: int, h: int, max_loss: float = 0.35) -> tuple:
    """The part of the game picture to show above the face: everything except the corner the facecam sits in, so the streamer is not
    seen twice. It cuts the nearest strip off (the side the box is on, or the top / bottom when the box touches that edge), whichever
    loses less, never more than `max_loss` of the picture (a huge facecam box leaves the picture whole). Returns (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    m = max(2, int(0.01 * w))
    options = []                                                       # (share of the picture's width or height lost, crop)
    if (x0 + x1) / 2 < w / 2:
        options.append(((x1 + m) / w, (min(w - 4, x1 + m), 0, w, h)))
    else:
        options.append(((w - x0 + m) / w, (0, 0, max(4, x0 - m), h)))
    if y0 <= 0.05 * h:
        options.append(((y1 + m) / h, (0, min(h - 4, y1 + m), w, h)))
    if y1 >= 0.95 * h:
        options.append(((h - y0 + m) / h, (0, 0, w, max(4, y0 - m))))
    loss, crop = min(options, key=lambda o: o[0])
    if loss > max_loss:
        return 0, 0, w, h
    return tuple(int(v) // 2 * 2 for v in crop)


def _enlarge(img: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """A small picture made bigger without it turning to mush: Lanczos scaling, then a gentle sharpening that grows with how much it is enlarged
    (a streamer's facecam is only a few hundred pixels wide and is stretched across the whole frame)."""
    w, h = size
    zoom = w / max(1, img.shape[1])
    if zoom <= 1.0:
        return cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    big = cv2.resize(img, size, interpolation=cv2.INTER_CUBIC)                 # about a third of the time of Lanczos, and the sharpening below makes up the difference
    amount = min(0.9, 0.25 * zoom)
    return cv2.addWeighted(big, 1.0 + amount, cv2.GaussianBlur(big, (0, 0), 1.4), -amount, 0)


def _cover(region: tuple, aspect: float, zoom: float = 1.0, focus_x: float = 0.5, focus_y: float = 0.5) -> tuple:
    """The part of region (x0, y0, x1, y1) that fills a panel of this width / height without bending the picture: the middle of the region
    (or around focus_x, focus_y, each 0 to 1), cut on the sides or on the top and bottom, then zoomed in by `zoom`."""
    x0, y0, x1, y1 = region
    gw, gh = x1 - x0, y1 - y0
    rw, rh = (gh * aspect, float(gh)) if gw / gh > aspect else (float(gw), gw / aspect)
    rw, rh = max(2, min(gw, int(round(rw / zoom)))), max(2, min(gh, int(round(rh / zoom))))
    rx0 = x0 + int(round((gw - rw) * focus_x))
    ry0 = y0 + int(round((gh - rh) * focus_y))
    return rx0, ry0, rx0 + rw, ry0 + rh


def _grow_box(box: tuple, grow: float, w: int, h: int) -> tuple:
    """The box made `grow` times wider and taller around its middle (it slides to stay inside the picture and never gets bigger than the picture)."""
    x0, y0, x1, y1 = box
    bw, bh = min(float(w), (x1 - x0) * grow), min(float(h), (y1 - y0) * grow)
    nx0 = max(0.0, min(w - bw, (x0 + x1) / 2 - bw / 2))
    ny0 = max(0.0, min(h - bh, (y0 + y1) / 2 - bh / 2))
    return int(nx0), int(ny0), int(nx0 + bw), int(ny0 + bh)


def _compose_workers() -> int:
    """How many pictures are made at the same time: the picture work is the slow part, the encoder and the decoder are programs of their own, so one core is left
    for them. WANTEDCLIP_THREADS sets it by hand (1 = one at a time, as before)."""
    chosen = os.environ.get("WANTEDCLIP_THREADS", "")
    if chosen.isdigit():
        return max(1, min(8, int(chosen)))
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def _compose_facecam(frame: np.ndarray, out_w: int, out_h: int, box: tuple, face_first: bool = False, backdrop: str = "black",
                     layout: dict | None = None, trace: list | None = None) -> np.ndarray:
    """Two panels one above the other: the game picture, bigger (about 60% of the room), and the streamer's face (cut out of the corner it sat
    in) in its own panel, smaller. The game picture has that corner cropped away (so the streamer is not shown twice); both pictures are cut to fit
    their panel, not stretched. Space above is kept for the title. face_first puts the face panel on top.

    `layout` (see layout.py) moves everything: the space above and below, the gap, how tall the game panel is, how far each picture is zoomed and
    moved inside its panel, how wide the face panel is and where it sits. trace, if given, is filled with (name, x0, y0, x1, y1) of each panel."""
    from . import layout as lay
    L = layout or {}
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box
    top_pad = int(out_h * lay.get(L, "top") / 100.0)                   # the title lives here
    bottom_pad = int(out_h * lay.get(L, "bottom") / 100.0)
    gap = int(out_w * lay.get(L, "gap") / 100.0)
    room = max(int(out_h * 0.2), out_h - top_pad - bottom_pad - gap)
    game_h = max(2, min(room - 2, int(round(room * lay.get(L, "game_share") / 100.0))))
    face_h = max(2, room - game_h)
    face_w = max(2, int(round(out_w * lay.get(L, "face_scale") / 100.0)))
    game_zoom, face_zoom = lay.get(L, "game_zoom") / 100.0, lay.get(L, "face_zoom") / 100.0
    region = (0, 0, w, h) if lay.get(L, "game_whole") else game_crop(box, w, h)     # the whole game picture when asked: the corner of the facecam stays in it
    gw, gh = region[2] - region[0], region[3] - region[1]
    rx0, ry0, rx1, ry1 = _cover(region, out_w / game_h, game_zoom)
    crop_w, crop_h = rx1 - rx0, ry1 - ry0
    # moving the game picture inside its panel: up to the edge of what is there (50 = to the edge)
    rx0 = max(region[0], min(region[2] - crop_w, rx0 + int(round(lay.get(L, "game_x") / 50.0 * ((gw - crop_w) / 2)))))
    ry0 = max(region[1], min(region[3] - crop_h, ry0 + int(round(lay.get(L, "game_y") / 50.0 * ((gh - crop_h) / 2)))))
    seen = _grow_box((x0, y0, x1, y1), 1.0 / face_zoom, w, h) if face_zoom < 1.0 else (x0, y0, x1, y1)        # zoomed out: more of the picture around the webcam is shown
    fx0, fy0, fx1, fy1 = _cover(seen, face_w / face_h, max(1.0, face_zoom), 0.5, lay.get(L, "face_focus") / 100.0)
    pan_x, pan_y = lay.get(L, "face_pan_x"), lay.get(L, "face_pan_y")
    if pan_x or pan_y:                                                  # re-centre the face: the window over the picture moves (a share of its own size), inside the picture
        ww, wh = fx1 - fx0, fy1 - fy0
        fx0 = max(0, min(w - ww, fx0 + int(round(pan_x / 100.0 * ww))))
        fy0 = max(0, min(h - wh, fy0 + int(round(pan_y / 100.0 * wh))))
        fx1, fy1 = fx0 + ww, fy0 + wh
    canvas = _blurred_backdrop(frame, out_w, out_h) if backdrop == "blur" else np.zeros((out_h, out_w, 3), np.uint8)       # blurred: no black bars at all
    game_src = frame[ry0:ry0 + crop_h, rx0:rx0 + crop_w]
    game = cv2.resize(game_src, (out_w, game_h), interpolation=cv2.INTER_AREA if out_w < crop_w else cv2.INTER_LINEAR)
    face = _enlarge(frame[fy0:fy1, fx0:fx1], (face_w, face_h))
    y = top_pad
    gx = 0
    fx = (out_w - face_w) // 2 + int(round(lay.get(L, "face_x") / 50.0 * (out_w - face_w) / 2))
    for name, panel, px, width in ((("Face", face, fx, face_w), ("Game", game, gx, out_w)) if face_first else (("Game", game, gx, out_w), ("Face", face, fx, face_w))):
        px = max(0, min(out_w - width, px))
        canvas[y:y + panel.shape[0], px:px + width] = panel[: max(0, out_h - y)]
        if trace is not None:
            trace.append((name, px, y, px + width, min(out_h, y + panel.shape[0])))
        y += panel.shape[0] + gap
    return canvas


def _compose_letterbox(frame: np.ndarray, out_w: int, out_h: int, backdrop: str = "black", layout: dict | None = None) -> np.ndarray:
    """The whole picture, uncropped, in the middle of a plain black canvas (room for a title above it).
    With backdrop="blur" the space around it is a dimmed, blurred copy of the picture instead. `layout` can make the picture smaller and move it up or down."""
    from . import layout as lay
    L = layout or {}
    size, shift = lay.get(L, "picture_scale"), lay.get(L, "picture_y")
    if backdrop == "blur" and size == 100 and shift == 0:
        return _compose_fit(frame, out_w, out_h)
    h, w = frame.shape[:2]
    k = min(out_w / w, out_h / h) * size / 100.0
    nw, nh = max(2, int(round(w * k))), max(2, int(round(h * k)))
    canvas = _blurred_backdrop(frame, out_w, out_h) if backdrop == "blur" else np.zeros((out_h, out_w, 3), np.uint8)
    x = (out_w - nw) // 2
    y = max(0, min(out_h - nh, (out_h - nh) // 2 + int(round(shift / 100.0 * out_h))))
    canvas[y:y + nh, x:x + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    return canvas


def layout_look(mode: str, design: dict | None) -> tuple[dict | None, bool]:
    """The whole-screen, squeezed and facecam layouts show the title above the picture for the whole clip. In the squeezed layout and in
    "game on top, face below" the captions sit in the middle of the frame (over the picture, or on the seam between the two panels).
    The title style is always what its name says (the Box style is a white box with black words here too). Anything the user set in the
    designer still wins. Returns (design, title_all_clip)."""
    if mode not in ("letterbox", "squash", "facecam", "facecam_up"):
        return design, False
    middle = {"position": "middle"} if mode in ("squash", "facecam") else {}
    look = {"hook_position": "top", **middle, **(design or {})}
    return look, True


def true_size(src: str, info: VideoInfo, t: float, log=print) -> VideoInfo:
    """The size the pictures of this recording really have at time t.

    The size in `info` was read once, from the start of the file. A recording that changes size part-way through (a stream that switches quality
    while it is being recorded) then has pictures of another size where the clip is, and reading them as the old size tears the picture into
    stripes and copies. So look at a real picture at the clip's start and believe that."""
    got = grab_frame(src, t)
    img = cv2.imdecode(np.frombuffer(got, np.uint8), cv2.IMREAD_COLOR) if got else None
    if img is None:
        return info
    h, w = img.shape[:2]
    if (w, h) == (info.width, info.height) or min(w, h) < 16:
        return info
    log(f"    the picture of this recording is {w}x{h} here (it was {info.width}x{info.height} at the start): using {w}x{h}")
    from dataclasses import replace
    return replace(info, width=w, height=h)


class _Prefetch:
    """Reads fixed-size pictures from the decoder on a thread of its own, so decoding the next pictures happens while the current one is being made.
    read(n) gives the next chunk of n bytes (what is left at the very end, then b"")."""

    def __init__(self, stream, size: int, depth: int = 5):
        self.stream, self.size = stream, size
        self.q: queue.Queue = queue.Queue(maxsize=depth)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="decode-ahead")
        self.thread.start()

    def _run(self) -> None:
        try:
            while not self.stop.is_set():
                buf = self.stream.read(self.size)
                while not self.stop.is_set():
                    try:
                        self.q.put(buf, timeout=0.2)
                        break
                    except queue.Full:
                        continue
                if len(buf) < self.size:
                    return                                       # the end (a short or empty read)
        except (OSError, ValueError):                            # the pipe was closed under us
            pass
        finally:
            try:
                self.q.put(b"", timeout=0.2)
            except queue.Full:
                pass

    def read(self, n: int) -> bytes:
        while True:
            try:
                return self.q.get(timeout=0.2)
            except queue.Empty:
                if not self.thread.is_alive():
                    return b""

    def close(self) -> None:
        self.stop.set()


class _AsyncWriter:
    """Sends finished pictures to the encoder on a thread of its own, so the next picture is made while the encoder takes the last one.
    A failure of the encoder (a closed pipe) is raised by the next write() or by close()."""

    def __init__(self, stream, depth: int = 5):
        self.stream = stream
        self.q: queue.Queue = queue.Queue(maxsize=depth)
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="encode-behind")
        self.thread.start()

    def _run(self) -> None:
        while True:
            item = self.q.get()
            if item is None:
                return
            if self.error is None:
                try:
                    self.stream.write(item)
                except BaseException as e:  # noqa: BLE001 - re-raised on the main thread
                    self.error = e

    def write(self, data) -> None:
        if self.error is not None:
            raise self.error
        self.q.put(data)

    def close(self) -> None:
        self.q.put(None)
        self.thread.join()
        try:
            self.stream.close()
        except BrokenPipeError:
            pass
        if self.error is not None:
            raise self.error


def render_clip(*args, **kwargs) -> Rendered:
    """Render one clip to out_path (see _render_clip). With the video chip it is tried once; if the chip fails the clip is made again with the processor."""
    log = kwargs.get("log") or (args[9] if len(args) > 9 else print)
    try:
        return _render_clip(*args, **kwargs)
    except hwenc.HardwareEncodeFailed as e:
        log("! The video chip could not make this clip, so the processor does it (slower). " + str(e).splitlines()[0])
        try:
            return _render_clip(*args, **kwargs)
        except Exception:
            hwenc.clear_failed()                                       # it was not the chip's fault
            raise


def _render_clip(src: str, info: VideoInfo, clip: Clip, words: list[dict], out_path: Path,
                 work: Path, opts: RenderOptions, detector: FaceDetector | None, name: str,
                 log=print, on_progress=None) -> Rendered:
    """Render one clip to out_path. Returns the layout that was used and how much tightening removed."""
    out_w, out_h = opts.size
    src = str(Path(src).resolve())   # the encoder runs inside the work folder, so a relative path would break
    info = true_size(src, info, clip.start, log)             # the size of the pictures where this clip is (a recording can change size part-way)
    full_dur = clip.end - clip.start
    fps = 30 if info.fps >= 29 else max(1, int(round(info.fps)))

    # which parts of the clip to keep (the whole clip unless tightening cuts something out)
    pieces, caption_words, dur = caption_timeline(words, clip.start, clip.end, opts.tighten, fps)
    tightened = len(pieces) > 1 or pieces[0] != (clip.start, clip.end)
    spans = [(max(0, int(round((a - clip.start) * fps))), max(1, int(round((b - a) * fps)))) for a, b in pieces]
    n_frames = max(1, sum(n for _, n in spans))
    if tightened:
        log(f"    tightened: {full_dur:.1f}s -> {dur:.1f}s ({len(pieces)} pieces)")

    plan = plan_reframe(src, info, clip.start, full_dur, fps, opts.size, opts.reframe, detector, log, layout=opts.layout)
    from . import layout as lay
    crop_zoom, crop_dx, crop_dy = lay.get(opts.layout, "crop_zoom") / 100.0, lay.get(opts.layout, "crop_x") / 100.0, lay.get(opts.layout, "crop_y") / 100.0

    use_captions = opts.captions_available and opts.caption_style != "none"
    hook_text = opts.title_text.strip() or clip.hook
    use_hook = opts.captions_available and opts.hook and bool(hook_text.strip())
    brand = resolve_brand(opts.brand) if opts.brand else None
    use_bar = opts.captions_available and bool(brand and brand["bar"])   # the bar is drawn with the subtitle engine
    logo = (prepare_logo(opts.logo, opts.size, brand)
            if brand and brand["logo"] and opts.logo and Path(opts.logo).is_file() else None)
    use_card = False          # the "watch the full trailer" end card was removed for good: a clip stops (or loops), it never says anything at the end
    use_loop = opts.ending in ("loop", "both") and loop_frames(n_frames, fps) > 0
    mark_text, mark_pos = watermark.effective(opts.mark_text, opts.mark_pos)     # the animated mark: your own words, or the app's name unless the owner's key says otherwise
    use_mark = opts.captions_available and bool(mark_text)
    ass_name = f"{name}.ass"
    vf = None
    if use_captions or use_hook or use_bar or use_card or use_mark:
        cw = caption_words if use_captions else []
        design, title_all_clip = layout_look(plan.mode, opts.design)
        (work / ass_name).write_text(
            build_ass(cw, dur, opts.size, opts.caption_style if use_captions else "pop", opts.font,
                      hook=hook_text if use_hook else "", hook_seconds=dur if (title_all_clip or opts.title_text.strip()) else 3.0, design=design,
                      brand=brand if use_bar else None, end_text=opts.end_text if use_card else "",
                      end_seconds=end_card_frames(n_frames, fps) / fps, watermark=use_mark, mark_text=mark_text, mark_pos=mark_pos),
            encoding="utf-8",
        )
        vf = f"ass={ass_name}"  # relative name + cwd=work avoids Windows drive-letter escaping

    zooms = zoom_curve(opts.zoom, n_frames, fps, caption_words)
    frame_bytes = info.width * info.height * 3
    enc_cmd = ["ffmpeg", "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{out_w}x{out_h}", "-framerate", str(fps),
               "-i", "pipe:0", "-ss", f"{clip.start:.3f}", "-t", f"{full_dur:.3f}", "-i", src]
    music = opts.music if opts.music and Path(opts.music).is_file() else None
    if music:
        enc_cmd += ["-stream_loop", "-1", "-i", str(Path(music).resolve())]
    sfx_files = [(p, at, g) for p, at, g in (opts.sfx or []) if Path(p).is_file() and at < dur - 0.05]
    for p, _at, _g in sfx_files:
        enc_cmd += ["-i", str(Path(p).resolve())]
    first_sfx = 2 + (1 if music else 0)                    # the effects' inputs come after the video (0 and 1) and the music
    sfx_in = [(first_sfx + k, at, g) for k, (_p, at, g) in enumerate(sfx_files)]
    sound_off = opts.sound == "off"
    graph = _audio_graph(pieces, clip.start, tightened, info.has_audio, opts.normalize,
                         opts.music_volume if music else None, dur, opts.sound, sfx=sfx_in, duck=opts.duck)
    graph = _with_audio_fade(graph, (info.has_audio and not sound_off) or bool(music) or bool(sfx_in), opts.fade == "on", dur)
    if graph:
        enc_cmd += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]"]
    elif sound_off or (tightened and not info.has_audio):
        enc_cmd += ["-map", "0:v:0"]                  # no sound at all (the original is off and there is no music)
    else:
        enc_cmd += ["-map", "0:v:0", "-map", "1:a:0?"]
    vf = _finish_filters(opts.grade, opts.fade == "on", dur, vf, fade_out=not use_loop)
    if vf:
        enc_cmd += ["-vf", vf]
    video_args, used_chip = hwenc.video_args((out_w, out_h))           # the video chip when this computer has one that works, else the processor as always
    enc_cmd += [*video_args,
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest",
                "-t", f"{dur:.3f}", str(out_path.resolve())]
    animated = None           # a campaign's moving watermark: it replaces the still logo, one frame of it on every frame of the clip
    if logo is not None and opts.overlay and Path(str(opts.overlay.get("file") or "")).is_file():
        from .overlay import AnimatedLogo
        animated = AnimatedLogo(opts.overlay["file"], opts.overlay.get("key") or "", opts.logo, opts.size, brand, fps)
        if animated.proc is None:
            animated = None
    def compose(frame, i, z):
        """The finished picture of one frame (i: its place on the clip's own time line, z: the dynamic zoom of that moment). It only reads its arguments, so
        several frames can be made at the same time."""
        if plan.mode == "letterbox":
            out = _compose_letterbox(frame, out_w, out_h, opts.backdrop, opts.layout)
            if z > 1.001:
                zw, zh = int(out_w / z), int(out_h / z)
                zx, zy = (out_w - zw) // 2, (out_h - zh) // 2
                out = cv2.resize(out[zy:zy + zh, zx:zx + zw], (out_w, out_h), interpolation=cv2.INTER_LINEAR)
        elif plan.mode in ("facecam", "facecam_up") and plan.box:
            out = _compose_facecam(frame, out_w, out_h, plan.box, plan.mode == "facecam_up", opts.backdrop, opts.layout)
            if z > 1.001:
                zw, zh = int(out_w / z), int(out_h / z)
                zx, zy = (out_w - zw) // 2, (out_h - zh) // 2
                out = cv2.resize(out[zy:zy + zh, zx:zx + zw], (out_w, out_h), interpolation=cv2.INTER_LINEAR)
        elif plan.mode == "squash":
            out = _compose_squash(frame, out_w, out_h)
            if z > 1.001:
                zw, zh = int(out_w / z), int(out_h / z)
                zx, zy = (out_w - zw) // 2, (out_h - zh) // 2
                out = cv2.resize(out[zy:zy + zh, zx:zx + zw], (out_w, out_h), interpolation=cv2.INTER_LINEAR)
        elif plan.mode == "fit":
            out = _compose_fit(frame, out_w, out_h)
            if z > 1.001:        # zoom the finished picture (the blurred layout has no crop to shrink)
                zw, zh = int(out_w / z), int(out_h / z)
                zx, zy = (out_w - zw) // 2, (out_h - zh) // 2
                out = cv2.resize(out[zy:zy + zh, zx:zx + zw], (out_w, out_h), interpolation=cv2.INTER_LINEAR)
        else:
            x, y = int(plan.x0[min(i, len(plan.x0) - 1)]), int(plan.y0[min(i, len(plan.y0) - 1)])
            x = max(0, min(info.width - plan.cw, x))
            y = max(0, min(info.height - plan.ch, y))
            cw_, ch_ = plan.cw, plan.ch
            z = z * crop_zoom
            if z > 1.001:        # a smaller window around the same centre = closer camera
                cw_, ch_ = max(8, int(round(plan.cw / z))), max(8, int(round(plan.ch / z)))
                x = max(0, min(info.width - cw_, int(round(x + plan.cw / 2 - cw_ / 2))))
                y = max(0, min(info.height - ch_, int(round(y + plan.ch / 2 - ch_ / 2))))
            if crop_dx or crop_dy:                       # the window moved by hand (Editor tab)
                x = max(0, min(info.width - cw_, x + int(round(crop_dx * cw_))))
                y = max(0, min(info.height - ch_, y + int(round(crop_dy * ch_))))
            crop = frame[y:y + ch_, x:x + cw_]
            up = out_w > cw_
            out = cv2.resize(crop, (out_w, out_h),
                             interpolation=cv2.INTER_CUBIC if up else cv2.INTER_AREA)
        return out


    err_path = work / f"{name}.ffmpeg.log"
    with open(err_path, "wb") as err:
        encoder = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=err, cwd=str(work))
        sink = _AsyncWriter(encoder.stdin)                 # the encoder is fed from a thread of its own: the next picture is made meanwhile
        last = None
        written = 0                                        # pictures sent to the encoder
        made = 0                                           # pictures handed out to be made (the dynamic zoom follows this number)
        first_out = None
        workers = _compose_workers()
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="compose") if workers > 1 else None
        if pool is not None:
            cv2.setNumThreads(1)                           # the pictures are made side by side already; OpenCV's own helper threads would only fight with them and the video programs
        waiting: deque = deque()

        def finish(out):                                   # what must happen in order: the logo, the loop at the end, sending it to the encoder
            nonlocal written, first_out
            if animated is not None:
                apply_logo(out, animated.next() or logo)
            elif logo is not None:
                apply_logo(out, logo)
            if written == 0 and use_loop:
                first_out = out.copy()
            if use_card or use_loop:
                out = end_effects(out, written, n_frames, fps, use_card, use_loop, first_out)
            sink.write(np.ascontiguousarray(out).data)
            written += 1
            if on_progress and written % 8 == 0:
                on_progress(written / n_frames)            # may raise to cancel; the finally below cleans up
        try:
            for (first, count), (a, _b) in zip(spans, pieces):
                decoder = subprocess.Popen(
                    ["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{count / fps + 0.5 / fps:.3f}", "-i", src,
                     "-an", "-vf", f"fps={fps},setpts=PTS-STARTPTS,scale={info.width}:{info.height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],      # always this size, even if the recording changes size inside the clip. setpts: a live .ts recording has a start time of its own (often 1 to 2 seconds), so the first picture after the seek is not at 0 and the raw output would repeat it to fill the gap (a frozen start)
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=frame_bytes)
                ahead = _Prefetch(decoder.stdout, frame_bytes)     # the decoder is read from a thread of its own: the next pictures are ready in time
                try:
                    for j in range(count):
                        buf = ahead.read(frame_bytes)
                        if len(buf) == frame_bytes:
                            last = np.frombuffer(buf, np.uint8).reshape(info.height, info.width, 3)
                        elif last is None:
                            break  # decoder produced nothing
                        frame = last  # on early EOF repeat the final frame
                        i = first + j  # position on the original clip timeline, which the crop path follows
                        z = float(zooms[min(made, len(zooms) - 1)]) if len(zooms) else 1.0
                        made += 1
                        if pool is None:
                            finish(compose(frame, i, z))
                        else:
                            waiting.append(pool.submit(compose, frame, i, z))        # the next pictures are made while the ones before are being finished and sent
                            if len(waiting) > workers * 2:
                                finish(waiting.popleft().result())
                finally:
                    ahead.close()
                    decoder.kill()                                # not terminate(): with its output pipe full a politely stopped ffmpeg waits for room and never exits (it only reads, there is no file to finish)
                    decoder.wait()
                    ahead.thread.join(timeout=3)
                    decoder.stdout.close()
                if last is None:
                    break
            while waiting:
                finish(waiting.popleft().result())
        except BrokenPipeError:
            pass
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)
            if animated is not None:
                animated.close()
            try:
                sink.close()                               # the pictures still waiting are sent, then the encoder's input is closed
            except (BrokenPipeError, OSError, ValueError):
                pass                                       # the encoder died: the error is reported below from its own log
            encoder.wait()
    if encoder.returncode != 0 or not out_path.exists():
        tail = err_path.read_text(errors="replace")[-800:]
        if used_chip:                                                  # the chip did not manage it: it is done again with the processor
            hwenc.mark_failed(tail)
            out_path.unlink(missing_ok=True)
            raise hwenc.HardwareEncodeFailed(f"the video chip did not finish {out_path.name}:\n{tail}")
        raise RuntimeError(f"ffmpeg failed while rendering {out_path.name}:\n{tail}")
    if on_progress:
        on_progress(1.0)
    return Rendered(plan.mode, round(full_dur - dur, 2) if tightened else 0.0)
