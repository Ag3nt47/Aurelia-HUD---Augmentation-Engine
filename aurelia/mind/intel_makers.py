"""Whose name stands on a ship, a train, a truck, a machine or a tyre: the line that runs it, the firm that made it, or the ship's own name.

Who it is comes from Wikidata and Wikipedia, and only a name that is in there is told. Letters as high as a deck are often read with
one or two missing ("NRDSUND LNE"). Such a reading is held against names that a public list has: what else is written on the same
vehicle, what the vehicle was found to be, the page's title, and the encyclopedia's lists of shipping lines or railways of the country
the video is in. A name that was mended far is told as doubtful, and what was read stands beside it.

A yacht or a small boat is somebody's own: neither it nor whose it is gets looked into.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote

from .intel import Finding, Piece, Tools
from .consensus import known
from .lettering import apart
from .lookup import WIKI, sentences
from .places import country_name
from .premises import says_whose

DATA = "https://www.wikidata.org/w/api.php"
FAR = 0.205             # of a name's length: what a misreading may be off by. Narrow letters that went missing count less
PLAINLY = 0.08          # off by no more than this, it is that name without a doubt
APART = 0.08            # the next best name has to be so much further off, or it is not known which of the two it is
KEPT = 200              # answers in memory

_RAILS = frozenset({"train", "tram"})
_FLYING = frozenset({"airplane", "helicopter"})
_GOODS = frozenset({"truck", "van"})
_BOATS = frozenset({"boat", "ship", "ferry"})
#: What a firm does, by the few words the source has for it: of those that run or make what moves, lifts or digs.
_MOVES = re.compile(r"\b(?:ferry|ferries|shipping|cruise|ship\w*|maritime|tugboats?|salvage|rail\w*|trains?|trams?|locomotives?|rolling stock|transit|transport\w*|airlines?|air cargo|aircraft|aerospace|"
                    r"logistics?|couriers?|parcels?|freight|haulage|trucking|postal|postal service|trucks?|lorr(?:y|ies)|bus|buses|coach|automobiles?|automotive|cars?|motorcycles?|bicycles?|vehicles?|"
                    r"t[iy]res?|tractors?|agricultural machinery|machinery|excavators?|forklifts?|cranes?|construction (?:equipment|machinery)|engines?|elevators?|escalators?|containers?)\b", re.IGNORECASE)
_AT_SEA = re.compile(r"\b(?:ferry|ferries|shipping|cruise|ship\w*|maritime|tugboats?|salvage|container|marine|boats?|logistics?)\b", re.IGNORECASE)
_ON_RAILS = re.compile(r"\b(?:rail\w*|trains?|trams?|locomotives?|rolling stock|transit|transport\w*|logistics?|freight)\b", re.IGNORECASE)
_ALOFT = re.compile(r"\b(?:airlines?|air\b.*\b(?:cargo|ambulance|carrier)|aircraft|aerospace|logistics?|couriers?|helicopters?)\b", re.IGNORECASE)
_FIRM = re.compile(r"\b(?:compan(?:y|ies)|corporation|manufacturers?|makers?|builders?|operators?|brands?|marques?|subsidiary|division|conglomerate|group|enterprise|business|firm|airlines?|"
                   r"(?:shipping|cruise|ferry) lines?|carrier|railways?|railroad|service|undertaking|cooperative|retailer|chain|multinational|producer|shipyard)\b", re.IGNORECASE)
_MAKES = re.compile(r"\b(?:manufactur\w+|makers?|builders?|brands?|marques?|producer|shipyard)\b", re.IGNORECASE)
_SHIP = re.compile(r"\b(?:ships?|ferry|ferries|ropax|cruiseferry|vessel|steamships?|steamers?|motorships?|icebreaker|tugboat|tug|trawler|tanker|freighter|liner|catamaran|hydrofoil|barge|paddle steamer|lightship|lifeboat|boat)\b", re.IGNORECASE)
_SOMEBODYS = re.compile(r"\b(?:\w*yacht|houseboat|pleasure (?:craft|boat)|sailboat|dinghy)\b(?! (?:build|manufact|mak|brand|charter|company|harbou?r|club))", re.IGNORECASE)
#: Of the same name, and neither a firm nor a ship. A person is not looked into at all.
_NEITHER = re.compile(r"\b(?:born|businessman|businesswoman|entrepreneur|politician|actor|actress|singer|footballer|engineer|surname|family name|given name|album|song|single|film|band|novel|television|video game|episode|"
                      r"village|town|city|municipality|commune|river|lake|island|mountain|asteroid|genus|species|railway station|ship class|class of|disambiguation|museum|accident|disaster|sinking)\b", re.IGNORECASE)
_PERSON = re.compile(r"\b(?:born|businessman|businesswoman|entrepreneur|person|investor|\d{4}\s*[-–]\s*\d{4})\b", re.IGNORECASE)
#: The encyclopedia's lists, by what it stands on. One that a country does not have is simply empty.
_LISTS = {"boat": ("Ferry companies of {}", "Shipping companies of {}", "Cruise lines", "Ferry companies", "Container shipping companies"),
          "rails": ("Railway companies of {}", "Rolling stock manufacturers of {}", "Rolling stock manufacturers"),
          "road": ("Truck manufacturers of {}", "Logistics companies of {}", "Bus companies of {}", "Truck manufacturers", "Logistics companies"),
          "aloft": ("Airlines of {}", "Cargo airlines")}
#: What stands before a ship's name in a register, and not on her side.
_BEFORE = re.compile(r"^(?:M[/.]?[SVFTY]|SS|HSC|GTS|RMS)\s+")
_ALIKE = ("IL1JT", "O0QDCG", "RKXH", "VYUW", "NMH", "B8R", "EF", "S5", "Z2", "PFR", "A4", "UJ")
_TWO = {("U", "LI"), ("U", "IJ"), ("U", "II"), ("M", "RN"), ("M", "IN"), ("W", "VV"), ("H", "II"), ("N", "II"), ("D", "CI"), ("K", "IC")}


# -- a reading, and the name it may be
def flat(text: str) -> str:
    return re.sub(r"[\W_]", "", text).upper()


def off_by(read: str, name: str) -> float:
    """How far a reading is from a name, in parts of the name's length. A narrow letter goes missing between two broad ones, an edge
    cuts off the first or the last, and an R is a K that was not seen well: these weigh less than another letter."""
    a, b = flat(read), flat(name)
    if not a or not b:
        return 1.0

    def gone(n: int) -> float:
        return 0.3 if b[n] in "IL1JT" else 0.6 if n in (0, len(b) - 1) else 1.0
    row = [0.0]
    for n in range(len(b)):
        row.append(row[-1] + gone(n))
    rows = [row]
    for i, mine in enumerate(a, 1):
        new = [rows[-1][0] + (0.5 if mine in "IL1" else 1.0)]
        for j, theirs in enumerate(b, 1):
            same = 0.0 if mine == theirs else 0.4 if any(mine in some and theirs in some for some in _ALIKE) else 1.0
            best = min(rows[-1][j - 1] + same, rows[-1][j] + (0.5 if mine in "IL1" else 1.0), new[j - 1] + gone(j - 1))
            if j > 1 and (mine, b[j - 2:j]) in _TWO:
                best = min(best, rows[-1][j - 2] + 0.4)
            new.append(best)
        rows.append(new)
    return rows[-1][-1] / len(b)


def nearest_name(read: str, names: Iterable[str]) -> tuple[str, float]:
    """The one name a reading can be meant for. ("", 1) when none is near, or two are as near."""
    said = flat(read)
    if len(said) < 5 or sum(c.isdigit() for c in said) * 2 > len(said):
        return "", 1.0
    near: dict[str, tuple[float, str]] = {}
    for name in names:
        full = flat(name)
        if len(full) >= 6 and 0.6 * len(full) <= len(said) <= 1.3 * len(full):
            near.setdefault(full, (off_by(read, name), name))
    order = sorted(near.values())
    if not order or order[0][0] > FAR or len(order) > 1 and order[1][0] - order[0][0] < APART:
        return "", 1.0
    return order[0][1], order[0][0]


# -- asking
class _Asked:
    """The web, which may be silent now and then: what it did not answer is left out, and such a finding is not kept in memory."""

    def __init__(self, web: Callable[..., Any]) -> None:
        self._web, self.lost = web, False

    def __call__(self, address: str, params: Optional[dict] = None) -> dict:
        try:
            said = self._web(address, params, pause=0.1)
        except (OSError, ValueError) as error:
            self.lost = self.lost or getattr(error, "code", 0) != 404
            return {}
        return said if isinstance(said, dict) else {}


@dataclass
class _Thing:
    """One firm or ship, as Wikidata has it."""

    key: str
    label: str
    about: str = ""                                         # its description, in a few words
    claims: dict = field(default_factory=dict, repr=False)
    page: str = ""                                          # its title in the encyclopedia
    known: int = 0                                          # in so many languages: of two firms of one name the one everybody means

    @property
    def ship(self) -> bool:
        """A port of registry, a call sign or a number in the ships' register: no firm has those."""
        return any(prop in self.claims for prop in ("P458", "P532", "P504", "P587", "P8047")) or bool(_SHIP.search(self.about)) and not _FIRM.search(self.about)

    def _claims(self, prop: str) -> list[dict]:
        """What holds today: the preferred ones, without those that ended."""
        good = [one for one in self.claims.get(prop) or [] if one.get("rank") != "deprecated" and "P582" not in (one.get("qualifiers") or {})]
        return [one for one in good if one.get("rank") == "preferred"] or good

    def value(self, prop: str) -> Any:
        return next((value for one in self._claims(prop) if (value := ((one.get("mainsnak") or {}).get("datavalue") or {}).get("value")) is not None), None)

    def item(self, prop: str) -> str:
        value = self.value(prop)
        return str(value.get("id", "")) if isinstance(value, dict) else ""

    def year(self, *props: str) -> str:
        for prop in props:
            value = self.value(prop)
            if isinstance(value, dict) and re.match(r"\+\d{4}", str(value.get("time", ""))) and int(value.get("precision", 9)) >= 9:
                return str(value["time"])[1:5]
        return ""

    def site(self) -> str:
        value = self.value("P856")
        if not isinstance(value, str) or not re.match(r"https?://[\w.-]+\.\w+", value):
            return ""
        return re.sub(r"^http://", "https://", value)       # written down years ago: a browser asks for the safe one first as well

    def office(self) -> Optional[tuple[float, float]]:
        """Where its head office stands, when the very house is given."""
        for one in self._claims("P159")[:1]:
            for snak in (one.get("qualifiers") or {}).get("P625", []):
                if spot := _spot((snak.get("datavalue") or {}).get("value")):
                    return spot
        return None


def _spot(value: Any) -> Optional[tuple[float, float]]:
    return (float(value["latitude"]), float(value["longitude"])) if isinstance(value, dict) and "latitude" in value and "longitude" in value else None


def _things(ask: _Asked, keys: list[str]) -> list[_Thing]:
    if not keys:
        return []
    said = ask(DATA, {"action": "wbgetentities", "ids": "|".join(keys), "props": "labels|descriptions|claims|sitelinks", "languages": "en|mul", "format": "json"})
    out = []
    for key in keys:
        one = (said.get("entities") or {}).get(key) or {}
        word = lambda part: next((held[land]["value"] for land in ("en", "mul") if isinstance(held := one.get(part) or {}, dict) and land in held), "")
        label, pages = word("labels"), one.get("sitelinks") or {}
        if label:
            thing = _Thing(key, label, word("descriptions"), one.get("claims") or {}, (pages.get("enwiki") or {}).get("title", "") if isinstance(pages, dict) else "", len(pages))
            out.append(replace(thing, label=_BEFORE.sub("", label)) if thing.ship else thing)
    return out


def _words_for(ask: _Asked, keys: Iterable[str], sure: Iterable[str] = ()) -> dict[str, str]:
    """The names of things by their numbers. Of people none: who owns what is nobody's business here. ``sure``: those may be people,
    and are left out also where the source does not say what they are."""
    keys = [key for key in dict.fromkeys(keys) if key][:50]
    if not keys:
        return {}
    said = ask(DATA, {"action": "wbgetentities", "ids": "|".join(keys), "props": "labels|descriptions", "languages": "en|mul", "format": "json"}).get("entities") or {}
    out = {}
    for key in keys:
        one = said.get(key) or {}
        labels, about = one.get("labels") or {}, ((one.get("descriptions") or {"en": {}}).get("en") or {}).get("value", "")
        label = next((labels[land]["value"] for land in ("en", "mul") if land in labels), "")
        if label and not _PERSON.search(about) and (about or key not in sure):
            out[key] = label
    return out


def _fits(about: str, on: str) -> bool:
    """Whether a firm of this kind has its name on such a thing. Anybody's goods go by truck, but what else a tram or a ship says is an advertisement."""
    if not _FIRM.search(about):
        return False
    if on in _GOODS:
        return True
    return bool((_AT_SEA if on in _BOATS else _ON_RAILS if on in _RAILS else _ALOFT if on in _FLYING else _MOVES).search(about))


def _search(ask: _Asked, name: str, on: str) -> list[_Thing]:
    """The firms and ships that bear this very name, the best known first."""
    hits = ask(DATA, {"action": "wbsearchentities", "search": name, "language": "en", "uselang": "en", "type": "item", "limit": 15, "format": "json"}).get("search") or []
    keys = []
    for hit in hits:
        about = str(hit.get("description") or "")
        if not any(flat(str(said)) == flat(name) for said in (hit.get("label"), (hit.get("match") or {}).get("text"))) or _NEITHER.search(about) and not _FIRM.search(about):
            continue
        if _SOMEBODYS.search(about):
            continue
        if _fits(about, on) or on in _BOATS and _SHIP.search(about):
            keys.append(str(hit["id"]))
    found = [one for one in _things(ask, keys[:5]) if not one.claims.get("P31") or one.item("P31") != "Q5"]
    return sorted(found, key=lambda one: -one.known)


# -- names a public list has
_lock = threading.Lock()
_rosters: dict[tuple[str, str], list[str]] = {}
_told: "OrderedDict[tuple, Optional[Finding]]" = OrderedDict()


def forget() -> None:
    with _lock:
        _rosters.clear()
        _told.clear()


def roster(ask: _Asked, on: str, country: str) -> list[str]:
    """Shipping lines, railways, truck makers: the names the encyclopedia lists for that country, and the large ones of the world. Asked for once."""
    kind = "boat" if on in _BOATS else "rails" if on in _RAILS else "aloft" if on in _FLYING else "road" if on in _GOODS | {"bus", "car"} else ""
    if not kind:
        return []
    with _lock:
        held = _rosters.get((kind, country))
    if held is not None:
        return held
    names, before = [], ask.lost
    for category in _LISTS[kind]:
        if "{}" in category and not country:
            continue
        said = ask(WIKI, {"action": "query", "format": "json", "formatversion": 2, "list": "categorymembers", "cmtitle": f"Category:{category.format(country_name(country))}", "cmnamespace": 0, "cmlimit": 300})
        names += [re.sub(r"\s*\(.*", "", str(row.get("title", ""))) for row in (said.get("query") or {}).get("categorymembers") or []]
    names = [name for name in dict.fromkeys(names) if name and not name.startswith("List of")]
    if names and ask.lost == before:
        with _lock:
            _rosters[(kind, country)] = names
    return names


def _about_it(piece: Piece) -> list[str]:
    """Names that stand near it already: on the same vehicle, for the vehicle, and in the page's title."""
    titled = re.findall(r"[A-ZÀ-Þ][\w'’&-]*(?: [A-ZÀ-Þ&][\w'’&-]*)+", piece.title)
    titled += [" ".join(words[n:n + 2]) for words in (name.split() for name in titled) for n in range(len(words) - 1)]
    return [name for name in (piece.carrier_is, *piece.beside, *titled) if name]


def _readings(piece: Piece) -> list[str]:
    """What may be a name in it: all of it, and a line by itself."""
    out = []
    for text in (piece.text, *sorted(piece.lines, key=len, reverse=True)[:2]):
        text = " ".join(text.split()).strip(" .,:;-_|'\"®™©")
        for text in (text, apart(text)):        # "Scandlines" is one name, and not the lines of a Scand; "MAERSKLINE" is two words
            if 3 <= len(flat(text)) and len(text) <= 48 and sum(c.isalpha() for c in text) * 2 > len(flat(text)) and not re.search(r"@|www\.|https?:|\.(?:com|net|org)\b", text, re.IGNORECASE) and says_whose(text) and text not in out:
                out.append(text)
    return out


# -- the finding
def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if piece.plate or tools.web is None or not tools.online:
        return None
    readings, on = _readings(piece), (piece.on.lower().split() or [""])[-1]
    if not on and len(piece.text.split()) == 1 and known(piece.text.strip(" .,:")):
        return None                                 # "GUARD" by itself on no vehicle: a word, and nobody's name for sure
    if not readings or not on and (piece.score < 0.8 or len(flat(readings[0])) < 4 and not readings[0].isupper()):
        return None
    key = (*map(flat, readings), on, piece.carrier_is, piece.beside, piece.country, piece.town, piece.title)
    with _lock:
        if key in _told:
            _told.move_to_end(key)
            return _told[key]
    ask = _Asked(tools.web)
    found = _look(piece, readings, on, ask)
    if not ask.lost:
        with _lock:
            _told[key] = found
            while len(_told) > KEPT:
                _told.popitem(last=False)
    return found


#: Every country has one of each, and what stands on it says no more than that: which one it is, the country says.
_SERVICE = re.compile(r"coast ?guard|navy|air force|army|(?:state |national )?police|fire (?:department|brigade|service|rescue)|customs|border (?:guard|patrol|force)|red cross", re.IGNORECASE)


def _service(piece: Piece, read: str, ask: _Asked) -> Optional[Finding]:
    """COAST GUARD in the Philippines is the Philippine Coast Guard."""
    land = country_name(piece.country.upper()) if piece.country else ""
    if not land or not _SERVICE.fullmatch(read):
        return None
    hits = (ask(DATA, {"action": "query", "list": "search", "srsearch": f'"{read.lower()}" {land}', "srnamespace": 0, "srlimit": 10, "srprop": "", "format": "json"}).get("query") or {}).get("search") or []
    found = [one for one in _things(ask, [str(hit["title"]) for hit in hits]) if flat(one.label).endswith(flat(read)) and not one.ship]
    lands = _words_for(ask, [one.item("P17") for one in found])
    ours = max((one for one in found if flat(lands.get(one.item("P17"), "")) == flat(land)), key=lambda one: one.known, default=None)
    if ours is None:
        return None
    out = _firm(ours, piece, "", ask)
    out.what, out.sure = "Public service", True
    out.ties.append(f"the video is from {land}")
    return out


def _look(piece: Piece, readings: list[str], on: str, ask: _Asked) -> Optional[Finding]:
    for read in readings:
        if (one := _service(piece, read, ask)) is not None:
            return one
    for read in readings:
        if (one := _which(_search(ask, read, on), piece, read)) is not None:
            thing, sure = one
            return _finding(thing, piece, on, ask, sure, "", read)
    if not on:
        return None                                 # by itself on a wall a reading that is off may be anything
    near = _about_it(piece)
    for read in readings:
        for names in (lambda: near, lambda: roster(ask, on, piece.country.upper())):
            name, far = nearest_name(read, names())
            if not name or flat(name) == flat(read) or (one := _which(_search(ask, name, on), piece, name)) is None:
                continue
            thing, sure = one
            # Another source says it as well: the name, or the better part of it, is in the title or on the same vehicle.
            first = flat(name.split()[0])
            borne = any(flat(name) in flat(other) or len(first) > 4 and first in flat(other) for other in (piece.title, piece.carrier_is, *piece.beside))
            return _finding(thing, piece, on, ask, sure and (far <= PLAINLY or borne), read, name)
    return None


def _which(found: list[_Thing], piece: Piece, read: str) -> Optional[tuple[_Thing, bool]]:
    """Which of those that bear the name it is, and whether that is sure."""
    firms, ships = [one for one in found if not one.ship], [one for one in found if one.ship]
    if firms:
        best = firms[0]
        cut = flat(best.label) != flat(read) and flat(best.label).startswith(flat(read)) and len(read.split()) == 1 and len(flat(read)) > 4
        close = len(firms) > 1 and firms[1].known * 2 > best.known
        return best, not cut and not close and not ships       # the first word of a longer name may be the first word of another
    if len(ships) == 1:
        # Many a boat bears the name of a ship that is known. Only what else is known of this one makes it that ship.
        ours = flat(ships[0].label) in map(flat, (piece.carrier_is, *piece.beside)) or flat(ships[0].label) in flat(piece.title)
        return ships[0], ours
    near = [flat(other) for other in (*piece.beside, piece.carrier_is, piece.title) if other]
    said = [one for one in ships if any(len(firm) > 3 and firm in other for firm in _operators(one) for other in near)]
    return (said[0], True) if len(said) == 1 else None      # several ships of that name, and nothing says which


def _operators(ship: _Thing) -> list[str]:
    """Firms that its description names: "cruiseferry operated by Nordsund Line"."""
    return [flat(name) for name in re.findall(r"(?:by|of|for) ((?:[A-ZÀ-Þ][\w&'-]*\s?)+)", ship.about)]


def _finding(thing: _Thing, piece: Piece, on: str, ask: _Asked, sure: bool, misread: str, read: str) -> Optional[Finding]:
    out = _ship(thing, piece, ask) if thing.ship else _firm(thing, piece, on, ask)
    if out is None:
        return None
    out.sure = sure or any(tie.startswith("runs for ") for tie in out.ties)       # the ship's name and her firm's, on one side
    if piece.carrier_is:
        out.ties.append(f"the {on} itself was found to be {piece.carrier_is}" if flat(thing.label) != flat(piece.carrier_is) else f"the {on} was known by this name already")
    elif on:
        out.ties.append(f"stands on {'an' if on[0] in 'aeiou' else 'a'} {on}")
    beside = [text for text in piece.beside if flat(text) not in (flat(read), flat(misread), flat(thing.label))][:2]
    if beside:
        out.ties.append(f"beside it: {', '.join(beside)}")
    if piece.title and re.search(rf"\b{re.escape(thing.label)}\b", piece.title, re.IGNORECASE):
        out.ties.append("the page's title names it too")
    if misread:
        out.rows = {"Read as": misread, **out.rows}
    out.rows = dict(list(out.rows.items())[:4])
    return out


def _sentence(thing: _Thing, ask: _Asked, out: Finding) -> None:
    if thing.page:
        said = ask(f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(thing.page.replace(' ', '_'), safe='')}")
        out.line = sentences(str(said.get("extract") or ""), 1, 220)
        out.links.append(("Encyclopedia", f"https://en.wikipedia.org/wiki/{quote(thing.page.replace(' ', '_'), safe='')}"))
        if out.line:
            out.sources.append("Wikipedia")
    if not out.line and thing.about:
        out.line = f"{thing.label}: {thing.about}."
    out.links.append(("Its facts", f"https://www.wikidata.org/wiki/{thing.key}"))


def _where(ask: _Asked, key: str) -> Optional[tuple[float, float]]:
    """Where a town or a harbour lies."""
    if not key:
        return None
    rows = (ask(DATA, {"action": "wbgetclaims", "entity": key, "property": "P625", "format": "json"}).get("claims") or {}).get("P625") or []
    return next((spot for row in rows if (spot := _spot(((row.get("mainsnak") or {}).get("datavalue") or {}).get("value")))), None)


def _port(ship: _Thing) -> str:
    return ship.item("P504") or ship.item("P532")


def _ship(ship: _Thing, piece: Piece, ask: _Asked) -> Optional[Finding]:
    names = _words_for(ask, [ship.item("P137"), ship.item("P31"), _port(ship), ship.item("P176"), ship.item("P1427"), ship.item("P1444")], sure={ship.item("P137")})
    sort = names.get(ship.item("P31"), "")
    if _SOMEBODYS.search(sort) or _SOMEBODYS.search(ship.about):
        return None
    out = Finding("Ship's name", ship.label, site=ship.site(), sources=["Wikidata"])
    firm, port, yard = (names.get(key, "") for key in (ship.item("P137"), _port(ship), ship.item("P176")))
    year, start, goal = ship.year("P729", "P571"), names.get(ship.item("P1427"), ""), names.get(ship.item("P1444"), "")
    for label, value in (("Kind", (ship.about or sort)[:60]), ("Operator", firm), ("Home port", port), ("Built", ", ".join(filter(None, (year, yard)))), ("Route", f"{start} to {goal}" if start and goal else "")):
        if value:
            out.rows[label] = value
    if len(out.rows) > 4:
        del out.rows["Kind"]                        # the sentence says it
    _sentence(ship, ask, out)
    if port and (spot := _where(ask, _port(ship))):
        out.spots.append({"lat": spot[0], "lon": spot[1], "label": f"{port}, home port of {ship.label}"})
    if firm and any(flat(firm) in flat(text) for text in (*piece.beside, piece.carrier_is)):
        out.ties.append(f"runs for {firm}, whose name is on it")
    return out


def _firm(firm: _Thing, piece: Piece, on: str, ask: _Asked) -> Finding:
    home, parent = firm.item("P159"), firm.item("P749")
    names = _words_for(ask, [home, parent, firm.item("P17")])
    out = Finding("Maker" if _MAKES.search(firm.about) else "Operator" if _MOVES.search(firm.about) else "Company", firm.label, site=firm.site(), sources=["Wikidata"])
    ship = _its_ship(firm, piece, ask) if on in _BOATS else None
    if ship is not None:
        port = _words_for(ask, [_port(ship)]).get(_port(ship), "")
        year = ship.year("P729", "P571")
        out.rows["Ship"] = " · ".join(filter(None, (ship.label, f"built {year}" if year else "", f"home port {port}" if port else "")))
        out.ties.append(f"{ship.label} is one of its ships")
        if port and (spot := _where(ask, _port(ship))):
            out.spots.append({"lat": spot[0], "lon": spot[1], "label": f"{port}, home port of {ship.label}"})
    gone = firm.year("P576")
    for label, value in (("Kind", firm.about[:60]), ("Head office", ", ".join(dict.fromkeys(filter(None, (names.get(home, ""), names.get(firm.item("P17"), "")))))),
                         ("Since", f"{firm.year('P571')}, until {gone}".lstrip(", ") if gone else firm.year("P571")), ("Part of", names.get(parent, ""))):
        if value:
            out.rows[label] = value
    _sentence(firm, ask, out)
    spot = firm.office() or _spot(firm.value("P625"))
    if spot or home and (spot := _where(ask, home)):
        town = names.get(home, "")
        out.spots.insert(0, {"lat": spot[0], "lon": spot[1], "label": f"{firm.label}, head office" + (f" in {town}" if town else "")})
    if names.get(home) and flat(names[home]) == flat(piece.town):
        out.ties.append(f"its head office is in {names[home]}, where the video is")
    return out


def _its_ship(firm: _Thing, piece: Piece, ask: _Asked) -> Optional[_Thing]:
    """Which of the firm's ships this is: one that is written on it as well, or that the page's title or what she found names."""
    near = [text for text in (piece.carrier_is, piece.title, *piece.beside) if text]
    if not near:
        return None
    hits = ask(DATA, {"action": "query", "format": "json", "list": "search", "srsearch": f"haswbstatement:P137={firm.key}", "srnamespace": 0, "srlimit": 50, "srprop": ""})
    fleet = _words_for(ask, [str(row.get("title", "")) for row in (hits.get("query") or {}).get("search") or [] if str(row.get("title", "")).startswith("Q")])
    bare = {key: _BEFORE.sub("", name) for key, name in fleet.items()}
    named = [key for key, name in bare.items() if len(flat(name)) >= 4 and flat(name) != flat(firm.label) and any(re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) for text in near)]
    if not named:
        name = next((name for text in piece.beside if (name := nearest_name(text, bare.values())[0])), "")
        named = [key for key, its in bare.items() if name and its == name]
    if not named:
        return None
    longest = max(len(bare[key]) for key in named)
    named = [key for key in named if len(bare[key]) == longest]      # "Star" is in the title of "Star Nord" too
    ships = [replace(one, label=bare[one.key]) for one in _things(ask, named[:3]) if not _SOMEBODYS.search(one.about)]
    return ships[0] if len(ships) == 1 else None


__all__ = ["look", "nearest_name", "off_by", "roster", "forget"]
