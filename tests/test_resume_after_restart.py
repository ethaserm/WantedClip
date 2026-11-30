"""A project that was in the middle of something when the app closed (an update, a restart, a crash) carries on by itself instead of being cancelled."""
import time

import pytest

from wantedclip.gui import jobs as jobs_mod
from wantedclip.gui.store import Store


@pytest.fixture
def queued(monkeypatch):
    """Manager with its work replaced by a note of what it was asked to do (nothing heavy runs)."""
    seen = []
    monkeypatch.setattr(jobs_mod.Manager, "_analyze", lambda self, pid, ev: seen.append(("analyze", pid)))
    monkeypatch.setattr(jobs_mod.Manager, "_render", lambda self, pid, idx, ev, **kw: seen.append(("render", pid, list(idx))))
    return seen


def project(store, **fields):
    p = store.create(title="t", source=fields.pop("source", None), url=fields.pop("url", None), settings={}, export={})
    store.update(p["id"], lambda q: q.update(fields))
    return p["id"]


def wait(seen, n=1, seconds=5):
    end = time.time() + seconds
    while len(seen) < n and time.time() < end:
        time.sleep(0.05)
    return seen


def test_a_link_project_that_was_downloading_starts_again_by_itself(tmp_path, queued):
    store = Store(tmp_path / "home")
    pid = project(store, url="https://www.youtube.com/watch?v=abc", status="analyzing", stage="download", progress=0.3)
    jobs_mod.Manager(store)
    assert wait(queued) == [("analyze", pid)]
    p = store.get(pid)
    assert p["status"] != "error" and len(p["resumed"]) == 1


def test_a_file_project_whose_file_is_gone_is_marked_interrupted(tmp_path, queued):
    store = Store(tmp_path / "home")
    pid = project(store, source=str(tmp_path / "gone.mp4"), status="analyzing")
    jobs_mod.Manager(store)
    p = store.get(pid)
    assert p["status"] == "error" and "interrupted" in p["error"] and not queued


def test_exports_that_were_running_are_queued_again(tmp_path, queued):
    store = Store(tmp_path / "home")
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    clips = [{"start": 0, "end": 5, "score": 1, "title": "a", "hook": "", "render": "rendering"}, {"start": 6, "end": 9, "score": 1, "title": "b", "hook": "", "render": "done"},
             {"start": 10, "end": 14, "score": 1, "title": "c", "hook": "", "render": "queued"}]
    pid = project(store, source=str(f), status="rendering", clips=clips)
    jobs_mod.Manager(store)
    assert wait(queued) == [("render", pid, [0, 2])]


def test_it_does_not_loop_when_something_keeps_closing_the_app(tmp_path, queued):
    store = Store(tmp_path / "home")
    pid = project(store, url="https://www.youtube.com/watch?v=abc", status="analyzing", resumed=[time.time() - 60, time.time() - 30])
    jobs_mod.Manager(store)
    p = store.get(pid)
    assert p["status"] == "error" and not queued                                  # twice in the last hour already: no third time
    old = project(store, url="https://www.youtube.com/watch?v=def", status="analyzing", resumed=[time.time() - 7200, time.time() - 5400])
    jobs_mod.Manager(store)
    assert wait(queued) == [("analyze", old)]                                     # but those were long ago


def test_a_finished_project_and_a_stream_project_are_left_alone(tmp_path, queued):
    store = Store(tmp_path / "home")
    done = project(store, status="ready")
    stream = project(store, url="https://twitch.tv/x", status="analyzing", stream=True)
    jobs_mod.Manager(store)
    assert store.get(done)["status"] == "ready" and not queued                    # (a stream's clips are re-queued by the stream code itself)
    assert store.get(stream)["status"] == "error"
