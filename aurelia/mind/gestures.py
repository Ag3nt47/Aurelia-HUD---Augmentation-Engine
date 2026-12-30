"""What hands in the air mean: from the points of a hand, picture by picture, to a handful of plain gestures.

- **thumb and index finger together**: takes hold; moves with the hand; apart again: lets go, and with a flick, throws;
- **an open palm, held still**: ``held`` after 0.6 s, and ``away`` when it stays up for another second;
- **two hands drawn apart**, or **brought together**: ``apart`` and ``together``.

Nothing here knows a window or a screen, and none of these is a click. Hands do much that is meant for nobody, so each
gesture has to begin at rest or with a clear shape, takes more to begin than to go on, and is over before the next.
Lengths are in widths of the camera's picture, as in ``sense/hands.py``.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

import numpy as np

HOLD_S, AWAY_S = 0.6, 1.6               # how long a palm stands for "stay as you are", and for "all of you, away"
PINCHED, LOOSE = 0.26, 0.42             # thumb to index finger, in sizes of the hand: closed below the one, open again above the other
FLICK, FLICK_FAR = 0.9, 0.09            # so fast (widths a second), and so far within the last quarter of a second, is a throw
STILL = 0.014                           # a hand that holds something trembles less than this
LOST_S = 0.35                           # a hand may be out of sight for so long, as when it is quick and blurred
SPREAD, SPREAD_S = 0.2, 1.5             # two hands have to move so much closer or further in this time
BIG, LOWEST = 0.055, 0.86               # a smaller hand is too far away to be meant; and one so far down lies on the desk


@dataclass(frozen=True)
class Event:
    """``kind``: grab, drag, drop, throw, held, away, apart or together. ``x`` and ``y`` are where the hand is; ``way`` is where a
    throw goes: left, right, up or down."""

    kind: str
    x: float = 0.0
    y: float = 0.0
    way: str = ""


@dataclass(frozen=True)
class State:
    """How it looks now, to be drawn: where the hand is, how nearly closed it is, how much of a held palm has gone by."""

    hands: int = 0
    x: float = 0.0
    y: float = 0.0
    pinch: float = 0.0
    hold: float = 0.0
    holds: bool = False


class OneEuro:
    """The One Euro filter: smooths a lot while something rests, and hardly at all while it is quick, so it neither trembles nor lags."""

    def __init__(self, rest_hz: float = 1.3, quick: float = 8.0, slope_hz: float = 1.0) -> None:
        self.rest_hz, self.quick, self.slope_hz = rest_hz, quick, slope_hz
        self._at: Optional[float] = None
        self._value: Any = None
        self._slope: Any = 0.0

    def __call__(self, at: float, value: Any) -> np.ndarray:
        value = np.asarray(value, dtype=float)
        if self._at is None or at <= self._at:
            self._at, self._value = at, value if self._at is None else self._value
            return self._value
        passed = at - self._at
        share = lambda hz: 1.0 / (1.0 + 1.0 / (2 * math.pi * hz * passed))       # noqa: E731
        self._slope = self._slope + share(self.slope_hz) * ((value - self._value) / passed - self._slope)
        speed = float(np.sqrt(np.sum(np.square(self._slope))))
        self._value = self._value + share(self.rest_hz + self.quick * speed) * (value - self._value)
        self._at = at
        return self._value


def _far(a: np.ndarray, b: np.ndarray) -> float:
    return float(math.hypot(a[0] - b[0], a[1] - b[1]))


def size(points: np.ndarray) -> float:
    """How large the hand is, however it is turned: its palm is seen in full along one side at least."""
    return max(_far(points[0], points[9]), 1.15 * _far(points[5], points[17]), 1e-6)


def centre(points: np.ndarray) -> np.ndarray:
    """The middle of the palm: it stays where it is while the fingers move."""
    return points[[0, 5, 9, 13, 17], :2].mean(0)


def closed(points: np.ndarray) -> float:
    """Thumb to index finger, in sizes of the hand. A fist is no pinch: there the index finger is folded into the palm."""
    if _far(points[8], points[0]) < 1.08 * _far(points[5], points[0]) and straight(points) < 2:
        return 1.0
    return _far(points[4], points[8]) / size(points)


def straight(points: np.ndarray) -> int:
    """How many of the four fingers are stretched out."""
    out = 0
    for first in (5, 9, 13, 17):
        a, b = points[first + 1, :2] - points[first, :2], points[first + 3, :2] - points[first + 1, :2]
        long = math.hypot(*a) * math.hypot(*b)
        out += bool(long > 0 and float(a @ b) / long > 0.8 and _far(points[first + 3], points[0]) > 1.12 * _far(points[first + 1], points[0]))
    return out


def upright(points: np.ndarray) -> float:
    """How far it leans from straight up, in degrees."""
    return abs(math.degrees(math.atan2(points[9, 0] - points[0, 0], points[0, 1] - points[9, 1])))


def palm(points: np.ndarray, was: bool) -> bool:
    """An open hand held up. Once it is one, it takes more for it to stop being one."""
    return straight(points) >= (3 if was else 4) and upright(points) < (55 if was else 38) and _far(points[4], points[8]) > (0.4 if was else 0.6) * size(points)


@dataclass
class _Seen:
    """One hand, from picture to picture."""

    points: np.ndarray
    at: float
    since: float
    smooth: OneEuro = field(default_factory=OneEuro)
    spot: Any = None                    # where it is, smoothed
    pinch: float = 1.0
    path: deque = field(default_factory=lambda: deque(maxlen=12))       # (when, x, y) as it was seen, for its speed
    streak: int = 0                     # pictures in a row that say the other thing about being pinched
    pinched: bool = False
    shut: float = 0.0                   # when thumb and finger were last seen together: that they are apart is known two pictures later

    def take(self, at: float, points: np.ndarray) -> None:
        self.points, self.at = points, at
        middle = centre(points)
        self.spot = self.smooth(at, middle)
        self.path.append((at, *middle))
        now = closed(points)
        self.pinch += 0.7 * (now - self.pinch)
        if now < LOOSE:
            self.shut = at
        other = self.pinch > LOOSE if self.pinched else self.pinch < PINCHED
        self.streak = self.streak + 1 if other else 0
        if self.streak >= 2:
            self.pinched, self.streak = not self.pinched, 0

    def flick(self, until: float) -> str:
        """Where it was thrown at that moment, or nothing: the speed of the last quarter of a second."""
        path = [step for step in self.path if until - 0.26 <= step[0] <= until + 1e-6]
        if len(path) < 3:
            return ""
        # The quickest stretch of it: a hand slows down as it opens.
        fastest = max((math.hypot(b[1] - a[1], b[2] - a[2]) / max(1e-3, b[0] - a[0]) for a, b in zip(path, path[2:])), default=0.0)
        x, y = path[-1][1] - path[0][1], path[-1][2] - path[0][2]
        if fastest < FLICK or math.hypot(x, y) < FLICK_FAR or max(abs(x), abs(y)) < 1.6 * min(abs(x), abs(y)):
            return ""
        return ("right" if x > 0 else "left") if abs(x) > abs(y) else ("down" if y > 0 else "up")


class Gestures:
    """``see`` is given what hands are in each picture, and says what was done. ``state`` is how it stands, to be drawn."""

    def __init__(self) -> None:
        self.state = State()
        self._hands: list[_Seen] = []
        self._holds: Optional[_Seen] = None                 # the hand that has hold of something
        self._from = np.zeros(2)
        self._moved = False
        self._open_since: Optional[float] = None            # the palm that is held up now: since when, where, and how far it has got
        self._open_at = np.zeros(2)
        self._open_last = self._stage = 0.0
        self._alone = 0.0                                   # when two hands were last up
        self._apart: deque = deque(maxlen=40)               # (when, one hand, the other)
        self._rest: Optional[tuple] = None                  # where the two were when they last rested
        self._ready = 0.0                                   # nothing with two hands before this

    @property
    def busy(self) -> bool:
        """Whether a hand is there."""
        return bool(self._hands)

    def see(self, at: float, found: Iterable[np.ndarray], tall: float = 0.75) -> list[Event]:
        """``found``: the points of each hand; ``tall``: the height of the picture, in its widths."""
        self._match(at, [np.asarray(points, dtype=float) for points in found if size(points) >= BIG])
        up = [hand for hand in self._hands if hand.at == at and hand.spot[1] < LOWEST * tall]
        out: list[Event] = []
        if self._holds is not None:
            self._carry(at, out)
        elif len(up) == 1 and not [hand for hand in self._hands if hand is not up[0] and hand.spot[1] < LOWEST * tall]:
            self._one(at, up[0], out)
        else:
            self._open_since = None
        if len(up) >= 2 and self._holds is None:
            self._alone = at
            self._two(at, up[0], up[1], out)
        elif at - self._alone > LOST_S:
            self._apart.clear()
            self._rest = None
        self._tell(at, up)
        return out

    def _match(self, at: float, found: list[np.ndarray]) -> None:
        """Each hand is the one that was nearest to it a picture ago."""
        self._hands = [hand for hand in self._hands if at - hand.at <= LOST_S or hand is self._holds]
        pairs = sorted(((_far(centre(points), centre(hand.points)), n, hand) for n, points in enumerate(found) for hand in self._hands), key=lambda pair: pair[0])
        taken: dict[int, _Seen] = {}
        for far, n, hand in pairs:
            if n not in taken and all(hand is not other for other in taken.values()) and far < 0.35:
                taken[n] = hand
        for n, points in enumerate(found):
            hand = taken.get(n)
            if hand is None:
                hand = _Seen(points, at, at)
                self._hands.append(hand)
            hand.take(at, points)

    # -- one hand
    def _one(self, at: float, hand: _Seen, out: list[Event]) -> None:
        if hand.pinched and at - self._alone > 0.3:         # with two hands up a moment ago, this one only comes away from the other
            self._holds, self._from, self._moved = hand, hand.spot.copy(), False
            self._open_since = None
            out.append(Event("grab", *map(float, hand.spot)))
            return
        if self._open_since is not None and _far(hand.spot, self._open_at) > 0.45 * size(hand.points):
            self._open_since = None                         # it went somewhere: a wave, or a hand on its way
        if palm(hand.points, self._open_since is not None):
            self._open_last = at
            if self._open_since is None:
                self._open_since, self._open_at, self._stage = at, hand.spot.copy(), 0
        elif self._open_since is not None and at - self._open_last > 0.15:
            self._open_since = None
        if self._open_since is None:
            return
        long = at - self._open_since
        for stage, after, kind in ((1, HOLD_S, "held"), (2, AWAY_S, "away")):
            if self._stage < stage and long >= after - 1e-6:
                self._stage = stage
                out.append(Event(kind, *map(float, hand.spot)))

    def _carry(self, at: float, out: list[Event]) -> None:
        hand = self._holds
        if hand.at == at and hand.pinched:
            if not self._moved:
                off = hand.spot - self._from
                if math.hypot(*off) <= STILL:
                    return
                self._moved = True
                self._from = off * (STILL / math.hypot(*off))      # from here on it moves with the hand, and does not jump first
            out.append(Event("drag", *map(float, hand.spot - self._from)))
            return
        if hand.at < at and at - hand.at <= LOST_S and not (at - hand.at > 0.12 and hand.flick(hand.shut)):
            return                                          # out of sight for a moment
        way = hand.flick(hand.shut)
        self._holds, hand.pinched, hand.streak = None, False, 0
        spot = hand.spot - self._from if self._moved else hand.spot
        out.append(Event("throw" if way else "drop", float(spot[0]), float(spot[1]), way))

    # -- two hands
    def _two(self, at: float, one: _Seen, other: _Seen, out: list[Event]) -> None:
        if one.spot[0] > other.spot[0]:
            one, other = other, one
        if min(at - one.since, at - other.since) < 0.2 or any(straight(hand.points) < 2 and not hand.pinched for hand in (one, other)):
            self._apart.clear()
            self._rest = None
            return
        a, b = centre(one.points), centre(other.points)
        self._apart.append((at, a, b))
        lately = [step for step in self._apart if at - step[0] <= 0.26]
        if at >= self._ready and at - lately[0][0] >= 0.15 and all(_far(a, step[1]) < 0.03 and _far(b, step[2]) < 0.03 for step in lately):
            self._rest = (at, a, b)
            return
        if self._rest is None or at - self._rest[0] > SPREAD_S or at < self._ready:
            return
        _, a0, b0 = self._rest
        before, now = _far(a0, b0), _far(a, b)
        both = np.abs((a - a0) + (b - b0)) / 2
        if abs(now - before) < SPREAD or math.hypot(*both) > 0.35 * abs(now - before) or min(_far(a, a0), _far(b, b0)) < 0.2 * abs(now - before):
            return                                          # not enough yet, or both go the same way, or only one of them does
        if now > 1.35 * before or now < 0.65 * before:
            middle = (a + b) / 2
            out.append(Event("apart" if now > before else "together", float(middle[0]), float(middle[1])))
            self._rest, self._ready = None, at + 0.8        # hands that go back to where they were mean nothing by it
            self._apart.clear()

    def _tell(self, at: float, up: list[_Seen]) -> None:
        hand = self._holds or (up[0] if len(up) == 1 else None)
        if hand is None or hand.spot is None:
            self.state = State(len(up))
            return
        spot = hand.spot - self._from if self._holds is hand and self._moved else hand.spot
        near = 1.0 if self._holds is hand else max(0.0, min(1.0, (0.8 - hand.pinch) / (0.8 - PINCHED)))
        hold = min(1.0, (at - self._open_since) / AWAY_S) if self._open_since is not None else 0.0
        self.state = State(max(1, len(up)), float(spot[0]), float(spot[1]), round(near, 2), round(hold, 2), self._holds is hand)
