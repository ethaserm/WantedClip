"""End-to-end: real ffmpeg, fake transcript (so no Whisper model download is needed)."""
import json
import shutil
import subprocess

import pytest
from conftest import make_words

from freeopusclip.media import ffmpeg_has_filter, probe
from freeopusclip.pipeline import process

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _setup(tmp_path, secs=14):
    video = tmp_path / "in.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={secs}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    out = tmp_path / "out"
    out.mkdir()
    st = video.stat()
    (out / "transcript.json").write_text(json.dumps({
        "language": "en", "duration": secs, "model": "small", "words": make_words(secs - 1),
        "source": {"size": st.st_size, "mtime": int(st.st_mtime)}, "requested_language": None,
    }))
    return video, out


@pytest.mark.parametrize("mode", ["center", "fit"])
def test_pipeline_renders_vertical_captioned_clip(tmp_path, mode):
    video, out = _setup(tmp_path)
    res = process(str(video), str(out), n=1, min_s=6, max_s=12, llm_provider="none",
                  reframe=mode, size=(270, 480), log=lambda *_: None)
    assert len(res) == 1 and res[0]["layout"] == mode
    info = probe(str(out / res[0]["file"]))
    assert (info.width, info.height) == (270, 480)
    assert info.has_audio
    assert abs(info.duration - (res[0]["end"] - res[0]["start"])) < 0.3
    if ffmpeg_has_filter("ass"):
        assert (out / ".work" / "clip_01.ass").read_text().count("Dialogue:") > 5
    assert (out / "highlights.json").exists() and (out / "clips.json").exists()


def test_dry_run_only_picks_clips(tmp_path):
    video, out = _setup(tmp_path)
    res = process(str(video), str(out), n=2, min_s=5, max_s=8, llm_provider="none",
                  dry_run=True, log=lambda *_: None)
    assert res and not list(out.glob("*.mp4"))
    assert json.loads((out / "highlights.json").read_text())["clips"]


def test_hand_edited_highlights_are_respected(tmp_path):
    video, out = _setup(tmp_path)
    kw = dict(n=1, min_s=5, max_s=8, llm_provider="none", dry_run=True, log=lambda *_: None)
    process(str(video), str(out), **kw)
    path = out / "highlights.json"
    data = json.loads(path.read_text())
    data["clips"][0].update(start=1.0, end=6.0, title="mine")
    path.write_text(json.dumps(data))
    res = process(str(video), str(out), **kw)
    assert res[0]["title"] == "mine" and res[0]["start"] == 1.0


def test_both_layouts_gives_a_second_whole_screen_copy_of_every_clip(tmp_path):
    video, out = _setup(tmp_path)
    res = process(str(video), str(out), n=2, min_s=5, max_s=7, llm_provider="none", reframe="center",
                  size=(270, 480), both_layouts=True, log=lambda *_: None)
    assert res
    for r in res:
        main, whole = out / r["file"], out / r["whole_screen_file"]
        assert main.is_file() and whole.is_file() and main != whole and whole.parent.name == "whole-screen"
        assert (probe(str(whole)).width, probe(str(whole)).height) == (270, 480) == (probe(str(main)).width, probe(str(main)).height)
        assert whole.stat().st_size != main.stat().st_size                              # really a different picture
    import json
    saved = json.loads((out / "clips.json").read_text())
    assert all("whole_screen_file" in c for c in saved)


def test_without_the_flag_there_is_no_second_copy(tmp_path):
    video, out = _setup(tmp_path)
    res = process(str(video), str(out), n=1, min_s=5, max_s=7, llm_provider="none", reframe="center",
                  size=(270, 480), log=lambda *_: None)
    assert "whole_screen_file" not in res[0] and not (out / "whole-screen").exists()
