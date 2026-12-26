"""A trip out of what is known: where to, in which order, how one gets from one place to the next,
the days, and whether it all fits. Then the pages where it is booked.

What was read and what is on the schedule come first; nothing is invented to fill a day. How long a
way takes is worked out from the distance and is said to be about that. The pages are the ones the
person's own documents name, else a search with the places and dates filled in. Nothing here opens
anything, and nothing here books: that stays with the person.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from .agenda import Agenda, Event
from .places import Place, country_name, distance_km, far, find, look_up
from .workspace import Item, Shelf

KINDS = ("flights", "trains", "roads", "hotels")
#: Where trains join up the cities. Elsewhere the way by land is a road.
RAIL = set("AT AU BE BG BY CA CH CN CZ DE DK EE EG ES FI FR GB GR HR HU ID IE IN IT JP KR KZ LT LU LV MA MY NL NO NZ PL PT RO RS RU SE SI SK TH TN TR TW UA US UZ VN ZA".split())
_PAGE = {
    "hotels": re.compile(r"hotel|hostel|\binns?\b|booking\.com|airbnb|\bstay|ryokan|accommodation", re.IGNORECASE),
    "trains": re.compile(r"train|\brail|railway|eurostar|amtrak|shinkansen|bahn|sncf", re.IGNORECASE),
    "flights": re.compile(r"flight|airline|airways|boarding|\bfly\b", re.IGNORECASE),
}
_FLIES = re.compile(r"\b(?:flights?|fly(?:ing)?|plane)\b", re.IGNORECASE)
_LEAVES = re.compile(r"\b(?:flights?|fly(?:ing)?|plane|train|bus|ferry|drive)\b", re.IGNORECASE)
FLY_FROM_KM = 700
NEAR_KM = 30                     # this close, it is the same stop


@dataclass
class Stop:
    place: Place
    events: list[Event] = field(default_factory=list)
    arrive: Optional[date] = None
    leave: Optional[date] = None

    @property
    def nights(self) -> int:
        return max(0, (self.leave - self.arrive).days) if self.arrive and self.leave else 0


@dataclass
class Leg:
    start: Place
    end: Place
    km: float
    mode: str                               # flight or train
    hours: float
    departs: Optional[datetime] = None      # each in the time of its own place
    lands: Optional[datetime] = None
    event: Optional[Event] = None

    @property
    def line(self) -> str:
        return f"{ {'flight': 'Fly', 'drive': 'Drive'}.get(self.mode, 'Train')} {self.start.short} to {self.end.short}"

    @property
    def about(self) -> str:
        return f"about {_hours(self.hours)}"


@dataclass
class Clash:
    """Something that cannot be, as planned."""

    leg: Leg
    event: Event
    text: str
    fix: str = ""


@dataclass
class Trip:
    title: str
    home: Optional[Place]
    stops: list[Stop]
    legs: list[Leg]
    clashes: list[Clash]
    pages: dict[str, Item]

    @property
    def first(self) -> Optional[date]:
        return min((s.arrive for s in self.stops if s.arrive), default=None)

    def days(self) -> list[tuple[str, str, str]]:
        """When, what, and ``leg``, ``event``, ``clash`` or ``night``; in order."""
        rows: list[tuple[datetime, int, str, str, str]] = []
        bad = {c.event.id for c in self.clashes}
        for leg in self.legs:
            if leg.departs:
                rows.append((leg.departs, 1, f"{leg.departs:%d %b %H:%M}", f"{leg.line}  ·  {far(leg.km)}, {leg.about}", "leg"))
            if leg.lands and leg.departs and (leg.lands.date() != leg.departs.date() or leg.mode == "flight"):
                rows.append((leg.lands, 0, f"{leg.lands:%d %b %H:%M}", f"Land in {leg.end.short}, about then", "leg"))
        riding = {leg.event.id for leg in self.legs if leg.event}
        for stop in self.stops:
            for event in stop.events:
                if event.id in riding:
                    continue
                at = event.start.replace(tzinfo=None)
                rows.append((at, 2, f"{at:%d %b}" if event.all_day else f"{at:%d %b %H:%M}", event.title if stop.place.short in event.title else f"{event.title}  ·  {stop.place.short}", "clash" if event.id in bad else "event"))
            if stop.nights:
                rows.append((datetime.combine(stop.arrive, datetime.max.time()), 3, f"{stop.arrive:%d %b}", f"{stop.nights} night{'s' if stop.nights > 1 else ''} in {stop.place.short}", "night"))
        return [(when.lstrip("0"), what, kind) for _, _, when, what, kind in sorted(rows, key=lambda row: row[:2])]


def _hours(hours: float) -> str:
    return f"{hours:g} hour" + ("" if hours == 1 else "s")


def leg_between(a: Place, b: Place, fly: bool = False) -> Leg:
    """By air when it is far, or over a border and not next door; else by rail where there is one, or by road."""
    km = distance_km(a, b)
    air = fly or km > FLY_FROM_KM or (a.country != b.country and km > 450)
    # An airliner at 850 km/h with half an hour to climb and come down; a train at 150 on a line a quarter longer than the way of the crow.
    # Where there is no rail the roads are slow too, and into a park they are tracks: 40 for each kilometre of the crow's.
    rail = a.country in RAIL and b.country in RAIL and not any(re.search(r"national park|game reserve|crater|safari", p.name, re.IGNORECASE) for p in (a, b))
    hours = km / 850 + 0.5 if air else km * 1.25 / 150 if rail else km / 40
    return Leg(a, b, km, "flight" if air else "train" if rail else "drive", max(1.0 if air else 0.5, round(hours * 2) / 2))


def _plain(when: datetime) -> datetime:
    return when.replace(tzinfo=None)


def _arrival(leg: Leg, departs: datetime) -> datetime:
    """In the clock of where it ends."""
    lands = departs + timedelta(hours=leg.hours)
    if leg.start.zone and leg.end.zone:
        try:
            lands = (departs.replace(tzinfo=ZoneInfo(leg.start.zone)) + timedelta(0)).astimezone(ZoneInfo("UTC")) + timedelta(hours=leg.hours)
            lands = lands.astimezone(ZoneInfo(leg.end.zone)).replace(tzinfo=None)
        except (KeyError, ValueError, OSError):
            pass
    minutes = 5 * round(lands.minute / 5)
    return lands.replace(minute=0, second=0) + timedelta(minutes=minutes)


def _where(event: Event) -> Optional[Place]:
    return next(iter(find(event.where, 1) or find(event.title, 1)), None) or (look_up(event.where) if event.where else None)


def _country_in(words: str) -> str:
    from .places import _countries
    low = f" {words.lower()} "
    return next((code for code, name in _countries().items() if len(name) > 3 and f" {name.lower()} " in low), "")


_FILLER = re.compile(r"\b(?:trip|journey|holiday|vacation|visit|weekend|itinerary|travels?|week|to|in|for|my|our|the|an?|of|next|coming|upcoming)\b", re.IGNORECASE)


def _asked(words: str) -> list[Place]:
    """The places a request names: "to Lisbon and Porto", "Kyoto trip"."""
    found = [p for p in find(f"to {words}", 6)]
    for piece in re.split(r",|\band\b|\bthen\b|\bvia\b", _FILLER.sub(" ", words)):
        piece = " ".join(piece.split())
        place = look_up(piece) if len(piece) > 2 and not _country_in(piece) else None
        if place and place.key not in {p.key for p in found}:
            found.append(place)
    return found


def plan_trip(words: str, agenda: Agenda, shelf: Shelf, home: Optional[Place] = None, *, days: int = 200) -> Optional[Trip]:
    """The trip these words mean, or None when nothing says where to."""
    asked, country = _asked(words), _country_in(words)
    placed = [(event, place) for event in agenda.coming(days) if (place := _where(event)) and not (home and distance_km(home, place) < NEAR_KM)]
    anchor = next((e for e, p in placed if any(distance_km(p, a) < NEAR_KM for a in asked) or (country and p.country == country)), None)
    if anchor is None and not asked and not country and placed and not _FILLER.sub(" ", words).strip():
        anchor = placed[0][0]       # "plan my trip": the next one
    if anchor is None and not asked and not country:      # "the safari trip": what she read under that name
        words_left = re.findall(r"\w{4,}", _FILLER.sub(" ", words).lower())
        anchor = next((e for e, _ in placed if any(re.search(rf"\b{re.escape(word)}", f"{e.origin} {e.title}".lower()) for word in words_left)), None)
    if anchor is None and not asked:
        return None
    stops: list[Stop] = []
    if anchor:
        # What is on within two weeks of it and never more than five days from the next belongs to it.
        near = sorted((pair for pair in placed if abs((pair[0].start - anchor.start).days) <= 14), key=lambda pair: pair[0].start)
        at = next(i for i, (e, _) in enumerate(near) if e.id == anchor.id)
        low = high = at
        while low > 0 and (near[low][0].start - near[low - 1][0].start).days <= 5:
            low -= 1
        while high + 1 < len(near) and (near[high + 1][0].start - near[high][0].start).days <= 5:
            high += 1
        for event, place in near[low:high + 1]:
            if stops and distance_km(stops[-1].place, place) < NEAR_KM:
                stops[-1].events.append(event)
            else:
                stops.append(Stop(place, [event]))
    for place in asked:
        if not any(distance_km(stop.place, place) < NEAR_KM for stop in stops):
            stops.append(Stop(place))
    legs, clashes = _ways(stops, home)
    names = [stop.place.short for stop in stops]
    title = f"Trip to {country_name(country)}" if country else f"Trip to {' and '.join([', '.join(names[:-1]), names[-1]] if len(names) > 1 else names)}"
    trip = Trip(title, home, stops, legs, clashes, {})
    trip.pages = _pages(trip, shelf)
    return trip


def _ways(stops: list[Stop], home: Optional[Place]) -> tuple[list[Leg], list[Clash]]:
    legs, clashes, at = [], [], home
    lands = re.compile(r"\b(?:lands?|landing|arriv\w+)\b", re.IGNORECASE)
    here: Optional[datetime] = None         # from when on one is where one is, in that place's time
    for number, stop in enumerate(stops):
        riding = next((e for e in stop.events if _LEAVES.search(e.title) and not lands.search(e.title) and not e.all_day), None)
        if at is not None:
            leg = leg_between(at, stop.place, bool(riding and _FLIES.search(riding.title)))
            if riding:
                leg.event, leg.departs = riding, _plain(riding.start)
                leg.lands = _arrival(leg, leg.departs)
            elif here is not None:
                # Not said when: as soon as one can, which tells whether it can be done at all.
                leg.lands = _arrival(leg, here + timedelta(hours=1))
            legs.append(leg)
            others = [e for e in stop.events if e is not riding and not e.all_day]
            for event in others:
                if leg.lands and leg.lands > _plain(event.start):
                    way = legs[-2] if not riding and len(legs) > 1 and legs[-2].lands else leg
                    if way.lands and way.lands > _plain(event.start):
                        text = f"You land in {way.end.short} at about {way.lands:%H:%M} on {way.lands.day} {way.lands:%B}, but {_lower(event.title)} in {stop.place.short} is at {event.start:%H:%M}{' that day' if way.lands.date() == event.start.date() else f' on {event.start.day} {event.start:%B}'}"
                    else:
                        text = f"From {leg.start.short} you reach {stop.place.short} at about {leg.lands:%H:%M}, but {_lower(event.title)} is at {event.start:%H:%M}"
                    # A day earlier or two would do, when the way itself is what is late.
                    late = leg.lands - _plain(event.start)
                    sooner = late.days + (1 if late > timedelta(days=late.days) else 0)
                    fix = ""
                    if way.departs and sooner <= 3:
                        day = way.departs - timedelta(days=sooner)
                        fix = f"Leaving on {day.day} {day:%B} instead would fit."
                    clashes.append(Clash(way, event, text + ".", fix))
        firm = [_plain(e.start) for e in stop.events if e is not riding]
        landed = legs[-1].lands if legs and riding else None
        stop.arrive = landed.date() if landed else min(firm).date() if firm else None
        here = max([t for t in (landed, *firm) if t], default=None)
        at = stop.place
    for stop, after in zip(stops, stops[1:]):
        if stop.arrive and after.arrive:
            stop.leave = max(stop.arrive, after.arrive)
    if stops and stops[-1].arrive:          # when one goes home is not known: one night after the last thing
        last = max([_plain(e.start).date() for e in stops[-1].events] + [stops[-1].arrive])
        stops[-1].leave = max([last + timedelta(days=1), *(_plain(e.end).date() for e in stops[-1].events if e.end)])
    for leg in legs:
        if leg.event is None:
            leg.lands = None                # was only a check, not a plan
    return legs, clashes


def _lower(title: str) -> str:
    return title if title[1:2].isupper() else title[:1].lower() + title[1:]


# -- the pages --------------------------------------------------------------------------------------------------
def search_page(kind: str, start: Optional[Place], end: Place, on: Optional[date] = None, until: Optional[date] = None) -> str:
    """A search with what is known filled in. Whoever runs it sees the places and the dates."""
    name = f"{re.sub(r' *[(][A-Z]{3}[)]$', '', end.name)}, {country_name(end.country)}".rstrip(", ")
    if kind == "hotels":
        query = {"ss": name}
        if on:
            query |= {"checkin": on.isoformat(), "checkout": (until if until and until > on else on + timedelta(days=1)).isoformat()}
        return f"https://www.booking.com/searchresults.html?{urlencode(query)}"
    if kind == "flights":
        words = f"Flights {f'from {start.short} ' if start else ''}to {end.short}" + (f" on {on.isoformat()}" if on else "")
        return f"https://www.google.com/travel/flights?q={quote(words)}"
    query = {"api": "1", "destination": name, "travelmode": "driving" if kind == "roads" else "transit"} | ({"origin": f"{start.name}, {country_name(start.country)}".rstrip(", ")} if start else {})
    return f"https://www.google.com/maps/dir/?{urlencode(query)}"


def _pages(trip: Trip, shelf: Shelf) -> dict[str, Item]:
    out: dict[str, Item] = {}
    origins = list(dict.fromkeys(e.origin for stop in trip.stops for e in stop.events if e.origin))
    for origin in origins:
        for what in shelf.get(origin):
            if re.match(r"https?://", what, re.IGNORECASE):
                kind = next((kind for kind, pattern in _PAGE.items() if pattern.search(what)), "")
                if kind and kind not in out:
                    out[kind] = Item(what, origin)
    for leg in trip.legs:
        kind = {"flight": "flights", "drive": "roads"}.get(leg.mode, "trains")
        if kind not in out:
            out[kind] = Item(search_page(kind, leg.start, leg.end, leg.departs.date() if leg.departs else next((s.arrive for s in trip.stops if s.place is leg.end), None)), "a search")
    if trip.stops and "hotels" not in out:
        stay = max(trip.stops, key=lambda s: (s.nights, bool(s.arrive)))
        out["hotels"] = Item(search_page("hotels", None, stay.place, stay.arrive, stay.leave), "a search")
    return {kind: out[kind] for kind in KINDS if kind in out}
