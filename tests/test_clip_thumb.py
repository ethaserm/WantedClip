"""The picture shown on a clip's card before it plays comes from the exported clip itself (the recording it was cut from is often deleted by then)."""
import shutil
import subprocess
import time

import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def exported(api, tmp_path, color="blue"):
    store = api.app.store
    p = store.create(title="Typical Gamer", source=None, url=None, settings={}, export={})
    clip = tmp_path / f"{color}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=360x640:r=30:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
    shutil.copy(clip, store.dir(p["id"]) / "clip_01.mp4")
    store.update(p["id"], lambda q: q.update(stream=True, clips=[{"start": 10.0, "end": 14.0, "score": 60.0, "title": "t", "render": "done", "file": "clip_01.mp4", "uid": 1, "made": time.time()},
                                                                  {"start": 20.0, "end": 24.0, "score": 50.0, "title": "not exported", "render": "none", "file": None, "uid": 2, "made": time.time()}]))
    return p["id"], clip


def test_a_clip_card_gets_its_picture_from_the_clip_even_when_the_recording_is_gone(api, tmp_path):
    pid, _ = exported(api, tmp_path)
    code, body, headers = api.call("GET", f"/media/{pid}/clipthumb/0", raw=True)
    assert code == 200 and headers["Content-Type"] == "image/jpeg" and body[:2] == b"\xff\xd8"
    assert api.call("GET", f"/media/{pid}/thumb?s=10", raw=True)[0] == 404                         # the old picture needs the recording, which is not there
    code, body, _ = api.call("GET", f"/media/{pid}/clipthumb/1", raw=True)
    assert code == 404                                                                             # a clip that is not exported has none
    assert api.call("GET", f"/media/{pid}/clipthumb/9", raw=True)[0] in (404, 400)


def test_a_new_export_gets_a_new_picture(api, tmp_path):
    import cv2
    import numpy as np
    pid, _ = exported(api, tmp_path, "blue")
    first = cv2.imdecode(np.frombuffer(api.call("GET", f"/media/{pid}/clipthumb/0", raw=True)[1], np.uint8), cv2.IMREAD_COLOR)
    assert first[:, :, 0].mean() > 150 and first[:, :, 2].mean() < 100                             # blue (BGR: blue channel high)
    red = tmp_path / "red.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640:r=30:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(red)], check=True)
    target = api.app.store.dir(pid) / "clip_01.mp4"
    shutil.copy(red, target)
    import os
    os.utime(target, (time.time() + 5, time.time() + 5))                                           # exported again: the file is newer
    second = cv2.imdecode(np.frombuffer(api.call("GET", f"/media/{pid}/clipthumb/0", raw=True)[1], np.uint8), cv2.IMREAD_COLOR)
    assert second[:, :, 2].mean() > 150 and second[:, :, 0].mean() < 100                           # red now
