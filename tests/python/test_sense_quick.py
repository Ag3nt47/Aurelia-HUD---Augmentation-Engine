"""Pictures of a playing video: taken fast, with her own windows out of them all the same."""

import types

import numpy as np
import pytest

pytest.importorskip("cv2")

from aurelia.sense.screen import Eyes                                           # noqa: E402

WIDE, TALL = 320, 180


class Desktop:
    """What a camera on the screen would see: the video, and her window over a corner of it."""

    def __init__(self):
        self.video = np.zeros((TALL, WIDE, 3), np.uint8)

    def grab(self, box):
        out = np.full((box["height"], box["width"], 4), 255, np.uint8)
        whole = self.video.copy()
        whole[:40, :80] = (1, 2, 3)
        out[..., :3] = whole[box["top"]:box["top"] + box["height"], box["left"]:box["left"] + box["width"], ::-1]
        return types.SimpleNamespace(bgra=out.tobytes(), width=box["width"], height=box["height"])


class Beneath:
    asked = 0

    def __init__(self, desktop):
        self.desktop = desktop

    def fill(self, fresh, left, top, hidden, sure):
        self.asked += 1
        there = self.desktop.video[top:top + fresh.shape[0], left:left + fresh.shape[1]]
        fresh[hidden] = there[hidden]
        return np.zeros_like(hidden)


def test_what_moves_is_always_new_and_what_she_hides_is_looked_up_now_and_then():
    desktop = Desktop()
    eyes = Eyes.__new__(Eyes)
    eyes._grabber, eyes._own, eyes._beneath = desktop, lambda: [(0, 0, 80, 40)], Beneath(desktop)
    eyes.origin, eyes.size, eyes._clean, eyes._known, eyes._careful_at = (0, 0), (WIDE, TALL), None, None, 0.0
    eyes._careful_took = 0.0
    desktop.video[:] = 50
    first, corner = eyes.quick((0, 0, WIDE, TALL), 60)
    assert corner == (0, 0) and (first == 50).all()
    for value in (90, 130):
        desktop.video[:] = value
        now, _ = eyes.quick((0, 0, WIDE, TALL), 60)
        assert (now[60:, 100:] == value).all()              # the video, as it is now
        assert (now[:40, :80] == 50).all()                  # under her window as it was, and never her window itself
    assert eyes._beneath.asked == 1
    eyes._careful_took = 1.0                    # a slow computer: not again so soon
    eyes.quick((0, 0, WIDE, TALL), 0)
    assert eyes._beneath.asked == 1
    eyes._careful_took = 0.0
    now, _ = eyes.quick((0, 0, WIDE, TALL), 0)
    assert (now == 130).all() and eyes._beneath.asked == 2
    part, corner = eyes.quick((40, 20, 100, 100), 60)
    assert corner == (40, 20) and part.shape == (100, 100, 3) and (part == 130).all()
    assert eyes.quick((5000, 0, 10, 10), 60)[0].size == 0
