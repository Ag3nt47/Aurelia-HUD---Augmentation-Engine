"""Where a new ability of the HUD plugs in: one file in this folder with one subclass of ``Feature``.

The file is found by itself. From it she gets the feature's orders, its tools for a model, a line for every prompt, a slow
tick, the presses on its windows and a switch in the menu that is remembered. A feature that fails is logged, and switched
off for the session when it goes on failing: it never takes her down.

Everything here is called on the window's thread, save a tool's ``run`` and ``context``, which the conversation's thread
calls. A feature does what may block on ``work`` and comes back with ``then``.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Signal

from ... import quiet
from ...mind.brain import Tool
from ...mind.commands import Command, hers
from ...mind.tools import _schema

log = logging.getLogger("aurelia.hud")

FAILS = 5                   # this many faults in a row, and a feature rests until the next start


@dataclass(frozen=True)
class Offered:
    """A tool a feature gives the model. ``run`` gets the checked input and answers in words, or with (whether it went well, words)."""
    tool: Tool
    run: Callable[[Any], Any]
    model: Any = None       # the pydantic class the input is checked with; without it the input comes as it was sent
    unasked: bool = False   # may run when nobody asked for anything: only what shows and changes nothing
    small: bool = False     # a small model on a modest computer gets it too


def offered(name: str, model: Any, run: Callable[[Any], Any], **how: bool) -> Offered:
    """A tool from a pydantic class: its doc text says when to use it, its fields are the input."""
    return Offered(Tool(name, " ".join((model.__doc__ or "").split()), _schema(model)), run, model, **how)


class Feature(QObject):
    key = ""                                    # its short name: in the settings, and in front of its orders
    title = ""                                  # the words of its switch in the menu; empty for none
    names: tuple[str, ...] = ()                 # what "turn on …" may call it, besides its title
    on_by_default = True                        # False for all that remembers the screen or uses the camera or the microphone anew
    orders: tuple[tuple[str, str], ...] = ()    # (name, pattern): all that is said must fit; the first group is the order's text
    prompts = ("", "")                          # what she says when it is switched on, and off, by word
    when_off: dict[str, str] = {}               # by an order's name: what she answers to it while it is off, when none of her own orders knows the words
    by_name: tuple[str, ...] = ()               # those of them that speak of the feature itself. The others are said only where no model is there to answer

    _done = Signal(object, object)

    def __init__(self, hud: Any) -> None:
        super().__init__(hud)
        self.hud = hud                          # the Assistant
        self.on = False
        self._done.connect(lambda then, found: self.on and then(found))
        self.setup()

    # -- what a feature fills in ---------------------------------------------------------------------------
    def setup(self) -> None:
        """Once, when she is put together. Nothing that takes time, no thread, no timer."""

    def start(self) -> None:
        """It is switched on."""

    def stop(self) -> None:
        """It is switched off, or she closes: everything it started ends here."""

    def erase(self) -> None:
        """The person switched it off, which closing her is not: what it kept of the screen, the camera or the microphone goes now.
        After ``stop``."""

    def tick(self, now: float) -> None:
        """Every three seconds. Not while the screen is ignored, she looks away, or a full-screen app is in front (see ``always``)."""

    always = False                              # tick in the quiet states too

    def minds(self, order: Command) -> bool:
        """Whether words that fit one of its orders are meant for it as things stand, as "close that" is only while something of
        its own is up. False leaves them to all the others who might know them. Asked often: look at what is known, and change nothing."""
        return True

    def obey(self, order: Command, typed: bool) -> bool:
        """One of its orders; ``order.name`` comes without the key. False: it was not meant for it after all."""
        return False

    def parting(self, typed: bool) -> bool:
        """It is about to be switched off by word. True when it sees to that itself, as when a word heard in the room would delete much."""
        return False

    def tools(self) -> list[Offered]:
        return []

    def brain(self, brain: Any, choice: str) -> Any:
        """The model that was just chosen, or None: gives back the one she is to think with, which is this one or something around it."""
        return brain

    def tag(self) -> str:
        """A state of hers that lasts, in a word or two in capitals: it stands beside the time for as long as it holds. Asked often, so it is known already."""
        return ""

    def context(self) -> str:
        """A short fact for the head of every prompt, already measured. Runs on the conversation's thread."""
        return ""

    def picture(self, text: str) -> Optional[tuple[Optional[bytes], str]]:
        """What a model should see with these words of the person's, in place of the window under the reticle: a JPEG (or None)
        and the words that go with it. None leaves it as it is. Runs on the conversation's thread; never while she does not look."""
        return None

    def pressed(self, message: dict) -> bool:
        """A button, form or choice on one of its windows (``story_id`` begins them). True when it was its own."""
        return False

    def focused(self, attention: Any) -> None:
        """What the reticle is on, once it is known: an ``Attention``, or None."""

    def heard(self, text: str) -> None:
        """What the person said or typed, before it is acted on."""

    def remarked(self, sentence: str, tag: str) -> None:
        """She said or showed something nobody asked for, whichever part of her it came from."""

    def noticed(self, sentence: str, tag: str) -> None:
        """A silent line of hers has just gone up at the edge."""

    def quieted(self, quiet: bool) -> None:
        """The screen is ignored, given to a full-screen app or to an admin prompt; or she is back."""

    def pieces(self) -> list[Any]:
        """Small windows of its own that are up now, beside her cards: her senses are told, and do not take them for the screen's."""
        return []

    # -- what a feature may use ------------------------------------------------------------------------------
    def story_id(self, name: str = "") -> str:
        return f"aurelia-{self.key}" + (f"-{name}" if name else "")

    def show(self, story: Any) -> None:
        """A ``Story`` (or a scene) goes up, or is changed where it stands. From any thread; nothing goes up once it is switched off."""
        scene = story.build() if hasattr(story, "build") else story
        self._done.emit(lambda _: self.hud._scene.emit(scene), None)

    def take_back(self, name: str = "") -> None:
        self.hud._back.emit(self.story_id(name))

    def note(self, sentence: str, tag: str = "NOTICED", offer: Optional[Command] = None) -> None:
        """Something she noticed: a silent line at the edge, said aloud only when she was spoken to a moment ago. ``offer``:
        what a plain "yes" then does. On the window's thread."""
        self.hud.remark(sentence, tag)
        if offer is not None:
            self.hud.chat.offer = offer

    def say(self, sentence: str) -> None:
        """An answer to something asked. From any thread."""
        self.hud._speak.emit(sentence)

    def sound(self, name: str) -> None:
        self.hud._sounding.emit(name)

    def order(self, name: str, text: str = "") -> Command:
        """One of its own orders, as an offer or a button names it."""
        return Command(f"{self.key}.{name}", text)

    def offer_anew(self, own: Callable[[str], bool]) -> None:
        """Its tools are others than they were. The model she talks with gets them at once, and the talk goes on: one made
        anew would have forgotten it. ``own`` tells the names of this feature's tools. On the window's thread."""
        brain = self.hud.talk.brain
        if brain is not None:
            few = self.hud.profile.name != "full" and self.hud.brain_choice in ("auto", "ollama")       # as Assistant.set_brain has it
            brain.exchange(own, [one.tool for one in (self.tools() if self.on else []) if one.small or not few])

    def work(self, do: Callable[[], Any], then: Optional[Callable[[Any], None]] = None) -> None:
        """Does it on a thread of its own, and hands what it gives to ``then`` on the window's thread. Nothing comes back once
        the feature was switched off; what fails is logged and comes back as None."""
        def run() -> None:
            try:
                found = do()
            except Exception:
                log.exception("%s failed at its work", self.key)
                found = None
            if then is not None:
                try:
                    self._done.emit(then, found)
                except RuntimeError:            # she was closed meanwhile
                    pass
        quiet.start(threading.Thread(target=run, name=f"aurelia-{self.key}", daemon=True))


class Features:
    """All of them, and the one place where she asks them."""

    def __init__(self, hud: Any, stored: Callable[[str, bool], bool] = lambda name, default: default, classes: Optional[list[type[Feature]]] = None) -> None:
        self.hud, self._stored = hud, stored
        self.all: dict[str, Feature] = {}
        self._fails: dict[str, int] = {}
        self._quiet = False
        for made in classes if classes is not None else found():
            try:
                self.all[made.key] = made(hud)
            except Exception:
                log.exception("The feature %s could not be made", made.key)
        self._patterns = [(key, name, re.compile(rf"(?:(?:please|now|can you|could you|would you)\s+)*(?:{pattern})(?:\s+please)?[\s.!?]*", re.IGNORECASE))
                          for key, feature in self.all.items() for name, pattern in feature.orders]

    def __getitem__(self, key: str) -> Feature:
        return self.all[key]

    def _each(self) -> list[Feature]:
        return [feature for feature in self.all.values() if feature.on]

    def _ask(self, feature: Feature, what: str, *given: Any, otherwise: Any = None) -> Any:
        try:
            answer = getattr(feature, what)(*given)
            if what == "tick":
                self._fails.pop(feature.key, None)
            return answer
        except Exception:
            log.exception("The feature %s failed at %s", feature.key, what)
            self._fails[feature.key] = self._fails.get(feature.key, 0) + 1
            if self._fails[feature.key] >= FAILS and feature.on and what == "tick":
                feature.on = False
                self._ask(feature, "stop")
                log.error("The feature %s goes on failing: it rests until the next start", feature.key)
            return otherwise

    # -- its life ----------------------------------------------------------------------------------------------
    def start(self) -> None:
        for feature in self.all.values():
            if not feature.title or self._stored(f"feature_{feature.key}", feature.on_by_default):
                feature.on = True
                self._ask(feature, "start")

    def close(self) -> None:
        for feature in self._each():
            self._ask(feature, "stop")
            feature.on = False

    def switch(self, key: str, on: bool) -> None:
        feature = self.all[key]
        self.hud.guide.keep(f"feature_{key}", on)
        if feature.on == on:
            if not on:                          # it rested after faults: what it kept is still there
                self._ask(feature, "erase")
            return
        feature.on = on
        self._fails.pop(key, None)
        self._ask(feature, "start" if on else "stop")
        if not on:
            self._ask(feature, "erase")
        if self.hud.talk.brain is not None and self._ask(feature, "tools", otherwise=[]):
            self.hud.set_brain(self.hud.brain_choice)       # a model is told of its tools when it is made
        self.hud.changed.emit()

    def tick(self, quiet: bool) -> None:
        if quiet != self._quiet:
            self._quiet = quiet
            for feature in self._each():
                self._ask(feature, "quieted", quiet)
        now = time.monotonic()
        for feature in self._each():
            if feature.always or not quiet:
                self._ask(feature, "tick", now)

    # -- what is said and pressed ---------------------------------------------------------------------------------
    def understand(self, text: str) -> Optional[Command]:
        for key, name, pattern in self._patterns:
            if self.all[key].on and (fits := pattern.fullmatch(text)):
                said = next((part for part in fits.groups() if part), "").strip()
                if self._ask(self.all[key], "minds", Command(name, said), otherwise=False):
                    return Command(f"{key}.{name}", said)
        if fits := re.fullmatch(r"(?:turn|switch) (on|off) (?:the |your )?(.+?)[.!]?|(?:turn|switch) (?:the |your )?(.+?) (on|off)[.!]?", text.strip(), re.IGNORECASE):
            called, on = (fits[2] or fits[3]).lower(), (fits[1] or fits[4]).lower() == "on"
            for key, feature in self.all.items():
                if feature.title and called in [re.sub("^(?:the|your) ", "", name.lower()) for name in (feature.title, *feature.names)]:
                    return Command(f"{key}.{'+' if on else '-'}")
        for key, name, pattern in self._patterns:       # what is off comes last: it can only say how to have it
            feature = self.all[key]
            if not feature.on and name in feature.when_off and (name in feature.by_name or self.hud.talk.brain is None) and pattern.fullmatch(text) and hers(text) is None:
                return Command(f"{key}.{name}")
        return None

    def obey(self, order: Command, typed: bool) -> bool:
        key, _, name = order.name.partition(".")
        feature = self.all.get(key)
        if feature is None:
            return False
        if name in ("+", "-"):
            if name == "+" and not feature.on_by_default and not typed:     # a voice on the radio must not open an eye or an ear of hers
                self.hud.say("To switch that on, type it or use the menu.")
                return True
            if name == "-" and feature.on and self._ask(feature, "parting", typed, otherwise=False):
                return True
            self.switch(key, name == "+")
            self.hud.say(feature.prompts[0 if name == "+" else 1] or f"{feature.title} is {'on' if name == '+' else 'off'}.")
            return True
        if not feature.on and name in feature.when_off:
            self.hud.say(feature.when_off[name])
            return True
        return feature.on and bool(self._ask(feature, "obey", Command(name, order.text), typed, otherwise=False))

    def outbound(self, message: dict) -> bool:
        story = str(message.get("storyline_id", ""))
        for feature in self._each():
            if story == feature.story_id() or story.startswith(feature.story_id() + "-"):
                self._ask(feature, "pressed", message)
                return True
        return False

    def tell(self, what: str, *given: Any) -> None:
        """``focused``, ``heard``, ``remarked`` or ``noticed``, to everyone."""
        for feature in self._each():
            self._ask(feature, what, *given)

    def pieces(self) -> list[Any]:
        return [piece for feature in self._each() for piece in self._ask(feature, "pieces", otherwise=[]) or []]

    # -- for a model ------------------------------------------------------------------------------------------------
    def offers(self) -> dict[str, Offered]:
        return {one.tool.name: one for feature in self._each() for one in self._ask(feature, "tools", otherwise=[]) or []}

    def brain(self, brain: Any, choice: str) -> Any:
        for feature in self._each():
            brain = self._ask(feature, "brain", brain, choice, otherwise=brain)
        return brain

    def tag(self) -> str:
        return next((words for feature in self._each() if (words := self._ask(feature, "tag", otherwise=""))), "")

    def picture(self, text: str) -> Optional[tuple[Optional[bytes], str]]:
        return next((given for feature in self._each() if (given := self._ask(feature, "picture", text)) is not None), None)

    def context(self) -> list[str]:
        return [words for feature in self._each() if (words := self._ask(feature, "context", otherwise=""))]


def found() -> list[type[Feature]]:
    """The features in this folder, by their files' names. One that cannot be read is left out, and the log says why."""
    out = []
    for module in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if module.name.startswith("_"):
            continue
        try:
            read = importlib.import_module(f"{__name__}.{module.name}")
        except Exception:
            log.exception("The feature file %s could not be read", module.name)
            continue
        out += [thing for thing in vars(read).values() if isinstance(thing, type) and issubclass(thing, Feature) and thing.key and thing.__module__ == read.__name__]
    return out
