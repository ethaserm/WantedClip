"""A campaign's moving watermark: a video or gif (often on a green background) that plays over the whole clip, over and over."""
import shutil
import subprocess

import cv2
import numpy as np
import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import campaigns as camp_mod, overlay
from wantedclip.brand import apply_logo, prepare_logo
from wantedclip.gui.store import render_signature
from wantedclip.highlights import Clip
from wantedclip.media import probe
from wantedclip.render import RenderOptions, render_clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def make_loop(path, background="0x00FF00", seconds=3, size="320x180"):
    """A watermark clip: a white box that slides to the right, with a red square on it, on a flat background."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={background}:s={size}:d={seconds}:r=25",
                    "-f", "lavfi", "-i", f"color=c=white:s=100x60:d={seconds}:r=25", "-f", "lavfi", "-i", f"color=c=red:s=30x30:d={seconds}:r=25",
                    "-filter_complex", "[0][1]overlay=x='30+t*60':y=55[a];[a][2]overlay=x='65+t*60':y=70", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@needs_ffmpeg
def test_a_green_screen_is_found_and_cut_out_of_the_still_picture(tmp_path):
    green = make_loop(tmp_path / "green.mp4")
    plain = make_loop(tmp_path / "plain.mp4", background="0x303030")
    assert overlay.looks_green(green) is True
    assert overlay.looks_green(plain) is False
    w, h = overlay.make_poster(green, tmp_path / "p.png", "green")
    assert (w, h) == (320, 180)
    img = cv2.imread(str(tmp_path / "p.png"), cv2.IMREAD_UNCHANGED)
    clear, solid = float((img[:, :, 3] == 0).mean()), float((img[:, :, 3] == 255).mean())
    assert clear > 0.8 and 0.05 < solid < 0.2                                # the green is gone, the white box stays
    assert not ((img[:, :, 3] > 0) & (img[:, :, 1] > 200) & (img[:, :, 2] < 80)).any()      # no green left on the edge of what stays
    overlay.make_poster(plain, tmp_path / "q.png", "")                       # no key: the picture is kept whole
    assert (cv2.imread(str(tmp_path / "q.png"), cv2.IMREAD_UNCHANGED)[:, :, 3] == 255).all()
    (tmp_path / "junk.mp4").write_bytes(b"not a video at all")
    with pytest.raises(ValueError):
        overlay.make_poster(tmp_path / "junk.mp4", tmp_path / "j.png", "green")
    assert not (tmp_path / "j.png").exists() and overlay.looks_green(tmp_path / "junk.mp4") is False
    assert overlay.key_filter("green") and overlay.key_filter("") == "" and overlay.key_filter(None) == "" and overlay.key_filter("evil") == ""


@needs_ffmpeg
def test_the_moving_watermark_moves_loops_and_sits_where_a_picture_would(tmp_path):
    video = make_loop(tmp_path / "g.mp4", seconds=2)
    overlay.make_poster(video, tmp_path / "poster.png", "green")
    brand = {"logo": True, "logo_pos": "bottom-right", "logo_pct": 33, "logo_opacity": 100, "logo_x": 40, "logo_y": 50}
    still = prepare_logo(tmp_path / "poster.png", (1080, 1920), brand)
    play = overlay.AnimatedLogo(video, "green", tmp_path / "poster.png", (1080, 1920), brand, 25)
    try:
        frames = [play.next() for _ in range(110)]                                # two seconds is 50 frames, so this goes round twice
    finally:
        play.close()
    assert play.proc is None
    assert all((f.x, f.y) == (still.x, still.y) and f.inv_alpha.shape == still.inv_alpha.shape for f in frames)       # same place and size as the picture
    assert not np.array_equal(frames[0].colour, frames[25].colour)               # it moves
    assert np.abs(frames[3].colour - frames[53].colour).mean() < 3               # and a whole round later it is the same again
    assert frames[0].inv_alpha.min() < 0.1 and frames[0].inv_alpha.max() > 0.99  # solid where the box is, see-through around it


@needs_ffmpeg
def test_a_clip_gets_the_moving_watermark_on_every_frame(tmp_path):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:size=320x180:rate=30:duration=4", "-f", "lavfi", "-i", "sine=frequency=300:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    video = make_loop(tmp_path / "g.mp4", seconds=2)
    overlay.make_poster(video, tmp_path / "poster.png", "green")
    work = tmp_path / "w"
    work.mkdir()
    out = tmp_path / "out.mp4"
    brand = {"logo": True, "logo_pos": "bottom-right", "logo_pct": 60, "logo_opacity": 100, "logo_x": 50, "logo_y": 50}
    render_clip(str(src), probe(str(src)), Clip(0.0, 4.0, 50), [], out, work,
                RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none", brand=brand, logo=str(tmp_path / "poster.png"),
                              overlay={"file": str(video), "key": "green"}), None, "wm")
    seen = []
    for t in (0.2, 1.0, 1.8, 2.6, 3.4):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
        f = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        assert f[:15].mean() < 8 and f[-15:].mean() < 8                           # nothing but the watermark was drawn: the top and bottom of the picture are black
        assert f.max() > 200                                                      # and the watermark is there
        seen.append(f.astype(np.int16))
    assert any(np.abs(seen[0] - s).mean() > 1 for s in seen[1:])                  # it plays: the picture is not the same at every moment
    assert probe(str(out)).has_audio
    still = tmp_path / "still.mp4"                                                # without the video it is the still picture, the same place
    render_clip(str(src), probe(str(src)), Clip(0.0, 4.0, 50), [], still, work,
                RenderOptions(size=(180, 320), reframe="center", hook=False, caption_style="none", brand=brand, logo=str(tmp_path / "poster.png")), None, "st")
    assert probe(str(still)).has_audio


@needs_ffmpeg
def test_uploading_a_moving_watermark_to_a_campaign(api):
    store = api.app.store
    code, body, _ = api.call("POST", "/api/campaigns", {"name": "Moving"})
    cid = body["saved"]
    tmp = store.brand_dir.parent / "wm_test"
    tmp.mkdir(parents=True, exist_ok=True)
    movie = make_loop(tmp / "w.mp4")
    assert api.call("POST", f"/api/campaigns/{cid}/banner?name=w.mp4", b"not a video")[0] == 400
    assert not list(store.brand_dir.glob(f"campaign_{cid}_*"))                              # a file that failed leaves nothing behind
    code, body, _ = api.call("POST", f"/api/campaigns/{cid}/banner?name=Vavada%20loop.mp4", movie.read_bytes())
    one = next(c for c in body["campaigns"] if c["id"] == cid)
    assert code == 201 and one["banner"]["moving"] is True and one["banner"]["key"] == "green" and (one["banner"]["w"], one["banner"]["h"]) == (320, 180)
    assert len(list(store.brand_dir.glob(f"campaign_{cid}_*"))) == 2                       # the video and its still picture
    code, still, _ = api.call("GET", f"/api/campaigns/{cid}/banner?t={api.token}", raw=True)
    assert code == 200 and still[:4] == b"\x89PNG"
    code, data, hdr = api.call("GET", f"/api/campaigns/{cid}/banner-video?t={api.token}", raw=True)
    assert code == 200 and data == movie.read_bytes() and "video" in hdr["Content-Type"]
    c = camp_mod.find(store.campaigns(), cid)
    assert camp_mod.banner_video(c) and camp_mod.overlay_for(c, store.brand_dir)["key"] == "green" and camp_mod.overlay_for(c, store.brand_dir)["file"].endswith(".mp4")
    # it is part of what a clip was made from: a clip made before it is out of date, and another loop is another video
    first = camp_mod.signature(c)
    assert "moving" in first
    api.call("POST", f"/api/campaigns/{cid}/banner?name=w2.mp4&key=none", movie.read_bytes())
    c2 = camp_mod.find(store.campaigns(), cid)
    assert c2["banner"]["key"] == "" and camp_mod.signature(c2) != first
    assert len(list(store.brand_dir.glob(f"campaign_{cid}_*"))) == 2                       # the old video and picture are gone
    clip = {"start": 0.0, "end": 10.0, "hook": ""}
    export = {"hook": False, "caption_style": "pop", "reframe": "auto", "res": "1080"}
    assert render_signature(clip, export, {}, "", None, c) != render_signature(clip, export, {}, "", None, c2)
    # a picture takes its place again, and removing it clears both files
    api.call("POST", f"/api/campaigns/{cid}/banner?name=b.png", cv2.imencode(".png", np.zeros((40, 100, 4), np.uint8))[1].tobytes())
    c3 = camp_mod.find(store.campaigns(), cid)
    assert not camp_mod.banner_video(c3) and "moving" not in camp_mod.signature(c3) and len(list(store.brand_dir.glob(f"campaign_{cid}_*"))) == 1
    assert api.call("GET", f"/api/campaigns/{cid}/banner-video?t={api.token}")[0] == 404
    api.call("POST", f"/api/campaigns/{cid}/banner?name=w.mp4", movie.read_bytes())
    assert api.call("DELETE", f"/api/campaigns/{cid}/banner")[0] == 200 and not list(store.brand_dir.glob(f"campaign_{cid}_*"))
    api.call("POST", f"/api/campaigns/{cid}/banner?name=w.mp4", movie.read_bytes())
    assert api.call("DELETE", f"/api/campaigns/{cid}")[0] == 200 and not list(store.brand_dir.glob(f"campaign_{cid}_*"))
    shutil.rmtree(tmp, ignore_errors=True)
