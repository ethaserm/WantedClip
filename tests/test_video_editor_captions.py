"""Automatic captions in the video editor: lines of words, the look, the export, and making them from the speech."""
import shutil
import subprocess
import time

import cv2
import numpy as np
import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editcaptions, editdoc, editrender
from wantedclip.media import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
W, H = 1080, 1920


def words(text, start=0.0, step=0.4):
    return [{"w": t, "s": round(start + i * step, 3), "e": round(start + (i + 1) * step - 0.05, 3)} for i, t in enumerate(text.split())]


# ---------------------------------------------------------------- the lines

def test_lines_from_the_browser_are_cleaned_and_their_times_kept_only_when_they_are_right():
    raw = {"on": "yes", "style": "neon", "design": {"highlight": "#39ff14", "font": "Impact", "caption_scale": 900, "evil": 1, "words": 9},
           "lines": [{"id": "k000001", "start": 3, "end": 5, "text": " {\\an8}Hello  <b>there</b> ", "words": [{"w": "an8Hello", "s": 3, "e": 3.5}, {"w": "bthere/b", "s": 3.6, "e": 4.5}], "path": "/etc/passwd"},
                     {"id": "k000001", "start": 0.5, "end": 2, "text": "Same id", "words": [{"w": "Same", "s": 0.5, "e": 1}, {"w": "WRONG", "s": 1, "e": 2}]},
                     {"start": -4, "end": 99999, "text": "x" * 500}, {"text": "   "}, "junk", {"start": 1, "end": 1.0, "text": "tiny"}]}
    out = editcaptions.clean_captions(raw)
    assert out["on"] is True and out["style"] == "pop" and out["design"] == {"highlight": "#39FF14", "font": "Impact", "caption_scale": 200}
    lines = out["lines"]
    assert [ln["start"] for ln in lines] == sorted(ln["start"] for ln in lines) and len(lines) == 4
    one = next(ln for ln in lines if ln["text"].startswith("an8Hello"))
    assert one["text"] == "an8Hello bthere/b" and "{" not in one["text"] and "path" not in one and [w["w"] for w in one["words"]] == ["an8Hello", "bthere/b"]
    same = next(ln for ln in lines if ln["text"] == "Same id")
    assert "words" not in same and same["id"] != "k000001"                                    # the times did not fit the words: they are spread evenly instead
    long = next(ln for ln in lines if ln["text"].startswith("xxx"))
    assert len(long["text"]) == editcaptions.MAX_TEXT and long["start"] == 0.0 and long["end"] <= long["start"] + 60.0 + 1e-9
    assert editcaptions.clean_captions(None) == {"on": True, "style": "pop", "design": {}, "lines": []}
    assert len(editcaptions.clean_lines([{"start": i, "end": i + 1, "text": "a"} for i in range(2000)])) == editcaptions.MAX_LINES


def test_words_are_spread_evenly_when_their_times_are_not_known_and_lines_come_from_speech():
    line = {"id": "k000001", "start": 2.0, "end": 4.0, "text": "one two three four"}
    assert [(w["w"], w["s"], w["e"]) for w in editcaptions.line_words(line)] == [("one", 2.0, 2.5), ("two", 2.5, 3.0), ("three", 3.0, 3.5), ("four", 3.5, 4.0)]
    spoken = words("Hello there everyone. Welcome back to my channel and let us start", 1.0) + words("After a pause", 9.0)
    lines = editcaptions.lines_from_words(spoken)
    assert [ln["text"] for ln in lines] == ["Hello there everyone.", "Welcome back to my channel and let", "us start", "After a pause"]
    assert lines[0]["start"] == 1.0 and lines[0]["words"][0]["w"] == "Hello" and all(len(ln["text"].split()) <= 7 for ln in lines)
    assert [w["w"] for w in editcaptions.all_words({"lines": lines})] == [w["w"] for w in spoken]


def test_the_subtitle_file_uses_the_apps_own_caption_engine():
    doc = editdoc.new_doc("x")
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "v", "/v.mp4", owned=False, duration=10, width=640, height=360, fps=30, audio=True)
    doc["main"] = [editdoc.piece_for(doc, "m000001")]
    assert editcaptions.build_ass(doc, (W, H)) is None                                        # no captions yet
    doc["captions"] = editcaptions.clean_captions({"style": "green", "design": {"font": "Impact", "upper": False}, "lines": [{"start": 1, "end": 3, "text": "hello big world"}]})
    ass = editcaptions.build_ass(doc, (W, H))
    dialogues = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:") and ",Cap," in ln]
    assert "PlayResX: 1080" in ass and "Impact" in ass and len(dialogues) == 3 and "\\1c&H14FF39&" in dialogues[0] and "hello" in dialogues[0] and "HELLO" not in dialogues[0]    # green, no capitals, a word at a time
    doc["captions"]["on"] = False
    assert editcaptions.build_ass(doc, (W, H)) is None
    doc["captions"]["on"] = True
    doc["captions"]["lines"] = [{"id": "k000001", "start": 50, "end": 52, "text": "after the end"}]                    # the video is only 10 seconds long
    assert editcaptions.build_ass(doc, (W, H)) is None


# ---------------------------------------------------------------- the export

def black_edit(tmp_path, seconds=6, audio="sine=frequency=300"):
    src = tmp_path / "black.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s=640x360:r=30:d={seconds}", "-f", "lavfi", "-i", f"{audio}:d={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    doc = editdoc.new_doc("t")
    info = probe(str(src))
    doc["media"]["m000001"] = editdoc.media_entry("m000001", "black", src, owned=False, duration=info.duration, width=info.width, height=info.height, fps=info.fps, audio=True)
    doc["main"] = [editdoc.piece_for(doc, "m000001")]
    return doc


def frame(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


@needs_ffmpeg
def test_captions_and_text_are_both_drawn_and_only_when_they_are_said(tmp_path):
    doc = black_edit(tmp_path)
    doc["captions"] = editcaptions.clean_captions({"style": "pop", "design": {"caption_y": 70}, "lines": [{"start": 1.0, "end": 3.0, "text": "WE ARE LIVE", "words": words("WE ARE LIVE", 1.0, 0.6)}]})
    doc["overlays"] = editdoc.clean_overlays([{"kind": "text", "text": "TOP TEXT", "size": 8, "x": 50, "y": 15, "start": 0, "end": 6, "outline": ""}], doc["media"])
    notes = []
    out = editrender.export(doc, tmp_path / "out" / "r.mp4", notes=notes)
    assert notes == [] and abs(probe(str(out)).duration - 6.0) < 0.3 and not list((tmp_path / "out").glob("*.ass")) and not list((tmp_path / "out").glob("*.part*"))
    cap_band = lambda f: int(f[int(H * 0.62):int(H * 0.78), :].max())                          # where caption_y 70 puts the words
    text_band = lambda f: int(f[int(H * 0.09):int(H * 0.21), :].max())
    f0, f2, f5 = frame(out, 0.4), frame(out, 2.0), frame(out, 5.0)
    assert cap_band(f0) < 30 and cap_band(f2) > 200 and cap_band(f5) < 30                    # captions only while they are said
    assert text_band(f0) == 255 and text_band(f2) == 255 and text_band(f5) == 255            # the text overlay stays the whole time, and is drawn too
    notes2 = []
    monkey = editrender.ffmpeg_has_filter
    editrender.ffmpeg_has_filter = lambda name: False
    try:
        editrender.export(doc, tmp_path / "n.mp4", notes=notes2)
    finally:
        editrender.ffmpeg_has_filter = monkey
    assert notes2 and "captions" in notes2[0]


# ---------------------------------------------------------------- listening to the speech

def wait_for(fn, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError("timed out")


@needs_ffmpeg
def test_captions_are_made_from_the_sound_of_the_timeline_and_can_be_edited_and_exported(api, tmp_path):
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=8", "-f", "lavfi", "-i", "sine=frequency=300:d=8", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    eid = api.call("POST", "/api/videoeditor", {})[1]["doc"]["id"]
    assert api.call("POST", f"/api/videoeditor/{eid}/captions", {})[0] == 400                    # nothing on the timeline yet
    mid = api.call("POST", f"/api/videoeditor/{eid}/media", {"path": str(src)})[1]["media"]["id"]
    # the middle two seconds of the clip are cut out: the words must be timed on the finished video, not on the original
    api.call("POST", f"/api/videoeditor/{eid}", {"main": [{"media": mid, "in": 0, "out": 3}, {"media": mid, "in": 5, "out": 8}]})
    heard = {}

    def fake(path, model, language, device, log, hints="", translate=False, on_progress=None):
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels:format=duration", "-of", "default=nw=1", path], capture_output=True, text=True).stdout
        heard.update(model=model, language=language, translate=translate, probe=out)
        return {"language": "en", "words": words("Hello everyone welcome to the stream", 0.5) + words("Thank you for watching", 4.0)}
    api.app.caption_transcribe = fake
    assert api.call("POST", f"/api/videoeditor/{eid}/captions", {"translate": True})[0] == 202
    assert api.call("POST", f"/api/videoeditor/{eid}/captions", {})[0] in (202, 400)
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/captions")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "done" and st["words"] >= 6, st
    assert heard["translate"] is True and heard["model"] in ("small", "medium", "large-v3") and "sample_rate=16000" in heard["probe"] and "channels=1" in heard["probe"]
    assert abs(float(heard["probe"].split("duration=")[1].split()[0]) - 6.0) < 0.3                  # 3 + 3 seconds: what is on the timeline, not the 8 of the original
    doc = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]
    lines = doc["captions"]["lines"]
    assert doc["captions"]["on"] is True and doc["captions"]["style"] == "pop" and lines[0]["text"].startswith("Hello everyone") and lines[0]["start"] == 0.5 and lines[0]["words"][0]["w"] == "Hello"
    assert not list((api.app.store.root / "edits" / eid).glob("*.wav"))                              # the sound that was listened to is not kept
    # change a line, the look, and switch one line's timing; the browser sends the whole captions block back
    edited = {**doc["captions"], "style": "green", "design": {"font": "Impact", "caption_y": 70}, "lines": [{**lines[0], "text": "Hello everybody", "words": None}, *lines[1:]]}
    saved = api.call("POST", f"/api/videoeditor/{eid}", {"captions": edited})[1]["doc"]["captions"]
    assert saved["style"] == "green" and saved["design"] == {"font": "Impact", "caption_y": 70} and saved["lines"][0]["text"] == "Hello everybody" and "words" not in saved["lines"][0]
    again = api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["captions"]
    assert again == saved and api.call("POST", f"/api/videoeditor/{eid}", {"name": "kept"})[1]["doc"]["captions"] == saved            # a save without captions keeps them
    # nobody speaks: said plainly
    api.app.caption_transcribe = lambda *a, **k: {"language": "en", "words": []}
    api.call("POST", f"/api/videoeditor/{eid}/captions", {})
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/captions")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "error" and "No speech" in st["message"] and api.call("GET", f"/api/videoeditor/{eid}")[1]["doc"]["captions"] == saved     # and the captions are as they were

    def broken(*a, **k):
        raise SystemExit("Transcription failed: no internet to download the model")
    api.app.caption_transcribe = broken
    api.call("POST", f"/api/videoeditor/{eid}/captions", {})
    st = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/captions")[1])["state"] in ("done", "error") and s)
    assert st["state"] == "error" and "no internet" in st["message"]
    # exported with the video
    api.call("POST", f"/api/videoeditor/{eid}/export", {})
    ex = wait_for(lambda: (s := api.call("GET", f"/api/videoeditor/{eid}/export")[1])["state"] in ("done", "error") and s)
    assert ex["state"] == "done", ex
    out = tmp_path / "result.mp4"
    out.write_bytes(api.call("GET", f"/media/edit/{eid}/export?t={api.token}", raw=True)[1])
    f = frame(out, 1.0)
    assert int(f[int(H * 0.6):int(H * 0.8), :].max()) > 200                                                                         # "Hello everybody" is on the picture at 1 s
    assert int(frame(out, 4.6)[int(H * 0.6):int(H * 0.8), :].max()) > 200 and int(frame(out, 3.4)[int(H * 0.6):int(H * 0.8), :].max()) < 30       # and "Thank you for watching" at 4.6 s, nothing in the gap


def test_what_the_screen_offers_for_captions_is_what_the_server_accepts():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    assert tuple(re.findall(r"(\w+): \{ text:", re.search(r"const CAP_LOOKS = \{(.*?)\};\n", js, re.S).group(1))) == editcaptions.STYLES
    for key, lo, hi in (("caption_scale", 50, 200), ("words", 1, 5), ("caption_y", 5, 95)):                                             # the sliders go as far as the server lets them
        assert re.search(rf"range\('[^']+', '{key}', {lo}, {hi},", js), key
    assert "/captions" in js and "captions: st.doc.captions" in js
