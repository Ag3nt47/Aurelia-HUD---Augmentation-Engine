"""What two features share that read along: the window the person is on for as long as they are on it, a small lamp that says
so, and a way to answer with something from the screen that is written down nowhere."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication

from ...mind import sidebyside
from ...mind.recollection import bare
from ...mind.understanding import subject_of, tells_nothing
from ...spatial.widgets import paint
from ..visor import Piece
from . import Feature

MOST_TEXT = 12_000


@dataclass
class Stay:
    """One window, for as long as the person is on it."""

    app: str
    title: str
    came: float                                 # by the clock that never jumps
    address: str = ""
    text: str = ""
    seen: set = field(default_factory=set)
    changed: bool = False                       # it says something that was not kept yet
    kept: float = 0.0
    last: float = 0.0                           # when somebody was last there
    spoilt: bool = False                        # a password was asked for here, or it was just forgotten: nothing of it is kept
    pictured: bool = False
    shown: str = ""                             # the title as it was last looked at: that of a private window may differ by a word

    @property
    def key(self) -> tuple[str, str]:
        return self.app, bare(subject_of(self.title, self.app))

    def read(self, texts: list[str]) -> None:
        """What the senses found in it just now, the longest first."""
        for text in texts:
            self.put(text)

    def put(self, text: str) -> None:
        """More of what it says. What is there already is not put there twice."""
        text = text.strip()
        mark = hash(text)
        if not text or mark in self.seen or len(self.text) >= MOST_TEXT:
            return
        if len(self.seen) > 400:
            self.seen.clear()
        self.seen.add(mark)
        if text in self.text:
            return
        if not self.text or self.text in text:
            self.text = text[:MOST_TEXT]
        else:
            lines = [line for line in text.split("\n") if line.strip()]
            new = [line for line in lines if line.strip() not in self.text]
            if not new:
                return
            fresh = "\n".join(lines if len(new) > 0.6 * len(lines) else new)
            self.text = f"{self.text}\n{fresh}"[:MOST_TEXT]
        self.changed = True


class Latest(Stay):
    """One that holds what the window says now, and not all it ever said: a terminal goes on for hours, and a mail program shows one letter after the other."""

    def read(self, texts: list[str]) -> None:
        whole = texts[0].strip() if texts else ""
        if ("\n" in whole or len(whole) >= 200) and whole not in self.text:
            self.text, self.changed = whole[-MOST_TEXT:], True
            self.seen.clear()
        else:
            super().read(texts)


class Follows(Feature):
    """A feature that knows which window the person is on and what it says, from what the senses have read anyway. Private
    windows, and one in which the pointer was on a password field, are ``spoilt``: nothing of them is held."""

    stay: Optional[Stay] = None
    holds = Stay

    def follows(self) -> bool:
        """Whether it reads along at all just now."""
        return True

    def spares(self, app: str, title: str, address: str) -> bool:
        """Whether the person wants this window left alone."""
        return False

    def _leave(self) -> None:
        self.stay = None

    def focused(self, attention: Any) -> None:
        on = self.hud._on
        if on is None or on.target is None or self.hud.senses.paused or not self.follows():
            return
        rungs = (on.target, *on.rungs)
        title = next((r.window for r in rungs if r.window), "") or next((r.label for r in rungs if r.kind == "window"), "")
        app = next((r.app for r in rungs if r.app), "")
        if any(r.private for r in rungs):       # a password field: this window is left alone until they have been elsewhere
            if self.stay is not None and (app, title) == (self.stay.app, self.stay.title):
                self.stay.spoilt, self.stay.text = True, ""
            else:
                self._leave()
            return
        if attention is None or not (title or app) or tells_nothing(subject_of(title, app)):
            return
        address = next((r.extra["address"] for r in rungs if r.extra.get("address")), "")
        now = time.monotonic()
        if self.stay is None or (app, title) != (self.stay.app, self.stay.title) and Stay(app, title, now).key != self.stay.key:
            self._leave()
            spared = self.hud.privacy.private(app, title) or self.hud.privacy.private(app, address) or self.spares(app, title, address)
            self.stay = self.holds(app, title, now, spoilt=spared)
        elif title != self.stay.shown and self.hud.privacy.private(app, title):     # the same page in a private window
            self._leave()
            self.stay = self.holds(app, title, now, spoilt=True)
        stay = self.stay
        stay.shown = title
        stay.last, stay.address = now, address or stay.address
        if stay.spoilt:
            return
        if address and (self.hud.privacy.private(app, address) or self.spares(app, title, address)):
            stay.spoilt, stay.text = True, ""
            return
        stay.read(sorted({r.text for r in rungs if r.text}, key=len, reverse=True))

    def _read_off(self, app: str, title: str) -> str:
        """The words of one window off its picture, and what its app names, in the lines they stand in. Waits: not on the window's thread."""
        there = [t for t in self.hud.senses.everything() if t.app == app and t.window == title and not t.private and t.kind in ("line", "text", "field", "control", "link")]
        return sidebyside.table_text([(tuple(t.rect), t.text if t.kind in ("text", "field") and t.text else t.label) for t in there])

    def _tell(self, sentence: str) -> None:
        """An answer with what stood on the screen in it. Said as any other, but the record she keeps of herself gets none of
        it: there it would outlast what is forgotten."""
        if self.hud.ignoring or self.hud.prompted:
            self.say("I found it. Ask me again when I am back.")
            return
        self.hud.research.record.add("said", text="(from what was on the screen: not written down)")
        self.hud.chat.said(sentence)
        self.hud.speaker.say(sentence)


class Lamp(Piece):
    """That a feature reads along, in two words over the dials, for as long as it does. Seen also where the instruments are off."""

    stays = False                               # none of her windows puts it out: it has to be seen

    def __init__(self, tokens: dict[str, Any], words: dict[str, str], state: Callable[[], str], up: int = 96, plain: tuple[str, ...] = ("on",)) -> None:
        """``words``: what it says in each state, or the state itself; ``plain``: the states in which nothing is out of the ordinary, none for all; ``up``: how far over the lower edge."""
        super().__init__(tokens)
        self._words, self._state, self._up, self._plain = words, state, up, plain

    def light(self, hud: Any) -> None:
        """Shows itself, or changes: nobody else asks it to where the instruments are switched off."""
        if self.sync(None):
            hud._instruments_drew()

    def put(self, hud: Any) -> None:
        hud.visor.pieces += (self,)
        self.light(hud)

    def take_down(self, hud: Any) -> None:
        hud.visor.pieces = tuple(piece for piece in hud.visor.pieces if piece is not self)
        self.hide()
        self.deleteLater()

    def says(self, r: Any) -> Any:
        return self._state() or None

    def sync(self, r: Any) -> bool:
        if (screen := QGuiApplication.primaryScreen()) is not None:
            area = screen.availableGeometry()
            self.setGeometry(area.left() + 14, area.bottom() - self._up, 122, 18)
        return super().sync(r)

    def draw(self, painter, tone, soft, words) -> None:
        painter.fillRect(QRectF(0, 0, self.width(), 17), paint.color(self.tokens["panel"], 0.78))
        plain = not self._plain or self._shown in self._plain
        lit = tone if plain else paint.color(self.tokens["severity"]["warning"])
        painter.setPen(Qt.PenStyle.NoPen if plain else lit)
        painter.setBrush(lit if plain else Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(9, 8.5), 3, 3)
        self.write(painter, QRectF(18, 1, self.width() - 20, 15), self._words.get(self._shown, self._shown), words if plain else lit, -3)


__all__ = ["Follows", "Lamp", "Latest", "MOST_TEXT", "Stay"]
