"""A light sense of what the person is doing: which window is in front, whether they type, read, watch, play, are in a call
or away, what is coming up and how the computer is doing. The deciding is in ``aurelia.mind.situation``; this gathers the
facts every three seconds and holds the one ``Situation`` others may read.

Of a copy she knows by herself only that there was one, and whether it was text, a picture or a file. What sort of text it is
she reads only with "Notice what I copy" switched on, and even then she keeps the kind and lets the text go.
"""

from __future__ import annotations

import os
import socket
import statistics
import time
from datetime import timedelta
from typing import Any, Optional

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

from ...mind import situation
from ...mind.agenda import local_now
from ...mind.commands import Command
from ...mind.gate import Moment
from ...mind.situation import AWAY, CALL, Facts, Machine, Situation
from ...sense import person
from ...sense.front import Front, open_front
from . import Feature

SOON_MIN = 10               # an appointment this near is worth a word in a prompt
NET_EVERY_S = 300.0         # how often she sees how long the network takes to answer
NET_AFTER_S = 60.0          # not while she wakes up
#: A public name server. Only a connection is opened, and closed at once: nothing is asked and nothing is sent.
NET_AT = ("1.1.1.1", 443)
TYPING_S = 3.2              # a key was used since the last look


def reach(at: tuple[str, int] = NET_AT, timeout: float = 2.0) -> Optional[float]:
    """How many milliseconds the network takes to answer. None when it does not."""
    began = time.perf_counter()
    try:
        with socket.create_connection(at, timeout):
            return (time.perf_counter() - began) * 1000
    except OSError:
        return None


class Aware(Feature):
    key, title, names = "aware", "Notice what I am doing", ("situation", "awareness", "noticing what i am doing")
    orders = (("now", r"what (?:am i|do you think (?:i am|i'm)) (?:doing|up to)(?: right)?(?: now)?|what do you (?:know|notice) about what i(?: am|'m) doing"),
              ("network", r"how(?:'s| is| fast is) (?:the|my) (?:network|internet|connection|wi-?fi)(?: doing)?|(?:check|test|measure) (?:the |my )?(?:network|internet|connection|latency|ping)|what(?:'s| is) (?:the|my) (?:latency|ping)"),
              ("copies_on", r"(?:notice|watch|look at) what i copy"), ("copies_off", r"(?:stop (?:noticing|watching|looking at)|don'?t (?:notice|watch|look at)) what i copy"))
    prompts = ("I keep an eye on which window you are in, and on nothing in it.", "I no longer notice what you are doing.")
    always = True               # a film or a game that fills the screen is something one does, too

    def setup(self) -> None:
        self.machine = Machine()
        self.vitals: dict[str, float] = {}
        self.latency: Optional[float] = None
        self.copied: tuple[str, float] = ("", 0.0)
        self.handle = 0                         # the window in front
        self._front: Any = None
        self._person: Any = None
        self._was = Front()
        self._net_at = 0.0
        self._board: Any = None

    @property
    def now(self) -> Situation:
        return self.machine.now

    def start(self) -> None:
        self._front = open_front(self.hud.privacy, {os.getpid(), self.hud.senses.pid or 0})
        self._person = person.open_person()
        self._net_at = time.monotonic() + NET_AFTER_S
        self._board = QGuiApplication.clipboard()
        self._board.dataChanged.connect(self._on_copy)

    def stop(self) -> None:
        if self._board is not None:
            self._board.dataChanged.disconnect(self._on_copy)
        self._board = self._front = self._person = None
        self._forget()

    def _forget(self) -> None:
        self.machine.forget()
        self.copied, self._was, self.handle, self.vitals = ("", 0.0), Front(), 0, {}

    # -- gathering --------------------------------------------------------------------------------------------------
    def tick(self, now: float) -> None:
        hud = self.hud
        if hud.ignoring or hud.prompted or hud.looks_away:
            if self.machine.now.seen_at >= 0 or self.copied[0]:
                self._forget()                  # she was asked not to look: nothing of before is held on to either
            return
        self.vitals = hud.vitals.read(2.0)
        self.machine.feed(self._facts(now), now)
        if now >= self._net_at and hud.research.scholar.online and self.now.state != AWAY:
            self._net_at = now + NET_EVERY_S
            self.work(reach, self._reached)

    def _facts(self, now: float) -> Facts:
        hud = self.hud
        front = self._front.now()
        if front is None and hud.beneath is not None and not self._was.handle:      # the desktop does not say: what the pointer is on, then
            what = hud.beneath
            front = Front("", "", 0, True) if what.private else Front(what.app, what.window or what.label)
        front = self._was = front or self._was  # one of her own windows is in front: the person is still at what they were at
        self.handle = front.handle
        idle, on = self._person.idle(), hud._on
        still = now - hud._stirred
        # Something was used and it was not the pointer: which key it was is never known.
        typing = idle < TYPING_S and idle < still - 0.3
        address = str(on.target.extra.get("address", "")) if on is not None and on.target is not None and not on.target.private and front.title and on.target.window == front.title else ""
        film = bool(on is not None and on.playing) or hud.research.follower.on
        return Facts(front.app, front.title, address, front.private, bool(hud.aside), film, idle, typing, tuple(hud.on_call[:3]))

    def _reached(self, took: Optional[float]) -> None:
        self.latency = took
        if took is None:                        # no network, or one that lets only a proxy out: that is not known, and seldom tried again
            self._net_at = time.monotonic() + 3 * NET_EVERY_S

    # -- what was copied ------------------------------------------------------------------------------------------------
    def _on_copy(self) -> None:
        hud = self.hud
        if self._board.ownsClipboard() or self._was.private or hud.ignoring or hud.prompted or hud.looks_away or hud.aside:
            return                              # what she put there herself is no news, and what comes from a private window is not hers to know
        holds = self._board.mimeData()
        kind = situation.shape_of_copy(holds.formats()) if holds is not None else ""
        self.copied = (kind, time.monotonic()) if kind else ("", 0.0)
        reader = hud.features.all.get("copied")
        if kind == "a text" and reader is not None and reader.on:
            QTimer.singleShot(120, reader, reader.read)     # the app that copied has its hands free again

    # -- telling -------------------------------------------------------------------------------------------------------------
    def coming(self) -> str:
        """The appointment of the next ten minutes, in words."""
        now = local_now()
        near = next((e for e in self.hud.guide.agenda.coming(1, now) if not e.all_day and e.source != "seen" and timedelta(0) <= e.until(now) <= timedelta(minutes=SOON_MIN)), None)
        if near is None:
            return ""
        left = round(near.until(now).total_seconds() / 60)
        return f"“{situation.clip(near.title, 60)}” starts {f'in {left} minutes' if left > 1 else 'in a minute' if left else 'now'}"

    def context(self) -> str:
        now = self.now
        if now.seen_at < 0:
            return ""
        if self.hud.aside:
            now = situation.without_place(now)
        return situation.header(now, time.monotonic(), copied=self.copied, vitals=self.vitals, latency=self.latency, coming=self.coming(), hour=local_now().hour)

    def moment(self) -> Moment:
        """What matters for whether this is a good time to be told something."""
        hud, now = self.hud, self.now
        waits = hud.chat.offer is not None and hud.spoken_to(60)        # she asked something a moment ago: a yes belongs to that
        return Moment(now.state, now.typing, bool(hud.on_call) or now.state == CALL, waits or not hud.guide.quiet_enough() or hud.steps.dictating, bool(hud.aside or hud.ignoring or hud.prompted or hud.looks_away))

    # -- asked ----------------------------------------------------------------------------------------------------------------
    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "now":
            self.say(self.words())
        elif order.name == "network":
            self.work(lambda: [reach() for _ in range(3)], self._tell_network)
        elif order.name in ("copies_on", "copies_off"):         # what is switched off takes no orders, so its switch is asked for here
            return self.hud.features.obey(Command("copied.+" if order.name == "copies_on" else "copied.-", ""), typed)
        return True

    def _tell_network(self, took: Optional[list]) -> None:
        times = [one for one in took or [] if one is not None]
        if not times:
            self.say("Nothing answers out there. There is no network, or it lets me through only by a proxy.")
            return
        self.latency = statistics.median(times)
        self.say(f"The network answers in {self.latency:.0f} milliseconds{': that is slow.' if self.latency >= 250 else '.'}{' Not every try came through.' if len(times) < len(took) else ''}")

    def words(self) -> str:
        """What she thinks the person is doing, to their face."""
        now, at = self.now, time.monotonic()
        if now.seen_at < 0:
            return "I have not looked yet."
        if now.private:
            return "You have a private window in front. What is in it is yours."
        # Asking her is typing or speaking, so "away" is over by the time it is said.
        doing = {"in a call": "You are in a call", "away": "You just came back", "": "You are at the computer"}.get(now.state, f"You are {now.state}")
        thing = situation.clip(now.at_work_on, 70)
        where = f"{', with' if now.state in ('', AWAY) else ':'} {thing}, in {situation.called(now.app)}" if thing and now.app and thing.lower() != now.app.lower() else f", in {situation.called(now.app)}" if now.app else ""
        long = situation.lasting(at - now.since)
        first = f"{doing}{where}{f', {long}' if now.state not in ('', AWAY) and long != 'just now' else ''}."
        more = [words for words in (f"{situation.loads(self.vitals)}." if situation.loads(self.vitals) else "", f"{self.coming()}." if self.coming() else "") if words]
        return " ".join([first, *(one[0].upper() + one[1:] for one in more)])


class Copied(Feature):
    """Reads what is copied, to tell a stack trace from an address. The text is looked at once and let go of."""

    key, title, names = "copied", "Notice what I copy", ("noticing what i copy", "copy notice", "clipboard notice", "clipboard watch")
    on_by_default = False
    prompts = ("I look at what you copy now, only to see what it is. A short line shows what I took it for. Say “stop noticing what I copy” to end it.", "I no longer look at what you copy.")

    def setup(self) -> None:
        self.found: tuple[str, float] = ("", 0.0)       # for whoever offers something about it

    def stop(self) -> None:
        self.found = ("", 0.0)
        aware = self.hud.features.all.get("aware") if hasattr(self.hud, "features") else None
        if aware is not None:
            aware.copied = ("", 0.0)

    def read(self) -> None:
        hud, aware = self.hud, self.hud.features.all["aware"]
        if not self.on or hud.ignoring or hud.prompted or hud.looks_away or hud.aside or aware._was.private:
            return
        text = QGuiApplication.clipboard().text()[:20_000]
        kind = "" if situation.looks_secret(text.strip()) else situation.kind_of_copy(text)
        self.found = aware.copied = (kind, time.monotonic()) if kind else ("", 0.0)
        if kind and hud.guide.quiet_enough() and not hud.spoken_to(10):     # it shows that it looked
            hud.manager.caption.say(f"You copied {kind}.", tag="COPIED", controls=False, linger_ms=1800)
