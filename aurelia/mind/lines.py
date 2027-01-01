"""Where a tram, a bus or a train of a line goes, and who runs it, from OpenStreetMap's open data. Asked with the line's name and the
town the video is in; nothing of the video itself is sent."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable, Optional

from .fetch import get_json
from .spot import NEAR

ROUTES = {"tram": "tram|light_rail", "bus": "bus|trolleybus", "train": "train|light_rail|subway|railway"}
WITHIN_M = 20_000
#: What a firm writes on its vehicles, and the name it is looked up by.
BADGES = {"BVG": "Berliner Verkehrsbetriebe", "RATP": "RATP", "TfL": "Transport for London", "SBB": "Swiss Federal Railways", "ÖBB": "Austrian Federal Railways",
          "SNCF": "SNCF", "MTA": "Metropolitan Transportation Authority", "GVB": "GVB"}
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
    item: str = ""                              # the operator's number in Wikidata
    number: int = 0                             # of the route on the open map

    @property
    def said(self) -> str:
        ends = f"{self.start} to {self.end}" if self.start and self.end and self.start != self.end else self.end or self.start
        return ", ".join(filter(None, (ends, f"{len(self.stops)} stops" if len(self.stops) > 2 else "")))


_WORDS = ((r"\b(?:hauptbahnhof|hbf)\b\.?", "hbf"), (r"stra(?:ß|ss)e\b|str\.|str\b", "str"), (r"\b(?:street|st\.)", "st"), (r"\bnám(?:ěstí|\.)", "nam"), (r"\b(?:platz|pl\.)", "pl"))


def alike(a: str, b: str) -> bool:
    """Whether two writings are of one stop: "S+U Hauptbahnhof" on the map is "Hauptbahnhof" on the tram, and "Str." is "Straße"."""
    def plain(name: str) -> str:
        name = re.sub(r"^(?:S\+U|U\+S|[SU])\s+", "", re.sub(r"[(\[].*?[)\]]", "", name.strip())).casefold()
        for long, short in _WORDS:
            name = re.sub(long, short, name)
        return re.sub(r"[\W_]+", "", name)
    a, b = plain(a), plain(b)
    short, long = sorted((a, b), key=len)
    return len(short) >= 3 and (a == b or len(short) >= 5 and (long.startswith(short) or long.endswith(short)) or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.82)


def find(ref: str, kind: str, at: tuple[float, float], ask: Callable[..., Any] = get_json, towards: str = "") -> Optional[Line]:
    """The line of that name near there. None where the map knows none, or two different ones it cannot tell apart.
    ``towards``: what stands on it as its end. The map has each direction by itself, and then it is that one."""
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
    heads = lambda row: bool(towards) and (alike(towards, text(row["tags"].get("to"))) or bool(there := stops(row)) and alike(towards, there[-1].name))      # noqa: E731
    best = max(found, key=lambda row: (heads(row), len(stops(row))))
    there = stops(best)
    start, end = text(best["tags"].get("from")), text(best["tags"].get("to"))
    return Line(ref, start or (there[0].name if there else ""), end or (there[-1].name if there else ""), next(iter(operators), ""), there,
                next((item for row in found if re.fullmatch(r"Q\d+", item := str(row["tags"].get("operator:wikidata", "")))), ""), best["id"] if isinstance(best.get("id"), int) else 0)
