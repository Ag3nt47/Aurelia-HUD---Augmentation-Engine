"""Small apps on the fly: "make me a trip calculator from Lisbon to Porto". Five are ready and need no model; a model
describes any other with the tool ``make_app``. What an app can be is in ``aurelia.mind.apps``, how it looks in ``hud.app_view``.

An app belongs to what the person was at when they asked for it. Once they have been at something else for a while and
have not touched it, it folds into the dock, and is as it was when it is opened again.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from ...mind import small_apps
from ...mind.apps import App, AppError, Running, read
from ...mind.brain import Tool
from ...mind.commands import Command
from ...spatial.storyteller import Story
from . import Feature, Offered

MOST = 4                    # so many are kept, the one touched longest ago goes first
AWAY_S = 180.0              # so long at something else, and it folds away

_ASKED = r"(?=.*\b(?:calculator|calc|converter|conversion|splitter|splitting|slider|app|tool|planner|estimator|widget|card|visuali[sz]er)\b)(.{4,160}?)"
_SET = re.compile(r"(?:set|change|put|move|turn) (?:the |my )?(.+?) (?:to|on|at) (.+)", re.IGNORECASE)

TOOL = Tool("make_app", " ".join("""
    Put a small interactive app on the HUD: sliders and fields the person moves, and figures, charts, tables or a map that follow at once. Use it when they ask for a calculator,
    or when a question is best answered by trying values. You describe it; no code runs. Ready ones take only {"ready": "trip|loan|split|units|frequency", "set": {input id: value}}.
    Formulas know + - * / % ^, comparisons, and, or, not, if(asked, yes, no), & to join texts, text(value, places), min max sum avg round floor ceil abs sqrt exp ln log10 sin cos tan clamp pi,
    distance("Lisbon", "Porto") in km as the crow flies, convert(5, "km", "mi"). A formula names inputs and earlier values by id. Texts (unit, note, cells, labels of points) are plain unless they begin with "=".
    The same title again replaces the app; with only title and set, its inputs are moved. The answer tells what it comes to: say that, not how it is built.
    Example: {"title": "Paint", "inputs": [{"id": "area", "label": "Wall", "kind": "slider", "min": 5, "max": 200, "value": 40, "unit": "m²"}], "values": [{"id": "litres", "formula": "area / 10 * 2"}],
    "outputs": [{"kind": "figure", "label": "Paint", "formula": "litres", "unit": "l", "places": 1}, {"kind": "chart", "label": "By area", "x": {"name": "a", "from": 5, "to": 200, "label": "m²"}, "series": [{"label": "Litres", "formula": "a / 5"}]}]}""".split()),
    {"type": "object", "properties": {
        "title": {"type": "string"},
        "ready": {"type": "string", "enum": list(small_apps.READY)},
        "set": {"type": "object", "description": "Input id: value."},
        "inputs": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"}, "label": {"type": "string"}, "kind": {"type": "string", "enum": ["slider", "number", "choice", "switch", "text"]}, "value": {}, "min": {"type": "number"}, "max": {"type": "number"},
            "step": {"type": "number"}, "scale": {"type": "string", "enum": ["linear", "log"]}, "unit": {"type": "string"}, "options": {"type": "array", "items": {}}}, "required": ["id", "label", "kind"]}},
        "values": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "formula": {"type": "string"}}, "required": ["id", "formula"]}},
        "outputs": {"type": "array", "items": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["figure", "chart", "table", "map"]}, "label": {"type": "string"}, "formula": {"type": "string"}, "unit": {"type": "string"}, "places": {"type": "integer"},
            "note": {"type": "string"}, "style": {"type": "string", "enum": ["line", "area", "bar", "scatter"]}, "x": {"type": "object", "description": "{name, from, to, label}"},
            "series": {"type": "array", "items": {"type": "object"}, "description": "{label, formula}; for bars without x, one each"},
            "columns": {"type": "array", "items": {"type": "string"}}, "rows": {"type": "array", "items": {"type": "array", "items": {}}}, "each": {"type": "object", "description": "{name, from, to}: the one row is worked out for each"},
            "points": {"type": "array", "items": {"type": "object"}, "description": "{place} or {lat, lon}, and a label"}, "routes": {"type": "boolean"}}, "required": ["kind"]}},
        "note": {"type": "string", "description": "What it takes for granted."}}})


@dataclass
class _Standing:
    live: Running
    home: str = ""                      # the document or page it was asked for at
    away: Optional[float] = None        # since when they are at something else
    touched: float = field(default_factory=time.monotonic)
    pinned: bool = False
    version: int = 1


class SmallApps(Feature):
    key = "apps"
    title = "Small apps"
    names = ("apps", "calculators")
    orders = (("set", r"((?:set|change|put|move|turn) .+? (?:to|on|at) .+)"), ("make", _ASKED))
    prompts = ("Small apps are on. Ask for a trip, loan or unit calculator, for one.", "Small apps are off.")

    def setup(self) -> None:
        self.up: dict[str, _Standing] = {}
        self._lock = threading.RLock()
        self._at = ""                   # what they are at now

    def stop(self) -> None:
        with self._lock:
            for story in list(self.up):
                self._drop(story)

    def _drop(self, story: str) -> None:
        self.up.pop(story, None)
        self.hud._back.emit(story)
        self.hud.manager.makers.pop(story, None)
        if (widgets := self.hud.features.all.get("widgets")) is not None:
            widgets.forget(story)               # its figures alone could be brought back, and they would follow nothing

    def _is_open(self, story: str) -> bool:
        there = self.hud.manager.stories.get(story)
        return there is not None and there.state == "open"

    def _latest(self) -> Optional[tuple[str, _Standing]]:
        """The one that is up and was touched last."""
        with self._lock:
            return max(((story, one) for story, one in self.up.items() if self._is_open(story)), key=lambda pair: pair[1].touched, default=None)

    # -- putting one up -------------------------------------------------------------------------------------
    def put(self, live: Running) -> str:
        """An app goes up, or takes the place of the one of that title. From any thread. Nothing, and "", once it is switched off."""
        slug = re.sub(r"[^a-z0-9]+", "-", live.app.title.lower()).strip("-")[:36] or f"n{abs(hash(live.app.title)) % 10 ** 6}"
        story = self.story_id(slug)
        with self._lock:
            if not self.on:
                return ""
            before = self.up.get(story)
            made = _Standing(live, before.home if before else (getattr(self.hud.attention, "subject", "") or ""), pinned=bool(before and before.pinned), version=before.version + 1 if before else 1)
            if before and _types(before.live.app) != _types(live.app):
                self.hud._back.emit(story)          # whether its window may take the keyboard is settled when it is made
            self.up[story] = made
            while len(self.up) > MOST:
                self._drop(min((s for s in self.up if s != story), key=lambda s: (self.up[s].pinned, self.up[s].touched)))
            self.hud.manager.makers[story] = lambda spec, tokens: self._view(story, tokens)
            self._show(story)
        return story

    def _view(self, story: str, tokens: dict[str, Any]) -> Any:
        from ..app_view import AppView

        def touched() -> None:
            if one := self.up.get(story):
                one.touched, one.away = time.monotonic(), None
        return AppView(lambda: self.up[story].live, tokens, touched)

    def _show(self, story: str) -> None:
        one = self.up[story]
        figures = next((shown.payload for shown in one.live.results() if shown.component == "stats"), None)
        made = Story(story, one.live.app.title, ttl_seconds=None)
        made.card("app", "stats", one.live.app.title, figures or {"items": [{"label": one.live.app.title, "value": "is up"}]}, slot="secondary_right", version=one.version)
        self.show(made)

    def pin(self, story: str, on: bool = True) -> bool:
        if (one := self.up.get(story)) is None:
            return False
        one.pinned = on
        return True

    # -- in words ---------------------------------------------------------------------------------------------
    def minds(self, order: Command) -> bool:
        if order.name == "set":
            return self._meant(order.text) is not None
        return small_apps.asked(order.text) is not None

    def _meant(self, text: str) -> Optional[tuple[str, _Standing, Any, str]]:
        found, latest = _SET.fullmatch(text.strip().rstrip(".!?")), self._latest()
        if latest and (turned := re.fullmatch(r"turn (?:the |my )?(.+?) (on|off)|turn (on|off) (?:the |my )?(.+)", text.strip().rstrip(".!?"), re.IGNORECASE)):
            one = latest[1].live.called(turned[1] or turned[4])
            return (*latest, one, turned[2] or turned[3]) if one is not None and one.kind == "switch" else None
        if not found or not latest:
            return None
        one = latest[1].live.called(found[1])
        return (*latest, one, found[2]) if one is not None else None

    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "set":
            story, standing, one, value = self._meant(order.text)
            trouble = self._set(standing, one, value)
            if trouble:
                self.say(trouble)
                return True
            standing.touched = time.monotonic()
            self._refresh(story)
            self.say(f"{one.label}, {one.said(standing.live.at[one.id])}. {self._first(standing.live)}".strip())
            return True
        given = small_apps.asked(order.text)
        if given is None:
            return False
        self._from_home(given)

        def made() -> Running:
            live = Running(read(given))
            live.results()                          # the table of places is read here, and not where the windows are drawn
            return live

        def then(live: Optional[Running]) -> None:
            if live is None:
                self.say("I could not put that together.")
                return
            self.put(live)
            empty = [one.label for one in live.app.inputs if live.at[one.id] == ""]
            self.say(f"{live.app.title}. Fill in {' and '.join(empty).lower()}." if empty else f"{live.app.title}. {self._first(live)}".strip())
        self.work(made, then)
        return True

    def _from_home(self, given: dict) -> None:
        home = getattr(self.hud.guide.foresight.atlas, "home", None)
        if given["title"] == "Trip cost" and home is not None and given["inputs"][1]["value"] and not given["inputs"][0]["value"]:
            given["inputs"][0]["value"] = home.name

    def _first(self, live: Running) -> str:
        """The one figure it is about, as a sentence."""
        said = live.words(1)
        if "—" in said:
            return next(iter(live.troubles()), "").partition(": ")[2]
        return f"{said}." if said else ""

    @staticmethod
    def _set(standing: _Standing, one: Any, value: Any) -> str:
        if isinstance(value, str) and one.kind in ("slider", "number"):
            from ...mind.spoken import numbers
            figure = re.search(r"-?\d[\d,]*(?:\.\d+)?", numbers(value))
            if figure is None:
                return f"{one.label} needs a figure."
            value = figure.group()
        try:
            standing.live.at[one.id] = one.fit(value)
        except ValueError as error:                 # it stays as it was
            return str(error)
        return ""

    def _refresh(self, story: str) -> None:
        one = self.up[story]
        one.version += 1                    # a newer version is what makes its window look again
        self._show(story)

    # -- for a model --------------------------------------------------------------------------------------------
    def tools(self) -> list[Offered]:
        return [Offered(TOOL, self.make)]

    def make(self, given: Any) -> tuple[bool, str]:
        """Runs on the conversation's thread."""
        given = given if isinstance(given, dict) else {}
        moves = given.get("set") if isinstance(given.get("set"), dict) else {}
        try:
            if given.get("ready"):
                if given["ready"] not in small_apps.READY:
                    return False, f"There is no ready app “{str(given['ready'])[:20]}”. There are {', '.join(small_apps.READY)}."
                app = read(small_apps.READY[given["ready"]]())
            elif moves and not given.get("inputs"):
                return self._move(str(given.get("title") or ""), moves)
            else:
                app = read(given)
        except AppError as error:
            return False, f"No app was made. {error}"
        live = Running(app)
        wrong = self._moves(live, moves)
        if wrong:
            return False, f"No app was made. {wrong}"
        shown, troubles = live.results(), live.troubles()
        works = any(one.component == "stats" and any(item["value"] != "—" for item in one.payload["items"]) or one.component != "stats" and one.payload is not None for one in shown)
        if not works and not any(value == "" for value in live.at.values()):        # with a field to fill in first, it has nothing to show yet, and that is right
            return False, f"No app was made: nothing in it can be worked out. {' '.join(troubles[:4])}"
        if not self.put(live):
            return False, "Small apps are switched off."
        return True, self._told(live, "is up") + (f" Not worked out yet: {'; '.join(troubles[:4])}" if troubles else "")

    def _move(self, title: str, moves: dict) -> tuple[bool, str]:
        with self._lock:
            named = [(story, one) for story, one in self.up.items() if one.live.app.title.casefold() == title.strip().casefold()]
        found = named[0] if named else self._latest() if not title else None
        if found is None:
            return False, f"There is no app “{title[:60]}”. Up now: {', '.join(one.live.app.title for one in self.up.values()) or 'none'}."
        story, one = found
        wrong = self._moves(one.live, moves)
        if wrong:
            return False, wrong
        self._refresh(story)
        return True, self._told(one.live, "has changed")

    def _moves(self, live: Running, moves: dict) -> str:
        """Sets several inputs, all or none."""
        fitted = {}
        for name, value in moves.items():
            one = live.input(str(name)) or live.called(str(name))
            if one is None:
                return f"There is no input “{str(name)[:30]}”. There are {', '.join(i.id for i in live.app.inputs)}."
            try:
                fitted[one.id] = one.fit(value)
            except ValueError as error:
                return str(error)
        live.at.update(fitted)
        return ""

    @staticmethod
    def _told(live: Running, how: str) -> str:
        return f"“{live.app.title}” {how}. With {live.stands_at()} it comes to {live.words() or 'what the window shows'}."

    def context(self) -> str:
        up = [one.live for story, one in list(self.up.items()) if self._is_open(story)]
        return "Small apps on the HUD that the person can move: " + "; ".join(f"“{live.app.title}” at {live.stands_at()}: {live.words(4)}" for live in up[:2])[:700] if up else ""

    # -- it belongs to what they were at --------------------------------------------------------------------------
    def focused(self, attention: Any) -> None:
        if attention is not None and attention.subject:
            self._at = attention.subject

    def tick(self, now: float) -> None:
        for story, one in list(self.up.items()):
            there = self.hud.manager.stories.get(story)
            if there is None or there.state != "open":
                continue
            if not one.home:            # asked for with nothing in front, or opened again: it belongs to what they are at now
                one.home = self._at
            if one.pinned or not self._at or self._at == one.home or there.under_pointer:
                one.away = None
                continue
            one.away = one.away or now
            if now - one.away >= AWAY_S and now - one.touched >= AWAY_S:
                one.home = ""
                if (widgets := self.hud.features.all.get("widgets")) is not None and widgets.on:
                    widgets.remember(story)         # "bring it back" finds it too
                self.show({"type": "SCENE_RESOLVE", "storyline_id": story, "summary_badge": one.live.app.title, "collapse_mode": "retract_to_pill"})


def _types(app: App) -> bool:
    return any(one.kind in ("text", "number") for one in app.inputs)
