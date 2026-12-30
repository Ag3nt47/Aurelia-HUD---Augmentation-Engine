"""The queue of work done ahead: one worker that makes way, results that are kept for a while and no longer."""

import threading
import time

from aurelia.mind.ahead import MOST_READY, MOST_WAITING, STALE_S, Ahead, Halted, Job, Ready


def wait(check, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_one_after_the_other_and_told_when_ready():
    told, at_once, most = [], [0], [0]
    queue = Ahead(told.append)

    def job(n):
        def do(turn):
            at_once[0] += 1
            most[0] = max(most[0], at_once[0])
            time.sleep(0.01)
            at_once[0] -= 1
            return Ready(f"thing {n}")
        return do
    for n in range(4):
        assert queue.add(Job(f"k{n}", job(n)))
    assert wait(lambda: len(told) == 4) and most[0] == 1
    assert [one.title for one in queue.ready()] == ["thing 3", "thing 2", "thing 1", "thing 0"] and not queue.busy
    queue.close()


def test_the_same_is_not_done_twice_unless_it_is_asked_for():
    count = []
    queue = Ahead()
    do = lambda turn: count.append(1) or "words"
    assert queue.add(Job("a", do)) and wait(lambda: queue.get("a"))
    assert not queue.add(Job("a", do)) and queue.get("a").text == "words"
    queue.drop("a")
    assert queue.ready() == [] and not queue.add(Job("a", do))       # thrown away: it does not come back by itself
    assert queue.add(Job("a", do, asked=True)) and wait(lambda: queue.get("a")) and len(count) == 2
    queue.close()


def test_while_there_is_no_room_nothing_runs_but_what_was_asked_for():
    ran = []
    queue = Ahead()
    queue.allow(False)
    queue.add(Job("a", lambda turn: ran.append("a")))
    queue.add(Job("b", lambda turn: ran.append("b"), asked=True))
    assert wait(lambda: ran == ["b"])
    time.sleep(0.05)
    assert ran == ["b"] and queue.busy == 1
    queue.allow(True)
    assert wait(lambda: ran == ["b", "a"])
    queue.close()


def test_a_running_job_stops_when_the_computer_is_needed_and_is_begun_again():
    began = []
    queue = Ahead()

    def do(turn):
        began.append(turn)
        if len(began) == 1:
            turn.stop.wait(4)
        turn.check()
        return "done"
    queue.add(Job("a", do))
    assert wait(lambda: began)
    queue.allow(False)
    assert wait(lambda: not queue.running) and queue.busy == 1 and not queue.ready()
    queue.allow(True)
    assert wait(lambda: queue.get("a")) and len(began) == 2
    queue.close()


def test_one_that_is_always_cut_short_is_given_up():
    count = []
    queue = Ahead()

    def do(turn):
        count.append(1)
        raise Halted()
    queue.add(Job("a", do))
    assert wait(lambda: not queue.busy) and len(count) == 4 and not queue.ready()
    queue.close()


def test_cancel_stops_what_runs_and_what_waits():
    gate = threading.Event()
    queue = Ahead()

    def do(turn):
        gate.set()
        turn.stop.wait(4)
        return Ready("too late")
    queue.add(Job("a", do))
    queue.add(Job("b", lambda turn: "b"))
    assert gate.wait(4) and queue.cancel() == 2
    assert wait(lambda: not queue.busy) and not queue.ready()        # what it gave afterwards is not kept either
    queue.close()


def test_a_fault_is_logged_without_its_words_and_the_next_one_runs(caplog):
    failed = []
    queue = Ahead(failed=failed.append)
    queue.add(Job("mail|1", lambda turn: 1 / 0))
    queue.add(Job("asked|x", lambda turn: (_ for _ in ()).throw(ValueError("the secret letter")), asked=True))
    queue.add(Job("ok", lambda turn: "fine"))
    assert wait(lambda: queue.get("ok")) and failed == ["asked|x"]
    assert "ValueError" in caplog.text and "secret letter" not in caplog.text
    queue.close()


def test_it_is_bounded_and_forgets():
    now = Clock()
    queue = Ahead(now=now, keep_s=100)
    queue.allow(False)
    for n in range(MOST_WAITING + 5):
        queue.add(Job(f"w{n}", lambda turn, n=n: str(n + 1)))
    assert queue.busy == MOST_WAITING
    now.t += STALE_S + 1
    queue.allow(True)
    assert queue.busy == 0                      # nobody needs what waited for so long
    for n in range(MOST_READY + 3):
        queue.add(Job(f"r{n}", lambda turn: "x"))
        assert wait(lambda: not queue.busy)
    assert len(queue.ready()) == MOST_READY and queue.get("r0") is None
    now.t += 101
    assert queue.ready() == []
    queue.close()


def test_closed_it_holds_nothing_and_takes_nothing():
    queue = Ahead()
    queue.add(Job("a", lambda turn: "x"))
    assert wait(lambda: queue.get("a"))
    queue.close()
    assert queue.ready() == [] and not queue.add(Job("b", lambda turn: "x"))


def test_at_rest_there_is_no_thread(monkeypatch):
    monkeypatch.setattr("aurelia.mind.ahead.IDLE_S", 0.02)
    queue = Ahead()
    assert queue._thread is None
    queue.add(Job("a", lambda turn: "x"))
    assert wait(lambda: queue.get("a")) and wait(lambda: queue._thread is None)
    assert queue.add(Job("b", lambda turn: "x")) and wait(lambda: queue.get("b"))       # and it comes back when there is something to do
    queue.close()
