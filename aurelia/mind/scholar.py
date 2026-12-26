"""From "what is that?" to knowing it: analysing, naming, researching, linking, and learning what was missing.

The longer the pointer rests on a thing, the further she goes:

1. **a glance** names it: what a picture shows, which app it is, whose aircraft, where a map is looking;
2. **a rest** looks it up: a picture, the facts, the best page, and what of it was met before;
3. **a longer rest** digs: where it lives on a map, the news, the parts of the picture, every kind of it.

When a name is only a kind ("a helicopter") she gets the list of all of them, makes a database of it, and looks
again. Each step says so on the screen. Everything here runs on a thread of its own; ``tell`` and ``show`` carry
results to the HUD. A step that is no longer wanted, because the person went on, is not begun.
"""

from __future__ import annotations

import base64
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..sense import apps
from ..sense.snap import Target
from ..spatial.storyteller import Story
from .braid import Braid
from .eyes import PEOPLE, PLAIN, Eyes, Guess, Sight, crop, ready
from .knowledge import Knowledge
from .lookup import TAIL, Found, Lookup, sentences, shop_links, spot_in_address
from .places import nearest
from .record import Record

log = logging.getLogger("aurelia.mind")
STORY = "aurelia-found"
REST_S, DIG_S = 1.6, 4.5
#: A name that is only a kind. More is learned about which one it is.
KINDS = {"helicopter", "airplane", "airliner", "aircraft", "fighter jet", "beetle", "butterfly", "moth", "spider", "bird", "fish", "snake", "lizard", "frog", "mushroom", "tree", "flower",
         "motorcycle", "truck", "tank", "ship", "boat", "sailboat", "steam locomotive", "locomotive", "train", "tractor", "submarine", "rocket", "satellite", "telescope", "castle", "bridge", "guitar", "camera", "smartphone",
         "shark", "whale", "owl", "duck", "parrot", "monkey", "turtle", "crab", "bee", "ant", "fly", "wasp", "dragonfly", "cheese", "bread", "wine", "cactus", "rifle", "sword", "dinosaur"}
#: Things one buys: the page that sells and the page that judges it are worth having.
WARES = {"thing", "vehicle", "car"}
SHOWN = {"car": "Car", "dog": "Dog", "cat": "Cat", "bug": "Insect or spider", "animal": "Animal", "sky": "Sky", "place": "Place", "vehicle": "Vehicle", "food": "Food", "plant": "Plant", "thing": "Object", "screen": "Icon or screen", "own": "Yours"}


@dataclass
class Look:
    """One thing being looked at, and what has come of it."""

    target: Target
    key: tuple
    began: float
    about: str = ""                         # picture, app, aircraft, map, words
    state: str = "analyzing"                # analyzing, named, researching, ready, nothing
    name: str = ""
    sort: str = ""
    sure: str = ""
    trait: str = ""
    sight: Optional[Sight] = None
    picture: Any = None
    jpeg: bytes = b""
    found: Optional[Found] = None
    rows: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)
    ties: list[str] = field(default_factory=list)
    parts: list[tuple[Guess, tuple[int, int, int, int]]] = field(default_factory=list)
    record: str = ""
    depth: int = 0


def picture_like(target: Target) -> bool:
    """Whether what it shows matters more than what it is called."""
    x, y, w, h = target.rect
    return min(w, h) >= 36 and max(w, h) <= 2600 and (target.kind == "image" or target.kind == "shape" and min(w, h) >= 60 or target.source == "vision")


class Scholar:
    """``see(rect)`` gives (blue-green-red pixels, JPEG) of a place on the screen, or None.
    ``tell(what, look)`` with what one of state, say, notice; ``show(scene)`` puts windows up."""

    def __init__(self, *, eyes: Eyes, lookup: Lookup, knowledge: Knowledge, braid: Braid, record: Record, see: Callable[[tuple], Optional[tuple[Any, bytes]]],
                 tell: Callable[[str, Any], None], show: Callable[[dict], None], online: bool = True, rest: tuple[float, float] = (REST_S, DIG_S), projects: Callable[[], list[str]] = list) -> None:
        self.eyes, self.lookup, self.knowledge, self.braid, self.record = eyes, lookup, knowledge, braid, record
        self._see, self._tell, self._show, self.online, self._projects = see, tell, show, online, projects
        self.rest_s, self.dig_s = rest
        self.look: Optional[Look] = None
        self.standing: Optional[Look] = None            # what the windows on the screen are about
        self._wake, self._lock = threading.Condition(), threading.Lock()
        self._next: Optional[tuple[Target, str]] = None
        self._thread: Optional[threading.Thread] = None
        self._open, self._said = True, {}
        self.fetching = ""

    def close(self) -> None:
        with self._wake:
            self._open = False
            self._wake.notify_all()

    # -- asked from outside
    def on(self, target: Optional[Target], address: str = "") -> None:
        """The reticle locked on to this, or left."""
        with self._wake:
            key = target.key() if target else None
            if self.look and self.look.key == key:
                return
            self._next = (target, address) if target and not target.private else None
            self.look = Look(target, key, time.monotonic()) if self._next else None
            if self._thread is None and self._next:
                self._thread = threading.Thread(target=self._run, name="aurelia-scholar", daemon=True)
                self._thread.start()
            self._wake.notify_all()

    def rows(self) -> tuple[tuple[str, str, str], ...]:
        """What the box beside the reticle says of it now."""
        look = self.look
        if look is None or not look.about:
            return ()
        if look.state == "analyzing":
            return (("Looks", "ANALYZING…", "change"),)
        if not look.name:
            return ()
        head = look.name + (f"  ({look.sure})" if look.sure == "likely" else "")
        rows = [("This is" if look.sure != "likely" else "Looks like", head[:120], "agree" if look.sure != "likely" else "")]
        if look.trait:
            rows.append(("It is", look.trait, ""))
        rows += [(k, v[:160], "") for k, v in list(look.rows.items())[:5]]
        if look.state == "researching":
            rows.append(("Status", "RESEARCHING…", "change"))
        if look.ties:
            rows.append(("Linked to", look.ties[0][:160], "agree"))
        return tuple(rows)

    # -- the work
    def _still(self, look: Look) -> bool:
        return self._open and self.look is look

    def _wait(self, look: Look, seconds: float) -> bool:
        """Until the pointer has rested so long. False when it went on."""
        with self._wake:
            while self._still(look) and (left := look.began + seconds - time.monotonic()) > 0:
                self._wake.wait(left)
        return self._still(look)

    def _run(self) -> None:
        while self._open:
            with self._wake:
                while self._open and self._next is None:
                    self._wake.wait(30)
                    self.eyes.rest()
                if not self._open:
                    return
                (target, address), self._next = self._next, None
                look = self.look
            if look is None or look.target is not target:
                continue
            try:
                self._study(look, address)
            except Exception as error:      # a study that fails must not end the thread
                log.exception("A study failed")
                self.record.add("error", where="scholar", error=f"{type(error).__name__}: {error}", of=look.record)

    def _state(self, look: Look, state: str) -> None:
        look.state = state
        if self._still(look):
            self._tell("state", look)

    def _study(self, look: Look, address: str) -> None:
        if not self._name(look, address):
            look.about, look.state = "", "nothing"
            if self._still(look):
                self._tell("state", look)
            return
        look.ties = self._ties(look)
        self._state(look, "named")
        self.record.add("named", name=look.name, sort=look.sort, sure=look.sure, trait=look.trait, about=look.about, of=look.record,
                        guesses=[[g.name, round(g.score, 3)] for g in look.sight.guesses] if look.sight else None, ms=round((time.monotonic() - look.began) * 1000))
        if look.sort == "screen" and look.about == "picture" or not self._wait(look, self.rest_s):
            return
        self._research(look)
        if self._wait(look, self.dig_s):
            self._dig(look)

    # -- 1: naming
    def _name(self, look: Look, address: str) -> bool:
        target, spot = look.target, spot_in_address(address)
        label = " ".join(f"{target.label} {target.text}".split())[:400]
        look.record = self.record.add("saw", label=target.label, sort=target.kind, app=target.app, window=target.window, source=target.source, rect=[round(v) for v in target.rect])
        if spot and target.kind in ("image", "shape", "window", "panel"):
            near = nearest(*spot)
            look.about, look.name, look.sort, look.sure = "map", near.full if near else f"{spot[0]:.3f}, {spot[1]:.3f}", "place", "sure"
            look.rows = {"At": f"{spot[0]:.4f}, {spot[1]:.4f}"}
            return True
        if app := self._app(target):
            look.about, look.name, look.sort, look.sure, look.rows = "app", app.pop("App"), "screen", "sure", app
            return True
        if picture_like(target) and ready():
            look.about = "picture"
            self._state(look, "analyzing")
            got = self._see(target.rect)
            if got is None:
                return False
            look.picture, look.jpeg = got
            look.sight = self.eyes.see(look.picture)
            self.record.add("looked", picture=look.jpeg, of=look.record, ms=round(look.sight.ms))
            best = look.sight.best
            number = TAIL.search(label.upper()) if best and best.sort == "vehicle" else None
            if number:
                look.about, look.name, look.sort, look.sure = "aircraft", number.group(), "aircraft", "sure"
                return True
            if best is None or best.name.lower() in PLAIN or best.name.lower() in PEOPLE:
                return False
            if look.sight.sure == "no":
                _, fresh = self.knowledge.need(f"what is in {target.window or target.app or 'this picture'}", "I looked and could not name it", "know")
                look.name, look.sure = "", "no"
                return False
            look.name, look.sort, look.sure = best.name if look.sight.sure == "sure" else look.sight.words(), best.sort, look.sight.sure
            look.trait = self.eyes.traits(look.sight)
            return True
        number = TAIL.search(label) if len(label) < 80 else None
        if number and re.search(r"\d", number.group()) and target.kind in ("word", "line", "link"):
            look.about, look.name, look.sort, look.sure = "aircraft", number.group(), "aircraft", "likely"
            return True
        note = self.knowledge.get(target.label.strip(" .,:;")) if target.kind in ("word", "link") else None
        if note:
            look.about, look.name, look.sort, look.sure = "words", note.name, note.sort, "sure"
            return True
        return False

    def _app(self, target: Target) -> Optional[dict[str, str]]:
        """An icon on the desktop, in the Start menu or on the taskbar stands for an app."""
        if target.kind not in ("control", "link", "image") or not target.label or not (target.extra.get("over") or target.window in ("Desktop", "Taskbar", "Start", "Search")):
            return None
        return apps.about(target.label)

    def _ties(self, look: Look) -> list[str]:
        """Where this was met before: on the storyboard, on another page, in what was learned."""
        out, here = [], look.target.window
        first = re.split(r" or |, ", look.name)[0]
        note = self.knowledge.get(first)
        with self.braid._lock:
            for thread in self.braid.threads.values():
                if thread.name in here:
                    continue
                said = next((b.text for b in reversed(thread.beads) if re.search(rf"\b{re.escape(first)}s?\b", b.text, re.IGNORECASE)), "")
                if said or first.casefold() in (n.casefold() for n in thread.names):
                    out.append(f"{thread.name}: “{said[:110]}”" if said else thread.name)
        if note and not out:
            out += [w for w in note.where if w not in here][:2]
        return out[:4]

    # -- 2: looking it up
    def _research(self, look: Look) -> None:
        known = self.knowledge.get(look.name)
        if look.about == "app":
            look.links = [("Its page", f"https://www.google.com/search?q={look.name.replace(' ', '+')}+official+site"), ("What is new", f"https://www.google.com/search?q={look.name.replace(' ', '+')}+release+notes")]
        elif self.online:
            self._state(look, "researching")
            if known is None and look.about == "picture":
                self._tell("notice", f"New to me: {look.name}. Researching it.")
            began = time.monotonic()
            look.found = self.lookup.aircraft(look.name) if look.about == "aircraft" else self.lookup.about(re.split(r" or |, ", look.name)[0], look.sort, news=False)
            self.record.add("looked_up", name=look.name, sources=look.found.sources, title=look.found.title, empty=look.found.empty, ms=round((time.monotonic() - began) * 1000), of=look.record)
            if look.found.empty:
                self.knowledge.need(look.name, "I found nothing about it", "know")
            else:
                look.rows = {**look.rows, **({"In short": look.found.line} if look.found.line else {}), **look.found.facts}
                look.links += look.found.links
                self.knowledge.settle(look.name)
        else:
            self.knowledge.need(look.name, "Looking things up is turned off", "know")
        self.knowledge.met(look.name, look.sort, sentences(look.found.text) if look.found else "", look.target.window)
        self.braid.add(look.target.window or look.target.app or "The desktop", f"{look.name}{f', {look.trait}' if look.trait else ''}", kind="seen", app=look.target.app)
        look.ties, look.depth = self._ties(look), 1
        self._state(look, "ready")
        if not self._still(look) or not (look.found and not look.found.empty or look.rows):
            return
        self.standing = look
        self._show(self.scene(look))

    # -- 3: digging
    def _dig(self, look: Look) -> None:
        kind = next((k for k in KINDS if look.about == "picture" and re.fullmatch(rf"(.* )?{k}", look.name.lower())), "")
        if kind and self.online:
            self._learn_kinds(look, kind)
        if look.picture is not None and self._still(look):
            look.parts = self.eyes.parts(look.picture, look.sight)
        if look.found and look.about == "picture" and self.online and self._still(look):
            look.found.news = self.lookup.news(re.split(r" or |, ", look.name)[0])
        look.depth = 2
        if self.standing is look and self._still(look):
            self.record.add("dug", name=look.name, parts=[g.name for g, _ in look.parts], news=len(look.found.news) if look.found else 0, spots=len(look.found.spots) if look.found else 0, of=look.record)
            self._show(self.scene(look))
            self._tell("state", look)

    def _learn_kinds(self, look: Look, kind: str) -> None:
        """A database for this one kind of thing, got by herself, and a second look with it."""
        if kind.replace(" ", "-") not in self.eyes.packs:
            self._tell("notice", f"I know this is a {kind}, but not which. Getting every {kind} there is.")
            self.fetching = kind
            began = time.monotonic()
            try:
                names = self.lookup.kinds(kind)
                if len(names) >= 8 and not self.eyes.can_name():
                    self.eyes.fetch_naming()
                added = self.eyes.add_pack(kind, names) if len(names) >= 8 else 0
            except (OSError, ValueError) as error:
                log.info("No names for %s: %s", kind, error)
                added = 0
            finally:
                self.fetching = ""
            self.record.add("learned", kind_of=kind, names=added, ms=round((time.monotonic() - began) * 1000), of=look.record)
            if not added:
                self.knowledge.need(f"kinds of {kind}", "I could not get a list of them", "names")
                return
            self._tell("notice", f"I can tell {added} kinds of {kind} apart now.")
        again = self.eyes.judge(look.sight.numbers)
        better = next((g for g in again.guesses if g.name.lower() != kind), None)
        if better and better.score > look.sight.guesses[0].score - 0.01:
            look.sight, look.name, look.sort, look.sure = again, better.name, "vehicle" if look.sort == "vehicle" else look.sort, "likely"
            self.record.add("named", name=look.name, sort=look.sort, sure="likely", after="learning", guesses=[[g.name, round(g.score, 3)] for g in again.guesses], of=look.record)
            look.found, look.rows = self.lookup.about(better.name, "", news=False), {}
            look.rows = {**({"In short": look.found.line} if look.found.line else {}), **look.found.facts}
            look.links = look.found.links
            self.knowledge.met(look.name, look.sort, sentences(look.found.text), look.target.window)
            self._state(look, "ready")

    # -- the windows
    def scene(self, look: Look) -> dict:
        """Everything found so far, as windows. Sent again as more is found; those already there stay where they are."""
        found, name = look.found, look.name
        story = Story(STORY, name[:100], ttl_seconds=240)
        picture = found.picture if found and found.picture else ""
        said = f"{'This is' if look.sure != 'likely' else 'This looks like'} {_an(name)}" + (f", {look.trait}" if look.trait else "") + "."
        if picture:
            story.card("picture", "image_canvas", (found.title or name)[:110], {"alt": (found.title or name)[:110], "image": picture, "caption": found.line[:200], "regions": []}, slot="primary_left")
        rows = {k[:60]: v[:300] for k, v in list(look.rows.items())[:10]}
        if look.trait:
            rows = {"It is": look.trait, **rows}
        if look.ties:
            rows["Linked to"] = "; ".join(look.ties)[:300]
        text = sentences(found.text, 2) if found else ""
        story.entity("facts", name[:110], "generic", name[:110], {**({"About": text[:300]} if text else {}), **rows}, subtitle=SHOWN.get(look.sort, look.sort.title())[:100], slot="secondary_right", severity="info")
        focus = "picture" if picture else "facts"
        story.say(said, focus)
        if text:
            story.say(sentences(found.text, 1, 220), "facts")
        elif look.about == "app":
            story.say(" ".join(f"{label} {rows[key]}." for key, label in (("Made by", "Made by"), ("Installed", "Installed on"), ("Updated", "Last updated on"), ("Verified", "Signature:")) if key in rows)[:300] or said, "facts")
        if found and found.spots:
            pins = [{"id": f"p{n}", "label": str(s["label"])[:60], "lat": s["lat"], "lon": s["lon"], "severity": "warning"} for n, s in enumerate(found.spots[:36])]
            routes = [{"from_pin": "p1", "to_pin": "p2", "label": ""}] if look.about == "aircraft" and len(pins) == 3 else []
            title = "Where it is" if look.about == "aircraft" else "Where it lives" if len(pins) > 1 else "Where it is"
            story.card("where", "map_pin", title, {"pins": pins, "region": found.facts.get("Seen in", "")[:200], **({"routes": routes} if routes else {})}, slot="primary_left")
            if found.facts.get("Seen in"):
                story.say(f"It has been seen in {_and(found.facts['Seen in'].split(', ')[:3])}.", "where")
        if look.ties:
            story.say(f"You met this before: {look.ties[0].replace('“', '').replace('”', '')}."[:300], "facts")
        if found and found.news:
            story.timeline("news", f"In the news: {name}"[:110], [{"id": f"n{n}", "ts": (row["at"] or "lately")[:40], "label": f"{row['title']}  ·  {row['source']}"[:200], "severity": "info"} for n, row in enumerate(found.news[:5])], slot="secondary_right")
            story.say(f"In the news: {found.news[0]['title'].rstrip('.')}, says {found.news[0]['source']}."[:300], "news", "n0")
        if look.parts and look.jpeg:
            height, width = look.picture.shape[:2]
            regions = [{"id": f"r{n}", "label": g.name[:60], "x": x / width, "y": y / height, "w": min(w / width, 1 - x / width), "h": min(h / height, 1 - y / height)} for n, (g, (x, y, w, h)) in enumerate(look.parts)]
            story.card("parts", "image_canvas", "What is in it", {"alt": "What is in it", "image": "data:image/jpeg;base64," + base64.b64encode(look.jpeg).decode(), "caption": ", ".join(g.name for g, _ in look.parts)[:200], "regions": regions}, slot="float_anchor")
            story.say(f"In the picture I also see {_and([_an(g.name) for g, _ in look.parts[:4]])}.", "parts")
        actions = self.actions(look)
        if actions:
            story.actions("do", "Go further", {key: label for key, (label, _) in list(actions.items())[:6]}, primary=next(iter(actions)))
        for source in (found.sources if found else ["This computer"]):
            story.source(source[:100])
        self._said[STORY] = said
        return story.build()

    @staticmethod
    def actions(look: Look) -> dict[str, tuple[str, str]]:
        """What can be opened: an id, its label and the address."""
        links = list(look.links)
        if look.found and look.found.news:
            links.append(("Read the news", look.found.news[0]["link"]))
        wares = [g.name for g, _ in look.parts if g.sort in WARES][:1] or ([look.name] if look.sort in WARES and look.about == "picture" else [])
        for ware in wares:
            links += [(f"{label}: {ware}"[:46], address) for label, address in shop_links(ware)]
        return {f"go{n}": (label, address) for n, (label, address) in enumerate(links[:6]) if address.startswith("https://")}

    # -- learning from the person
    def call_it(self, name: str) -> bool:
        """The person says what this is. It is known by that name from now on."""
        look = self.look if self.look and self.look.sight else self.standing
        if look is None or look.sight is None or look.sight.numbers is None:
            return False
        self.eyes.learn(name, look.sight.numbers)
        self.knowledge.met(name, "own", f"You told me this is {name}.", look.target.window).keep = "asked"
        self.record.add("taught", name=name, before=look.name, of=look.record)
        look.name, look.sort, look.sure = name, "own", "sure"
        self._state(look, "named")
        return True


def _an(name: str) -> str:
    """With its article, where a name wants one."""
    low = name.strip()
    if not low or low[0].isupper() or low.lower().startswith(("the ", "a ", "an ")) or re.search(r"[^s]s$", low) or low.lower() in ("pasta", "sushi", "guacamole", "grass", "snow", "bread", "cheese", "water", "coffee", "tea"):
        return low
    return f"{'an' if low[0].lower() in 'aeiou' else 'a'} {low}"


def _and(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)
