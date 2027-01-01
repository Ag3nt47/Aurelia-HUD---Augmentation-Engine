"""Words round a ring are laid out straight before they are read."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.mind import plates_round as P

cv2 = pytest.importorskip("cv2")
DARK, RED, BLUE, WHITE = (28, 26, 30), (40, 40, 190), (190, 120, 20), (240, 240, 240)


def letters(text, ink=WHITE, back=RED, tall=40):
    (wide, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, 1.3, 3)
    strip = np.full((tall + 16, wide + 8, 3), back, np.uint8)
    return cv2.putText(strip, text, (4, tall + 2), cv2.FONT_HERSHEY_DUPLEX, 1.3, ink, 3, cv2.LINE_AA)


def drawn(top, bottom, squeeze=1.0, half=200.0):
    """A plate with words along its top and its bottom, seen ``squeeze`` of its width from the side: laid on point by point."""
    size = 560
    down, across = np.mgrid[0:size, 0:size].astype(np.float32)
    x, y = (across - size / 2) / (half * squeeze), (down - size / 2) / half
    away, angle = np.hypot(x, y), np.arctan2(y, x)
    out = np.full((size, size, 3), DARK, np.uint8)
    out[away < 1], out[away < 0.97] = WHITE, RED
    out[away < 0.72], out[away < 0.69] = WHITE, BLUE
    for text, turned in ((top, False), (bottom, True)):
        strip = letters(text)
        turn = (angle + math.pi / 2 + math.pi) % (2 * math.pi) - math.pi if not turned else (math.pi / 2 - angle + math.pi) % (2 * math.pi) - math.pi
        row = (0.95 - away) / 0.21 if not turned else (away - 0.74) / 0.21
        a, b = turn * 0.845 * strip.shape[0] / 0.21 + strip.shape[1] / 2, row * strip.shape[0]
        there = (a >= 0) & (a < strip.shape[1]) & (b >= 0) & (b < strip.shape[0])
        out[there] = strip[b[there].astype(int), a[there].astype(int)]
    return cv2.GaussianBlur(out, (0, 0), 0.8)


class Reader:
    """Knows a few words by their looks, and only the right way up."""

    def __init__(self, *words):
        self.words = {word: self._small(letters(word)) for word in words}
        self.lines = 0

    @staticmethod
    def _small(strip):
        grey = strip[..., 1].astype(np.float32)
        ink = grey > (grey.min() + grey.max()) / 2
        ink[:round(0.22 * len(ink))] = ink[round(0.8 * len(ink)):] = False
        rows, columns = np.flatnonzero(ink.sum(1) > 1), np.flatnonzero(ink.any(0))
        if len(rows) < 3 or len(columns) < 3:
            return np.zeros((16, 64), np.float32)
        small = cv2.resize(ink[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1].astype(np.float32), (64, 16), interpolation=cv2.INTER_AREA)
        return small - small.mean()

    def line(self, strip, turned=True):
        self.lines += 1
        seen = self._small(strip)
        likes = {word: float((seen * known).sum() / (np.linalg.norm(seen) * np.linalg.norm(known) + 1e-6)) for word, known in self.words.items()}
        best = max(likes, key=likes.get)
        return best, max(0.0, likes[best])

    def writing(self, picture, least=0.6, longest=1280):
        return [SimpleNamespace(text="418", score=0.9)]


@pytest.mark.parametrize("squeeze", [1.0, 0.7])
def test_the_plate_is_found_as_the_oval_it_is(squeeze):
    (ring, *_) = P.rings(drawn("NORTH FORGE", "LEITH 1921", squeeze))
    assert ring.middle == pytest.approx((280, 280), abs=3) and ring.half == pytest.approx((200, 200 * squeeze), abs=6)
    assert ring.inner == pytest.approx(0.7, abs=0.04)
    x, y, w, h = ring.box
    assert w == pytest.approx(400 * squeeze, abs=12) and h == pytest.approx(400, abs=12)


@pytest.mark.parametrize("squeeze", [1.0, 0.7])
def test_words_along_the_top_and_along_the_bottom_are_read_each_the_right_way_up(squeeze):
    read = P.read(drawn("NORTH", "LEITH", squeeze), Reader("NORTH", "LEITH", "OTTAWA", "1876"))
    assert read.top == "NORTH" and read.bottom == "LEITH" and read.middle == "418"
    assert read.text == "NORTH 418 LEITH" and read.score > 0.6


def test_letters_too_small_to_read_are_not_guessed_at():
    plate = cv2.resize(drawn("NORTH", "LEITH"), None, fx=0.12, fy=0.12, interpolation=cv2.INTER_AREA)
    reader = Reader("NORTH", "LEITH")
    read = P.read(plate, reader)
    assert reader.lines == 0 and (read is None or not read.top and not read.bottom)


def test_no_plate_no_words():
    flat = np.full((200, 300, 3), 90, np.uint8)
    cv2.rectangle(flat, (40, 40), (260, 160), WHITE, 4)
    assert P.rings(flat) == [] and P.read(flat, Reader("NORTH")) is None
    assert P.rings(flat[:10, :10]) == []


def test_a_plate_on_a_boiler_is_levelled():
    face = np.full((220, 320, 3), DARK, np.uint8)
    for row, word in enumerate(("FORGE", "WORKS", "40312")):
        face[20 + 64 * row:76 + 64 * row, 60:60 + letters(word, back=DARK).shape[1]] = letters(word, back=DARK)
    climbing = P.sheared(face, -0.35)
    assert any(slope == pytest.approx(0.35, abs=0.06) or slope == pytest.approx(-0.35, abs=0.06) for slope in P.slants(climbing))
    seen = []

    def writing(picture, least=0.6, longest=1280):
        rows = (picture[..., 1] > 140).mean(1)
        seen.append(float(np.var(rows)))
        return [SimpleNamespace(text="FORGE WORKS 40312", score=0.5 + 0.4 * (rows < 0.01).mean())] if (rows < 0.01).sum() > 0.25 * len(rows) else []
    words = P.read_slanted(climbing, writing)
    assert words and len(seen) <= 4
