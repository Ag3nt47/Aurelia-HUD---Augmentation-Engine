"""The cards a model makes: they grow while it writes them, can be changed where they stand, and can
hold figures that stay up to date.

A card is a program in OpenUI Lang. Its text is read, never run; the only functions it can call are
the few in ``provider``, which read and change nothing.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from ..openui import SceneStream, merge_statements
from ..spatial.schema import SceneError, accept, to_wire

log = logging.getLogger("aurelia.hud")
MOST = 24
LEAST_REFRESH_S = 2.0
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


class Written:
    """The text values at the top of a JSON object, read while the object is still arriving."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.whole: set[str] = set()
        self._depth, self._key, self._text, self._is_key, self._held = 0, "", None, True, ""

    def feed(self, piece: str) -> None:
        text = self._held + piece
        self._held, at = "", 0
        while at < len(text):
            char = text[at]
            if self._text is None:
                if char == '"':
                    self._text = ""
                    if self._depth == 1 and not self._is_key:
                        self.values.setdefault(self._key, "")
                elif char in "{[":
                    self._depth += 1
                    self._is_key = char == "{"
                elif char in "}]":
                    self._depth -= 1
                elif char == ":":
                    self._is_key = False
                elif char == "," and self._depth == 1:
                    self._is_key = True
                at += 1
                continue
            if char == "\\":
                need = 6 if text[at + 1:at + 2] == "u" else 2
                if need == 6 and re.match(r"\\u[dD][89abAB]", text[at:at + 4]):
                    need = 12   # one character written as two halves
                if len(text) - at < max(need, 4 if text[at + 1:at + 2] == "u" else 2):
                    self._held = text[at:]
                    return
                if need == 2:
                    given = _ESCAPES.get(text[at + 1], "")
                else:
                    try:
                        given = json.loads(f'"{text[at:at + need]}"')
                    except ValueError:
                        given = "\ufffd"
                self._add(given)
                at += need
                continue
            if char == '"':
                if self._depth == 1 and self._is_key:
                    self._key = self._text
                elif self._depth == 1:
                    self.whole.add(self._key)
                self._text = None
                at += 1
                continue
            end = at
            while end < len(text) and text[end] not in '"\\':
                end += 1
            self._add(text[at:end])
            at = end

    def _add(self, text: str) -> None:
        self._text += text
        if self._depth == 1 and not self._is_key:
            self.values[self._key] += text


@dataclass
class _Card:
    name: str
    story: str
    title: str
    program: str = ""
    stream: Optional[SceneStream] = None
    given: int = 0                               # how much of the draft the stream already has
    due: dict[str, float] = field(default_factory=dict)


class Cards:
    """``emit`` puts a scene message on the HUD, ``away`` takes a storyline back."""

    def __init__(self, emit: Callable[[dict], None], away: Callable[[str], None], provider: Mapping[str, Any], prefix: str = "aurelia-card-") -> None:
        self._emit, self._away, self._provider, self._prefix = emit, away, provider, prefix
        self._lock = threading.RLock()
        self._cards: dict[str, _Card] = {}
        self._drafts: dict[str, tuple[Written, Optional[_Card]]] = {}
        self._count = 0

    def title(self, story: str) -> str:
        with self._lock:
            return next((card.title for card in self._cards.values() if card.story == story), "")

    def name(self, story: str) -> str:
        with self._lock:
            return next((card.name for card in self._cards.values() if card.story == story), "")

    def _new(self, title: str) -> _Card:
        self._count += 1
        name = f"c{self._count}"
        return _Card(name, f"{self._prefix}{self._count}", title, stream=SceneStream(f"{self._prefix}{self._count}", title=title, provider=self._provider))

    # -- while it is written ---------------------------------------------------------------------------
    def draft(self, call: str, piece: str) -> None:
        """More of the input of a ``show`` that is still arriving."""
        with self._lock:
            written, card = self._drafts.get(call) or (Written(), None)
            written.feed(piece)
            self._drafts[call] = (written, card)
            # The title comes first. A change to a card that is up waits for its end: half a change
            # would let go of whatever it does not name yet.
            if "card" in written.values or "title" not in written.whole or "ui" not in written.values:
                return
            if card is None:
                card = self._new(written.values["title"][:120])
                self._drafts[call] = (written, card)
            ui = written.values["ui"]
            fresh, card.given = ui[card.given:], len(ui)
            try:
                for message in card.stream.push(fresh):
                    self._emit(message)
            except SceneError as error:
                log.info("A card could not be shown while it was written: %s", error)

    def drop(self, call: str) -> None:
        """The model's request was lost or cut off: what stood there of it goes."""
        with self._lock:
            _, card = self._drafts.pop(call, (None, None))
            if card and card.stream.scene:
                self._away(card.story)

    def settle(self) -> None:
        """The model is done: whatever it began to write and did not finish goes."""
        with self._lock:
            for call in list(self._drafts):
                self.drop(call)

    # -- when it is whole ---------------------------------------------------------------------------------
    def show(self, title: str, ui: str, name: str = "", call: str = "", lasts: int = -1) -> tuple[bool, str]:
        """``lasts``: seconds until the card goes by itself; 0 keeps it until it is closed; -1 is the usual five minutes."""
        with self._lock:
            _, card = self._drafts.pop(call, (None, None))
            if name:
                if card and card.stream.scene:
                    self._away(card.story)
                return self._change(name, title, ui)
            card = card or self._new(title)
            try:
                started = card.stream.scene is not None
                messages = [*card.stream.push(ui[card.given:]), *card.stream.finish()]
                if messages and not started:
                    accept(messages[0])  # what the HUD would refuse is told to the model, not claimed as shown
            except SceneError as error:
                return False, f"Nothing could be shown: {error}"
            except Exception as error:
                log.exception("A card could not be read")
                return False, f"The card could not be read: {error}"
            if lasts >= 0 and card.stream.scene is not None:
                # What was drawn while it was written went out with the usual lifetime; the whole of it, once more, carries the one asked for.
                whole = to_wire(card.stream.scene.model_copy(update={"ttl_seconds": None if lasts == 0 else max(5, min(86400, lasts))}))
                messages = [m for m in messages if m.get("type") != "SCENE_SPAWN"] + [whole]
            for message in messages:
                self._emit(message)
            problems = " ".join(card.stream.problems[:8])
            if not messages and not started:
                return False, f"Nothing could be shown. {problems}"
            self._keep(card, ui)
            return True, f"It is on the HUD as card {card.name}." + (f" Left out: {problems}" if problems else "")

    def _change(self, name: str, title: str, patch: str) -> tuple[bool, str]:
        old = self._cards.get(name)
        if old is None:
            return False, f"There is no card {name}. Cards you made: {', '.join(self._cards) or 'none'}."
        card = _Card(name, old.story, title or old.title, stream=SceneStream(old.story, title=title or old.title, provider=self._provider))
        try:
            program = merge_statements(old.program, patch)
            messages = [*card.stream.push(program), *card.stream.finish()]
            if messages:
                accept(messages[0])
        except SceneError as error:
            return False, f"The change could not be shown: {error}"
        except Exception as error:
            log.exception("A change to a card could not be read")
            return False, f"The change could not be read: {error}"
        problems = " ".join(card.stream.problems[:8])
        if not messages:
            return False, f"Nothing could be shown. {problems}"
        before = {w.id for w in old.stream.scene.windows} if old.stream.scene else set()
        after = {w.id for w in card.stream.scene.windows}
        if before - after:
            self._away(old.story)       # a window cannot be taken out of a scene, so the scene starts anew
        for message in messages:
            self._emit(message)
        self._keep(card, program)
        return True, f"Card {name} has changed." + (f" Left out: {problems}" if problems else "")

    def _keep(self, card: _Card, program: str) -> None:
        card.program = program
        now = time.monotonic()
        card.due = {query: now + max(LEAST_REFRESH_S, every) for query, every in (card.stream.session.refresh_seconds() if card.stream.session else {}).items()}
        self._cards[card.name] = card
        while len(self._cards) > MOST:
            del self._cards[next(iter(self._cards))]

    # -- while it stands ------------------------------------------------------------------------------------
    @property
    def live(self) -> bool:
        """Whether a card has figures to bring up to date."""
        now = time.monotonic()
        return any(at <= now for card in list(self._cards.values()) for at in list(card.due.values()))

    def refresh(self, standing: Callable[[str], bool]) -> None:
        """Runs the queries that asked to be run again, for cards that are still open."""
        now = time.monotonic()
        with self._lock:
            for card in self._cards.values():
                due = [query for query, at in card.due.items() if at <= now]
                if not due:
                    continue
                if not standing(card.story):
                    card.due = {}
                    continue
                every = card.stream.session.refresh_seconds()
                card.due.update({query: now + max(LEAST_REFRESH_S, every.get(query, 60)) for query in due})
                try:
                    for message in card.stream.refresh(*due):
                        self._emit(message)
                except Exception:
                    log.exception("A card could not be brought up to date")
                    card.due = {}
