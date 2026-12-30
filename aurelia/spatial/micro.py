"""The small movements that say what she is doing: a level that is heard, a figure that counts to its value, lines that come one by one.

Only the arithmetic is here, without Qt. ``small.on`` is set by the feature "Small animations", which follows the person's wish
for less motion; with it off everything stands at its end at once, as it did before there were any.
"""

from __future__ import annotations

import math
import re
from collections import deque
from dataclasses import dataclass
from typing import Iterable, Optional

COUNT_MS = 450                  # a figure is at its value after this long
FRAME_MS = 40                   # a waveform needs no more than 25 pictures a second
LINE = 16.0                     # the text of a window comes in steps of a line
ROW = 4.5                       # and something of up to so many lines at once


class small:
    """Whether the small movements are shown. Off in tests, in the bare scene window and under reduced motion."""
    on = False


# -- a waveform ------------------------------------------------------------------------------------------------------
class Trail:
    """The last levels, 0 to 1, the newest at the end."""

    def __init__(self, length: int) -> None:
        self.levels: deque[float] = deque([0.0] * length, maxlen=length)

    def add(self, level: float) -> None:
        # The ear hears by ratios: a quiet voice still moves the bars, and a loud one does not flatten them.
        self.levels.append(max(0.0, min(1.0, level)) ** 0.6)

    def sink(self) -> bool:
        """Nothing sounds any more: the bars sink where they stand. False once they lie flat."""
        for n, level in enumerate(self.levels):
            self.levels[n] = level * 0.72 if level > 0.04 else 0.0
        return any(self.levels)

    def clear(self) -> None:
        self.levels.extend([0.0] * len(self.levels))


# -- a figure --------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Figure:
    before: str
    value: float
    places: int
    grouped: bool
    after: str
    written: str

    def at(self, part: float, start: float = 0.0) -> str:
        """How it reads so far on its way from ``start``: written as its end is, and at the end exactly that."""
        if part >= 1.0:
            return self.written
        value = start + (self.value - start) * max(0.0, part)
        text = f"{abs(value):,.{self.places}f}" if self.grouped else f"{abs(value):.{self.places}f}"
        return f"{self.before}{'-' if value < 0 and float(text.replace(',', '')) else ''}{text}{self.after}"


_FIGURE = re.compile(r"(?P<before>[^\w\s.,+−-]{0,2} ?)(?P<sign>[-−]?)(?P<whole>\d{1,3}(?:,\d{3})+|\d{1,15})(?P<part>\.\d{1,6})?(?P<after> ?[^\d\s.,:/-][^\d]{0,11})?")


def figure(written: str, unit: str = "") -> Optional[Figure]:
    """The figure in "€1,250.40" or "72 %". None for what is no amount: a time, a version, a date, a number with zeros in
    front, or a bare year, which would only look odd counting up."""
    fits = _FIGURE.fullmatch(written.strip())
    if fits is None:
        return None
    whole, part, after = fits["whole"], fits["part"] or "", fits["after"] or ""
    if len(whole) > 1 and whole[0] == "0":
        return None
    value = float(whole.replace(",", "") + part)
    if not (part or after or unit or fits["before"] or "," in whole) and 1500 <= value <= 2100:
        return None
    return Figure(fits["before"], -value if fits["sign"] else value, max(0, len(part) - 1), "," in whole, after, written)


# -- lines one by one --------------------------------------------------------------------------------------------------
def unrolled(part: float, top: float, bottom: float, rows: Iterable[tuple[float, float]] = (), line: float = LINE) -> float:
    """Down to where a text is there after this part of its time. ``rows`` are the tops and bottoms of what it is made of: each
    comes whole, so that no letter is cut in two."""
    reach = top + max(1, math.ceil((bottom - top) * max(0.0, min(1.0, part)) / line)) * line
    end = min((y for row in rows for y in row if y >= reach), default=bottom)
    return min(bottom, end if end - reach <= ROW * line else reach)     # a long stretch nobody told the rows of comes evenly
