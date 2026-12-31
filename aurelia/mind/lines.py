"""Where a tram, a bus or a train of a line goes, and who runs it, from OpenStreetMap's open data. Asked with the line's name and the
town the video is in; nothing of the video itself is sent."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .fetch import get_json
from .spot import NEAR

ROUTES = {"tram": "tram|light_rail", "bus": "bus|trolleybus", "train": "train|light_rail|subway|railway"}
WITHIN_M = 20_000
_REF = re.compile(r"[A-Z0-9][A-Z0-9 -]{0,6}")


@dataclass(frozen=True)
class Stop:
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Line:
    ref: str
    start: str = ""
    end: str = ""
    operator: str = ""
    stops: tuple[Stop, ...] = field(default=())

    @property
    def said(self) -> str:
        ends = f"{self.start} to {self.end}" if self.start and self.end and self.start != self.end else self.end or self.start
        return ", ".join(filter(None, (ends, f"{len(self.stops)} stops" if len(self.stops) > 2 else "")))


def find(ref: str, kind: str, at: tuple[float, float], ask: Callable[..., Any] = get_json) -> Optional[Line]:
    """The line of that name near there. None where the map knows none, or two different ones it cannot tell apart."""
    ref, routes = ref.strip().upper(), ROUTES.get(kind)
    if routes is None or not _REF.fullmatch(ref):
        return None
    query = (f'[out:json][timeout:20];relation["type"="route"]["route"~"^({routes})$"]["ref"="{ref}"]'
             f"(around:{WITHIN_M},{at[0]:.4f},{at[1]:.4f});out body 6;node(r);out body;")
    rows = ask(NEAR, {"data": query}).get("elements") or []
    found = [row for row in rows if row.get("type") == "relation" and isinstance(row.get("tags"), dict)]
    if not found:
        return None
    text = lambda value: re.sub(r"\s+", " ", str(value or "")).strip()[:80]     # noqa: E731
    operators = {text(row["tags"].get("operator")) for row in found} - {""}
    if len(operators) > 1:                      # line 1 of two towns: which one it is nobody can tell
        return None
    places: dict[int, tuple[float, float]] = {}
    names: dict[int, str] = {}
    for row in rows:
        if row.get("type") == "node":
            if isinstance(row.get("lat"), (int, float)) and isinstance(row.get("lon"), (int, float)):
                places[row["id"]] = row["lat"], row["lon"]
            if name := text((row.get("tags") or {}).get("name")):
                names[row["id"]] = name

    def stops(row: dict) -> tuple[Stop, ...]:
        out: list[Stop] = []
        for member in row.get("members") or []:
            number = member.get("ref")
            if member.get("type") == "node" and str(member.get("role", "")).startswith("stop") and number in places and number in names:
                if not out or out[-1].name != names[number]:
                    out.append(Stop(names[number], *places[number]))
        return tuple(out)
    best = max(found, key=lambda row: len(stops(row)))
    there = stops(best)
    start, end = text(best["tags"].get("from")), text(best["tags"].get("to"))
    return Line(ref, start or (there[0].name if there else ""), end or (there[-1].name if there else ""), next(iter(operators), ""), there)
