"""Colour looks and fades on exported clips."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from freeopusclip.gui.server import clean_options, export_from
from freeopusclip.gui.store import DEFAULTS, render_signature
from freeopusclip.highlights import Clip
from freeopusclip.media import probe
from freeopusclip.render import GRADE_FILTERS, RenderOptions, _finish_filters, _with_audio_fade, render_clip
from freeopusclip.presets import FADES, GRADES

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
    static = Path(__file__).resolve().parent.parent / "freeopusclip" / "gui" / "static"
    assert "/static/disguise.js" in (static / "index.html").read_text(encoding="utf-8")
    js = (static / "disguise.js").read_text(encoding="utf-8")
    assert "foc_disguise" in js and "altKey" in js
    assert "html[data-disguise]" in (static / "style.css").read_text(encoding="utf-8")
    assert "Disguise mode" in (static / "app.js").read_text(encoding="utf-8")


def test_the_backup_download_site_is_offered_when_a_link_fails_and_batch_files_keep_windows_line_endings():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    js = (root / "freeopusclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "BACKUP_SITE = 'https://ytdown.com/'" in js and "backupButtons(p.source_url)" in js and "backupButtons(it.url)" in js
    assert "rel: 'noopener'" in js
    for bat in root.glob("*.bat"):
        data = bat.read_bytes()
        assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b""), f"{bat.name} must use Windows line endings"
