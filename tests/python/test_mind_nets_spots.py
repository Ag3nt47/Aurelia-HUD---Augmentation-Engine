"""Where lettering stands, in looks that take turns: every place is seen, nothing is cut in two, and a word is one box."""

import types

import cv2
import numpy as np
import pytest

from aurelia.mind import nets as module
from aurelia.mind.nets import LOOKS, Nets, _one_each

WIDE, TALL = 1920, 1080


class Forgets(dict):
    def __setitem__(self, *_):
        pass


def nets(sure=0.97, sign=0.9):
    """The detector here takes for lettering what is white in the picture, and the reader has ``sign`` for whatever it is shown."""
    found = Nets(types.SimpleNamespace(), 1)
    asked, read = [], []

    def run(_, given):
        tall, wide = given["x"].shape[2:]
        asked.append((wide, tall))
        return [np.where(given["x"][:, :1] > 1.0, np.float32(sure), np.float32(0.0))]

    def line(reader, strip, turned, soon):
        read.append(strip.shape[:2])
        return ("A", sign) if sign else ("", 0.0)
    found._views = Forgets()                        # the same picture over and over is looked at each time here
    found._net = lambda *a, **k: types.SimpleNamespace(run=run)
    found._line = line
    return found, asked, read


def street(*signs):
    picture = np.zeros((TALL, WIDE, 3), np.uint8)
    for x, y, w, h in signs:
        cv2.rectangle(picture, (x, y), (x + w - 1, y + h - 1), (255, 255, 255), -1)
    return picture


def covers(box, sign):
    return box[0] <= sign[0] + 2 and box[1] <= sign[1] + 2 and box[0] + box[2] >= sign[0] + sign[2] - 2 and box[1] + box[3] >= sign[1] + sign[3] - 2


@pytest.mark.parametrize("sign", [(40, 40, 70, 14), (930, 420, 90, 14), (1820, 30, 70, 14), (900, 800, 120, 14), (30, 850, 80, 16), (960, 455, 60, 14)])
def test_every_place_is_looked_at_from_near_within_four_turns_and_told_in_the_pictures_own_pixels(sign):
    found = nets()[0]
    boxes = [box for turn in range(4) for box in found.spots(street(sign), turn)]
    assert any(covers(box, sign) and box[2] < 2 * sign[2] for box in boxes)
    assert all(box[0] < sign[0] + sign[2] and sign[0] < box[0] + box[2] and box[1] < sign[1] + sign[3] and sign[1] < box[1] + box[3] for box in boxes)


def test_what_a_cut_goes_through_is_left_to_a_look_that_has_all_of_it():
    sign = (900, 200, 160, 40)                          # the middle of the picture, where the cuts meet
    found = nets()[0]
    for turn in range(4):
        assert all(covers(box, sign) for box in found.spots(street(sign), turn))


def test_no_turn_costs_more_than_the_others_by_much():
    found, asked, _ = nets()
    cost = []
    for turn in range(len(LOOKS)):
        asked.clear()
        found.spots(street(), turn)
        cost.append(sum(wide * tall for wide, tall in asked))
    assert max(cost) < 1.15 * min(cost) and max(cost) < 800_000


def test_near_vehicles_get_a_look_of_their_own_by_turns_and_far_ones_none():
    found, asked, _ = nets()
    found.spots(street(), 0)
    usual = len(asked)
    near, second, far = (1, "tram", (300, 300, 1200, 500)), (2, "bus", (1400, 300, 520, 300)), (3, "car", (100, 500, 90, 60))
    for carriers, shapes in (((far,), []), ((far, second, near), [(640, 256), (640, 384)]), ((near,), [(640, 256), (640, 160)])):
        got = []
        for turn in (0, 2):
            asked.clear()
            found.spots(street(), turn, carriers)
            got += asked[usual:]
        assert got == shapes
    asked.clear()
    found.spots(street(), 0, [(1, "tram", (-50, -20, 2100, 1200))])         # larger than the picture
    assert len(asked) == usual + 1


def test_what_the_detector_doubts_and_the_reader_sees_no_sign_in_is_no_lettering():
    window, word = (300, 200, 60, 60), (600, 200, 260, 30)
    assert not [box for turn in range(4) for box in nets(sure=0.8, sign=0.0)[0].spots(street(window), turn)]
    assert nets(sure=0.8, sign=0.4)[0].spots(street(window), 0)
    assert nets(sure=0.8, sign=0.0)[0].spots(street(word), 0)                # blurred, perhaps, but of the shape of a line
    found, _, read = nets(sure=0.98, sign=0.0)
    assert found.spots(street(window), 0) and not read                       # no time is spent on what is clear


def test_looks_and_letters_of_one_word_are_one_box_and_lines_stay_apart():
    assert _one_each([((100, 100, 80, 20), 0.9), ((98, 99, 86, 22), 0.95)]) == [((98, 99, 86, 22), 0.95)]
    assert _one_each([((100, 100, 20, 30), 0.9), ((124, 101, 20, 30), 0.97), ((148, 100, 22, 30), 0.9)]) == [((100, 100, 70, 31), 0.97)]
    assert len(_one_each([((100, 100, 90, 30), 0.9), ((215, 100, 90, 30), 0.9)])) == 2
    assert len(_one_each([((100, 100, 90, 30), 0.9), ((195, 100, 90, 60), 0.9)])) == 2
    whole, first, second = ((100, 100, 300, 60), 0.9), ((100, 102, 100, 56), 0.97), ((220, 102, 180, 56), 0.97)
    assert sorted(_one_each([whole, first, second])) == [first, second]
    assert [box[0] for box in sorted(_one_each([whole, first]))] == [(100, 102, 100, 56), (200, 100, 200, 60)]      # and what is beside it
    lines = [((100, 100, 200, 20), 0.9), ((100, 126, 180, 20), 0.9)]
    assert sorted(_one_each([((96, 96, 210, 56), 0.9), *lines])) == lines


def test_a_picture_of_another_size_costs_the_same():
    found, asked, _ = nets()
    found.spots(np.zeros((720, 1280, 3), np.uint8), 0)
    small = list(asked)
    asked.clear()
    found.spots(np.zeros((2160, 3840, 3), np.uint8), 0)
    assert small == asked and module.SIDE == 640


def test_a_part_in_which_nothing_moves_is_not_looked_at_again_each_time(monkeypatch):
    one, looks = Nets(types.SimpleNamespace(), 1), []
    monkeypatch.setattr(one, "_chart", lambda piece, scale, soft=0.0: looks.append(1) or np.zeros((32, 32), np.float32))
    street = np.random.default_rng(2).integers(60, 90, (720, 1280, 3), np.uint8)
    whole = (0.0, 0.0, 1.0, 1.0)
    for _ in range(module.KEPT + 1):
        one._spots_in(street, whole, 0.5, False)
    assert len(looks) == 1
    one._spots_in(street, whole, 0.5, False)                    # now and then it is, all the same
    assert len(looks) == 2
    street[300:380, 500:620] = 250                              # a sign lights up
    one._spots_in(street, whole, 0.5, False)
    assert len(looks) == 3


def test_one_network_that_is_being_opened_holds_up_no_other(monkeypatch):
    import threading
    opens, goes_on, made = threading.Event(), threading.Event(), []

    def session(path, make):
        made.append(path)
        if path == "clothes":
            opens.set()
            assert goes_on.wait(5)
        return path
    monkeypatch.setattr(module.card, "session", session)
    one = Nets(types.SimpleNamespace(file=lambda key, name: key), 1)
    slow = [threading.Thread(target=one._net, args=("clothes", "x.onnx")) for _ in range(2)]
    for thread in slow:
        thread.start()
    assert opens.wait(5)
    asked = threading.Thread(target=one._net, args=("reader", "y.onnx"))
    asked.start()
    asked.join(2)
    assert not asked.is_alive()
    goes_on.set()
    for thread in slow:
        thread.join(5)
    assert sorted(made) == ["clothes", "reader"] and one._net("clothes", "x.onnx") == "clothes"
