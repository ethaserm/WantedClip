"""Camera-style zoom for engagement: a slow push-in, or a punch-in that changes with each sentence."""
from __future__ import annotations

import math

import numpy as np

from .highlights import build_units

ZOOMS = ("off", "subtle", "dynamic")
SUBTLE_END = 1.06       # a slow push-in ends this much closer than it began
PUNCH = 1.12            # the "closer camera" in dynamic mode
MIN_HOLD = 2.5          # seconds before the camera changes again
EASE_S = 0.12           # how quickly it moves between the two (smaller = snappier)


def zoom_curve(mode: str, n_frames: int, fps: float, words: list[dict]) -> np.ndarray:
    """Zoom factor (1.0 = none) for every output frame. `words` are on the exported video's timeline."""
    z = np.ones(max(0, n_frames), dtype=np.float64)
    if mode == "subtle" and n_frames > 1:
        return np.linspace(1.0, SUBTLE_END, n_frames)
    if mode != "dynamic" or n_frames < 2 or not words:
        return z
    target = np.ones(n_frames)
    level, last_change = 1.0, -MIN_HOLD
    for u in build_units(words):
        if u["s"] < 0.8 or u["s"] - last_change < MIN_HOLD:      # leave the opening alone, and don't change too often
            continue
        level = PUNCH if level == 1.0 else 1.0
        last_change = u["s"]
        target[int(u["s"] * fps):] = level
    alpha = 1.0 - math.exp(-1.0 / (fps * EASE_S))
    cur = 1.0
    for i in range(n_frames):                                    # ease towards the target instead of jumping
        cur += (target[i] - cur) * alpha
        z[i] = cur
    return z
