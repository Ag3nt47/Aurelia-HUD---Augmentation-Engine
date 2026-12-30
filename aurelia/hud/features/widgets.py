"""Windows by one call each, and the words for them: "watch the processor", "pin that", "close that", "bring it back", "make it bigger".

The tool ``spawn_widget`` opens one, changes it, pins it, resizes it or takes it away (``aurelia.spatial.widget_call``
reads what it is given). A short-lived one is gone after its time and leaves nothing behind; a pinned one stays until
it is dismissed. One with a source of its own, as the processor or one program's memory, keeps itself up to date.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional

from PySide6.QtCore import QTimer

from ...mind.brain import Tool
from ...mind.commands import Command
from ...sense import gauges
from ...spatial.schema import SceneError, SceneSpawn, accept, to_wire
from ...spatial.widgets import VIEWS
from ...spatial.widgets.diff import ReadDiff
from ...spatial.widget_call import USUAL, Call, CallError, message, read, size_of, slug
from . import Feature, Offered

MOST = 5                    # of her widgets at once: what comes after takes the place of the oldest that is not pinned
KEPT = 8                    # closed windows that can be brought back
RECENT_S = 60.0             # so long after it came up, "that" is the window and not something on the screen
HISTORY = 100               # readings a live chart keeps: five minutes
WHILE_S = 5.0               # with less time left than this it is not refreshed any more: it is about to go
_IT = r"(?:it|that|this|that one|this one)"
_THAT = r"(?:it|that|that one)"
_THING = r"(?: (?:card|widget|window|panel|app|calculator))?"
_CARD = r"(?: (?:card|widget|panel|calculator))"       # what only her own small windows are called
_SIZE = r"(?:a (?:bit|little) )?(bigger|larger|taller|smaller|normal)(?: again)?"
_SOURCES = r"(?:cpu|processor|memory|ram|gpu(?: temperature| memory)?|graphics card(?: temperature)?|vram|battery|disk(?: space)?|network(?: speed)?)(?: (?:usage|load|use))?"

TOOL = Tool("spawn_widget", " ".join("""
    One small window at the edge of the HUD, for one thing worth seeing: a figure, a change in code, a chart, an alert, a text, a table, a list, steps, facts, a timeline or a map.
    spawn_widget opens it (the same title again replaces it), update changes its data, pin keeps it up, resize ({"size": "small|medium|large"}) and dismiss do what they say.
    data by type: metric_card {"value": 42, "unit": "ms", "note": "+3"} or {"items": [...]}; code_diff {"file", "before", "after"} or {"diff": unified diff}; chart {"kind": "line|bar", "categories": [...], "series": [{"name", "values"}]};
    alert or text {"message", "severity": "info|warning|critical"}; table {"columns", "rows"}; list {"items"}; steps {"steps": [{"title", "state"}]}; facts {"name": "value"}; timeline {"events": [{"time", "label"}]}; map {"points": [{"label", "lat", "lon"}]}.
    A metric_card or chart with {"source": "cpu|memory|gpu|vram|heat|battery|disk|network|process:NAME:cpu|process:NAME:memory"} keeps itself up to date.
    Left is for how things stand, right for what is being looked into. ttl_seconds: when it goes by itself, 0 for never.""".split()),
    {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["spawn_widget", "update", "pin", "resize", "dismiss"]},
        "type": {"type": "string", "enum": ["metric_card", "code_diff", "chart", "alert", "text", "table", "list", "steps", "facts", "timeline", "map"]},
        "title": {"type": "string", "description": "What it goes by in later calls."},
        "data": {"type": "object"},
        "position": {"type": "string", "enum": ["top_right", "top_left", "bottom_right", "bottom_left", "left", "right"]},
        "ttl_seconds": {"type": "integer", "description": f"{USUAL} if left out."}}, "required": ["action", "title"]})


@dataclass
class _Widget:
    scene: SceneSpawn
    until: Optional[float]                      # when it goes by itself; None while it is pinned
    source: str = ""
    past: deque = field(default_factory=lambda: deque(maxlen=HISTORY))
    shown: float = field(default_factory=time.monotonic)

    @property
    def title(self) -> str:
        return self.scene.title


class Widgets(Feature):
    key = "widgets"
    title = "Widgets by word"
    names = ("widgets", "small windows")
    orders = (
        ("live", rf"((?:(?:show|give|get|put up|pull up|pin)(?: me)? )?(?:a |the |my )?(?:live )?{_SOURCES}(?: of [\w .-]{{2,30}}?)? (?:meter|gauge|monitor|widget|card|live|graph|chart))"),
        ("live", rf"((?:watch|monitor|keep an eye on|keep showing(?: me)?) (?:the |my )?{_SOURCES}(?: (?:of|used by|taken by) [\w .-]{{2,30}}?)?(?: (?:as|in|on) (?:a |the )?(?:graph|chart))?)"),
        # Those with "_here" had a meaning before, of the reticle or of the program in front, or say "this": they are hers only
        # while the pointer is on her window. The others also mean the one that came up a moment ago.
        ("pin", rf"(?:pin that(?: one)?|keep {_THAT}|(?:pin|keep) {_THAT}{_CARD}|(?:pin|keep) the (.{{2,60}}?){_THING})(?: (?:up|there|open|on (?:the )?screen))?"),
        ("pin_here", rf"(?:pin|keep) {_IT}{_THING}(?: (?:up|there|open|on (?:the )?screen))?"),
        ("unpin", rf"unpin that(?: one)?|let go of {_THAT}|(?:unpin|let go of) (?:{_THAT}{_CARD}|the (.{{2,60}}?){_THING})"),
        ("unpin_here", rf"(?:unpin|let go of) {_IT}{_THING}"),
        ("close", rf"(?:close|shut|dismiss|get rid of|put away) {_THAT}(?: (?:down|away))?|(?:close|shut|dismiss|hide|remove|get rid of|put away) (?:{_THAT}{_CARD}|(?:the|my) (.{{2,60}}?){_THING})(?: (?:down|away))?|(?:put|take) {_THAT} away|{_THAT} can go(?: away)?"),
        ("close_here", rf"(?:close|shut|dismiss|hide|remove|get rid of|put away) {_IT}{_THING}(?: (?:down|away))?|(?:put|take) {_IT} away|{_IT} can go(?: away)?"),
        ("again", rf"(?:bring|put|get|pull) (?:{_IT}|the (?:last )?(?:card|widget|window|app)|the (.{{2,60}}?)){_THING} back(?: up| again)?|bring back (?:{_IT}|the (.{{2,60}}?)){_THING}|(?:re-?open {_IT}|open {_IT} again)|undo (?:the |that )?clos(?:e|ing)(?: {_IT})?"),
        ("size", rf"make (?:the|that) (?:card|widget) {_SIZE}"),
        ("size_here", rf"make (?:{_IT}|(?:the|this|that) (?:card|widget|window)) {_SIZE}"),
    )
    prompts = ("My small windows answer to you again. Say pin that, close that, or bring it back.", "I leave the small windows alone.")

    def setup(self) -> None:
        self.up: dict[str, _Widget] = {}
        self.gone: deque = deque(maxlen=KEPT)       # (story, its message, its widget): the newest last
        self._lock = threading.RLock()
        self._reading = False
        self._gauges: Optional[gauges.Gauges] = None
        self._heard_of = False

    def start(self) -> None:
        if not self._heard_of:
            self.hud.manager.outbound.connect(self._went)
            self._heard_of = True

    def stop(self) -> None:
        if self._heard_of:
            self.hud.manager.outbound.disconnect(self._went)
            self._heard_of = False
        with self._lock:
            for story in self.up:
                self.hud._back.emit(story)
            for story in [story for story in self.hud.manager.makers if story.startswith(self.story_id())]:
                del self.hud.manager.makers[story]
            self.up.clear()
            self.gone.clear()
        self._reading, self._gauges = False, None

    def gauges(self) -> gauges.Gauges:
        if self._gauges is None:
            self._gauges = gauges.Gauges(self.hud.vitals)
        return self._gauges

    # -- what is up ------------------------------------------------------------------------------------------------
    def _stands(self, story: str) -> bool:
        there = self.hud.manager.stories.get(story)
        if there is not None:
            return there.state in ("open", "held")
        one = self.up.get(story)
        return one is not None and time.monotonic() - one.shown < 2.0       # on its way to the window's thread

    def _standing(self) -> dict[str, _Widget]:
        with self._lock:
            for story in [story for story in self.up if not self._stands(story)]:
                del self.up[story]
            if len(self.hud.manager.makers) > 4 * KEPT:         # of windows that are long gone
                back = {one[0] for one in self.gone}
                for story in [story for story in list(self.hud.manager.makers) if story.startswith(self.story_id()) and story not in self.up and story not in back]:
                    self.hud.manager.makers.pop(story, None)
            return dict(self.up)

    def _pinnable(self, story: str) -> bool:
        """Those that stay as long as the person wants. Others of hers go with what they are about, whatever is said of them."""
        return story.startswith((self.story_id(), "aurelia-apps-", "aurelia-card-", "aurelia-hologram-"))

    def _named(self, words: str) -> str:
        """The open window of hers that goes by these words."""
        plain = lambda text: re.findall(r"\w+", text.casefold())        # noqa: E731
        asked = plain(words)
        titles = [(story, plain(there.title)) for story, there in list(self.hud.manager.stories.items()) if there.state == "open" and story.startswith("aurelia-")]
        titles += [(story, plain(one.title)) for story, one in list(self.up.items()) if story not in dict(titles)]
        exact = [story for story, title in titles if title == asked]
        near = exact or [story for story, title in titles if asked and set(asked) <= set(title)]
        return near[-1] if near else ""

    def _meant(self, words: str, pinnable: bool = False, here: bool = False) -> str:
        """The window that "that" is, or that goes by a name: what the pointer is on, else, unless it must be ``here``, the one
        that came up a moment ago."""
        if words:
            story = self._named(words)
        else:
            story = self.hud._under_pointer() or ""
            if not story and not here:
                stories = self.hud.manager.stories
                fresh = [name for name, there in stories.items() if there.state == "open" and self._pinnable(name) and time.time() - there.opened < RECENT_S]
                story = max(fresh, key=lambda name: stories[name].opened, default="")
        return story if story and (not pinnable or self._pinnable(story)) else ""

    # -- in words ------------------------------------------------------------------------------------------------------
    def minds(self, order: Command) -> bool:
        if order.name == "live":
            return True
        if order.name == "again":
            return self._closed(order.text) is not None
        return bool(self._ordered(order)[1])

    def _ordered(self, order: Command) -> tuple[str, str]:
        """What is to be done, and to which window."""
        name = order.name.removesuffix("_here")
        return name, self._meant("" if name == "size" else order.text, name in ("pin", "unpin"), here=name != order.name)

    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "live":
            return self._watch(order.text)
        if order.name == "again":
            self._bring_back(self._closed(order.text))
            return True
        name, story = self._ordered(order)
        if not story:
            return False
        if name == "close":
            self._close(story)
        elif name == "size":
            self.hud.manager.resize(story, {"smaller": 0.7, "normal": 1.0}.get(order.text.lower(), 1.5))
        else:
            self._pin(story, name == "pin")
            self.say("It stays." if name == "pin" else "It goes in a while.")
        return True

    def _watch(self, text: str) -> bool:
        chart = re.search(r"\b(?:graph|chart)\b", text, re.IGNORECASE)
        what = re.sub(r"^(?:(?:show|give|get|put up|pull up|pin|watch|monitor|keep an eye on|keep showing)(?: me)? )?(?:a |the |my )?(?:live )?|(?: (?:as|in|on)(?: a| the)?)? (?:meter|gauge|monitor|widget|card|live|graph|chart)$", "", text.strip().rstrip(".!"), flags=re.IGNORECASE)
        source = gauges.source_of(what)
        if not source:
            return False

        def then(found: Any) -> None:
            good, words = found or (False, "")
            self.say("" if good else words) if words and not good else self.say(f"{gauges.called(source)}, at the edge.")
        self.work(lambda: self.call({"action": "spawn_widget", "type": "chart" if chart else "metric_card", "title": gauges.called(source), "data": {"source": source}, "ttl_seconds": 0}), then)
        return True

    # -- the four things that are done to a window -------------------------------------------------------------------------
    def _pin(self, story: str, on: bool) -> None:
        """On the window's thread."""
        if story.startswith("aurelia-apps-"):
            apps = self.hud.features.all.get("apps")
            if apps is not None:
                apps.pin(story, on)
            return
        self.hud.manager.handle({"type": "SCENE_SPAWN", "storyline_id": story, "ttl_seconds": None if on else USUAL, "provider": "aurelia"}, narrate=False)
        if one := self.up.get(story):
            one.until = None if on else time.monotonic() + USUAL

    def _close(self, story: str) -> None:
        if not story.startswith("aurelia-"):        # an app outside is told that its window was closed
            for window in list(self.hud.manager.stories[story].scene.windows):
                self.hud.manager.close_window(story, window.id)
            return
        self.remember(story)
        self.up.pop(story, None)
        self.hud._take_back(story)

    def remember(self, story: str) -> None:
        """A window of hers is about to go, and can be brought back."""
        there = self.hud.manager.stories.get(story)
        if there is None or not there.scene.windows or not story.startswith("aurelia-"):
            return
        self.gone = deque([one for one in self.gone if one[0] != story], maxlen=KEPT)
        self.gone.append((story, to_wire(there.scene), self.up.get(story)))

    def forget(self, story: str) -> None:
        """What stood behind this window is gone, so it is not brought back. From any thread."""
        with self._lock:
            self.gone = deque([one for one in list(self.gone) if one[0] != story], maxlen=KEPT)

    def _went(self, told: dict) -> None:
        """What the manager reports of every storyline: one that was closed by hand or whose time is up."""
        story = str(told.get("storyline_id", ""))
        if told.get("type") != "SCENE_RESOLVE" or not story.startswith("aurelia-") or told.get("resolved_by") not in ("user", "ttl"):
            return
        self.remember(story)
        if story.startswith(self.story_id()):
            self.up.pop(story, None)
            if told.get("resolved_by") == "ttl":
                QTimer.singleShot(0, self, lambda: self.hud.manager.take_back(story) if not self._stands(story) else None)      # it faded: no line is left at the edge for it

    def _closed(self, words: str) -> Optional[tuple]:
        """The window that was closed last, or the one of that name."""
        open_ = {story for story, there in self.hud.manager.stories.items() if there.state == "open"}
        kept = [one for one in self.gone if one[0] not in open_]
        if words:
            asked = set(re.findall(r"\w+", words.casefold()))
            kept = [one for one in kept if asked <= set(re.findall(r"\w+", str(one[1].get("title", "")).casefold()))]
        return kept[-1] if kept else None

    def _bring_back(self, kept: Optional[tuple]) -> None:
        if kept is None:
            return
        story, scene, widget = kept
        self.gone = deque([one for one in self.gone if one is not kept], maxlen=KEPT)
        scene = {name: value for name, value in scene.items() if name not in ("briefing", "anchor")}
        if not self._pinnable(story):               # what stood behind its buttons is over: it comes back to be read
            windows = [window for window in scene["windows"] if window["component"] not in ("action_deck", "approval", "form", "poll")]
            ids = {window["id"] for window in windows}
            scene |= {"windows": windows, "links": [link for link in scene.get("links", []) if link["from_window"] in ids and link["to_window"] in ids]}
            if not windows:
                self.say("That one was a question, and it is over.")
                return
        scene["ttl_seconds"] = max(60, scene["ttl_seconds"]) if scene.get("ttl_seconds") else None
        if widget is not None:
            widget.until, widget.shown = time.monotonic() + scene["ttl_seconds"] if scene["ttl_seconds"] else None, time.monotonic()
            self.up[story] = widget
        self.show(scene)

    # -- for a model ------------------------------------------------------------------------------------------------------------
    def tools(self) -> list[Offered]:
        return [Offered(TOOL, self.call, small=True)]

    def call(self, raw: Any) -> tuple[bool, str]:
        """One call, from the conversation's thread or a working one: whether it went well, and what came of it in words."""
        try:
            call = read(raw)
            return self._spawn(call) if call.action == "spawn_widget" else self._change(call)
        except (CallError, SceneError) as error:
            return False, str(error)

    def _spawn(self, call: Call) -> tuple[bool, str]:
        story, source, past = f"{self.story_id()}-{slug(call)}", "", deque(maxlen=HISTORY)
        given = call.data.get("source") if isinstance(call.data, dict) else None
        if given and call.type in ("metric_card", "chart"):
            source = gauges.source_of(given)
            if not source:
                raise CallError(f"There is no source “{str(given)[:40]}”. There are {', '.join(gauges.SOURCES)}, process:NAME:cpu and process:NAME:memory.")
            reading = self.gauges().read(source)
            if reading is None:
                raise CallError(self.gauges().why_not(source))
            past.append((time.strftime("%H:%M:%S"), reading.value))
            call = Call(**{**call.__dict__, "data": _measured(call.type, call.title, reading, past)})
        with self._lock:
            self._still_on()
            standing = self._standing()
            before = standing.pop(story, None)
            if before is not None and before.scene.windows[0].id != call.type:
                self.hud._back.emit(story)          # another kind of window under the same title: the old one goes
                before = None
            scene = accept(message(call, story)).message
            if before is None and len(standing) >= MOST:
                loose = [name for name, one in standing.items() if one.until is not None]
                if not loose:
                    raise CallError(f"{MOST} widgets are pinned already: {', '.join(one.title for one in standing.values())}. Dismiss one first.")
                oldest = min(loose, key=lambda name: standing[name].shown)
                self.up.pop(oldest, None)
                self.hud._back.emit(oldest)
            self._put(story, _Widget(scene, None, source, past))
        manager = self.hud.manager
        if manager.policy.away or before is None and sum(there.state == "open" for there in list(manager.stories.values())) >= 6:
            return True, f"“{scene.title}” waits as a line at the edge: there is no room for it on the screen just now."
        return True, f"“{scene.title}” is up on the {'left' if scene.windows[0].slot == 'primary_left' else 'right'}, {'until it is dismissed' if scene.ttl_seconds is None else f'for {scene.ttl_seconds} seconds'}." + (" It keeps itself up to date." if source else "")

    def _still_on(self) -> None:
        """Under the lock, before anything is put up: it may have been switched off while a figure was being measured."""
        if not self.on:
            raise CallError("Widgets by word is switched off.")

    def _put(self, story: str, one: _Widget) -> None:
        one.until, one.shown = None if one.scene.ttl_seconds is None else time.monotonic() + one.scene.ttl_seconds, time.monotonic()
        self.up[story] = one
        self.hud.manager.makers[story] = _drawn
        self.show(to_wire(one.scene))

    def _change(self, call: Call) -> tuple[bool, str]:
        with self._lock:
            self._still_on()
            standing = self._standing()
            story = f"{self.story_id()}-{slug(call)}" if call.name or call.title else ""
            if story not in standing:
                story = self._named(call.title or call.name) if call.title or call.name else max(standing, key=lambda name: standing[name].shown, default="")
            if not story:
                raise CallError(f"There is no widget {f'“{call.title or call.name}”' if call.title or call.name else ''} up. ".replace("  ", " ") + (f"Up now: {', '.join(one.title for one in standing.values())}." if standing else "None is."))
            one = standing.get(story)
            if call.action == "update":
                if one is None:
                    raise CallError("That window is not one of the widgets, so it is not changed here.")
                left = None if one.until is None else max(5, round(one.until - time.monotonic()))
                if isinstance(call.data, dict) and call.data.get("source"):         # from now on it measures itself, or something else
                    kind = one.scene.windows[0].id
                    return self._spawn(Call("spawn_widget", call.type or kind, one.title, call.data, call.side, call.ttl if call.timed else left, True, call.name))
                if one.source:
                    raise CallError(f"“{one.title}” measures itself.")
                if not call.title:
                    call = Call(**{**call.__dict__, "title": one.title})
                scene = accept(message(call, story, one.scene)).message
                if not call.timed:
                    scene = scene.model_copy(update={"ttl_seconds": left})      # new figures do not make it stay longer
                self._put(story, _Widget(scene, None, one.source, one.past))
                return True, f"“{one.title}” has changed."
        if not self._pinnable(story):
            raise CallError("That window goes with what it is about, so it is not mine to move.")
        times = size_of(call) if call.action == "resize" else 1.0
        do = {"pin": lambda: self._pin(story, True), "unpin": lambda: self._pin(story, False), "resize": lambda: self.hud.manager.resize(story, times), "dismiss": lambda: self._close(story)}[call.action]
        self._done.emit(lambda _: do(), None)           # where the windows are drawn
        return True, {"pin": "It stays until it is dismissed.", "unpin": "It goes in a while.", "resize": "Its size is changed.", "dismiss": "It is gone."}[call.action]

    def context(self) -> str:
        standing = self._standing()
        return "Widgets of yours that are up: " + ", ".join(f"“{one.title}” ({one.scene.windows[0].id}{', pinned' if one.until is None else ''})" for one in standing.values()) if standing else ""

    def pressed(self, told: dict) -> bool:
        """A choice made on a window a model opened becomes the person's next words to it, as on its cards."""
        one = self.up.get(str(told.get("storyline_id", "")))
        if one is None or told.get("type") != "USER_ACTION" or self.hud.talk.brain is None:
            return True
        given = told.get("payload")
        self.hud.talk.hear(f"[On the window “{one.title}” they chose “{told['action_id']}”{f' with {given}' if given else ''}.]")
        return True

    # -- those that keep themselves up to date ---------------------------------------------------------------------------------------
    def tick(self, now: float) -> None:
        if self._reading or not self.up:
            return
        due = []
        for story, one in self._standing().items():
            if not one.source:
                continue
            if one.until is not None and one.until - now < WHILE_S:
                there = self.hud.manager.stories.get(story)
                if there is None or not there.under_pointer:
                    continue
                one.until = now + 10                # it is being read, so it is kept, and its figure too
            due.append((story, one.source))
        if due:
            self._reading = True
            measure = self.gauges()
            self.work(lambda: [(story, source, measure.read(source)) for story, source in due], self._fresh)

    def _fresh(self, found: Optional[list]) -> None:
        self._reading = False
        for story, source, reading in found or []:
            one = self._standing().get(story)
            if one is None or one.source != source:
                continue
            kind = one.scene.windows[0].id
            if reading is not None:
                one.past.append((time.strftime("%H:%M:%S"), reading.value))
                data = _measured(kind, one.title, reading, one.past)
            elif kind == "metric_card":
                data = {"value": "—", "note": self.gauges().why_not(source)}
            else:
                continue                            # a chart keeps what it had
            left = None if one.until is None else max(5, round(one.until - time.monotonic()))
            scene = accept(message(Call("spawn_widget", kind, one.title, data, ttl=left, timed=True), story, one.scene)).message
            if scene.windows == one.scene.windows:
                continue
            one.scene = scene
            self.show(to_wire(scene))


def _drawn(spec: Any, tokens: dict[str, Any]) -> Any:
    """A widget's view. Nobody waits for a decision on a change in code it shows, so there is nothing to press on it."""
    return ReadDiff(spec.data(), tokens, spec.severity) if spec.component == "diff" else VIEWS[spec.component](spec.data(), tokens, spec.severity)


def _measured(kind: str, title: str, reading: gauges.Reading, past: deque) -> dict:
    if kind == "chart":
        return {"kind": "line", "unit": reading.unit, "categories": [f"{at}{'' if [t for t, _ in past].count(at) == 1 else ' '}" for at, _ in past], "series": [{"name": title, "values": [value for _, value in past]}]}
    data: dict[str, Any] = {"label": "now", "value": reading.value, "unit": reading.unit}
    if len(past) > 2:
        low, high = min(value for _, value in past), max(value for _, value in past)
        data["note"] = f"{low:g} to {high:g} in the last {'minute' if len(past) <= 21 else f'{round(len(past) * 3 / 60)} minutes'}"
    if reading.percent is not None and reading.unit != "%":
        data["percent"] = reading.percent
    return data
