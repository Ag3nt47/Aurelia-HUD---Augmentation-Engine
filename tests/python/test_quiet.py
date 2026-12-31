"""Heavy counting steps back, and comes forward again."""

import os
import sys
import threading

import pytest

from aurelia import quiet


@pytest.mark.skipif(not (sys.platform.startswith("linux") or sys.platform == "win32"), reason="threads are not told apart here")
def test_only_the_threads_a_network_brought_are_put_back():
    import numpy
    onnxruntime = pytest.importorskip("onnxruntime")
    assert numpy and threading.get_native_id() in quiet.threads()
    before, own = quiet.threads(), 0 if sys.platform == "win32" else os.getpriority(os.PRIO_PROCESS, threading.get_native_id())
    def make():
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 3
        return onnxruntime.InferenceSession(_tiny(), options, providers=["CPUExecutionProvider"])
    made = quiet.workers(make)
    new = quiet.threads() - before
    assert made is not None and new
    if sys.platform != "win32":
        assert {os.getpriority(os.PRIO_PROCESS, number) for number in new} == {max(own, 5)}
        assert os.getpriority(os.PRIO_PROCESS, threading.get_native_id()) == own


def test_counting_never_puts_the_thread_that_asks_behind(monkeypatch):
    levels = []
    monkeypatch.setattr(quiet, "mine", levels.append)
    with pytest.raises(ValueError):
        with quiet.counting():
            raise ValueError
    with quiet.counting(quiet.SOON):
        assert quiet.turns._busy[True] == 1
    assert not levels and quiet.turns._busy == {True: 0, False: 0}


def _tiny() -> bytes:
    """A network that gives back what it is given, written by hand."""
    def field(number, body): return bytes([number << 3 | 2, len(body)]) + body
    def value(name): return field(1, name) + field(2, field(1, b"\x08\x01" + field(2, b"")))
    graph = field(1, field(1, b"x") + field(2, b"y") + field(4, b"Identity")) + field(2, b"g") + field(11, value(b"x")) + field(12, value(b"y"))
    return b"\x08\x08" + field(7, graph) + field(8, b"\x10\x0d")


def test_starting_a_thread_does_not_wait_until_it_runs(monkeypatch):
    import threading
    import time
    from aurelia import quiet
    ran = threading.Event()
    quiet.start(threading.Thread(target=lambda: None, daemon=True))

    class Slow(threading.Thread):
        def start(self):
            time.sleep(0.6)                     # as on a computer that has its hands full
            super().start()
    began = time.monotonic()
    one = quiet.start(Slow(target=ran.set, daemon=True))
    assert time.monotonic() - began < 0.3 and quiet.under_way(one)
    assert ran.wait(5)
    one.join(5)
    assert not quiet.under_way(one) and not quiet.under_way(None)
