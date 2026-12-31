"""The plane trace: an aircraft in a video is scanned, its number read, looked up in the register, found where it is at this
moment, and shown in God's Eye View. A card at the side ticks the steps off as they are done, and its map moves with the plane.

It comes up by itself for an aircraft that is seen large enough. The globe opens over the video, so it does that only when it
is asked for: by the button, or by word. An aircraft that belongs to a person is told by its type, and never followed.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from PySide6.QtCore import QTimer

from ...mind.commands import Command
from ...mind.lettering import ALOFT
from ...mind.lookup import COMPANY, PRIVATE, UNSHOWN, Found
from ...mind.places import Place, distance_km
from ...mind.sightings import CALLSIGN, VEHICLE
from ...mind.skies import Aloft, where
from ...spatial.storyteller import Story
from ..sightings import jpeg
from . import Feature

FLIES = ALOFT | {"plane", "aircraft", "jet"}
LARGE = 260                 # pixels: from this length of the aircraft on her card is worth its room
STAYS_S = 12.0              # one plane keeps the card at least so long before another gets it
AGAIN_S = 15.0              # so often the position is asked for anew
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
        self._now, self._code, self._busy, self._opened, self._heard_at = "", "", False, False, 0.0
        self._last: Any = None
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
        self._now, self._code, self._heard_at, self._opened, self._asked, self._shown_at = "", "", 0.0, False, 0.0, 0.0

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
        if self.number is not None and self.number.done and not self._busy and self._may() and now - max(self._heard_at, 0.0) > AGAIN_S and now - self._since < LONGEST_S:
            self._ask_where()
        self._put(now)

    def _number_of(self) -> None:
        if not self.plane.tail or self.number is not None and self.number.text == self.plane.tail:
            return
        album = self.hud.research.sightings.album
        self.number = next((one for one in album.known(CALLSIGN) if one.text == self.plane.tail), None)
        if self.number is not None:
            self.number.shown = True            # this card tells of it: no second one
            self._first, self._spot, self._now = None, None, ""

    def _may(self) -> bool:
        """Whether it may be followed: never what belongs to a person, or what asked not to be shown."""
        rows = self.number.rows if self.number is not None else {}
        return (rows.get("Owner") not in (None, "", PRIVATE, COMPANY) or self._painted()) and UNSHOWN not in (rows.get("Now"), self._now) and self.hud.research.scholar.online

    def _painted(self) -> bool:
        """The register has no entry, but an airline's name is painted on it: so it is no private person's."""
        return self.number is not None and not self.number.rows.get("Owner") and bool(self.plane.airline)

    def _ask_where(self) -> None:
        self._busy, self._heard_at, number = True, time.monotonic(), self.number.text
        lookup = self.hud.research.scholar.lookup

        def by_the_paint() -> Found:
            found, (now, answered) = Found(number, "aircraft", number), lookup.skies.one(number)
            found.facts["Now"] = where(now) if now is not None and now.shown else UNSHOWN if now is not None else "not in the air, or out of reach of the receivers" if answered else "no tracker answered"
            if now is not None and now.shown:
                found.code, found.spots = now.hex, [{"lat": now.lat, "lon": now.lon, "label": number}] if now.lat is not None and now.lon is not None else []
            return found
        self.work(by_the_paint if self._painted() else lambda: lookup.aircraft(number), lambda found: self._heard(number, found))

    def _heard(self, number: str, found: Any) -> None:
        self._busy = False
        if found is None or self.number is None or self.number.text != number:
            return
        self._now, self._code = found.facts.get("Now", ""), found.code
        spot = next(((s["lat"], s["lon"]) for s in found.spots if s.get("label") == number), None)
        self._spot, self._first = spot, self._first or spot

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
        known = " · ".join(filter(None, (rows.get("Type") or getattr(number, "name", ""), rows.get("Owner") or self.plane.airline, rows.get("Registered in"))))
        step("register", "Register", "todo" if number is None else "doing" if not looked else "done" if known else "failed", known if looked and known else "not in the register I can ask" if looked else "")
        now = self._now or rows.get("Now", "")
        if not looked:
            step("live", "Live position", "todo")
        elif not rows.get("Owner") and not self._painted():
            step("live", "Live position", "skipped", "I don't know whose it is, so I don't follow it")
        elif not self._may():
            step("live", "Live position", "skipped", now or "not followed")
        elif self._spot or number.spot:
            moved = distance_km(Place("", lat=self._first[0], lon=self._first[1]), Place("", lat=self._spot[0], lon=self._spot[1])) if self._first and self._spot else 0.0
            step("live", "Live position", "done", (now or "on the map") + (f". {moved:,.0f} km further since I found it" if moved >= 1 else ""))
        else:
            step("live", "Live position", "failed" if now else "doing", now)
        there = bool(looked and self._may() and (self._spot or number.spot))
        step("globe", "God's Eye View", "done" if self._opened else "todo" if there or not looked else "skipped", "open, and following it" if self._opened else "ready" if there else "")
        return out

    def _put(self, now: float) -> None:
        steps, spot = self.steps(), self._spot or getattr(self.number, "spot", None)
        ready = steps[-1].get("output") == "ready" or self._opened
        shown = (steps, spot, ready, self.plane.views[0][0])
        if shown == self._last:
            return
        self._last, self._shown_at = shown, self._shown_at or now
        story = Story(self.story_id(), f"Plane trace {self.plane.tail}".strip(), ttl_seconds=900)
        story.card("steps", "steps", "PLANE TRACE", {"steps": steps}, slot="secondary_right")
        if spot is not None and self._may():
            story.map("spot", "LIVE POSITION", [{"id": "p0", "lat": spot[0], "lon": spot[1], "label": self.plane.tail or "It", "severity": "info"}], slot="secondary_right")
        if ready:
            story.actions("do", "GO THERE", {"globe": "Follow it in God's Eye View"}, primary="globe", slot="secondary_right")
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
            self.work(lambda: self.hud.research.proof.earth.show(place))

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

        def find() -> tuple[str, str]:
            known = code or (lookup.skies.one(number.text)[0] or Aloft()).hex if self._painted() else code or lookup.aircraft(number.text).code
            if not known or not earth._have(True):          # she says herself that she fetches it
                return "", "" if known else "I have no transponder code for it, so the globe can't follow it."
            there = earth.aircraft(known, spot)
            return (there[2], there[0]) if there is not None else ("", "The globe did not answer.")

        def then(found: Optional[tuple[str, str]]) -> None:
            address, said = found or ("", "The globe did not answer.")
            if address:
                self._opened = True
                self.hud.guide._open([address])
                self.say(f"{number.text} on the globe: {said}.")
                self.hud.research.record.add("plane trace", number=number.text, globe=True)
            elif said:
                self.say(f"{number.text}: {said.rstrip('.')}.")
        self.work(find, then)
