"""What Aurelia brings up by herself, and what comes of it: maps, the day, what a task needs.

The deciding is in ``aurelia.mind.foresight``; this puts it on the screen, says it, and does what the
person presses. Nothing is opened on the computer unless they press for it or ask in words.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable, Optional
from urllib.parse import quote

from PySide6.QtCore import QObject, QTimer, Signal

from ..mind.agenda import Agenda
from ..mind.commands import Command
from ..mind.foresight import ASKED, DAY, MAP, PLAN, Foresight, Showing, moved
from ..mind.places import ends_of, look_up
from ..mind.trip import KINDS
from ..mind.understanding import Attention
from ..mind.workspace import Workspaces, kind_of, what_is_open
from ..spatial.streets import streets

log = logging.getLogger("aurelia.hud")
LEVELS = ("off", "show", "think")
THINK_EVERY_S = 150.0
GONE_AFTER_S = 15.0          # how long after leaving a document its map or date stays


class Guide(QObject):
    """``host`` is the assistant. ``show`` may be called from any thread."""

    _show = Signal(object)
    _said = Signal(str)

    def __init__(self, host: Any, folder, *, calendars: tuple[str, ...] = (), level: str = "show", street_maps: bool = False) -> None:
        super().__init__(host)
        self.host = host
        self.agenda = Agenda(folder, calendars)
        self.workspaces = Workspaces(folder)
        self.foresight = Foresight(host.braid, self.agenda, self.workspaces)
        self.level = level if level in LEVELS else "show"
        self.standing: dict[str, Showing] = {}
        host.manager.afresh |= {ASKED, DAY, MAP, PLAN}
        self._thought = -1e9
        self._of: tuple[str, float] = ("", 0.0)     # what the window that came by itself belongs to, and when that was last in front
        self._later: Optional[tuple[Attention, str]] = None     # read while she was speaking, and not yet looked into
        self._subjects: list[str] = []
        self.keep: Callable[[str, Any], None] = lambda name, value: None   # remembers a choice for next time
        self.set_streets(street_maps, tell=False)
        self._show.connect(self._put_up)
        self._said.connect(host.say)
        home = next((line for line in reversed(host.memory.lines()) if line.lower().startswith("home is ")), "")
        self._home = home[8:].rstrip(".")

    def start(self) -> None:
        self.agenda.refresh(force=True)
        # The list of places is read before it is needed, away from the thread that draws.
        def ready() -> None:
            found = look_up(self._home) if self._home else look_up("London")
            if self._home:
                self.foresight.atlas.home = found
        threading.Thread(target=ready, name="aurelia-places", daemon=True).start()

    # -- choices ----------------------------------------------------------------------------------------------
    def set_level(self, level: str) -> None:
        self.level = level
        self.keep("foresight", level)

    def set_streets(self, on: bool, tell: bool = True) -> None:
        if on:
            streets().on = True
        elif streets().on:
            streets().forget()
        self.foresight.streets = on
        if tell:
            self.keep("streets", on)
            shown = self.standing.get(MAP)
            if shown and shown.places:
                self.show(self.foresight.map(shown.places[0], along=shown.places[1:]), quiet=True)

    # -- by itself ----------------------------------------------------------------------------------------------
    def quiet_enough(self) -> bool:
        host = self.host
        return not (host.aside or host.senses.paused or host.talk.busy or host.speaker.current or host.bar.isVisible() or host.asker.card or host.manager.director.active)

    def read(self, attention: Attention, title: str) -> None:
        """The person rested on something."""
        self.foresight.on = self.level != "off" and self.quiet_enough()
        self._later = (attention, title) if self.level != "off" and not self.foresight.ready() else None
        showing = self.foresight.read(attention, title)
        study = self.host.research.scholar.look if getattr(self.host, "research", None) else None
        if showing is not None and showing.kind.startswith("map") and study is not None and study.about == "map":
            return                              # they are on a map already, and what it shows is being told
        if showing is not None:
            self.show(showing)
        elif self.level == "think":
            self._think_along(attention)

    def tick(self) -> None:
        """Every few seconds: what is about to begin."""
        self.agenda.refresh()
        self._clear_away()
        if self.level == "off" or not self.quiet_enough():
            return
        for event, stage in self.agenda.due()[:1]:
            self.show(self.foresight.prepare(event.title, event, stage))
            return
        if self._later:     # what they are on now, unless they went on to something else
            attention, title = self._later
            now = self.host.attention
            if now and now.subject == attention.subject:
                self.read(attention, title)
            else:
                self._later = None

    def _clear_away(self) -> None:
        """A window that came by itself goes when the person has been on something else for a while."""
        subject, last = self._of
        now = self.host.attention
        if not subject or now and now.subject == subject:
            self._of = (subject, time.monotonic())
        elif time.monotonic() - last > GONE_AFTER_S:
            manager, busy = self.host.manager, False
            for name in [name for name in self.standing if name != ASKED]:
                story = manager.stories.get(name)
                if story and (story.under_pointer or manager.director.storyline == name):
                    busy = True
                    continue
                manager.take_back(name)
                self.standing.pop(name)
            if not busy:
                self._of = ("", 0.0)

    def _think_along(self, attention: Attention) -> None:
        """Lets a model speak up unasked, when there is something to connect and nobody is waiting."""
        brain = self.host.talk.brain
        if attention.subject and attention.subject not in self._subjects[-3:]:
            self._subjects = [*self._subjects, attention.subject][-3:]
        if brain is None or len(self._subjects) < 2 or time.monotonic() - self._thought < THINK_EVERY_S or not self.quiet_enough():
            return
        self._thought = time.monotonic()
        self._subjects = self._subjects[-1:]
        self.host.talk.muse(f"They are now reading {attention.subject}: “{(attention.sentence or attention.text)[:600]}”")

    # -- showing -------------------------------------------------------------------------------------------------
    def show(self, showing: Showing, quiet: bool = False) -> None:
        self._show.emit((showing, quiet))

    def _put_up(self, given: tuple[Showing, bool]) -> None:
        showing, quiet = given
        self.foresight.was_shown(showing)
        # One at a time: what was brought up before makes room.
        for story in [s for s in self.standing if s != ASKED or showing.story == ASKED]:
            self.host.manager.take_back(story)
            self.standing.pop(story)
        self.host.manager.take_back(showing.story)
        self.standing[showing.story] = showing
        self._of = (self.host.attention.subject if self.host.attention else "", time.monotonic()) if showing.story != ASKED and not quiet else ("", 0.0)
        scene = dict(showing.scene)
        if quiet:
            scene.pop("briefing", None)
        self.host._on_scene(scene)
        self.host.manager.open_all(showing.story)
        first = showing.places[0] if showing.places else None
        if showing.kind == "map" and first and first.street and not first.exact and streets().on:
            streets().locate(first.full, lambda spot: self._found(showing, spot))

    def _found(self, showing: Showing, spot: Optional[tuple[float, float]]) -> None:
        """The house itself, once its address was looked up."""
        if spot is None or self.standing.get(showing.story) is not showing:
            return
        from dataclasses import replace
        exact = replace(showing.places[0], lat=spot[0], lon=spot[1], exact=True)
        self.show(self.foresight.map(exact, along=showing.places[1:]), quiet=True)

    # -- answers ----------------------------------------------------------------------------------------------------
    def outbound(self, message: dict) -> bool:
        """Something was pressed or closed on one of these windows. True when it was one of them."""
        showing = self.standing.get(message.get("storyline_id", ""))
        if showing is None:
            return False
        kind = message.get("type")
        if kind == "WINDOW_CLOSED" and message.get("window_id") in ("map", "day", "plan") or kind == "SCENE_RESOLVE" and message.get("resolved_by") == "user":
            self.foresight.put_away(showing.key)
        elif kind == "USER_ACTION":
            self._pressed(showing, message["action_id"])
        return True

    def _pressed(self, showing: Showing, action: str) -> None:
        # Pressed twice, it is still done once: the card goes as soon as it has been answered.
        if action in ("open", "keep", "no", "finished"):
            QTimer.singleShot(0, self, lambda: self.host.manager.take_back(showing.story))
            self.standing.pop(showing.story, None)
        if showing.trip and action in ("pages", *KINDS):
            row = next(w for w in showing.scene["windows"] if w["id"] == "do")["payload"]["actions"]
            self._open_pages(showing, " ".join(a["id"] for a in row if a["id"] in KINDS) if action == "pages" else action)
        elif showing.trip and action == "schedule":
            events = [event for stop in showing.trip.stops for event in stop.events if event.source == "seen"]
            for event in events:
                self.agenda.add(moved(event, "said"))
            self.host.say(f"{len(events)} thing{'s are' if len(events) != 1 else ' is'} on your schedule.")
            self._used(showing, ["schedule"])
        elif action == "streets":
            self.set_streets(True)
        elif action == "browse":
            self._open([self._web_map(showing)])
        elif action == "way":
            a, b = showing.places[1], showing.places[0]
            self._open([f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route={a.lat:.5f}%2C{a.lon:.5f}%3B{b.lat:.5f}%2C{b.lon:.5f}"])
        elif action == "open" and showing.plan:
            self._open([item.what for item in showing.plan.items])
        elif action == "keep" and showing.event:
            self.agenda.add(moved(showing.event, "said"))
            self.host.say("It is on your schedule.")
        elif action == "ready" and showing.event:
            self.show(self.foresight.prepare(showing.event.title, showing.event))
        elif action == "finished" and showing.event:
            self.agenda.finish(showing.event.title)
            self.host.say("Done. One less.")
        elif action == "no":
            self.foresight.put_away(showing.key)

    @staticmethod
    def _web_map(showing: Showing) -> str:
        place = showing.places[0]
        if place.street and not place.exact:
            return f"https://www.openstreetmap.org/search?query={quote(place.full)}"
        return f"https://www.openstreetmap.org/?mlat={place.lat:.5f}&mlon={place.lon:.5f}#map={16 if place.exact else 12}/{place.lat:.5f}/{place.lon:.5f}"

    def _open(self, things: list[str]) -> None:
        """Opens what was pressed, one after the other. Whatever is risky still asks for itself."""
        def work() -> None:
            missed = []
            for what in things:
                try:
                    outcome = self.host.operator.open(what)
                except Exception as error:   # stopped by the person, or no hands on this computer
                    log.info("Opening stopped: %s", error)
                    return
                if not outcome.ok:
                    missed.append(re.sub(r"^https?://", "", what)[:60])
            if missed:
                self._said.emit(f"I could not open {', '.join(missed[:3])}.")
        threading.Thread(target=work, name="aurelia-open", daemon=True).start()

    # -- in words ------------------------------------------------------------------------------------------------------
    def obey(self, order: Command) -> bool:
        say, text = self.host.say, order.text
        if order.name == "agenda":
            days = 1 if re.search(r"\b(today|tonight)\b", text, re.IGNORECASE) else 2 if "tomorrow" in text.lower() else 7
            showing = self.foresight.schedule(days, {1: "Today", 2: "Today and tomorrow"}.get(days, "What is coming up"))
            if showing:
                self.show(showing)
            else:
                say("Nothing that I know of." + ("" if self.agenda.calendars else " Give me your calendar with --calendar, or tell me what is on."))
        elif order.name == "remind":
            event = self.agenda.note(text)
            if event is None:
                return False
            say(f"{event.title}, {event.when(self.agenda._now())}. I will speak up.")
        elif order.name == "home":
            place = look_up(text)
            if place is None:
                return False
            self.foresight.atlas.home = place
            self.host.memory.add(f"Home is {place.full}")
            say(f"Home is {place.name}. I will measure from there.")
        elif order.name == "map":
            place = look_up(text) if text.lower() not in ("this", "that", "it", "here", "there") else self._here()
            if place is None:
                return False
            self.show(self.foresight.map(place, self.host.attention.subject if self.host.attention else ""))
        elif order.name == "route":
            places = ends_of(text)
            if len(places) < 2:
                return False
            self.show(self.foresight.map(places[0], along=places[1:4], way=True))
        elif order.name == "save_workspace":
            found = self.workspaces.save(text, what_is_open(self.host.operator.windows(), _own_pid()))
            say(f"Saved {len(found)} things as {text}. Say set up for {text} to have them back." if found else "I see no open windows I could keep.")
        elif order.name == "prepare":
            self.show(self._trip_in(text) or self.foresight.prepare(text))
        elif order.name == "trip":
            words = re.split(r",? and (?:then )?open\b", text, maxsplit=1, flags=re.IGNORECASE)
            showing = self.foresight.trip(words[0])
            if showing is None:
                say("Where to? Name a place, or let me read something about the trip first.")
                return True
            self.show(showing)
            if len(words) > 1:
                self._open_pages(showing, words[1])
        elif order.name == "pages":
            named = re.split(r"\b(?:in|to|for|from)\b", text, maxsplit=1, flags=re.IGNORECASE)
            standing = self.standing.get(PLAN)
            showing = standing if standing and standing.trip and len(named) == 1 else self.foresight.trip(named[1] if len(named) > 1 else "")
            if showing is None or not self._open_pages(showing, named[0]):
                return False
        elif order.name == "finished":
            event = self.agenda.finish(text)
            if event is None:
                return False
            say(f"{event.title}: done.")
        elif order.name in ("streets_on", "streets_off"):
            self.set_streets(order.name == "streets_on")
            say("Streets are on. They come from OpenStreetMap." if order.name == "streets_on" else "Streets are off.")
        else:
            return False
        return True

    def _trip_in(self, text: str) -> Optional[Showing]:
        """Getting ready for a journey is a trip, when something is known about its days."""
        showing = self.foresight.trip(text) if kind_of(text) == "travel" else None
        return showing if showing and showing.trip.first else None

    def _open_pages(self, showing: Showing, words: str = "") -> bool:
        """The pages these words name, or all of them. Asked for in words or by a button, so they open."""
        pages = showing.trip.pages
        wanted = [kind for kind in KINDS if kind[:-1] in words.lower() and kind in pages] or ([] if re.search(r"hotel|train|flight", words, re.IGNORECASE) else list(pages))
        self._open([pages[kind].what for kind in wanted])
        self._used(showing, wanted)
        return bool(wanted)

    def _used(self, showing: Showing, done: list[str]) -> None:
        """A row of buttons takes one answer. What is left to do stays up, ready to be pressed."""
        window = next((w for w in showing.scene["windows"] if w["id"] == "do"), None)
        if window is None or self.standing.get(showing.story) is not showing:
            return
        left = [action for action in window["payload"]["actions"] if action["id"] not in done]
        rest = [action["id"] for action in left if action["id"] in KINDS]
        left = [{**action, "label": f"Open the other {len(rest)}"} if action["id"] == "pages" and done != ["schedule"] else action
                for action in left if action["id"] != "pages" or len(rest) > 1]
        window["payload"]["actions"] = left
        if left:
            scene = {key: value for key, value in showing.scene.items() if key not in ("briefing", "links")} | {"windows": [window]}
            QTimer.singleShot(0, self, lambda: self.standing.get(showing.story) is showing and self.host.manager.handle(scene))

    def _here(self):
        from ..mind.places import find
        attention = self.host.attention
        return next(iter(find(f"{attention.sentence} {attention.thing}", around=attention.text) or find(attention.text)), None) if attention else None

    # -- for a model ---------------------------------------------------------------------------------------------------------
    def show_map(self, place: str, also: list[str]) -> tuple[bool, str]:
        found = look_up(place)
        if found is None:
            return False, f"No place called {place} is known. Give a city with its country, or coordinates as \"38.72, -9.14\"."
        others = [p for p in (look_up(name) for name in also[:4]) if p]
        showing = self.foresight.map(found, along=others, story=ASKED)
        self.show(showing, quiet=True)
        return True, "The map is up. " + " ".join(showing.said)

    def put_down(self, what: str) -> tuple[bool, str]:
        event = self.agenda.note(what)
        return (True, f"Kept: {event.title}, {event.when(self.agenda._now())}.") if event else (False, "It has no date or time that can be read. Say when, such as \"Friday 15:00\".")

    def prepare(self, task: str) -> tuple[bool, str]:
        showing = self._trip_in(task) or self.foresight.prepare(task)
        self.show(showing, quiet=True)
        if showing.trip:
            days = "; ".join(f"{when}: {what}" for when, what, _ in showing.trip.days())
            return True, f"The itinerary, a map and buttons for the booking pages are up. {days}. {' '.join(showing.said[1:])}"
        items = [item.name for item in showing.plan.items]
        return True, f"A card with what goes with it is up: {', '.join(items) or 'nothing to open yet'}. They press to open it."


def _own_pid() -> int:
    import os
    return os.getpid()


__all__ = ["DAY", "Guide", "LEVELS", "MAP", "PLAN", "kind_of"]
