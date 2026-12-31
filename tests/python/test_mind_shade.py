"""A white plane in the blue shade of a mountain is white."""

import numpy as np

from aurelia.mind import tails
from aurelia.mind.tracks import colour_of


def scene(ground, thing):
    picture = np.full((180, 320, 3), ground, np.uint8)
    picture[50:130, 80:240] = thing
    return picture, (80, 50, 160, 80)


def test_white_in_blue_shade():
    picture, box = scene((110, 82, 66), (235, 205, 176))
    assert colour_of(picture, box, 1.0) in ("white", "grey")


def test_blue_in_plain_light_stays_blue():
    picture, box = scene((120, 122, 121), (190, 70, 30))
    assert colour_of(picture, box, 1.0) == "blue"


def test_blue_in_blue_shade_stays_blue():
    picture, box = scene((110, 82, 66), (200, 60, 20))
    assert colour_of(picture, box, 1.0) == "blue"


def test_every_mark_has_its_state():
    assert tails.state(tails.number("9N-AIY")) == "Nepal"
    marks = {mark.strip("-") for mark in tails._STATES} - {"B"}
    assert not [mark for mark in marks if not tails.state(f"{mark}-ABC") and mark not in ("M", "2")]
