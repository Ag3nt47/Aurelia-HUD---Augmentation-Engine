"""The vehicle scan: what the plane trace is for an aircraft, for everything else that drives, sails or runs on rails. A car, a tram,
a bus, a train, a truck, a motorcycle or a boat in a video is scanned, named as closely as its pictures allow, what stands on it is read,
and what is known of it is looked up. A card at the side ticks the steps off as they are done.

One vehicle has the card at a time: the one that is locked on to, or else the one that says most of itself. A number plate is never
looked up, kept or told: the card says at most which country it is from. Whose a vehicle is, is nobody's business here.
"""

from __future__ import annotations

import re
import time
from typing import Any, Optional
from urllib.parse import quote_plus

from PySide6.QtCore import QTimer

from ...mind import lettering, lines, vehicles
from ...mind.commands import Command
from ...mind.lettering import ALOFT, LINE, NUMBER, SAYS, TO
from ...mind.sightings import VEHICLE
from ...spatial.storyteller import Story
from ..research import EVERYDAY
from ..sightings import jpeg
from . import Feature

LARGE = 240                 # pixels: from this length on a vehicle nobody pointed at is worth the card
LARGE_CAR = 420             # and a car, of which there are many and little is to be told
RESTS_S = 1.5               # the pointer has come to rest on a vehicle after so long
STAYS_S = 10.0              # one keeps the card at least so long, unless another is locked on to
UNSEEN_S = 25.0             # and so long after it went by
GONE_S = 6.0
SCANNED_S = 40.0            # what is not known by then will not be
NOT_TOLD = {"Plate", "Colour", "Number plate", LINE, NUMBER, TO, SAYS}      # said in a step of their own, or not at all
RUNS = {"tram", "bus", "train"}
#: What the encyclopedia says of a company that runs ships, trains or buses.
_CARRIES = re.compile(r"\b(?:rail\w*|ferr\w+|shipping|cruise|transport\w*|tram\w*|bus|line|locomotive\w*|operator|compan\w+)\b", re.IGNORECASE)
BADGES = {"BVG": "Berliner Verkehrsbetriebe", "RATP": "RATP", "TfL": "Transport for London", "SBB": "Swiss Federal Railways", "ÖBB": "Austrian Federal Railways",
          "SNCF": "SNCF", "MTA": "Metropolitan Transportation Authority", "GVB": "GVB"}
_KIND = r"(?:car|tram|streetcar|bus|train|truck|lorry|van|motorcycle|motorbike|boat|ship|ferry|vehicle)"

_ALSO = {"streetcar": "tram", "lorry": "truck", "motorbike": "motorcycle", "ship": "boat", "ferry": "boat"}


class VehicleScan(Feature):
    key = "vehicle"
    title = "Scan every vehicle in a video"
    names = ("vehicle scan", "vehicle scanning")
    orders = (
        ("scan", rf"(?:scan|analy[sz]e|research) (?:the|that|this) ({_KIND[3:]}"),
        ("goes", r"where (?:does|is) (?:the|that|this) (tram|streetcar|bus|train) (?:go|going|run|headed|heading)(?: to)?"),
    )
    prompts = ("I scan the vehicles in videos from now on.", "I leave the vehicles alone.")

    def setup(self) -> None:
        self._turn = 0
        self.one: Any = None                    # the vehicle in her album that has the card
        self._since = self._asked = self._gone = self._shown_at = 0.0
        self._last: Any = None
        self._rests_on: Any = None              # the vehicle under the pointer, and since when
        self._rests_from = 0.0
        self._closed: set[int] = set()          # by the person: these do not come back by themselves
        self._lines: dict[tuple, Optional[lines.Line]] = {}     # what the map said, also that it knew nothing
        self._silent: set[tuple] = set()        # asked, and no answer came: once more in a minute
        self._firms: dict[str, str] = {}
        self._sorts: dict[str, dict[str, str]] = {}
        self._busy: set[Any] = set()
        self.hud.manager.always.add(super().story_id(""))
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._look)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._drop()

    def quieted(self, quiet: bool) -> None:
        self._timer.stop() if quiet else self._timer.start()

    def story_id(self, name: str = "") -> str:
        """A story for each vehicle: what stood about the one before, a map of its line, goes with it."""
        return super().story_id(name or str(self._turn))

    def _change(self, one: Any, now: float) -> None:
        if self.one is not None:
            self.take_back()
        self._turn += 1
        self.one, self._since, self._last, self._asked, self._shown_at = one, now, None, 0.0, 0.0
        self._point()

    def _point(self) -> None:
        """Her reader keeps to the vehicle that has the card, under the newest number it is followed by."""
        self.hud.research.sightings.scanning = max(self.one.keys, key=lambda key: int(key[1:])) if self.one is not None else ""

    # -- which vehicle
    @staticmethod
    def kind(one: Any) -> str:
        return one.kind_now or (one.text.lower().split() or ["car"])[-1]

    def _known(self) -> list:
        album = self.hud.research.sightings.album
        with album.lock:
            return [one for one in album.known(VEHICLE) if one.views and not one.nothing and self.kind(one) not in ALOFT and self.kind(one) in vehicles.KINDS]

    def _locked(self) -> Any:
        number = self.hud.research.follower.tracker.locked
        return next((one for one in self._known() if f"v{number}" in one.keys), None) if number is not None else None

    def _under_pointer(self) -> Any:
        """The vehicle the pointer is on. Nobody has to wait for the lock to see its card."""
        follower = self.hud.research.follower
        if follower._pointer is None or follower.area is None or follower.covered(*follower._pointer()[:2]):
            return None
        on = min((track for track in list(follower.tracker.shown) if not track.lost and follower._is_on(track)), key=lambda track: track.box[2] * track.box[3], default=None)
        return next((one for one in self._known() if f"v{on.number}" in one.keys), None) if on is not None else None

    def _worth(self, one: Any, now: float) -> tuple:
        """What says most of itself, then what there is most to tell of, then the largest."""
        kind, size = self.kind(one), max(one.best.shape[:2])
        there = now - one.last < 4.0
        return (there, bool(one.written.get(LINE)) + bool(one.written.get(NUMBER)) + bool(self._sort(one)), kind != "car", size // 200)

    @staticmethod
    def _sort(one: Any) -> str:
        """What it is more closely than its kind: a model, or a sort there is something to say of, as a steam locomotive."""
        return one.name if one.name and (vehicles.exact(one.name) or one.name.lower() not in EVERYDAY) else ""

    def _choose(self, now: float) -> Any:
        rests = self._under_pointer()
        if rests is not self._rests_on:
            self._rests_on, self._rests_from = rests, now
        # What the pointer rests on is what is meant, also when something else was locked on to before.
        pointed = rests if rests is not None and now - self._rests_from >= RESTS_S else None
        for one in (pointed, self._locked(), rests):
            if one is not None and id(one) not in self._closed:
                return one
        if self.one is not None and now - self._since < STAYS_S and not any(one.written.get(LINE) and now - one.last < 2.0 for one in self._known() if not self.one.written.get(LINE)):
            return self.one                     # another whose line can be read does not wait: it is gone in a moment
        there = [one for one in self._known() if id(one) not in self._closed and now - one.last < 4.0
                 and max(one.best.shape[:2]) >= (LARGE_CAR if self.kind(one) == "car" and not self._sort(one) else LARGE)]
        best = max(there, key=lambda one: (*self._worth(one, now), one.last), default=None)
        if best is None or self.one is not None and self._worth(best, now) <= self._worth(self.one, now):
            return self.one
        return best

    def _drop(self) -> None:
        self._change(None, 0.0)

    def _plane_has_it(self) -> bool:
        """The card of an aircraft stands there: one scan at a time."""
        trace = self.hud.features.all.get("trace")
        story = self.hud.manager.stories.get(trace.story_id()) if trace is not None and trace.on else None
        return story is not None and story.state == "open"

    # -- once a second
    def _look(self) -> None:
        if not self.on:
            return
        now = time.monotonic()
        story = self.hud.manager.stories.get(self.story_id()) if self.one is not None else None
        if self.one is not None and self._shown_at and now - self._shown_at > 2 and (story is None or story.state not in ("open", "held")):
            self._closed.add(id(self.one))      # by the person (held back is not closed), and that comes before what else there is to show
            self.one = None
            return self._point()
        if not self.hud.research.follower.on:
            self._gone = self._gone or now
            if self.one is not None and not self._asked and now - self._gone > GONE_S:
                self._drop()
            if self.one is None:
                return
        else:
            self._gone = 0.0
            if self._plane_has_it() and self._locked() is None and not self._asked:
                return self._drop()
            chosen = self._choose(now)
            if chosen is not self.one:
                self._change(chosen, now)
            elif self.one is not None and not self._asked and now - self.one.last > UNSEEN_S and chosen not in (self._locked(), self._under_pointer()):
                return self._drop()
        if self.one is None:
            return
        self._point()
        self._ask()
        self._put(now)

    # -- what is looked up
    def _key(self) -> Optional[tuple]:
        where, line = self.hud.research.ambient.where, self.one.written.get(LINE, "")
        if self.kind(self.one) not in RUNS or not line or where is None or where.wide or where.lat is None:
            return None
        return line, self.kind(self.one), round(where.lat, 2), round(where.lon, 2)

    def _line(self) -> Optional[lines.Line]:
        key = self._key()
        return self._lines.get(key) if key else None

    def _operator(self) -> str:
        line, says = self._line(), self.one.written.get(SAYS, "").split(", ")
        if line is not None and line.operator:
            return line.operator
        if badge := next((BADGES[word] for word in says if word in BADGES), ""):
            return badge
        # On a ship and a locomotive the largest thing that is written is whose they are: "VIKING LINE", "MOGIANA".
        return next((lettering.apart(word).title() for word in says if self.kind(self.one) in ("boat", "train") and re.fullmatch(r"[^\W\d_]{4,}(?: [^\W\d_]{2,}){0,3}", word) and len(word) >= 6), "")

    def _ask(self) -> None:
        if not self.hud.research.scholar.online:
            return
        key = self._key()
        if key and key not in self._lines and key not in self._silent and key not in self._busy:
            self._busy.add(key)

            def heard(found: Optional[tuple]) -> None:
                self._busy.discard(key)
                if found is None:               # the map did not answer, which is not the same as knowing no such line
                    self._silent.add(key)
                    QTimer.singleShot(60_000, self, lambda: self._silent.discard(key))
                else:
                    self._lines[key] = found[0]
            self.work(lambda: (lines.find(key[0], key[1], key[2:]),), heard)
        sort = self._sort(self.one)
        if sort and not vehicles.exact(sort) and sort not in self._sorts and f"sort {sort}" not in self._busy:
            self._busy.add(f"sort {sort}")

            def sorted_out(found: Any) -> None:
                self._busy.discard(f"sort {sort}")
                self._sorts[sort] = {**({"What it is": found.line} if found.line else {}), **dict(list(found.facts.items())[:3])} if found is not None else {}
            self.work(lambda: self.hud.research.scholar.lookup.about(sort, "vehicle", news=False), sorted_out)
        firm = self._operator()
        if firm and firm not in self._firms and firm not in self._busy:
            self._busy.add(firm)

            def told(found: Any) -> None:
                self._busy.discard(firm)
                line = f"{getattr(found, 'line', '') or ''}"
                self._firms[firm] = line if firm in BADGES.values() or _CARRIES.search(line) else ""
            self.work(lambda: self.hud.research.scholar.lookup.about(firm, "", news=False), told)

    def _closer(self) -> Any:
        """What her closer look at this very vehicle found, when there was one."""
        look = self.hud.research.scholar.standing
        return look if look is not None and look.track is not None and f"v{look.track}" in self.one.keys and look.state == "ready" else None

    # -- what it shows
    def steps(self) -> list[dict[str, Any]]:
        one, kind = self.one, self.kind(self.one)
        late = one.done or time.monotonic() - self._since > SCANNED_S
        online = self.hud.research.scholar.online
        out: list[dict[str, Any]] = []

        def step(key: str, title: str, state: str, said: str = "") -> None:
            out.append({"id": key, "title": title, "state": state, **({"output": said[:300]} if said else {})})
        step("scan", f"Scan the {kind}", "done" if one.done or one.name else "doing", " ".join(filter(None, (one.colour, kind))) or one.text)
        sort = self._sort(one)
        sure = bool(sort) and vehicles.exact(sort)
        rails = kind in RUNS and not re.search(r"locomotive|steam", sort, re.IGNORECASE)      # an old engine has no line and no destination
        if sort and not sure:
            step("sort", "What kind", "done", sort)
        if rails:
            read = [f"{what} {one.written[key]}" for what, key in (("line", LINE), ("number", NUMBER), ("to", TO)) if one.written.get(key)]
            step("marks", "Line and number", "done" if read else "skipped" if late else "doing", ", ".join(read) or ("not readable so far" if late else ""))
        elif kind in ("car", "truck", "van", "motorcycle") or sure:
            body = f"{one.name}, " if one.name and one.name.lower() != kind else ""
            step("model", "Make and model", "done" if sure else "skipped" if late else "doing", sort if sure else f"{body}I can't tell which one" if late else "")
        if says := one.written.get(SAYS, ""):
            step("says", "Written on it", "done", says)
        if land := one.rows.get("Plate", ""):
            step("plate", "Number plate", "done", f"from {land}. I don't look plates up")
        if rails and (one.written.get(LINE) or not late):
            key, line = self._key(), self._line()
            if key is None:
                known = one.written.get(LINE)
                step("line", "Where it runs", "skipped" if late or known else "todo", "I don't know the town" if known else "I need its line for that" if late else "")
            elif not online or key in self._lines:
                step("line", "Where it runs", "done" if line is not None and line.said else "failed", line.said if line is not None and line.said else "not on the open map" if online else "I am offline")
            else:
                step("line", "Where it runs", *(("failed", "the open map does not answer") if key in self._silent else ("doing",)))
        firm = self._operator()
        if firm and (self._firms.get(firm, "?") or rails and kind != "train" or self._line() is not None):      # a word that turned out to be no company is dropped
            step("firm", "Who runs it", "done" if firm in self._firms or not online else "doing", ": ".join(filter(None, (firm, self._firms.get(firm, "")))))
        look = self._closer()
        found = {**self._sorts.get(sort, {}), **one.rows, **({**look.rows, **look.deeper} if look is not None else {})}
        found.pop("What it is" if "In short" in found else "In short", None)
        facts = [str(value) if label in ("What it is", "In short") else f"{label}: {value}" for label, value in found.items() if label not in NOT_TOLD]
        if facts or sort and online and not late:
            step("facts", "What is known of it", "done" if facts else "doing", ". ".join(fact.rstrip(".") for fact in facts[:6]))
        return out

    def _links(self) -> dict[str, tuple[str, str]]:
        """Buttons, by their names: what they say, and the page they open."""
        one, where = self.one, self.hud.research.ambient.where
        if self.kind(one) in RUNS:
            line, town = one.written.get(LINE, ""), (where.town or where.name) if where is not None else ""
            return {"times": ("Timetable", f"https://www.google.com/search?q={quote_plus(f'{line} {self.kind(one)} {town} timetable')}")} if line and town else {}
        if not one.name or not vehicles.exact(one.name) or self.kind(one) == "boat":
            return {}
        look = self._closer()
        if look is not None and look.sort == "car" and look.links:
            return {f"link{n}": (label, address) for n, (label, address) in enumerate(look.links[:3])}
        asked = quote_plus(one.name)
        return {"sale": ("Find one for sale", f"https://www.google.com/search?q={asked}+for+sale"), "tests": ("Tests and safety", f"https://www.google.com/search?q={asked}+review+safety+rating")}

    def _put(self, now: float) -> None:
        steps, line, links = self.steps(), self._line(), self._links()
        number = self.hud.research.follower.tracker.locked
        windowed = number is not None and f"v{number}" in self.one.keys and bool(self.hud.research._has_window(number))      # its picture stands there already
        shown = (steps, links, windowed, self.one.views[0][0])
        if shown == self._last:
            return
        self._last, self._shown_at = shown, self._shown_at or now
        story = Story(self.story_id(), f"Vehicle scan: {self.one.title}"[:110], ttl_seconds=600)
        story.card("steps", "steps", "VEHICLE SCAN", {"steps": steps}, slot="secondary_right")
        if line is not None and len(line.stops) > 1:
            ends = (line.stops[0], line.stops[-1])
            story.map("line", f"LINE {line.ref}", [{"id": f"p{n}", "lat": stop.lat, "lon": stop.lon, "label": stop.name[:40], "severity": "info"} for n, stop in enumerate(ends)], slot="secondary_right")
        if links:
            story.actions("do", "GO FURTHER", {key: label for key, (label, _) in links.items()}, slot="secondary_right")
        if not windowed:
            story.image("seen", "THE VEHICLE", self.one.title[:110], jpeg(self.one), kind="jpeg", slot="secondary_right")
        self.show(story)

    # -- when asked
    def minds(self, order: Command) -> bool:
        return self.one is not None or bool(self._known())

    def obey(self, order: Command, typed: bool) -> bool:
        now = time.monotonic()
        said = _ALSO.get(order.text.lower(), order.text.lower())
        known = self._known()
        meant = [one for one in known if self.kind(one) == said] or known
        locked = self._locked()
        one = locked if locked in meant else self.one if self.one in meant else None
        one = one or max(meant, key=lambda one: one.last, default=None)
        if one is None:
            return False
        self._closed.discard(id(one))
        if one is not self.one:
            self._change(one, now)
        self._asked = now
        self._ask()
        self._put(now)
        self.say(self.words(order.name))
        return True

    def words(self, about: str = "scan") -> str:
        one, kind, line = self.one, self.kind(self.one), self._line()
        if about == "goes" or kind in RUNS and one.written.get(LINE):
            if line is not None and line.said:
                return f"Line {line.ref} runs from {line.said}." if line.start and line.end else f"Line {line.ref}: {line.said}."
            if not one.written.get(LINE):
                return "I can't read its line yet. I keep scanning."
            return f"It is line {one.written[LINE]}." + ("" if self._key() in self._lines else " I'm looking up where it runs.")
        if one.name:
            what = one.rows.get("What it is", "")
            return f"{one.title[:1].upper()}{one.title[1:]}." + (f" {what.rstrip('.')}." if what else "")
        return f"A {one.title}. " + ("I can't tell which one from these pictures." if one.done else "I keep scanning.")

    def pressed(self, message: dict) -> bool:
        if message.get("type") == "USER_ACTION" and self.one is not None and (link := self._links().get(message.get("action_id", ""))):
            self._asked = time.monotonic()
            self.hud.guide._open([link[1]])
            QTimer.singleShot(1500, self.hud, lambda: self.hud.manager.again(self.story_id(), "do"))
        return True
