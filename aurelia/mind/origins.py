"""Where each fact comes from, and how old it is. No fact is shown without either."""

from __future__ import annotations

import time
from typing import Any, Iterable, Mapping, Optional

EYES, HERE, MEMORY = "my eyes", "this computer", "my own notes"
#: What she tells by looking, whatever it is about.
SEEN = {"How sure", "Or perhaps", "Seen in it", "Nearest", "Means", "Exit", "Road", "Leads to", "Still to go", "Street", "It is a", "Road sign", "Street sign", "Sign", "First registered", "Whose it is", "It is", "Colour", "Could be a", "In the video", "Best move", "Largest", "People", "Also there", "Written on it", "Number", "Tail number", "Number plate", "Read", "In it", "Problem",
        "Where", "Light", "Weather", "Plants", "Wheels", "Condition", "Doing", "Made as", "Tells it", "Looks", "Place", "Looks edited", "Looks made by a program"}
KNOWN = {"Named places in sight": "the map of the Moon", "Laid against the map": "the map of the Moon", "Other pictures of it": "Wikimedia Commons", "Against": "Wikimedia Commons", "Tip": MEMORY, "Means": MEMORY,
         "Linked to": "your storyboard", "Part of": EYES, "The caption says": "the caption", "Recalls": "NHTSA", "Crash test": "NHTSA", "Around here": "Wikipedia"}
_SUPER = "¹²³⁴⁵⁶⁷⁸⁹"

Origin = tuple[str, float]                      # who says so, and when it was asked: 0 is now


def age(at: float, now: Optional[float] = None) -> str:
    """In words, how long ago."""
    gone = (time.time() if now is None else now) - at if at else 0
    if gone < 120:
        return "now"
    for size, word in ((3600, "minute"), (86400, "hour"), (30 * 86400, "day"), (365 * 86400, "month"), (float("inf"), "year")):
        if gone < size:
            many = max(1, round(gone / {"minute": 60, "hour": 3600, "day": 86400, "month": 30 * 86400, "year": 365 * 86400}[word]))
            return f"{many} {word}{'s' if many > 1 else ''} old"
    return ""


def origin(look: Any, label: str) -> Origin:
    """Who says this about what is looked at."""
    if label in (own := getattr(look, "origins", {})):
        return own[label]
    found = getattr(look, "found", None)
    if found is not None and label in found.facts:
        name = found.origins.get(label)
        return (str(name[0]), float(name[1] or 0)) if name else (found.sources[-1] if found.sources else "the web", found.at)
    if label in ("About", "In short") and found is not None and found.sources:
        return found.sources[0], found.at
    if label in SEEN:
        return EYES, 0.0
    if label in KNOWN:
        return KNOWN[label], 0.0
    if label.startswith("Weather in "):
        return "Open-Meteo", 0.0
    if look.about == "app":
        return HERE, 0.0
    if look.about == "file":
        return "the file itself", 0.0
    if look.about == "page" and look.page is not None:
        return look.page.site, 0.0
    if look.about in ("code", "error"):
        return "what is on the screen", 0.0
    return EYES, 0.0


def footnotes(look: Any, labels: Iterable[str], now: Optional[float] = None) -> tuple[dict[str, str], list[str]]:
    """A small number for each fact, and what the numbers stand for: ("¹ my eyes, now", "² Wikidata, 3 days old")."""
    order: list[str] = []
    marks = {}
    for label in labels:
        who, at = origin(look, label)
        line = f"{who}, {age(at, now)}"
        if line not in order:
            order.append(line)
        marks[label] = _SUPER[min(order.index(line), 8)]
    return marks, [f"{_SUPER[n]} {line}" if len(line) <= 30 else f"{_SUPER[n]} {line.split(', ')[0][:18]}, {line.rsplit(', ', 1)[1]}"[:32] for n, line in enumerate(order[:8])]


def table(look: Any, rows: Mapping[str, str], now: Optional[float] = None) -> list[list[str]]:
    """Every fact with its source and its age, the oldest first."""
    out = []
    for label, value in rows.items():
        who, at = origin(look, label)
        out.append((at or time.time(), [label[:60], str(value)[:110], who[:60], age(at, now)]))
    return [row for _, row in sorted(out, key=lambda r: r[0])]
