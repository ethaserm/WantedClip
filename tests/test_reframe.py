import numpy as np

from freeopusclip.media import VideoInfo
from freeopusclip.reframe import Face, choose_targets, crop_size, plan_reframe, smooth_path


def test_crop_size_landscape_to_vertical():
    cw, ch = crop_size(1920, 1080, 1080, 1920)
    assert ch == 1080 and cw % 2 == 0 and abs(cw / ch - 9 / 16) < 0.01


def test_crop_size_portrait_source_is_not_cropped_sideways():
    cw, ch = crop_size(720, 1600, 1080, 1920)   # taller than 9:16
    assert cw == 720 and abs(cw / ch - 9 / 16) < 0.01


def test_static_target_does_not_move():
    path = smooth_path([(0, 800.0), (5, 800.0)], 150, 30, 608, 304, 1616)
    assert np.allclose(path, 800.0)


def test_small_drift_inside_dead_zone_is_ignored():
    # 0.1 * crop width drift: below the 0.18 trigger, so the camera holds still
    path = smooth_path([(0, 800.0), (5, 800.0 + 60)], 150, 30, 608, 304, 1616)
    assert np.ptp(path) < 1e-6


def test_large_drift_eases_with_speed_limit():
    path = smooth_path([(0, 800.0), (1, 800.0), (2, 1100.0), (6, 1100.0)], 180, 30, 608, 304, 1616)
    steps = np.abs(np.diff(path))
    assert steps.max() <= 0.035 * 608 + 1e-6
    assert path[-1] > 1000          # it got there
    assert path[40] < path[-1]      # ...gradually, not instantly


def test_far_jump_cuts_instantly():
    path = smooth_path([(0, 400.0), (1.99, 400.0), (2.0, 1400.0), (6, 1400.0)], 180, 30, 608, 304, 1616)
    assert path[59] == 400.0 and path[60] > 1300  # the very frame the subject jumps, the camera cuts


def test_path_stays_inside_bounds():
    path = smooth_path([(0, -500.0), (3, 9999.0)], 90, 30, 608, 304, 1616)
    assert path.min() >= 304 and path.max() <= 1616


def test_no_face_anywhere_gives_centre():
    path = smooth_path([(0, None), (1, None)], 30, 30, 608, 304, 1616, start_centre=960)
    assert np.all(path == 960)


def test_choose_targets_prefers_big_sticky_face_and_groups_close_faces():
    big = Face(600, 400, 200, 240)
    near = Face(850, 420, 160, 200)         # close enough to fit in one window
    far = Face(1700, 400, 170, 200)         # smaller, and too far to include
    (t, c), = choose_targets([(0.0, [big, near, far])], crop_w=608)
    lo, hi = 600 - 100, 850 + 80
    assert abs(c - (lo + hi) / 2) < 1


def test_choose_targets_no_faces_is_none():
    assert choose_targets([(0.0, [])], 608) == [(0.0, None)]


def test_plan_center_without_detector():
    info = VideoInfo("x.mp4", 1920, 1080, 30, 60, True)
    plan = plan_reframe("x.mp4", info, 0, 2, 30, (1080, 1920), "center", None)
    assert plan.mode == "center" and len(plan.x0) == 60
    assert plan.x0[0] == (1920 - plan.cw) // 2


def test_face_mode_without_a_detector_falls_back_to_fit():
    info = VideoInfo("x.mp4", 1920, 1080, 30, 60, True)
    assert plan_reframe("x.mp4", info, 0, 2, 30, (1080, 1920), "auto", None).mode == "fit"


def test_plan_fit_mode():
    info = VideoInfo("x.mp4", 1920, 1080, 30, 60, True)
    assert plan_reframe("x.mp4", info, 0, 2, 30, (1080, 1920), "fit", None).mode == "fit"


def test_a_stalled_model_download_gives_up_instead_of_freezing(monkeypatch, tmp_path):
    import io
    import pytest
    from freeopusclip import reframe

    class Slow(io.BytesIO):
        def read(self, n=-1):
            return b"x" * 10                         # never ends
        def __enter__(self): return self
        def __exit__(self, *a): return False
    t = iter(range(0, 1000, 20))
    monkeypatch.setattr(reframe, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(reframe.urllib.request, "urlopen", lambda *a, **k: Slow())
    monkeypatch.setattr(reframe.time, "time", lambda: next(t))
    with pytest.raises(RuntimeError, match="too long"):
        reframe._ensure_yunet()
