"""Gameplay with a facecam in the corner: the game and the streamer's face each get their own panel."""
import subprocess

import numpy as np
import pytest

from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import RenderOptions, _compose_facecam, game_crop, layout_look, render_clip
from wantedclip.reframe import Face, facecam_box, plan_reframe
from test_gui import api, create, video  # noqa: F401  (the app fixtures live in test_gui.py)
from test_streamclip import needs_ffmpeg

W, H = 1280, 720


def samples(face, n=20, share=1.0):
    """What the face finder saw: `face` (or nothing) in `share` of n looks."""
    return [(i / 4, [face] if face and i < n * share else []) for i in range(n)]


def test_a_small_face_that_stays_in_a_corner_is_the_facecam():
    face = Face(cx=170, cy=560, w=130, h=150)                       # bottom left, a small face
    box, coverage = facecam_box(samples(face), W, H)
    x0, y0, x1, y1 = box
    assert coverage == 1.0 and 0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H
    assert x0 <= face.cx - face.w / 2 and x1 >= face.cx + face.w / 2 and y0 <= face.cy - face.h / 2 and y1 >= face.cy + face.h / 2    # the whole face is inside
    assert 0.70 < (y1 - y0) / (x1 - x0) < 0.80 and x0 == 0                                       # 4:3, and pushed against the screen edge it sat on
    assert all(v % 2 == 0 for v in box)


def test_a_big_face_a_face_in_the_middle_or_one_that_comes_and_goes_is_not_a_facecam():
    assert facecam_box(samples(Face(cx=640, cy=360, w=200, h=230)), W, H) is None                   # in the middle: a talking head
    assert facecam_box(samples(Face(cx=300, cy=360, w=500, h=560)), W, H) is None                   # huge: a talking head
    assert facecam_box(samples(None), W, H) is None
    assert facecam_box(samples(Face(cx=170, cy=560, w=130, h=150), share=0.2), W, H) is None        # seen in only a fifth of the looks
    assert facecam_box(samples(Face(cx=170, cy=560, w=130, h=150), share=0.5), W, H) is not None


def test_one_stray_detection_does_not_move_the_box():
    real = Face(cx=1100, cy=130, w=120, h=140)                                                        # top right
    stray = Face(cx=200, cy=600, w=90, h=100)
    s = samples(real)
    s[3] = (0.75, [real, stray])
    box, coverage = facecam_box(s, W, H)
    assert box[0] > W / 2 and box[2] == W and box[1] == 0                                              # still top right, snapped to both edges


def frame_with_facecam():
    f = np.zeros((H, W, 3), np.uint8)
    f[:, :] = (40, 160, 40)                                         # green "game"
    f[H - 300:H, 0:400] = (0, 0, 255)                              # a red facecam box at the bottom left
    f[:60, :] = (255, 255, 255)                                    # a white strip across the top of the game
    return f


def test_the_game_and_the_face_get_a_panel_each_and_the_face_can_go_first():
    f = frame_with_facecam()
    box = (0, H - 300, 400, H)
    out = _compose_facecam(f, 540, 960, box)
    assert out.shape == (960, 540, 3) and out[:100].max() == 0                                         # black room for the title at the top
    rows = np.where(out.sum(axis=(1, 2)) > 0)[0]
    top, bottom = rows.min(), rows.max()
    assert 0.12 < top / 960 < 0.30 and bottom / 960 < 0.97
    game_rows = [y for y in range(top, bottom) if (out[y, 270] == (40, 160, 40)).all() or (out[y, 270] == (255, 255, 255)).all()]
    face_rows = [y for y in range(top, bottom + 1) if (out[y, 270] == (0, 0, 255)).all()]
    assert game_rows and face_rows and max(game_rows) < min(face_rows)                                # the game is above the face
    assert (out[face_rows[0], :] == (0, 0, 255)).all(axis=1).mean() > 0.95                              # the face panel fills the width
    assert tuple(out[top + 2, 270]) == (255, 255, 255)                                                # the top of the game is not cut off
    up = _compose_facecam(f, 540, 960, box, face_first=True)
    up_face = [y for y in range(960) if (up[y, 270] == (0, 0, 255)).all()]
    up_game = [y for y in range(960) if (up[y, 270] == (40, 160, 40)).all()]
    assert max(up_face) < min(up_game)                                                                 # now the face is above the game


def test_a_very_tall_stack_is_shrunk_to_fit_not_cut():
    f = frame_with_facecam()
    out = _compose_facecam(f, 540, 700, (0, 0, 640, 480))                                              # a short frame: both panels must still fit
    rows = np.where(out.sum(axis=(1, 2)) > 0)[0]
    assert rows.max() < 700 and rows.min() >= 0.10 * 700


class Detector:
    def __init__(self, face):
        self.face = face

    def detect(self, frame):
        h, w = frame.shape[:2]
        k = w / W
        return [Face(self.face.cx * k, self.face.cy * k, self.face.w * k, self.face.h * k)] if self.face else []


def make_video(path, seconds=4):
    f = frame_with_facecam()
    import cv2
    cv2.imwrite(str(path) + ".png", f)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-i", str(path) + ".png", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)


@needs_ffmpeg
def test_the_plan_finds_the_facecam_or_falls_back_to_following_the_player(tmp_path):
    v = tmp_path / "g.mp4"
    make_video(v)
    info = probe(str(v))
    logs = []
    face = Face(cx=130, cy=H - 150, w=110, h=130)
    plan = plan_reframe(str(v), info, 0.0, 3.0, 30, (1080, 1920), "facecam", Detector(face), log=logs.append)
    assert plan.mode == "facecam" and plan.box and plan.face_coverage > 0.9 and any("facecam found" in x for x in logs)
    assert plan_reframe(str(v), info, 0.0, 3.0, 30, (1080, 1920), "facecam_up", Detector(face)).mode == "facecam_up"
    none = plan_reframe(str(v), info, 0.0, 3.0, 30, (1080, 1920), "facecam", Detector(None), log=logs.append)
    assert none.mode == "action" and any("no facecam found" in x and "following the player" in x for x in logs)      # nobody in the corner: follow the player
    assert plan_reframe(str(v), info, 0.0, 3.0, 30, (1080, 1920), "facecam", None).mode == "action"      # no face finder on this computer
    wide = plan_reframe(str(v), info, 0.0, 3.0, 30, (1920, 1080), "facecam", Detector(face))
    assert wide.mode == "letterbox"                                                                      # a wide output has no room to stack panels


def test_the_title_sits_above_both_panels_and_captions_go_on_the_seam_when_the_game_is_on_top():
    for mode in ("facecam", "facecam_up"):
        design, title_all = layout_look(mode, None)
        assert title_all and design["hook_position"] == "top" and "hook_bg" not in design              # plain white words, no box, in the black space
        boxed = layout_look(mode, {"hook_style": "box"})[0]
        assert "hook_bg" not in boxed and "hook_color" not in boxed                                     # the box style is a white box with black words here too
    assert layout_look("facecam", None)[0]["position"] == "middle" and "position" not in layout_look("facecam_up", None)[0]


@needs_ffmpeg
def test_an_exported_clip_has_the_game_above_and_the_face_below(tmp_path):
    v = tmp_path / "g.mp4"
    make_video(v)
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "fc.mp4"
    render_clip(str(v), probe(str(v)), Clip(0.0, 3.0, 50), [], out, work,
                RenderOptions(size=(540, 960), reframe="facecam", hook=False, caption_style="none", ending="off"),
                Detector(Face(cx=130, cy=H - 150, w=110, h=130)), "fc")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    img = np.frombuffer(raw, np.uint8).reshape(960, 540, 3).astype(int)
    green = (np.abs(img - (40, 160, 40)).sum(axis=2) < 60)
    red = (np.abs(img - (0, 0, 255)).sum(axis=2) < 90)
    gy, ry = np.where(green.any(axis=1))[0], np.where(red.mean(axis=1) > 0.6)[0]
    assert len(gy) > 100 and len(ry) > 100 and gy.mean() < ry.mean()                                   # the game panel is above the face panel
    assert red[ry].mean() > 0.8                                                                        # the face panel is the red facecam, edge to edge
    assert img[:80].max() < 20                                                                          # black room at the top for the title


@needs_ffmpeg
def test_the_app_offers_it_and_still_exports_when_there_is_no_face_finder_or_no_facecam(api, video):
    pid = create(api, video, auto_render=False, reframe="facecam")
    api.wait(pid, lambda p: p["status"] == "ready")
    assert api.app.store.get(pid)["export"]["reframe"] == "facecam"
    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [0]})
    p = api.wait(pid, lambda q: q["clips"][0].get("render") in ("done", "error") and q["status"] == "ready", timeout=120)
    assert p["clips"][0]["render"] == "done" and p["clips"][0]["layout"] in ("action", "facecam")      # the test video has no corner face: the player is followed
    assert api.call("POST", f"/api/projects/{pid}/export-settings", {"reframe": "facecam_up"})[1]["export"]["reframe"] == "facecam_up"


def test_a_computer_whose_opencv_cannot_find_faces_falls_back_instead_of_crashing(monkeypatch):
    """This crashed an export with "module 'cv2' has no attribute 'CascadeClassifier'" on a real computer."""
    import cv2
    from wantedclip import pipeline, reframe
    monkeypatch.delattr(cv2, "CascadeClassifier", raising=False)
    monkeypatch.setattr(reframe, "_ensure_yunet", lambda: (_ for _ in ()).throw(RuntimeError("no internet for the YuNet model")))
    logs = []
    assert pipeline.get_detector("auto", logs.append) is None and any("Falling back" in x for x in logs)
    assert pipeline.get_detector("facecam", logs.append) is None


def test_the_box_snaps_to_the_overlays_real_edges_when_there_are_some():
    import cv2
    from wantedclip.reframe import refine_facecam_box
    rng = np.random.default_rng(1)
    frame = (rng.random((H, W, 3)) * 120 + 60).astype(np.uint8)                 # busy "gameplay"
    cv2.GaussianBlur(frame, (0, 0), 3, dst=frame)
    frame[H - 260:H, 0:346] = (120, 60, 30)                                      # the facecam: a flat blue rectangle with a hard edge, 346 x 260
    cv2.circle(frame, (173, H - 125), 70, (150, 190, 235), -1)
    guess = (0, H - 306, 404, H)                                                 # the guess: a little too big
    x0, y0, x1, y1 = refine_facecam_box(frame, guess)
    assert x0 == 0 and y1 == H                                                    # the sides on the screen edge stay put
    assert abs(x1 - 346) <= 6 and abs(y0 - (H - 260)) <= 6                        # the other two sides snap to the real border
    flat = np.full((H, W, 3), 90, np.uint8)
    assert refine_facecam_box(flat, guess) == guess                               # no border to see: the guess stays
    absurd = frame.copy()
    absurd[H - 306:H - 296, :] = 255                                              # a bright line that would make the box silly
    assert 0.66 < (lambda b: (b[3] - b[1]) / (b[2] - b[0]))(refine_facecam_box(absurd, guess)) < 1.2


# ---------------------------------------------------------------- the facecam is not shown twice

def test_the_game_picture_loses_the_corner_the_facecam_sits_in():
    assert game_crop((0, H - 300, 400, H), W, H) == (412, 0, W, H)                    # bottom left, wide: cut the left strip
    assert game_crop((W - 400, H - 300, W, H), W, H) == (0, 0, W - 412, H)            # bottom right: cut the right strip
    assert game_crop((0, 0, 200, 300), W, H) == (212, 0, W, H)                        # a narrow box in the top corner: the strip beside it is cheaper
    assert game_crop((0, 0, 600, 100), W, H) == (0, 112, W, H)                        # a wide, flat box along the top: cutting the top strip is cheaper
    x0, y0, x1, y1 = game_crop((0, H - 300, 400, H), W, H)
    assert x0 % 2 == y0 % 2 == x1 % 2 == y1 % 2 == 0


def test_a_huge_facecam_box_leaves_the_game_picture_whole():
    assert game_crop((0, 0, 700, 520), W, H) == (0, 0, W, H)


def test_the_streamer_is_only_in_the_face_panel_and_the_game_fills_the_room_above_it():
    f = frame_with_facecam()
    box = (0, H - 300, 400, H)
    out = _compose_facecam(f, 540, 960, box)
    face_rows = [y for y in range(960) if (out[y, 270] == (0, 0, 255)).all()]
    assert face_rows
    above = out[:min(face_rows)]
    assert not (above == (0, 0, 255)).all(axis=2).any()                                # no blue (the face box) anywhere in the game panel
    game_rows = np.where(above.sum(axis=(1, 2)) > 0)[0]
    natural = 540 * H / W                                                              # the whole picture, uncropped, would be this tall
    assert len(game_rows) >= 0.8 * natural                                             # cropped and squeezed, and zoomed in to use any room the small face box leaves
    up = _compose_facecam(f, 540, 960, box, face_first=True)
    assert not (up[max(y for y in range(960) if (up[y, 270] == (0, 0, 255)).all()) + 1:] == (0, 0, 255)).all(axis=2).any()   # and the same when the face is on top


def test_a_small_facecam_stretched_across_the_frame_stays_sharper_than_a_plain_enlargement():
    import cv2
    from wantedclip.render import _enlarge
    face = np.full((60, 100, 3), 70, np.uint8)
    face[:, 50:52] = (240, 240, 240)                                                     # a small face-sized picture with one sharp bright line in it
    new = _enlarge(face, (1080, 648))
    old = cv2.resize(face, (1080, 648), interpolation=cv2.INTER_CUBIC)
    assert new.shape == old.shape == (648, 1080, 3)
    edge_new = float(np.abs(np.diff(new.astype(np.int16), axis=1)).max())
    edge_old = float(np.abs(np.diff(old.astype(np.int16), axis=1)).max())
    assert edge_new > edge_old                                                            # the line has a harder edge than with the old enlargement
    assert new.min() >= 0 and new.max() <= 255
    assert _enlarge(np.zeros((200, 300, 3), np.uint8), (150, 100)).shape == (100, 150, 3)  # making something smaller still works
    frame = np.full((720, 1280, 3), 40, np.uint8)
    frame[500:560, 40:140] = face
    assert _compose_facecam(frame, 1080, 1920, (40, 500, 140, 560), False).shape == (1920, 1080, 3)


def test_a_small_facecam_does_not_leave_black_gaps_around_the_picture():
    frame = np.full((720, 1280, 3), 150, np.uint8)
    frame[:, 640:] = 200                                                                 # something to look at on both halves
    frame[540:600, 30:110] = (90, 120, 160)                                              # a small overlay face in the corner, 80x60 px
    box = (30, 540, 110, 600)
    for first in (False, True):
        out = _compose_facecam(frame, 1080, 1920, box, first)
        top, bottom = int(1920 * 0.14), int(1920 * 0.96)
        lit = (out[top:bottom].max(axis=(1, 2)) > 20).mean()
        assert lit > 0.97, lit                                                           # the picture fills the room under the title
        assert out[:int(1920 * 0.13)].max() == 0                                          # and the title's black space is still empty
    big = _compose_facecam(frame, 1080, 1920, (30, 400, 430, 700), False)                # a big facecam fills the room by itself: nothing changes shape
    assert big.shape == (1920, 1080, 3)


def test_the_blurred_background_leaves_no_black_bars_in_the_facecam_layout():
    frame = np.full((720, 1280, 3), 150, np.uint8)
    frame[:, 640:] = 200
    frame[540:600, 30:110] = (90, 120, 160)
    box = (30, 540, 110, 600)
    black = _compose_facecam(frame, 1080, 1920, box, False, "black")
    blur = _compose_facecam(frame, 1080, 1920, box, False, "blur")
    assert (black.max(axis=2) < 10).mean() > 0.1                                           # black above (the title's space) and below the panels
    assert (blur.max(axis=2) < 10).mean() < 0.01                                           # blurred: nothing is black any more
    assert blur.shape == black.shape == (1920, 1080, 3)
    mid = slice(int(1920 * 0.2), int(1920 * 0.6))
    assert np.array_equal(blur[mid], black[mid]) or (blur[mid] != black[mid]).mean() < 0.5   # the pictures themselves are the same ones
