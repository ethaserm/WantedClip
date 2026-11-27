"""Closing the app (or the window) does not forget the streams being watched: they are written down and picked up again."""
import json
import time
import types

import pytest

from wantedclip.gui import streams as st
from wantedclip.gui.store import Store


def make(tmp_path, home="home"):
    store = Store(tmp_path / home)
    sw = st.StreamWatches(store, types.SimpleNamespace(), poll_live_every=0.05)
    sw.is_live = lambda url: False                                  # never live: the watches just wait, nothing touches the network
    return sw


def saved(sw):
    return json.loads(sw.memory.read_text(encoding="utf-8"))["watches"]


def wait_for(cond, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_running_watches_are_written_down_with_their_settings_and_a_stopped_one_is_not(tmp_path):
    sw = make(tmp_path)
    a = sw.start("https://www.twitch.tv/aaa", name="A", sensitivity=80, autoclip=70, buildup=30, auto_export=True, lookback=15, source="radar")
    b = sw.start("https://www.youtube.com/@bbb", name="B")
    got = saved(sw)
    assert [e["url"] for e in got] == ["https://www.twitch.tv/aaa", "https://www.youtube.com/@bbb"]
    assert (got[0]["sensitivity"], got[0]["autoclip"], got[0]["buildup"], got[0]["auto_export"], got[0]["lookback"], got[0]["source"]) == (80, 70, 30, True, 15, "radar")
    sw.stop(a["id"])
    assert [e["url"] for e in saved(sw)] == ["https://www.youtube.com/@bbb"]                      # you stopped A: it does not come back
    wait_for(lambda: all(w["status"] == "stopped" for w in sw.list() if w["id"] == a["id"]))
    sw.remove(a["id"])
    assert [e["url"] for e in saved(sw)] == ["https://www.youtube.com/@bbb"]
    sw.stop(b["id"])
    assert saved(sw) == []


def test_after_the_app_is_closed_and_opened_again_the_streams_are_watched_again(tmp_path):
    first = make(tmp_path)
    first.start("https://www.twitch.tv/aaa", name="A", sensitivity=80, autoclip=70, buildup=30, auto_export=False, source="radar")
    first.start("https://www.twitch.tv/bbb", name="B")
    gone = first.start("https://www.twitch.tv/ccc", name="C")
    first.stop(gone["id"])
    # the window is closed: nothing is told to stop. A new run of the app starts from what was written down.
    second = make(tmp_path)
    assert second.list() == [] and second.resume() == 2
    by_url = {w["url"]: w for w in second.list()}
    assert set(by_url) == {"https://www.twitch.tv/aaa", "https://www.twitch.tv/bbb"}
    a = by_url["https://www.twitch.tv/aaa"]
    assert (a["name"], a["sensitivity"], a["autoclip"], a["buildup"], a["auto_export"], a["source"]) == ("A", 80, 70, 30, False, "radar")
    assert any("Picked up again after the app was closed" in line for line in a["log"])
    assert {e["url"] for e in saved(second)} == set(by_url)                                       # and they are written down again


def test_a_stream_that_was_being_recorded_is_looked_back_at_for_the_minutes_missed(tmp_path):
    sw = make(tmp_path)
    now = time.time()
    sw.memory.parent.mkdir(parents=True, exist_ok=True)
    entry = {"sensitivity": 75, "autoclip": 60, "buildup": 15, "auto_export": True, "quality": 720, "lookback": 0, "source": ""}
    sw.memory.write_text(json.dumps({"watches": [
        {**entry, "url": "https://www.twitch.tv/recent", "name": "recent", "recording": True, "last_seen": now - 300},       # closed 5 minutes ago
        {**entry, "url": "https://www.twitch.tv/old", "name": "old", "recording": True, "last_seen": now - 3 * 3600},        # long ago: nothing to rewind to
        {**entry, "url": "https://www.twitch.tv/waiting", "name": "waiting", "recording": False, "last_seen": now - 300},    # was only waiting
        {**entry, "url": "https://www.twitch.tv/moments", "name": "moments", "recording": True, "last_seen": now - 20}]}), encoding="utf-8")
    assert sw.resume() == 4
    looks = {w["name"]: w["lookback"] for w in sw.list()}
    assert looks == {"recent": 7, "old": 0, "waiting": 0, "moments": 2}


def test_a_stream_that_ended_while_the_app_was_closed_is_not_brought_back_for_ever(tmp_path):
    sw = make(tmp_path)
    url = "https://www.youtube.com/watch?v=abc123"
    sw.start(url, name="one stream")
    sw._checks[url] = ("ended", "That stream has ended (it is a finished video now).", time.time())       # what the next look at it says
    w = wait_for(lambda: next((x for x in sw.list() if x["status"] == "stopped"), None))
    assert "already ended" in w["message"]
    assert wait_for(lambda: saved(sw) == [])                                                                # so the next start does not try it again (written a moment after it shows as stopped)


def test_a_damaged_or_missing_memory_is_ignored_and_the_cap_still_holds(tmp_path):
    sw = make(tmp_path)
    assert sw.resume() == 0                                                                                 # nothing written yet
    sw.memory.parent.mkdir(parents=True, exist_ok=True)
    sw.memory.write_text("{not json", encoding="utf-8")
    assert sw.resume() == 0
    many = [{"url": f"https://www.twitch.tv/c{i}", "name": f"c{i}"} for i in range(30)] + [{"url": "not a link"}, "junk", {"name": "no url"}]
    sw.memory.write_text(json.dumps({"watches": many}), encoding="utf-8")
    assert sw.resume() == st.MAX_WATCHES and sw.active_count() == st.MAX_WATCHES
