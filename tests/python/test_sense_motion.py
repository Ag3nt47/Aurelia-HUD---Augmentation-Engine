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


def lawn(step, ball=True):
    """A still lawn over which something small flies, and people who move a little."""
    picture = np.full((800, 1200, 3), (70, 120, 60), np.uint8)
    for n in range(6):
        x = 150 + n * 160 + (step * (5 + n)) % 40
        picture[430:520, x:x + 34] = (200 - n * 20, 60, 50)
    if ball:
        picture[120 + step * 17:150 + step * 17, 200 + step * 90:230 + step * 90] = 250
    return picture


def test_a_picture_that_changes_only_here_and_there_is_a_film_too():
    motion, frame = Motion(), (100, 50, 1200, 800)
    for step in range(8):
        motion.feed(lawn(step), HERE, step * 0.2)
    assert motion.changes([(100, 50, 3000, 2000), frame]) == frame
    still = Motion()
    for step in range(8):
        still.feed(page(), HERE, step * 0.2)
    assert still.changes([frame]) is None


def test_a_caret_or_a_scroll_makes_no_film_of_a_picture():
    motion = Motion()
    for step in range(10):
        picture = page()
        picture[400:420, 500:502] = 0 if step % 2 else 255
        motion.feed(picture, HERE, step * 0.2)
    assert motion.changes([HERE]) is None
    motion = Motion()
    for step in range(10):
        motion.feed(page(step * 7 if step < 3 else 21), HERE, step * 0.2)
    assert motion.changes([HERE]) is None


def road(step):
    """A video in which plain shapes go by, each at its own speed: most of it looks the same from one look to the next."""
    picture = np.full((800, 1200, 3), 240, np.uint8)
    picture[90:750] = (170, 136, 102)
    for n in range(24):
        x, y = (n * 121 + step * 6 * (3 + n % 5)) % 1300 - 75, 90 + (n * 65) % 600
        picture[y:y + 56, max(0, x):max(0, x + 88 + n % 3 * 37)] = (n * 47 % 256, 200 - n * 6, 60 + n * 5)
    return picture


def test_what_moves_in_several_places_at_once_is_the_whole_video():
    whole, ads = Motion(), Motion()
    for step in range(8):
        whole.feed(road(step), HERE, step * 0.2)
        two = film(film(page(), step, 40, 60, 256, 135), step + 9, 900, 640, 256, 135)      # advertisements, far apart
        ads.feed(two, HERE, step * 0.2)
    left, top, wide, tall = whole.spread(700, 500)
    assert abs(left - 100) < 40 and abs(top - 140) < 60 and wide > 1100 and tall > 560
    assert ads.spread(700, 450) is None
