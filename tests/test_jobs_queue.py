"""A project you start does not wait behind the clips of watched streams that are queued, and a wait says how many jobs are ahead."""
import itertools
import queue
import threading

from wantedclip.gui.jobs import Manager


def bare(running=0):
    m = Manager.__new__(Manager)                                              # no worker thread and no store: only the queue and the wording are looked at
    m.q, m._seq, m._lock = queue.PriorityQueue(), itertools.count(), threading.Lock()
    m._events = {f"running{i}": threading.Event() for i in range(running)}
    return m


def test_what_you_start_comes_before_the_clips_of_watched_streams():
    m = bare()
    m._put(True, ("render", "s1", [0]))                                      # two stream clips are waiting
    m._put(True, ("render", "s2", [0]))
    m._put(False, ("analyze", "mine", None))                                 # then you start a project
    order = []
    while not m.q.empty():
        order.append(m.q.get()[3])
    assert order == ["mine", "s1", "s2"]


def test_the_wait_says_how_many_jobs_are_in_front():
    assert bare()._wait_text("start") == "Waiting to start..."               # nothing in front: the plain words
    m = bare(running=1)
    assert "1 other job first" in m._wait_text("start")
    m._put(False, ("analyze", "a", None))
    assert "2 other jobs first" in m._wait_text("start")                      # the running one and one you started before
    m._put(True, ("render", "s1", [0]))
    assert "2 other jobs first" in m._wait_text("start")                      # a stream's clip waiting does NOT count against yours (yours goes first)
    assert "3 other jobs first" in m._wait_text("export", background=True)    # but it does for another stream clip
