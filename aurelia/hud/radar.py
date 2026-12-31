"""A window that goes on following: one aircraft, one flight, or what is in the air around a place."""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Optional

from .. import quiet
from ..mind import fetch
from ..mind.lookup import COMPANY, PRIVATE, Found
from ..mind.places import Place, distance_km, heading, look_up
from ..mind.scholar import Look
from ..mind.skies import called, where
from ..sense.snap import Target
from ..spatial.storyteller import Story

STORY = "aurelia-radar"
EACH_S, LONGEST_S = 12.0, 15 * 60       # what these networks ask of their guests, and long enough for a landing
FOLLOWED = ("Now", "Flight", "From", "To", "Type", "Owner", "Number", "Stationed at")


class Radar:
    def __init__(self, research: Any) -> None:
        self.research, self.host = research, research.host
        self._run = 0
        self._wake = threading.Event()
        self.trail: list[tuple[float, float]] = []

    @property
    def lookup(self) -> Any:
        return self.research.scholar.lookup

    def close(self) -> None:
        self._run += 1
        self._wake.set()

    def rest(self) -> None:
        """Follows nothing until the next time it is asked. What was on its way is not shown any more."""
        self.close()

    # -- on the window's thread
    def follow(self, words: str) -> None:
        """By its tail number, or a flight number."""
        from ..mind.lookup import TAIL
        name = re.sub(r"\s", "", words.upper())
        self._start(lambda: self.lookup.aircraft(name) if TAIL.fullmatch(name) else self.lookup.flight(name), name)

    def over(self, words: str) -> None:
        """What flies above a place, or above home."""
        spot = self.host.guide.foresight.atlas.home if not words or words in ("me", "here", "us", "home", "my house", "my home") else look_up(words)
        if spot is None:
            self.host.say("Where is that? Say: home is Boston, and I know what is above you." if not words or len(words) < 9 else f"I do not know where {words} is.")
            return
        self._start(lambda: self._around(spot), spot.name)

    def _start(self, ask: Callable[[], Optional[Found]], name: str) -> None:
        if not self.research.scholar.online:
            self.host.say("Looking things up is turned off, so I cannot ask the trackers.")
            return
        self.close()
        self._wake, self.trail = threading.Event(), []
        self.host.reticle.set_state("think")
        quiet.start(threading.Thread(target=self._go, args=(self._run, ask, name, self._wake), name="aurelia-radar", daemon=True))

    # -- on its own thread
    def _around(self, spot: Place) -> Found:
        flying = self.lookup.skies.near(spot.lat, spot.lon)
        if not flying and not self.lookup.skies.answered:
            return Found(spot.name)
        found = Found(spot.name, "sky", f"In the air around {spot.name}")
        known = [one for one in flying if one.public]
        distance = lambda one: distance_km(spot, Place("it", lat=one.lat, lon=one.lon))
        found.facts = {"In the air": f"{len(flying)} within 90 km", **{one.call or one.number: f"{called(one.kind) + ', ' if one.kind else ''}{where(one).split(', ')[0]}, {distance(one):.0f} km {heading(spot, Place('it', lat=one.lat, lon=one.lon))}" for one in known[:6]}}
        found.spots = [{"lat": spot.lat, "lon": spot.lon, "label": spot.name}, *({"lat": one.lat, "lon": one.lon, "label": one.call if one.public else called(one.kind) or "aircraft"} for one in flying[:36])]
        found.links = [("Open the live map", f"https://globe.adsb.lol/?lat={spot.lat:.3f}&lon={spot.lon:.3f}&zoom=9")]
        found.sources = [flying[0].who] if flying else ["adsb.lol"]
        return found

    def _go(self, run: int, ask: Callable[[], Optional[Found]], name: str, wake: threading.Event) -> None:
        began, first, missed = time.monotonic(), True, 0
        while run == self._run and time.monotonic() - began < LONGEST_S:
            found = ask()
            if run != self._run:
                return
            if found is None or found.empty:
                if first:
                    self.research._say.emit(fetch.cannot("ask the trackers") if fetch.unreached(began) else "The trackers do not answer just now. Ask me again in a minute." if not self.lookup.skies.answered else f"No tracker knows {name}.")
                    self._calm()
                    return
            elif not first and not self._moving(found) and "on the ground" not in found.facts.get("Now", "") and missed < 5:
                missed += 1                             # out of earshot for a moment: what was last heard stays
            else:
                missed = 0
                self.host._scene.emit(self.scene(found, first))
                if first:
                    self.research.record.add("tracking", name=name, sources=found.sources, now=found.facts.get("Now", found.facts.get("In the air", "")))
                    self._calm()
                    self.research._say.emit(self.words(found))
                if not self._moving(found):
                    return
            first = False
            if wake.wait(EACH_S) or not self._is_up() or self.host.ignoring:
                return

    def _calm(self) -> None:
        """The reticle is done thinking."""
        self.research._told.emit("state", Look(Target("word", (0, 0, 1, 1)), ("radar",), 0.0, state="ready"))

    @staticmethod
    def _moving(found: Found) -> bool:
        return "In the air" in found.facts or bool(re.search(r"feet|km/h|above the ground", found.facts.get("Now", "")))

    def _is_up(self) -> bool:
        held = self.host.manager.stories.get(STORY)
        return held is not None and held.state == "open"

    @staticmethod
    def words(found: Found) -> str:
        facts = found.facts
        if "In the air" in facts:
            near = next(((k, v) for k, v in facts.items() if k != "In the air"), None)
            return f"{'One aircraft is' if facts['In the air'].split()[0] == '1' else facts['In the air'].split()[0] + ' aircraft are'} within 90 kilometres of {found.name}." + (f" The nearest airliner is {near[0]}: {near[1]}." if near else "")
        if facts.get("Owner") in (PRIVATE, COMPANY):
            return f"{found.title} is {facts['Owner']}, so I do not follow where it goes."
        way = f", from {facts['From'].split(' (')[0]} to {facts['To'].split(' (')[0]}" if "From" in facts and "To" in facts else ""
        if way and facts["From"] == facts["To"]:
            way = f", out of {facts['From'].split(' (')[0]} and back"
        now = facts.get("Now", "")
        said = f"{found.title}{way}: {now}." if now else f"{found.title}{way}."
        if "Stationed at" in facts and "feet" not in now:
            said += f" It is stationed at {facts['Stationed at'].split(', ')[0]}."
        return said[:300]

    def scene(self, found: Found, first: bool) -> dict:
        story = Story(STORY, found.title[:100], ttl_seconds=900)
        rows = {k[:60]: str(v)[:200] for k, v in found.facts.items()} if "In the air" in found.facts else {k: found.facts[k][:200] for k in FOLLOWED if k in found.facts}
        if found.spots:
            pins = [{"id": f"p{n}", "label": str(s["label"])[:60], "lat": s["lat"], "lon": s["lon"], "severity": "warning" if n == 0 else "info"} for n, s in enumerate(found.spots[:38])]
            routes = [{"from_pin": "p1", "to_pin": "p0", "label": ""}, {"from_pin": "p0", "to_pin": "p2", "label": ""}] if "From" in found.facts and len(pins) == 3 else []
            story.card("map", "map_pin", "Live" if self._moving(found) else "Where it is", {"pins": pins, "region": "", "routes": routes}, slot="primary_left")
        story.entity("facts", found.title[:110], "generic", found.title[:110], rows, subtitle=f"asked again every {EACH_S:.0f} seconds" if self._moving(found) else "from the open trackers", slot="secondary_right", severity="info")
        links = {f"r{n}": label for n, (label, address) in enumerate(found.links[:4]) if address.startswith("https://")}
        self.pages = {f"r{n}": address for n, (_, address) in enumerate(found.links[:4])}
        if links:
            story.actions("do", "Go further", links, primary=next(iter(links)))
        for source in dict.fromkeys(found.sources or ["adsb.lol"]):
            story.source(source)
        return story.build()

    def pressed(self, action: str) -> None:
        if address := getattr(self, "pages", {}).get(action):
            self.host.guide._open([address])
