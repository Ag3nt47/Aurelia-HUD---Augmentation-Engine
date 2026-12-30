"""The graphics card: only where it is quicker and sees the same, and never again when it took her down."""

import hashlib
import json
import sys
import time
import types
import zipfile

import numpy as np
import pytest

from aurelia.mind import card


class Net:
    def __init__(self, answer, took=0.0, provider="CPUExecutionProvider", fails=False):
        self.answer, self.took, self.provider, self.fails, self.runs = answer, took, provider, fails, 0

    def get_providers(self):
        return [self.provider]

    def get_inputs(self):
        return ["x"]

    def run(self, wanted, given):
        self.runs += 1
        if self.fails:
            raise RuntimeError("the device was removed")
        time.sleep(self.took)
        return [self.answer]


SEEN = np.linspace(0, 1, 200, dtype=np.float32)


def on(tmp_path, there, here):
    return card.OnCard("net.onnx", tmp_path, lambda: there, lambda: here)


def known(tmp_path):
    return json.loads((tmp_path / card.KNOWN).read_text()).get("net.onnx") if (tmp_path / card.KNOWN).exists() else None


def test_a_quicker_card_that_sees_the_same_is_kept(tmp_path):
    there, here = Net(SEEN + 1e-4, 0.0, "DmlExecutionProvider"), Net(SEEN, 0.05)
    net = on(tmp_path, there, here)
    assert np.allclose(net.run(None, {})[0], SEEN) and known(tmp_path) == "card" and not (tmp_path / card.TRYING).exists()
    net.run(None, {})
    assert here.runs == 1 and there.runs == 3
    there.fails = True                                      # the driver was updated under her
    assert np.allclose(net.run(None, {})[0], SEEN) and here.runs == 2 and known(tmp_path) == "processor"


@pytest.mark.parametrize("there", [Net(SEEN, 0.05, "DmlExecutionProvider"), Net(SEEN * 0.5, 0.0, "DmlExecutionProvider"), Net(np.full(200, np.nan), 0.0, "DmlExecutionProvider"),
                                   Net(SEEN, 0.0, "DmlExecutionProvider", fails=True)], ids=["slower", "sees something else", "sees nothing", "fails"])
def test_any_other_card_is_left(tmp_path, there):
    here = Net(SEEN, 0.01)
    net = on(tmp_path, there, here)
    assert np.allclose(net.run(None, {})[0], SEEN) and known(tmp_path) == "processor"
    runs = there.runs
    net.run(None, {})
    assert there.runs == runs and not (tmp_path / card.TRYING).exists()


def test_no_card_is_no_fault(tmp_path):
    net = on(tmp_path, Net(SEEN), Net(SEEN))                # the library falls back by itself
    assert np.allclose(net.run(None, {})[0], SEEN) and known(tmp_path) is None


def packed(folder):
    folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(folder / card.WHEEL, "w") as wheel:
        wheel.writestr("onnxruntime/__init__.py", "from_card = True\n")
    whole = (folder / card.WHEEL).read_bytes()
    return {card.WHEEL: ("https://example.com/x.whl", len(whole), hashlib.sha256(whole).hexdigest())}


@pytest.fixture
def clean(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(card, "_folder", None)
    monkeypatch.delitem(sys.modules, "onnxruntime", raising=False)


def test_the_other_build_comes_first_once_it_is_there(tmp_path, clean):
    wanted = packed(tmp_path / "card")
    assert not card.prepare(tmp_path / "nothing", wanted)
    assert card.prepare(tmp_path / "card", wanted) and sys.path[0] == str(tmp_path / "card" / card.LIBRARY)


def test_it_is_too_late_when_the_library_is_loaded(tmp_path, clean, monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", types.ModuleType("onnxruntime"))
    assert not card.prepare(tmp_path / "card", packed(tmp_path / "card"))


def test_a_card_that_took_her_down_twice_is_left_alone(tmp_path, clean):
    folder = tmp_path / "card"
    wanted = packed(folder)
    (folder / card.TRYING).touch()
    assert card.prepare(folder, wanted)                     # once may be that she was closed
    (folder / card.TRYING).touch()
    assert not card.prepare(folder, wanted) and not card.prepare(folder, wanted)


def test_what_was_taken_away_leaves_nothing_behind(tmp_path, clean):
    folder = tmp_path / "card"
    wanted = packed(folder)
    assert card.prepare(folder, wanted)
    (folder / card.WHEEL).unlink()
    assert not card.prepare(folder, wanted) and not (folder / card.LIBRARY).exists()


def test_there_is_a_build_for_windows_and_none_elsewhere():
    for version in ((3, 11), (3, 12), (3, 13), (3, 14)):
        (address, size, digest), = card.files("win32", "AMD64", version).values()
        assert f"cp{version[0]}{version[1]}-win_amd64" in address and size > 2e7 and len(digest) == 64
    assert not card.files("linux", "x86_64", (3, 12)) and not card.files("win32", "ARM64", (3, 12)) and not card.files("win32", "AMD64", (3, 10))


def test_without_it_everything_stays_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(card, "_folder", None)
    here = object()
    assert card.session(tmp_path / "net.onnx", lambda: here) is here
