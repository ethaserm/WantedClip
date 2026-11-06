"""Searching the transcript and asking for more clips, through the app's server."""
import subprocess

import pytest
from conftest import make_words
from test_gui import api, create  # noqa: F401  (fixtures live in test_gui.py)

from freeopusclip import pipeline


@pytest.fixture
def long_video(tmp_path, monkeypatch):
    """A 70 second video with a fake transcript, so there is room for several clips."""
    f = tmp_path / "long.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=70",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=70", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(f)], check=True)
    words = make_words(68)
    words[60]["w"] = "elephant"                                             # something unusual to search for
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {"language": "en", "duration": 70.0, "model": "base", "words": words})
    return f


def test_search_finds_words_and_suggests_a_clip_around_each(api, long_video):
    pid = create(api, long_video, auto_render=False, n=1, length="short")
    p = api.wait(pid, lambda p: p["status"] == "ready")
    code, body, _ = api.call("POST", f"/api/projects/{pid}/search", {"q": "elephant"})
    assert code == 200 and len(body["results"]) == 1
    hit = body["results"][0]
    assert hit["match"] == "elephant" and abs(hit["start"] - 60 / 2.8) < 0.05            # word number 60 of a 2.8-words-a-second stream
    a, b = hit["clip"]
    assert a <= hit["start"] <= hit["end"] <= b + 0.5 and 10 <= b - a <= 36            # a clip-sized stretch holding the hit
    assert api.call("POST", f"/api/projects/{pid}/search", {"q": "zebra"})[1]["results"] == []
    assert api.call("POST", f"/api/projects/{pid}/search", {"q": "a"})[0] == 400
    assert api.call("POST", f"/api/projects/{pid}/search", {})[0] == 400
    assert api.call("POST", "/api/projects/0123456789/search", {"q": "money"})[0] == 404

    # and the suggested range turns straight into a clip
    code, p2, _ = api.call("POST", f"/api/projects/{pid}/clips", {"start": a, "end": b})
    assert code == 201 and len(p2["clips"]) == len(p["clips"]) + 1


def test_find_more_adds_new_clips_that_do_not_overlap_the_old_ones(api, long_video):
    pid = create(api, long_video, auto_render=False, n=1, length="short")
    p = api.wait(pid, lambda p: p["status"] == "ready")
    before = [(c["start"], c["end"], c["uid"]) for c in p["clips"]]
    assert len(before) == 1

    code, p2, _ = api.call("POST", f"/api/projects/{pid}/find-more", {"n": 2, "find": "money"})
    assert code == 200 and p2["status"] in ("queued", "analyzing")
    assert api.call("POST", f"/api/projects/{pid}/find-more", {})[0] == 409                  # one job at a time
    p3 = api.wait(pid, lambda p: p["status"] == "ready")
    assert len(p3["clips"]) == 3
    assert [(c["start"], c["end"], c["uid"]) for c in p3["clips"][:1]] == before               # the old clip is untouched
    new = p3["clips"][1:]
    assert len({c["uid"] for c in p3["clips"]}) == 3 and all(c["render"] == "none" and c["uid"] > before[0][2] for c in new)
    allc = p3["clips"]
    for i, a in enumerate(allc):
        for b in allc[i + 1:]:
            assert min(a["end"], b["end"]) - max(a["start"], b["start"]) <= 0.25 * min(a["end"] - a["start"], b["end"] - b["start"])

    api.call("POST", f"/api/projects/{pid}/export", {"indexes": [1]})                          # new clips export like any other
    p4 = api.wait(pid, lambda p: p["status"] == "ready" and p["clips"][1]["render"] == "done")
    assert p4["clips"][1]["file"]


def test_find_more_with_auto_export_renders_only_the_new_clips(api, long_video):
    pid = create(api, long_video, n=1, length="short", reframe="center", res="720")
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    first_file = p["clips"][0]["file"]
    api.call("POST", f"/api/projects/{pid}/find-more", {"n": 1})
    p = api.wait(pid, lambda p: p["status"] == "ready" and len(p["clips"]) == 2 and all(c["render"] == "done" for c in p["clips"]))
    assert p["clips"][0]["file"] == first_file                                                  # the first one wasn't redone


def test_find_more_when_there_is_nothing_new_just_says_so_in_the_result(api, long_video, monkeypatch):
    pid = create(api, long_video, auto_render=False, n=1, length="short")
    api.wait(pid, lambda p: p["status"] == "ready")
    from freeopusclip import moments
    monkeypatch.setattr(moments, "more_clips", lambda *a, **k: [])
    api.call("POST", f"/api/projects/{pid}/find-more", {"n": 3})
    p = api.wait(pid, lambda p: p["status"] == "ready")
    assert len(p["clips"]) == 1 and not p["error"]                                              # nothing added, nothing broken
