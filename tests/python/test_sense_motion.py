"""What is a video, and what only moved."""

import numpy as np

from aurelia.sense.motion import Motion, frame_of

HERE = (100, 50, 1200, 800)


def page(shift=0):
    picture = np.full((800, 1200, 3), 245, np.uint8)
    picture[(np.arange(800) + shift) % 40 < 12, 80:1100] = 60
    return picture


def film(picture, step, x=200, y=150, w=640, h=360):
    noise = np.random.default_rng(step).integers(0, 255, (9, 16, 3), np.uint8)
    picture[y:y + h, x:x + w] = np.kron(noise, np.ones((h // 9, w // 16, 1), np.uint8))
    return picture


def test_a_film_in_a_page_is_found_where_it_is():
    motion = Motion()
    for step in range(8):
        assert motion.feed(film(page(), step), HERE, step * 0.2) == (step > 0)
    left, top, wide, tall = motion.found(500, 380)
    assert abs(left - 300) < 40 and abs(top - 200) < 40 and abs(wide - 640) < 80 and abs(tall - 360) < 80


def test_a_scrolled_page_and_a_blinking_caret_are_none():
    motion = Motion()
    for step in range(10):
        motion.feed(page(step * 7 if step < 3 else 21), HERE, step * 0.2)       # scrolled for a moment, then still
    assert motion.found(500, 380) is None
    caret = Motion()
    for step in range(10):
        picture = page()
        picture[400:420, 500:502] = 0 if step % 2 else 255
        caret.feed(picture, HERE, step * 0.2)
    assert caret.found(500, 400) is None


def test_another_window_starts_anew():
    motion = Motion()
    for step in range(5):
        motion.feed(film(page(), step), HERE, step * 0.2)
    motion.feed(film(page(), 9), (0, 0, 1200, 800), 1.0)
    assert motion.found(500, 380) is None


def test_the_still_sky_belongs_to_the_film():
    moving = (300, 350, 640, 210)
    assert frame_of(moving, [(100, 50, 1200, 800), (300, 200, 640, 360)], 400, 220) == (300, 200, 640, 360)
    assert frame_of(moving, [(0, 0, 200, 100)], 400, 400) == moving
    assert frame_of(moving, [(0, 0, 3000, 2000)], 400, 400) == moving           # far too large to be its frame
    assert frame_of(moving, [], 10, 10) is None


def test_looks_far_apart_tell_that_something_changed_but_not_that_it_is_a_film():
    motion = Motion()
    for step in range(8):
        assert motion.feed(film(page(), step), HERE, step * 2.0) == (step > 0)      # so slow is a busy computer
    assert motion.found(500, 380) is None
    for step in range(8, 15):                       # then it is looked at a few times in a row
        motion.feed(film(page(), step), HERE, 14.0 + (step - 7) * 0.1)
    assert motion.enough and motion.found(500, 380) is not None


def test_a_window_measured_a_little_differently_is_the_same():
    motion = Motion()
    for step in range(8):
        motion.feed(film(page(), step), (100 - step % 2 * 8, 50, 1200 + step % 2 * 8, 800), step * 0.2)
    assert motion.found(500, 380) is not None
