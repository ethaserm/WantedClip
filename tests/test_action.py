"""Picking moments by fast cuts and loud sound (for trailers and gameplay)."""
import shutil
import subprocess

import numpy as np
import pytest

from wantedclip import action
from wantedclip.highlights import Clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def test_speech_rate_and_when_a_video_counts_as_not_talking():
    talk = [{"w": "x", "s": i, "e": i + 0.2} for i in range(120)]            # 2 words a second = 120 a minute
    assert action.speech_rate(talk, 60) == pytest.approx(120)
    assert not action.mostly_silent_of_speech(talk, 60)
    assert action.mostly_silent_of_speech(talk[:5], 120) and action.mostly_silent_of_speech([], 60)


def test_ranks_run_from_zero_to_one():
    r = action._ranks([5, 1, 3, 9])
    assert list(r) == [pytest.approx(2 / 3), 0.0, pytest.approx(1 / 3), 1.0] and len(action._ranks([])) == 0


def synthetic(n=70, hot=(30, 42)):
    loud = [-40.0] * n
    cuts = []
    for t in range(*hot):
        loud[t] = -8.0
        cuts += [t + 0.1, t + 0.6]
    return loud, cuts


def test_the_best_window_is_the_one_with_fast_cuts_and_loud_sound():
    loud, cuts = synthetic()
    wins = action.best_windows(loud, cuts, 70, 10, 14)
    best = max(wins, key=lambda w: w["score"])
    assert 28 <= best["start"] <= 34 and best["end"] - best["start"] == 12 and best["score"] > 0.8
    quiet = [w for w in wins if w["end"] < 25]
    assert quiet and max(w["score"] for w in quiet) < 0.4 and best["cuts"] >= 18
    assert action.best_windows([], [], 0, 10, 14) == [] and action.best_windows([-30.0, -30.0], [], 2, 10, 14) == []


def test_a_silent_stretch_is_not_called_exciting_even_with_cuts():
    loud, cuts = synthetic()
    for t in range(5, 15):
        cuts += [t + 0.2] * 2                                               # lots of cuts, but dead silent
    wins = action.best_windows(loud, cuts, 70, 10, 14)
    assert max(w["score"] for w in wins if w["end"] <= 18) < max(w["score"] for w in wins if 28 <= w["start"] <= 34)


def test_clips_start_on_a_nearby_cut_and_do_not_overlap(tmp_path):
    loud, cuts = synthetic()
    cuts += [29.0, 55.5]
    loud[55:60] = [-9.0] * 5
    clips = action.find_action_clips("unused.mp4", 70, 2, 10, 14, cuts=cuts, loud=loud, log=lambda *_: None)
    assert len(clips) == 2 and all(c.scorer == "action" and c.title.startswith("Action at") and c.hook == "" for c in clips)
    a, b = sorted(clips, key=lambda c: c.start)
    assert a.end <= b.start + 3 and 27 <= a.start <= 33 and "shot changes" in a.reason
    assert all(isinstance(c, Clip) and c.score >= 20 for c in clips)


def test_words_in_the_clip_become_its_title_and_hook():
    loud, cuts = synthetic()
    words = [{"w": w, "s": 31 + i * 0.5, "e": 31.4 + i * 0.5} for i, w in enumerate("Nobody is ready for this trailer today.".split())]
    clip = action.find_action_clips("x", 70, 1, 10, 14, words=words, cuts=cuts, loud=loud, log=lambda *_: None)[0]
    assert clip.title and not clip.title.startswith("Action at")


def make_video(tmp_path, quiet_a=30, hot=12, quiet_b=28):
    """quiet + still, then 12 s of fast colour cuts with loud noise, then quiet + still again."""
    colours = ["red", "blue", "green", "yellow", "white", "magenta"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x203040:s=320x180:r=15:d={quiet_a}"]
    n_cuts = int(hot / 0.5)
    for i in range(n_cuts):
        cmd += ["-f", "lavfi", "-i", f"color=c={colours[i % len(colours)]}:s=320x180:r=15:d=0.5"]
    cmd += ["-f", "lavfi", "-i", f"color=c=0x203040:s=320x180:r=15:d={quiet_b}",
            "-f", "lavfi", "-i", f"sine=frequency=200:d={quiet_a}", "-f", "lavfi", "-i", f"anoisesrc=d={hot}:a=0.6",
            "-f", "lavfi", "-i", f"sine=frequency=200:d={quiet_b}"]
    v = n_cuts + 2
    a = v
    fc = (f"{''.join(f'[{i}:v]' for i in range(v))}concat=n={v}:v=1:a=0[v];"
          f"[{a}:a]volume=0.01[a0];[{a + 1}:a]anull[a1];[{a + 2}:a]volume=0.01[a2];[a0][a1][a2]concat=n=3:v=0:a=1[a]")
    out = tmp_path / "action.mp4"
    subprocess.run(cmd + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)
    return out


@needs_ffmpeg
def test_it_finds_the_exciting_stretch_in_a_real_video(tmp_path):
    video = make_video(tmp_path)
    cuts = action.cut_times(str(video))
    assert len(cuts) >= 12 and all(28.5 <= c <= 43 for c in cuts)               # shot changes only where the colours flip
    loud = action.loudness_per_second(str(video), 70)
    assert 68 <= len(loud) <= 72 and np.mean(loud[32:40]) > np.mean(loud[5:25]) + 15
    clips = action.find_action_clips(str(video), 70, 1, 10, 14, log=lambda *_: None)
    assert len(clips) == 1 and 27 <= clips[0].start <= 33 and clips[0].end <= 46 and clips[0].scorer == "action"


def test_movement_on_screen_picks_the_chase_in_one_long_shot():
    loud = [-30.0] * 90                                  # same loudness everywhere, and no cuts at all (gameplay)
    motion = [0.5] * 40 + [9.0] * 14 + [0.5] * 36        # a chase from 40 s to 54 s
    wins = action.best_windows(loud, [], 90, 10, 14, motion)
    best = max(wins, key=lambda w: w["score"])
    assert 36 <= best["start"] <= 44 and best["move"] > 0.8
    assert "movement" in action._reason(best, 12)


@needs_ffmpeg
def test_motion_is_read_from_a_real_video_and_cuts_do_not_count(tmp_path):
    out = tmp_path / "move.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x203040:s=320x180:r=15:d=15",
                    "-f", "lavfi", "-i", "testsrc2=s=320x180:r=15:d=15", "-f", "lavfi", "-i", "color=c=0x203040:s=320x180:r=15:d=15",
                    "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    m = action.motion_per_second(str(out), 45)
    assert 43 <= len(m) <= 46 and np.mean(m[18:28]) > 3 * max(0.05, np.mean(m[3:12])) and np.mean(m[33:43]) < np.mean(m[18:28]) / 3


# ---------------------------------------------------------------- through the app and the pipeline

from test_gui import api, create  # noqa: E402,F401  (the app fixture lives in test_gui.py)

from wantedclip import pipeline  # noqa: E402
from wantedclip.pipeline import process, resolve_pick  # noqa: E402


def test_the_automatic_choice_follows_how_much_is_said():
    talk = [{"w": "x", "s": i, "e": i + 0.2} for i in range(120)]
    assert resolve_pick("auto", [], 60) is True and resolve_pick("auto", talk[:3], 600) is True
    assert resolve_pick("auto", talk, 60) is False and resolve_pick("text", [], 60) is False and resolve_pick("action", talk, 60) is True


@needs_ffmpeg
def test_a_video_with_no_speech_at_all_is_clipped_by_action(api, tmp_path, monkeypatch):
    video = make_video(tmp_path)
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 70.0, "model": "base", "words": []})
    pid = create(api, video, auto_render=False, n=1, length="short", llm="none")             # 10-30 s clips
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"), timeout=120)
    assert p["status"] == "ready", p.get("error")
    c = p["clips"][0]
    assert c["scorer"] == "action" and 28 <= c["start"] <= 34 and c["end"] <= 46 and "shot changes" in c["reason"]
    assert c["end"] - c["start"] >= 10
    assert p["settings"]["pick"] == "auto"


@needs_ffmpeg
def test_choosing_words_on_a_silent_video_says_so(api, tmp_path, monkeypatch):
    video = make_video(tmp_path)
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 70.0, "model": "base", "words": []})
    pid = create(api, video, auto_render=False, n=1, pick="text")
    p = api.wait(pid, lambda p: p["status"] in ("ready", "error"), timeout=120)
    assert p["status"] == "error" and "No speech" in p["error"]


@needs_ffmpeg
def test_find_more_on_a_silent_video_also_looks_for_action(api, tmp_path, monkeypatch):
    video = make_video(tmp_path)
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 70.0, "model": "base", "words": []})
    pid = create(api, video, auto_render=False, n=1, length="short", llm="none")
    api.wait(pid, lambda p: p["status"] == "ready", timeout=120)
    api.call("POST", f"/api/projects/{pid}/find-more", {"n": 1})
    p = api.wait(pid, lambda p: p["status"] == "ready" and len(p["clips"]) >= 1, timeout=120)
    assert all(c["scorer"] == "action" for c in p["clips"])


@needs_ffmpeg
def test_command_line_pick_flag(tmp_path, monkeypatch):
    import json
    video = make_video(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    st = video.stat()
    (out / "transcript.json").write_text(json.dumps({"language": "en", "duration": 70, "model": "small", "words": [],
                                                     "source": {"size": st.st_size, "mtime": int(st.st_mtime)}, "requested_language": None}))
    res = process(str(video), str(out), n=1, min_s=10, max_s=14, llm_provider="none", dry_run=True, pick="action", log=lambda *_: None)
    assert res and res[0]["scorer"] == "action" and 26 <= res[0]["start"] <= 34


def test_dead_air_before_and_after_the_action_is_trimmed_but_not_below_the_minimum():
    loud, cuts = synthetic()
    s, e = action.trim_dead_air(23.0, 43.0, loud, cuts, 10)
    assert 29 <= s <= 31 and 41 <= e <= 43 and e - s >= 10                      # the quiet lead-in is gone
    s, e = action.trim_dead_air(23.0, 43.0, loud, cuts, 19)
    assert e - s >= 19                                                          # it would not shrink below the minimum length
    assert action.trim_dead_air(0.0, 12.0, [], [], 5) == (0.0, 12.0)


# ---------------------------------------------------------------- camera follows the action (no faces)

@needs_ffmpeg
def test_the_crop_follows_movement_when_there_is_no_face(tmp_path):
    from wantedclip.media import probe
    from wantedclip.reframe import plan_reframe, sample_motion_focus
    out = tmp_path / "box.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=15:d=8",
                    "-f", "lavfi", "-i", "color=c=white:s=40x40:r=15:d=8",
                    "-filter_complex", "[0][1]overlay=x='250+15*sin(t*7)':y='70+10*cos(t*5)'", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    info = probe(str(out))
    focus = sample_motion_focus(str(out), info, 0.0, 8.0, "x")
    known = [c for _, c in focus if c is not None]
    assert len(known) >= 20 and np.mean(known) > 190                      # the right side, not the middle (160)
    plan = plan_reframe(str(out), info, 0.0, 8.0, 15, (1080, 1920), "action", None, log=lambda *_: None)
    assert plan.mode == "action" and np.mean(plan.x0[30:]) > 120          # a centred crop would start at about 110
    still = tmp_path / "still.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x305070:s=320x180:r=15:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(still)], check=True)
    calm = plan_reframe(str(still), probe(str(still)), 0.0, 4.0, 15, (1080, 1920), "action", None, log=lambda *_: None)
    assert abs(float(calm.x0.mean()) - (320 - calm.cw) / 2) < 3             # nothing moves: it stays in the middle
    player = plan_reframe(str(out), info, 0.0, 8.0, 15, (1080, 1920), "player", None, log=lambda *_: None)
    centred = (320 - player.cw) / 2
    assert player.mode == "action" and centred - 5 < np.mean(player.x0[30:]) < np.mean(plan.x0[30:])       # "follow the player" stays closer to the middle than "follow the action"
    assert abs(np.mean(player.x0[30:]) - centred) < 0.5 * abs(np.mean(plan.x0[30:]) - centred) + 3
