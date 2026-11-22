"""One burst of chat can set off two spikes: the same moment must be one clip, not two."""
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip.gui.streams import overlap


def plan(start, end, rating, pid, manual=False):
    return {"time": start + 20.0, "rec_start": start, "rec_end": end, "rating": rating, "ratio": 11.0, "top": [["BRO", 3]], "project": pid, "manual": manual, "n_messages": 40}


def watch(**more):
    return {"name": "S", "url": "https://example.com/s", "auto_export": False, "log": [], "moments": [], **more}


def test_overlap_is_how_much_of_the_shorter_clip_the_other_covers():
    assert overlap(0, 48, 0, 60) == 1.0 and overlap(0, 60, 100, 160) == 0.0
    assert round(overlap(100, 160, 130, 190), 2) == 0.5 and overlap(0, 10, 3, 100) == 0.7


def test_a_second_spike_of_the_same_moment_is_not_a_second_clip(api):
    sw, store = api.app.streams, api.app.store
    pid = sw._make_project({"name": "w"}, "/nowhere.ts", "IShowSpeed live")
    w = watch()
    sw._add_clip(w, plan(0.0, 48.0, 80, pid))
    assert len(store.get(pid)["clips"]) == 1
    sw._add_clip(w, plan(0.0, 60.0, 86, pid))                                       # the same burst, a stronger spike, the clip was not exported yet: the clip becomes that
    clips = store.get(pid)["clips"]
    assert len(clips) == 1 and clips[0]["score"] == 86.0 and (clips[0]["start"], clips[0]["end"]) == (0.0, 60.0) and clips[0]["uid"] == 1
    sw._add_clip(w, plan(10.0, 50.0, 60, pid))                                      # a weaker look at it: nothing is added
    assert len(store.get(pid)["clips"]) == 1 and w["log"][-1].startswith("Same moment as clip 1")
    sw._add_clip(w, plan(100.0, 160.0, 70, pid))                                    # a different moment is a new clip
    assert len(store.get(pid)["clips"]) == 2
    sw._add_clip(w, plan(5.0, 40.0, 50, pid, manual=True))                          # Clip now is yours: always made
    assert len(store.get(pid)["clips"]) == 3 and store.get(pid)["clips"][2]["manual"] is True


def test_a_clip_that_is_exported_or_posted_is_never_replaced_by_the_second_spike(api):
    sw, store = api.app.streams, api.app.store
    pid = sw._make_project({"name": "w"}, "/nowhere.ts", "IShowSpeed live")
    w = watch()
    sw._add_clip(w, plan(0.0, 48.0, 50, pid))
    store.update(pid, lambda q: q["clips"][0].update(render="done", file="clip_01.mp4"))
    sw._add_clip(w, plan(0.0, 60.0, 90, pid))
    clips = store.get(pid)["clips"]
    assert len(clips) == 1 and clips[0]["score"] == 50.0 and clips[0]["render"] == "done"


def test_duplicates_that_are_already_there_are_put_aside_and_the_best_one_stays(api):
    sw, store = api.app.streams, api.app.store
    pid = sw._make_project({"name": "w"}, "/nowhere.ts", "IShowSpeed live")

    def clip(i, start, end, score, render="done", **more):
        return {"start": start, "end": end, "score": score, "title": f"c{i}", "hook": "", "render": render, "uid": i, "reason": "Chat went faster", **more}
    store.update(pid, lambda q: q.update(clips=[
        clip(1, 0.0, 48.0, 80),                                   # the same moment as 2: the weaker one goes
        clip(2, 0.0, 60.0, 86),
        clip(3, 200.0, 230.0, 50, "none"),                        # another moment: stays
        clip(4, 300.0, 330.0, 10, reason="You pressed Clip now. Rating 10.", manual=True),   # by hand: stays
        clip(5, 0.0, 55.0, 70, "rendering"),                      # being exported: left alone
        clip(6, 400.0, 430.0, 20, youtube={"id": "abc", "channel": "x"}),   # posted: stays
        clip(7, 405.0, 425.0, 99, "none"),                        # the same moment as the posted one: the posted one wins, even with a lower rating
    ]))
    assert sw.merge_duplicates() == 2
    c = store.get(pid)["clips"]
    assert [bool(x.get("skipped")) for x in c] == [True, False, False, False, False, False, True]
    assert c[0]["skipped_why"] == "Same moment as clip 2" and c[6]["skipped_why"] == "Same moment as clip 6" and sw.merge_duplicates() == 0
    store.update(pid, lambda q: q["clips"].append(clip(8, 310.0, 340.0, 95, "none")))                  # an automatic clip over a stretch you clipped by hand: yours is the clip
    assert sw.merge_duplicates() == 1 and store.get(pid)["clips"][7]["skipped_why"] == "Same moment as clip 4"
    # bringing one back on purpose is respected
    assert api.call("POST", f"/api/projects/{pid}/clips/0/skip", {"skip": False})[0] == 200
    assert sw.merge_duplicates() == 0 and not store.get(pid)["clips"][0].get("skipped")
