"""Modes by word: "workshop mode" does a few steps one after the other, and "end workshop mode" puts back what it changed.

Her own display changes at once. What opens a program, runs a command or changes something at home goes through the operator, step
by step, and is asked about as it would be on its own: a mode makes nothing easier that is risky. What failed stands in the
window with the reason and is said once. The name of the mode stands beside the time for as long as it is on.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from PySide6.QtCore import Signal

from pydantic import BaseModel, Field

from ...control.home import NO_ANSWER, HomeError, Thing
from ...control.operator import Stopped
from ...mind.commands import Command, understand
from ...mind.home import Unclear, read
from ...mind.modes import BUILT_IN, Modes, Refused, Step, named, outcome, read_step, serving, split_steps
from ...spatial import themes
from ...spatial.paths import data_dir
from ...spatial.storyteller import Story
from . import Feature, Offered, offered

log = logging.getLogger("aurelia.hud")
_NAME = r"([\w' -]{2,30}?)"


class ModeSwitch(BaseModel):
    """Start or end one of the person's own modes, a named list of steps such as "workshop", only when they asked for it. The steps are theirs; risky ones are put to them."""
    name: str = Field(min_length=2, max_length=40)
    on: bool = True


@dataclass
class Run:
    """One mode while it is on: its steps and how they went, and how things were before."""
    name: str
    steps: list[list[str]] = field(default_factory=list)            # line, state, note
    undo: list[Callable[[], None]] = field(default_factory=list)    # for her own display, on the window's thread
    before: list[Thing] = field(default_factory=list)               # at home, as it was
    after: dict[str, str] = field(default_factory=dict)             # and as the mode left it: what is otherwise by the end was changed by somebody, and stays
    word: bool = True                                               # the person called for it themselves, and no model did
    stopped: bool = False                                           # by the person, in the middle
    over: bool = False                                              # ended while its steps were still going

    @property
    def wrong(self) -> list[tuple[str, str]]:
        return [(line, note) for line, state, note in self.steps if state in ("failed", "skipped")]


class ModesByWord(Feature):
    key, title, names = "modes", "Modes: a few steps by one name", ("modes",)
    orders = (("make", rf"(?:make|create|define|set up|build|save) (?:a |an |me a |my |the )?(?:new )?{_NAME} mode(?:: ?| (?:with|that does|which does|that is|to do|to) ).+"),
              ("add", rf"(?:add|put) .+? (?:to|in|into) (?:the |my )?{_NAME} mode"),
              ("tell", rf"(?:what(?:'s| is| does)|show me|tell me about|describe) (?:in |the |my )*{_NAME} mode(?: do| have in it)?"),
              ("delete", rf"(?:delete|remove|forget) (?:the |my )?{_NAME} mode"),
              ("all", r"(?:what|which) modes (?:are there|do (?:you|i) have|can you do|do you know)|(?:list|show)(?: me)? (?:the |my |your |all )*modes"),
              ("off", rf"(?:end|leave|stop|exit|quit|turn off|switch off|close|cancel) (?:the |my )?{_NAME} mode|(?:turn|switch) (?:the |my )?{_NAME} mode off|{_NAME} mode off"),
              ("back", r"(?:go )?back to normal|(?:end|leave|stop|exit|turn off) (?:the|this|that) mode|everything (?:back )?(?:to normal|as before)"),
              ("on", rf"(?:(?:start|activate|enter|go (?:in)?to|switch to|turn on|switch on|begin|run|use|put on|initiate) )?(?:the |my )?{_NAME} mode(?: on)?"))
    prompts = ("My modes are back.", "I do no modes for now.")

    _went = Signal(object, int, str, str)       # the run, which step, its state, a note
    _ordered = Signal(str, str)
    _waits = Signal()

    def setup(self) -> None:
        self.book = Modes(data_dir() / "modes.json", themes.THEMES)
        self.now: Optional[Run] = None
        self._owed: list[Run] = []              # ended, with something at home that could not be put back yet; the newest first
        self._last = threading.Event()          # set once the last work that was begun is over: a mode ends after its own steps, and the next one begins after that
        self._last.set()
        self._whole = ""                        # all that was said just now
        self._went.connect(self._step_went)
        self._ordered.connect(self._from_model)
        self._waits.connect(self._withdraw)

    def start(self) -> None:
        self.book.path = data_dir() / "modes.json"

    def stop(self) -> None:
        """Her own display is as before. What was changed at home stays: nobody waits for a house when she closes."""
        if self.now is not None:
            run, self.now = self.now, None
            run.over = True
            self._own_back(run)
        self._owed = []
        self._withdraw()

    # -- one after the other
    def _in_turn(self, do: Callable[[], Any], then: Callable[[Any], None]) -> None:
        """On a thread, once what was begun before is over. A question of a mode that has ended is taken away meanwhile."""
        self.hud.operator.begin()               # now and not later: a "stop" from here on holds for this too
        before, mine = self._last, threading.Event()
        self._last = mine

        def work() -> Any:
            try:
                while not before.wait(0.15):
                    self._waits.emit()
                return do()
            finally:
                mine.set()
        self._withdraw()
        self.work(work, then)

    def _withdraw(self) -> None:
        asked = self.hud._asked
        if asked is not None and asked.wanted is not None and not asked.wanted():
            self.hud.asker.dismiss()

    def tag(self) -> str:
        return f"{self.now.name.upper()[:11]}{' PARTLY' if self.now.wrong else ''}" if self.now is not None else ""

    def context(self) -> str:
        return f"Their “{self.now.name}” mode is on" if self.now is not None else ""

    # -- what is said
    def heard(self, text: str) -> None:
        self._whole = text

    def minds(self, order: Command) -> bool:
        if order.name in ("make", "add", "all"):
            return True
        if order.name == "back":
            return self.now is not None or bool(self._owed)
        return self._called(order.text) in self.book.names()

    @staticmethod
    def _called(name: str) -> str:
        return re.sub(r"^(?:the|my|a) ", "", " ".join(name.lower().split()))

    def obey(self, order: Command, typed: bool) -> bool:
        name = self._called(order.text)
        if order.name == "make":
            self._make(name, typed)
        elif order.name == "add":
            self._add(name, typed)
        elif order.name == "tell":
            self._tell(name)
        elif order.name == "all":
            names = self.book.names()
            self.say(self.book.wrong or f"I have {', '.join(names[:-1])}{' and ' if len(names) > 1 else ''}{names[-1]} mode. Ask what is in one, or make your own: “make an evening mode: dim the lights, do not disturb”.")
        elif order.name == "delete":
            if self.book.delete(name):
                self.say(f"{name.capitalize()} mode is gone." if name not in BUILT_IN else f"{name.capitalize()} mode is as I had it at first.")
            else:
                self.say(self.book.wrong or "That one is mine from the start. Make one of the same name and yours counts.")
        elif self.now is None and self._owed and (order.name == "back" or order.name == "off" and name in [run.name for run in self._owed]):
            self._in_turn(self._home_back, lambda left: self.say("All is as before." if left == [] else self._not_back(left).strip()))
        elif order.name == "back" or order.name == "off":
            if self.now is None or order.name == "off" and self.now.name != name:
                self.say(f"{name.capitalize()} mode is not on.")
            else:
                self._end()
        else:
            self._begin(name)
        return True

    def _from_model(self, how: str, name: str) -> None:
        if not self.on:
            return
        if how == "on":
            self._begin(name, word=False)
        else:
            self.obey(Command("off", name), False)

    def _said_steps(self, after: str) -> str:
        """The steps as they were said, whole: a sentence with several orders in it may have been taken apart on its way here."""
        found = re.search(after, self._whole, re.IGNORECASE | re.DOTALL)
        return found[1].strip() if found else ""

    def _make(self, name: str, typed: bool) -> None:
        self.hud.steps.stop()                   # the rest of the sentence is steps of the mode, and not orders of now
        lines = split_steps(self._said_steps(r"\bmode(?:: ?| (?:with|that does|which does|that is|to do|to) )(.+)$"), themes.THEMES)
        self._save(name, lines, typed)

    def _add(self, name: str, typed: bool) -> None:
        self.hud.steps.stop()
        more = split_steps(self._said_steps(r"\b(?:add|put) (.+) (?:to|in|into) (?:the |my )?[\w' -]{2,30}? mode\W*$").strip("\"“”'"), themes.THEMES)
        self._save(name, [*self.book.lines(name), *more] if more else [], typed)

    def _save(self, name: str, lines: list[str], typed: bool) -> None:
        try:
            name = named(name)
            other = understand(f"{name} mode")
            if other is not None and not other.name.startswith("modes."):
                raise Refused(f"“{name} mode” means something else to me already")
            steps = [read_step(line, themes.THEMES) for line in lines]
            if not typed and any(step.kind in ("run", "serve") for step in steps):
                raise Refused("a step that runs a command has to be typed")
            for step in steps:
                self._harmless(step)
            self.book.save(name, lines)
        except Refused as error:
            self.say(f"I did not keep that: {error}.")
        except OSError:
            self.say("I could not write that down.")
        else:
            self.say(f"{name.capitalize()} mode has {len(lines)} step{'s' if len(lines) != 1 else ''}. Say “{name} mode” to start it.")

    @staticmethod
    def _harmless(step: Step) -> None:
        """"Turn on hand gestures" sounds like a thing at home, and is a switch of hers: no mode may touch those."""
        order = understand(step.said) if step.kind == "home" else None
        if order is not None and not order.name.startswith("home."):
            raise Refused(f"“{step.said[:60]}”: that is a switch of mine, and a mode leaves those alone")

    def _tell(self, name: str) -> None:
        rows = {str(number): f"{line}{f'  (left out: {why})' if why else ''}"[:155] for number, (line, _, why) in enumerate(self.book.steps(name), 1)}
        self.show(Story(self.story_id("list"), f"{name.capitalize()} mode", ttl_seconds=90).entity("list", f"{name.capitalize()} mode", "generic", "Steps", rows))
        if not self.book.own(name):
            self.say("That is how I made it. Change it by “add … to " + name + " mode”.")
        elif self.book.wrong:
            self.say(self.book.wrong)

    # -- on
    def _begin(self, name: str, word: bool = True) -> None:
        if self.now is not None and self.now.name == name:
            self.say(f"{name.capitalize()} mode is on already.")
            return
        before, self.now = self.now, None
        if before is not None:                  # one at a time: the last one ends first, without a word
            before.over = True
            self._own_back(before)
        run = self.now = Run(name, word=word)
        wanted: list[tuple[int, Step]] = []
        for number, (line, step, why) in enumerate(self.book.steps(name)):
            run.steps.append([line, "skipped" if step is None else "todo", why])
            if step is None:
                continue
            try:
                self._harmless(step)
            except Refused as error:
                run.steps[-1][1:] = ["skipped", str(error).partition(": ")[2]]
                continue
            if step.kind in ("quiet", "visor", "theme"):
                self._own(run, step)
                run.steps[-1][1] = "done"
            else:
                wanted.append((number, step))
        self._show(run)
        self.hud.changed.emit()
        going_back = before is not None and (bool(before.before) or not self._last.is_set()) or bool(self._owed)

        def work() -> list[str]:
            behind = self._home_back(before) if going_back else []
            for number, step in wanted:
                if run.over:
                    break
                self._went.emit(run, number, "doing", "")
                try:
                    with self.hud.operator.only_while(lambda: not run.over):
                        good, note = self._do(run, step)
                except Stopped:
                    for late, _ in wanted[[n for n, _ in wanted].index(number):]:
                        self._went.emit(run, late, "skipped", "you stopped me")
                    run.stopped = True
                    break
                except Exception as error:      # one step that fails keeps none of the others back
                    log.info("A step of a mode failed: %s", type(error).__name__)
                    good, note = False, str(error)[:200] if isinstance(error, (ValueError, HomeError, Unclear)) else "my hands are not working on this computer"
                self._went.emit(run, number, "done" if good else "failed", "" if good else note)
            if run.before:
                try:
                    run.after = self._home_now()
                except HomeError:               # then nobody can tell who changed what, and all of it is put back
                    log.info("How the mode left the home could not be seen")
            return behind

        def then(behind: Any) -> None:
            if run is not self.now:
                return
            self._show(run)
            self.sound("done" if not run.wrong else "fail")
            self.say(outcome(name, run.wrong) if not run.stopped else f"Stopped. {name.capitalize()} mode is on in part; “back to normal” ends it.")
            if behind:
                self.say(self._not_back(behind).strip())
        if wanted or going_back:
            self._in_turn(work, then)
        else:
            then([])

    def _step_went(self, run: Run, number: int, state: str, note: str) -> None:
        run.steps[number][1:] = [state, note]
        if run is self.now:
            self._show(run)

    def _show(self, run: Run) -> None:
        going = any(state in ("todo", "doing") for _, state, _ in run.steps)
        self.show(Story(self.story_id(), f"{run.name.capitalize()} mode", ttl_seconds=600 if going else 60 if run.wrong else 20).card("steps", "steps", f"{run.name.capitalize()} mode", {
            "steps": [{"id": f"s{number}", "title": line[:120], "state": state, **({"output": note} if note else {})} for number, (line, state, note) in enumerate(run.steps)]}))

    def _own(self, run: Run, step: Step) -> None:
        """Her own display, at once. Nothing of it goes into the settings, and each is put back only if it is still as the mode left it."""
        hud = self.hud

        def change(holder: Any, name: str, value: Any) -> None:
            was = getattr(holder, name)
            if was != value:
                setattr(holder, name, value)
                run.undo.append(lambda: setattr(holder, name, was) if getattr(holder, name) == value else None)
        if step.kind == "quiet":
            for holder, name, value in ((hud, "quiet", True), (hud.research.scholar, "quiet", True), (hud.manager.policy, "muted", True), (hud.sounds, "on", False), (hud.guide, "level", "off")):
                change(holder, name, value)
        elif step.kind == "visor":
            was, on = hud.visor.on, bool(step.what)
            if was != on:
                hud.show_visor(on)
                run.undo.append(lambda: hud.show_visor(was) if hud.visor.on == on else None)
        else:
            was, now = hud.manager.tokens, themes.resolve(step.what)

            def paint(tokens: dict) -> None:
                hud.manager.set_theme(dict(tokens))
                hud.set_theme()
            if was.get("name") != now.get("name"):
                paint(now)
                run.undo.append(lambda: paint(was) if hud.manager.tokens.get("name") == now.get("name") else None)

    def _do(self, run: Run, step: Step) -> tuple[bool, str]:
        """One step on the computer or at home, on the worker's thread."""
        hand = self.hud.operator
        if step.kind == "home":
            home = self.hud.features.all.get("home")
            if home is None or not home.on:
                return False, "your home is switched off in the menu"
            if not home.where:
                return False, "no home is connected; say “connect my home”"
            done = home.perform(read(step.said), word=run.word)
            run.before += done.before
            if done.text.startswith("Stopped."):
                raise Stopped()
            return done.good, "you said no" if done.declined else done.text
        if step.kind == "open":
            order = understand(step.said)       # "open Word" and "open YouTube", as when they are said on their own
            done = hand.open(order.text.partition(" ")[0] if order is not None and order.name == "start" else order.text if order is not None and order.name == "visit" else step.what)
        elif step.kind == "workspace":
            things = self.hud.guide.workspaces.sets.get(step.what, [])
            if not things:
                return False, f"you have no {step.what} workspace"
            for thing in things:
                done = hand.open(thing)
                if not done.ok:
                    break
        else:
            command = step.what if step.kind == "run" else serving(step.what, sys.platform == "win32")
            done = hand.run(command, step.folder, 120, intent=f"a step of your {run.name} mode")
        if done.ok:
            return True, ""
        return False, "you said no" if done.result == "refused" and done.text.startswith("The person said no") else re.sub(r" \(proof p\d+\)", "", done.text).removeprefix("Not done: ")[:300]

    # -- off
    def _own_back(self, run: Run) -> None:
        for back in reversed(run.undo):
            back()
        run.undo.clear()

    def _home_now(self) -> dict[str, str]:
        """How each thing at home is, by its id; a blind on its way counts as there. Raises HomeError when nobody answers: that is
        not the same as things that were changed."""
        return {thing.id: thing.state.replace("opening", "open").replace("closing", "closed") for thing in self.hud.features["home"]._fresh().every.values()}

    def _home_back(self, run: Optional[Run] = None) -> list[str]:
        """The home as it was before this mode, and before those whose turn it could not be yet. What cannot be had now is kept for the
        next "back to normal"."""
        runs, self._owed = [*([run] if run is not None and run.before else []), *self._owed], []
        if not runs:
            return []
        home = self.hud.features.all.get("home")
        if home is None or not home.on or not home.where:
            return ["your home is not connected"]
        left = []
        for one in runs:
            try:
                now = self._home_now()
            except HomeError as error:
                left.append(f"{str(error)[:1].lower()}{str(error)[1:].rstrip('.')}")
                self._owed.append(one)
                continue
            silent = [thing for thing in one.before if now.get(thing.id, NO_ANSWER[0]) in NO_ANSWER and thing.answers]
            said, again = home.put_back([thing for thing in one.before if thing not in silent and (one.after.get(thing.id) is None or now.get(thing.id) == one.after[thing.id])])
            left += [*(f"{thing.name} does not answer" for thing in silent), *said]
            if silent or again:
                one.before = [*silent, *again]
                self._owed.append(one)
        return list(dict.fromkeys(left))

    def _not_back(self, left: Any) -> str:
        """What is said of the home when it is not as before."""
        left = left if isinstance(left, list) else ["your home: that went wrong"]
        return (f" Not as before: {'; '.join(left[:2])}{f'; and {len(left) - 2} more' if len(left) > 2 else ''}." if left else "") + (" Say “back to normal” and I try again." if left and self._owed else "")

    def _end(self) -> None:
        run, self.now = self.now, None
        run.over = True
        self._own_back(run)
        self.take_back()
        self.hud.changed.emit()
        opened = any(state in ("done", "doing") and self._opens(line) for line, state, _ in run.steps)
        if not self._last.is_set() and any(state == "doing" for _, state, _ in run.steps):
            self.hud.manager.caption.say("Back to normal, once the step I am at is over.", tag=f"{run.name.upper()[:11]} ENDS", controls=False, linger_ms=4000)
        end = f"{run.name.capitalize()} mode is off."

        def then(left: Any) -> None:
            self.sound("done")
            self.say(end + self._not_back(left) + (" What it opened stays open." if opened else ""))
        if run.before or self._owed or not self._last.is_set():
            self._in_turn(lambda: self._home_back(run), then)
        else:
            then([])

    @staticmethod
    def _opens(line: str) -> bool:
        try:
            return read_step(line, themes.THEMES).kind in ("open", "run", "serve", "workspace")
        except Refused:
            return False

    # -- for a model
    def tools(self) -> list[Offered]:
        return [offered("mode", ModeSwitch, self._switch)]

    def _switch(self, a: ModeSwitch) -> tuple[bool, str]:
        name = self._called(a.name).removesuffix(" mode")
        if name not in self.book.names():
            return False, f"There is no such mode. There are: {', '.join(self.book.names())}."
        self._ordered.emit("on" if a.on else "off", name)
        return True, "It is being done. The person sees each step and hears how it went; do not guess at it."
