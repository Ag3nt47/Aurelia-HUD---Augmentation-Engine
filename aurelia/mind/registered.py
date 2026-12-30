"""What a number plate on the screen says, and which country it is from by how it is made.

The order of letters and figures, the blue strip at the left and the colour say the country for a few, and only those are named.
What a plate says is shown beside the car as long as its video is followed. It is never looked up, and goes into no file: not the
record, not the log, not what she knows.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np

LEAST_WIDE, READ_WELL = 80, 0.9         # smaller ones are read wrong as often as right
_AS_LETTER, _AS_FIGURE = str.maketrans("01", "OI"), str.maketrans("OI", "01")


def _shape(said: str) -> str:
    return re.sub(r"[A-Z]", "L", re.sub(r"\d", "9", said))


def _made_like(said: str, blue: bool, yellow: bool) -> str:
    said = re.sub(r"[^A-Z0-9-]", "", re.sub(r"[.:·]", "-", said.upper())).strip("-")
    if len(said) == 7 and "-" not in said:
        if blue and not yellow and _shape(said) == "9999LLL" and not re.search(r"[AEIOUQ]", said):
            return "Spain"
        british = said[:2].translate(_AS_LETTER) + said[2:4].translate(_AS_FIGURE) + said[4:].translate(_AS_LETTER)
        if _shape(british) == "LL99LLL" and british[0] not in "IJQTZ":
            return "United Kingdom"
    if not blue or said.count("-") != 2:
        return ""
    if yellow:
        return "Netherlands" if len(said) == 8 and re.fullmatch(r"(?:9{1,3}|L{1,3})-(?:9{1,3}|L{1,3})-(?:9{1,3}|L{1,3})", _shape(said)) else ""
    return {"99-LL-99": "Portugal", "99-99-LL": "Portugal", "LL-99-LL": "Portugal", "LL-999-LL": "France"}.get(_shape(said), "")


def country(nets: Any, view: np.ndarray) -> str:
    """The country, from a view of the car, blue-green-red. "" when that is not plain, as it is for most."""
    height, width = view.shape[:2]
    plate = max(nets.plates(view, 0.5), key=lambda one: one[2] * one[4], default=None)
    if plate is None or plate[2] < LEAST_WIDE:
        return ""
    x, y, w, h = plate[:4]
    return read(nets, view[max(0, y - 2):min(height, y + h + 2), max(0, x - 2):min(width, x + w + 2)])[2]


def tidy(said: str) -> str:
    """A reading as a plate is written, or nothing where it cannot be one: a firm's name, a web address, a year."""
    said = re.sub(r"\s+", " ", re.sub(r"[^\w -]", " ", re.sub(r"[.:·•]", "-", said.upper().replace("_", " ")))).strip(" -")
    bare = re.sub(r"\W", "", said)
    return said if 4 <= len(bare) <= 10 and sum(c.isdigit() for c in bare) >= 2 else ""


SLOPES = [step / 100 for step in range(-36, 37, 3)]      # how far a plate may go up or down along its width


def levelled(strip: np.ndarray) -> list[np.ndarray]:
    """A plate as it would stand level, cut close: a car at the kerb shows its plate aslant, and a line that climbs is not read.
    The slope is the one at which the rows of the piece differ most: letters in line leave light rows above and below them. The two
    best guesses, the better first."""
    import cv2
    height, width = strip.shape[:2]
    grey = cv2.cvtColor(strip[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    across = np.abs(cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3))         # upright strokes: the letters, and not the plate's long edges
    marks = []
    for slope in SLOPES:
        turn = np.array([[1, 0, 0], [-slope, 1, slope * width / 2]], np.float32)
        rows = cv2.warpAffine(across, turn, (width, height), borderMode=cv2.BORDER_CONSTANT)[:, round(0.1 * width):round(0.9 * width)].mean(1)
        marks.append((float(rows.var()), slope, rows))
    marks.sort(key=lambda one: -one[0])
    out: list[np.ndarray] = []
    for _, slope, rows in [marks[0], *[one for one in marks if abs(one[1] - marks[0][1]) > 0.05][:1]]:
        turn = np.array([[1, 0, 0], [-slope, 1, slope * width / 2]], np.float32)
        level = cv2.warpAffine(strip[..., :3], turn, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        there = np.flatnonzero(rows > rows.min() + 0.35 * (rows.max() - rows.min()))
        top, bottom = int(there[0]), int(there[-1]) + 1
        room = max(1, round(0.18 * (bottom - top)))
        out.append(level[max(0, top - room):min(height, bottom + room)])
    return out


def read(nets: Any, strip: np.ndarray, letters: str = "") -> tuple[str, float, str]:
    """What stands on a plate that was cut out, blue-green-red, how well it was read, and the country where its make says it."""
    import cv2
    if strip.shape[0] < 6 or strip.shape[1] < 24:
        return "", 0.0, ""
    if strip.shape[0] < 64:
        strip = cv2.resize(strip, None, fx=64 / strip.shape[0], fy=64 / strip.shape[0], interpolation=cv2.INTER_CUBIC)
    hue, strong, light = cv2.split(cv2.cvtColor(strip, cv2.COLOR_BGR2HSV))
    coloured, edge, middle = (strong > 90) & (light > 50), slice(0, max(3, round(0.09 * strip.shape[1]))), slice(round(0.2 * strip.shape[1]), round(0.9 * strip.shape[1]))
    blue = float((coloured & (hue > 95) & (hue < 130))[:, edge].mean()) > 0.35 and float((coloured & (hue > 95) & (hue < 130))[:, middle].mean()) < 0.2
    yellow = float((coloured & (hue > 10) & (hue < 35))[:, middle].mean()) > 0.4
    best, land = ("", 0.0), ""
    views = [strip, *levelled(strip)]
    for piece in [cut for view in views for cut in ((view[:, round(0.1 * view.shape[1]):], view) if blue else (view,))]:       # the letter on the blue strip is no part of it
        said, score = nets.line(piece, turned=False, letters=letters)
        if (text := tidy(said)) and score > best[1] + 0.03:
            best = (text, score)
        if not land and score >= READ_WELL:
            land = _made_like(said, blue, yellow)
    return (*best, land)
