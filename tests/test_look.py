"""Colour looks and fades on exported clips."""
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from wantedclip.gui.server import clean_options, export_from
from wantedclip.gui.store import DEFAULTS, render_signature
from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import GRADE_FILTERS, RenderOptions, _finish_filters, _with_audio_fade, render_clip
from wantedclip.presets import FADES, GRADES

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _video(tmp_path, colour="red", secs=6):
    f = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:size=320x180:rate=30:duration={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=300:duration={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


def _frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                         capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def _render(tmp_path, name, **kw):
    video = _video(tmp_path)
    work = tmp_path / "w"
    work.mkdir(exist_ok=True)
    out = tmp_path / f"{name}.mp4"
    render_clip(str(video), probe(str(video)), Clip(0.0, 6.0, 50), [], out, work,
                RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none", **kw), None, name)
    return out


def test_every_look_has_a_filter_and_the_chain_orders_look_captions_fade():
    assert set(GRADES) - {"off"} == set(GRADE_FILTERS) and FADES == ("off", "on")
    assert _finish_filters("off", False, 10, None) is None
    chain = _finish_filters("warm", True, 10, "ass=x.ass")
    assert chain.index("colorbalance") < chain.index("ass=x.ass") < chain.index("fade=t=in")        # captions fade with the picture
    assert _finish_filters("nonsense", False, 10, None) is None
    assert _finish_filters("off", True, 0.5, None) is None                                          # too short to fade


def test_the_sound_graph_gets_a_fade_only_when_asked():
    assert _with_audio_fade(None, True, False, 10) is None
    assert _with_audio_fade("[1:a:0]anull[aout]", True, False, 10) == "[1:a:0]anull[aout]"
    g = _with_audio_fade("[1:a:0]anull[aout]", True, True, 10)
    assert g.startswith("[1:a:0]anull[afin];[afin]afade=t=in") and g.endswith("[aout]") and g.count("[aout]") == 1
    assert _with_audio_fade(None, True, True, 10) == "[1:a:0]afade=t=in:st=0:d=0.50,afade=t=out:st=9.50:d=0.50[aout]"
    assert _with_audio_fade(None, False, True, 10) is None                                          # no sound, nothing to fade


@needs_ffmpeg
def test_black_and_white_removes_the_colour_and_off_keeps_it(tmp_path):
    plain, bw = _frame(_render(tmp_path, "plain"), 2.0), _frame(_render(tmp_path, "bw", grade="bw"), 2.0)
    assert plain[:, :, 2].mean() - plain[:, :, 0].mean() > 100                    # red stays red
    assert np.ptp(bw.reshape(-1, 3).mean(axis=0)) < 8                             # grey: all three channels alike


@needs_ffmpeg
def test_fade_goes_in_from_black_and_out_to_black_with_sound_kept(tmp_path):
    out = _render(tmp_path, "fade", fade="on")
    assert _frame(out, 0.0).mean() < 25 and _frame(out, 3.0).mean() > 60 and _frame(out, 5.9).mean() < 40
    probe_out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True).stdout
    assert "aac" in probe_out
    plain = _render(tmp_path, "nofade")
    assert _frame(plain, 0.0).mean() > 60                                         # without the fade the first frame is the picture


def test_settings_for_the_look_are_saved_checked_and_part_of_the_signature():
    base = dict(DEFAULTS)
    assert base["grade"] == "off" and base["fade"] == "off"
    got = clean_options({"grade": "cinematic", "fade": "on"}, base)
    assert got["grade"] == "cinematic" and got["fade"] == "on"
    bad = clean_options({"grade": "rainbow", "fade": "sometimes"}, base)
    assert bad["grade"] == "off" and bad["fade"] == "off"
    exp = export_from(got)
    assert exp["grade"] == "cinematic" and exp["fade"] == "on"
    clip = {"start": 1, "end": 5, "hook": ""}
    assert render_signature(clip, export_from(base)) != render_signature(clip, exp)               # a new look means the clip is re-rendered
    assert render_signature(clip, export_from(base)) == render_signature(clip, export_from(dict(base, grade="off", fade="off")))


def test_disguise_mode_is_shipped_and_wired_into_the_page():
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static"
    assert "/static/disguise.js" in (static / "index.html").read_text(encoding="utf-8")
    js = (static / "disguise.js").read_text(encoding="utf-8")
    assert "foc_disguise" in js and "altKey" in js
    assert "html[data-disguise]" in (static / "style.css").read_text(encoding="utf-8")
    assert "Disguise mode" in (static / "app.js").read_text(encoding="utf-8")


def test_the_backup_download_site_is_offered_when_a_link_fails_and_batch_files_keep_windows_line_endings():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    js = (root / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "BACKUP_SITE = 'https://ytdown.com/'" in js and "backupButtons(p.source_url)" in js and "backupButtons(it.url)" in js
    assert "rel: 'noopener'" in js
    for bat in root.glob("*.bat"):
        data = bat.read_bytes()
        assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b""), f"{bat.name} must use Windows line endings"


# ---------------------------------------------------------------- endings: end card text and loop

def test_end_effects_dim_for_the_card_and_blend_back_to_the_first_frame():
    import numpy as np
    from wantedclip import render
    first = np.full((20, 10, 3), 200, np.uint8)
    frame = np.full((20, 10, 3), 100, np.uint8)
    n, fps = 90, 30
    assert render.end_effects(frame, 10, n, fps, True, True, first)[0, 0, 0] == 100            # middle: untouched
    dimmed = render.end_effects(frame, n - 30, n, fps, True, False, first)[0, 0, 0]
    assert 70 < dimmed < 100 and render.end_effects(frame, n - 1, n, fps, True, False, first)[0, 0, 0] == 50
    last = render.end_effects(frame, n - 1, n, fps, False, True, first)                         # the final frame IS the first frame
    assert (last == first).all()
    assert render.end_card_frames(60, 30) == 0 and render.loop_frames(60, 30) == 0            # a 2-second clip gets no ending


def test_the_end_card_text_is_added_to_the_subtitles_for_the_last_seconds():
    from wantedclip.captions import build_ass
    ass = build_ass([], 20.0, (1080, 1920), end_text="Full trailer on the channel", end_seconds=2.0)
    line = [ln for ln in ass.splitlines() if ",End," in ln and ln.startswith("Dialogue")][0]
    assert "Full trailer on the channel" in line and "0:00:18.00" in line
    assert "Full trailer" not in build_ass([], 2.0, (1080, 1920), end_text="Full trailer on the channel")   # too short: skipped


@needs_ffmpeg
def test_there_is_no_end_card_any_more_and_the_loop_still_blends_back_to_the_first_frame(tmp_path):
    video = tmp_path / "rb.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:size=320x180:rate=30:duration=4",
                    "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=30:duration=4", "-f", "lavfi", "-i", "sine=frequency=300:duration=8",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(video)], check=True)
    work = tmp_path / "w"
    work.mkdir()

    def render(name, ending):
        out = tmp_path / f"{name}.mp4"
        render_clip(str(video), probe(str(video)), Clip(0.0, 8.0, 50), [], out, work,
                    RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none", ending=ending,
                                  end_text="Full trailer on the channel"), None, name)
        return out
    plain, card, loop = render("plain", "off"), render("card", "card"), render("loop", "loop")
    b, g, r = _frame(plain, 7.9).reshape(-1, 3).mean(axis=0)
    assert b > 150 and r < 60                                                    # the clip ends on blue
    assert abs(float(_frame(card, 7.7).mean()) - float(_frame(plain, 7.7).mean())) < 3     # asking for an end card changes nothing: it is gone
    assert abs(float(_frame(card, 3.0).mean()) - float(_frame(plain, 3.0).mean())) < 3
    lb, lg, lr = _frame(loop, 7.95).reshape(-1, 3).mean(axis=0)
    assert lr > 150 and lb < 80                                                  # the last frame is the first frame (red)
    assert abs(probe(str(loop)).duration - probe(str(plain)).duration) < 0.15   # the length does not change


def test_the_end_card_is_gone_from_the_settings_and_old_choices_become_the_loop_or_nothing():
    base = dict(DEFAULTS)
    assert base["ending"] == "loop" and base["end_text"] == ""
    got = clean_options({"ending": "card", "end_text": "  Part 2 soon\n\n "}, base)
    assert got["ending"] == "off" and got["end_text"] == ""                       # an old "end card" setting is nothing, its words are never kept
    assert clean_options({"ending": "both", "end_text": "x"}, base)["ending"] == "loop"
    assert clean_options({"ending": "sparkles"}, base)["ending"] == "loop"
    clip = {"start": 0, "end": 10, "title": "t", "hook": "h"}
    off = export_from(dict(base, ending="off"))
    assert render_signature(clip, export_from(base)) != render_signature(clip, off)
    assert render_signature(clip, export_from(dict(base, ending="both", end_text="A"))) == render_signature(clip, export_from(dict(base, ending="loop", end_text="B")))
    assert render_signature(clip, export_from(dict(base, ending="card"))) == render_signature(clip, off)
    assert "end_text" not in render_signature(clip, export_from(dict(base, ending="both", end_text="A")))


def test_saved_settings_from_before_lose_the_end_card_too(tmp_path):
    from wantedclip.gui.store import Store
    store = Store(tmp_path)
    (tmp_path / "settings.json").write_text('{"ending": "both", "end_text": "Full trailer on the channel"}', encoding="utf-8")
    s = store.settings()
    assert s["ending"] == "loop" and s["end_text"] == ""
    (tmp_path / "settings.json").write_text('{"ending": "card", "end_text": "Full trailer on the channel"}', encoding="utf-8")
    assert store.settings()["ending"] == "off" and store.settings()["end_text"] == ""


# ---------------------------------------------------------------- the video's name as the on-screen title

def test_the_video_name_is_cleaned_into_a_short_on_screen_title():
    from wantedclip.titles import video_label
    assert video_label("Grand Theft Auto VI Trailer 1") == "GTA VI Trailer 1"
    assert video_label("Grand Theft Auto VI Trailer 2 | Rockstar Games [Official 4K]") == "GTA VI Trailer 2"
    assert video_label("GTA_6_gameplay_leak.mp4") == "GTA 6 gameplay leak"
    assert video_label("Video from link") == "" and video_label("Untitled video") == "" and video_label("") == ""
    long = video_label("The Most Insane Police Chase Ever Recorded In Any Video Game Of All Time Part One")
    assert 0 < len(long) <= 32 and not long.endswith(" ")


def test_the_video_name_replaces_the_hook_for_the_whole_clip_and_is_part_of_the_signature():
    from wantedclip.gui.store import screen_title
    base = dict(DEFAULTS)
    assert base["title_mode"] == "video" and screen_title(export_from(base), "Grand Theft Auto VI Trailer 1") == "GTA VI Trailer 1"
    assert screen_title(export_from(dict(base, title_mode="hook")), "Grand Theft Auto VI Trailer 1") == ""
    assert clean_options({"title_mode": "banana"}, base)["title_mode"] == "video"
    clip = {"start": 0, "end": 10, "title": "t", "hook": "h"}
    exp = export_from(base)
    assert render_signature(clip, exp, None, "GTA VI Trailer 1") != render_signature(clip, exp, None, "GTA VI Trailer 2")
    assert render_signature(clip, exp, None, "") == render_signature(clip, exp)


@needs_ffmpeg
def test_the_video_name_stays_on_screen_for_the_whole_clip(tmp_path):
    video = _video(tmp_path, colour="0x203040")
    work = tmp_path / "w"
    work.mkdir()

    def render(name, **kw):
        out = tmp_path / f"{name}.mp4"
        render_clip(str(video), probe(str(video)), Clip(0.0, 6.0, 50, hook="Cops unite"), [], out, work,
                    RenderOptions(size=(360, 640), reframe="center", hook=True, caption_style="none", design={"hook_style": "box"}, **kw), None, name)
        return out
    named = render("named", title_text="GTA VI Trailer 1")
    hooked = render("hooked")
    top = lambda f: float(f[:150].mean())            # the title sits in the top quarter   # noqa: E731
    assert abs(top(_frame(named, 5.0)) - top(_frame(named, 1.0))) < 3 and abs(top(_frame(named, 5.0)) - top(_frame(hooked, 5.0))) > 8
    assert abs(top(_frame(hooked, 5.0)) - top(_frame(hooked, 1.0))) > 8             # the plain hook is gone after 3 seconds


def test_every_launcher_that_needs_python_finds_a_suitable_one_first():
    """A friend with Python 3.15 got 'ResolutionImpossible ... onnxruntime' and then a crash: the launchers must pick a Python the parts exist for."""
    import re
    root = Path(__file__).resolve().parent.parent
    finder = (root / "find_python.bat").read_bytes().decode()
    assert "py -%%V" in finder and "3.12" in finder and "winget install -e --id Python.Python.3.12" in finder and "PYTHON_MANAGER_AUTOMATIC_INSTALL=false" in finder
    assert "py install 3.12" in finder and 'print(12345)' in finder and '"%%A"=="12345"' in finder      # judged by what it prints: the manager's "py" can exit 0 on "No runtime installed"
    assert "errorlevel" not in finder.split(":detect")[1].split("if defined PY exit")[0]                  # no exit-code checks while looking for a Python
    assert b"\r\n" in (root / "find_python.bat").read_bytes()
    for name in ["Start WantedClip.bat", "Auto Clip.bat", "Stream Clip.bat", "Live Stream Clip.bat", "Update Downloader.bat", "Update WantedClip.bat", "Enable GPU.bat"]:
        text = (root / name).read_bytes().decode()
        assert 'call "%~dp0find_python.bat"' in text, name
        assert not re.search(r"(?m)^\s*python\s", text) and not re.search(r"where python", text), f"{name} still runs a bare python"
        assert "%PY%" in text, name
    start = (root / "Start WantedClip.bat").read_bytes().decode()
    assert start.count("import faster_whisper, cv2, yt_dlp_ejs") == 2            # checked again after the install: no crash on a half-finished setup


def test_a_laptop_with_no_javascript_helper_gets_one_by_itself():
    """A laptop (Windows ARM, or one where pip could not add deno) showed "no JavaScript runtime": the start file now fetches the portable helper."""
    root = Path(__file__).resolve().parent.parent
    start = (root / "Start WantedClip.bat").read_bytes().decode()
    assert "have_js_runtime" in start and 'call "%~dp0Install Download Helper.bat"' in start and 'set "FOC_AUTO=1"' in start
    assert start.index("have_js_runtime") < start.index("wantedclip.gui %FOC_ARGS%")                    # before the app opens, not after
    helper = (root / "Install Download Helper.bat").read_bytes().decode()
    assert "win-arm64" in helper and "win-x64" in helper and "SHA256" in helper                  # both kinds of Windows laptop, checksum-verified
    assert 'if "%FOC_AUTO%"=="" pause' in helper and "\r\npause\r\n" not in helper             # it does not stop and wait when the start file runs it
    update = (root / "Update Downloader.bat").read_bytes().decode()
    assert "have_js_runtime" in update and 'call "%~dp0Install Download Helper.bat"' in update
