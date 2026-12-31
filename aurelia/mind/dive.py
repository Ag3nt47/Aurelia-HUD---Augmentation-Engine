"""The longer one looks at a picture, the deeper she goes: from what it is to everything that is in it.

After the first look-up she goes on in layers, for as long as the pointer rests. Each layer is short, says on the
screen what it does, and is not begun once the person has gone on:

- **details**: each thing in the picture is found, locked on to and named; on the Moon and Mars, each named place;
- **lettering**: number plates, tail numbers and brand names are read, and hazy ones cleared up first;
- **surroundings**: where it was taken, the light, the weather, what grows there, what the animal is doing;
- **by name**: what belongs to such a thing and was not found yet is looked for: a car's tyres, the insects round a lion;
- **research**: what matters for its kind: a car's years, recalls and price, where a crater's name comes from;
- **a second opinion**: other pictures of it, and of what it might be instead, are held against this one;
- **more**: pages and videos.

What a layer finds is kept with the thing only when it is worth keeping: tied to a task or a project, or asked for.
People are counted and never described or named.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import KW_ONLY, dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, Optional
from urllib.parse import quote, quote_plus

import numpy as np

from .abilities import Abilities
from .atlas import Atlas, Feature
from .clearing import Cleared, blurred, clear, haze, plain
from .eyes import _ALIVE, _FITS, FLIES, KINDS_ONLY, PEOPLE, PLAIN, Sight, crop, fitting
from . import signs
from .lookup import TAIL, shop_links
from .nets import Box, Nets, Seen, Written, _cut, _shared
from .tracks import own_label
from .deduce import may_go_closer
from .sureness import doubt, with_doubt

if TYPE_CHECKING:
    from .scholar import Look, Scholar

log = logging.getLogger("aurelia.mind")
SEEK_S = 5.0                        # the slow search by name begins after this long a look
MOST = 10
MOST_FIGURES = 6
#: What a photographer or an agency prints over a photo.
CREDIT = re.compile(r"©|\(c\)|photograph|\bphotos?\b|copyright|getty|shutterstock|alamy|flickr|istock|\bimages\b", re.I)
NEARER = 0.001                      # the tilt of lettering that was read from nearer by
POINT_S = 0.5                       # so long the pointer rests on one spot before it is meant
CREATURES = {"animal", "dog", "cat", "bird", "bug"}
#: What is worth looking for by its name, for each kind of thing. The names on the right are how it is then said.
WANTED: tuple[tuple[Callable[["Look"], bool], tuple[str, ...]], ...] = (
    (lambda k: k.sort == "car" or bool(re.search(r"\b(truck|van|bus|suv)\b", k.name, re.I)), ("tire", "wheel", "headlight", "license plate", "side mirror", "windshield", "car grille", "door handle", "exhaust pipe", "car badge")),
    (lambda k: bool(re.search(r"cycl|bike|bicycle|motorcycle", k.name, re.I)), ("bicycle helmet", "sunglasses", "bicycle wheel", "water bottle", "cycling shoe", "glove", "bicycle saddle", "race number")),
    (lambda k: bool(FLIES.search(k.name)) or k.about == "aircraft", ("jet engine", "propeller", "landing gear", "cockpit window", "tail fin", "wing", "rotor", "airport vehicle")),
    (lambda k: k.sort in CREATURES, ("fly", "insect", "bird", "tree", "grass", "log", "rock", "flower", "bamboo", "water", "fence", "collar")),
    (lambda k: k.sort == "place", ("clock", "statue", "flag", "tree", "boat", "car", "bridge", "tower", "street lamp", "sign")),
    (lambda k: k.sort == "food", ("fork", "plate", "glass", "bowl", "herb", "lemon", "sauce", "bread")),
)
STREETS = re.compile(r"\b(street|road|highway|building|skyscraper|shop|store|storefront|city|town|sign|signpost|billboard|traffic|hotel|restaurant|caf[eé]|station|house|bridge|square)\b", re.I)
SAID = {"tire": "tyre", "license plate": "number plate", "car grille": "grille", "car badge": "badge", "airport vehicle": "airport vehicle"}
ASPECTS = {"setting": "Where", "weather": "Weather", "light": "Light", "plants": "Plants", "doing": "Doing", "wheels": "Wheels", "condition": "Condition", "made": "Made as"}
OUTSIDE = {"savanna", "forest", "jungle", "desert", "beach", "mountains", "a meadow or lawn", "a garden or park", "a zoo enclosure", "a city street", "a country road", "a car park", "a race track", "an airfield", "in the air", "open water", "a snowy place", "a farm"}

#: Of these the land or the street shows. A zoo, a stadium or a museum looks the same anywhere.
LANDS = {"savanna", "forest", "jungle", "desert", "beach", "mountains", "a meadow or lawn", "a city street", "a country road", "a farm"}


@dataclass
class Detail:
    """One thing she locked on to within a picture."""

    name: str
    sort: str = "thing"
    chance: int = 0                             # percent; 0 where there is none to give
    box: Box = (0, 0, 1, 1)                     # in the picture of the dive
    _: KW_ONLY
    rect: tuple[float, float, float, float] = (0, 0, 1, 1)     # on the screen
    rows: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)
    how: str = "finder"                         # finder, seeker, lettering, atlas
    crop: Any = None
    near: Any = None                            # with some room around it, and where that begins in the picture of the dive
    vain: bool = False                          # a number that could not be read
    cleared: Optional[Cleared] = None

    @property
    def said(self) -> str:
        return with_doubt(self.name, self.chance)


def _holds(box: Box, point: tuple[float, float]) -> bool:
    return box[0] <= point[0] <= box[0] + box[2] and box[1] <= point[1] <= box[1] + box[3]


@dataclass
class View:
    """A sharp look at the thing for the dive: its pixels, and where they are on the screen."""

    picture: np.ndarray
    left: float
    top: float
    scale: float                                # screen pixels for one of the picture

    def on_screen(self, box: Box) -> tuple[float, float, float, float]:
        x, y, w, h = box
        return self.left + x * self.scale, self.top + y * self.scale, w * self.scale, h * self.scale


class Diver:
    """Runs on the scholar's thread. ``view(rect, longest)`` looks closely at a place on the screen."""

    def __init__(self, scholar: "Scholar", abilities: Abilities, nets: Nets, view: Callable[[tuple, int], Optional[View]], atlas: Optional[Atlas] = None) -> None:
        self.scholar, self.abilities, self.nets, self._view, self.atlas = scholar, abilities, nets, view, atlas or Atlas()
        self.lands: Optional[Callable[[Any], tuple[str, int]]] = None      # which country a view looks like, and in percent

    def around(self, rect: tuple) -> Optional[View]:
        """A close look at any place on the screen."""
        return self._view(rect, 1280)

    # -- the picture itself
    def keep(self, look: "Look") -> None:
        """At once, while nothing of hers lies over it: what comes up later may cover it, and would be read as part of it."""
        look.sharp = self._view(look.area, 1600)

    def sharp(self, look: "Look", rect: Optional[tuple] = None) -> Optional[View]:
        """All of the picture, or a piece: as first seen, or as it is now where it moves."""
        now, first = self._view(look.area, 1600), look.sharp
        if first is not None and now is not None and first.picture.shape == now.picture.shape and not self._moved(first.picture, now.picture):
            now = first
        elif now is not None:
            look.sharp = now
        if rect is None or now is None:
            return now
        x, y, w, h = rect
        a, b = max(0, round((x - now.left) / now.scale)), max(0, round((y - now.top) / now.scale))
        piece = now.picture[b:b + max(1, round(h / now.scale)), a:a + max(1, round(w / now.scale))]
        return View(piece.copy(), now.left + a * now.scale, now.top + b * now.scale, now.scale) if piece.size else None

    @staticmethod
    def _moved(first: np.ndarray, now: np.ndarray) -> bool:
        """Another picture, or the next of a video. A window over some of it changes that part alone."""
        import cv2
        small = lambda picture: cv2.resize(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), (48, 48), interpolation=cv2.INTER_AREA).astype(np.int16)
        return float((np.abs(small(first) - small(now)) > 4).mean()) > 0.5

    # -- the order of things
    def dive(self, look: "Look") -> None:
        view = self.sharp(look)
        if view is None or min(view.picture.shape[:2]) < 60:
            return
        look.depth = max(look.depth, 2)
        for title, at, layer in (("Finding the details", 0.0, self._details), ("Reading what is written on it", 0.0, self._lettering), ("Looking at the surroundings", 0.0, self._surroundings),
                                 ("Researching it further", 0.0, self._research), ("Comparing it with other pictures", 0.0, self._confirm), ("Looking for what belongs to it", SEEK_S, self._seek), ("Finding pages and videos", 0.0, self._more)):
            if at and not self._linger(look, look.began + at) or not self.scholar._still(look):
                return
            if title in look.layers:
                continue                                # she was here before the pointer left for a moment
            self.pointed(look)
            look.doing = title
            self.scholar._tell("state", look)
            began, before = time.monotonic(), (len(look.details), len(look.deeper))
            try:
                layer(look, view)
            except Exception as error:              # a layer that fails leaves the rest
                log.exception("A layer of the dive failed")
                self.scholar.record.add("error", where=f"dive: {title}", error=f"{type(error).__name__}: {error}", of=look.record)
                continue
            finally:
                look.doing = ""
            if self.scholar._still(look):
                look.layers.add(title)
            if (len(look.details), len(look.deeper)) != before:
                look.depth += 1
                self.scholar.record.add("deeper", layer=title, name=look.name, details=[[d.name, d.chance] for d in look.details[before[0]:]], rows=dict(list(look.deeper.items())[before[1]:]), ms=round((time.monotonic() - began) * 1000), of=look.record)
                if self.scholar._still(look):
                    self.scholar._tell("deeper", look)
        look.settled = True
        if self.scholar._still(look):
            self.scholar._tell("deeper", look)

    # -- the very spot the pointer is on
    def _linger(self, look: "Look", until: float) -> bool:
        while self.scholar._still(look) and time.monotonic() < until:
            self.pointed(look)
            self.scholar._nap(0.25)
        return self.scholar._still(look)

    def stay(self, look: "Look") -> None:
        """All is found: from now on she follows the pointer over the picture, for as long as it is there."""
        while self.scholar._still(look):
            self.pointed(look)
            self.scholar._nap(0.35)

    def pointed(self, look: "Look", fetch: bool = True) -> Optional[Detail]:
        """The reticle holds the whole, but the pointer rests on one place of it: the hat of the person in the picture.
        What is there is found, named and locked on to; the rest is done as for any detail."""
        if not fetch and not self.abilities.has("finder"):
            return None                                 # it comes with the dive
        x, y, since = self.scholar.point
        left, top, wide, tall = look.area
        if time.monotonic() - since < POINT_S or not (left <= x < left + wide and top <= y < top + tall) or any(abs(x - a) < 14 and abs(y - b) < 14 for a, b in look.spots):
            return None
        look.spots = [*look.spots, (x, y)][-30:]
        if any(d.rect[0] <= x < d.rect[0] + d.rect[2] and d.rect[1] <= y < d.rect[1] + d.rect[3] and d.rect[2] * d.rect[3] < 0.3 * wide * tall for d in look.details):
            return None                                 # known: the reticle finds it by itself
        look.doing = "Looking at this very spot"
        self.scholar._tell("state", look)
        began = time.monotonic()
        try:
            found = self._at(look, x, y)
        finally:
            look.doing = ""
        self.scholar.record.add("pointed", spot=[round(x), round(y)], name=found.name if found else "", chance=found.chance if found else 0, ms=round((time.monotonic() - began) * 1000), of=look.record)
        self.scholar._tell("deeper" if found else "state", look)
        return found

    def _at(self, look: "Look", x: float, y: float) -> Optional[Detail]:
        # With what is around it first: cut out by its colours, a head has lost half the helmet on it.
        left, top, wide, tall = look.target.extra.get("around") or look.target.rect
        for share in (1.0, 0.5, 0.25):                  # then closer, and closer still: small things are sharper by themselves
            w, h = max(120.0, wide * share), max(120.0, tall * share)
            a, b = max(left, min(x - w / 2, left + wide - w)), max(top, min(y - h / 2, top + tall - h))
            near = self.sharp(look, (a, b, min(w, wide), min(h, tall)))
            if near is None or min(near.picture.shape[:2]) < 40 or not self.scholar._still(look):
                return None
            px, py = (x - near.left) / near.scale, (y - near.top) / near.scale
            here = [s for s in (self.nets.things(near.picture, 0.3) if self.abilities.want("finder", "to find the details", wait=True) else []) if s.name not in ("Person", "None", "") and s.box[0] <= px < s.box[0] + s.box[2] and s.box[1] <= py < s.box[1] + s.box[3]]
            for seen in sorted(here, key=lambda s: s.box[2] * s.box[3]):
                detail = self._name_it(look, near, seen)
                if detail and self._worth_saying(look, detail):
                    return self._point_out(look, near, detail)
        # Nothing with an outline: something is written there, or what do pieces around the spot look like?
        if self.abilities.has("reader"):
            for one in self.nets.writing(near.picture, 0.8, 1280):
                a, b, w, h = one.box
                if len(one.text) > 1 and a - 6 <= px < a + w + 6 and b - 6 <= py < b + h + 6:
                    return self._point_out(look, near, Detail(f"“{one.text}”", "words", round(100 * min(0.99, one.score)), one.box, rows={"Read": one.text}))
        # The Moon has no parts that a cut-out names, and a shape of one colour none at all: a piece of a red gate is no flag.
        if look.sort == "sky" or look.target.kind == "shape":
            return None
        best, names = None, []
        height, width = near.picture.shape[:2]
        for size in (0.35, 0.6, 0.95):
            side = size * min(height, width)
            a, b = round(max(0, min(px - side / 2, width - side))), round(max(0, min(py - side / 2, height - side)))
            sight = self.scholar.eyes.see(near.picture[b:b + round(side), a:a + round(side)])
            name = sight.best.name.lower() if sight.best else ""
            names.append({g.name.lower() for g in sight.guesses[:3]})
            if name and name not in PLAIN | PEOPLE and sight.best.sort not in ("scene", "screen") and name != re.split(r" or |, ", look.name)[0].lower() and sight.chance >= (75 if sight.best.sort in ("thing", "vehicle", "car") else 60) and (best is None or sight.chance > best.chance):
                best = Detail(sight.best.name, sight.best.sort, sight.chance, (a, b, round(side), round(side)), links=shop_links(sight.best.name) if sight.best.sort == "thing" else [])
        if best and not self._worth_saying(look, best):
            return None
        # A piece without an outline looks like many things. Only what several cut-outs agree on is said, and only what is no part of the whole's own look.
        if best:
            a, b, side, _ = best.box
            more = side // 2
            if self._only_a_piece(look, best.name, self.scholar.eyes.see(near.picture[max(0, b - more):b + side + more, max(0, a - more):a + side + more])):
                return None
        return self._point_out(look, near, best) if best and self._worth_saying(look, best) and sum(best.name.lower() in some for some in names) > 1 else None

    def _worth_saying(self, look: "Look", detail: Detail) -> bool:
        """The finder's faint guesses are worse than nothing, and a piece of a lion is neither a pig nor a fur coat."""
        if look.sort in CREATURES and (detail.sort in CREATURES or re.search(r"\b(fur|coat|wig|rug|animal|pig|cow|horse|dog|cat|sheep|bear|lion|tiger|bird)\b", detail.name, re.IGNORECASE)):
            return False
        if detail.sort == "sky" and look.sort not in ("sky", "scene", "place"):
            return False                                # the red back of a ladybird is not Mars
        return detail.chance >= (60 if look.sort in CREATURES else 51)

    def _point_out(self, look: "Look", near: View, detail: Detail) -> Detail:
        detail.how = "pointed"
        if detail.sort in ("thing", "vehicle", "car"):
            self._cut_out(near, detail)
            self._maker(look, detail, quietly=True)
        self._add(look, near, detail)
        return detail

    def _cut_out(self, view: View, detail: Detail) -> None:
        x, y, w, h = detail.box
        room = round(0.08 * max(w, h))
        detail.crop = view.picture[max(0, y - room):y + h + room, max(0, x - room):x + w + room].copy()
        room = round(0.25 * max(w, h))                  # lettering at the very edge of a cut-out is not read
        a, b = max(0, x - room), max(0, y - room)
        detail.near = view.picture[b:y + h + room, a:x + w + room].copy(), (a, b)

    def _add(self, look: "Look", view: View, detail: Detail) -> bool:
        """One more. Nothing twice, and not the whole of what is looked at."""
        x, y, w, h = detail.box
        tall, wide = view.picture.shape[:2]
        if len(look.details) >= MOST + (30 if detail.how in ("atlas", "pointed") else MOST_FIGURES if detail.how == "lettering" else 0) or detail.how in ("finder", "seeker") and (w * h > 0.55 * wide * tall or min(w, h) < 14):
            return False
        for other in look.details:
            if detail.how != "atlas" and _shared(other.box, detail.box) > (0.08 if other.name.lower() == detail.name.lower() else 0.75):
                return False
        if detail.how in ("finder", "seeker") and sum(other.name.lower() == detail.name.lower() for other in look.details) >= 2:
            return False
        detail.rect = view.on_screen(detail.box)
        self._cut_out(view, detail)
        look.details.append(detail)
        self.scholar._tell("detail", (look, detail))
        return True

    # -- each thing in it
    def _details(self, look: "Look", view: View) -> None:
        world = "moon" if re.search(r"\bmoon\b|lunar eclipse", look.name, re.I) else "mars" if re.fullmatch(r"(planet )?mars", look.name.strip(), re.I) else ""
        if getattr(look, "drawn", False):
            world = ""                          # a drawn Moon has no craters to find
        if world:
            if self._named_places(look, view, world):
                return
        if look.sort == "sky" or not self.abilities.want("finder", "to find the details", wait=True):
            return
        people, wares = 0, []
        for seen in self.nets.things(view.picture):
            if not self.scholar._still(look):
                return
            if seen.name in ("Person", "None", ""):
                people += seen.name == "Person"
                continue
            named = self._name_it(look, view, seen)
            if named and look.sort in CREATURES and not self._worth_saying(look, named):
                continue
            if named and self._add(look, view, named) and named.sort in ("thing", "vehicle", "car"):
                wares.append(named)
        if people:
            look.deeper["People"] = f"{people}" if people > 1 else "one"
        for detail in wares[:4]:
            self._maker(look, detail)

    def _name_it(self, look: "Look", view: View, seen: Seen) -> Optional[Detail]:
        """The finder knows where it is, the recogniser what it is: a finder's bear may be a lion."""
        x, y, w, h = seen.box
        if min(w, h) < 14 or w * h > 0.55 * view.picture.shape[0] * view.picture.shape[1]:
            return None
        side = round(0.06 * max(w, h))
        sight = self.scholar.eyes.see(view.picture[max(0, y - side):y + h + side, max(0, x - side):x + w + side])
        rough = seen.name.split("/")[0].strip().lower().removeprefix("other ")
        best, good = sight.best, False
        if best and best.name.lower() not in PLAIN | PEOPLE:
            same = any(word in best.name.lower() for word in re.findall(r"[a-z]{4,}", rough))
            good = sight.chance >= (55 if same else 80) and (same or best.sort not in ("scene", "screen"))
        if good and not same:                           # a piece of a gate is no flag: with a little around it, it must still look like one
            wide = self.scholar.eyes.see(view.picture[max(0, y - h // 2):y + h + h // 2, max(0, x - w // 2):x + w + w // 2])
            good = not self._only_a_piece(look, best.name, wide)
        name, sort, chance = (best.name, best.sort, sight.chance) if good else (rough, "thing", round(100 * min(0.95, seen.score)))
        first = re.split(r" or |, ", look.name)[0].lower()
        if name.lower() == first and w * h > 0.2 * view.picture.shape[0] * view.picture.shape[1]:
            return None                                 # the thing itself once more
        return Detail(name, sort, chance, seen.box, links=shop_links(name) if sort == "thing" else [])

    def main_thing(self, picture: np.ndarray) -> Optional[tuple[str, str, float, Sight]]:
        """A photo as a whole can look like nothing she has a name for: a car, but also a crossing, trees and a shop.
        Then the largest thing in it is what it shows. Its name, sort, the finder's score, and what it looks like."""
        if not self.abilities.has("finder"):
            return None
        height, width = picture.shape[:2]
        found = [s for s in self.nets.things(picture, 0.5) if s.name not in ("Person", "None", "") and s.box[2] * s.box[3] > 0.07 * width * height]
        if not found:
            return None
        middle = lambda s: 1 - 0.5 * abs((s.box[0] + s.box[2] / 2) / width - 0.5) - 0.5 * abs((s.box[1] + s.box[3] / 2) / height - 0.5)
        main = max(found, key=lambda s: s.score * middle(s) * (s.box[2] * s.box[3]) ** 0.5)
        rough = main.name.split("/")[0].strip().lower().removeprefix("other ")
        seen = fitting(self.scholar.eyes.judge(self.scholar.eyes.numbers(crop(picture, main.box)), 24), rough)
        if seen.best and seen.sure != "no" and seen.chance >= 40:
            return seen.best.name if seen.sure == "sure" else seen.words(), seen.best.sort, main.score, seen
        return rough, "car" if rough == "car" else "animal" if rough in _ALIVE else "vehicle" if rough in _FITS else "thing", main.score, seen

    @staticmethod
    def _only_a_piece(look: "Look", name: str, wide: Any) -> bool:
        """Seen a little wider, it is the whole once more, and nothing of what the piece alone looked like."""
        seen = [g.name.lower() for g in wide.guesses[:6]]
        return name.lower() not in seen and any(re.split(r" or |, ", look.name)[0].lower() in g for g in seen[:3])

    def _maker(self, look: "Look", detail: Detail, quietly: bool = False) -> None:
        """Whose make it is, where that stands on it: then a shop finds the very one."""
        from .scholar import MAKER_NAMES, MAKERS
        if not self.abilities.want("reader", "to read lettering", wait=True) or detail.near is None:
            return
        import cv2
        near, (left, top) = detail.near
        x, y, w, h = detail.box
        larger = (2,) if max(near.shape[:2]) < 420 else ()
        for times in (1, *larger):
            found = [Written(o.text, o.score, (o.middle[0] / times + left, o.middle[1] / times + top), (o.size[0] / times, o.size[1] / times), o.tilt)
                     for o in self.nets.writing(near if times == 1 else cv2.resize(near, None, fx=times, fy=times, interpolation=cv2.INTER_CUBIC), 0.5, 1280)]
            brand = MAKERS.search(" ".join(o.text for o in found if x - 0.12 * w <= o.middle[0] <= x + 1.12 * w and y - 0.12 * h <= o.middle[1] <= y + 1.12 * h))
            if brand:
                name = next(m for m in MAKER_NAMES if m.lower() == brand[1].lower())
                detail.name = f"{name} {detail.name[0].lower()}{detail.name[1:]}"
                detail.rows["Made by"], detail.links = f"{name}, read off it", shop_links(detail.name)
                if not quietly:
                    self.scholar._tell("detail", (look, detail))
                return

    def _named_places(self, look: "Look", view: View, world: str) -> bool:
        fit = self.atlas.fit(view.picture, world)
        self.scholar.record.add("laid_against_the_map", world=world, fits=round(fit.score, 2) if fit else 0, of=look.record)
        if fit is None:
            return False
        places = self.atlas.places(fit)
        for one in places:
            self._add(look, view, place(one, fit))
        named = [p.name for p in places[:6]]
        look.deeper["Named places in sight"] = ", ".join(named)
        look.deeper["Laid against the map"] = f"{round(fit.score * 100)} % alike"
        return bool(places)

    # -- what is written on it
    def _lettering(self, look: "Look", view: View) -> None:
        if look.sort == "sky":
            return
        if look.sort in CREATURES | {"plant", "food"}:
            if not self.abilities.has("reader"):        # there is seldom anything written there: not worth fetching a reader for
                return
        elif not self.abilities.want("reader", "to read lettering", wait=True):
            return
        found = [one for one in self.nets.writing(view.picture, 0.35) if not own_label(one.text)]      # her own label beside something that moved is no lettering
        found = self._credited(look, found, view.picture.shape[:2])
        others, everything = [], " ".join(one.text for one in found)
        outside = look.sort in ("place", "scene") or bool(STREETS.search(look.name)) or any(STREETS.search(d.name) for d in look.details)
        self._brands(look, found)
        kinds = {id(one): self._number(look, one) for one in found}
        hazy = lambda one: one.score < 0.93 or one.size[1] < 16 or haze(_cut(view.picture, one.middle, one.size, one.tilt)) > 0.75
        # From nearer by most of what is hazy in the whole can simply be read.
        found = [self._nearer(look, view, one, kinds[id(one)]) if kinds[id(one)] and hazy(one) else one for one in found]
        boards: list[tuple[Written, signs.Sign]] = []
        for one in sorted(found, key=lambda o: (hazy(o) and o.tilt != NEARER, -o.score)):       # what is clear first: the rest may be the same
            if not self.scholar._still(look):
                return
            sign = self._number(look, one)
            if sign:
                known = next((d for d in look.details if d.how == "lettering" and d.name.startswith(sign) and d.chance >= 85), None)
                if known and sign == "Race number" and look.deeper.get("People", "one") == "one" and hazy(one):
                    continue                            # the same number once more, on the arm or the bicycle
                if hazy(one) and one.tilt != NEARER:
                    self.clear_up(look, view, one, sign)
                elif any(d.name == f"{sign} {one.text}" for d in look.details):
                    continue                            # it stands there twice
                elif self._add(look, view, Detail(f"{sign} {one.text}", "number", round(100 * min(0.99, one.score)), one.box, rows={"Read": one.text, **self._told_by(look, sign, one.text, everything)}, how="lettering")):
                    look.deeper[sign] = one.text
                    if sign == signs.PLATE and (said := signs.plate_said(one.text, everything)):
                        self.scholar._tell("speak", (look, said))
                    self._follow(look, sign, one.text)
            elif one.score > 0.8 and len(one.text) > 1:
                board = any(re.search(r"\bsign\b", d.name, re.I) and _holds(d.box, one.middle) for d in look.details)
                if (outside or board) and (read := signs.read(one.text, on_road_sign=board)):
                    boards.append((one, read))
                if len(one.text) > 2:
                    others.append(one.text)
        # The rows of one sign belong together: "Exit 5", "Holladay" and "1 mile" are one message.
        on_sign = lambda one: any(re.search(r"\bsign\b", d.name, re.I) and _holds(d.box, one.middle) for d in look.details)
        if outside or any(re.search(r"\bsign\b", d.name, re.I) for d in look.details) or re.search(r"\bsign\b", look.name, re.I):
            for rows in signs.whole([one for one in found if signs.sound(one) and not kinds.get(id(one))]):
                pieces = [one for row in rows for one in row]
                if len(pieces) > 1 and (read := signs.read_whole(rows, on_road_sign=any(map(on_sign, pieces)))):
                    boards = [b for b in boards if b[0] not in pieces]
                    x, y = min(o.box[0] for o in pieces), min(o.box[1] for o in pieces)
                    w, h = max(o.box[0] + o.box[2] for o in pieces) - x, max(o.box[1] + o.box[3] for o in pieces) - y
                    boards.append((Written(read.text, min(o.score for o in pieces), (x + w / 2, y + h / 2), (w, h), 0.0), read))
        self._boards(look, view, boards)
        told = 0
        for one in sorted(found, key=lambda o: -o.size[1]):         # every other figure, the largest first
            if told < MOST_FIGURES and one.score >= 0.85 and not kinds.get(id(one)) and not any(one.text.strip() in d.name for d in look.details) and (figure := signs.figure(one.text)):
                told += self._add(look, view, Detail(figure.text, "number", 0, one.box, rows={"What": figure.kind}, how="lettering"))
        if others:
            look.deeper["Written on it"] = ", ".join(dict.fromkeys(others))[:150]

    @staticmethod
    def _credited(look: "Look", found: list[Written], shape: tuple) -> list[Written]:
        """Who took a photo is printed over its edge, and is no sign in the street. What stands right beside it belongs to it."""
        edge = lambda one: not 0.1 * shape[0] < one.middle[1] < 0.9 * shape[0]
        marks = [one for one in found if edge(one) and CREDIT.search(one.text)]
        if not marks:
            return found
        near = lambda one: any(abs(one.middle[1] - m.middle[1]) < 2.2 * max(one.size[1], m.size[1]) and abs(one.middle[0] - m.middle[0]) < (one.size[0] + m.size[0]) / 2 + m.size[1] for m in marks)
        credit = [one for one in found if one in marks or edge(one) and near(one)]
        look.deeper["Printed on the photo"] = " ".join(one.text for one in sorted(credit, key=lambda o: (round(o.middle[1] / max(8, o.size[1])), o.middle[0])))[:80]
        return [one for one in found if one not in credit]

    @staticmethod
    def _told_by(look: "Look", sign: str, text: str, around: str = "") -> dict[str, str]:
        """What a number says by itself: a plate tells the country, and at times the year."""
        rows = signs.plate(text, around).rows if sign == signs.PLATE else {}
        look.deeper.update({k: v for k, v in rows.items() if k != "Whose it is"})
        return rows

    def _boards(self, look: "Look", view: View, boards: list) -> None:
        """Road signs, street names and signs on buildings: the largest ones, and one name is looked up."""
        looked_up = False
        for one, read in sorted(boards, key=lambda b: (b[1].kind == signs.BUILDING, -b[0].size[0] * b[0].size[1]))[:5]:
            if not self.scholar._still(look):
                return
            detail = Detail(f"{read.kind} “{read.text}”"[:80], "sign", round(100 * min(0.99, one.score)), one.box, rows=dict(read.rows), links=list(read.links), how="lettering")
            if not self._add(look, view, detail):
                continue
            look.deeper.setdefault(read.kind, f"{read.text}: {read.rows['Means'].lower()}" if "Means" in read.rows else read.text)
            if read.look_up and not looked_up and one.size[1] > 18 and self.scholar.online:
                looked_up = True
                about = self.scholar.lookup.about(read.look_up.title() if read.look_up.isupper() else read.look_up, "place", news=False)
                words = lambda text: set(re.findall(r"\w{3,}", text.lower()))
                if about.text and words(read.look_up) <= words(about.title):
                    detail.rows |= {"In short": about.line, **dict(list(about.facts.items())[:3])}
                    detail.links = [*about.links[:2], *detail.links]
                    if about.spots and look.found is not None and not look.found.spots:
                        look.found.spots = about.spots
                    self.scholar._tell("detail", (look, detail))
        if said := signs.said([read for _, read in sorted(boards, key=lambda b: b[0].middle[1])]):
            self.scholar._tell("speak", (look, said))

    def _nearer(self, look: "Look", view: View, one: Written, sign: str) -> Written:
        """The same piece of lettering, read from a cut-out around it, as it is and larger."""
        import cv2
        if sign != "Race number" and haze(_cut(view.picture, one.middle, one.size, one.tilt)) > 0.9:
            return one                                  # so hazy that one good reading proves little: every way is tried
        reach = round(max(60, 1.6 * max(one.size)))
        a, b = max(0, round(one.middle[0]) - reach), max(0, round(one.middle[1]) - reach)
        around = view.picture[b:b + 2 * reach, a:a + 2 * reach]
        reads: list[Written] = []
        for times in (1, 2):
            for o in self.nets.writing(around if times == 1 else cv2.resize(around, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 0.6, 1280):
                spot = o.middle[0] / times + a, o.middle[1] / times + b
                if abs(spot[0] - one.middle[0]) < 0.6 * max(one.size) and abs(spot[1] - one.middle[1]) < 0.6 * max(one.size) and self._number(look, o) == sign:
                    reads.append(Written(o.text, o.score, spot, (o.size[0] / times, o.size[1] / times), NEARER))
        best = max(reads, key=lambda r: r.score, default=None)
        agree = best is not None and sum(r.text == best.text for r in reads) > 1
        return best if best is not None and (best.score >= 0.95 or agree and best.score >= 0.85) else one

    def _brands(self, look: "Look", found: list[Written]) -> None:
        """A maker's name belongs to the smallest thing it stands on."""
        from .scholar import MAKER_NAMES, MAKERS
        for one in found:
            brand = MAKERS.search(one.text)
            on = [d for d in look.details if d.sort in ("thing", "vehicle") and "Made by" not in d.rows and d.box[0] <= one.middle[0] <= d.box[0] + d.box[2] and d.box[1] <= one.middle[1] <= d.box[1] + d.box[3]]
            if brand and on:
                detail, name = min(on, key=lambda d: d.box[2] * d.box[3]), next(m for m in MAKER_NAMES if m.lower() == brand[1].lower())
                detail.name = f"{name} {detail.name[0].lower()}{detail.name[1:]}"
                detail.rows["Made by"], detail.links = f"{name}, read off it", shop_links(detail.name)
                self.scholar._tell("detail", (look, detail))

    @staticmethod
    def _number(look: "Look", one: Written) -> str:
        """What kind of number this is, if one."""
        text = re.sub(r"[^A-Z0-9-]", "", one.text.upper())
        flies = bool(FLIES.search(look.name)) or look.about == "aircraft"
        if flies and TAIL.fullmatch(text) and re.search(r"\d|-", text):
            return "Tail number"
        if not flies and (look.sort == "car" or re.search(r"truck|van|bus|motorcycle|car\b", look.name, re.I)) and 4 <= len(text) <= 9 and re.search(r"\d", text) and re.search(r"[A-Z]", text) and one.size[0] / max(1, one.size[1]) > 1.6:
            return "Number plate"
        if re.search(r"cyclist|runner|race|bicycle", look.name, re.I) and re.fullmatch(r"\d{1,4}", text) and "%" not in one.text:
            return "Race number"
        return ""

    def clear_up(self, look: "Look", view: View, one: Written, sign: str = "Number") -> Cleared:
        """A hazy number: its own window, every way tried in front of the person, and the vote."""
        self.abilities.want("sharpener", "to clear it up", wait=True)
        cut = lambda v: _cut(v.picture, one.middle, one.size, one.tilt)
        strip, more = cut(view), []
        for _ in range(5):                              # a video gives more of it to go by
            time.sleep(0.06)
            again = self._view(look.area, 1600)
            if again is None or again.picture.shape != view.picture.shape or not (look.moving or self._moved(view.picture, again.picture)):
                break                                   # in a still picture all that changes is what she draws over it
            frame = cut(again)
            if frame.shape == strip.shape and 0.6 < float(np.abs(frame.astype(np.int16) - strip).mean()) < 22:
                more.append(frame)
        detail = Detail(f"{sign} …", "number", 0, one.box, rows={"Status": "CLEARING IT UP"}, how="lettering", cleared=Cleared(before=strip))
        self._add(look, view, detail)

        def told(way: str, picture: np.ndarray, text: str) -> None:
            detail.cleared.ways.append((way, text))
            detail.cleared.picture = picture
            self.scholar._tell("clearing", (look, detail))
        detail.cleared = done = clear(self.nets, strip, self.abilities.has("sharpener"), told, more)
        if sign == "Tail number" and look.about == "aircraft" and plain(done.text) == plain(look.name):
            done.chance = 1 - 0.5 * (1 - done.chance)       # another reader, off another copy of it, read the same before
        detail.chance = round(100 * min(0.99, done.chance))
        detail.name = f"{sign} {done.text}" if done.sure != "no" else f"{sign}, not to be read"
        detail.rows = {"Read": done.text or "nothing", "How sure": f"{doubt(detail.chance)}, {done.agree}".strip(", ")} if done.sure != "no" else {"Read": f"perhaps {done.text}" if done.text else "nothing", "How sure": "The ways of clearing it do not agree"}
        detail.vain = done.sure == "no"
        if done.sure == "sure":
            detail.rows |= self._told_by(look, sign, done.text)
        detail.chance = 0 if detail.vain else detail.chance
        if not detail.vain or sign not in look.deeper:
            look.deeper[sign] = f"{done.text} ({doubt(detail.chance)})".removesuffix(" ()") if not detail.vain else "too hazy to be read"
        self.scholar.record.add("cleared", number=done.text, chance=round(done.chance, 2), ways=done.ways, frames=len(more) + 1, picture=_jpeg(strip), of=look.record)
        self.scholar._tell("clearing", (look, detail))
        if done.sure == "sure":
            self._follow(look, sign, done.text)
        return done

    def _follow(self, look: "Look", sign: str, text: str) -> None:
        """What a number leads to. A number plate tells where the car is registered, and leads no further: whose it is, is private."""
        number = re.sub(r"[^A-Z0-9-]", "", text.upper())
        if sign != "Tail number" or look.about == "aircraft" or not self.scholar.online:
            return
        found = self.scholar.lookup.aircraft(number)
        if not found.empty:
            look.links = [*found.links, *look.links]
            if look.found is not None:
                look.found.spots = found.spots or look.found.spots
            look.deeper.update(more := {k: v for k, v in found.facts.items() if k in ("Type", "Owner", "Now", "Flight", "From", "To", "Stationed at", "Last seen")})
            look.origins.update({k: (str(found.origins[k][0]), float(found.origins[k][1])) for k in more if k in found.origins})

    # -- what is around it
    def _surroundings(self, look: "Look", view: View) -> None:
        if look.sort in ("sky", "screen", "own") or look.sight is None or look.sight.numbers is None:
            return
        asked = ["setting", "light", "plants"] + (["doing"] if look.sort in CREATURES else ["wheels", "condition"] if look.sort == "car" else [])
        numbers = self.scholar.eyes.numbers(view.picture)
        got = self.scholar.eyes.notice(numbers, *asked, least=1.5)
        if got.get("setting", "") in OUTSIDE:
            got.update(self.scholar.eyes.notice(numbers, "weather", least=1.7))
            if got.get("weather") == "indoors":
                del got["weather"]
        if blurred(view.picture):               # a haze looks like dusk, and like a drawing
            got = {k: v for k, v in got.items() if k == "setting"}
        else:
            got.update({k: v for k, v in self.scholar.eyes.notice(numbers, "made", least=4.0).items() if v != "photograph"})
        for aspect, said in got.items():
            look.deeper[ASPECTS[aspect]] = f"{said}, by the look of it" if aspect in ("setting", "weather") else said
        self._weather_then(look)
        if got.get("setting", "") in LANDS and self.lands is not None and "Place" not in look.deeper and look.sort not in CREATURES and may_go_closer(look.name):
            land, chance = self.lands(view.picture)
            if land and chance >= 50:
                look.deeper["Place"] = f"{with_doubt(land, chance, ', ')}, by the look of it"

    def _weather_then(self, look: "Look") -> None:
        """The real weather of that day, where a caption or the page tells the place and the date."""
        from .places import find
        text = " ".join(filter(None, (look.target.label, look.target.text, look.page.about if look.page else "", look.page.at if look.page else "")))[:1500]
        day, places = day_in(text), find(text) if text else []
        if day and places and self.scholar.online and (said := self.scholar.lookup.weather_on(places[0].lat, places[0].lon, day)):
            look.deeper[f"Weather in {places[0].name}"[:40]] = f"{said}, on {day:%d %B %Y}"

    # -- by name
    def _seek(self, look: "Look", view: View) -> None:
        names = next((names for fits, names in WANTED if fits(look)), ())
        if not names or not self.abilities.want("seeker", "to look for things by name"):
            return                                      # it is large: it comes in the background, for the next time
        there = " ".join(d.name.lower() for d in look.details)
        for seen in self.nets.seek(view.picture, [n for n in names if n not in there]):
            self._add(look, view, Detail(SAID.get(seen.name, seen.name), "thing", round(100 * min(0.95, 0.35 + seen.score)), seen.box, how="seeker", links=shop_links(f"{look.name} {seen.name}") if look.sort == "car" else []))
        kinds = [d.name for d in look.details if d.how == "seeker"]
        if kinds:
            look.deeper["Also there"] = ", ".join(dict.fromkeys(kinds))[:150]

    def find_named(self, look: "Look", name: str) -> list[Detail]:
        """Asked in words: "find the tyres"."""
        view = self.sharp(look)
        if view is None or not self.abilities.want("seeker", "to look for things by name", wait=True):
            return []
        found = []
        for seen in self.nets.seek(view.picture, [name], 0.2, 4):
            detail = Detail(name, "thing", round(100 * min(0.95, 0.35 + seen.score)), seen.box, how="seeker")
            if self._add(look, view, detail):
                found.append(detail)
        return found

    # -- what matters for its kind
    def _research(self, look: "Look", view: View) -> None:
        if look.sort == "car" and look.found:
            self._car(look)

    def _car(self, look: "Look") -> None:
        name = re.split(r" or |, ", look.name)[0]
        years = years_made(f"{look.found.line}. {look.found.text}")
        if years:
            look.deeper["Built"] = f"{years[0]} to {years[1]}" if years[1] != years[0] else str(years[0])
            look.origins["Built"] = (look.found.sources[0] if look.found.sources else "the web", look.found.at)
        make, _, model = name.partition(" ")
        if make in ("Aston", "Alfa", "Land"):
            make, model = f"{make} {model.split()[0]}", " ".join(model.split()[1:])
        if model and years and self.scholar.online:
            look.deeper.update(self.scholar.lookup.car_safety(make, model, years[1]))
        if model:
            old = bool(years and years[1] < 1995)
            ask = quote_plus(name)
            look.links = [("For sale", f"https://www.ebay.com/sch/i.html?_nkw={ask}&_sacat=6001"), ("What it costs", f"https://www.classic.com/search/?q={ask}" if old else f"https://www.google.com/search?q={ask}+price+value"),
                          ("Safety and recalls", f"https://www.nhtsa.gov/vehicle/{years[1] if years else date.today().year}/{quote(make.upper())}/{quote(model.upper())}"), ("Tyres for it", f"https://www.google.com/search?q={ask}+tyre+size"), *look.links]

    # -- a second opinion
    def _confirm(self, look: "Look", view: View) -> None:
        """Holds it against other pictures of the same, and of what it might be instead."""
        if not self.scholar.online or look.sight is None or look.sight.numbers is None or look.about != "picture" or look.sort in ("own", "screen", "scene"):
            return
        first = re.split(r" or |, ", look.name)[0]
        other = next((g.name for g in look.sight.guesses[1:4] if g.name.lower() not in KINDS_ONLY and g.name.lower() not in first.lower() and first.lower() not in g.name.lower()), "")
        alike: dict[str, float] = {}
        for name in filter(None, (first, other)):
            near = []
            for picture in self.scholar.lookup.pictures(name, look.sort, 4):
                if not self.scholar._still(look):
                    return
                near.append(float(self.scholar.eyes.numbers(picture) @ look.sight.numbers))
            if len(near) >= 2:
                alike[name] = float(np.mean(sorted(near)[-3:]))
        if first not in alike:
            return
        look.deeper["Other pictures of it"] = f"{'very much' if alike[first] > 0.85 else 'much' if alike[first] > 0.74 else 'somewhat' if alike[first] > 0.62 else 'not much'} like this one"
        if other in alike:
            lead = alike[first] - alike[other]
            look.deeper["Against"] = f"{other}: {'less alike, so it stays' if lead > 0.015 else 'as much alike, so it may be that' if lead > -0.03 else 'more alike: it may well be that'}"
            if lead < -0.03 and look.sure == "sure":
                look.sure = "likely"
        self.scholar.record.add("compared", name=first, alike={k: round(v, 3) for k, v in alike.items()}, of=look.record)

    # -- to read and to watch
    def _more(self, look: "Look", view: View) -> None:
        name = quote_plus(re.split(r" or |, ", look.name)[0])
        have = {label for label, _ in look.links}
        look.links += [link for link in (("Videos", f"https://www.youtube.com/results?search_query={name}"), ("More pictures", f"https://commons.wikimedia.org/w/index.php?search={name}&ns6=1")) if link[0] not in have and not (link[0] == "More pictures" and "Pictures" in have)]


def place(one: Feature, fit: Any = None) -> Detail:
    left, top, right, bottom = one.x - one.r, one.y - one.r, one.x + one.r, one.y + one.r
    if fit is not None:                                 # a sea at the edge does not go on in the sky
        (x, y), r = fit.middle, fit.radius
        left, top, right, bottom = max(left, x - r), max(top, y - r), min(right, x + r), min(bottom, y + r)
    famous = quote(one.name.replace(" ", "_"))
    page = f"https://en.wikipedia.org/wiki/{famous}{'_(crater)' if one.sort == 'crater' else ''}"
    return Detail(one.name, "place in space", 0, (round(left), round(top), round(right - left), round(bottom - top)), rows=dict(one.rows), links=[("Its page", page), ("In the gazetteer", one.link), ("Videos", f"https://www.youtube.com/results?search_query={quote_plus(one.name)}+{one.sort.replace(' ', '+')}")], how="atlas")


def _jpeg(picture: np.ndarray) -> bytes:
    import cv2
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


_MONTHS = "january february march april may june july august september october november december".split()


def day_in(text: str) -> Optional[date]:
    """The first full date in a text."""
    found = re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text)
    try:
        if found:
            return date(int(found[1]), int(found[2]), int(found[3]))
        names = "|".join(f"{m}|{m[:3]}" for m in _MONTHS)
        found = re.search(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)? ({names})\.?|({names})\.? (\d{{1,2}})(?:st|nd|rd|th)?),? (\d{{4}})\b", text, re.IGNORECASE)
        if found:
            month = next(n for n, m in enumerate(_MONTHS, 1) if m.startswith((found[2] or found[3]).lower()[:3]))
            return date(int(found[5]), month, int(found[1] or found[4]))
    except ValueError:
        pass
    return None


def years_made(text: str) -> Optional[tuple[int, int]]:
    """From when to when a car was built, as an encyclopedia puts it."""
    this = date.today().year
    found = re.search(r"\b(?:produced|manufactured|built|made|marketed|sold|production)\b[^.]{0,120}?\b((?:19|20)\d\d)\b(?:\s*(?:to|until|till|through|and|–|—|-)\s*(?:\w+ )?((?:19|20)\d\d|present|today))?", text, re.IGNORECASE)
    if not found:
        return None
    first = int(found[1])
    last = this if found[2] in ("present", "today") else int(found[2]) if found[2] else (this if re.search(r"\bsince (?:\w+ )?" + found[1], text) else first)
    return (first, max(first, min(this, last)))
