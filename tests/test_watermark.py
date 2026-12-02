"""The animated name mark: on every export, off only with the owner's key."""
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from conftest import REAL_WATERMARK_ACTIVE
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)
from wantedclip import captions, watermark as wm
from wantedclip.highlights import Clip
from wantedclip.media import ffmpeg_has_filter, probe
from wantedclip.render import RenderOptions, render_clip

needs_libass = pytest.mark.skipif(subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0 or not ffmpeg_has_filter("ass"),
                                  reason="ffmpeg with libass not installed")


@pytest.fixture
def real_check(monkeypatch, tmp_path):
    monkeypatch.setattr(wm, "active", REAL_WATERMARK_ACTIVE)
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


def test_the_curves_are_the_real_css_ones():
    out = wm.bezier(*wm.EASE_OUT)
    ys = [out(x / 20) for x in range(21)]
    assert ys[0] == 0.0 and ys[-1] == 1.0 and ys == sorted(ys)                    # starts at 0, ends at 1, never goes backwards
    assert out(0.1) > 0.3 and out(0.5) > 0.9                                        # a strong ease-out: most of the move happens at once
    inout = wm.bezier(*wm.EASE_IN_OUT)
    ys = [inout(x / 20) for x in range(21)]
    assert ys == sorted(ys) and inout(0.25) < 0.25 and inout(0.75) > 0.75           # slow start, fast middle, slow finish


def _seconds(stamp: str) -> float:
    h, m, rest = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest)


def test_the_animation_arrives_from_nearly_there_and_never_from_nothing():
    lines = wm.dialogue_lines(30.0)
    first = lines[0]
    assert first.startswith("Dialogue: 5,0:00:00.50,0:00:05.26,Mark,,0,0,0,,")
    assert "\\fscx94\\fscy94" in first and "scale(0" not in first and "\\fscx0" not in first      # from 94%, never from zero
    for line in lines:
        for letter in wm.WATERMARK_TEXT:
            assert f"}}{letter}" in line
        assert line.count("\\alpha&HFF&") >= len(wm.WATERMARK_TEXT)                         # every letter starts clear ...
        assert f"\\alpha&H{wm.REST_ALPHA:02X}&)" in line and "\\1c&H" in line               # ... settles at 85% opaque, the light travels across ...
        assert line.rstrip().count("\\t(") > 100 and line.count("{") == line.count("}")
        assert re.findall(r"\\alpha(&H[0-9A-F]{2}&)\)", line.split("}W")[1] if "}W" in line else line)[-1] == "&HFF&"       # ... and ends clear again: it leaves
    assert len(lines) == 6                                                                  # in 30 seconds the whole thing plays 6 times
    spans = [(_seconds(x.split(",")[1]), _seconds(x.split(",")[2])) for x in lines]
    assert all(b[0] - a[0] == pytest.approx(wm.CYCLE, abs=0.02) for a, b in zip(spans, spans[1:]))     # a new round every 5.4 s
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:])) and spans[-1][1] <= 30.0               # with a short empty moment between rounds
    assert wm.dialogue_lines(1.0) == [] and len(wm.dialogue_lines(3.0)) == 1                     # too short: nothing; a short clip: one round, cut at the end
    assert _seconds(wm.dialogue_lines(3.0)[0].split(",")[2]) == 3.0
    assert len(wm.dialogue_lines(300.0)) > 50 and wm.dialogue_line(12.0).count("Dialogue:") == 2


def test_it_is_a_little_bigger_than_it_was():
    size = int(wm.style_line((1080, 1920)).split(",")[2])
    assert size == wm.SIZE == 62 and wm.SIZE > 50                                    # it was 50
    assert int(wm.style_line((540, 960)).split(",")[2]) == 31


def test_the_mark_is_written_into_the_subtitle_file_only_when_asked():
    ass = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial", watermark=True)
    assert "Style: Mark," in ass and "Dialogue: 5," in ass and ass.index("Style: Mark,") < ass.index("[Events]")
    plain = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial")
    assert "Mark" not in plain


def test_it_is_on_unless_the_owners_key_is_there(real_check, monkeypatch):
    assert wm.active() is True
    (real_check / wm.KEY_FILE).write_text("some other word")
    assert wm.active() is True                                                      # a wrong word does nothing
    (real_check / wm.KEY_FILE).write_text("")
    assert wm.active() is True
    monkeypatch.setattr(wm, "KEY_HASH", wm.fingerprint("owner-word"))                  # the real code is only in the owner's head
    (real_check / wm.KEY_FILE).write_text("owner-word\r\n")
    assert wm.active() is False
    (real_check / wm.KEY_FILE).unlink()
    assert wm.active() is True


def test_the_code_holds_only_a_slow_fingerprint_so_the_zip_can_be_shared():
    root = Path(__file__).resolve().parent.parent
    assert re.fullmatch(r"[0-9a-f]{64}", wm.KEY_HASH) and re.fullmatch(r"[0-9a-f]{32}", wm.KEY_SALT) and wm.KEY_ROUNDS >= 100_000
    names = {f.name for f in root.glob("*.bat")}
    assert {"Watermark On.bat", "Licence.bat"} <= names and not any("off" in n.lower() and "watermark" in n.lower() for n in names)
    on = (root / "Watermark On.bat").read_bytes()
    assert b"\r\n" in on and b"watermark.key" in on and b"del " in on
    lic = (root / "Licence.bat").read_bytes()
    assert b"\r\n" in lic and b"set /p CODE=" in lic and b"echo %CODE%" in lic and b"wantedclip.watermark" in lic       # it asks for the code: none is inside
    for f in list(root.glob("*.bat")) + list((root / "wantedclip").rglob("*.py")):
        data = f.read_bytes()
        assert b"watermark.key" not in data or f.name in ("Licence.bat", "Watermark On.bat", "watermark.py"), f"{f.name} must not write the key"


def test_the_licence_code_is_nowhere_in_the_files():
    """Anything shaped like a code (four, four, four letters or digits) in a file of the app must not BE the code."""
    root = Path(__file__).resolve().parent.parent
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=root).stdout.splitlines()
    shape = re.compile(r"\b[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}\b", re.I)
    checked = 0
    for f in files:
        if f.startswith(".claude/") or f.endswith((".png", ".ico", ".svg", ".webp", ".jpg", ".zip", ".woff2")):
            continue
        try:
            text = (root / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for candidate in set(shape.findall(text)):
            checked += 1
            assert not wm._is_the_code(candidate, wm.KEY_SALT, wm.KEY_ROUNDS, wm.KEY_HASH), f"the licence code is written in {f}"
    assert checked < 200


def test_the_code_is_typed_by_hand_so_capitals_dashes_and_spaces_do_not_matter():
    assert wm.normalise(" ABCD-efgh 1234 ") == "abcdefgh1234" and wm.normalise("") == "" and wm.normalise(None) == ""
    assert wm.fingerprint("abcd-efgh-2345") == wm.fingerprint("ABCD EFGH 2345") == wm.fingerprint("abcdefgh2345")
    assert wm.fingerprint("abcd-efgh-2345") != wm.fingerprint("abcd-efgh-2346")


def test_the_status_command_the_licence_file_uses_says_on_without_a_code(tmp_path):
    env = {**os.environ, "WANTEDCLIP_HOME": str(tmp_path), "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
    assert subprocess.run([sys.executable, "-m", "wantedclip.watermark"], capture_output=True, text=True, env=env).stdout.strip() == "The watermark is ON."
    (tmp_path / "watermark.key").write_text("some-wrong-guess\r\n")
    assert subprocess.run([sys.executable, "-m", "wantedclip.watermark"], capture_output=True, text=True, env=env).stdout.strip() == "The watermark is ON."


@needs_libass
def test_a_real_export_carries_the_mark_in_the_corner_and_the_owner_can_turn_it_off(real_check, monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x101820:size=640x360:rate=30:duration=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=10", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    work = tmp_path / "w"
    work.mkdir()

    def frame(path, t):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "540x960", "-"],
                             capture_output=True).stdout
        return np.frombuffer(raw, dtype=np.uint8).reshape(960, 540).astype(float)

    def render(name):
        out = tmp_path / f"{name}.mp4"
        render_clip(str(video), probe(str(video)), Clip(0.0, 10.0, 50), [], out, work,
                    RenderOptions(size=(540, 960), reframe="center", hook=False, caption_style="none", ending="off"), None, name)
        return out
    marked = render("marked")
    monkeypatch.setattr(wm, "KEY_HASH", wm.fingerprint("owner-word"))
    (real_check / wm.KEY_FILE).write_text("owner-word")
    bare = render("bare")
    a, b = frame(marked, 2.0), frame(bare, 2.0)
    corner = (slice(int(960 * 0.15), int(960 * 0.26)), slice(int(540 * 0.45), 540))             # top right, below the phone's top bar
    assert np.abs(a[corner] - b[corner]).max() > 60 and (a[corner] > 150).sum() > 200               # bright letters are there
    rest = (slice(int(960 * 0.35), 960), slice(0, 540))
    assert np.abs(a[rest] - b[rest]).max() < 3                                                       # and nothing else changed
    assert np.abs(frame(marked, 0.1)[corner] - frame(bare, 0.1)[corner]).max() < 30                  # at the very start it has not arrived yet
    assert np.abs(frame(marked, 5.5)[corner] - frame(bare, 5.5)[corner]).max() < 30                  # it has left again ...
    again = np.abs(frame(marked, 7.6)[corner] - frame(bare, 7.6)[corner])
    assert again.max() > 60 and (frame(marked, 7.6)[corner] > 150).sum() > 200                       # ... and it is back for the next round


def test_you_type_what_it_says_and_it_shows_whatever_the_licence_says(monkeypatch):
    assert wm.clean_text("  @Wanted   Level<b>{x}\\ ") == "@Wanted Levelbx" and wm.clean_text(None) == "" and wm.clean_text("x" * 99) == "x" * wm.MAX_TEXT
    monkeypatch.setattr(wm, "active", lambda: True)                                          # no licence: the app's own name unless you typed something
    assert wm.effective(None, None) == ("WantedClip", "top-right")
    assert wm.effective("@Me", "bottom-left") == ("@Me", "bottom-left")
    assert wm.effective("   ", "nonsense") == ("WantedClip", "top-right")
    monkeypatch.setattr(wm, "active", lambda: False)                                         # the owner's licence: no mark of the app's own ...
    assert wm.effective(None, "top-left") == ("", "top-left")
    assert wm.effective("@Me", "top-left") == ("@Me", "top-left")                          # ... but a mark you typed yourself is still yours


def test_the_typed_words_and_the_corner_are_in_the_subtitle_file():
    ass = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial", watermark=True, mark_text="@Me", mark_pos="bottom-left")
    shown = [re.sub(r"\{[^}]*\}", "", line.split(",", 9)[-1]) for line in ass.splitlines() if line.startswith("Dialogue: 5,")]
    assert shown and set(shown) == {"@Me"}                                                   # every round of the animation says what you typed
    style = next(line for line in ass.splitlines() if line.startswith("Style: Mark,")).split(",")
    assert style[18] == "1"                                                                  # bottom left (ASS alignment 1)
    default = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial", watermark=True)
    assert "Style: Mark," in default and set(re.sub(r"\{[^}]*\}", "", line.split(",", 9)[-1]) for line in default.splitlines() if line.startswith("Dialogue: 5,")) == {"WantedClip"}


def test_the_watermark_is_saved_once_for_everything_and_makes_exported_clips_out_of_date(api):
    from wantedclip.gui.store import render_signature
    code, got, _ = api.call("POST", "/api/settings", {"watermark_text": "  @Wanted<>Level ", "watermark_pos": "bottom-left"})
    assert code == 200 and got["watermark_text"] == "@WantedLevel" and got["watermark_pos"] == "bottom-left"
    assert api.call("POST", "/api/settings", {"watermark_pos": "the moon"})[1]["watermark_pos"] == "bottom-left"       # a corner that does not exist is ignored
    clip, export = {"start": 1.0, "end": 20.0, "hook": "x"}, {"caption_style": "pop", "reframe": "facecam", "res": "1080", "hook": True}
    a = render_signature(clip, export, None, "", ("@WantedLevel", "bottom-left"))
    assert a != render_signature(clip, export, None, "", ("@WantedLevel", "top-right")) != render_signature(clip, export, None, "", ("Other", "top-right"))
    assert render_signature(clip, export, None, "", ("", "top-right")) == render_signature(clip, export, None, "", ("", "bottom-left"))      # no words: no mark, so the corner changes nothing
    assert api.call("POST", "/api/settings", {"watermark_text": ""})[1]["watermark_text"] == ""                          # empty = back to the app's own mark


def test_the_mark_can_sit_anywhere_in_the_picture_and_not_only_in_a_corner():
    assert wm.clean_pos("top-left") == "top-left" and wm.clean_pos("35.55, 80") == "35.5,80" and wm.clean_pos("0,100") == "0,100"
    assert wm.clean_pos("150,3") is None and wm.clean_pos("-1,3") is None and wm.clean_pos("middle") is None and wm.clean_pos(None) is None and wm.clean_pos("1,2,3") is None
    assert wm.free_xy("10,90") == (10.0, 90.0) and wm.free_xy("top-left") is None and wm.free_xy("nonsense") is None
    assert wm.effective("@Me", "25,60") == ("@Me", "25,60") and wm.effective("@Me", "nonsense") == ("@Me", "top-right")
    corner = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial", watermark=True, mark_text="@Me", mark_pos="top-left")
    free = captions.build_ass([], 10.0, (1080, 1920), "pop", "Arial", watermark=True, mark_text="@Me", mark_pos="25,60")
    assert "\\pos(" not in corner and "\\an5\\pos(270,1152)" in free                              # the middle of the words goes to 25% across and 60% down
    assert all("\\an5\\pos(270,1152)" in ln for ln in free.splitlines() if ln.startswith("Dialogue: 5,"))


def test_a_mark_placed_anywhere_is_saved_and_makes_exported_clips_out_of_date(api):
    from wantedclip.gui.store import render_signature
    code, got, _ = api.call("POST", "/api/settings", {"watermark_text": "@Me", "watermark_pos": "25.25,60"})
    assert code == 200 and got["watermark_pos"] == "25.2,60" or got["watermark_pos"] == "25.3,60"
    assert api.call("POST", "/api/settings", {"watermark_pos": "150,3"})[1]["watermark_pos"] in ("25.2,60", "25.3,60")        # a place outside the picture is ignored
    assert api.call("POST", "/api/settings", {"watermark_pos": "bottom-left"})[1]["watermark_pos"] == "bottom-left"           # a corner again
    clip, export = {"start": 1.0, "end": 20.0, "hook": "x"}, {"caption_style": "pop", "reframe": "facecam", "res": "1080", "hook": True}
    a, b = render_signature(clip, export, None, "", ("@Me", "top-right")), render_signature(clip, export, None, "", ("@Me", "25,60"))
    assert a != b != render_signature(clip, export, None, "", ("@Me", "26,60"))


def test_a_code_made_for_one_person_turns_their_watermark_off_and_removing_it_turns_it_back_on(real_check, monkeypatch):
    monkeypatch.setattr(wm, "KEY_HASH", wm.fingerprint("owner-word"))
    code, line = wm.new_code("Tom")
    assert re.fullmatch(r"WC-[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code) and line.strip().startswith('("Tom", "') and wm.fingerprint(code) in line
    other_code, _ = wm.new_code("Ann")
    assert code != other_code
    monkeypatch.setattr(wm, "GUEST_CODES", (("Tom", wm.fingerprint(code)), ("Ann", wm.fingerprint(other_code))))
    (real_check / wm.KEY_FILE).write_text(code.lower().replace("-", " ") + "\n")             # typed by hand: capitals, dashes and spaces do not matter
    assert wm.has_friend_code() is True and wm.active() is False
    (real_check / wm.KEY_FILE).write_text("owner-word\n")                                      # the owner's own code still works
    assert wm.active() is False
    (real_check / wm.KEY_FILE).write_text(code)
    monkeypatch.setattr(wm, "GUEST_CODES", (("Ann", wm.fingerprint(other_code)),))            # Tom's line is taken out and a new version is released
    assert wm.has_friend_code() is False and wm.active() is True                              # his watermark is back on; Ann's code still works
    (real_check / wm.KEY_FILE).write_text(other_code)
    assert wm.active() is False


def test_the_command_that_makes_a_code_prints_it_and_the_line_to_add(tmp_path):
    import subprocess
    import sys
    root = Path(__file__).resolve().parent.parent
    out = subprocess.run([sys.executable, "-m", "wantedclip.watermark", "--new-code", "Tom"], capture_output=True, text=True, cwd=str(root)).stdout
    code = re.search(r"WC-[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", out)[0]
    assert "GUEST_CODES" in out and wm.fingerprint(code) in out and wm.KEY_HASH not in out           # the fingerprint is printed, never the owner's


def test_a_switched_off_code_stops_working_and_the_owners_new_code_still_does(real_check, monkeypatch, tmp_path):
    from wantedclip import revoked
    shared, shared_fp = "the-shared-word", wm.fingerprint("the-shared-word")
    monkeypatch.setattr(wm, "KEY_HASH", wm.fingerprint("owner-new-code"))
    monkeypatch.setattr(wm, "GUEST_CODES", (("Tom", shared_fp),))
    (real_check / wm.KEY_FILE).write_text(shared)
    assert wm.active() is False                                                           # it works while it is a code
    monkeypatch.setattr(wm, "REVOKED", (shared_fp,))                                      # the owner switches it off in a new version
    assert wm.active() is True and wm.code_was_switched_off() is True                     # the mark is back, and the page can say why
    (real_check / wm.KEY_FILE).write_text("owner-new-code")
    assert wm.active() is False and wm.code_was_switched_off() is False                   # the owner's own code is not touched


def test_a_code_can_be_switched_off_from_the_internet_list_without_a_new_version(real_check, monkeypatch, tmp_path):
    from wantedclip import revoked
    monkeypatch.setattr(wm, "KEY_HASH", wm.fingerprint("shared-word"))
    (real_check / wm.KEY_FILE).write_text("shared-word")
    monkeypatch.setattr(revoked, "cache_file", lambda: tmp_path / "revoked.json")
    revoked._cache.update(at=0.0, hashes=frozenset())
    assert wm.active() is False
    body = ('{"revoked": ["%s", "not a hash", 5]}' % wm.fingerprint("shared-word")).encode()

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return body
    assert revoked.fetch(opener=lambda req, timeout=0: Reply()) is True
    revoked._cache.update(at=0.0)
    assert wm.active() is True and wm.code_was_switched_off() is True                     # cut off at once, and kept for when there is no internet
    assert revoked.parse('{"revoked": ["%s", "x"]}' % ("a" * 64)) == frozenset(["a" * 64]) and revoked.parse("nonsense") == frozenset()
    assert revoked.fetch(opener=lambda req, timeout=0: (_ for _ in ()).throw(OSError("offline"))) is False       # no internet: the copy on this computer stays
    revoked._cache.update(at=0.0)
    assert wm.active() is True


def test_the_real_old_shared_code_is_on_the_switched_off_list_in_the_code_and_on_the_website():
    import json
    root = Path(__file__).resolve().parent.parent
    old = "313fc65bcab52fa179bc5e6d88dfe7e3279bcd2b235908d901274c9e670e2597"
    assert old in wm.REVOKED and wm.KEY_HASH != old                                        # the first shared code is off, and the owner has a different one
    assert old in json.loads((root / "docs" / "revoked.json").read_text(encoding="utf-8"))["revoked"]
