"""From a sign over a road to the spot it stands on, and the way the camera looked.

"245, Woodlake, Porterville, turn left, 1/4 mile" is a riddle with one answer. Road 245 leaves other roads in a handful of
places near those towns. In one of them the picture fits the land, a car that comes along the other road has 245 on its
left, and a quarter of a mile before that stood the camera. OpenStreetMap is asked for the roads by their numbers, around
the towns on the sign, and for nothing else.
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field
from itertools import product
from typing import Any, Callable, Iterable, Optional, Sequence

from .fetch import get
from .places import Place, _named, distance_km
from .spot import NEAR, _apart

log = logging.getLogger("aurelia.mind")
SEEN_BEFORE_KM = 0.04                           # so far before the sign is the camera, when it can be read
_NUMBER = re.compile(r"(?:(?:I|US|SR|CA|HWY|RT|RTE|ROUTE|STATE ROUTE|[A-Z]{1,2})[- ]?)?(\d{1,4}[A-Z]?)", re.IGNORECASE)
_PART = {"1/4": 0.25, "1/2": 0.5, "3/4": 0.75, "¼": 0.25, "½": 0.5, "¾": 0.75}
_AHEAD = re.compile(r"(?<![\d.])(\d+ )?(1/4|1/2|3/4|[¼½¾]|\d+(?:[.,]\d+)?)\s*(miles?|mi|km|m|ft|feet|yds?|yards?)\b", re.IGNORECASE)
_KM = {"mi": 1.609, "km": 1.0, "m": 0.001, "ft": 0.000305, "fe": 0.000305, "yd": 0.000914, "ya": 0.000914}
#: A small "1/4" is read as a V and an A.
_QUARTER = re.compile(r"^(?:V|I/|l/|1/|/)\s?[Aa4]\s*(?=mile)", re.IGNORECASE)


@dataclass
class Board:
    """What a sign that points somewhere says."""

    road: str = ""
    towns: list[Place] = field(default_factory=list)
    turn: str = ""                              # left, right, or nothing
    ahead: float = 0.0                          # in km, to where one turns

    def said(self) -> str:
        way = f", {self.turn}" if self.turn else ""
        far = "" if not self.ahead else " in a quarter of a mile" if abs(self.ahead - 0.402) < 0.01 else " in half a mile" if abs(self.ahead - 0.805) < 0.01 else \
            f" in {round(self.ahead * 1000, -1):.0f} metres" if self.ahead < 1 else f" in {self.ahead:.0f} kilometres"
        return f"{self.road} to {' and '.join(t.name for t in self.towns[:2])}{way}{far}"


@dataclass
class Stand:
    """Where the camera must have been for the sign to be true."""

    lat: float
    lon: float
    heading: float
    on: str                                     # the road it was on
    to: str                                     # the road the sign points to
    junction: tuple[float, float] = (0.0, 0.0)
    chance: int = 0
    others: int = 0


def tidy(lines: Iterable[str]) -> list[str]:
    """A sign read twice, at two sizes: of "24" and "245" the longer one stands, and a V-A before MILE is a quarter."""
    out: list[str] = []
    for line in lines:
        line = _QUARTER.sub("1/4 ", " ".join(line.split()))
        if line and not any(line.lower() in o.lower() for o in out):
            out = [o for o in out if o.lower() not in line.lower() or len(o) < 2] + [line]
    return out


def board(lines: Iterable[str], country: str) -> Optional[Board]:
    """The road, the towns, the turn and how far, when the lines are those of a sign that points somewhere."""
    lines, found = tidy(lines), Board()
    choices: list[list[Place]] = []
    for line in lines:
        if far := _AHEAD.search(line):
            part = _PART.get(far[2]) or float(far[2].replace(",", "."))
            found.ahead = found.ahead or (float(far[1] or 0) + part) * _KM[far[3].lower()[:2]]
            continue
        if number := _NUMBER.fullmatch(line):
            found.road = found.road or number[1].upper()
        if way := re.search(r"\b(left|right)\b", line, re.IGNORECASE):
            found.turn = way[1].lower()
        elif re.fullmatch(r"[^\W\d][\w .'’-]{2,30}", line) and (towns := [p for p in _named(line) if p.country == country]):
            choices.append(towns[:12])
    if not found.road or not choices or found.ahead > 30:
        return None
    # there are Woodlakes in many states: those that are near each other are meant
    found.towns = list(min(product(*choices[:3]), key=lambda c: sum(distance_km(a, b) for a in c for b in c)))
    return found


def _bearing(a: Sequence[float], b: Sequence[float]) -> float:
    lat, lat2, lon = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    return math.degrees(math.atan2(math.sin(lon) * math.cos(lat2), math.cos(lat) * math.sin(lat2) - math.sin(lat) * math.cos(lat2) * math.cos(lon))) % 360


def _number(ref: str) -> set[str]:
    """CA 245;CR J27 has the numbers 245 and J27."""
    return {part.split()[-1].split("-")[-1].upper() for part in re.split(r"[;,/]", ref) if part.strip()}


class _Net:
    """The roads of one number, to walk along."""

    def __init__(self, ways: Iterable[dict], at: dict[int, tuple[float, float]]) -> None:
        self.at, self.next = at, {}
        for way in ways:
            for a, b in zip(way["nodes"], way["nodes"][1:]):
                if a in at and b in at:
                    self.next.setdefault(a, []).append(b)
                    self.next.setdefault(b, []).append(a)

    def walks(self, start: int, km: float) -> list[list[tuple[float, float]]]:
        """Every way out of a point, as far as that."""
        out = []
        for step in dict.fromkeys(self.next.get(start, ())):
            path, gone, last, here = [self.at[start]], 0.0, start, step
            while True:
                away = _apart(self.at[last], self.at[here])
                if gone + away >= km:
                    share = (km - gone) / away if away else 0.0
                    a, b = self.at[last], self.at[here]
                    path.append((a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share))
                    out.append(path)
                    break
                gone += away
                path.append(self.at[here])
                came = _bearing(self.at[last], self.at[here])
                on = [n for n in self.next.get(here, ()) if n != last]
                if not on:
                    break
                last, here = here, min(on, key=lambda n: abs((_bearing(self.at[here], self.at[n]) - came + 180) % 360 - 180))       # noqa: B023 - used at once
        return out


def roads(sign: Board, ask: Callable[..., Any] = get) -> dict:
    """The road on the sign around its towns, and every numbered road that meets it."""
    lats, lons = [t.lat for t in sign.towns], [t.lon for t in sign.towns]
    up = 0.75
    side = up / max(0.2, math.cos(math.radians(sum(lats) / len(lats))))
    box = f"{min(lats) - up:.3f},{min(lons) - side:.3f},{max(lats) + up:.3f},{max(lons) + side:.3f}"
    ours = f'["ref"~"(^|[ ;-]){re.escape(sign.road)}($|;)"]'
    query = (f'[out:json][timeout:25];way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"]{ours}({box})->.r;node(w.r)->.n;'
             f'way(bn.n)["highway"~"^(motorway|trunk|primary|secondary)$"]["ref"]->.o;(.r;.o;)->.all;.all out body 900;node(w.all);out skel;')
    return json.loads(ask(NEAR, {"data": query}, pause=1.0, timeout=30.0, most=12_000_000))


def stands(sign: Board, reply: dict) -> list[Stand]:
    """Every spot on the map where this sign would be true."""
    at = {e["id"]: (e["lat"], e["lon"]) for e in reply.get("elements", []) if e.get("type") == "node"}
    ways = [e for e in reply.get("elements", []) if e.get("type") == "way" and e.get("tags", {}).get("ref")]
    ours = [w for w in ways if sign.road in _number(w["tags"]["ref"])]
    target = _Net(ours, at)
    others: dict[str, list[dict]] = {}
    for way in ways:
        if sign.road not in _number(way["tags"]["ref"]):
            for ref in re.split(r"\s*;\s*", way["tags"]["ref"]):
                others.setdefault(ref, []).append(way)
    out: list[Stand] = []
    for ref, theirs in others.items():
        net = _Net(theirs, at)
        for node in set(net.next) & set(target.next):
            here = at[node]
            if any(_apart(here, (t.lat, t.lon)) < 3 for t in sign.towns):
                continue                        # nobody is shown the way to a town he stands in
            if any(s.on == ref and _apart(s.junction, here) < 0.3 for s in out):
                continue                        # the two lanes of one road
            leaving = target.walks(node, 0.06)
            if len(leaving) > 1:                # it goes on both ways: the one toward the towns is meant
                middle = (sum(t.lat for t in sign.towns) / len(sign.towns), sum(t.lon for t in sign.towns) / len(sign.towns))
                leaving = [min(leaving, key=lambda w: abs((_bearing(here, w[-1]) - _bearing(here, middle) + 180) % 360 - 180))]       # noqa: B023
            for way in net.walks(node, max(0.08, sign.ahead + SEEN_BEFORE_KM)):
                coming = _bearing(_along(way, 0.06), here)
                turns = [(_bearing(here, w[-1]) - coming + 540) % 360 - 180 for w in leaving]
                fits = not sign.turn or any((-155 < t < -20) if sign.turn == "left" else (20 < t < 155) for t in turns)
                if fits:
                    out.append(Stand(*way[-1], _bearing(way[-1], _along(way, sign.ahead)), ref, sign.road, here))
    return out


def _along(path: Sequence[tuple[float, float]], km: float) -> tuple[float, float]:
    """The point so far along a walk."""
    gone = 0.0
    for a, b in zip(path, path[1:]):
        step = _apart(a, b)
        if gone + step >= km and step:
            share = (km - gone) / step
            return a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share
        gone += step
    return path[-1]


def choose(all_: Sequence[Stand], likely: Callable[[Sequence[tuple[float, float]]], Sequence[float]]) -> Optional[Stand]:
    """The one whose land goes best with the picture. ``likely`` gives a share of one to each spot."""
    if not all_:
        return None
    worth = list(likely([(s.lat, s.lon) for s in all_]))
    best = max(range(len(all_)), key=lambda n: worth[n])
    found = all_[best]
    found.chance = min(92, round(100 * worth[best]))
    found.others = len(all_) - 1
    return found
