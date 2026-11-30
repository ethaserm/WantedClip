"""The exporter restarts itself if it stopped, says what it is busy with, and clears clips that wait for nothing."""
import threading
import time

from wantedclip.gui import jobs as jobs_mod
from wantedclip.gui.store import Store


def project(store, render):
    p = store.create(title="ohnePixel", source=None, url=None, settings={}, export={})
    clips = [{"start": 1.0, "end": 9.0, "score": 1, "title": "a", "hook": "", "render": render, "uid": 1}]
    store.update(p["id"], lambda q: q.update(stream=True, clips=clips, status="rendering", message="Waiting to export: 3 other jobs first"))
    return p["id"]


def test_a_stopped_worker_is_started_again_when_a_job_is_added(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_mod.Manager, "_loop", lambda self: None)               # the worker ends at once, as if it had died
    m = jobs_mod.Manager(Store(tmp_path / "home"))
    m._thread.join(2)
    assert not m._thread.is_alive()
    first = m._thread
    m._put(False, ("analyze", "x", None))
    assert m._thread is not first                                                    # a new worker was started


def test_clips_that_wait_for_nothing_are_put_back_after_a_few_seconds(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_mod.Manager, "_loop", lambda self: None)
    store = Store(tmp_path / "home")
    pid = project(store, "queued")
    m = jobs_mod.Manager(store)
    assert store.get(pid)["clips"][0]["render"] == "queued" or store.get(pid)["clips"][0]["render"] == "none"       # (starting up may already have tidied it)
    store.update(pid, lambda q: q["clips"][0].update(render="queued"))
    first = m.snapshot()
    assert first["healed"] == 0 and store.get(pid)["clips"][0]["render"] == "queued"         # not at once: a job may just be starting
    m._idle_since = time.time() - 20
    later = m.snapshot()
    assert later["healed"] == 1 and store.get(pid)["clips"][0]["render"] == "none" and store.get(pid)["status"] == "ready"


def test_the_snapshot_names_the_job_and_where_it_is(tmp_path, monkeypatch):
    store = Store(tmp_path / "home")
    pid = project(store, "rendering")
    gate, inside = threading.Event(), threading.Event()

    def slow(self, pid_, indexes, ev, background=False):
        inside.set()
        gate.wait(5)
    monkeypatch.setattr(jobs_mod.Manager, "_render", slow)
    m = jobs_mod.Manager(store)
    m.submit_render(pid, [0])
    assert inside.wait(5)
    snap = m.snapshot()
    gate.set()
    assert snap["alive"] and snap["current"]["title"] == "ohnePixel" and snap["current"]["kind"] == "render"
    assert any("slow" in w for w in snap["where"]) and snap["healed"] == 0                  # it names the function it is in
