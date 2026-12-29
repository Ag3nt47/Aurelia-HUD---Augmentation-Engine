"""What kind of picture it is, and what the surroundings make of the thing in it."""

import time
from types import SimpleNamespace

import cv2
import numpy as np

from aurelia.mind import context
from aurelia.mind.dive import View
from aurelia.sense.snap import Target


def cartoon(sky=(64, 36, 24), disc=(150, 236, 255)):
    """A flat night: sky, a mountain and a yellow disc. Blue, green, red, as her pictures are."""
    picture = np.zeros((600, 900, 3), np.uint8)
    picture[:] = sky
    cv2.fillPoly(picture, [np.array([[100, 600], [400, 250], [700, 600]])], (80, 120, 46))
    cv2.circle(picture, (600, 160), 60, disc, -1, cv2.LINE_AA)
    return picture, (540, 100, 120, 120)


def photo(seed=3):
    noise = np.random.default_rng(seed).integers(0, 255, (300, 400, 3), np.uint8)
    return cv2.GaussianBlur(noise, (0, 0), 3)


def test_a_yellow_disc_in_a_flat_dark_sky_is_a_drawn_moon():
    picture, (x, y, w, h) = cartoon()
    seen = context.read(picture[y:y + h, x:x + w], picture, (x, y, w, h))
    assert seen.drawn and seen.sky == "night" and seen.name == "Moon" and "night sky" in seen.why


def test_the_same_disc_in_a_light_blue_sky_is_the_sun():
    picture, (x, y, w, h) = cartoon(sky=(240, 190, 135))
    seen = context.read(picture[y:y + h, x:x + w], picture, (x, y, w, h))
    assert seen.name == "Sun" and seen.sky == "day"


def test_a_photo_is_not_taken_for_a_drawing_and_a_disc_on_a_busy_ground_is_no_moon():
    assert not context.drawn(photo())
    busy = photo(5)
    cv2.circle(busy, (200, 150), 50, (150, 236, 255), -1, cv2.LINE_AA)
    seen = context.read(busy[100:200, 150:250], busy, (150, 100, 100, 100))
    assert not seen.name and not seen.drawn


def test_a_photographed_moon_is_not_taken_for_a_drawing():
    sky = np.zeros((400, 400, 3), np.uint8)
    rough = cv2.GaussianBlur(np.random.default_rng(1).integers(60, 255, (400, 400, 3), np.uint8), (0, 0), 2)
    mask = np.zeros((400, 400), np.uint8)
    cv2.circle(mask, (200, 200), 150, 255, -1)
    sky[mask > 0] = rough[mask > 0]
    seen = context.read(sky[50:350, 50:350], sky, (50, 50, 300, 300))
    assert not seen.drawn                       # so its craters are still looked for


def test_she_says_a_drawn_moon_is_one_and_does_not_look_for_its_craters(tmp_path, monkeypatch):
    from test_mind_scholar import FakeEyes, scholar
    from aurelia.mind.scholar import Look, Scholar
    picture, (x, y, w, h) = cartoon()
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("Sun", "sky", 0.11), ("circle", "thing", 0.10)]), monkeypatch)
    made.diver = SimpleNamespace(around=lambda rect: View(picture, 0.0, 0.0, 1.0))
    look = Look(Target("shape", (x, y, w, h), label="", window="Desktop", app="explorer"), ("k",), time.monotonic(), about="picture")
    look.picture = picture[y:y + h, x:x + w]
    look.sight = made.eyes.see(look.picture)     # by itself she would call it "Sun or circle", and be half sure
    assert made._in_context(look)
    assert (look.name, look.sort, look.sure, look.drawn) == ("Moon", "sky", "sure", True)
    assert Scholar._called(look) == "This is the Moon, in a drawing of a night sky." and look.chance == 0
