"""Logo upload, brand settings, live preview with branding, and saved looks (through the app's server)."""
import cv2
import numpy as np
import pytest
from test_gui import api, create, video  # noqa: F401  (the fixtures live in test_gui.py)


def png_bytes(colour=(255, 0, 255, 255), size=(120, 60)):
    img = np.zeros((size[1], size[0], 4), np.uint8)
    img[:] = colour
    return cv2.imencode(".png", img)[1].tobytes()


def ready(api, video, **kw):
    pid = create(api, video, auto_render=False, n=1, reframe="center", res="720", **kw)
    api.wait(pid, lambda p: p["status"] == "ready")
    return pid


def test_logo_upload_is_validated_replaced_and_removed(api):
    assert api.call("GET", "/api/brand")[1]["logo"] is None
    assert api.call("POST", "/api/logo?name=logo.txt", b"hello")[0] == 400
    assert api.call("POST", "/api/logo?name=logo.png", b"definitely not a picture")[0] == 400
    assert api.call("POST", "/api/logo?name=logo.png", b"")[0] == 400
    tiny = cv2.imencode(".png", np.zeros((4, 4, 3), np.uint8))[1].tobytes()
    assert api.call("POST", "/api/logo?name=tiny.png", tiny)[0] == 400                      # too small to be a logo

    code, body, _ = api.call("POST", "/api/logo?name=my%20logo.png", png_bytes())
    assert code == 201 and body["logo"] == {"name": "my logo.png", "w": 120, "h": 60}
    code, data, hdr = api.call("GET", f"/api/brand/logo?t={api.token}", raw=True)
    assert code == 200 and data[:4] == b"\x89PNG" and hdr["Content-Type"] == "image/png"

    huge = cv2.imencode(".png", np.full((1500, 3000, 4), 255, np.uint8))[1].tobytes()       # big logos are shrunk
    api.call("POST", "/api/logo?name=huge.png", huge)
    assert api.call("GET", "/api/brand")[1]["logo"]["w"] == 1000
    assert len(list(api.app.store.brand_dir.glob("logo_*"))) == 1                           # the old file is gone

    assert api.call("DELETE", "/api/logo")[1]["logo"] is None
    assert not list(api.app.store.brand_dir.glob("logo_*")) and api.call("GET", f"/api/brand/logo?t={api.token}")[0] == 404


def test_brand_settings_are_cleaned_and_decide_what_needs_re_exporting(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    assert p["export"]["brand"] == {} and not p["clips"][0]["stale"]

    code, body, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"brand": {"logo": True}})
    assert code == 400 and "logo" in body["error"]                                           # nothing uploaded yet

    # settings that change nothing in the video (everything off) do not mark clips as edited
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings",
                       {"brand": {"logo": False, "bar": False, "logo_pos": "bottom-left", "evil": "x", "bar_color": "red"}})
    assert p["export"]["brand"] == {"logo": False, "bar": False, "logo_pos": "bottom-left"} and not p["clips"][0]["stale"]

    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"brand": {"bar": True, "bar_color": "#00ff00"}})
    assert p["clips"][0]["stale"] and p["export"]["brand"]["bar_color"] == "#00FF00"

    api.call("POST", "/api/logo?name=a.png", png_bytes())
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"brand": {"bar": True, "logo": True}})
    assert p["export"]["brand"]["logo"] is True
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    api.call("POST", "/api/logo?name=b.png", png_bytes((0, 255, 255, 255)))                  # a different logo image
    assert api.call("GET", f"/api/projects/{pid}")[1]["clips"][0]["stale"] is True


def _corner(api, pid, path_part):
    code, data, _ = api.call("GET", path_part, raw=True)
    assert code == 200
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def test_the_export_really_contains_the_logo_and_the_preview_shows_it(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    before = _corner(api, pid, f"/media/{pid}/clip/0/cover?t={api.token}")                   # the cover is a real frame
    api.call("POST", "/api/logo?name=a.png", png_bytes((255, 0, 255, 255), (200, 100)))
    api.call("POST", f"/api/projects/{pid}/export-settings", {"brand": {"logo": True, "logo_pos": "top-left", "logo_size": "large", "logo_opacity": 100}})
    api.call("POST", f"/api/projects/{pid}/export", {})
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    after = _corner(api, pid, f"/media/{pid}/clip/0/cover?t={api.token}")
    h, w = after.shape[:2]
    region = (slice(int(h * 0.06), int(h * 0.09)), slice(int(w * 0.06), int(w * 0.2)))       # inside the top-left logo
    magenta = after[region].astype(int)
    assert magenta[..., 0].mean() > 200 and magenta[..., 1].mean() < 60 and magenta[..., 2].mean() > 200   # BGR magenta
    assert np.abs(before[region].astype(int) - magenta).mean() > 40                           # and it wasn't there before

    # the live preview agrees: with the logo it differs from without, and a progress bar changes it too
    def preview(brand):
        code, jpg, _ = api.call("POST", f"/api/projects/{pid}/preview", {"clip": 0, "t": 1.0, "brand": brand}, raw=True)
        assert code == 200
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR).astype(int)
    plain, with_logo = preview({"logo": False}), preview({"logo": True, "logo_pos": "bottom-right", "logo_opacity": 100})
    clip = p["clips"][0]
    length, moment = clip["end"] - clip["start"], 9.0

    def preview_at(brand, t):
        code, jpg, _ = api.call("POST", f"/api/projects/{pid}/preview", {"clip": 0, "t": t, "brand": brand}, raw=True)
        return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR).astype(int)
    bar = {"bar": True, "bar_color": "#FFFFFF", "bar_size": "thick", "bar_pos": "top"}
    with_bar = preview_at(bar, moment)
    ph, pw = with_logo.shape[:2]
    corner = with_logo[int(ph * 0.89):int(ph * 0.92), int(pw * 0.80):int(pw * 0.90)]            # bottom-right, where it was asked to go
    assert corner[..., 0].mean() > 200 and corner[..., 1].mean() < 60 and corner[..., 2].mean() > 200
    assert np.abs(plain[int(ph * 0.89):int(ph * 0.92), int(pw * 0.80):int(pw * 0.90)] - corner).mean() > 40
    filled = (with_bar[2] > 240).all(axis=1).mean()                                              # a white bar along the top edge
    assert abs(filled - moment / length) < 0.08 and filled > 0.4                                 # filled up to how far into the clip we are
    early = (preview_at(bar, 2.0)[2] > 240).all(axis=1).mean()
    assert early < filled - 0.2                                                                  # and it grows as the clip plays


def test_saved_looks_can_be_applied_to_other_projects_and_used_for_new_ones(api, video):
    a = ready(api, video)
    api.call("POST", "/api/logo?name=a.png", png_bytes())
    api.call("POST", f"/api/projects/{a}/export-settings", {
        "caption_style": "green", "format": "square", "tighten": "tight", "normalize": True, "hook": False,
        "design": {"font": "Impact", "text": "#FF0000", "size": "large"},
        "brand": {"logo": True, "logo_pos": "top-left", "bar": True, "bar_color": "#00E676"}})

    assert api.call("POST", "/api/looks", {"name": "  ", "project": a})[0] == 400
    assert api.call("POST", "/api/looks", {"name": "Mine", "project": "0123456789"})[0] == 404
    code, body, _ = api.call("POST", "/api/looks", {"name": "  My   brand  ", "project": a})
    assert code == 201 and body["looks"] == ["My brand"]

    b = ready(api, video)
    code, p, _ = api.call("POST", f"/api/projects/{b}/apply-look", {"name": "My brand"})
    e = p["export"]
    assert code == 200 and e["caption_style"] == "green" and e["format"] == "square" and e["tighten"] == "tight"
    assert e["normalize"] is True and e["hook"] is False and e["design"]["font"] == "Impact"
    assert e["brand"]["logo"] is True and e["brand"]["bar_color"] == "#00E676"
    assert api.call("POST", f"/api/projects/{b}/apply-look", {"name": "Nope"})[0] == 404

    # a new project can start from the look
    pid = create(api, video, auto_render=False, n=1, look="My brand")
    assert api.call("GET", f"/api/projects/{pid}")[1]["export"]["format"] == "square"

    # if the logo is gone, a look that wanted it still applies, just without it
    api.call("DELETE", "/api/logo")
    c = ready(api, video)
    _, p, _ = api.call("POST", f"/api/projects/{c}/apply-look", {"name": "My brand"})
    assert p["export"]["brand"]["logo"] is False and p["export"]["brand"]["bar"] is True

    assert api.call("DELETE", "/api/looks?name=Nope")[0] == 404
    assert api.call("DELETE", "/api/looks?name=My%20brand")[1]["looks"] == []


def test_the_number_of_saved_looks_is_limited(api, video):
    a = ready(api, video)
    for i in range(30):
        assert api.call("POST", "/api/looks", {"name": f"look {i}", "project": a})[0] == 201
    assert api.call("POST", "/api/looks", {"name": "one too many", "project": a})[0] == 400
    assert api.call("POST", "/api/looks", {"name": "look 3", "project": a})[0] == 201          # replacing one is fine
