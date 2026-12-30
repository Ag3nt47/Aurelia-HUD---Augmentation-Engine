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


def test_a_flat_patch_is_not_searched_for_shapes_and_the_screen_is_turned_round_the_quick_way():
    import numpy as np

    from aurelia.sense.beneath import rgb
    from aurelia.sense.shapes import find_shapes
    flat = np.full((340, 560, 3), 250, np.uint8)
    flat[::7, ::5] = 247                                    # the grain of a screen, no shape
    assert find_shapes(flat, (0, 0)) == []
    flat[100:180, 200:330] = 40                             # a dark box on it is found as before
    assert any(abs(t.rect[2] - 130) < 6 and abs(t.rect[3] - 80) < 6 for t in find_shapes(flat, (0, 0)))
    shot = np.random.default_rng(5).integers(0, 255, (9, 11, 4), np.uint8)
    assert (rgb(shot) == shot[:, :, 2::-1]).all() and rgb(shot).flags["C_CONTIGUOUS"]


def test_a_window_that_went_while_the_picture_was_taken_is_still_hers():
    """Its words stood in the picture, and were read as a sign in the street."""
    from aurelia.sense import screen
    desktop, there = Desktop(), [(0, 0, 320, 80)]
    desktop.video[:] = 50
    eyes = Eyes.__new__(Eyes)
    eyes._own, eyes._beneath, eyes.origin, eyes.size, eyes._clean, eyes._known = lambda: list(there), None, (0, 0), (WIDE, TALL), None, None
    eyes._careful_at = eyes._careful_took = 0.0

    def grab(box):
        got = desktop.grab(box)
        there.clear()                                       # it closes just after
        return got
    eyes._grabber = types.SimpleNamespace(grab=grab)
    picture, _ = eyes.grab((0, 0, WIDE, TALL))
    assert not (picture == (1, 2, 3)).all(axis=2).any()
    assert eyes._drawn() == [(0, 0, 320, 80)]
    eyes._lately = tuple((at - screen.LATELY_S, box) for at, box in eyes._lately)
    assert eyes._drawn() == []
    there.append((5, 5, 60, 60))                            # the reticle moves all the time: only where it is
    eyes._drawn()
    there.clear()
    assert eyes._drawn() == []
