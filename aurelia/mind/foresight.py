"""Windows nobody asked for, when they help: a map for a place, the day around a date, what a task needs.

Each answer is a ``Showing``: the scene, what is said while it stands there, and which key each
sentence is about, so the HUD points at a pin while it speaks of it. Whether to show it at all is
decided here too. A thing is brought up once, not again for a while, and never again in a session
once the person has put it away.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Optional

from ..spatial.storyteller import Story
from .agenda import Agenda, Event
from .braid import Braid
from .lookup import brief
from .places import Atlas, Place, Sighting, distance_km, far, find, heading, hours_apart, nearest
from .trip import Trip, plan_trip
from .understanding import Attention
from .workspace import Plan, Shelf, Workspaces

EVERY_S = 9.0            # two windows never come closer together than this
AGAIN_S = 1800.0         # the same one not sooner than this
MAP, DAY, PLAN, ASKED = "aurelia-map", "aurelia-agenda", "aurelia-plan", "aurelia-shown"


@dataclass
class Showing:
    key: str                                  # what it is about, to know it again
    scene: dict[str, Any]
    kind: str = ""                            # map, day, plan
    said: list[str] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    event: Optional[Event] = None
    plan: Optional[Plan] = None
    trip: Optional[Trip] = None

    @property
    def story(self) -> str:
        return self.scene["storyline_id"]


def _quote(text: str, most: int = 90) -> str:
    text = " ".join(text.split())
    return f"“{text if len(text) <= most else text[:most].rsplit(' ', 1)[0] + '…'}”"


class Foresight:
    def __init__(self, braid: Braid, agenda: Agenda, workspaces: Workspaces, *, now: Callable[[], float] = time.monotonic) -> None:
        self.braid, self.agenda, self.workspaces = braid, agenda, workspaces
        self.atlas, self.shelf = Atlas(), Shelf()
        self.on = True
        self.streets = False              # street maps are allowed; else the card offers them
        self._now = now
        self._shown: dict[str, float] = {}
        self._unwanted: set[str] = set()
        self._last = -1e9
        self._told: set[str] = set()      # dates that came up with a map
        self._waiting: list[Event] = []   # dates that were read and not yet shown

    # -- when -----------------------------------------------------------------------------------------
    def may(self, key: str) -> bool:
        now = self._now()
        return self.on and key not in self._unwanted and now - self._last >= EVERY_S and now - self._shown.get(key, -1e9) >= AGAIN_S

    def ready(self) -> bool:
        """Whether a window may come up now at all."""
        return self.on and self._now() - self._last >= EVERY_S

    def was_shown(self, showing: Showing) -> None:
        self._last = self._shown[showing.key] = self._now()

    def put_away(self, key: str) -> None:
        """The person closed it: it does not come back by itself."""
        self._unwanted.add(key)

    # -- reading along ----------------------------------------------------------------------------------
    def read(self, attention: Attention, title: str = "") -> Optional[Showing]:
        """The person rested on this. Remembers what it names, and gives a window if one would help."""
        subject, text = attention.subject, attention.text or attention.sentence or attention.thing
        if not subject or not text:
            return None
        self.shelf.put(subject, text, title)
        self.atlas.add(subject, text)
        self._waiting = [*self._waiting, *self.agenda.see(text, subject)][-20:]
        close = attention.sentence or (attention.thing if attention.kind in ("word", "link", "line") else "")
        # What is right under the reticle comes first, and what the page as a whole names after it.
        places = find(close, 3, text) if close else []
        places = [self._as_read(p, subject) for p in places] or [s.place for s in self._in(subject)]
        if places and self.may(f"map|{places[0].key}"):
            return self.map(places[0], subject, [p for p in places[1:3]])
        # A date is brought up where it is read: on its own line at once, else once nothing else is new here.
        near = [e for e in self._waiting if e.origin == subject]
        near.sort(key=lambda e: not (e.title.lower() in close.lower()))
        for event in near:
            if self.may(f"day|{event.id}"):
                self._waiting.remove(event)
                return self.day(event)
        return None

    def _in(self, subject: str) -> list[Sighting]:
        return [s for sightings in self.atlas.seen.values() for s in sightings if s.subject == subject]

    def _as_read(self, place: Place, subject: str) -> Place:
        """The same place with its street, where the text gave one."""
        return next((s.place for s in self.atlas.seen.get(place.key, ()) if s.subject == subject), place)

    def related(self, subject: str) -> dict[str, str]:
        """The documents this one is tied to on the storyboard, and by what."""
        out: dict[str, str] = {}
        with self.braid._lock:
            mine = next((t.id for t in self.braid.threads.values() if t.name == subject), None)
            for crossing in self.braid.crossings:
                if crossing.a != crossing.b and mine in (crossing.a, crossing.b):
                    out.setdefault(self.braid.name(crossing.b if crossing.a == mine else crossing.a), crossing.about)
        return out

    # -- a map --------------------------------------------------------------------------------------------
    def map(self, place: Place, subject: str = "", along: Iterable[Place] = (), *, story: str = MAP, way: bool = False) -> Showing:
        """``way``: it is the way from this place to the next that was asked for."""
        ties = self.related(subject) if subject else {}
        others = [Sighting(p, subject) for p in along if p.key != place.key]
        others += [s for s in self.atlas.others(place, subject, ties) if s.place.key not in {o.place.key for o in others}]
        near = nearest(round(place.lat, 4), round(place.lon, 4)) if not place.country else None
        if near:    # bare coordinates: what is there
            place = replace(place, zone=near.zone)
        home = self.atlas.home
        if way:
            others = [s for s in others if s.place in along]
        elif home and home.key != place.key and home.key not in {o.place.key for o in others}:
            others.insert(0, Sighting(home, "home"))   # how far it is from here is the first thing one asks
        others = others[:5]
        pins = [{"id": "p0", "label": place.street or place.short, "lat": place.lat, "lon": place.lon, "severity": "warning"}]
        routes, facts = [], {}
        zone = place.clock()
        here = home or next((o.place for o in others), None)
        if zone:
            facts["Local time"] = f"{zone:%H:%M}, {zone:%A}"
        for number, other in enumerate(others, 1):
            km = distance_km(place, other.place)
            pins.append({"id": f"p{number}", "label": "Home" if other.subject == "home" else other.place.short, "lat": other.place.lat, "lon": other.place.lon, "severity": "info"})
            if km > 1:
                routes.append({"from_pin": "p0", "to_pin": f"p{number}", "label": far(km)})
            facts[f"From {other.place.short}"[:60]] = far(km)
        said: list[tuple[str, str]] = []
        where = f" is in {place.where}" if place.where else " is here"
        first = f"{place.name}{where}"
        gap = hours_apart(here, place) if here else None
        if zone and gap:
            first += f", where it is {zone:%H:%M} now"
        if near:
            off = distance_km(near, place)
            first = f"That is in {near.full}" if off < 12 else f"That is {far(off)} {heading(near, place)} of {near.full}"
            facts["Nearest city"] = near.full
            if zone and gap:
                first += f", where it is {zone:%H:%M} now"
        if way and others:
            end = others[0].place
            km, there = distance_km(place, end), end.clock()
            first = f"{place.short} to {end.short} is {far(km)}" + (f", about {_flight(km)} in the air" if km > 250 else "")
            facts["In the air"] = f"about {_flight(km)}"
            said.append((first + ".", "p1"))
            if zone and there and (apart := hours_apart(place, end)):
                facts[f"Time in {end.short}"[:60]] = f"{there:%H:%M}, {there:%A}"
                said.append((f"It is {zone:%H:%M} {_at(place)} and {there:%H:%M} {_at(end)}, {_hours(abs(apart))} {'ahead' if apart > 0 else 'behind'}.", "p1"))
        else:
            said.append((first + ".", "p0"))
        named = [o for o in others if not re.fullmatch(r"-?\d+(\.\d+)?, ?-?\d+(\.\d+)?", o.place.short.strip())]      # a spot that has no name is nothing to measure from aloud
        for number, other in enumerate([] if way else named[:2], 1):
            km = distance_km(place, other.place)
            # On the far side of the world the way there begins in a direction that says nothing: Anchorage is not north of Oslo.
            line = f"It is {far(km)} {heading(other.place, place) + ' of' if km < 5000 else 'from'} {other.place.short}" if km > 1 else f"{other.place.name} is right there"
            if other.subject == "home":
                line = f"From home it is {far(km)}" + (f" {heading(other.place, place)}" if km < 5000 else "")
            elif other.subject and other.subject != subject:
                about = ties.get(other.subject)
                line += f", which {other.subject} names" + (f"; both are about {about}" if about and about != other.place.name else "")
            said.append((line + ".", f"p{number}"))
        there = next((e for e in self.agenda.coming(60) if place.name.lower() in f"{e.where} {e.title}".lower()), None)
        if there:
            self._told.add(there.id)
            facts["You are there for"] = f"{there.title}, {there.when(self.agenda._now())}"[:300]
            said.append((f"{there.title} is {there.when(self.agenda._now())}." if there.source != "seen" else f"{there.title} {there.when(self.agenda._now())}, says {brief(there.origin)}.", "p0"))
        read = next((s.sentence for s in self.atlas.seen.get(place.key, ()) if s.subject == subject and s.sentence), "")
        if read:
            facts["Read here"] = f"{subject}: {read}"[:300]
        made = Story(story, f"{place.short}" + (f" and {others[0].place.short}" if others else ""), ttl_seconds=150)
        made.card("map", "map_pin", place.short, {"pins": pins, "region": place.full[:200], **({"routes": routes} if routes else {})}, slot="primary_left")
        if facts:
            made.entity("about", place.short, "generic", place.full[:120], facts, slot="secondary_right", severity="info")
        actions = {"browse": "In the browser"}
        if not self.streets:
            actions = {"streets": "Show streets", **actions}
        if others:
            actions["way"] = "Directions"
        made.actions("do", "Map", actions, primary="streets" if not self.streets else "browse",
                     prompt="" if self.streets else "For streets, OpenStreetMap sees the area you look at.")
        for sentence, pin in said:
            made.say(sentence, "map", pin)
        if subject:
            made.source(subject[:100])
        return Showing(f"map|{place.key}", made.build(), "map", [s for s, _ in said], [place, *(o.place for o in others)])

    # -- a date ---------------------------------------------------------------------------------------------
    def day(self, event: Event) -> Showing:
        """A date that was read, among what else is on then."""
        now = self.agenda._now()
        clashes = self.agenda.clashes(event)
        around = [e for e in self.agenda.coming(60) if abs((e.start.date() - event.start.date()).days) <= (0 if clashes or not event.all_day else 2)]
        around = sorted({e.id: e for e in [*around, event]}.values(), key=lambda e: e.start)[:10]
        rows = [{"id": f"e{n}", "ts": f"{e.start:%a %d}" if e.all_day else f"{e.start:%a %H:%M}", "label": e.title,
                 "severity": "critical" if e in clashes else "warning" if e.id == event.id else "info"} for n, e in enumerate(around)]
        mine = next(f"e{n}" for n, e in enumerate(around) if e.id == event.id)
        story = Story(DAY, event.title, ttl_seconds=120)
        story.timeline("day", f"{event.start:%A %d %B}", rows, slot="primary_left", severity="critical" if clashes else "info")
        story.actions("do", event.title[:120], {"keep": "Keep it", "ready": "Get ready", "no": "Not mine"}, primary="keep")
        there = f" in {event.where.split(',')[0]}" if event.where and event.where.split(",")[0].lower() not in event.title.lower() else ""
        said = [f"{event.title}{there} {event.when(now)}, says {brief(event.origin)}." if event.origin else f"{event.title}{there} is {event.when(now)}."]
        if event.id in self._told:              # when it is, was said with the map
            said = [f"Shall I keep “{event.title}” for you?"]
        story.say(said[0], "day", mine)
        if clashes:
            said.append(f"You already have {clashes[0].title} then.")
            story.say(said[1], "day", next(f"e{n}" for n, e in enumerate(around) if e.id == clashes[0].id))
        elif far := self.agenda.too_far(event):
            other, takes, free = far
            left = "no time at all" if free < 0.25 else f"about {max(1, round(free))} hour{'s' if round(free) > 1 else ''}"
            said.append(f"You cannot keep both that and {other.title}: the way between them takes about {round(takes)} hour{'s' if round(takes) != 1 else ''}, and there is {left}.")
            story.say(said[-1], "day", mine)
        if event.origin:
            story.source(event.origin[:100])
        return Showing(f"day|{event.id}", story.build(), "day", said, event=event)

    def schedule(self, days: float = 7, title: str = "What is coming up") -> Optional[Showing]:
        """The person asked what is on."""
        now = self.agenda._now()
        coming = self.agenda.coming(days)[:14]
        if not coming and days >= 7:            # nothing soon: then what is next, however far ahead
            coming = self.agenda.coming(200)[:14]
        if not coming:
            return None
        story = Story(DAY, title, ttl_seconds=180)
        story.timeline("day", title, [{"id": f"e{n}", "ts": f"{e.start:%a %d}" if e.all_day else f"{e.start:%a %H:%M}", "label": e.title + (f"  ·  {e.where}" if e.where else ""),
                                       "severity": "warning" if e.due else "info"} for n, e in enumerate(coming)], slot="primary_left")
        said = [f"{'Next' if not n else 'Then'}: {e.title}, {e.when(now)}{'' if e.source != 'seen' else f', says {brief(e.origin)}'}." for n, e in enumerate(coming[:3])]
        for n, sentence in enumerate(said):
            story.say(sentence, "day", f"e{n}")
        return Showing("schedule", story.build(), "day", said)

    # -- a trip ------------------------------------------------------------------------------------------------
    def trip(self, words: str) -> Optional[Showing]:
        """The days, the way there, what does not fit, and the pages where it is booked."""
        trip = plan_trip(words, self.agenda, self.shelf, self.atlas.home)
        if trip is None:
            return None
        story = Story(PLAN, trip.title[:120], ttl_seconds=900)
        days = trip.days()[:14]
        tone = {"clash": "critical", "leg": "warning"}
        if days:
            story.timeline("plan", "Itinerary", [{"id": f"d{n}", "ts": when, "label": what.partition("  ·  ")[0][:150], "severity": tone.get(kind, "info"),
                                                  **({"entity_ref": more[:90]} if (more := what.partition("  ·  ")[2]) else {})} for n, (when, what, kind) in enumerate(days)],
                           slot="primary_left", severity="critical" if trip.clashes else "info")
        pins, routes = [], []
        if trip.home:
            pins.append({"id": "home", "label": "Home", "lat": trip.home.lat, "lon": trip.home.lon, "severity": "info"})
        pins += [{"id": f"p{n}", "label": stop.place.short, "lat": stop.place.lat, "lon": stop.place.lon, "severity": "warning"} for n, stop in enumerate(trip.stops[:8])]
        spot = {stop.place.key: f"p{n}" for n, stop in enumerate(trip.stops[:8])} | ({trip.home.key: "home"} if trip.home else {})
        for leg in trip.legs:
            if leg.start.key in spot and leg.end.key in spot:
                routes.append({"from_pin": spot[leg.start.key], "to_pin": spot[leg.end.key], "label": far(leg.km)})
        story.card("map", "map_pin", "The way", {"pins": pins, "region": trip.stops[-1].place.full[:200], **({"routes": routes} if routes else {})}, slot="secondary_right")
        names = {"flights": "Flights", "trains": "Trains", "roads": "The road", "hotels": "Hotel"}
        actions = {kind: names[kind] for kind in trip.pages}
        if len(actions) > 1:
            actions = {"pages": f"Open all {len(actions)}", **actions}
        if any(event.source == "seen" for stop in trip.stops for event in stop.events):
            actions["schedule"] = "Keep dates"
        searched = any(page.why == "a search" for page in trip.pages.values())
        story.actions("do", "Book it", actions, primary=next(iter(actions)), prompt="A page you open sees the places and dates. Booking stays with you." if searched else "Booking stays with you.")
        said: list[tuple[str, str, str]] = []
        window = "plan" if days else "map"
        stays = [f"{stop.place.short} for {stop.nights} night{'s' if stop.nights > 1 else ''}" if stop.nights else stop.place.short for stop in trip.stops]
        lead = (f"Your {trip.title[0].lower()}{trip.title[1:]}: {', then '.join(stays)}." if len(stays) > 1 else f"{trip.title}: {stays[0]}.") if trip.first else f"{trip.title}. Tell me the dates and I will fill in the days."
        said.append((lead, window, "d0" if days else "p0"))
        for leg in trip.legs[:2]:
            said.append((f"{ {'flight': 'The flight', 'drive': 'The drive'}.get(leg.mode, 'The train')} from {leg.start.short} to {leg.end.short} takes {leg.about}.", "map", spot.get(leg.end.key, "")))
        for clash in trip.clashes[:1]:
            row = next((f"d{n}" for n, (_, _, kind) in enumerate(days) if kind == "clash"), "")
            said.append((f"One thing does not fit. {clash.text}", "plan", row))
            if clash.fix:
                said.append((clash.fix, "plan", "d0"))
        mine = [kind for kind, page in trip.pages.items() if page.why != "a search"]
        words_for = {"flights": "flight", "trains": "train", "roads": "route", "hotels": "hotel"}
        if mine:
            said.append((f"I have the {' and '.join(words_for[kind] for kind in mine)} page{'s' if len(mine) > 1 else ''} from {trip.pages[mine[0]].why}. Shall I open {'them' if len(mine) > 1 else 'it'}?", "do", ""))
        else:
            said.append(("I can open the pages to book it, with everything filled in.", "do", ""))
        for sentence, where, key in said:
            story.say(sentence, where, key) if key else story.say(sentence, where)
        for origin in dict.fromkeys(e.origin for stop in trip.stops for e in stop.events if e.origin):
            story.source(origin[:100])
        return Showing(f"trip|{trip.title.lower()}", story.build(), "trip", [sentence for sentence, _, _ in said], [stop.place for stop in trip.stops], trip=trip)

    # -- a task -----------------------------------------------------------------------------------------------
    def prepare(self, words: str, event: Optional[Event] = None, stage: str = "") -> Showing:
        """What to have open for a task or an occasion. The person sees each thing before any is opened."""
        now = self.agenda._now()
        if event is None:
            low = set(re.findall(r"\w{4,}", words.lower()))
            coming = self.agenda.coming(21)
            event = next((e for e in coming if low & set(re.findall(r"\w{4,}", e.title.lower()))), None) or next((e for e in coming if low & set(re.findall(r"\w{4,}", e.where.lower()))), None)
        plan = self.workspaces.plan(f"{words} {event.title}" if event else words, self.braid, self.shelf, event)
        plan.title = event.title if event else words[:1].upper() + words[1:]
        rows: dict[str, str] = {}
        if event:
            rows["When"] = event.when(now)
            if event.where:
                rows["Where"] = event.where
        if plan.related:
            rows["You read"] = ", ".join(plan.related)[:300]
        if not plan.items:
            rows["To open"] = "nothing yet"
        story = Story(PLAN, plan.title[:120], ttl_seconds=600)
        if plan.items:
            story.card("plan", "table", f"Ready for {plan.title}"[:120], {"columns": ["To open", "From"], "rows": [[item.name[:200], item.why[:200]] for item in plan.items],
                       "row_keys": [f"i{n}" for n in range(len(plan.items))], "caption": "  ·  ".join(rows[name] for name in ("When", "Where") if name in rows)[:240]}, slot="primary_left")
        else:
            story.entity("plan", f"Ready for {plan.title}"[:120], "generic", plan.title[:120], rows, slot="primary_left", severity="info")
        place = next(iter(find(event.where, 1)), None) if event and event.where else None
        if place:
            pins = [{"id": "p0", "label": place.street or place.short, "lat": place.lat, "lon": place.lon, "severity": "warning"}]
            routes = []
            if self.atlas.home and self.atlas.home.key != place.key:
                home = self.atlas.home
                pins.append({"id": "p1", "label": "Home", "lat": home.lat, "lon": home.lon})
                routes.append({"from_pin": "p1", "to_pin": "p0", "label": far(distance_km(home, place))})
            story.card("map", "map_pin", place.short, {"pins": pins, "region": place.full[:200], **({"routes": routes} if routes else {})}, slot="secondary_right")
        actions = {}
        if plan.items:
            actions["open"] = "Open it" if len(plan.items) == 1 else f"Open these {len(plan.items)}"
        if event and event.due:
            actions["finished"] = "It is done"
        actions["no"] = "Not now"
        story.actions("do", plan.title[:120], actions, primary=next(iter(actions)))
        lead = {"soon": f"{plan.title} starts {_in_words(event, now)}." if event else "", "today": f"{plan.title} is due today."}.get(stage) or f"Here is what I have for {plan.title}."
        said = [lead]
        if plan.items:
            said.append("Shall I open what goes with it?" if stage else f"{len(plan.items)} thing{'s' if len(plan.items) > 1 else ''} to open, if you like.")
        else:
            said.append(f"I know of nothing to open for it. Open what you use, then say: save this as my {plan.kind or 'work'} workspace.")
        for sentence in said:
            story.say(sentence, "plan")
        return Showing(f"plan|{event.id if event else words.lower()}|{stage}", story.build(), "plan", said, [place] if place else [], event, plan)


def _at(place: Place) -> str:
    return f"{'in' if place.short == place.name else 'at'} {place.short}"


def _hours(hours: float) -> str:
    told = f"{hours:g}"
    return f"{told} hour" + ("" if told == "1" else "s")


def _flight(km: float) -> str:
    """How long an airliner takes, to the half hour: at 850 km/h, and half an hour to climb and come down."""
    return _hours(max(1.0, round((km / 850 + 0.5) * 2) / 2))


def _in_words(event: Event, now) -> str:
    minutes = round(event.until(now).total_seconds() / 60)
    return "now" if minutes < 1 else "in a minute" if minutes == 1 else f"in {minutes} minutes"


def moved(event: Event, source: str) -> Event:
    return replace(event, source=source, id=event.id.replace("seen-", f"{source}-", 1))
