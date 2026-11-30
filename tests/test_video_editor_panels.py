"""The video editor can move the camera and the gameplay of a clip made of two panels: swap them, move them, make them bigger or smaller."""
import shutil
import subprocess
import time

import numpy as np
import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)
from test_youtube import app_api, google, make_project  # noqa: F401

from wantedclip import editdoc

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
PANELS = {"w": 1080, "h": 1920, "game": [0, 270, 1080, 1470], "face": [270, 1470, 810, 1850]}          # a title strip, a tall game panel, a smaller camera under it


def test_the_panel_sums_swap_move_and_resize():
    assert editdoc.panel_layout(PANELS, {}, 1080, 1920) is None and editdoc.panel_layout(None, {"swap": 1}, 1080, 1920) is None       # nothing changed, or no panels
    swapped = editdoc.panel_layout(PANELS, {"swap": 1}, 1080, 1920)
    game, face = swapped["panels"]
    assert swapped["strip"] == 270 and game["name"] == "game" and face["name"] == "face"
    assert face["dst"][1] == 270 and game["dst"][1] == 270 + 380                    # the camera is on top now, the game under it, both start where the pair started
    assert game["src"] == (0, 270, 1080, 1200) and face["src"] == (270, 1470, 540, 380)      # what is cut out of the clip does not change
    moved = editdoc.panel_layout(PANELS, {"face": {"x": 10, "y": -20, "s": 50}}, 1080, 1920)["panels"][1]
    assert moved["dst"][2:] == (270, 190)                                            # half the size
    assert moved["dst"][0] == 540 + 108 - 135 and moved["dst"][1] == int(round(1660 - 384 - 95))     # the middle moved 10% sideways and 20% up
    assert editdoc.clean_panels({"swap": True, "game": {"x": 999, "y": 0, "s": 100}, "face": "nope"}) == {"swap": 1, "game": {"x": 50}}      # kept in range, defaults dropped
    half = editdoc.panel_layout({**PANELS, "w": 540, "h": 960, "game": [0, 135, 540, 735], "face": [135, 735, 405, 925]}, {"swap": 1}, 1080, 1920)         # a smaller clip is scaled up
    assert half["strip"] == 270


def make_clip(path, seconds=3):
    """A clip with a white title strip, a green game panel and a blue camera panel (a red dot in each corner of the camera so a flip would show)."""
    base = "color=c=black:s=1080x1920:r=30:d=%d" % seconds
    draw = ("drawbox=x=0:y=0:w=1080:h=270:color=white:t=fill,drawbox=x=0:y=270:w=1080:h=1200:color=0x00cc00:t=fill,"
            "drawbox=x=270:y=1470:w=540:h=380:color=0x0000ee:t=fill")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", base, "-f", "lavfi", "-i", f"sine=frequency=300:d={seconds}", "-vf", draw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True)


def frame_at(path, t=1.0):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(1920, 1080, 3)


def colour(frame, x, y):
    return tuple(int(v) for v in frame[y, x])


def is_(c, want, slack=40):
    return all(abs(a - b) <= slack for a, b in zip(c, want))


GREEN, BLUE, WHITE, BLACK = (0, 204, 0), (0, 0, 238), (255, 255, 255), (0, 0, 0)


def export(api, eid):
    assert api.call("POST", f"/api/videoeditor/{eid}/export", {})[0] == 202
    end = time.time() + 60
    while time.time() < end:
        st = api.call("GET", f"/api/videoeditor/{eid}/export")[1]
        if st["state"] in ("done", "error"):
            assert st["state"] == "done", st
            return api.app.edits.export_file(eid)
        time.sleep(0.2)
    raise AssertionError("timed out")


def edit_with_panels(api, tmp_path):
    src = tmp_path / "two_panels.mp4"
    make_clip(src)
    eid = api.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    doc = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]
    mid = doc["main"][0]["media"]
    api.app.edits.set_panels(eid, mid, PANELS)
    return eid, mid, doc["main"][0]


@needs_ffmpeg
def test_swapping_the_camera_and_the_gameplay_in_an_export(api, tmp_path):
    eid, mid, piece = edit_with_panels(api, tmp_path)
    plain = frame_at(export(api, eid))
    assert is_(colour(plain, 540, 100), WHITE) and is_(colour(plain, 540, 800), GREEN) and is_(colour(plain, 540, 1650), BLUE)       # as made: title, game, camera
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}", {"main": [{**piece, "panels": {"swap": 1}}]})
    assert code == 200 and body["doc"]["main"][0]["panels"] == {"swap": 1}
    swapped = frame_at(export(api, eid))
    assert is_(colour(swapped, 540, 100), WHITE)                                      # the title strip stays where it was
    assert is_(colour(swapped, 540, 400), BLUE) and is_(colour(swapped, 540, 1200), GREEN)       # the camera on top, the game under it
    assert is_(colour(swapped, 100, 400), BLACK)                                      # beside the narrower camera: the black behind the panels


@needs_ffmpeg
def test_moving_and_resizing_one_panel(api, tmp_path):
    eid, mid, piece = edit_with_panels(api, tmp_path)
    api.call("POST", f"/api/videoeditor/{eid}", {"main": [{**piece, "panels": {"face": {"x": 0, "y": -40, "s": 60}}}]})
    got = frame_at(export(api, eid))
    assert is_(colour(got, 540, 1650), BLACK) and is_(colour(got, 540, 270 + 1000), GREEN)      # where the camera was it is black now; the game has not moved
    # the camera: 60% of 540x380 = 324x228, its middle 40% of the height (768 px) up from 1660
    assert is_(colour(got, 540, 1660 - 768), BLUE) and is_(colour(got, 540 + 150, 1660 - 768), BLUE) and not is_(colour(got, 540 + 200, 1660 - 768), BLUE)


@needs_ffmpeg
def test_a_clip_without_panels_ignores_the_setting_and_the_setting_survives_a_split(api, tmp_path):
    src = tmp_path / "plain.mp4"
    make_clip(src)
    eid = api.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    piece = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["main"][0]
    api.call("POST", f"/api/videoeditor/{eid}", {"main": [{**piece, "panels": {"swap": 1}}]})
    got = frame_at(export(api, eid))
    assert is_(colour(got, 540, 800), GREEN) and is_(colour(got, 540, 1650), BLUE)          # no panels known: the picture is as it was
    a, b = {**piece, "out": 1.5, "panels": {"swap": 1}}, {**piece, "id": "cabcdef", "in": 1.5, "out": 3.0}
    doc = api.call("POST", f"/api/videoeditor/{eid}", {"main": [a, b]})[1]["doc"]
    assert doc["main"][0].get("panels") == {"swap": 1} and "panels" not in doc["main"][1]     # a change can start at any moment: each piece has its own


@needs_ffmpeg
def test_a_clip_made_of_two_panels_brings_its_panel_positions_into_the_editor(app_api, tmp_path):
    c = app_api
    pid = make_project(c, n_ready=2)
    for i in (0, 1):
        make_clip(c.store.dir(pid) / f"clip_0{i + 1}_x.mp4")
    c.store.update(pid, lambda q: (q["clips"][0].update(layout="facecam"), q["clips"][1].update(layout="player")))
    two = c.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})[1]["doc"]
    mp = next(iter(two["media"].values()))["panels"]
    assert (mp["w"], mp["h"]) == (1080, 1920) and mp["game"][1] < mp["face"][1] and mp["game"][2] == 1080          # the game panel is wide, the camera panel under it
    assert mp["game"][1] == int(1920 * 0.14)                                                                       # the space for the title above them is the app's own
    one = c.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 1}}})[1]["doc"]
    assert "panels" not in next(iter(one["media"].values()))                                                      # a follow-the-player clip has no two panels
    c.store.update(pid, lambda q: q["clips"][0].update(layout="facecam_up"))
    up = next(iter(c.call("POST", "/api/videoeditor", {"add": {"clip": {"pid": pid, "idx": 0}}})[1]["doc"]["media"].values()))["panels"]
    assert up["face"][1] < up["game"][1]                                                                           # the camera on top when the clip was made that way
