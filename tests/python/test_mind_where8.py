"""The lighter finder of lettering: used on the processor, and never in the way when it cannot be opened."""

from pathlib import Path

import numpy as np
import pytest

from aurelia.mind import apart, nets


class Shelf:
    def file(self, key, name):
        return Path("/shelf") / key / name


@pytest.fixture
def opened(monkeypatch):
    got = []
    monkeypatch.setattr(nets.card, "session", lambda path, on_processor: on_processor())
    monkeypatch.setattr(nets.apart, "session", lambda path, threads, soon, make: got.append(Path(path).name) or "a network")
    return got


def test_lettering_is_found_with_the_light_network_and_everything_else_is_as_it_was(opened):
    of = nets.Nets(Shelf(), 2)
    assert of._net("reader", "where.onnx") == "a network"
    of._net("reader", "what.onnx")
    assert opened == ["where8.onnx", "what.onnx"]


def test_the_whole_network_steps_in_when_the_light_one_does_not_open(monkeypatch, opened):
    def session(path, threads, soon, make):
        opened.append(Path(path).name)
        if Path(path) == nets.LIGHT:
            raise RuntimeError("no such layer")
        return "the whole one"
    monkeypatch.setattr(nets.apart, "session", session)
    assert nets.Nets(Shelf(), 2)._net("reader", "where.onnx") == "the whole one"
    assert opened == ["where8.onnx", "where.onnx"]


def test_a_graphics_card_gets_the_whole_network(monkeypatch):
    got = []
    monkeypatch.setattr(nets.card, "session", lambda path, on_processor: got.append(path.name) or "on the card")
    assert nets.Nets(Shelf(), 2)._net("reader", "where.onnx") == "on the card" and got == ["where.onnx"]


def test_the_light_network_really_finds_lettering():
    pytest.importorskip("onnxruntime")
    import cv2
    picture = np.full((320, 640, 3), 235, np.uint8)
    cv2.putText(picture, "BAKERY", (150, 180), cv2.FONT_HERSHEY_DUPLEX, 3.0, (20, 20, 20), 6, cv2.LINE_AA)
    given = (picture.astype(np.float32) / 255 - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    chart = apart.load(str(nets.LIGHT), 1, False).run(None, {"x": given.transpose(2, 0, 1)[None]})[0][0, 0]
    assert chart.shape == (320, 640) and chart[130:170, 180:460].mean() > 0.5 and chart[:80].max() < 0.3
