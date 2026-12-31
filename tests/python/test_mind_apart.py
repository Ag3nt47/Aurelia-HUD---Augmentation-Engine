"""Networks in a process of their own."""

import gc
import threading
import time

import numpy as np
import pytest

from aurelia.mind import apart
from test_quiet import _tiny

pytest.importorskip("onnxruntime")


@pytest.fixture
def net(tmp_path, monkeypatch):
    monkeypatch.setattr(apart, "ON", True)
    monkeypatch.setattr(apart, "_houses", {soon: apart._House(soon) for soon in (True, False)})
    path = tmp_path / "tiny.onnx"
    path.write_bytes(_tiny())
    made = []
    yield lambda soon=False: made.append(1) or apart.session(path, 1, soon, lambda: pytest.fail("it was made in the HUD's own process"))
    for house in apart._houses.values():
        if house._child is not None:
            house._child.close(at_once=True)


def until(test, seconds=8.0):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(0.02)
    return test()


def test_it_answers_from_its_own_process_and_several_at_once(net):
    one, two = net(), net(soon=True)
    assert [i.name for i in one.get_inputs()] == ["x"]
    children = {house._child.pid for house in apart._houses.values()}
    assert len(children) == 2                                       # what is waited for does not stand behind the rest
    got = {}
    threads = [threading.Thread(target=lambda n=n: got.update({n: one.run(["y"], {"x": np.full((n, 3), n, np.float32)})[0]})) for n in range(1, 9)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert all(got[n].shape == (n, 3) and (got[n] == n).all() for n in range(1, 9))
    assert (two.run(None, {"x": np.ones(4, np.float32)})[0] == 1).all()
    with pytest.raises(RuntimeError):
        one.run(["nothing by this name"], {"x": np.ones(4, np.float32)})
    assert (one.run(None, {"x": np.ones(4, np.float32)})[0] == 1).all()


def test_its_memory_goes_back_with_the_last_network(net):
    one, two = net(), net()
    process = apart._houses[False]._child._process
    del one
    gc.collect()
    assert not until(lambda: process.poll() is not None, 0.6) and (two.run(None, {"x": np.ones(2, np.float32)})[0] == 1).all()
    del two
    gc.collect()
    assert until(lambda: process.poll() is not None)
    again = net()                                                   # and it comes again when it is needed
    assert (again.run(None, {"x": np.ones(2, np.float32)})[0] == 1).all()


def test_a_process_that_ends_takes_nothing_with_it(net):
    one = net()
    house = apart._houses[False]
    turn = house.turn
    house._child._process.kill()
    assert until(lambda: house.turn > turn)
    assert (one.run(None, {"x": np.ones(2, np.float32)})[0] == 1).all()


def test_where_there_can_be_no_other_process_it_runs_here(net, tmp_path, monkeypatch):
    monkeypatch.setattr(apart.Child, "start", lambda self: (_ for _ in ()).throw(OSError("not allowed")))
    here = apart.load(str(tmp_path / "tiny.onnx"), 1, False)
    one = apart.session(tmp_path / "tiny.onnx", 1, False, lambda: here)
    assert one.get_inputs()[0].name == "x" and (one.run(None, {"x": np.ones(2, np.float32)})[0] == 1).all()
