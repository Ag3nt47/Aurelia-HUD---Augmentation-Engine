"""What lies under her own windows is put into the picture, as far as Windows can say."""

import time

import numpy as np

from aurelia.sense.beneath import Beneath, fits
from aurelia.sense.screen import Eyes, Glance

PAGE = np.random.default_rng(1).integers(0, 255, (300, 400, 3), np.uint8)


class Desk:
    """Two windows: a small one of another program at (250, 40), and a page behind it at (100, 0)."""

    def __init__(self):
        self.rects = {1: (0, 0, 60, 60), 2: (250, 40, 80, 60), 3: (100, 0, 400, 300)}
        self.user = type("User", (), {"IsHungAppWindow": staticmethod(lambda handle: 0)})

    def handles(self):
        return [1, 2, 3]

    def shown(self, handle):
        return True

    def pid(self, handle):
        return {1: 77, 2: 5, 3: 6}[handle]

    def rect(self, handle):
        return self.rects[handle]


def beneath(pictures):
    made = Beneath.__new__(Beneath)
    made._desktop = Desk()
    made._user, made.own, made._kept, made._not_before = made._desktop.user, {77}, {}, 0.0
    made._rect = made._desktop.rect
    made.asked = []

    def draw(handle, width, height):
        made.asked.append(handle)
        return pictures.get(handle)
    made._draw = draw
    return made


def seen():
    """The screen from (100, 0): the page, the small window on it, and one of hers over both."""
    whole = PAGE.copy()
    whole[40:100, 150:230] = 200
    shot, hidden = whole.copy(), np.zeros((300, 400), bool)
    hidden[60:160, 180:300] = True
    shot[hidden] = 9
    return whole, shot, hidden


def test_each_window_gives_its_own_part():
    whole, shot, hidden = seen()
    left = beneath({2: np.full((60, 80, 3), 200, np.uint8), 3: PAGE}).fill(shot, 100, 0, hidden)
    assert not left.any() and (shot == whole).all()


def test_a_window_that_comes_out_black_is_not_believed():
    _, shot, hidden = seen()
    left = beneath({2: np.full((60, 80, 3), 200, np.uint8), 3: np.zeros_like(PAGE)}).fill(shot, 100, 0, hidden)
    assert left[120, 250] and not left[70, 200] and (shot[120, 250] == 9).all()
    assert not fits(np.zeros((4, 4, 3), np.uint8), np.zeros((4, 4, 3), np.uint8), np.zeros((4, 4), bool))


def test_it_is_not_asked_all_the_time_but_whenever_it_matters():
    _, shot, hidden = seen()
    under = beneath({2: np.full((60, 80, 3), 200, np.uint8), 3: PAGE})
    under.fill(shot.copy(), 100, 0, hidden)
    under._not_before = time.monotonic() + 60
    under._kept = {}
    assert under.fill(shot.copy(), 100, 0, hidden).any() and under.asked == [2, 3]
    assert not under.fill(shot.copy(), 100, 0, hidden, sure=True).any() and under.asked == [2, 3, 2, 3]


def test_the_eyes_use_it_and_do_without():
    eyes = Eyes.__new__(Eyes)
    eyes.origin, eyes.size, eyes._clean, eyes._known, eyes.sure = (0, 0), (600, 400), None, None, True
    whole, shot, _ = seen()
    eyes._own = lambda: [(280, 60, 120, 100)]
    eyes._beneath = beneath({2: np.full((60, 80, 3), 200, np.uint8), 3: PAGE})
    assert (eyes._without_self(shot.copy(), 100, 0) == whole).all()

    def broken(*args):
        raise OSError("no such window")
    eyes._clean = eyes._known = None
    eyes._beneath.fill = broken
    assert eyes._without_self(shot.copy(), 100, 0).shape == whole.shape and eyes._beneath is None


def test_a_window_outside_the_screen_changes_nothing():
    assert Glance().look(np.zeros((0, 0, 3), np.uint8)) == (0.0, None)
