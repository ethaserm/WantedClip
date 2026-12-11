"""The bar that covers an old title (video editor, when the clip can't be made again) must cover ALL of the title the export drew: the place
worked out by captions.title_area is checked against the real pixels libass draws, for the usual places, styles and lengths."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from wantedclip import captions

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")

CASES = [
    ({}, "Short one"),
    ({}, "This is a much longer title that has to wrap onto two or even three lines on the picture"),
    ({"hook_style": "news"}, "Breaking: he really did that live on stream"),
    ({"hook_style": "box", "title_scale": 150}, "Bigger words in a white box"),
    ({"hook_position": "middle"}, "In the middle of the picture"),
    ({"title_y": 40}, "Moved down to forty percent"),
    ({"title_y": 70, "title_scale": 60}, "Small and low"),
]


@pytest.mark.parametrize("design,text", CASES)
def test_the_cover_bar_covers_every_pixel_of_the_title(tmp_path, design, text):
    w, h = 1080, 1920
    ass = tmp_path / "t.ass"
    ass.write_text(captions.build_ass([], 3.0, (w, h), "pop", hook=text, hook_seconds=3.0, design=design), encoding="utf-8")
    out = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x404040:s={w}x{h}:d=2", "-vf", f"ass={ass.name}", "-ss", "1", "-frames:v", "1", str(out)],
                   cwd=tmp_path, check=True)
    img = cv2.imread(str(out)).astype(int)
    changed = np.abs(img - np.array([0x40, 0x40, 0x40])).sum(axis=2) > 24
    rows = np.where(changed.any(axis=1))[0]
    assert rows.size, "nothing was drawn"
    top, bottom = captions.title_area((w, h), "pop", design, text)
    assert top <= rows.min() and rows.max() <= bottom, (top, bottom, rows.min(), rows.max())
    assert bottom - top < (rows.max() - rows.min()) + h * 0.12                 # and it is not a huge slab either
