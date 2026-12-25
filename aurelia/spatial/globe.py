"""The world as lines: coasts and land borders, on the square map every street map uses.

``x`` and ``y`` run from 0 to 1 over the whole square (Web Mercator), so a view is a centre and a
number of pixels for the whole width.
"""

from __future__ import annotations

import gzip
import math
import struct
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "lines.bin.gz"
EDGE = 85.05


def forward(lat: float, lon: float) -> tuple[float, float]:
    lat = math.radians(max(-EDGE, min(EDGE, lat)))
    return (lon + 180) / 360, (1 - math.asinh(math.tan(lat)) / math.pi) / 2


def back(x: float, y: float) -> tuple[float, float]:
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y)))), x * 360 - 180


Line = tuple[tuple[float, float, float, float], list[tuple[float, float]]]


@lru_cache(maxsize=1)
def lines() -> tuple[list[Line], list[Line]]:
    """The coasts and the borders: each line with the box around it. Read once, when a map is first drawn."""
    raw, at, out = gzip.decompress(DATA.read_bytes()), 0, []
    for _ in range(2):
        found: list[Line] = []
        count, = struct.unpack_from("<I", raw, at)
        at += 4
        for _ in range(count):
            points, = struct.unpack_from("<H", raw, at)
            flat = struct.unpack_from(f"<{points * 2}h", raw, at + 2)
            at += 2 + points * 4
            line = [forward(flat[i + 1] / 100, flat[i] / 100) for i in range(0, points * 2, 2)]
            xs, ys = [p[0] for p in line], [p[1] for p in line]
            found.append(((min(xs), min(ys), max(xs), max(ys)), line))
        out.append(found)
    return out[0], out[1]


def within(which: list[Line], box: tuple[float, float, float, float], coarse: float) -> list[list[tuple[float, float]]]:
    """The lines that cross a box, without points closer together than ``coarse``."""
    left, top, right, bottom = box
    out = []
    for (a, b, c, d), line in which:
        if c < left or a > right or d < top or b > bottom or c - a < coarse and d - b < coarse:
            continue
        # One line may go around a whole continent: only its stretches that touch the box are kept.
        kept, last = [], line[0]
        for point in line[1:]:
            if abs(point[0] - last[0]) + abs(point[1] - last[1]) < coarse:
                continue
            (x1, y1), (x2, y2) = last, point
            if max(x1, x2) >= left and min(x1, x2) <= right and max(y1, y2) >= top and min(y1, y2) <= bottom:
                kept += [point] if kept else [last, point]
            elif kept:
                out.append(kept)
                kept = []
            last = point
        if kept:
            out.append(kept)
    return out
