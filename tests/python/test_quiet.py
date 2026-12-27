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
    before = quiet.threads()
    def make():
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 3
        return onnxruntime.InferenceSession(_tiny(), options, providers=["CPUExecutionProvider"])
    made = quiet.workers(make)
    new = quiet.threads() - before
    assert made is not None and new
    if sys.platform != "win32":
        # Native pools may create children from an already quiet worker. Those children
        # inherit its niceness before Aurelia sees them, so they can be quieter than the
        # requested level (10 rather than 5) without being a scheduling regression.
        assert all(os.getpriority(os.PRIO_PROCESS, number) >= 5 for number in new)
        assert os.getpriority(os.PRIO_PROCESS, threading.get_native_id()) == 0


@pytest.mark.parametrize(("level", "nice"), [(quiet.LOWEST, 5), (quiet.SOON, 2)])
def test_linux_workers_request_the_exact_niceness(monkeypatch, level, nice):
    seen = iter(({101}, {101, 202}))
    priorities = []
    monkeypatch.setattr(quiet.sys, "platform", "linux")
    monkeypatch.setattr(quiet, "threads", lambda: next(seen))
    monkeypatch.setattr(quiet.threading, "get_native_id", lambda: 101)
    monkeypatch.setattr(quiet.threading, "enumerate", lambda: [])
    monkeypatch.setattr(quiet.os, "setpriority", lambda which, who, value: priorities.append((which, who, value)))

    made = object()
    assert quiet.workers(lambda: made, level) is made
    assert priorities == [(os.PRIO_PROCESS, 202, nice)]


def test_counting_gives_back_what_it_took_even_when_it_fails(monkeypatch):
    levels = []
    monkeypatch.setattr(quiet, "mine", levels.append)
    with pytest.raises(ValueError):
        with quiet.counting():
            raise ValueError
    with quiet.counting(quiet.SOON):
        pass
    assert levels == [quiet.LOWEST, quiet.NORMAL, quiet.SOON, quiet.NORMAL]


def _tiny() -> bytes:
    """A network that gives back what it is given, written by hand."""
    def field(number, body): return bytes([number << 3 | 2, len(body)]) + body
    def value(name): return field(1, name) + field(2, field(1, b"\x08\x01" + field(2, b"")))
    graph = field(1, field(1, b"x") + field(2, b"y") + field(4, b"Identity")) + field(2, b"g") + field(11, value(b"x")) + field(12, value(b"y"))
    return b"\x08\x08" + field(7, graph) + field(8, b"\x10\x0d")
