"""Which country a car is registered in, from how its number plate is made. Nothing else about a plate is ever told.

The order of letters and figures, the blue strip at the left and the colour say it for a few countries, and only those are named. What
the plate says is looked at in passing inside ``country`` and is gone when that returns: it is not kept, logged, shown or looked up.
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
    import cv2
    height, width = view.shape[:2]
    plate = max(nets.plates(view, 0.5), key=lambda one: one[2] * one[4], default=None)
    if plate is None or plate[2] < LEAST_WIDE:
        return ""
    x, y, w, h = plate[:4]
    strip = view[max(0, y - 2):min(height, y + h + 2), max(0, x - 2):min(width, x + w + 2)]
    hue, strong, light = cv2.split(cv2.cvtColor(strip, cv2.COLOR_BGR2HSV))
    coloured, edge, middle = (strong > 90) & (light > 50), slice(0, max(3, round(0.09 * strip.shape[1]))), slice(round(0.2 * strip.shape[1]), round(0.9 * strip.shape[1]))
    blue = float((coloured & (hue > 95) & (hue < 130))[:, edge].mean()) > 0.35 and float((coloured & (hue > 95) & (hue < 130))[:, middle].mean()) < 0.2
    yellow = float((coloured & (hue > 10) & (hue < 35))[:, middle].mean()) > 0.4
    for piece in (strip, strip[:, round(0.1 * strip.shape[1]):]) if blue else (strip,):        # the letter on the blue strip is no part of it
        said, score = nets.line(piece, turned=False)
        if score >= READ_WELL and (found := _made_like(said, blue, yellow)):
            return found
    return ""
