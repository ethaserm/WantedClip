"""Audio polish: even out the volume, background music that ducks under speech (real ffmpeg)."""
import re
import shutil
import subprocess

import pytest

from freeopusclip.highlights import Clip
from freeopusclip.media import probe
from freeopusclip.render import RenderOptions, _audio_graph, render_clip

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


WORDS = [W(f"w{i}", i * 0.5, i * 0.5 + 0.4) for i in range(10)]


def _make(tmp_path, name, freq, af=None, secs=10, with_video=True):
    """A test file with a steady tone (optionally shaped by an audio filter)."""
    f = tmp_path / name
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if with_video:
        cmd += ["-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={secs}"]
    cmd += ["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}"]
    if af:
        cmd += ["-af", af]
    cmd += (["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"] if with_video else ["-c:a", "libmp3lame"]) + [str(f)]
    subprocess.run(cmd, check=True)
    return f


BANDS = {   # steep filters (three in a row) so a loud tone at one pitch doesn't leak into the measurement of another
    "music": "highpass=f=2500,highpass=f=2500,highpass=f=2500,",       # the music is a 4 kHz tone
    "speech": "lowpass=f=700,lowpass=f=700,lowpass=f=700,",            # the "speech" is a 300 Hz tone
}


def _loudness(path, start=None, dur=None, band=None):
    """Integrated loudness (LUFS) of a stretch of a file, optionally only the music or only the speech."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats"]
    if start is not None:
        cmd += ["-ss", str(start), "-t", str(dur)]
    af = BANDS.get(band, "") + "ebur128"
    out = subprocess.run(cmd + ["-i", str(path), "-af", af, "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", out)
    return float(m[-1]) if m and m[-1] != "-inf" else -120.0


def _render(tmp_path, src, name, **opts):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    kw = dict(size=(180, 320), reframe="center", hook=False, caption_style="none")
    kw.update(opts)
    out = tmp_path / f"{name}.mp4"
    render_clip(str(src), probe(str(src)), Clip(0.0, 10.0, 50), WORDS, out, work, RenderOptions(**kw), None, name)
    return out


def test_graph_is_only_built_when_something_needs_it():
    p = [(0.0, 10.0)]
    assert _audio_graph(p, 0.0, False, True, False, None, 10.0) is None            # nothing to do: copy the sound as is
    assert _audio_graph(p, 0.0, False, False, True, None, 10.0) is None            # no sound at all, nothing to even out
    g = _audio_graph(p, 0.0, False, True, True, None, 10.0)
    assert "loudnorm" in g and g.endswith("[aout]") and "[2:a:0]" not in g
    g = _audio_graph(p, 0.0, False, True, False, 20, 10.0)
    assert "[2:a:0]" in g and "sidechaincompress" in g and "volume=0.200" in g
    assert "sidechaincompress" not in _audio_graph(p, 0.0, False, False, False, 20, 10.0)   # no speech to duck for


def test_quiet_audio_is_brought_up_to_a_normal_level(tmp_path):
    quiet = _make(tmp_path, "quiet.mp4", 300, "volume=0.03")
    plain = _render(tmp_path, quiet, "plain")
    even = _render(tmp_path, quiet, "even", normalize=True)
    assert _loudness(plain) < -28
    assert -17 < _loudness(even) < -11                                              # about -14 LUFS
    assert abs(probe(str(even)).duration - 10.0) < 0.35 and probe(str(even)).has_audio


def test_loud_audio_is_brought_down_too(tmp_path):
    loud = _make(tmp_path, "loud.mp4", 300, "volume=7")
    assert _loudness(_render(tmp_path, loud, "loud_plain")) > -10
    assert -17 < _loudness(_render(tmp_path, loud, "loud_even", normalize=True)) < -11


def test_background_music_is_mixed_in_and_ducks_while_someone_talks(tmp_path):
    # speech (300 Hz) only in the first 5 seconds; the music track is 4000 Hz and shorter than the clip
    talk = _make(tmp_path, "talk.mp4", 300, "volume='if(lt(t,5),2,0)':eval=frame")
    music = _make(tmp_path, "music.mp3", 4000, "volume=0.5", secs=4, with_video=False)
    without = _render(tmp_path, talk, "nomusic")
    with_music = _render(tmp_path, talk, "music", music=str(music), music_volume=30)
    assert _loudness(without, 5.5, 4, band="music") < -60                              # no music before
    during = _loudness(with_music, 0.5, 4, band="music")                               # music under the speech
    after = _loudness(with_music, 5.7, 4, band="music")                                # music alone (it loops: it is shorter)
    assert after > -45 and during > -60                                             # the music is really there, all the way
    assert after > during + 8                                                       # ducked while talking, back up after
    assert _loudness(with_music, 0.5, 4, band="speech") > -30                            # the speech itself is still there
    info = probe(str(with_music))
    assert abs(info.duration - 10.0) < 0.4 and info.has_audio


def test_music_on_a_clip_with_no_sound_and_with_tightening(tmp_path):
    silent = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)], check=True)
    music = _make(tmp_path, "m.mp3", 4000, "volume=0.5", secs=12, with_video=False)
    out = _render(tmp_path, silent, "silentmusic", music=str(music), music_volume=40)
    assert probe(str(out)).has_audio and _loudness(out, 1, 6, band="music") > -40

    talk = _make(tmp_path, "talk2.mp4", 300, "volume=0.4")
    gappy = [W("a", 0.5, 1.0), W("b", 1.1, 1.6), W("c", 6.5, 7.0), W("d", 7.1, 7.6)]
    work = tmp_path / "work2"
    work.mkdir()
    out = tmp_path / "tight_music.mp4"
    r = render_clip(str(talk), probe(str(talk)), Clip(0.0, 10.0, 50), gappy, out, work,
                    RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none",
                                  tighten="tight", normalize=True, music=str(music), music_volume=25), None, "tm")
    info = probe(str(out))
    assert r.removed > 3 and abs(info.duration - (10.0 - r.removed)) < 0.4 and info.has_audio


def test_a_missing_music_file_is_ignored_not_fatal(tmp_path):
    talk = _make(tmp_path, "t.mp4", 300, "volume=0.4")
    out = _render(tmp_path, talk, "ghost", music=str(tmp_path / "gone.mp3"))
    assert probe(str(out)).has_audio
