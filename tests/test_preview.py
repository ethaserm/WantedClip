"""The caption designer's live preview and saving a design."""
import cv2
import numpy as np
import pytest
from test_gui import api, create, video  # noqa: F401

from freeopusclip.gui import server as srv


def decode(jpg):
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


def preview(api, pid, **body):
    code, data, hdr = api.call("POST", f"/api/projects/{pid}/preview", body, raw=True)
    return code, (decode(data) if code == 200 else data), hdr


@pytest.fixture
def pid(api, video):
    pid = create(api, video, auto_render=False, n=1, reframe="center")
    api.wait(pid, lambda p: p["status"] == "ready")
    return pid


def changed(a, b, thresh=60):
    return (np.abs(a.astype(int) - b.astype(int)).max(axis=2) > thresh)


def test_preview_is_a_real_jpeg_of_the_right_size(api, pid):
    code, img, hdr = preview(api, pid, clip=0)
    assert code == 200 and hdr["Content-Type"] == "image/jpeg" and img.shape[:2] == (640, 360)
    assert preview(api, pid, clip=0, format="square")[1].shape[:2] == (640, 640)
    assert preview(api, pid, clip=0, format="wide")[1].shape[:2] == (360, 640)
    assert preview(api, pid, clip=0, format="portrait")[1].shape[:2] == (640, 512)


def test_preview_changes_nothing_and_rejects_bad_requests(api, pid):
    before = api.call("GET", f"/api/projects/{pid}")[1]
    preview(api, pid, clip=0, design={"text": "#FF0000"}, caption_style="green", hook=False)
    assert api.call("GET", f"/api/projects/{pid}")[1] == before
    assert preview(api, pid, clip=99)[0] == 404
    assert preview(api, pid, clip="x")[0] == 404
    assert api.call("POST", "/api/projects/0123456789/preview", {"clip": 0})[0] == 404
    assert api.call("POST", f"/api/projects/{pid}/preview", {"clip": 0}, token=False)[0] == 403


def test_captions_and_hook_really_appear_and_can_be_turned_off(api, pid):
    bare = preview(api, pid, clip=0, caption_style="none", hook=False)[1]
    full = preview(api, pid, clip=0)[1]
    only_hook = preview(api, pid, clip=0, caption_style="none", hook=True)[1]
    h = full.shape[0]
    assert changed(full, bare)[int(h * 0.55):].sum() > 200            # captions sit in the lower part
    assert changed(only_hook, bare)[:int(h * 0.3)].sum() > 200        # the hook box sits at the top
    assert changed(only_hook, bare)[int(h * 0.55):].sum() < 20        # ...and there are no captions down below


def test_a_red_design_produces_red_pixels(api, pid):
    bare = preview(api, pid, clip=0, caption_style="none", hook=False)[1]
    red = preview(api, pid, clip=0, hook=False, design={"text": "#FF0000", "highlight": "#FF0000", "outline": "#000000"})[1]
    white = preview(api, pid, clip=0, hook=False)[1]
    def reds(img):
        b, g, r = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
        return ((r > 200) & (g < 90) & (b < 90) & changed(img, bare)).sum()
    assert reds(red) > 150 and reds(white) < reds(red) // 4


def test_position_moves_the_captions(api, pid):
    bare = preview(api, pid, clip=0, caption_style="none", hook=False)[1]
    h = bare.shape[0]
    def centre(**design):
        img = preview(api, pid, clip=0, hook=False, design=design)[1]
        ys = np.nonzero(changed(img, bare))[0]
        return ys.mean() / h, len(ys)
    top, n_top = centre(position="top")
    mid, n_mid = centre(position="middle")
    bot, n_bot = centre(position="bottom")
    assert min(n_top, n_mid, n_bot) > 200
    assert top < 0.3 < 0.4 < mid < 0.6 < bot


def test_size_makes_the_captions_bigger(api, pid):
    bare = preview(api, pid, clip=0, caption_style="none", hook=False)[1]
    small = changed(preview(api, pid, clip=0, hook=False, design={"size": "small", "words": 1})[1], bare).sum()
    big = changed(preview(api, pid, clip=0, hook=False, design={"size": "xlarge", "words": 1})[1], bare).sum()
    assert big > small * 1.8


def test_the_moment_can_be_chosen(api, pid):
    a = preview(api, pid, clip=0, t=0.4)[1]
    b = preview(api, pid, clip=0, t=2.0)[1]
    assert changed(a, b).sum() > 100                                  # different frame and/or a different word


def test_caption_styles_list(api):
    code, data, _ = api.call("GET", "/api/caption-styles")
    assert code == 200 and "Impact" in data["fonts"] and set(data["presets"]) == {"pop", "green", "minimal"}
    assert data["presets"]["pop"]["text"] == "#FFFFFF" and "xlarge" in data["sizes"]


def test_saving_a_design_cleans_it_and_marks_clips_stale(api, video):
    pid = create(api, video, reframe="center", res="720")
    p = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"] and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["design"] == {} and not any(c["stale"] for c in p["clips"])
    design = {"text": "#ff0000", "font": "Impact", "position": "top", "evil": "x", "words": 99, "size": "large"}
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"design": design})
    assert p["export"]["design"] == {"text": "#FF0000", "font": "Impact", "position": "top", "size": "large"}
    assert all(c["stale"] for c in p["clips"])

    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    ass = (api.app.store.dir(pid) / ".work" / f"clip_{p['clips'][0]['uid']:02d}.ass").read_text()
    assert "Impact" in ass and "&H000000FF" in ass                    # the design reached the real export

    api.call("POST", f"/api/projects/{pid}/export-settings", {"caption_style": "green"})          # keeps the design
    assert api.call("GET", f"/api/projects/{pid}")[1]["export"]["design"]["font"] == "Impact"
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"design": {}})             # reset
    assert p["export"]["design"] == {}
