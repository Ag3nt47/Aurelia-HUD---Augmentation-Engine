"""What a vehicle in a video is, told no closer than its views allow.

Three things are asked, one after the other. Is it a tram, a bus, a train or a lorry: what finds things in a video mixes these up, so
its best views decide together. What shape has it: a van, an estate car. And which make: only when two sharp views, taken apart from
each other, say the same one. A smear looks like a Prius as easily as like any other car.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Iterable, NamedTuple, Optional, Sequence

import numpy as np

from .eyes import BODIES, LIKELY, Guess, Sight, crop, fitting
from .sightings import sharp

KINDS = frozenset({"car", "truck", "bus", "train", "tram", "van", "motorcycle", "boat", "airplane", "helicopter"})
#: What is long and on a road or on rails, by what its looks may be named.
LONG = {
    "tram": {"tram"},
    "bus": {"city bus", "double-decker bus", "school bus"},
    "train": {"train", "subway train", "high-speed train", "steam locomotive", "shinkansen", "tgv", "monorail"},
    "truck": {"semi-trailer truck", "garbage truck", "fire engine", "pickup truck", "van", "camper van", "recreational vehicle", "crane machine", "bulldozer", "excavator"},
}
_VEHICLE = re.compile(r"\b(?:car|cab|taxi(?:cab)?|van|minivan|SUV|jeep|limousine|convertible|truck|lorry|bus|minibus|trolleybus|tram|train|locomotive|monorail|motorcycle|moped|scooter|bicycle|cyclist|boat|"
                      r"speedboat|motorboat|sailboat|rowboat|yacht|ferry|ship|canoe|kayak|gondola|submarine|airplane|airliner|aircraft|jet|glider|biplane|helicopter|ambulance|tractor|fire engine|"
                      r"Boeing 747|Airbus A380|Concorde|Shinkansen|TGV|recreational vehicle|excavator|bulldozer|forklift)\b")
#: So far ahead of the other three one of them must be to be taken for it, against what the finder said. Over 90 photos of trams, buses
#: and trains, sharp and as small and smeared as in a video, every tram that led at all was one or a rail car built like one.
AHEAD = 0.002
#: One that was taken for a car is something longer only when that stands well clear: a van from behind has much of a bus.
FAR_AHEAD = 0.02
#: An old car with its lamps and wheels in the open passes for a motorcycle or a truck with what finds things. What it looks like by far decides.
OPEN_CAR = 0.012
_CYCLES = {"motorcycle", "moped", "motor scooter", "scooter", "dirt bike", "sidecar"}
_CARS = BODIES | {"taxi", "police car", "ambulance", "minivan"}
#: Said of any old car on a field, when "vintage car" is as near.
_LIKE_OLD, AS_NEAR = {"rally car", "race car", "hot rod"}, 0.012
LEADS_BY = 0.006                # as a name for a photo must
#: How crisp a view must be, once it is as small as the eye sees it. Of 95 sharp photos of cars nine in ten come to 35 and more, the same
#: photos taken 200 pixels wide, a little blurred, and enlarged again to 11 at the most. In a walk through Lisbon near cars came to 45, far ones to 3 to 13.
CRISP, FAIR = 25.0, 7.0
LEAST_PX = 160                  # and so many pixels long, for a make to be read off it
MAKE_CHANCE = 70                # of the makes this likely 19 of 22 were right on sharp photos, the other three a near relation of the car

#: What looks this little like any vehicle is none, whatever the finder took it for: of 72 "vehicles" in a walk by the sea 29 were sun
#: shades, benches, walls and smears. These leave out 26 of them, and one of the 43 that were real; and 9 of 315 good photos of vehicles. A café with
#: an awning passes for a bus most easily.
LEAST, LEAST_LONG = 0.094, 0.108


class Judged(NamedTuple):
    seen: Sight                 # what it may be called, the likeliest first
    kind: str                   # what kind of thing it is by now: the finder's own word, or "tram" where that was wrong
    there: bool                 # whether it is a vehicle at all


def crisp(view: np.ndarray) -> float:
    """How much there is to see on a view, whatever its size: one that was only enlarged is as poor as it was."""
    import cv2
    scale = 224 / max(view.shape[:2])
    return sharp(cv2.resize(view, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR))


def exact(name: str) -> bool:
    """A make, a model, one very type: "Volkswagen Golf", "Boeing 747". "SUV" is a shape."""
    return name[:1].isupper() and name.lower() not in BODIES


def long_one(seen: Sight, but: Iterable[str] = ()) -> tuple[str, float]:
    """Which of the long ones it looks like most, and how far ahead of the next that is."""
    best = {kind: max((g.score for g in seen.guesses if g.name.lower() in names and kind not in but), default=0.0) for kind, names in LONG.items()}
    first, second = sorted(best, key=lambda kind: -best[kind])[:2]
    return (first, best[first] - max(best[second], LIKELY - AHEAD)) if best[first] else ("", 0.0)


#: What is said only when it is plain to see: a car that is called one of these and is none is a mistake everybody notices.
ON_DUTY = {"police car", "police van", "ambulance", "fire truck", "fire engine", "taxi", "cab", "hearse", "limousine"}
DUTY_CHANCE = 70


#: What a page calls the thing it shows, among those that look alike.
_TITLED = re.compile(r"\b(?:(trams?|streetcars?|strassenbahn|straßenbahn|tramway)|(bus(?:es)?)|(trains?|railway|locomotives?))\b", re.IGNORECASE)
SAME_KIND = 0.03
#: On wheels at an airfield, and named for its broad wings: said of a dozen small planes and right of none.
_NEVER = {"seaplane", "floatplane"}


def named_in(title: str) -> str:
    """Trams in Berlin: what the page says it shows. "" when it names none of the long ones, or several."""
    kinds = {("tram", "bus", "train")[next(n for n, part in enumerate(m.groups()) if part)] for m in _TITLED.finditer(title)}
    return kinds.pop() if len(kinds) == 1 else ""


def judge(eyes: Any, pictures: Sequence[Any], kind: str, but: Iterable[str] = (), titled: str = "") -> Judged:
    """What the views of one thing show together, with every name left out that they are not good enough for. ``but``: what it was said not to be."""
    kind, but = kind.lower(), {name.lower() for name in but} | _NEVER
    views = [picture for picture in pictures if picture is not None and picture.size]
    looks = [eyes.numbers(crop(view, (0, 0, view.shape[1], view.shape[0]), 0.0)) for view in views]
    mean = np.mean(looks, axis=0)
    # Not only what is likeliest: which make or which kind of bus comes second decides too.
    every = eyes.judge(mean / max(float(np.linalg.norm(mean)), 1e-6), 60)
    every = replace(every, guesses=tuple(g for g in every.guesses if g.name.lower() not in but))
    there = max((g.score for g in every.guesses if g.sort in ("own", "car") or _VEHICLE.search(g.name)), default=0.0)
    if kind in ("motorcycle", "truck") and "car" not in but:
        cars = max((g.score for g in every.guesses if (g.sort == "car" or g.name.lower() in _CARS - {"van", "pickup truck"}) and g.name != "Ford F-150"), default=0.0)
        own = max((g.score for g in every.guesses if g.name.lower() in (_CYCLES if kind == "motorcycle" else LONG["truck"] | {"truck"})), default=0.0)
        kind = "car" if cars >= max(own + OPEN_CAR, LIKELY) else kind
    if kind == "car" or kind in LONG:
        what, lead = long_one(every, but)
        if kind == "car":
            cars = max((g.score for g in every.guesses if g.sort == "car" or g.name.lower() in _CARS), default=0.0)
            kind = what if what in ("tram", "bus", "train") and next(g.score for g in every.guesses if g.name.lower() in LONG[what]) >= max(cars, LIKELY) + FAR_AHEAD else kind
        elif what and lead >= AHEAD:
            kind = what
        if titled and titled != kind and kind in LONG and titled not in but:       # the page names it, and it looks like that as well
            theirs = max((g.score for g in every.guesses if g.name.lower() in LONG[titled]), default=0.0)
            kind = titled if theirs and theirs >= max((g.score for g in every.guesses if g.name.lower() in LONG[kind]), default=0.0) - SAME_KIND else kind
    if kind in LONG:
        return Judged(replace(every, guesses=_one_of(kind, every)), kind, there >= LEAST_LONG)
    seen = fitting(every, kind)
    if kind == "car" and seen.best is not None and seen.best.name in _LIKE_OLD:
        old = next((g for g in seen.guesses if g.name == "vintage car" and g.score >= seen.best.score - AS_NEAR), None)
        seen = replace(seen, guesses=(old, *(g for g in seen.guesses if g is not old))) if old is not None else seen
    good = [crisp(view) for view in views]
    if max(good, default=0.0) < FAIR and kind in ("car", "airplane", "boat", "motorcycle"):
        return Judged(replace(seen, guesses=()), kind, there >= LEAST)              # a smear: a car, and that is all anybody could say
    if seen.best is not None and seen.best.name.lower() in ON_DUTY and seen.chance < DUTY_CHANCE:
        return Judged(replace(seen, guesses=()), kind, there >= LEAST)              # headlights at night are no blue light: a car is all that is sure
    make = next((g for g in seen.guesses if exact(g.name)), None)
    if make is not None and not _sure_of(make, seen, eyes, looks, good, views, kind, but):
        plain = tuple(g for g in seen.guesses if not exact(g.name) or g.sort == "own")
        hints = tuple(g for g in seen.guesses if g not in plain) if kind == "car" and max(good) >= CRISP and plain else ()
        seen = replace(seen, guesses=(*plain, *hints))      # its shape goes first; which make it could be is known to those who ask further, unless it is a blur
    return Judged(seen, kind, there >= LEAST)


def _one_of(kind: str, seen: Sight) -> tuple[Guess, ...]:
    """The guesses of this kind. Which bus only when that leads: else it is a bus."""
    own = tuple(g for g in seen.guesses if g.sort == "own")
    fits = [g for g in seen.guesses if g.name.lower() in LONG[kind]]
    if not fits:
        return own
    first = fits[0]
    # The plain word stands beside its sorts and takes nothing from the first of them: a train that is as much a steam locomotive is one.
    sorts = [g for g in fits if g.name.lower() != kind]
    if first.name.lower() == kind and sorts and first.score - sorts[0].score < LEADS_BY and (len(sorts) == 1 or sorts[0].score - sorts[1].score >= 2 * LEADS_BY):
        fits = sorts
        first = fits[0]
    if len(fits) > 1 and first.score - fits[1].score < LEADS_BY or first.name in ("city bus", "subway train") or exact(first.name) and seen.chance < MAKE_CHANCE:
        return (*own, Guess(kind, "vehicle", first.score))      # "city bus" says no more than "bus" does, and a train by a platform is no more a subway for that
    return (*own, first)


def _sure_of(make: Guess, seen: Sight, eyes: Any, looks: list, good: list[float], views: list, kind: str, but: set[str]) -> bool:
    """Whether two views that are good enough each say this very make."""
    if make is not seen.best or seen.chance < MAKE_CHANCE:
        return False
    says = 0
    for look, clear, view in zip(looks, good, views):
        if clear >= CRISP and max(view.shape[:2]) >= LEAST_PX:
            first: Optional[Guess] = next((g for g in fitting(eyes.judge(look, 24), kind).guesses if exact(g.name) and g.name.lower() not in but), None)
            says += first is not None and first.name == make.name
    return says >= 2
