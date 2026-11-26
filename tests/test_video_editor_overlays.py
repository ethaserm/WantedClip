"""Text and pictures on top of the video editor's timeline: the document, the subtitle file for the text, and the export."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from wantedclip import editdoc, editoverlay, editrender
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
W, H = 1080, 1920


def black_doc(tmp_path, seconds=6):
    src = tmp_path / "black.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s=640x360:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=frequency=300:d={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    red = tmp_path / "red.png"
    cv2.imwrite(str(red), np.full((200, 400, 4), (0, 0, 255, 255), np.uint8))                    # a red sticker
    doc = editdoc.new_doc("t")
    info = probe(str(src))
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "black", src, owned=False, duration=info.duration, width=info.width, height=info.height, fps=info.fps, audio=True)
    doc["media"]["m000002"] = editdoc.media_entry("m000002", "red", red, owned=True, duration=0, width=400, height=200, fps=0, audio=False, kind="image")
    doc["main"] = [editdoc.piece_for(doc, "m000001")]
    return doc


def frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def red_share(f, x0, x1, y0, y1):
    part = f[int(H * y0):int(H * y1), int(W * x0):int(W * x1)]
    return float(((part[:, :, 2] > 190) & (part[:, :, 1] < 70) & (part[:, :, 0] < 70)).mean())


# ---------------------------------------------------------------- the document

def test_overlays_are_cleaned_like_everything_else_from_the_browser():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "p.png", "/secret/p.png", owned=True, duration=0, width=100, height=50, fps=0, audio=False, kind="image")
    doc["media"]["m000002"] = editdoc.media_entry("m000002", "v.mp4", "/secret/v.mp4", owned=False, duration=9, width=640, height=360, fps=30, audio=True)
    raw = [{"kind": "text", "text": " hi {\\an1}there\n\n second <b>line</b> ", "size": 99, "color": "red", "outline": "", "bg": "#00ff00", "anim": "spin", "start": -3, "end": 1, "x": 150, "y": -4,
            "rot": 400, "opacity": 3, "font": "Comic Sans MS", "id": "o000001", "path": "/etc/passwd"},
           {"kind": "text", "text": "same id", "id": "o000001"},
           {"kind": "text", "text": "   "}, {"kind": "image", "media": "m000001", "size": 1, "anim": "pop"}, {"kind": "image", "media": "m000002"}, {"kind": "image", "media": "nope"},
           {"kind": "video"}, "junk"]
    out = editdoc.clean_overlays(raw, doc["media"])
    assert [o["kind"] for o in out] == ["text", "text", "image"] and out[0]["id"] == "o000001" and out[1]["id"] != "o000001"
    t = out[0]
    assert t["text"] == "hi an1there\n\nsecond bline/b"                                       # the codes' brackets and backslashes are gone; the words and lines stay
    assert "{" not in t["text"] and "\\" not in t["text"] and "<" not in t["text"] and "path" not in t
    assert (t["size"], t["color"], t["outline"], t["bg"], t["anim"], t["start"], t["end"], t["x"], t["y"], t["rot"], t["opacity"], t["font"]) == (30, "#FFFFFF", "", "#00FF00", "none", 0.0, 1.0, 100.0, 0.0, 180.0, 10, "Comic Sans MS")
    assert out[2]["media"] == "m000001" and out[2]["size"] == 3 and out[2]["anim"] == "pop"
    assert len(editdoc.clean_overlays([{"kind": "text", "text": "a"}] * 500, {})) == editdoc.MAX_OVERLAYS
    # pictures are not video: they can't be pieces of the main track, and only the browser's ids that exist are kept
    assert editdoc.piece_for(doc, "m000001") is None and editdoc.clean_main([{"media": "m000001", "in": 0, "out": 1}], doc["media"]) == []
    saved = editdoc.clean_doc({"overlays": raw}, doc)
    assert len(saved["overlays"]) == 3 and editdoc.clean_doc({"name": "x"}, saved)["overlays"] == saved["overlays"]       # a save without overlays keeps them
    assert "path" not in editdoc.public_doc(saved)["media"]["m000001"] and editdoc.public_doc(saved)["media"]["m000001"]["kind"] == "image" and len(editdoc.public_doc(saved)["overlays"]) == 3


def test_a_picture_that_was_removed_takes_its_overlays_with_it():
    doc = editdoc.new_doc("x")
    doc["overlays"] = [{"kind": "image", "media": "m000001", "start": 0, "end": 2}]
    assert editdoc.clean_doc({}, doc)["overlays"] == []                           # no such picture in this edit: gone


# ---------------------------------------------------------------- the subtitle file for the text

def test_the_text_becomes_a_subtitle_file_with_its_look():
    doc = editdoc.new_doc("x")
    doc["overlays"] = editdoc.clean_overlays([
        {"kind": "text", "text": "Plain\nwords", "size": 5, "x": 50, "y": 20, "color": "#FFD400", "outline": "#000000", "bg": "", "font": "Impact", "start": 1, "end": 4.5, "anim": "none", "rot": 10},
        {"kind": "text", "text": "Boxed", "size": 4, "bg": "#D7141A", "start": 2, "end": 3, "anim": "pop", "opacity": 50},
        {"kind": "text", "text": "Slides", "start": 0, "end": 1, "anim": "slide"}, {"kind": "text", "text": "Fades", "start": 0, "end": 1, "anim": "fade", "outline": ""},
        {"kind": "image", "media": "m000001"}], {})
    ass = editoverlay.build_ass(doc, (W, H))
    lines = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass and len(lines) == 4 and "Style: Box" in ass and "BorderStyle" in ass
    plain, boxed, slide, fade = lines
    assert ",Plain,," in plain and "0:00:01.00,0:00:04.50" in plain and "\\fnImpact" in plain and f"\\fs{round(H * 0.05)}" in plain and "\\1c&H00D4FF&" in plain and "\\3c&H000000&" in plain
    assert "\\pos(540.0,384.0)" in plain and "\\frz-10" in plain and plain.endswith("Plain\\Nwords")
    assert ",Box,," in boxed and "\\3c&H1A14D7&" in boxed and "\\t(0,180" in boxed and "\\alpha&H" in boxed and "\\bord" in boxed
    assert "\\move(" in slide and "\\fad(" in fade and "\\bord0" in fade
    assert editoverlay.build_ass(editdoc.new_doc("x"), (W, H)) is None


# ---------------------------------------------------------------- the export

@needs_ffmpeg
def test_text_pictures_and_all_the_ways_of_arriving_are_drawn_when_they_should_be(tmp_path):
    doc = black_doc(tmp_path)
    doc["overlays"] = editdoc.clean_overlays([
        {"kind": "text", "text": "HELLO WORLD", "size": 8, "x": 50, "y": 25, "anim": "none", "start": 0.5, "end": 5.5, "outline": "", "bg": ""},
        {"kind": "image", "media": "m000002", "size": 30, "x": 25, "y": 75, "anim": "none", "start": 1, "end": 5},
        {"kind": "image", "media": "m000002", "size": 20, "x": 75, "y": 75, "anim": "pop", "start": 2, "end": 5, "rot": 30},
        {"kind": "image", "media": "m000002", "size": 15, "x": 75, "y": 50, "anim": "fade", "start": 2, "end": 5, "opacity": 60},
        {"kind": "text", "text": "On a box", "size": 5, "x": 50, "y": 50, "bg": "#D7141A", "anim": "slide", "start": 3, "end": 5.5}], doc["media"])
    assert len(doc["overlays"]) == 5
    notes = []
    out = editrender.export(doc, tmp_path / "out" / "r.mp4", notes=notes)
    info = probe(str(out))
    assert (info.width, info.height) == (W, H) and info.has_audio and abs(info.duration - 6.0) < 0.3 and notes == []
    assert not (tmp_path / "out" / "overlay.ass").exists() and not list((tmp_path / "out").glob("*.part*"))                          # nothing left behind
    band = lambda f: int(f[int(H * 0.18):int(H * 0.32), :].max())                                                                # the line of text
    f0, f1, f2, f_pop, f4, f5 = (frame(out, t) for t in (0.2, 0.8, 1.5, 2.12, 4.5, 5.8))
    assert band(f0) == 0 and band(f1) == 255 and band(f4) == 255 and band(f5) == 0                                                # text: only between its start and end
    assert red_share(f1, 0.1, 0.4, 0.7, 0.8) == 0 and red_share(f2, 0.1, 0.4, 0.7, 0.8) > 0.7 and red_share(f5, 0.1, 0.4, 0.7, 0.8) == 0   # sticker: the same
    assert red_share(f2, 0.6, 0.9, 0.7, 0.8) == 0 and red_share(f4, 0.6, 0.9, 0.7, 0.8) > 0.2                                    # the turned, popping one is there at the end ...
    assert red_share(f_pop, 0.6, 0.9, 0.7, 0.8) < red_share(f4, 0.6, 0.9, 0.7, 0.8)                                               # ... and was smaller while it was arriving
    fade_spot = (f4[int(H * 0.492):int(H * 0.508), int(W * 0.73):int(W * 0.77)]).astype(int)                                # the middle of the faded picture
    assert 120 < fade_spot[:, :, 2].mean() < 200 and fade_spot[:, :, 1].mean() < 40                                               # 60% of red over black
    box = f4[int(H * 0.47):int(H * 0.53), :]
    assert float(((box[:, :, 2] > 180) & (box[:, :, 1] < 80)).mean()) > 0.2                                                       # the red box behind "On a box"


@needs_ffmpeg
def test_text_is_left_out_with_a_plain_note_when_ffmpeg_cannot_draw_it(tmp_path, monkeypatch):
    doc = black_doc(tmp_path, seconds=2)
    doc["overlays"] = editdoc.clean_overlays([{"kind": "text", "text": "HI", "start": 0, "end": 2}, {"kind": "image", "media": "m000002", "start": 0, "end": 2, "x": 50, "y": 50}], doc["media"])
    monkeypatch.setattr(editrender, "ffmpeg_has_filter", lambda name: False)
    notes = []
    out = editrender.export(doc, tmp_path / "n.mp4", notes=notes)
    assert notes and "text" in notes[0] and probe(str(out)).width == W
    assert red_share(frame(out, 1.0), 0.3, 0.7, 0.45, 0.55) > 0.5                                                                # the picture still went on


# ---------------------------------------------------------------- through the app

from test_gui import api, video  # noqa: E402,F401  (the app fixtures live in test_gui.py)


def png_bytes(colour=(0, 0, 255, 255), size=(120, 60)):
    return cv2.imencode(".png", np.full((size[1], size[0], 4), colour, np.uint8))[1].tobytes()


@needs_ffmpeg
def test_a_sticker_is_uploaded_placed_saved_exported_and_removed(api, tmp_path):
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=4", "-f", "lavfi", "-i", "sine=frequency=300:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    eid = api.call("POST", "/api/videoeditor", {"add": {"path": str(src)}})[1]["doc"]["id"]
    # pictures: a png or a jpg goes in; something that is not a picture is refused and leaves nothing behind
    assert api.call("POST", f"/api/videoeditor/{eid}/upload?name=nope.png", b"not a picture")[0] == 400
    assert api.call("POST", f"/api/videoeditor/{eid}/upload?name=nope.gif", png_bytes())[0] == 400
    folder = api.app.store.root / "edits" / eid / "media"
    assert not list(folder.glob("up_*"))
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/upload?name=fire%20sticker.png", png_bytes())
    pic = body["media"]
    assert code == 201 and pic["kind"] == "image" and pic["name"] == "fire sticker" and (pic["w"], pic["h"]) == (120, 60) and pic["duration"] == 0 and "path" not in pic
    assert not list(folder.glob("up_*")) and len(list(folder.glob("*_img.png"))) == 1
    code, data, hdr = api.call("GET", f"/media/edit/{eid}/{pic['id']}?t={api.token}", raw=True)
    assert code == 200 and data[:4] == b"\x89PNG" and "image" in hdr["Content-Type"]
    big = cv2.imencode(".jpg", np.full((3000, 4000, 3), 90, np.uint8))[1].tobytes()
    big_pic = api.call("POST", f"/api/videoeditor/{eid}/upload?name=big.jpg", big)[1]["media"]
    assert max(big_pic["w"], big_pic["h"]) == 2000                                                 # made no bigger than needed
    # a picture can't be a piece of the main track, but it can be an overlay; the text and the picture are saved with the edit
    doc = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]
    assert doc["overlays"] == [] and len(doc["main"]) == 1
    cut = api.call("POST", f"/api/videoeditor/{eid}", {"main": doc["main"] + [{"media": pic["id"], "in": 0, "out": 1}]})[1]["doc"]
    assert len(cut["main"]) == 1
    overlays = [{"kind": "image", "media": pic["id"], "size": 40, "x": 50, "y": 50, "start": 0.5, "end": 3.5, "anim": "pop"},
                {"kind": "text", "text": "WOW", "size": 9, "x": 50, "y": 20, "start": 0, "end": 4, "bg": "#D7141A"}]
    saved = api.call("POST", f"/api/videoeditor/{eid}", {"overlays": overlays})[1]["doc"]
    assert [o["kind"] for o in saved["overlays"]] == ["image", "text"] and saved["overlays"][1]["bg"] == "#D7141A" and all(o["id"].startswith("o") for o in saved["overlays"])
    assert api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["overlays"] == saved["overlays"]
    # exporting draws them
    api.call("POST", f"/api/videoeditor/{eid}/export", {})
    end = __import__("time").time() + 60
    while __import__("time").time() < end:
        st = api.call("GET", f"/api/videoeditor/{eid}/export")[1]
        if st["state"] in ("done", "error"):
            break
        __import__("time").sleep(0.3)
    assert st["state"] == "done", st
    out = tmp_path / "result.mp4"
    out.write_bytes(api.call("GET", f"/media/edit/{eid}/export?t={api.token}", raw=True)[1])
    f = frame(out, 3.0)
    assert red_share(f, 0.35, 0.65, 0.47, 0.53) > 0.5                                              # the sticker in the middle (on black, over the red text box above it)
    # taking the picture out of the edit takes its overlays with it and deletes its file
    code, body, _ = api.call("DELETE", f"/api/videoeditor/{eid}/media/{pic['id']}")
    assert code == 200 and [o["kind"] for o in body["doc"]["overlays"]] == ["text"] and pic["id"] not in body["doc"]["media"] and len(list(folder.glob("*_img.png"))) == 1


def test_what_the_screen_offers_is_what_the_server_accepts():
    import re
    from pathlib import Path
    from wantedclip.captions import CAPTION_FONTS
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    assert tuple(re.findall(r"'([^']+)'", re.search(r"const FONTS = \[(.*?)\];", js).group(1))) == CAPTION_FONTS
    assert tuple(re.findall(r"\['(\w+)', '", re.search(r"const ANIMS = \[(.*?)\];", js).group(1))) == editdoc.ANIMS
    assert re.search(r"TEXT_LIMITS = \{ min: %d, max: %d \}" % editdoc.TEXT_SIZE, js) and re.search(r"IMAGE_LIMITS = \{ min: %d, max: %d \}" % editdoc.IMAGE_SIZE, js)
    assert all(a in editdoc.ANIMS for a in re.findall(r"anim: '(\w+)'", js))                                                        # every way of arriving that the screen uses exists
