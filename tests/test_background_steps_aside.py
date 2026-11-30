"""The clips of a watched stream step aside between two clips when something you started yourself is waiting."""
import json

from wantedclip.gui import jobs as jobs_mod
from wantedclip.gui.store import Store


def setup(tmp_path, monkeypatch):
    store = Store(tmp_path / "home")
    src = tmp_path / "rec.mp4"
    src.write_bytes(b"x")
    clips = [{"start": i * 10, "end": i * 10 + 8, "score": 1, "title": f"c{i}", "hook": "", "render": "queued", "uid": i + 1} for i in range(3)]
    p = store.create(title="s", source=str(src), url=None, settings={}, export={"reframe": "center", "caption_style": "none", "hook": False})
    store.update(p["id"], lambda q: q.update(clips=clips, stream=False, status="rendering"))
    (store.dir(p["id"]) / "transcript.json").write_text(json.dumps({"words": []}), encoding="utf-8")
    made = []
    monkeypatch.setattr(jobs_mod, "probe", lambda *_a, **_k: object())
    monkeypatch.setattr(jobs_mod.pipeline, "render_clips", lambda *a, **k: (made.append(a[5][0]) or [{"file": f"clip_{a[5][0]}.mp4", "layout": "center"}]))
    monkeypatch.setattr(jobs_mod.Manager, "write_notes", lambda *a, **k: None)
    monkeypatch.setattr(jobs_mod.Manager, "_copy_to_folder", lambda *a, **k: None)
    monkeypatch.setattr(jobs_mod.Manager, "_get_detector", lambda *a, **k: None)
    return store, p["id"], made


def manager(store, monkeypatch):
    monkeypatch.setattr(jobs_mod.Manager, "_loop", lambda self: None)             # no worker thread: the test runs the render by hand
    m = jobs_mod.Manager(store)
    while not m.q.empty():                                                          # the project was left "rendering", so starting up queued it again: start from an empty queue
        m.q.get()
    return m


def test_a_stream_render_lets_your_job_go_between_two_clips(tmp_path, monkeypatch):
    store, pid, made = setup(tmp_path, monkeypatch)
    m = manager(store, monkeypatch)
    import threading
    orig = jobs_mod.pipeline.render_clips

    def render_then_you_start_something(*a, **k):
        out = orig(*a, **k)
        m._put(False, ("analyze", "mine", None))                                    # while the first clip is made, you start a project
        return out
    monkeypatch.setattr(jobs_mod.pipeline, "render_clips", render_then_you_start_something)
    m._render(pid, [0, 1, 2], threading.Event(), background=True)
    assert made == [0]                                                              # one clip, then it stepped aside
    waiting = []
    while not m.q.empty():
        waiting.append(m.q.get())
    assert [(w[0], w[2], w[3]) for w in waiting] == [(0, "analyze", "mine"), (1, "render", pid)]       # yours first, then the rest of the stream's clips
    assert waiting[1][4] == [1, 2]
    assert store.get(pid)["status"] == "rendering"                                  # it is not marked finished


def test_your_own_export_is_never_cut_short(tmp_path, monkeypatch):
    store, pid, made = setup(tmp_path, monkeypatch)
    m = manager(store, monkeypatch)
    import threading
    m._put(False, ("analyze", "other", None))                                      # something else of yours is waiting
    m._render(pid, [0, 1, 2], threading.Event(), background=False)
    assert made == [0, 1, 2] and store.get(pid)["status"] == "ready"


def test_a_stream_render_with_nobody_waiting_runs_all_its_clips(tmp_path, monkeypatch):
    store, pid, made = setup(tmp_path, monkeypatch)
    m = manager(store, monkeypatch)
    import threading
    m._render(pid, [0, 1, 2], threading.Event(), background=True)
    assert made == [0, 1, 2]
