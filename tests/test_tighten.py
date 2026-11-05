import pytest

from freeopusclip.tighten import (LEVELS, MAX_PIECES, is_filler, kept_seconds, plan_segments,
                                  words_on_cut_timeline)


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


def test_only_hesitation_sounds_count_as_fillers():
    assert all(is_filler(W(t, 0, 1)) for t in ("um", "Uh,", "ERM", "hmm...", "umm"))
    assert not any(is_filler(W(t, 0, 1)) for t in ("like", "ah", "umbrella", "hum", "you", "mum"))


def test_off_and_unknown_levels_change_nothing():
    words = [W("hi", 1, 1.3), W("there", 5, 5.3)]
    assert plan_segments(words, 0, 8, "off") == [(0, 8)] and plan_segments(words, 0, 8, "bogus") == [(0, 8)]
    assert plan_segments([], 0, 8, "natural") == [(0, 8)]                 # nothing said: leave it alone


def test_a_long_pause_is_shortened_but_speech_is_untouched():
    words = [W("hello", 0.2, 0.6), W("there", 0.7, 1.0), W("friend", 4.0, 4.4), W("ok", 4.5, 4.8)]
    pieces = plan_segments(words, 0, 5.0, "natural", fps=30)
    assert len(pieces) == 2
    assert pieces[0][1] >= 1.0 + 0.15 and pieces[1][0] <= 4.0 - 0.15       # air left on both sides of the cut
    assert kept_seconds(pieces) < 5.0 - 2.0                                  # about 3 s of dead air gone
    for w in words:                                                          # every word fully inside a kept piece
        assert any(a <= w["s"] and w["e"] <= b for a, b in pieces)


def test_short_pauses_are_left_alone():
    words = [W("a", 0.1, 0.4), W("b", 0.8, 1.1), W("c", 1.5, 1.8)]
    assert plan_segments(words, 0, 2.0, "natural") == [(0, 2.0)]


def test_tight_cuts_more_than_natural():
    words = [W("a", 0.1, 0.4), W("b", 1.2, 1.5), W("c", 2.4, 2.7), W("d", 3.6, 3.9)]
    natural = kept_seconds(plan_segments(words, 0, 4.0, "natural"))
    tight = kept_seconds(plan_segments(words, 0, 4.0, "tight"))
    assert tight < natural <= 4.0 and tight < 3.2


def test_filler_sounds_are_cut_out_even_when_the_gap_is_short():
    words = [W("so", 0.1, 0.5), W("um", 0.6, 1.1), W("I", 1.2, 1.4), W("think", 1.5, 1.9)]
    pieces = plan_segments(words, 0, 2.0, "natural", fps=30)
    assert len(pieces) == 2
    gap = (pieces[0][1], pieces[1][0])
    assert gap[0] <= 0.6 + 0.001 and gap[1] >= 1.1 - 0.001              # the whole "um" falls in the cut
    assert gap[1] - gap[0] >= 0.4


def test_leading_and_trailing_silence_is_trimmed():
    words = [W("start", 2.0, 2.4), W("end", 2.5, 2.9)]
    (a, b), = plan_segments(words, 0, 6.0, "natural", fps=30)
    assert 1.5 < a <= 1.85 and 3.0 <= b < 3.4


def test_pieces_are_on_the_frame_grid_and_in_order():
    words = [W(f"w{i}", i * 1.9, i * 1.9 + 0.3) for i in range(8)]
    pieces = plan_segments(words, 0.37, 14.0, "tight", fps=30)
    assert len(pieces) > 3
    for (a, b), (c, d) in zip(pieces, pieces[1:]):
        assert b < c and a < b
    for a, b in pieces:
        assert abs(((a - 0.37) * 30) - round((a - 0.37) * 30)) < 1e-6
        assert abs(((b - 0.37) * 30) - round((b - 0.37) * 30)) < 1e-6


def test_never_more_pieces_than_the_limit():
    words = [W(f"w{i}", i * 2.0, i * 2.0 + 0.2) for i in range(200)]
    pieces = plan_segments(words, 0, 400.0, "tight", fps=30)
    assert 2 <= len(pieces) <= MAX_PIECES


def test_captions_follow_the_shortened_timeline_and_drop_fillers():
    words = [W("so", 0.1, 0.5), W("um", 0.6, 1.1), W("I", 1.2, 1.4), W("think", 1.5, 1.9),
             W("later", 6.0, 6.4)]
    pieces = [(0.0, 0.57), (1.14, 2.0), (5.9, 6.5)]
    out = words_on_cut_timeline(words, pieces)
    assert [w["w"] for w in out] == ["so", "I", "think", "later"]
    assert out[0]["s"] == pytest.approx(0.1)
    assert out[1]["s"] == pytest.approx(0.57 + (1.2 - 1.14))               # "I" lands right after the cut
    assert out[3]["s"] == pytest.approx(0.57 + 0.86 + 0.1)
    times = [(w["s"], w["e"]) for w in out]
    assert all(e > s for s, e in times) and times == sorted(times)
    total = kept_seconds(pieces)
    assert all(e <= total + 1e-9 for _, e in times)


def test_a_word_straddling_a_cut_is_not_duplicated():
    words = [W("straddle", 1.0, 2.0)]
    pieces = [(0.0, 1.5), (1.5, 3.0)]                                       # 50 / 50: must appear exactly once
    assert len(words_on_cut_timeline(words, pieces)) == 1
    assert words_on_cut_timeline(words, [(0.0, 1.1), (3.0, 4.0)]) == []     # almost all of it is cut away


def test_levels_are_sane():
    for max_pause, side in LEVELS.values():
        assert max_pause > 2 * side


# ---------------------------------------------------------------- rendering (real ffmpeg)

import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

from freeopusclip.highlights import Clip  # noqa: E402
from freeopusclip.media import ffmpeg_has_filter, probe  # noqa: E402
from freeopusclip.render import RenderOptions, render_clip  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

# 12 s of video; speech with an "um" (3.1-3.6) and a 4 second silence (4.9-8.9)
SPEECH = [W("so", 1.0, 1.4), W("here", 1.5, 1.9), W("is", 2.0, 2.3), W("the", 2.4, 2.7), W("thing", 2.8, 3.1),
          W("um", 3.2, 3.7), W("people", 3.8, 4.3), W("forget", 4.4, 4.9),
          W("sleep", 8.9, 9.3), W("matters", 9.4, 9.9), W("most.", 10.0, 10.5)]


def _video(tmp_path, secs=12):
    f = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


def _stream_durations(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(out)["streams"]}


@needs_ffmpeg
def test_render_with_tightening_is_shorter_and_stays_in_sync(tmp_path):
    video = _video(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    info = probe(str(video))
    clip = Clip(0.0, 12.0, 80, title="Sleep", hook="")
    kw = dict(size=(270, 480), reframe="center", hook=False, captions_available=ffmpeg_has_filter("ass"))

    plain = render_clip(str(video), info, clip, SPEECH, tmp_path / "plain.mp4", work, RenderOptions(**kw), None, "plain")
    assert plain.removed == 0 and abs(probe(str(tmp_path / "plain.mp4")).duration - 12.0) < 0.3

    cut = render_clip(str(video), info, clip, SPEECH, tmp_path / "cut.mp4", work,
                      RenderOptions(tighten="natural", **kw), None, "cut")
    out = probe(str(tmp_path / "cut.mp4"))
    assert 4.5 < cut.removed < 9.0 and out.has_audio and (out.width, out.height) == (270, 480)
    assert abs(out.duration - (12.0 - cut.removed)) < 0.35                      # as long as the plan says
    d = _stream_durations(tmp_path / "cut.mp4")
    assert abs(d["video"] - d["audio"]) < 0.15                                  # picture and sound stay together

    if ffmpeg_has_filter("ass"):
        ass = (work / "cut.ass").read_text()
        assert "PEOPLE" in ass and "UM" not in ass.replace("MOMENT", "")        # the filler is gone from the captions
        events = [ln for ln in ass.splitlines() if ln.startswith("Dialogue") and ",Cap," in ln]
        last_end = events[-1].split(",")[2]
        h, m, s = last_end.split(":")
        assert int(h) * 3600 + int(m) * 60 + float(s) <= out.duration + 0.05    # captions end inside the video


@needs_ffmpeg
def test_tightening_a_clip_with_no_audio_and_with_nothing_to_cut(tmp_path):
    silent = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=12",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)], check=True)
    work = tmp_path / "work"
    work.mkdir()
    info = probe(str(silent))
    assert not info.has_audio
    r = render_clip(str(silent), info, Clip(0.0, 12.0, 50), SPEECH, tmp_path / "s.mp4", work,
                    RenderOptions(size=(270, 480), reframe="center", tighten="tight", hook=False), None, "s")
    assert r.removed > 4 and not probe(str(tmp_path / "s.mp4")).has_audio

    steady = [W(f"w{i}", i * 0.4, i * 0.4 + 0.3) for i in range(28)]           # no gaps at all
    video = _video(tmp_path)
    r = render_clip(str(video), probe(str(video)), Clip(0.0, 11.0, 50), steady, tmp_path / "n.mp4", work,
                    RenderOptions(size=(270, 480), reframe="center", tighten="natural", hook=False), None, "n")
    assert r.removed == 0 and abs(probe(str(tmp_path / "n.mp4")).duration - 11.0) < 0.3


@needs_ffmpeg
def test_every_output_frame_comes_from_the_moment_the_plan_says(tmp_path):
    """The source's brightness grows with time, so a frame's brightness tells where it came from."""
    import numpy as np
    video = tmp_path / "ramp.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "color=size=320x180:rate=30:duration=12,geq=lum='16+200*T/12':cb=128:cr=128",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
                    "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    work = tmp_path / "work"
    work.mkdir()
    pieces = plan_segments(SPEECH, 0.0, 12.0, "natural", 30)
    assert len(pieces) == 3
    r = render_clip(str(video), probe(str(video)), Clip(0.0, 12.0, 50), SPEECH, tmp_path / "o.mp4", work,
                    RenderOptions(size=(160, 90), reframe="center", tighten="natural", hook=False,
                                  caption_style="none"), None, "o")
    assert r.removed > 4
    offsets, total = [], 0.0
    for a, b in pieces:
        offsets.append((total, a))
        total += b - a
    def luma_at(path, t):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                              "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return float(np.frombuffer(raw, np.uint8).mean())

    for out_t in (0.2, 1.0, 2.2, 2.6, 3.4, 4.5, 5.3):
        start_out, start_src = [o for o in offsets if o[0] <= out_t][-1]
        expected = start_src + (out_t - start_out)
        # brightness rises about 19 levels per second, so 2.5 levels is about 0.13 s (a few frames of seek slack)
        assert abs(luma_at(tmp_path / "o.mp4", out_t) - luma_at(video, expected)) < 2.5, (out_t, expected)
    # and a frame from a wrong moment really would be caught
    assert abs(luma_at(tmp_path / "o.mp4", 0.2) - luma_at(video, 0.2)) > 8
