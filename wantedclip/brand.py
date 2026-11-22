"""Your brand on every clip: a logo watermark and a progress bar."""
from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from .winpath import read_image

LOGO_POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")
LOGO_SIZES = {"small": 0.12, "medium": 0.18, "large": 0.26}      # share of the video's width
BAR_POSITIONS = ("top", "bottom")
BAR_SIZES = {"thin": 0.005, "medium": 0.009, "thick": 0.015}     # share of the video's height

DEFAULTS = {"logo": False, "logo_pos": "top-right", "logo_size": "medium", "logo_opacity": 90,
            "bar": False, "bar_color": "#FF3D81", "bar_pos": "bottom", "bar_size": "medium"}

_HEX = re.compile(r"#[0-9a-fA-F]{6}")


def clean_brand(raw) -> dict:
    """Keep only valid brand settings (anything else is dropped). Returns {} for nothing valid."""
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for key in ("logo", "bar"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    enums = {"logo_pos": LOGO_POSITIONS, "logo_size": tuple(LOGO_SIZES), "bar_pos": BAR_POSITIONS,
             "bar_size": tuple(BAR_SIZES)}
    for key, allowed in enums.items():
        if raw.get(key) in allowed:
            out[key] = raw[key]
    xy = [raw.get("logo_x"), raw.get("logo_y")]             # placed anywhere: where the middle of the logo goes, in percent from the left and from the top
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in xy):
        out["logo_x"], out["logo_y"] = (round(float(max(0, min(100, v))), 1) for v in xy)
    v = raw.get("logo_pct")                                 # a campaign banner: its own width, as a share of the video's width
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        out["logo_pct"] = int(max(5, min(60, v)))
    v = raw.get("logo_opacity")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        out["logo_opacity"] = int(max(20, min(100, v)))
    c = raw.get("bar_color")
    if isinstance(c, str) and _HEX.fullmatch(c):
        out["bar_color"] = c.upper()
    return out


def resolve_brand(raw) -> dict:
    return {**DEFAULTS, **clean_brand(raw)}


@dataclass
class PreparedLogo:
    x: int
    y: int
    inv_alpha: np.ndarray       # (h, w, 1) float32: how much of the video shows through
    colour: np.ndarray          # (h, w, 3) float32: logo colour already multiplied by its opacity


def prepare_logo(path, out_size: tuple[int, int], brand: dict) -> PreparedLogo | None:
    """Load the logo, scale it for this output size and work out where it goes. None if it can't be read."""
    img = read_image(path, cv2.IMREAD_UNCHANGED)
    if img is None or img.size == 0:
        return None
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    elif img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    if img.dtype != np.uint8:
        img = cv2.convertScaleAbs(img, alpha=255.0 / np.iinfo(img.dtype).max) if np.issubdtype(img.dtype, np.integer) else img.astype(np.uint8)
    b = resolve_brand(brand)
    out_w, out_h = out_size
    share = b["logo_pct"] / 100.0 if b.get("logo_pct") else LOGO_SIZES[b["logo_size"]]
    tw = max(8, int(out_w * share))
    th = max(8, int(round(img.shape[0] * tw / img.shape[1])))
    if th > out_h * 0.4:                                    # a very tall logo: limit by height instead
        th = int(out_h * 0.4)
        tw = max(8, int(round(img.shape[1] * th / img.shape[0])))
    small = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
    pos = b["logo_pos"]
    mx = int(out_w * 0.04)
    x = mx if pos.endswith("left") else out_w - tw - mx
    y = int(out_h * 0.05) if pos.startswith("top") else out_h - th - int(out_h * 0.07)
    if b.get("logo_x") is not None and b.get("logo_y") is not None:           # anywhere: the middle of the logo at that spot (kept inside the picture)
        x, y = int(round(out_w * b["logo_x"] / 100.0 - tw / 2)), int(round(out_h * b["logo_y"] / 100.0 - th / 2))
    x, y = max(0, min(out_w - tw, x)), max(0, min(out_h - th, y))
    alpha = (small[:, :, 3:4].astype(np.float32) / 255.0) * (b["logo_opacity"] / 100.0)
    return PreparedLogo(x, y, 1.0 - alpha, small[:, :, :3].astype(np.float32) * alpha)


def apply_logo(frame: np.ndarray, logo: PreparedLogo) -> np.ndarray:
    """Blend the logo into a frame (in place) and return it."""
    h, w = logo.inv_alpha.shape[:2]
    roi = frame[logo.y:logo.y + h, logo.x:logo.x + w]
    if roi.shape[:2] == (h, w):
        roi[:] = np.clip(roi.astype(np.float32) * logo.inv_alpha + logo.colour, 0, 255).astype(np.uint8)
    return frame


def bar_event(duration: float, size: tuple[int, int], brand: dict, bgr: str, ts) -> str | None:
    """An ASS line that draws a bar growing from empty to full across the clip."""
    b = resolve_brand(brand)
    if not b["bar"] or duration <= 0:
        return None
    w, h = size
    thick = max(2, int(round(h * BAR_SIZES[b["bar_size"]])))
    y = 0 if b["bar_pos"] == "top" else h - thick
    ms = int(duration * 1000)
    return (f"Dialogue: 2,{ts(0)},{ts(duration)},Cap,,0,0,0,,"
            f"{{\\an7\\pos(0,{y})\\bord0\\shad0\\1c&H{bgr}&\\fscx1\\t(0,{ms},\\fscx100)\\p1}}"
            f"m 0 0 l {w} 0 {w} {thick} 0 {thick}{{\\p0}}")


def render_relevant(raw) -> dict:
    """Only the settings that change the picture (a switched-off logo's position doesn't matter).

    Used to tell whether an exported clip is out of date; {} means "no branding"."""
    b = resolve_brand(raw)
    out: dict = {}
    if b["logo"]:
        out.update(logo=True, logo_pos=b["logo_pos"], logo_size=b["logo_size"], logo_opacity=b["logo_opacity"])
        if b.get("logo_pct"):
            out["logo_pct"] = b["logo_pct"]
        if b.get("logo_x") is not None and b.get("logo_y") is not None:
            out.update(logo_x=b["logo_x"], logo_y=b["logo_y"])
    if b["bar"]:
        out.update(bar=True, bar_color=b["bar_color"], bar_pos=b["bar_pos"], bar_size=b["bar_size"])
    return out
