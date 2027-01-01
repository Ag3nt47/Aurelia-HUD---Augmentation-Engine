"""An aircraft's number, a flight or an airline that stands somewhere in a video: what it is, whose, and where it is now.

Whose it is decides what is told. An airline's aircraft is followed: its place, height, speed and way, or, when nobody hears it, when
it was heard last and what flies around the place in the video instead, the same airline's flights first. That an airline flies it may be
known from the register, from what is painted on it, from a caption or the page's title, or from open data on aircraft. One that
the register gives to a person is told by its type and never followed, whatever a caption says; and where nothing tells whose it is,
that is said.

``whose``, ``caption_for`` and ``Flight`` serve the plane trace on the HUD as well: both tell the same.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence
from urllib.parse import quote

from . import tails
from .intel import Finding, Piece, Tools
from .lettering import ALOFT
from .lookup import COMPANY, PRIVATE, UNSHOWN, Found, off_route
from .places import Place, distance_km, heading
from .skies import AIRLINE, MILITARY, Aloft, Last, Skies, called, designators, where

FLIES = ALOFT | {"plane", "aircraft", "jet", "aeroplane"}
REGISTER, PAINT, CAPTION, TITLE, CALLS, PHOTOS = "the register", "what is painted on it", "the caption in the video", "the page's title", "its call sign", "a photo archive"
NOT_HEARD, NO_ANSWER = "not in the air, or out of reach of the receivers", "no tracker answered"
MOST_NEAR, AROUND_KM = 30, 90
NAMES_ASKED = 6                     # so many airlines are asked for by their call signs at a time, the nearest first
#: Lettering that is by itself belongs to flying when this stands beside it.
_FLYING = re.compile(r"\b(?:air ?lines?|airways|airport|aerodrome|airfield|flight|flights|boarding|departures?|arrivals?|gate|runway|aircraft|airplane|aeroplane|plane|spotting|cockpit)\b", re.IGNORECASE)


# -- whose it is
@dataclass(frozen=True)
class Whose:
    """The airline, or the state's service, that flies an aircraft, and what says so. ``name`` is empty when it is not known or nobody's business."""

    name: str = ""
    by: str = ""
    private: bool = False           # the register gives it to a person, or its owner asked not to be shown

    def __bool__(self) -> bool:
        return bool(self.name)


def whose(rows: dict[str, str], painted: str = "", caption: str = "", title: str = "") -> Whose:
    """``rows``: what the register said. A person's aircraft stays one. Of one that some company holds the paint may still say more: many
    an airliner belongs to a bank. A caption is not enough there."""
    owner = rows.get("Owner", "")
    if owner == PRIVATE or rows.get("Now") == UNSHOWN:
        return Whose(private=True)
    if owner and owner != COMPANY:
        return Whose(owner, REGISTER)
    if painted:
        return Whose(painted, PAINT)
    if owner == COMPANY:
        return Whose(private=True)
    return Whose(caption, CAPTION) if caption else Whose(title, TITLE) if title else Whose()


def _types_fit(one: str, other: str) -> bool:
    a, b = designators(one), designators(other)
    return not a or not b or bool(set(a) & set(b))


def caption_for(number: str, kind: str, seen: tuple[float, float, float], signs: Iterable[Any], others: Sequence[tuple[float, float, float]] = ()) -> str:
    """The airline a caption gives to one aircraft. ``signs`` have ``lines``, ``first`` and ``last``. ``seen``: from when to when the aircraft
    was in the picture, and how large its best view is; ``others``: the same of each other aircraft with a number. ``kind``: its type by the register.

    A name alone is no caption: it may stand on an office by the field. A type of aircraft or this very number has to stand with it, at the
    same time. Of several captions the one counts that stood longest while this aircraft was there, and none when two say as much."""
    signs = [one for one in signs if getattr(one, "lines", None)]

    def share(a: tuple, b: tuple) -> float:
        return min(a[1], b[1]) - max(a[0], b[0])
    said: dict[str, float] = {}
    for one in signs:
        names = next(filter(None, (tails.airlines_in(line) or ([tails.airline(line)] if tails.airline(line) else []) for line in one.lines)), [])
        if not names:
            continue
        held = (one.first, one.last)
        beside = [" ".join(other.lines) for other in signs if share(held, (other.first, other.last)) >= 0.5 * min(held[1] - held[0], other.last - other.first) - 0.5]          # two readings of one moment are half a second apart
        numbers = {found for text in beside for word in text.split() if (found := tails.number(word)) and found == word.upper()}
        if numbers and number not in numbers:
            continue
        kinds = [text for text in beside if designators(text)]
        if not (number in numbers or kinds and any(_types_fit(text, kind) for text in kinds)):
            continue
        mine = share(held, seen)
        if mine < -0.5 or number not in numbers and any(share(held, other) > mine + 1.0 or share(held, other) >= 0.8 * mine and other[2] > seen[2] for other in others):
            continue                            # it goes with another aircraft, which was there for longer while it stood, or stood in front
        name = names[0]
        key = next((kept for kept in said if tails.same_airline(kept, name)), name)
        said[key] = max(said.get(key, 0.0), mine + (1000.0 if number in numbers else 0.0))
    best = sorted(said.items(), key=lambda kept: -kept[1])
    return "" if not best or len(best) > 1 and best[0][1] < best[1][1] + 1.0 else best[0][0]


def titled(number: str, kind: str, title: str, alone: bool = True) -> str:
    """The airline the page's title gives to this aircraft: where its number stands there too, or where it is the only aircraft of the video."""
    names = tails.airlines_in(title)
    if len(names) != 1:
        return ""
    numbers = [found for word in re.split(r"[\s,;|()]+", title) if (found := tails.number(word)) and found == word.upper()]
    return names[0] if number in numbers or not numbers and alone and _types_fit(title, kind) else ""


def by_open_data(number: str, lookup: Any) -> Whose:
    """Where neither the register nor the video tells: an aircraft that calls itself by an airline's flight is that airline's, and the public
    photo archive names the airline of those it has pictures of. What is heard meanwhile of one that is no airline's goes no further."""
    heard, _ = lookup.skies.one(number)
    if heard is not None and not heard.shown:
        return Whose(private=True)
    if heard is not None and heard.public:
        name = lookup.skies.company(heard.call) if AIRLINE.fullmatch(heard.call) else ""
        if name or heard.flags & MILITARY:
            return Whose(name or "an air force", CALLS)
    try:
        photos = lookup._web(f"https://api.planespotters.net/pub/photos/reg/{quote(number)}")["photos"]
        names = [next(iter(tails.airlines_in(_of_the_page(str(photo.get("link", "")), number))), "") for photo in photos[:3]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Whose()
    return Whose(names[0], PHOTOS) if names and names[0] and all(name == names[0] for name in names) else Whose()


def _of_the_page(link: str, number: str) -> str:
    """The words in the address of a picture's page: ".../photo/123/g-abcd-some-airways-airbus-a320" says "Some Airways Airbus A320"."""
    slug = link.split("?")[0].rstrip("/").rsplit("/", 1)[-1].lower()
    mark = number.lower()
    return slug[len(mark):].replace("-", " ").strip().title() if slug.startswith(mark + "-") else ""


# -- where it is
@dataclass
class Traffic:
    """What is in the air around a place: the same airline's first."""

    place: Place
    flying: list[Aloft] = field(default_factory=list)
    same: int = 0                   # so many of them, the first ones, are the airline's
    answered: bool = False
    airline: str = ""

    def words(self) -> str:
        if not self.answered:
            return NO_ANSWER
        if not self.flying:
            return f"nothing is heard within {AROUND_KM} km of {self.place.name}"
        return f"{len(self.flying)} in the air within {AROUND_KM} km of {self.place.name}" + (f", {self.same} of them {self.airline}" if self.same else "")

    def spots(self) -> list[dict[str, Any]]:
        """The place, and every aircraft by its call sign when it is an airline's, by its type when it may be anybody's."""
        def label(one: Aloft) -> str:
            high = "" if one.feet is None else f" · {one.feet:,.0f} ft"
            return f"{one.call if one.public else called(one.kind) or 'aircraft'}{high}"
        return [{"lat": self.place.lat, "lon": self.place.lon, "label": self.place.name, "sort": "place"},
                *({"lat": one.lat, "lon": one.lon, "label": label(one), "sort": "same" if n < self.same else "other"} for n, one in enumerate(self.flying[:MOST_NEAR]))]

    def rows(self, most: int = 4) -> dict[str, str]:
        known = [one for one in self.flying if one.public][:most]
        here = self.place
        return {one.call: f"{called(one.kind) + ', ' if one.kind else ''}{where(one).split(', ')[0]}, {distance_km(here, _at(one)):.0f} km {heading(here, _at(one))}" for one in known}


def _at(one: Aloft) -> Place:
    return Place("it", lat=one.lat or 0.0, lon=one.lon or 0.0)


def around(place: Place, airline: str, skies: Skies) -> Traffic:
    flying = skies.near(place.lat, place.lon, AROUND_KM)
    codes: dict[str, bool] = {}
    if airline:
        for one in flying:
            if AIRLINE.fullmatch(one.call) and one.call[:3] not in codes and len(codes) < NAMES_ASKED:
                name = skies.company(one.call)
                codes[one.call[:3]] = bool(name) and tails.same_airline(name, airline)
    flying.sort(key=lambda one: not codes.get(one.call[:3], False))         # the order by distance stays within each half
    return Traffic(place, flying, sum(codes.get(one.call[:3], False) for one in flying), bool(getattr(skies, "answered", bool(flying))), airline)


@dataclass
class Now:
    """What one asking gave."""

    words: str = ""                                                     # "9,000 feet, 250 km/h, heading east, over Lyon"
    code: str = ""                                                      # what it calls itself on the air: the globe knows it by that
    spot: Optional[tuple[float, float]] = None
    rows: dict[str, str] = field(default_factory=dict)                  # Flight, From, To
    spots: list[dict[str, Any]] = field(default_factory=list)           # itself, and the two airports
    last: str = ""                                                      # "last heard 3 hours ago, at Lyon"
    sources: list[str] = field(default_factory=list)
    unshown: bool = False

    @property
    def aloft(self) -> bool:
        return self.spot is not None


def follow(number: str, lookup: Any, registered: bool) -> Now:
    """Where an airline's aircraft is at this moment. Only for one that may be followed: ``whose`` tells. ``registered``: the register knows it."""
    found = Found(number, "aircraft", number)
    if registered:
        found = lookup.aircraft(number) or found
    else:
        heard, answered = lookup.skies.one(number)
        found.facts["Now"] = where(heard) if heard is not None and heard.shown else UNSHOWN if heard is not None else NOT_HEARD if answered else NO_ANSWER
        if heard is not None and heard.shown:
            found.code = heard.hex
            if heard.lat is not None and heard.lon is not None:
                found.spots = [{"lat": heard.lat, "lon": heard.lon, "label": number}]
            if heard.who:
                found.sources.append(heard.who)
            if AIRLINE.fullmatch(heard.call):
                found.facts["Flight"] = heard.call
                try:
                    lookup._route_into(found, heard.call)
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    pass
                if off_route(found.spots):
                    found.spots = found.spots[:1]
                    for label in ("From", "To"):
                        found.facts.pop(label, None)
    out = Now(found.facts.get("Now", ""), found.code, rows={label: found.facts[label] for label in ("Flight", "From", "To") if found.facts.get(label)}, sources=list(found.sources), unshown=found.facts.get("Now") == UNSHOWN)
    out.spot = next(((s["lat"], s["lon"]) for s in found.spots if s.get("label") == number), None)
    if out.spot is not None:
        out.spots = found.spots[:3]
    elif not out.unshown and out.code and (last := lookup.skies.last(out.code)) is not None:
        out.last = last.words()
        out.sources.append(last.who)
    return out


# -- for a piece of lettering
def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if piece.plate or piece.on and piece.on.lower().split()[-1] not in FLIES:
        return None
    lines = piece.lines or (piece.text,)
    aloft = bool(piece.on)
    about = " ".join((*lines, *piece.beside, piece.title))
    flying = aloft or bool(_FLYING.search(about)) or any(designators(line) for line in (*lines, *piece.beside))
    if number := _number(piece, aloft, flying):
        return _tail(number, piece, tools)
    if flying and (call := tails.flight(piece.text)) and (aloft or re.sub(r"\s", "", piece.text.upper()) == call or _FLYING.search(" ".join(lines))):
        return _flight(call, tools)
    if name := _airline(piece, lines, aloft):
        return _company(name, piece, tools)
    return None


def _number(piece: Piece, aloft: bool, flying: bool) -> str:
    """Off an aircraft only what is exactly such a number is taken for one, and one without a dash only where flying is spoken of."""
    found = tails.number(piece.text)
    if not found or aloft:
        return found
    exact = any(word.strip("(),.;:").upper() == found for word in piece.text.split())
    return found if exact and piece.score >= 0.8 and tails.state(found) and flying else ""


def _airline(piece: Piece, lines: Sequence[str], aloft: bool) -> str:
    names = tails.airlines_in("\n".join(lines)) or [name for line in lines if (name := tails.airline(line))]
    if not names:
        return ""
    # By itself "Some Air" may be a shop: with an aircraft's type or number beside it, or "Airlines" in the name, it is none.
    told = aloft or any(designators(text) or tails.number(text) for text in (*lines, *piece.beside))
    return names[0] if told or re.search(r"air ?lines?|airways", names[0], re.IGNORECASE) else ""


def _place(piece: Piece) -> Optional[Place]:
    return Place(piece.town or "the place in the video", piece.country, lat=piece.spot[0], lon=piece.spot[1]) if piece.spot is not None else None


def _tell_around(out: Finding, place: Optional[Place], airline: str, lookup: Any) -> None:
    """Live traffic around the place in the video, for what is not in the air itself."""
    if place is None:
        return
    near = around(place, airline, lookup.skies)
    out.line = f"{out.line} {near.words()[:1].upper()}{near.words()[1:]}.".strip()
    if near.answered:
        out.spots = [{key: spot[key] for key in ("lat", "lon", "label")} for spot in near.spots()]
        out.sources += [near.flying[0].who] if near.flying and near.flying[0].who not in out.sources else []
        out.links.append(("Live map of the place", f"https://globe.adsb.lol/?lat={place.lat:.3f}&lon={place.lon:.3f}&zoom=9"))


def _tail(number: str, piece: Piece, tools: Tools) -> Finding:
    out = Finding("Tail number", number)
    state = tails.state(number)
    out.rows = {"Registered in": state} if state else {}
    if tools.lookup is None or not tools.online:
        return out
    lookup = tools.lookup
    register = lookup.aircraft(number)
    facts = register.facts if register is not None else {}
    beside = "\n".join(text for text in (*(piece.lines or (piece.text,)), *piece.beside) if text)
    painted = next(iter(tails.airlines_in(beside)), "") or next((name for text in piece.beside if (name := tails.airline(text))), "")
    who = whose(facts, painted=painted if piece.on else "", caption=painted, title=titled(number, facts.get("Type", ""), piece.title))
    if not who and not who.private:
        who = by_open_data(number, lookup)
    rows = {"Type": facts.get("Type", "")}
    if who.private:
        out.rows = {label: value for label, value in {**rows, **out.rows, "Now": facts.get("Now", "") if facts.get("Now", "").startswith("not followed") else "not followed: it is no airline's"}.items() if value}
        out.sources, out.kept = list(register.sources) if register is not None else [], False         # and it is put down nowhere
        return out
    if not who:
        out.rows = {label: value for label, value in {**rows, **out.rows, "Now": "I don't know whose it is, so I don't follow it"}.items() if value}
        return out
    now = follow(number, lookup, who.by == REGISTER)
    if now.unshown:
        out.rows, out.kept = {**out.rows, "Now": UNSHOWN}, False
        return out
    rows |= {"Flies for" if who.by != REGISTER else "Owner": who.name, **({"Registered in": out.rows["Registered in"]} if state else {}), "Now": now.words}
    out.rows = {label: value for label, value in rows.items() if value}
    out.sources = list(dict.fromkeys([*(register.sources if register is not None else []), *now.sources]))
    if who.by != REGISTER:
        out.ties.append(f"that {who.name} flies it is from {who.by}")
    if now.code:
        out.links.append(("Follow it", f"https://globe.adsb.lol/?icao={now.code}"))
    if now.aloft:
        out.spots = [dict(spot) for spot in now.spots]
        flight, origin, goal = (now.rows.get(label, "") for label in ("Flight", "From", "To"))
        out.line = (f"Flight {flight}" if flight else "") + (f", from {origin} to {goal}" if flight and origin and goal else "") + ("." if flight else "")
    else:
        out.line = f"{now.last[:1].upper()}{now.last[1:]}." if now.last else ""
        _tell_around(out, _place(piece), who.name, lookup)
    return out


def _flight(call: str, tools: Tools) -> Finding:
    carrier = next((name for name, code in tails.AIRLINES.items() if code == call[:2]), "")
    out = Finding("Flight number", call, rows={"Airline": carrier} if carrier else {})
    if tools.lookup is None or not tools.online:
        return out
    found = tools.lookup.flight(call)
    out.rows |= {label: found.facts[label] for label in ("From", "To", "Now") if found.facts.get(label)}
    out.spots, out.links, out.sources = [dict(spot) for spot in found.spots[:3]], list(found.links), list(dict.fromkeys(found.sources))
    return out


def _company(name: str, piece: Piece, tools: Tools) -> Finding:
    out = Finding("Airline", name)
    kind = next((text for text in (*piece.lines, piece.text, *piece.beside, piece.carrier_is) if designators(text)), "")
    if codes := designators(kind):
        out.rows["Aircraft"] = called(codes[0])
    if code := next((code for known, code in tails.AIRLINES.items() if known == name or tails.same_airline(known, name)), ""):
        out.rows["Its flights"] = f"{code} and a number"
    if tools.lookup is None or not tools.online:
        return out
    about = tools.lookup.about(name, "", news=False)
    if re.search(r"\bair(?:line|ways|craft)s?\b|\bcarrier\b", f"{about.line} {about.text[:400]}", re.IGNORECASE) and tails.same_airline(re.sub(r"\(.*?\)", "", about.title), name):
        out.line = (re.split(r"(?<=[.!?])\s", about.text.strip(), maxsplit=1)[0] if about.text else about.line)[:240]
        out.sources = list(about.sources)
        if about.page.startswith("https://"):
            out.links.append((f"About {name}"[:40], about.page))
    _tell_around(out, _place(piece), name, tools.lookup)
    return out


__all__ = ["Last", "Now", "Traffic", "Whose", "around", "by_open_data", "caption_for", "follow", "look", "titled", "whose"]
