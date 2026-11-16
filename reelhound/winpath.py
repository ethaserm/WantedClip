"""OpenCV cannot open files whose folder names contain accents or other non-ASCII letters on Windows
(a user called "Zoë" is enough). Images are read and written through bytes instead, and the few files
OpenCV insists on opening by name get their 8.3 short ASCII name."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np


def ascii_path(path) -> str:
    """A name for `path` that OpenCV can open. Unchanged unless this is Windows and the path has non-ASCII letters."""
    text = str(path)
    if text.isascii() or not sys.platform.startswith("win"):
        return text
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(text, buf, len(buf))
        if 0 < n < len(buf) and buf.value.isascii():
            return buf.value
    except (AttributeError, OSError):
        pass
    return text


def read_image(path, flags):
    """cv2.imread that works for any path (None if the file is missing or not a picture)."""
    import cv2
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def write_image(path, image) -> bool:
    """cv2.imwrite that works for any path. The format comes from the file extension."""
    import cv2
    ok, encoded = cv2.imencode(Path(path).suffix or ".png", image)
    if not ok:
        return False
    try:
        encoded.tofile(str(path))
    except OSError:
        return False
    return True
