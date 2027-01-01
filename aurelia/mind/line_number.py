"""The number at the left of a tram's or bus's destination board. One figure by itself is no line of lettering to a finder, which
passes it over; but where the destination stands, the number stands beside it, and cut out alone it reads well."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable, Optional, Sequence

Box = tuple[float, float, float, float]
_LINE = re.compile(r"[A-Z]?\d{1,3}[A-Z]?")
WELL = 0.9
AGREE, AGREE_ONE = 2, 3         # a post beside the board looks like a 1 as well: that takes one more that says so
ON = ("tram", "bus", "train")


def boards(found: Sequence[tuple[Box, bool]], vehicle: Box) -> list[Box]:
    """Of the lettering that was found, what may be the destination: wide, and in the upper part of the vehicle. The largest first."""
    x, y, w, h = vehicle
    inside = [box for box, _ in found if box[2] > 1.5 * box[3] and box[3] >= 9 and x - 4 <= box[0] and box[0] + box[2] <= x + w + 4 and y - 0.05 * h <= box[1] + box[3] / 2 <= y + 0.45 * h]
    return sorted(inside, key=lambda box: -box[2] * box[3])[:2]


def beside(read: Callable[[Any], tuple[str, float]], picture: Any, board: Box) -> Optional[tuple[Box, str, float]]:
    """The number left of this board, when several cuts of the picture agree on it: its box, what it says and how well it was read."""
    x, y, w, h = board
    said: dict[str, list[tuple[float, Box]]] = {}
    for tall in (1.6, 2.6):
        size = tall * h
        for off in (0.0, -0.5, 0.5):
            left, top = max(0.0, x - 0.62 * size - 3), max(0.0, y + h / 2 + off * h - size / 2)
            if x - 3 - left < 8:
                continue
            cut = picture[int(top):int(top + size), int(left):int(x - 3)]
            if cut.size == 0 or min(cut.shape[:2]) < 8:
                continue
            text, score = read(cut.copy())
            text = text.strip().upper()
            if score >= WELL and _LINE.fullmatch(text):
                said.setdefault(text, []).append((score, (left, top, x - 3 - left, size)))
    if not said:
        return None
    (text, times), = Counter({text: len(those) for text, those in said.items()}).most_common(1)
    if times < (AGREE_ONE if text == "1" else AGREE):
        return None
    score, box = max(said[text])
    return box, text, score
