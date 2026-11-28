"""Text in the video editor that looks like the words on the app's own clips: white or yellow capitals with a thick black edge and a shadow.
By hand (four buttons, a Shadow and an All capitals switch) and by the AI helper (the "look" it can ask for)."""
import re
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from wantedclip import editchat, editdoc, editoverlay, editrender
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
W, H = 1080, 1920
JS = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")

STATE = {"duration": 20, "playhead": 4.5, "format": "vertical", "res": "1080", "fit": "blur", "clips": [{"name": "Intro", "start": 0, "length": 20}],
         "overlays": [{"index": 0, "kind": "text", "text": "HELLO", "start": 1, "end": 4}, {"index": 1, "kind": "image", "start": 2, "end": 5}], "sounds": [], "songs": [], "captions": None}


def ops_of(raw):
    return editchat.clean_ops(raw, editchat.clean_state(STATE))


# ---------------------------------------------------------------- the document and the subtitle file

def test_shadow_and_capitals_are_kept_for_text_and_default_to_off():
    got = editdoc.clean_overlays([{"kind": "text", "text": "a", "shadow": True, "upper": True}, {"kind": "text", "text": "b"}, {"kind": "text", "text": "c", "shadow": "yes", "upper": 1}], {})
    assert [(o["shadow"], o["upper"]) for o in got] == [(True, True), (False, False), (False, False)]            # only a real true counts


def test_the_subtitle_file_has_the_shadow_and_the_capitals():
    doc = editdoc.new_doc("x")
    doc["overlays"] = editdoc.clean_overlays([{"kind": "text", "text": "boom", "size": 6.5, "shadow": True, "upper": True, "start": 0, "end": 2},
                                              {"kind": "text", "text": "boom", "size": 6.5, "start": 0, "end": 2}], {})
    pop, plain = [ln for ln in editoverlay.build_ass(doc, (W, H)).splitlines() if ln.startswith("Dialogue:")]
    px = round(H * 0.065)
    assert f"\\shad{round(px * 0.035)}" in pop and "\\4a&H80&" in pop and pop.endswith("}BOOM")                       # a soft shadow, in capitals
    assert "\\shad0" in plain and plain.endswith("}boom")                                                              # the old text is drawn as it was


def test_the_four_looks_are_the_buttons_on_the_screen():
    """The Text tab's buttons and the looks the AI can ask for are the same four, with the same numbers."""
    assert list(editdoc.TEXT_LOOKS) == ["pop", "pop_yellow", "action", "name"]
    buttons = dict(re.findall(r"\['(Pop|Pop yellow|Action|Name)', \{ \.\.\.POP, ([^}]*) \}\]", JS))
    assert set(buttons) == {"Pop", "Pop yellow", "Action", "Name"}
    for button, look in (("Pop", "pop"), ("Pop yellow", "pop_yellow"), ("Action", "action"), ("Name", "name")):
        want, mine = editdoc.TEXT_LOOKS[look], buttons[button]
        assert f"size: {want['size']:g}" in mine
        assert ("y: " in mine) == ("y" in want) and (f"y: {want['y']:g}" in mine if "y" in want else True)
        assert (f"color: '{want['color']}'" in mine) == (want["color"] != "#FFFFFF")                                   # white is the base look; yellow is said out loud
        assert ("upper: false" in mine) == (want["upper"] is False) and ("anim: 'none'" in mine) == (want["anim"] == "none")
    base = re.search(r"const POP = \{([^}]*)\}", JS).group(1)
    assert "color: '#FFFFFF'" in base and "outline: '#000000'" in base and "shadow: true" in base and "upper: true" in base and "anim: 'pop'" in base
    for look in editdoc.TEXT_LOOKS.values():                                                                           # every look is a text the server accepts as it is
        o = editdoc.clean_overlays([{"kind": "text", "text": "x", **look}], {})[0]
        assert o["shadow"] is look["shadow"] and o["upper"] is look["upper"] and o["color"] == look["color"] and o["outline"] == "#000000"


# ---------------------------------------------------------------- the AI helper

def test_the_ai_can_ask_for_a_look_and_what_it_also_says_wins():
    got = ops_of([{"op": "add_text", "text": "*pushes*", "start": 5, "length": 1.5, "look": "action"},
                  {"op": "add_text", "text": "this", "look": "pop_yellow", "size": 9, "x": 30},
                  {"op": "add_text", "text": "Typical Gamer", "look": "name", "length": 4},
                  {"op": "add_text", "text": "plain words", "shadow": True, "upper": True, "look": "no_such_look"}])
    action, yellow, name, plain = got
    assert (action["color"], action["shadow"], action["upper"], action["size"], action["y"], action["anim"]) == ("#FFFFFF", True, True, 8.0, 40.0, "pop") and action["text"] == "*pushes*"
    assert yellow["color"] == "#FFE600" and yellow["size"] == 9 and yellow["x"] == 30 and yellow["shadow"] is True              # its own size wins; the rest is the look
    assert (name["upper"], name["y"], name["size"], name["anim"], name["length"]) == (False, 9.0, 4.5, "none", 4)
    assert "look" not in plain and plain["shadow"] is True and plain["upper"] is True and "color" not in plain                  # an unknown look is just ignored
    changed = ops_of([{"op": "set_overlay", "index": 0, "look": "pop"}, {"op": "set_overlay", "index": 1, "look": "pop"}, {"op": "set_overlay", "index": 0, "shadow": "yes"}])
    assert len(changed) == 1 and changed[0]["index"] == 0 and changed[0]["color"] == "#FFFFFF" and changed[0]["upper"] is True       # a picture has no look; a word that is not a real true is dropped


def test_the_ai_is_told_about_the_looks():
    prompt = editchat.system_prompt(editchat.clean_state(STATE))
    assert '"look"' in prompt and all(name in prompt for name in editdoc.TEXT_LOOKS) and "*PUSHES*" in prompt and '"shadow"' in prompt and '"upper"' in prompt


# ---------------------------------------------------------------- the export

@needs_ffmpeg
def test_the_pop_look_is_drawn_with_capitals_a_black_edge_and_a_shadow(tmp_path):
    src = tmp_path / "grey.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x8a8a8a:s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=frequency=300:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(src)], check=True)
    doc = editdoc.new_doc("t")
    info = probe(str(src))
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "grey", src, owned=False, duration=info.duration, width=info.width, height=info.height, fps=info.fps, audio=True)
    doc["main"] = [editdoc.piece_for(doc, "m000001")]
    doc["overlays"] = editdoc.clean_overlays([
        {"kind": "text", "text": "boom", "size": 7, "x": 50, "y": 25, "anim": "none", "start": 0, "end": 3, **{k: v for k, v in editdoc.TEXT_LOOKS["pop"].items() if k not in ("size", "anim")}},
        {"kind": "text", "text": "boom", "size": 7, "x": 50, "y": 70, "anim": "none", "start": 0, "end": 3, "color": "#FFFFFF", "outline": "", "bg": ""}], doc["media"])
    out = editrender.export(doc, tmp_path / "r.mp4", notes=[])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    f = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)

    def band(y):
        part = f[int(H * (y - 0.06)):int(H * (y + 0.06)), :]
        white, dark = part.min(axis=2) > 235, part.max(axis=2) < 40
        cols = np.where(white.any(axis=0))[0]
        return (int(cols.max() - cols.min()) if cols.size else 0), float(dark.mean())
    pop_w, pop_dark = band(0.25)
    plain_w, plain_dark = band(0.70)
    assert pop_w > plain_w * 1.05                                                                                      # BOOM in capitals is wider than boom
    assert pop_dark > 0.01 and plain_dark == 0.0                                                                       # a thick black edge (and shadow) only on the pop text
