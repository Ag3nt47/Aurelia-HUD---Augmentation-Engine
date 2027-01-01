"""The plane trace: an aircraft in a video is scanned, its number read, looked up in the register, found where it is at this
moment, and shown in God's Eye View. A card at the side ticks the steps off as they are done, and its map moves with the plane.

Whose it is comes from the register, from what is painted on it, from a caption in the video or the page's title, or from open data on
aircraft (``mind.intel_flights``). An airline's is followed: its place, height, speed and way, asked anew as long as the video is on.
When nobody hears it, that is said, with where it was heard last, and the map shows what flies around the place in the video instead.

It comes up by itself for an aircraft that is seen large enough. The globe opens over the video, so it does that only when it
is asked for: by the button, or by word. An aircraft that belongs to a person is told by its type, and never followed.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any, Optional, Sequence

from PySide6.QtCore import QTimer

from ...mind import tails
from ...mind.commands import Command
from ...mind.intel_flights import REGISTER, Now, Traffic, Whose, around, by_open_data, caption_for, follow, titled, whose
from ...mind.lettering import ALOFT
from ...mind.lookup import UNSHOWN
from ...mind.places import Place, distance_km
from ...mind.sightings import CALLSIGN, SIGN, VEHICLE
from ...mind.skies import Aloft, designators
from ...spatial.storyteller import Story
from ..sightings import jpeg
from . import Feature

FLIES = ALOFT | {"plane", "aircraft", "jet"}
LARGE = 260                 # pixels: from this length of the aircraft on her card is worth its room
STAYS_S = 12.0              # one plane keeps the card at least so long before another gets it
AGAIN_S = 15.0              # so often the position is asked for anew: the trackers ask their guests for no more than one question in some seconds
AROUND_S = 45.0             # and so often what flies around the place in the video
LONGEST_S = 600.0           # and for so long
GONE_S = 6.0

_IT = r"(?:the|that|this) (?:plane|aircraft|airplane|aeroplane|jet)|it"
_PLANE = r"(?:the|that|this) (?:plane|aircraft|airplane|aeroplane|jet)"
_GLOBE = r"(?:on the globe|in god'?s eye(?: view)?|on god'?s eye(?: view)?)"


class PlaneTrace(Feature):
    key = "trace"
    title = "Trace planes in a video to where they are now"
    names = ("plane trace", "plane tracing")
    orders = (
        ("globe", rf"(?:show|find|follow|locate|track|put|open|trace|see)(?: me)? (?:{_IT}) (?:live |now )?{_GLOBE}(?: now)?"),
        ("globe", rf"(?:trace|locate) {_PLANE}(?: (?:now|live|in real time|right now))?"),
        ("where", rf"where(?:'s| is) {_PLANE}(?: (?:now|right now|flying|at the moment))?"),
        ("where", rf"(?:scan|identify|look up) {_PLANE}"),
    )
    prompts = ("I trace planes in videos from now on.", "I leave the planes alone.")

    def setup(self) -> None:
        self._turn = 0
        self.plane: Any = None                  # the vehicle in her album that has the card
        self.number: Any = None                 # and its number there, once it was read
        self._since = self._asked = self._gone = self._shown_at = 0.0
        self._first: Optional[tuple[float, float]] = None
        self._spot: Optional[tuple[float, float]] = None
        self._now, self._code, self._busy, self._opened, self._heard_at = "", "", False, "", 0.0        # the globe was opened on the "plane", or over the "place"
        self._last: Any = None
        self._told_by = Whose()                 # who flies it, as open data on aircraft have it
        self._looked_whose = False
        self._captions: list[Any] = []
        self._said: tuple[float, Any, Whose] = (-9.0, None, Whose())
        self._live, self._around, self._around_at = Now(), None, 0.0
        self._closed: set[int] = set()          # by the person: these do not come back by themselves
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
        """A story for each plane: the map of the one before goes with it."""
        return super().story_id(name or str(self._turn))

    # -- which aircraft
    def _planes(self) -> list:
        album = self.hud.research.sightings.album
        with album.lock:
            return [one for one in album.known(VEHICLE) if one.views and not one.nothing and one.text.lower().split()[-1:] and one.text.lower().split()[-1] in FLIES]

    def _choose(self, now: float) -> Any:
        planes = [one for one in self._planes() if id(one) not in self._closed and (one.tail or max(one.best.shape[:2]) >= LARGE)]
        if not planes:
            return self.plane
        best = max(planes, key=lambda one: (bool(one.tail), one.last))
        if self.plane is None or best is not self.plane and now - self._since > STAYS_S and best.tail and best.tail != self.plane.tail:
            return best
        return self.plane

    def _take(self, plane: Any, now: float) -> None:
        if plane is not None and self.plane is not None:
            self.take_back()
        self._turn += 1
        self.plane, self.number, self._since = plane, None, now
        self._first = self._spot = self._last = None
        self._now, self._code, self._heard_at, self._opened, self._asked, self._shown_at = "", "", 0.0, "", 0.0, 0.0
        self._told_by, self._looked_whose, self._live, self._around, self._around_at = Whose(), False, Now(), None, 0.0

    def _drop(self) -> None:
        if self.plane is not None:
            self.take_back()
        self._take(None, 0.0)

    # -- once a second
    def _look(self) -> None:
        if not self.on:
            return
        now = time.monotonic()
        if not self.hud.research.follower.on:
            self._gone = self._gone or now
            if self.plane is not None and not self._asked and now - self._gone > GONE_S:
                self._drop()
                self._captions = []
            if self.plane is None:
                return
        else:
            self._gone = 0.0
            chosen = self._choose(now)
            if chosen is not self.plane:
                self._take(chosen, now)
        if self.plane is None:
            return
        story = self.hud.manager.stories.get(self.story_id())
        if self._shown_at and now - self._shown_at > 2 and (story is None or story.state != "open"):
            self._closed.add(id(self.plane))
            self._take(None, 0.0)
            return
        self._number_of()
        if self.number is not None and self.number.done and now - self._since < LONGEST_S:
            if self._may():
                if not self._busy and now - max(self._heard_at, 0.0) > AGAIN_S:
                    self._ask_where()
            elif not self._looked_whose and not self._whose().private and self.hud.research.scholar.online:
                self._ask_whose()
        self._put(now)

    def _number_of(self) -> None:
        if not self.plane.tail or self.number is not None and self.number.text == self.plane.tail:
            return
        album = self.hud.research.sightings.album
        self.number = next((one for one in album.known(CALLSIGN) if one.text == self.plane.tail), None)
        if self.number is not None:
            self.number.shown = True            # this card tells of it: no second one
            self._first, self._spot, self._now = None, None, ""
            self._told_by, self._looked_whose, self._live, self._around, self._around_at = Whose(), False, Now(), None, 0.0

    def _whose(self) -> Whose:
        """Who flies it, and what says so. Asked again every second: a caption may come up later."""
        if self.number is None:
            return Whose()
        plane, number, research = self.plane, self.number, self.hud.research
        painted = plane.airline or next((name for text in plane.written.values() for name in tails.airlines_in(text)), "")
        known = whose(number.rows, painted)
        if known or known.private:
            return known
        album = research.sightings.album
        now = time.monotonic()
        if now - self._said[0] < 0.9 and self._said[1] == (id(number), number.name, len(self._captions), self._told_by):
            return self._said[2]                # asked several times for one look, and every sign of the video is gone through for it
        with album.lock:
            others = [one for one in album.known(VEHICLE) if one.tail and one.tail != plane.tail and one.views and not one.nothing]
            signs: list[Any] = [one for one in album.known(SIGN) if not one.nothing and one.sure]
            # The type in a caption has a figure in it, so it may have been put down as a number, or for the aircraft it is laid over.
            signs += [SimpleNamespace(lines=(mark.text,), first=mark.moments[0], last=mark.moments[-1]) for mark in list(research.sightings.lettering.loose) if mark.moments and mark.sure]
            signs += [SimpleNamespace(lines=tuple(plane.written.values()), first=plane.first, last=plane.last)] if plane.written else []
            signs += self._captions
            caption = caption_for(number.text, number.name, (plane.first, plane.last, plane.views[0][0]), signs, [(one.first, one.last, one.views[0][0]) for one in others])
        found = whose(number.rows, "", caption, titled(number.text, number.name, research.ambient.title or "", not others)) or self._told_by
        self._said = now, (id(number), number.name, len(self._captions), self._told_by), found
        return found

    def read(self, lines: Sequence[str], at: float) -> None:
        """Lettering of the video that whoever follows it has read, all lines of one board together: a caption may say whose the aircraft is.
        On the window's thread."""
        lines = tuple(lines)
        held = next((one for one in self._captions if one.lines == lines), None)
        if held is not None:
            held.last = max(held.last, at)
        elif any(tails.airlines_in(line) or designators(line) for line in lines):
            self._captions = [*self._captions[-39:], SimpleNamespace(lines=lines, first=at, last=at)]

    def _may(self) -> bool:
        """Whether it may be followed: never what belongs to a person, or what asked not to be shown."""
        rows = self.number.rows if self.number is not None else {}
        return bool(self._whose()) and UNSHOWN not in (rows.get("Now"), self._now) and self.hud.research.scholar.online

    def _ask_whose(self) -> None:
        """Neither the register nor the video tells whose it is: open data on aircraft may. Asked once."""
        self._looked_whose, number, lookup = True, self.number.text, self.hud.research.scholar.lookup

        def then(found: Optional[Whose]) -> None:
            if found is not None and self.number is not None and self.number.text == number:
                self._told_by = found
        self.work(lambda: by_open_data(number, lookup), then)

    def _ask_where(self) -> None:
        self._busy, self._heard_at, number, who = True, time.monotonic(), self.number.text, self._whose()
        lookup, place = self.hud.research.scholar.lookup, self._filmed()
        turn = place is not None and (not self._around_at or time.monotonic() - self._around_at > AROUND_S)
        research = self.hud.research

        def ask() -> tuple[Now, Optional[Traffic]]:
            now = follow(number, lookup, who.by == REGISTER)
            if not now.aloft and not now.unshown and now.code and research.abilities.has("globe"):      # the globe has receivers of its own
                there = research.proof.earth.aircraft(now.code)
                if there is not None and there[1] is not None:
                    now.words, now.spot = there[0], there[1]
            return now, around(place, who.name, lookup.skies) if turn and not now.aloft and not now.unshown else None
        self.work(ask, lambda found: self._heard(number, found))

    def _heard(self, number: str, found: Optional[tuple[Now, Optional[Traffic]]]) -> None:
        self._busy = False
        if found is None or self.number is None or self.number.text != number:
            return
        now, near = found
        self._live, self._now, self._code = now, now.words, now.code or self._code
        self._spot, self._first = now.spot, self._first or now.spot
        if near is not None:
            self._around, self._around_at = near, time.monotonic()
        elif now.aloft:
            self._around, self._around_at = None, 0.0
        self._tell(now)

    def _tell(self, now: Now) -> None:
        """Its box over the video, its line in the list and its window say what was heard just now, too."""
        sightings, number, who = self.hud.research.sightings, self.number, self._whose()
        with sightings.album.lock:
            rows = {label: value for label, value in number.rows.items() if label not in ("Now", "Flight", "From", "To", "Last heard")}
            if now.unshown:
                rows = {label: value for label, value in rows.items() if label != "Flies for"}
            elif who and who.by != REGISTER:
                rows["Flies for"] = who.name
            rows |= {"Now": now.words, **now.rows, **({"Last heard": now.last.removeprefix("last heard ")} if now.last else {})}
            if not rows.get("Registered in") and (state := tails.state(number.text)):
                rows["Registered in"] = state
            changed, number.rows, number.spot = rows != number.rows, rows, now.spot
        if changed:
            sightings._told(self.plane)
            sightings.changed.emit()

    # -- what it shows
    def steps(self) -> list[dict[str, Any]]:
        plane, number = self.plane, self.number
        rows = number.rows if number is not None else {}
        out: list[dict[str, Any]] = []

        def step(key: str, title: str, state: str, said: str = "") -> None:
            out.append({"id": key, "title": title, "state": state, **({"output": said[:300]} if said else {})})
        step("scan", "Scan the aircraft", "done" if plane.done or plane.name else "doing", plane.name or plane.title)
        step("tail", "Tail number", "done" if plane.tail else "doing", plane.tail)
        looked = number is not None and number.done
        who = self._whose()
        flown = "" if rows.get("Owner") or not who else f"{who.name}, from {who.by}"
        known = " · ".join(filter(None, (rows.get("Type") or getattr(number, "name", ""), rows.get("Owner") or flown, rows.get("Registered in") or tails.state(plane.tail))))
        step("register", "Register", "todo" if number is None else "doing" if not looked else "done" if known else "failed", known if looked and known else "not in the register I can ask" if looked else "")
        now = self._now or rows.get("Now", "")
        if not looked:
            step("live", "Live position", "todo")
        elif not rows.get("Owner") and not who and not who.private:
            step("live", "Live position", "skipped", "I don't know whose it is, so I don't follow it")
        elif not self._may():
            step("live", "Live position", "skipped", now or "not followed")
        elif self._spot or number.spot:
            moved = distance_km(Place("", lat=self._first[0], lon=self._first[1]), Place("", lat=self._spot[0], lon=self._spot[1])) if self._first and self._spot else 0.0
            way = self._live.rows
            step("live", "Live position", "done", (now or "on the map") + (f". Flight {way['Flight']}" if way.get("Flight") else "") + (f", {way['From']} to {way['To']}" if way.get("From") and way.get("To") else "")
                 + (f". {moved:,.0f} km further since I found it" if moved >= 1 else ""))
        else:
            step("live", "Live position", "failed" if now else "doing", ". ".join(filter(None, (now, self._live.last[:1].upper() + self._live.last[1:], self._around.words()[:1].upper() + self._around.words()[1:] if self._around is not None else ""))))
        there = bool(looked and self._may() and (self._spot or number.spot))
        sky = bool(looked and not there and self._around is not None and self._may())
        is_open = self._opened == "plane" or self._opened == "place" and not there       # it may have taken off since
        step("globe", "God's Eye View", "done" if is_open else "todo" if there or sky or not looked else "skipped",
             ("open, and following it" if self._opened == "plane" else "open, over the place in the video") if is_open else "ready" if there else f"ready: the flights around {self._around.place.name}" if sky else "")
        return out

    def _put(self, now: float) -> None:
        steps, spot = self.steps(), self._spot or getattr(self.number, "spot", None)
        ready = steps[-1].get("output", "").startswith("ready") or self._opened
        near = self._around if spot is None else None
        shown = (steps, spot, ready, near.spots() if near is not None else None, self.plane.views[0][0])
        if shown == self._last:
            return
        self._last, self._shown_at = shown, self._shown_at or now
        story = Story(self.story_id(), f"Plane trace {self.plane.tail}".strip(), ttl_seconds=900)
        story.card("steps", "steps", "PLANE TRACE", {"steps": steps}, slot="secondary_right")
        if spot is not None and self._may():
            ends = self._live.spots[1:3] if self._spot is not None and len(self._live.spots) == 3 else []
            pins = [{"id": "p0", "lat": spot[0], "lon": spot[1], "label": self.plane.tail or "It", "severity": "warning"},
                    *({"id": f"p{n}", "lat": end["lat"], "lon": end["lon"], "label": str(end["label"])[:60] or "Airport", "severity": "info"} for n, end in enumerate(ends, 1))]
            story.card("spot", "map_pin", "LIVE POSITION", {"pins": pins, "routes": [{"from_pin": "p1", "to_pin": "p0"}, {"from_pin": "p0", "to_pin": "p2"}] if ends else []}, slot="secondary_right")
        elif near is not None and near.answered and self._may():
            story.map("spot", f"IN THE AIR AROUND {near.place.name.upper()[:40]}", [{"id": f"p{n}", "lat": one["lat"], "lon": one["lon"], "label": one["label"][:60], "severity": "warning" if one["sort"] == "same" else "info"}
                                                                                 for n, one in enumerate(near.spots())], slot="secondary_right")
        if ready:
            story.actions("do", "GO THERE", {"globe": "Follow it in God's Eye View" if near is None else "These flights in God's Eye View"}, primary="globe", slot="secondary_right")
        story.image("seen", "THE AIRCRAFT", self.plane.title[:110], jpeg(self.plane), kind="jpeg", slot="secondary_right")
        self.show(story)

    # -- when asked
    def minds(self, order: Command) -> bool:
        return self.plane is not None or bool(self._planes())

    def obey(self, order: Command, typed: bool) -> bool:
        now = time.monotonic()
        if self.plane is None:
            planes = self._planes()
            if not planes:
                return False
            one = max(planes, key=lambda one: (bool(one.tail), one.last))
            self._closed.discard(id(one))
            self._take(one, now)
        self._asked = now
        self._number_of()
        self._put(now)
        if order.name == "globe":
            self._to_globe()
        else:
            self.say(self.words())
        return True

    def words(self) -> str:
        if not self.plane.tail:
            return "I can't read its number yet. I keep scanning."
        if self.number is None or not self.number.done:
            return f"{self.plane.tail}. I'm looking it up."
        steps = {step["id"]: step for step in self.steps()}
        live = steps["live"]
        if live.get("output") == "on the map":
            return f"{self.plane.tail} is where the map shows it."
        if live["state"] == "done":
            return f"{self.plane.tail} is at {live['output']}." if live["output"][:1].isdigit() else f"{self.plane.tail}: {live['output']}."
        return f"{self.plane.tail}: {live.get('output') or 'no position yet'}."

    def pressed(self, message: dict) -> bool:
        if message.get("type") == "USER_ACTION" and message.get("action_id") == "globe" and self.plane is not None:
            self._asked = time.monotonic()
            self._to_globe()
            QTimer.singleShot(1500, self.hud, lambda: self.hud.manager.again(self.story_id(), "do"))
        return True

    def _filmed(self) -> Optional[Place]:
        where = self.hud.research.ambient.where
        return Place(where.name, where.country, lat=where.lat, lon=where.lon, exact=where.exact) if where is not None and not where.wide else None

    def _where_it_was_seen(self) -> None:
        """No position, or none that is anybody's business: the globe shows the place in the video, and follows nothing."""
        if self.number is not None and self.number.done and (place := self._filmed()) is not None:
            flying = self._may()                # what flies there now goes with it, for one that could have been followed
            plane = self.plane

            def then(shown: Optional[bool]) -> None:
                if shown and self.plane is plane:
                    self._opened = self._opened or "place"
            self.work(lambda: self.hud.research.proof.earth.show(place, flying=flying), then)

    def _to_globe(self) -> None:
        if self.number is None or not self.number.done or not self._may():
            self.say(self.words())
            self._where_it_was_seen()
            return
        if not (self._spot or self.number.spot):
            self.say(self.words() + (" So I show you where it was filmed." if self._filmed() else ""))
            self._where_it_was_seen()
            return
        number, code, spot, lookup, earth = self.number, self._code, self._spot or self.number.spot, self.hud.research.scholar.lookup, self.hud.research.proof.earth
        registered = self._whose().by == REGISTER

        def find() -> tuple[str, str]:
            known = code or (lookup.aircraft(number.text).code if registered else (lookup.skies.one(number.text)[0] or Aloft()).hex)
            if not known or not earth._have(True):          # she says herself that she fetches it
                return "", "" if known else "I have no transponder code for it, so the globe can't follow it."
            there = earth.aircraft(known, spot)
            return (there[2], there[0]) if there is not None else ("", "The globe did not answer.")

        def then(found: Optional[tuple[str, str]]) -> None:
            address, said = found or ("", "The globe did not answer.")
            if address:
                self._opened = "plane"
                self.hud.guide._open([address])
                self.say(f"{number.text} on the globe: {said}.")
                self.hud.research.record.add("plane trace", number=number.text, globe=True)
            elif said:
                self.say(f"{number.text}: {said.rstrip('.')}.")
        self.work(find, then)
