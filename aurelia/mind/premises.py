"""What stands behind a name on a wall: a restaurant, a pharmacy, a street. From OpenStreetMap, which people keep by hand.

A name alone is found in a thousand towns. So it is looked for near where the picture is known to be, or in the country it
is known to be in, and when neither is known and several places bear the name, nothing is claimed."""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable, Mapping, Optional

from . import scripts
from .fetch import get_json
from .tongues import ordinary

SEARCH = "https://nominatim.openstreetmap.org/search"
log = logging.getLogger("aurelia.mind")

#: What OpenStreetMap files a place under, and what a person calls it.
_CALLED = {"fast_food": "fast food", "cafe": "café", "pub": "pub", "bar": "bar", "biergarten": "beer garden", "ice_cream": "ice cream parlour", "pharmacy": "pharmacy",
           "bank": "bank", "atm": "cash machine", "fuel": "petrol station", "place_of_worship": "place of worship", "townhall": "town hall", "post_office": "post office",
           "supermarket": "supermarket", "convenience": "corner shop", "clothes": "clothes shop", "bakery": "bakery", "butcher": "butcher", "books": "bookshop", "hairdresser": "hairdresser",
           "jewelry": "jeweller", "optician": "optician", "shoes": "shoe shop", "kiosk": "kiosk", "florist": "florist", "hotel": "hotel", "hostel": "hostel", "guest_house": "guest house",
           "museum": "museum", "gallery": "gallery", "attraction": "sight", "artwork": "work of art", "theatre": "theatre", "cinema": "cinema", "nightclub": "night club",
           "station": "station", "tram_stop": "tram stop", "bus_stop": "bus stop", "residential": "street", "pedestrian": "street for walking", "living_street": "street"}
_STREETS = {"residential", "pedestrian", "living_street", "tertiary", "secondary", "primary", "unclassified", "service", "footway", "path", "trunk", "cycleway", "square"}
_DAYS = {"Mo": "Monday", "Tu": "Tuesday", "We": "Wednesday", "Th": "Thursday", "Fr": "Friday", "Sa": "Saturday", "Su": "Sunday", "PH": "holidays"}


@dataclass
class Premises:
    name: str
    kind: str = ""                  # "restaurant", "street"
    serves: str = ""                # "Italian"
    address: str = ""
    town: str = ""
    country: str = ""               # two letters
    hours: str = ""
    site: str = ""
    phone: str = ""
    lat: float = 0.0
    lon: float = 0.0
    others: int = 0                 # how many other places bear the name as well
    more: dict[str, str] = field(default_factory=dict)
    branches: list["Premises"] = field(default_factory=list, repr=False)         # all of that name about there, this one among them

    @property
    def street(self) -> bool:
        return self.kind == "street"

    def rows(self) -> dict[str, str]:
        """For a card: only what is known."""
        out = {"It is": " · ".join(filter(None, (self.kind, self.serves)))} if self.kind else {}
        for label, value in (("Where", ", ".join(filter(None, (self.address, self.town)))), ("Open", self.hours), ("Phone", self.phone), ("Its site", re.sub(r"^https?://(www\.)?", "", self.site).rstrip("/")), *self.more.items()):
            if value:
                out[label] = value
        return out


def hours_said(text: str) -> str:
    """"Mo-Fr 08:00-18:00; Sa 09:00-13:00" the way a person reads it."""
    if not text or len(text) > 90:
        return ""
    if text.strip() == "24/7":
        return "always"
    said = re.sub(r"\b(Mo|Tu|We|Th|Fr|Sa|Su|PH)\b", lambda m: _DAYS[m[1]], text)
    said = re.sub(r"(?<=[a-z])-(?=[A-Z])", " to ", said)
    said = re.sub(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", r"\1 to \2", said)
    return said.replace(";", ",").replace(" off", " closed").strip(" ,")


#: What stands on any number of doors: it says what is to be had there, and not whose place it is.
_ANYBODYS = set("""tickets ticket billets bilhetes bilhete biglietti entradas karten fahrkarten tour tours tourist tourism visit excursions info information informacion informação
    souvenir souvenirs gifts gift hotel hostel rooms restaurant restaurante ristorante cafe café coffee bar pub pizza pizzeria kebab grill food drinks ice cream gelato gelati bakery pharmacy farmacia
    farmácia pharmacie apotheke bank atm exchange cambio câmbio shop store market supermarket museum museu museo gallery parking garage taxi bus tram metro station train rent rental bikes bike car cars
    sale sales outlet open closed entrance exit inside outside menu wifi free new best the a of and for to in de do da dos das la le les el il di du here now today toilets wc casa beer wine tapas sushi
    people peoples line exit platform street road
    article articles page edit history search read view talk contents human knowledge encyclopedia
    hair barber salon nails tattoo laundry books toys shoes fashion police hospital church school""".split())


def says_whose(name: str) -> bool:
    """Whether it names one place. "TICKETS" and "Coffee Shop" stand on many, and the map would answer with any of them.
    So does a dish: one stall's "Fish balls" is not the restaurant of that name in another town."""
    if ordinary(name):
        return False
    return any(word not in _ANYBODYS and not word.isdigit() for word in re.findall(r"[^\W_]+", name.lower()))


def _alike(name: str, theirs: str) -> bool:
    plain = lambda text: re.sub(r"[\W_]+", "", scripts.folded(text.lower()))         # the reader gives the Arabic form of a letter, and the map in Iran has the Persian one
    a, b = plain(name), plain(theirs)
    if not a or not b or a == b:
        return bool(a) and a == b
    short, long = sorted((a, b), key=len)
    # "Peoples" on a platform is not the restaurant "Peoples 7": with nothing but a number between them they are two places.
    if len(a) < 5 or short not in long or long.replace(short, "", 1).isdigit():
        return False
    # "Coral" is the "Cervejaria Coral", but the street sign "Thurlow" is not the restaurant "Guu Original Thurlow".
    more = [word for word in re.findall(r"[^\W_]+", (name if long == a else theirs).lower()) if word not in short and word not in _ANYBODYS]
    return len(more) <= 1


#: What is known by all of its name. A shop's sign may well leave out what it is, and these do not.
_SIGHTS = {"tourism", "leisure", "historic", "natural", "railway", "boundary", "place", "arts_centre", "theatre", "concert_hall", "events_venue", "conference_centre", "university", "college",
           "school", "hospital", "townhall", "library", "community_centre", "place_of_worship", "courthouse", "park"}
_LODGINGS = {"hotel", "hostel", "guest_house", "motel", "apartment"}


def _less(name: str, theirs: str) -> bool:
    """Whether the sign leaves out a word that tells: not "museum", which is what it is, but "Hall"."""
    mine = {scripts.folded(word) for word in re.findall(r"[^\W_]+", name.lower())}
    return any(scripts.folded(word) not in mine and word not in _ANYBODYS for word in re.findall(r"[^\W_]+", theirs.lower())) and re.sub(r"[\W_]+", "", name).lower() != re.sub(r"[\W_]+", "", theirs).lower()


def _a_word(name: str) -> bool:
    """One everyday word by itself: "Message" in an advert is not the church The Message."""
    from . import consensus
    mine = consensus.words(name)
    return len(mine) == 1 and mine[0].isascii() and consensus.known(mine[0]) and name.strip()[1:].islower()


def _read(found: dict, name: str) -> Optional[Premises]:
    theirs = str(found.get("name") or str(found.get("display_name", "")).split(",")[0])
    if not _alike(name, theirs):
        return None                                 # the map answered with something else of a like name
    sort, tags, address = str(found.get("type", "")), found.get("extratags") or {}, found.get("address") or {}
    if (found.get("category") in _SIGHTS or sort in _SIGHTS) and sort not in _LODGINGS and (_less(name, theirs) or _a_word(name)):
        return None                                 # a diner called "Carnegie" is not Carnegie Hall, and a street "Etele út" not the park Etele tér
    kind = "street" if found.get("category") == "highway" and sort in _STREETS or found.get("category") == "place" and sort == "square" else _CALLED.get(sort, sort.replace("_", " "))
    if kind in ("yes", "house", "building", "unclassified", ""):
        kind = _CALLED.get(str(tags.get("building", "")), "")
    if kind == "street" and len(re.sub(r"[\W_]+", "", name)) < 0.75 * len(re.sub(r"[\W_]+", "", theirs)):
        return None                                 # "Yasin", the mark of whoever filmed it, is not the street "Yasin Sokağı": a street's sign says that it is one
    road = " ".join(filter(None, (str(address.get("road") or address.get("pedestrian") or ""), str(address.get("house_number", "")))))
    town = str(address.get("city") or address.get("town") or address.get("village") or address.get("municipality") or "")
    serves = ", ".join(part.replace("_", " ").strip().capitalize() for part in str(tags.get("cuisine", "")).split(";")[:3] if part.strip())
    more = {label: str(tags[key]) for key, label in (("wikipedia", "Wikipedia"), ("start_date", "Since"), ("heritage", "Listed"), ("architect", "Architect"), ("brand", "Brand")) if tags.get(key)}
    return Premises(theirs, kind, serves, "" if kind == "street" else road, town, str(address.get("country_code", "")).upper(), hours_said(str(tags.get("opening_hours", ""))),
                    str(tags.get("website") or tags.get("contact:website") or ""), str(tags.get("phone") or tags.get("contact:phone") or ""), float(found["lat"]), float(found["lon"]), 0, more)


#: Kinds of the open map that are somewhere, and not somebody's shop of that name.
_SOMEWHERE = ("place", "boundary", "aeroway", "natural", "waterway")
_KIND_WORDS = r"(?:airport|airfield|harbou?r|port|beach|island|lake|valley|village|bay|pass|station)"


def bare_name(name: str) -> str:
    """"Lukla airport" as the papers write it: Lukla."""
    return re.sub(rf"\s+{_KIND_WORDS}$", "", name, flags=re.IGNORECASE)


def titled(title: str, country: str, ask: Callable[..., Any] = get_json) -> Optional[Premises]:
    """The place a title names that is in no table of towns: "Lukla airport, Nepal". Only within the country the title names too,
    and only when the map knows one such place there: a first word that is just a word ("Morning drive") is none."""
    from .places import country_name
    land = country_name(country).lower()
    for said in re.finditer(rf"\b([A-ZÀ-Ý][\w'’-]{{2,}}(?: [A-ZÀ-Ý][\w'’-]+)*)(?: ({_KIND_WORDS})\b)?", title):
        name, kind = said[1], said[2] or ""
        if not kind and (said.start() == 0 or name.lower() in ("video", "youtube", land, land.removeprefix("the "))):
            continue
        try:
            found = ask(SEARCH, {"q": f"{name} {kind}".strip(), "format": "jsonv2", "limit": 6, "addressdetails": 1, "countrycodes": country.lower(), "accept-language": "en"}, pause=1.1)
        except (OSError, ValueError) as error:
            log.info("The map was not reached: %s", error)
            return None
        there = [one for one in (found if isinstance(found, list) else []) if isinstance(one, dict) and one.get("category") in _SOMEWHERE and "lat" in one
                 and re.search(rf"\b{re.escape(name)}\b", " ".join([str(one.get("name", "")), str(one.get("display_name", "")).split(",")[0], *(str(v) for v in (one.get("address") or {}).values())]), re.IGNORECASE)]
        if kind and (of_that_kind := [one for one in there if one["category"] != "place"]):
            there = of_that_kind                    # the field goes by a man's name on the map, and lies in the town of this one
        if not there:
            continue
        lat, lon = float(there[0]["lat"]), float(there[0]["lon"])
        if any(abs(float(one["lat"]) - lat) > 0.2 or abs(float(one["lon"]) - lon) > 0.2 for one in there[1:]):
            continue                                # several of that name in the country, and nothing says which
        return Premises(f"{name} {kind}".strip(), kind or "place", town=name, country=country, lat=lat, lon=lon)
    return None


def find(name: str, near: Optional[tuple[float, float]] = None, country: str = "", town: str = "", ask: Callable[..., Any] = get_json, within_km: float = 12.0,
         whole: str = "") -> Optional[Premises]:
    """The place of this name near there, or in that country when only one bears it. Nothing when it cannot be told which.
    ``whole``: all of the sign, where the name is one line of it: "London" of "London Druos" is London Drugs, and not London Square."""
    name = " ".join(name.split())
    if len(re.sub(r"\W", "", name)) < 3 or not says_whose(name):
        return None
    asked = {"q": f"{name}, {town}" if town and not near else name, "format": "jsonv2", "limit": 8, "addressdetails": 1, "extratags": 1, "dedupe": 1}
    if near is not None:
        span = within_km / 111.0
        wide = span / max(0.2, abs(math.cos(math.radians(near[0]))))
        asked |= {"limit": 40, "viewbox": f"{near[1] - wide},{near[0] + span},{near[1] + wide},{near[0] - span}", "bounded": 1}
    elif country:
        asked["countrycodes"] = country.lower()
    try:
        found = ask(SEARCH, asked, pause=1.1)
    except (OSError, ValueError) as error:
        log.info("The map was not reached: %s", error)
        return None
    read = [one for f in (found if isinstance(found, list) else []) if isinstance(f, dict) and "lat" in f and (one := _read(f, name)) is not None]
    if whole and whole.lower() != name.lower():
        flat = lambda text: re.sub(r"[\W_]+", "", scripts.folded(text.lower()))
        like = lambda one: SequenceMatcher(None, flat(one.name), flat(whole), autojunk=False).ratio()
        read = sorted((one for one in read if flat(one.name) == flat(name) or like(one) >= 0.75), key=like, reverse=True)
    if not read:
        return None
    best = read[0]
    apart = [one for one in read[1:] if abs(one.lat - best.lat) > 0.02 or abs(one.lon - best.lon) > 0.03]
    if near is None and not town and apart:
        return None                                 # the same name in several towns, and nothing says which
    best.others = len(apart)
    best.branches = read if near is not None else []
    return best


#: So near to each other stand shops that one walk goes by, and so far away a second such place must not be.
TOGETHER_KM, AGREE = 0.4, 3


def _km(a: Premises, b: Premises) -> float:
    return 111.2 * math.hypot(a.lat - b.lat, (a.lon - b.lon) * math.cos(math.radians(a.lat)))


def together(found: Mapping[str, Premises], town: str = "") -> dict[str, Premises]:
    """Which branch of each it was. A chain has shops all over a town, and the map answers with any of them: but only in one
    street do all of those stand that the camera went by. Nothing when fewer than three agree, or when two streets would do.
    ``town``: where the video says it is. The mall of the next town has the same chains, and is not where one walked."""
    here = lambda one: not town or not one.town or one.town.lower() == town.lower()
    several = {key: those for key, one in found.items() if (one.lat or one.lon) and (those := [b for b in one.branches or [one] if here(b)])}
    if len({found[key].name.lower() for key in several}) < AGREE:
        return {}

    def around(middle: Premises) -> dict[str, Premises]:
        out: dict[str, Premises] = {}
        for key, those in several.items():
            near = min(those, key=lambda one: _km(middle, one))
            if _km(middle, near) <= TOGETHER_KM or near.street and middle.address.lower().startswith(near.name.lower()):
                out[key] = near
        return out

    def names(those: Mapping[str, Premises]) -> int:
        return len({one.name.lower() for one in those.values()})
    tried = [(middle, around(middle)) for those in several.values() for middle in those]
    middle, best = max(tried, key=lambda one: (names(one[1]), -sum(_km(one[0], two) for two in one[1].values())))
    if names(best) < AGREE or any(names(those) >= names(best) and _km(middle, other) > 3 * TOGETHER_KM for other, those in tried):
        return {}
    return best


def their_street(those: Mapping[str, Premises]) -> str:
    """The street most of them stand in."""
    roads = [one.name if one.street else re.sub(r"[\s,]*\d+[\s-]*\w?$|^\d+\w?[\s,]+", "", one.address) for one in those.values()]
    roads = [road for road in roads if road]
    best = max(set(roads), key=roads.count) if roads else ""
    return best if best and roads.count(best) * 2 >= len(roads) else ""
