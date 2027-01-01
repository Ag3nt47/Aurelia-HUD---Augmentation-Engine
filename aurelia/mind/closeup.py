"""Which one or two pieces of a picture are most worth a look from close by now, and that look.

In a whole street the finder of lettering takes the 33 on a car's door for a shape. Cut out and looked at by itself it is read at once.
Measured on 31 numbers on cars in 21 pictures: a cut-out two or three times as large as the number shows 25 to 27 of them, one seven times as
large 20, and one that fits closely is a 3 for a 32 now and then. Made larger for the network it costs more and shows no more, so every look
is given to it at one size, and costs the same.

While a video plays there is time for one or two such looks in a picture. They go by turns: what was found and not read first, then
the vehicles, each of them whole and after that in parts, then the people. What was looked at often waits behind what was not."""

from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Sequence

import numpy as np

from .nets import DIM, Box, Written, clearer

SIDE = 320                      # a look is as large for the network as a square of this side: 50 to 75 ms on one thread of a server
AROUND = (3.0, 2.2, 4.5)        # so many times the lettering's height, at the first look, the second and the third
STUBBY = 1.7                    # no longer than this for its height it may be a number, or the half of one that was found
LEAST = (10, 9)                 # found lettering smaller than this says nothing from near either
SMALL = 48                      # and a vehicle or a person smaller than this bears nothing that can be read
NEAR = 400                      # as high as this, a vehicle is looked at in parts from the start
FLAT = 3.5                      # wider than this for its height is a row of people or of cars far off, and no car
LONG = frozenset({"train", "tram", "bus", "boat", "airplane"})
MOST = 2
MS = 80.0                       # what a look is thought to take until one was timed
TIMES = 4                       # a found piece is looked at so often, then left to those who clear it up
AGAIN_S = 0.4                   # the picture after this one shows the same
FORGET_S = 6.0
PEOPLE = frozenset({"person"})
DRIVES = frozenset({"car", "truck", "bus", "van", "motorcycle", "bicycle", "train", "tram", "boat", "airplane", "helicopter"})


@dataclass
class _Spot:
    """One thing that can be looked at, by all its pictures."""

    box: Box
    seen: float
    sort: str                   # "found", "drives", "person"
    number: int = 0             # of the vehicle or the person
    looks: int = 0
    last: float = -1e9
    read: bool = False
    got: int = 0                # how many pieces were read on it from near


@dataclass
class _Look:
    spot: _Spot = field(repr=False)
    box: Box = (0, 0, 0, 0)


class Closeups:
    """``next`` says where to look, ``read`` looks and keeps the time. Safe to use from any thread."""

    def __init__(self, budget_ms: float = 150.0, most: int = MOST) -> None:
        self.budget_ms, self.most, self.ms = budget_ms, most, MS
        self._left = budget_ms
        self._found: list[_Spot] = []
        self._carriers: dict[int, _Spot] = {}
        self._asked: list[_Look] = []
        self._pays = dict.fromkeys(("found", "drives", "person"), 1.0)      # how often a look at one of these showed anything lately
        self._lock = threading.RLock()

    def clear(self) -> None:
        with self._lock:
            self._found, self._carriers, self._asked, self._left = [], {}, [], self.budget_ms
            self._pays = dict.fromkeys(self._pays, 1.0)

    def next(self, picture: np.ndarray, carriers: Iterable[tuple[str, Sequence[float], int]], found: Iterable[Any], now: float) -> list[Box]:
        """Where to look now, none when there is nothing or the time is used up. ``carriers``: what it is called, where it is and its number,
        as ``lettering`` has them. ``found``: where lettering is; either a box, or a box and whether it was read already, or what has a ``box`` and is ``settled``."""
        height, width = picture.shape[:2]
        with self._lock:
            self._left = min(self._left, self.ms) + self.budget_ms        # what is left is kept for the next picture: a slow computer has a look in every second one
            self._asked = [one for one in self._asked if now - one.spot.last < FORGET_S]
            self._carry(list(carriers), now)
            self._find(list(found), now)
            there = [one for one in (*self._found, *self._carriers.values()) if one.seen == now and not one.read and now - one.last >= AGAIN_S and (one.sort != "found" or one.looks < TIMES)]
            out: list[_Look] = []
            for one in sorted(there, key=lambda one: -self._worth(one, height, width)):
                if len(out) >= self.most or self._left < self.ms:
                    break
                cut = _around(one.box, one.looks, width, height) if one.sort == "found" else _part(one.box, one.looks, width, height)
                if any(one.number and one.number == other.spot.number or _shared(cut, other.box) > 0.4 for other in out):      # the other look goes there already
                    continue
                one.looks, one.last = one.looks + 1, now
                self._left -= self.ms
                out.append(_Look(one, cut))
            self._asked += out
            return [one.box for one in out]

    def read(self, nets: Any, picture: np.ndarray, box: Box, letters: str = "") -> list[Written]:
        """That look. What it took counts for how many there are next time."""
        start = time.perf_counter()
        got = read(nets, picture, box, letters=letters)
        self.took((time.perf_counter() - start) * 1000)
        self.told(box, got)
        return got

    def took(self, ms: float) -> None:
        with self._lock:
            self.ms += 0.25 * (min(ms, 8 * self.ms) - self.ms)          # one that waited for something else is not believed at once

    def told(self, box: Box, got: Sequence[Any]) -> None:
        """What came of it: a vehicle on which something was read waits behind those on which nothing was."""
        with self._lock:
            for one in reversed(self._asked):
                if one.box == tuple(box):
                    good = sum(piece.score >= 0.85 for piece in got)
                    one.spot.got += good
                    self._pays[one.spot.sort] = 1.0 if good else max(0.3, 0.94 * self._pays[one.spot.sort])
                    break

    # -- which
    def _carry(self, carriers: list, now: float) -> None:
        sorts = {id(one): "person" if (word := (one[0] or "").lower().split()[-1:]) and word[0] in PEOPLE else "drives" if word and word[0] in DRIVES else "" for one in carriers}
        known = sorted((one for one in carriers if sorts[id(one)] and min(one[1][2:4]) >= SMALL and (one[1][2] <= FLAT * one[1][3] or one[0].lower().split()[-1] in LONG)), key=lambda one: (sorts[id(one)] == "person", -one[1][2] * one[1][3]))
        taken: list[Box] = []
        for one in known:
            _, box, number = one
            box = tuple(round(v) for v in box)
            if any(_shared(box, other) > 0.6 for other in taken):
                continue                        # one car, found as a car and as a truck
            taken.append(box)
            spot = self._carriers.get(number)
            if spot is None or now - spot.seen > FORGET_S:
                spot = self._carriers[number] = _Spot(box, now, sorts[id(one)], number)
            spot.box, spot.seen = box, now
        self._carriers = {number: spot for number, spot in self._carriers.items() if now - spot.seen <= FORGET_S}

    def _find(self, found: list, now: float) -> None:
        before, self._found = [one for one in self._found if now - one.seen <= FORGET_S], []
        on = [spot for spot in self._carriers.values() if spot.seen == now]
        for one in found:
            box, was_read = _taken(one)
            if box[2] < LEAST[0] or box[3] < LEAST[1]:
                continue
            x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
            carrier = min((spot for spot in on if spot.box[0] <= x <= spot.box[0] + spot.box[2] and spot.box[1] <= y <= spot.box[1] + spot.box[3]),
                          key=lambda spot: (spot.sort == "person", spot.box[2] * spot.box[3]), default=None)
            number = carrier.number if carrier is not None else 0
            same = max(before, key=lambda spot: _within(box, spot.box), default=None)
            if same is not None and _within(box, same.box) > 0.3:
                before.remove(same)
                same.box, same.seen, same.number, same.read = box, now, number, was_read
            else:
                same = _Spot(box, now, "found", number, read=was_read)
            self._found.append(same)
        self._found += before

    def _worth(self, one: _Spot, height: int, width: int) -> float:
        x, y, w, h = one.box
        if one.sort == "found":
            base = (6.0 if w <= STUBBY * h else 3.0) * min(1.0, h / 40) * (1.5 if one.number and one.number in self._carriers and self._carriers[one.number].sort == "drives" else 1.0)
        else:
            base = (9.0 if one.sort == "drives" else 4.0) * min(1.0, min(w, h) / (0.5 * height))        # one that is near has large numbers, and is looked at in parts before the far ones once
        return base * self._pays[one.sort] / (1 + one.looks) / (1 + min(one.got, 2))


def read(nets: Any, picture: np.ndarray, box: Box, least: float = 0.6, letters: str = "") -> list[Written]:
    """What is written in that piece of the picture, in the picture's own pixels. A word the cut goes through is left out: it is half a word.

    One figure by itself may be a half as well, the 2 of a 32: then there is a second look, at that figure and what is beside it."""
    got = _read(nets, picture, box, least, letters)
    for one in [one for one in got if re.fullmatch(r"\d", one.text.strip())][:1]:
        height, width = picture.shape[:2]
        nearer = _around(one.box, 0, width, height)
        if _shared(nearer, _inside(box, width, height)) < 0.6:
            whole = [more for more in _read(nets, picture, nearer, least, letters) if re.fullmatch(r"\d{2,3}", more.text.strip()) and one.text.strip() in more.text and _within(more.box, one.box) > 0.3]
            got = [other for other in got if other is not one] + whole[:1] if whole else got
    return got


def _read(nets: Any, picture: np.ndarray, box: Box, least: float, letters: str) -> list[Written]:
    height, width = picture.shape[:2]
    x, y, w, h = _inside(box, width, height)
    if w < 8 or h < 8:
        return []
    cut = picture[y:y + h, x:x + w, :3]
    if float(np.median(picture[::16, ::16, :3])) < DIM:
        cut = clearer(cut)                      # by the whole picture: a black car in the sun is not dim
    longest = round(SIDE * math.sqrt(max(w, h) / min(w, h)))
    out = []
    for one in nets.writing(cut, least, longest=longest, letters=letters, soon=True):
        left, top, wide, tall = one.box
        rim = 0.15 * min(wide, tall)            # the strip is a little larger than its letters
        if left + rim < 0 and x > 0 or top + rim < 0 and y > 0 or left + wide - rim > w and x + w < width or top + tall - rim > h and y + h < height:
            continue
        out.append(replace(one, middle=(one.middle[0] + x, one.middle[1] + y)))
    return out


def _around(box: Box, turn: int, width: int, height: int) -> Box:
    """A found piece with enough about it that no figure is lost: where a 3 was found a 32 may stand."""
    x, y, w, h = box
    times = AROUND[turn % len(AROUND)]
    tall = times * (max(w, h) if w <= STUBBY * h else h)
    wide = max(tall, w + (times - 1) * h)
    tall = max(tall, wide / 5, 64)
    return _inside((x + w / 2 - max(wide, 64) / 2, y + h / 2 - tall / 2, max(wide, 64), tall), width, height)


def _part(box: Box, turn: int, width: int, height: int) -> Box:
    """A vehicle whole, then in squares as high as it is, then in smaller ones that overlap. From the middle outwards: its edges are mostly street."""
    x, y, w, h = box
    whole, views = (x - 0.05 * w, y - 0.05 * h, 1.1 * w, 1.1 * h), []
    for share in (0.7, 0.5) if min(w, h) >= NEAR else (1.0, 0.7):
        side = max(share * min(w, h), SMALL)
        squares = [(a, b, side, side) for b in _steps(y, h, side) for a in _steps(x, w, side)]
        views += sorted(squares, key=lambda one: abs(one[0] + side / 2 - x - w / 2) + abs(one[1] + side / 2 - y - h / 2)) if len(squares) > 1 else []
    # A number on the door of a car that fills the picture is too small for the network when all of the car is shown to it.
    views.insert(2 if min(w, h) >= NEAR else 0, whole)
    return _inside(views[turn % len(views)], width, height)


def _steps(start: float, long: float, side: float) -> list[float]:
    more = round(max(0.0, long - side) / (0.6 * side))
    return [start + (long - side) * n / max(1, more) for n in range(more + 1)] if more else [start + (long - side) / 2]


def _inside(box: Sequence[float], width: int, height: int) -> Box:
    left, top = max(0, round(box[0])), max(0, round(box[1]))
    right, bottom = min(width, round(box[0] + box[2])), min(height, round(box[1] + box[3]))
    return left, top, max(0, right - left), max(0, bottom - top)


def _taken(one: Any) -> tuple[Box, bool]:
    if hasattr(one, "box"):
        return tuple(one.box), bool(getattr(one, "settled", getattr(one, "text", "") and getattr(one, "score", 0.0) >= 0.9))
    if len(one) == 2:
        return tuple(one[0]), bool(one[1])
    return tuple(one[:4]), False


def _common(a: Sequence[float], b: Sequence[float]) -> float:
    return max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _shared(a: Sequence[float], b: Sequence[float]) -> float:
    both = _common(a, b)
    return both / max(1.0, a[2] * a[3] + b[2] * b[3] - both)


def _within(a: Sequence[float], b: Sequence[float]) -> float:
    """How much of the smaller one lies in the other."""
    return _common(a, b) / max(1.0, min(a[2] * a[3], b[2] * b[3]))


__all__ = ["Closeups", "read"]
