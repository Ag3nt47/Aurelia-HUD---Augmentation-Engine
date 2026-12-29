"""Works out where a picture was taken, one step after the other: which half of the world, which country and state, which
road, which spot, and which way the camera looked.

Three kinds of evidence are laid on one map of 100,000 spots. The hunch (``hunch``) says what each spot looks like. The
clues (``cluebook``) say where a tree, a roof or a road sign belongs. What is written in the picture says the most: a
language, a road's number, a town and how far it is, a telephone number, an address on the web. Each step carries its
reasons and how sure it is, and the chain ends where the evidence does.

The last steps ask OpenStreetMap where the names in the picture come together, and lay photos that others took there
beside this one. Where the picture is of a person, or of somebody's home, she stops at the country or the state.
"""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass, field
from importlib import resources
from typing import Any, Callable, Iterable, Optional, Sequence

import numpy as np

from .cluebook import CLUES, LEFT, Clue
from .hunch import World, km, unit
from .places import Place, _named, country_name, find
from .scenes import SCRIPTS, WORDS
from .signs import _FAR, _ROUTE, _the, _towns, plate

HALF, COUNTRY, STATE, AREA, ROAD, SPOT, FACING = "Half of the world", "Country", "State", "Area", "Road", "Spot", "Facing"
ENOUGH = 35                     # percent: below that a step is not taken, and the chain ends
WIDER = 2.5                     # the hunch draws its circle too small: so much wider, six in ten pictures were taken inside it
_WINDS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")

#: What an address on the web or a mail's ends in. .co, .io, .ai, .tv and .me are used everywhere.
_ENDS = {"uk": "GB"} | {c.lower(): c for c in """DE FR ES IT PT NL BE LU CH AT DK SE NO FI IS IE PL CZ SK HU RO BG GR HR SI RS BA MK AL EE LV LT RU UA BY MD TR CY MT IL JO LB EG MA DZ TN ZA NA BW ZW
    KE TZ UG RW NG GH SN IN PK BD LK NP TH VN KH LA MY SG ID PH JP KR CN TW HK MN KZ AU NZ BR AR CL PE BO EC UY PY VE MX GT CR PA CU DO CA US AE SA QA OM KW IR""".split()}
_WEB = re.compile(r"\b(?:[a-z0-9-]{2,}\.)+(?:co\.|com\.|org\.|net\.|gov\.|ac\.)?([a-z]{2})\b(?![.\w])", re.IGNORECASE)
#: Country codes in front of a telephone number.
_CALLS = {"30": "GR", "31": "NL", "32": "BE", "33": "FR", "34": "ES", "36": "HU", "39": "IT", "40": "RO", "41": "CH", "43": "AT", "44": "GB", "45": "DK", "46": "SE", "47": "NO", "48": "PL", "49": "DE",
          "51": "PE", "52": "MX", "53": "CU", "54": "AR", "55": "BR", "56": "CL", "57": "CO", "58": "VE", "60": "MY", "61": "AU", "62": "ID", "63": "PH", "64": "NZ", "65": "SG", "66": "TH", "81": "JP",
          "82": "KR", "84": "VN", "86": "CN", "90": "TR", "91": "IN", "92": "PK", "94": "LK", "95": "MM", "98": "IR", "212": "MA", "213": "DZ", "216": "TN", "20": "EG", "27": "ZA", "254": "KE",
          "255": "TZ", "256": "UG", "234": "NG", "233": "GH", "264": "NA", "267": "BW", "351": "PT", "352": "LU", "353": "IE", "354": "IS", "355": "AL", "358": "FI", "359": "BG", "370": "LT",
          "371": "LV", "372": "EE", "380": "UA", "381": "RS", "382": "ME", "385": "HR", "386": "SI", "387": "BA", "389": "MK", "420": "CZ", "421": "SK", "502": "GT", "506": "CR", "591": "BO",
          "593": "EC", "598": "UY", "595": "PY", "852": "HK", "855": "KH", "856": "LA", "880": "BD", "886": "TW", "962": "JO", "966": "SA", "971": "AE", "972": "IL", "974": "QA", "977": "NP"}
_CALL = re.compile(r"(?:\+|\b00)\s?([1-9]\d{0,2})[\s().-]*\d[\d\s().-]{5,}")
_MONEY = ((r"£\s?\d", "GB", "pounds"), (r"€\s?\d|\d\s?€", "DE FR ES IT PT NL BE LU AT FI IE GR EE LV LT SK SI HR CY MT ME XK", "euros"), (r"R\$\s?\d", "BR", "reais"), (r"₹\s?\d", "IN", "rupees"),
          (r"\d\s?zł", "PL", "zloty"), (r"\d\s?Kč", "CZ", "koruna"), (r"₺\s?\d|\d\s?(?:₺|TL)\b", "TR", "lira"), (r"฿\s?\d|\d\s?(?:฿|บาท)", "TH", "baht"), (r"₫|\d\s?VND\b", "VN", "dong"),
          (r"\d\s?(?:₽|руб)", "RU", "roubles"), (r"\d\s?(?:₴|грн)", "UA", "hryvnia"), (r"₩\s?\d|\d\s?원", "KR", "won"), (r"\bRp\.?\s?\d", "ID", "rupiah"), (r"\bRM\s?\d", "MY", "ringgit"),
          (r"\bS/\.?\s?\d", "PE", "soles"), (r"\d\s?Ft\b", "HU", "forint"), (r"\bCHF\s?\d|\d\s?CHF\b", "CH LI", "francs"), (r"\bKSh\s?\d", "KE", "shillings"))
#: Roads whose number is written like that in a few lands only.
_ROADS = ((r"I-\d+|Interstate \d+|US[- ]?\d+", "US", "an American highway"), (r"M\d+", "GB IE HU PK ZA AU RU", "a motorway with an M"), (r"[NR]\d{3,4}", "IE ZA FR NL BE", ""), (r"E\d{2,3}", "EUROPE", "a European road"),
          (r"BR-\d{3}", "BR", "a Brazilian highway"), (r"RN-?\d{1,3}", "AR FR MA SN MG", ""), (r"Ruta \d+", "AR CL UY PY PE MX", ""), (r"SH-?\d{1,3}", "NZ IN", "a state highway"), (r"NH-?\d{1,3}", "IN", "an Indian highway"))
_EUROPE = next(c.lands for c in CLUES if c.key == "redtriangle")


@dataclass(frozen=True)
class Step:
    """One link of the chain."""

    level: str
    name: str
    chance: int                                 # percent
    why: tuple[str, ...] = ()


@dataclass
class Deduction:
    steps: list[Step] = field(default_factory=list)
    clues: list[tuple[str, str]] = field(default_factory=list)          # what was seen, and what it says
    out: list[tuple[str, str]] = field(default_factory=list)            # a country that looked likely, and what rules it out
    countries: list[tuple[str, int]] = field(default_factory=list)      # names and percent, the likeliest first
    spot: Optional[Place] = None                                        # where on the map, as near as it could be told
    within: float = 0.0                                                 # km: half of the chances lie in this circle
    facing: Optional[float] = None                                      # degrees from north
    stopped: str = ""                                                   # why the chain ended where it did
    names: list[str] = field(default_factory=list)                      # what can be looked for on a map

    @property
    def last(self) -> Optional[Step]:
        return self.steps[-1] if self.steps else None

    def step(self, level: str) -> Optional[Step]:
        return next((s for s in self.steps if s.level == level), None)


@dataclass(frozen=True)
class Written:
    """Something the lettering says about the place."""

    label: str
    said: str
    lands: frozenset[str]
    weight: float
    near: Optional[Place] = None                # a town named, and how far from it at the most
    far: float = 0.0


def wind(degrees: float) -> str:
    return _WINDS[round(degrees / 45) % 8]


def _codes() -> dict[str, str]:
    from .places import _countries
    return {name: code for code, name in _countries().items()}


def written(words: Iterable[str]) -> list[Written]:
    """What stands on signs, shops and number plates, and which countries that points to."""
    lines = [" ".join(w.split()) for w in words if w.strip()]
    text, codes, out = "\n".join(lines), _codes(), []
    japanese = False
    for table, label, one, few in ((SCRIPTS, "The writing is", 7.0, 5.5), (WORDS, "The words are", 4.5, 3.5)):
        for pattern, lands, language in table:
            found = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if not found or language == "Chinese characters" and japanese:
                continue
            japanese |= language == "Japanese"
            here = frozenset(codes[name] for name in lands if name in codes)
            said = language if table is SCRIPTS else f"{language}: “{found[0].splitlines()[0].strip()}”"
            out.append(Written(label, said, here, one if len(here) == 1 else few))
    for code in dict.fromkeys(_ENDS[m[1].lower()] for m in _WEB.finditer(text) if m[1].lower() in _ENDS):
        out.append(Written("A web address ends in", f".{next(k for k, v in _ENDS.items() if v == code)}", frozenset({code}), 4.5))
    for m in _CALL.finditer(text):
        code = next((_CALLS[m[1][:n]] for n in (3, 2) if m[1][:n] in _CALLS), "")
        if code:
            out.append(Written("A telephone number starts with", f"+{next(k for k, v in _CALLS.items() if v == code)}", frozenset({code}), 5.0))
            break
    for pattern, lands, coin in _MONEY:
        if re.search(pattern, text):
            out.append(Written("A price is in", coin, frozenset(lands.split()), 4.0 if " " not in lands else 2.5))
    if re.search(r"\b\d{1,3}\s?(?:mph|miles?|mi)\b", text, re.IGNORECASE):
        out.append(Written("Distances are in", "miles", frozenset({"US", "GB", "LR", "PR"}), 3.0))
    for line in lines:
        if (road := _ROUTE.search(line) or re.search(r"\b(?:BR-\d{3}|RN-?\d{1,3}|Ruta \d+|[NS]H-?\d{1,3})\b", line)):
            for pattern, lands, says in _ROADS:
                if re.fullmatch(pattern, road[0]):
                    out.append(Written("A road is called", f"{road[0]}{f', {says}' if says else ''}", _EUROPE if lands == "EUROPE" else frozenset(lands.split()), 2.5 if " " in lands else 4.0))
                    break
        if (sign := plate(line)).rows.get("Registered in", "").endswith("pattern") and re.fullmatch(r"[A-Z0-9 .-]{6,10}", line.upper()):
            lands = frozenset(codes.get(n.strip(), "US") for n in sign.rows["Registered in"].split(", by")[0].split(" or "))
            out.append(Written("A number plate is from", sign.rows["Registered in"].split(", by")[0], lands, 2.5))
    # an address on a board: what is advertised is near, but the camera did not stand there
    for before, line in zip(["", *lines], lines):
        town = next(iter(_named(re.sub(r"\s*\([A-Z]{2}\)?$", "", line))), None)
        if town is not None and (re.search(r"\([A-Z]{2}\)?$", line) or _street(before)):
            out.append(Written("An address on a board is in", f"{town.full}", frozenset({town.country}), 5.0, town, ADDRESS_KM))
            break
    # towns: on a sign with a distance the picture is that far away at the most; just named, it may be a restaurant
    for n, line in enumerate(lines):
        far = _FAR.search(line)
        around = " ".join(lines[max(0, n - 1):n + 2])
        for town in _towns(line) if far or _ROUTE.search(around) or _FAR.search(around) else find(line)[:1]:
            km_ = float(far[1].replace(",", ".")) * (1.609 if far[2].lower().startswith("mi") else 1.0) if far and far[2].lower() != "m" else 0.0
            if not any(w.near and w.near.name == town.name for w in out):
                out.append(Written("A sign names", f"{town.full}{f', {far[0]}' if far else ''}", frozenset({town.country}), 5.0 if far else 3.0, town, 1.1 * km_ + 5 if km_ else 60.0))
    # one kind of clue counts once for each thing it says
    return list({(w.label, w.said): w for w in out}.values())


class Clues:
    """Finds the clue book's things in a picture. How much each is worth was measured on street views with a known country."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: Any = None

    def _table(self) -> Any:
        with self._lock:
            if self._held is None:
                with resources.files("aurelia.data").joinpath("clues.npz").open("rb") as file:
                    held = np.load(file)
                    order = {str(k): n for n, k in enumerate(held["keys"])}
                    rows = [order[c.key] for c in CLUES if c.key in order]
                    self._held = ([c for c in CLUES if c.key in order], held["rows"][rows].astype(np.float32), held["usual"][rows], held["spread"][rows], held["least"][rows], held["worth"][rows])
            return self._held

    def seen(self, looks: Sequence[np.ndarray], most: int = 5) -> list[tuple[Clue, float]]:
        """The clues that stand out in this picture, and what each is worth, the strongest first."""
        clues, rows, usual, spread, least, worth = self._table()
        if not len(looks):
            return []
        stands = np.max([(rows @ np.asarray(n, np.float32) - usual) / spread for n in looks], axis=0)
        order = np.argsort(-(stands - least))
        return [(clues[n], float(worth[n])) for n in order if stands[n] >= least[n] and worth[n] > 0][:most]


def _spread(chances: np.ndarray, at: np.ndarray) -> tuple[np.ndarray, float]:
    """The middle of the densest part of the likeliest spots, and the circle around it that holds half of the chances."""
    top = np.argsort(-chances)[:400]
    apart = km(at[top][:, None], at[top][None])
    best = int(((apart < 60) * chances[top]).sum(1).argmax())
    near = top[apart[best] < 60]
    middle = (at[near] * chances[near][:, None]).sum(0)
    middle /= np.linalg.norm(middle)
    away = km(at, middle)
    order = np.argsort(away)
    share = np.cumsum(chances[order])
    return middle, float(away[order[min(len(order) - 1, int(np.searchsorted(share, 0.5)))]])


def _boxed(world: World, box: tuple[float, float, float, float]) -> np.ndarray:
    south, west, north, east = box
    lat, lon = world.spots[:, 0], world.spots[:, 1]
    return (lat >= south) & (lat <= north) & (lon >= west) & (lon <= east)


def percent(share: float) -> int:
    """As it is said. The hunch is a little too sure of itself in the middle: of what it gave 60 percent, 54 in 100 were right."""
    return round(100 * min(0.98, max(0.0, float(share))) ** 1.25) if math.isfinite(share) else 0


#: The clue as the reason for something.
_BY = {"The writing is": "the writing, which is {}", "The words are": "the words, which are {}", "A web address ends in": "a web address that ends in {}", "A price is in": "a price in {}",
       "A telephone number starts with": "a telephone number that starts with {}", "Distances are in": "distances in {}", "A road is called": "a road called {}", "A number plate is from": "a number plate from {}",
       "A sign names": "a sign that names {}", "An address on a board is in": "an address in {}"}


def deduce(world: World, logs: np.ndarray, seen: Sequence[tuple[Clue, float]] = (), read: Sequence[Written] = (), closer: bool = True) -> Deduction:
    """From the hunch and the clues to the steps. ``closer``: whether she may go further than the country or the state."""
    out = Deduction()
    first = np.exp(logs - logs.max())
    first /= first.sum()
    total = np.array(logs, np.float64)
    for clue, worth in seen:
        here = world.within(clue.lands)
        if clue.box is not None:
            here &= _boxed(world, clue.box)
        total += np.where(here, worth, 0.0)
        out.clues.append((clue.said[0].upper() + clue.said[1:], clue.note or _where(clue.lands)))
    for line in read:
        total += np.where(world.within(line.lands), line.weight, 0.0)
        if line.near is not None:
            away = km(world.at, unit(np.array([[line.near.lat, line.near.lon]]))[0])
            total += 3.0 * np.exp(-np.maximum(0, away - line.far) / 60)
        out.clues.append((line.label, line.said))
    chances = np.exp(total - total.max())
    chances /= chances.sum()

    says = lambda n: tuple(dict.fromkeys(n))[:3]        # noqa: E731
    north = float(chances[world.spots[:, 0] > 0].sum())
    lands, index = world.lands, world.land
    share, before = np.bincount(index, chances, len(lands)), np.bincount(index, first, len(lands))
    order = np.argsort(-share)
    best = str(lands[order[0]])
    out.countries = [(country_name(str(lands[n])), percent(share[n])) for n in order[:4] if share[n] >= 0.03]
    for n in np.argsort(-before)[:3]:
        if before[n] >= 0.12 and share[n] < 0.03 and str(lands[n]) != best:
            against = next((w for w in sorted(read, key=lambda w: -w.weight) if str(lands[n]) not in w.lands), None)
            if against is not None:
                out.out.append((country_name(str(lands[n])), f"{against.label.lower()} {against.said}"))
    for_it = [_BY[w.label].format(w.said) for w in sorted(read, key=lambda w: -w.weight) if best in w.lands] + [c.said for c, _ in seen if best in c.lands]

    half, sure = ("Northern hemisphere", north) if north >= 0.5 else ("Southern hemisphere", 1 - north)
    grows = [c.said for c, _ in seen if c.kind in ("tree", "plant", "land") and np.all((world.spots[world.within(c.lands), 0] > 0) == (north >= 0.5))]
    out.steps.append(Step(HALF, half, percent(sure), says(grows) or ("how the land and the light look",)))
    if percent(share[order[0]]) < ENOUGH:
        out.stopped = "nothing in it points to one country"
        return out
    out.steps.append(Step(COUNTRY, country_name(best), percent(share[order[0]]), says(for_it) or ("how the streets and the land look",)))
    if best in LEFT:
        out.clues.append(("They drive on the", "left there"))

    inside = np.where(index == order[0], chances, 0.0)
    inside /= inside.sum()
    if best == "US":
        states, which = world.states, world.of_state
        parts = np.bincount(which, inside, len(states))
        top = int(parts.argmax())
        from .places import _STATES
        name = next((k.title() for k, v in _STATES.items() if v == str(states[top])), "")
        if name and percent(parts[top] * share[order[0]]) >= ENOUGH:
            out.steps.append(Step(STATE, name, percent(parts[top] * share[order[0]]), ("of all the states it looks most like this one",)))
    if not closer:
        out.stopped = "I go no closer where a person or a home is in the picture"
        return out
    middle, within = _spread(inside, world.at)
    named = next((w for w in sorted(read, key=lambda w: -w.weight) if w.near is not None and w.near.country == best), None)
    if named is not None and named.weight >= 5:
        out.spot, out.within = named.near, named.far
        out.steps.append(Step(AREA, f"near {named.near.name}", percent(0.85 * share[order[0]]), (f"a sign says {named.said}" if named.far != ADDRESS_KM else f"a board gives an address in {named.near.name}, and such a board stands not far from it",)))
    else:
        town = _nearest_large(world, best, middle)
        within *= WIDER
        if town is not None and within <= 500:
            out.spot, out.within = town, within
            if within <= 250:
                out.steps.append(Step(AREA, f"around {town.name}", min(percent(0.6 * share[order[0]]), out.steps[-1].chance), (f"it looks like the land within {max(10, round(within, -1)):.0f} km of it",)))
    return out


def _large(world: World, country: str) -> list[Place]:
    towns = [t for t in world.towns if t.country == country]
    return sorted(towns, key=lambda t: -t.people)[:400]


def _nearest_large(world: World, country: str, middle: np.ndarray) -> Optional[Place]:
    towns = _large(world, country)
    if not towns:
        return None
    return towns[int((unit(np.array([[t.lat, t.lon] for t in towns])) @ middle).argmax())]


def _where(lands: frozenset[str]) -> str:
    names = sorted(country_name(code) for code in lands)
    return f"found in {', '.join(names[:3])}{f' and {len(names) - 3} more countr' + ('y' if len(names) == 4 else 'ies') if len(names) > 3 else ''}"


#: The picture is of these, and where they are is nobody's business.
_PEOPLE = re.compile(r"\b(?:person|people|man|woman|child|children|baby|boy|girl|face|selfie|portrait|family|bride|groom|toddler|teenager)\b", re.IGNORECASE)
_HOMES = re.compile(r"\b(?:living room|bedroom|kitchen|bathroom|home office|nursery|dining room|backyard|front door|balcony|porch|patio|driveway|mailbox)\b", re.IGNORECASE)
_HOUSE = re.compile(r"\b(?:house|home|bungalow|villa|cottage|cabin|apartment|farmhouse|mansion)s?\b", re.IGNORECASE)


def may_go_closer(name: str, setting: str = "", people: Iterable[float] = ()) -> bool:
    """Whether more than the country or the state may be worked out. ``people``: how much of the picture each person in it fills."""
    return not (_PEOPLE.search(name) or _HOMES.search(name) or _HOUSE.search(name) or _HOMES.search(setting) or max(people, default=0.0) > 0.08)


def sentence(found: Deduction, sure: Callable[[int], str]) -> str:
    """The chain in words, as one would think aloud. ``sure`` gives a percentage where one is due, or nothing."""
    if not found.steps:
        return "I cannot tell where this was taken."
    country = found.step(COUNTRY)
    if country is None:
        best = " or ".join(_the(n) for n, _ in found.countries[:3])
        return f"{found.steps[0].name}, but {found.stopped or 'I cannot tell more'}." + (f" {best}, if I had to guess." if best else "")
    doubt = sure(country.chance)
    said = [f"{'This is' if not doubt else 'Perhaps'} {_the(country.name)}{f', {doubt}' if doubt else ''}, going by {_and(country.why[:2])}."]
    if (state := found.step(STATE)) is not None:
        said.append(f"{state.name}, {'I would say' if sure(state.chance) else 'to be exact'}.")
    if (road := found.step(ROAD)) is not None:
        said.append(f"The road is {road.name}.")
    elif (area := found.step(AREA)) is not None:
        said.append(f"Somewhere {area.name}.")
    if (spot := found.step(SPOT)) is not None:
        said.append(f"The spot: {spot.name}{f', {sure(spot.chance)}' if sure(spot.chance) else ''}.")
    if found.facing is not None:
        said.append(f"The camera looked {wind(found.facing)}.")
    if found.out:
        said.append(f"It is not {_the(found.out[0][0])}: {found.out[0][1]}.")
    elif doubt and len(found.countries) > 1:
        said.append(f"If not, {_the(found.countries[1][0])}.")
    if found.stopped and found.step(SPOT) is None and "closer" in found.stopped:
        said.append(found.stopped + ".")
    return " ".join(said)


def _and(parts: Sequence[str]) -> str:
    return " and ".join(parts) if len(parts) < 3 else f"{', '.join(parts[:-1])} and {parts[-1]}"


#: What stands on signs everywhere names no place.
_ANYWHERE = re.compile(r"(?:speed|limit|stop|yield|give way|slow|exit|entrance|enter|open|closed|sale|parking|no parking|one way|only|school|caution|warning|danger|road work|ahead|private|property|taxi|bus|police|"
                       r"ambulance|for rent|for sale|do not enter|keep (?:left|right|out)|bus stop|street|road|avenue|north|south|east|west|[\W\d]|\s)+", re.IGNORECASE)


ADDRESS_KM = 12.0                               # so far from a shop stands the board that points to it


def _street(line: str) -> bool:
    from .signs import STREET, read
    sign = read(line.strip()) if line.strip() else None
    return sign is not None and sign.kind == STREET


def names_in(lines: Iterable[str]) -> list[str]:
    """What a map can be asked for: streets, numbered roads, shops and hotels. The telling ones first."""
    from .signs import BUILDING, ROAD, STREET, read
    streets, places, roads = [], [], []
    for line in lines:
        said = " ".join(line.split()).strip(" .,:;|-")
        sign = read(said)
        if sign is None or not 3 <= len(said) <= 60 or _ANYWHERE.fullmatch(said) or re.search(r"[a-z]\.[a-z]|-[A-Z]$|\w-\w+-", said):
            continue                            # small print that was half read is no name
        if sign.kind == STREET:
            streets.append(sign.rows["Street"])
        elif sign.kind == ROAD and "Road" in sign.rows:
            roads.append(sign.rows["Road"])
        elif sign.kind == BUILDING and len(re.sub(r"\W", "", said)) >= 5 and not any(c.isdigit() for c in said):
            places.append(said)
    return list(dict.fromkeys([*streets, *sorted(places, key=len, reverse=True)[:3], *roads]))[:6]
