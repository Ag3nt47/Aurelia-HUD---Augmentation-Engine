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

from .. import quiet
from ..mind import fetch
from ..mind.agenda import Agenda, local_now
from ..mind.commands import Command
from ..mind.foresight import ASKED, DAY, MAP, PLAN, Foresight, Showing, moved
from ..mind.places import distance_km, ends_of, far, heard_as, heading, look_up
from ..mind.trip import KINDS
from ..mind.understanding import Attention
from ..mind.workspace import Workspaces, kind_of, what_is_open
from ..spatial.streets import streets

#: Words that name no place and stand for one: what the talk is on.
THAT = ("this", "that", "it", "here", "there", "that place", "this place", "that one", "this one")
WORKED_OUT_S = 600.0            # a place worked out from a photo is what "there" means for this long
BY_ROAD_KM = 1500.0             # up to here a route by road is offered, beyond it a trip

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
        self._last_place = None         # the place last shown or asked about: what "it" means in "how far is it from Tokyo"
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
            from PySide6.QtNetwork import QSslSocket
            QSslSocket.supportsSsl()            # reads in what a safe connection needs: the first piece of a map held the HUD up for over a second with it
        quiet.start(threading.Thread(target=ready, name="aurelia-places", daemon=True))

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
        watching = getattr(getattr(self.host, "research", None), "_video", None)
        if showing is not None and showing.kind.startswith("map") and watching is not None:
            return                              # a video is being followed: where it is stands in its own windows, once
        if showing is not None:
            self._unasked = showing.story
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
        if brain is None or getattr(self.host, "quiet", False) or len(self._subjects) < 2 or time.monotonic() - self._thought < THINK_EVERY_S or not self.quiet_enough():
            return
        self._thought = time.monotonic()
        self._subjects = self._subjects[-1:]
        self.host.talk.muse(f"They are now reading {attention.subject}: “{(attention.sentence or attention.text)[:600]}”")

    # -- showing -------------------------------------------------------------------------------------------------
    def show(self, showing: Showing, quiet: bool = False) -> None:
        self._show.emit((showing, quiet))

    def video_began(self) -> None:
        """A video is being followed now: a map she brought up unasked a moment before, from the page's title, makes room for the video's own."""
        story, self._unasked = getattr(self, "_unasked", ""), ""
        if story and story in self.standing and self.standing[story].kind.startswith("map"):
            self.host.manager.take_back(story)
            self.standing.pop(story, None)

    def _put_up(self, given: tuple[Showing, bool]) -> None:
        showing, quiet = given
        hushed = not quiet and showing.story != ASKED and getattr(self.host, "quiet", False) and not self.host.spoken_to()
        quiet = quiet or hushed
        self.foresight.was_shown(showing)
        # One at a time: what was brought up before makes room.
        for story in [s for s in self.standing if s != ASKED or showing.story == ASKED]:
            self.host.manager.take_back(story)
            self.standing.pop(story)
        self.host.manager.take_back(showing.story)
        self.standing[showing.story] = showing
        self._of = (self.host.attention.subject if self.host.attention else "", time.monotonic()) if showing.story != ASKED and not quiet else ("", 0.0)
        scene = dict(showing.scene)
        first_said = next((beat.get("say", "") for beat in (scene.get("briefing") or {}).get("beats", ())), "")
        if quiet:
            scene.pop("briefing", None)
        if hushed and first_said:
            self.host.remark(first_said, "AURELIA")      # one line, and no voice: she was not asked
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
        quiet.start(threading.Thread(target=work, name="aurelia-open", daemon=True))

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
            this = re.match(r"(?:this|that|it)\b(?: (?:to|on|in) (?:my |the )?(?:schedule|calendar|agenda|diary))?[\s,:]*(.*)", text, re.IGNORECASE | re.DOTALL)
            if this:                    # "remind me of this": what the reticle is on, and when it says, or when they say
                attention = self.host.attention
                about = " ".join(((attention.sentence or attention.thing) if attention else "").split())
                if not about:
                    say("Remind you of what? Rest the reticle on it, or say it.")
                    return True
                text = f"{this[1].strip()}: {about}" if this[1].strip() else about
            event = self.agenda.note(text)
            if event is None and this:
                say("I see no day or time in that. Say when, as in remind me of this tomorrow at nine.")
                return True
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
            place = look_up(text) if text.lower() not in THAT else self.meant()
            if place is None and text.lower() in THAT:
                if self.host.talk.brain is not None:
                    return False
                say("I know of no place here. Rest on its name, or say which place you mean.")
                return True
            if place is None:
                return False
            self._last_place, self._unasked = place, ""       # asked for: it stays when a video starts
            self.show(self.foresight.map(place, self.host.attention.subject if self.host.attention else ""))
        elif order.name == "route":
            places = ends_of(text)
            if len(places) < 2:
                return self._how_far(re.sub(r"^(?:it|that|this|there)\s+", "", text, flags=re.IGNORECASE))
            self._last_place = places[1]
            if len(places) == 2:
                self._say_far(places[0], places[1])
            self.show(self.foresight.map(places[0], along=places[1:4], way=True), quiet=len(places) == 2)
        elif order.name == "far":
            return self._how_far(text)
        elif order.name in ("directions", "directions_open"):
            return self._way(order)
        elif order.name == "weather":
            there = text.lower() in THAT
            place = self.meant() if there else (look_up(text) or heard_as(text)) if text else self.foresight.atlas.home or self._last_place
            if place is None:
                say("Where is there? Rest on the place, or name it." if there else "Where? I do not know your home yet. Say my home is, and the town." if not text else f"I do not know where {text} is.")
                return True
            self._last_place = place
            quiet.start(threading.Thread(target=self._weather, args=(place,), name="aurelia-weather", daemon=True))
        elif order.name == "time_in":
            place = self.meant() if text.lower() in THAT else look_up(text) or heard_as(text)
            if place is not None and not place.zone and (place.lat or place.lon):
                place = look_up(f"{place.lat:.4f}, {place.lon:.4f}") or place       # a spot she worked out: the clock of the town it is in
            there = place.clock() if place else None
            if there is None:
                say("Where is there? Rest on the place, or name it." if text.lower() in THAT and place is None else f"I do not know what time it is in {place.name}." if place else f"I do not know where {text} is.")
                return True
            here = local_now()
            ahead = (there.utcoffset() - here.utcoffset()).total_seconds() / 3600
            apart = "the same time as here" if not ahead else f"{abs(ahead):g} hour{'s' if abs(ahead) != 1 else ''} {'ahead of' if ahead > 0 else 'behind'} you"
            self._last_place = place
            say(f"It is {there:%H:%M} in {place.name}{'' if there.date() == here.date() else f', {there:%A}'}: {apart}.")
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

    def _how_far(self, text: str) -> bool:
        """From one place to another: both named, or one named and the other home, what the reticle is on, or the last map."""
        named = ends_of(text) if re.search(r"\b(?:from|to|and)\b", text, re.IGNORECASE) else []
        plain = re.sub(r"^(?:is|are|away|from|to)\s+", "", text.strip(), flags=re.IGNORECASE).strip(" ?.!").lower()
        there = named[1] if len(named) > 1 else self.meant() if plain in THAT else look_up(re.sub(r"^(?:from|to)\s+", "", text, flags=re.IGNORECASE))
        if there is None and plain in THAT and self.host.talk.brain is None:
            self.host.say("How far is what? Rest on the place, or name it.")
            return True
        if there is None:
            return False
        near = named[0] if len(named) > 1 else next((p for p in (self.foresight.atlas.home, self._here(), self._last_place) if p is not None and p.key != there.key), None)       # from home, where she knows it
        if near is None:
            self.host.say(f"From where? Say how far is {there.name} from another place, or tell me where home is.")
            return True
        self._say_far(near, there)
        self._last_place = there
        self.show(self.foresight.map(near, along=[there], way=True), quiet=True)
        return True

    def _weather(self, place) -> None:
        research, began = self.host.research, time.monotonic()
        try:
            got = research.scholar.lookup.weather_now(place.lat, place.lon) if research.scholar.online else {}
        except Exception as error:
            log.info("No weather: %s", error)
            got = {}
        if not got:
            research._say.emit(fetch.cannot(f"get the weather for {place.name}") if fetch.unreached(began) else f"I cannot get the weather for {place.name} just now.")
            return
        research._say.emit(f"In {place.name} it is {got['Now'].replace(', ', ' and ', 1)}. Tomorrow: {got['Tomorrow']}.")
        from ..spatial.storyteller import Story
        story = Story("aurelia-weather", f"Weather in {place.name}", ttl_seconds=90)
        story.card("weather", "table", f"Weather in {place.name}", {"columns": ["When", "What"], "rows": [[k, v] for k, v in got.items()], "caption": "From Open-Meteo, a moment ago"}, slot="secondary_right")
        self.host._scene.emit(story.build())

    def _say_far(self, near, there) -> None:
        km = distance_km(near, there)
        self.host.say(f"{there.name} is {far(km)} {heading(near, there)} of {near.name}, {km * 0.621371:,.0f} miles, in a straight line.")

    def _here(self):
        from ..mind.places import find
        attention = self.host.attention
        return next(iter(find(f"{attention.sentence} {attention.thing}", around=attention.text) or find(attention.text)), None) if attention else None

    def meant(self):
        """The place that "it", "that" and "there" stand for when nothing is named: one named under the reticle; where she
        worked the photo in front out to be; the landmark she found the picture to be of; where the playing video is; the
        place last shown or asked about. None when she knows of none."""
        from ..mind.places import Place
        here = self._here()
        if here is not None:
            return here
        research = self.host.research
        worked_out = research.proof.whereabouts.last
        if worked_out is not None and time.monotonic() - worked_out[0] < WORKED_OUT_S and worked_out[1].spot is not None:
            return worked_out[1].spot
        look = research.scholar.look or research.scholar.standing
        if look is not None and look.name and look.state != "nothing" and look.sort == "place" and look.sure != "no":
            spots = look.found.spots if look.found is not None else []
            name = re.split(r" or |, ", look.name)[0]
            if spots and (spots[0].get("lat") or spots[0].get("lon")):
                return Place(name, lat=float(spots[0]["lat"]), lon=float(spots[0]["lon"]), exact=True)
            if found := look_up(name):
                return found
        where = research.ambient.where
        if where is not None:
            return Place(where.name, where.country, lat=where.lat, lon=where.lon, exact=where.exact)
        return self._last_place

    def _way(self, order: Command) -> bool:
        """"How do I get there": how far it is and in which direction, the line on a map, and the offer of a route by road,
        which a routing site works out and she does not."""
        say = self.host.say
        if order.name == "directions_open":
            self._open([order.text])
            return True
        text = order.text.strip()
        there = self.meant() if text.lower() in THAT or not text else look_up(text) or heard_as(text)
        if there is None:
            if self.host.talk.brain is not None:
                return False
            say("Where to? Rest on the place, or name it.")
            return True
        home = self.foresight.atlas.home
        if home is None or home.key == there.key:
            say(f"From where? Say my home is, and the town, and I plot the way to {there.name}." if home is None else f"{there.name} is where you are.")
            return True
        km = distance_km(home, there)
        self._last_place = there
        self._say_far(home, there)
        self.show(self.foresight.map(home, along=[there], way=True), quiet=True)
        if km <= BY_ROAD_KM:
            say("I do not work out roads myself. Shall I open the route by road?")
            self.host.chat.offer = Command("directions_open", f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route={home.lat:.5f}%2C{home.lon:.5f}%3B{there.lat:.5f}%2C{there.lon:.5f}")
        else:
            say("That is a flight away. Shall I plan the trip?")
            self.host.chat.offer = Command("trip", there.name)
        return True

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
