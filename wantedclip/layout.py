"""Where things sit in the frame, as plain numbers anyone can change (the Editor tab). An empty layout is the app's own look.

Every value is a whole number inside fixed limits; anything odd is dropped, never trusted. Only values that differ from the default are kept,
so a clip exported before this existed is not wrongly flagged as changed."""
from __future__ import annotations

# name: (lowest, highest, default, what it means)
LIMITS = {
    # the two-panel layouts (game + facecam)
    "top": (0, 35, 14, "space kept above the pictures for the title, % of the frame height"),
    "bottom": (0, 25, 4, "space kept below the pictures, % of the frame height"),
    "gap": (0, 10, 0, "space between the two panels, % of the frame width"),
    "game_share": (25, 85, 62, "height of the game panel as a % of the room (the face panel gets the rest)"),
    "game_zoom": (100, 250, 100, "zoom into the game picture, %"),
    "game_x": (-50, 50, 0, "move the game picture sideways inside its panel"),
    "game_y": (-50, 50, 0, "move the game picture up or down inside its panel"),
    "face_scale": (40, 100, 100, "width of the face panel, % of the frame width"),
    "face_x": (-50, 50, 0, "move the face panel sideways"),
    "face_zoom": (50, 250, 100, "zoom into the face, %: below 100 zooms out (shows more around the webcam), above 100 zooms in"),
    "game_whole": (0, 1, 0, "1 = show the whole game picture, even the corner where the facecam is (0 = that corner is cut out, so the streamer is not seen twice)"),
    "face_focus": (0, 100, 40, "which part of the face box shows when it has to be cut: 0 = the top, 100 = the bottom"),
    "face_pan_x": (-100, 100, 0, "move what the face panel shows sideways over the picture, % of the shown part's width (to bring a face that is half out of the panel back to the middle)"),
    "face_pan_y": (-100, 100, 0, "move what the face panel shows up or down over the picture, % of the shown part's height"),
    # the cropped layouts (follow the player / action / face / centre)
    "crop_zoom": (100, 250, 100, "zoom into the picture, %"),
    "crop_x": (-50, 50, 0, "move the crop window sideways, % of its width"),
    "crop_y": (-50, 50, 0, "move the crop window up or down, % of its height"),
    # the whole-screen layout
    "picture_scale": (40, 100, 100, "size of the picture, % of the frame width"),
    "picture_y": (-45, 45, 0, "move the picture up or down, % of the frame height"),
}
AUTO: set = set()               # (no setting means "automatic" any more: every number has a real default)
BOX = (4.0, 100.0)              # a manual face box must be at least this many % wide and tall


def default(key: str) -> int:
    return LIMITS[key][2]


def clean_layout(d) -> dict:
    """The valid, non-default part of d."""
    if not isinstance(d, dict):
        return {}
    out: dict = {}
    for key, (lo, hi, dflt, _) in LIMITS.items():
        v = d.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            continue
        v = int(round(v))
        if key in AUTO and v < lo // 2:
            v = 0
        else:
            v = max(lo, min(hi, v))
        if v != dflt:
            out[key] = v
    box = d.get("face_box")
    if isinstance(box, (list, tuple)) and len(box) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v == v for v in box):
        x0, y0, x1, y1 = (max(0.0, min(100.0, float(v))) for v in box)
        if x1 - x0 >= BOX[0] and y1 - y0 >= BOX[0]:
            out["face_box"] = [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)]
    return out


def get(layout: dict | None, key: str) -> int:
    return int((layout or {}).get(key, LIMITS[key][2]))


def face_box_px(layout: dict | None, width: int, height: int):
    """The hand-drawn facecam box in source pixels (even numbers), or None."""
    box = (layout or {}).get("face_box")
    if not box:
        return None
    x0, y0, x1, y1 = box
    px = [int(round(v / 100.0 * size)) // 2 * 2 for v, size in ((x0, width), (y0, height), (x1, width), (y1, height))]
    return tuple(px) if px[2] - px[0] >= 8 and px[3] - px[1] >= 8 else None
