"""Talking with her as with a person: she can be cut into, lets a "mm-hm" pass, and answers softly to a soft voice.

The microphone stays as the person set it: this opens none, and listens only where she listens already. What it measures (how
loud somebody is, whether they whisper, how her own voice comes back) is numbers in memory, and gone when it is switched off.
"""

from __future__ import annotations

import re
import time
from typing import Any, Optional

from PySide6.QtCore import QTimer, Signal

from ...mind import manner, natural, turns
from ...mind.agenda import local_now
from ...mind.commands import Command, called, understand
from ...mind.duplex import Duplex
from . import Feature

DUCKED = 0.25                   # her voice while it is not clear yet whether somebody wants the floor
LOST_MS = 6000                  # so long after somebody began to speak with no word coming of it, she goes on
WAITS_MS = 90000                # and so long she keeps her place when told to hold on


_GO_ON = re.compile(r"[\s,.!]*(?:(?:ok|okay|yes|yeah|all ?right|right|now|please)\b[\s,.!]*)*(?:(?:you can )?(?:go on|continue|carry on|keep going|go ahead)|i'?m (?:back|ready))?(?:[\s,.!]*please)?[\s.!]*", re.IGNORECASE)      # only while she waits


class Talk(Feature):
    key, title, names = "duplex", "Natural conversation", ("cutting in", "full duplex", "natural turn-taking")
    orders = (("whisper", r"whisper(?: mode)?(?: on)?|(?:go (?:in)?to|start|use|turn on|switch to) whisper(?:ing)?(?: mode)?|(?:speak|talk) (?:softly|quietly|in a whisper|more (?:softly|quietly))|(?:speak|talk) (?:a (?:bit|little) )?(?:softer|more softly)|keep your voice down|whisper to me"),
              ("aloud", r"whisper mode off|(?:stop|end|leave|turn off|no more) whisper(?:ing)?(?: mode)?|(?:speak|talk) (?:normally|up again|in your normal voice)|(?:use )?your normal voice(?: again)?|you can speak (?:normally|up)(?: again)?"))
    prompts = ("You can cut in on me now.", "I will stop at any sound again.")
    always = True

    _sure = Signal()
    _nothing = Signal()

    def setup(self) -> None:
        self.whispering = False                 # whisper mode, asked for by word
        self.now = manner.Manner()
        self.usual = manner.Usual()
        self.hour = lambda: local_now().hour
        self._over = self._held = self._waiting = False       # somebody spoke while she did; she is silent for it; until told to go on
        self._quietly = self._whispered = False
        self._heard_at, self._said = -1e9, ""
        self._sure.connect(self._wants_the_floor)
        self._nothing.connect(self._goes_on)
        self._lost = QTimer(self, singleShot=True, interval=LOST_MS)
        self._lost.timeout.connect(self._no_word)

    def start(self) -> None:
        hearing = self.hud.hearing
        hearing.duplex = Duplex()
        hearing.sure, hearing.nothing = self._sure.emit, self._nothing.emit
        natural.tap = _Listened(self.hud, hearing.duplex.played)
        self.hud.turns = self

    def stop(self) -> None:
        self._let_go()
        self.whispering = self._quietly = self._whispered = False
        self.usual = manner.Usual()
        hearing = self.hud.hearing
        hearing.duplex, hearing.sure, hearing.nothing = None, lambda: None, lambda: None
        hearing.detector.keen = 1.0
        if hearing.detector.guard == 1.0 and self.hud.speaker.current is not None:
            hearing.hers(True)                  # back to telling her from others by loudness alone
        if isinstance(natural.tap, _Listened) and natural.tap.hud is self.hud:
            natural.tap = None
        self.hud.turns = None
        self._be(manner.Manner())

    # -- how she sounds ---------------------------------------------------------------------------------------------
    def _be(self, how: manner.Manner) -> None:
        self.now = how
        self.hud.sounds.soft = how.effects
        natural.style.loud, natural.style.ease = how.loud, how.pace
        for voice in self._voices():
            if hasattr(voice, "softly"):
                voice.softly(how.loud, how.pace)

    def _look(self) -> None:
        lately = time.monotonic() - self._heard_at < manner.HOLDS_S
        how = manner.manner(self.hour(), quietly=lately and self._quietly, whispered=lately and self._whispered, soft=self.whispering, on_call=bool(self.hud.on_call))
        if how != self.now:
            self._be(how)

    def hushed(self) -> bool:
        """Asked before each sentence: whether it only stands on the screen. How the voice sounds is set by the way."""
        if self._held:                          # a new sentence: the one whose place was kept is gone
            self._lost.stop()
            self._held = self._waiting = self._over = False
        self._look()
        return self.now.captions

    def tick(self, now: float) -> None:
        self._look()

    def context(self) -> str:
        return manner.for_a_model(self.now)

    def heard(self, text: str) -> None:
        if text != self._said:
            self._whispered = False             # who types is not whispering any more
            if self._held or self._waiting:     # nor does it wait behind a sentence whose place was kept
                self._cut(False, typed=True)
        self._said = ""

    # -- who has the floor --------------------------------------------------------------------------------------------
    def _voices(self) -> list:
        return [voice for voice in (self.hud._real_voice, self.hud.manager.director._voice) if voice is not None]

    def _talks(self) -> bool:
        director = self.hud.manager.director
        return self.hud.speaker.current is not None or director.active and not director.paused

    def _duck(self, loud: float) -> None:
        for voice in self._voices():
            if hasattr(voice, "duck"):
                voice.duck(loud)

    def _hold(self, on: bool) -> bool:
        return any([voice.hold(on) for voice in self._voices() if hasattr(voice, "hold")])

    def began(self) -> bool:
        """Somebody starts to speak. True: she was speaking, and has turned herself down to listen; no more yet."""
        if not self._talks():
            return False
        self._over = True
        if self._waiting:
            return True
        if not self._held:
            self._duck(DUCKED)
        self._lost.start(LOST_MS)
        return True

    def _wants_the_floor(self) -> None:
        """It goes on for longer than a sound of agreement: she is silent, and keeps her place in case it was nothing."""
        if self.on and self._over and not self._held and self._talks():
            self._held = self._hold(True)
            self._lost.start(LOST_MS)

    def _no_word(self) -> None:
        if self.hud.hearing.detector.speaking and not self._waiting:
            self._lost.start(LOST_MS)
        elif self._waiting:                     # nobody came back to it
            self._let_go()
            self.hud.speaker.stop()
        else:
            self._goes_on()

    def _goes_on(self) -> None:
        """It was nothing, or a "mm-hm": on from the same word."""
        if self._waiting:
            return
        self._let_go()
        if self.on and self.hud.speaker.current is not None:
            self.hud.reticle.set_state("think" if self.hud.talk.busy else "seek")

    def _let_go(self) -> None:
        self._lost.stop()
        self._over = self._waiting = False
        if self._held:
            self._held = False
            self._hold(False)
        self._duck(1.0)

    def _measured(self) -> None:
        """How it was said says how to answer."""
        hearing = self.hud.hearing
        if hearing.last.seconds:
            self._whispered = hearing.last.whispered
            self._quietly = not hearing.over_her and not self._whispered and self.usual.quiet(hearing.last)
            self._heard_at = time.monotonic()

    def taken(self, text: str, addressed: bool) -> Optional[tuple[str, bool]]:
        """What to make of what was heard: the words to act on and whether they are for her, or None when there is nothing to do."""
        hud = self.hud
        self._said = ""
        named, words = called(text)
        if hud.on_call and not named and not hud.bar.isVisible():       # the other end of the line is meant, not she
            self._goes_on()
            return None
        over = self._over or self._waiting or self._talks() and (addressed or hud.hearing.unsure)       # unsure: she could not know before the words came that it was not herself
        if addressed or over or hud.bar.isVisible():
            self._measured()
        if not over:
            self._said = text
            return text, addressed
        if self._waiting and _GO_ON.fullmatch(words):
            self._waiting = False
            self._goes_on()
            return None
        turn = turns.meant(words)
        if turn.kind == "agree" and not (self._asks() and (order := understand(words)) is not None and order.name in ("yes", "no")):
            self._goes_on()
            return None
        if turn.kind == "wait":
            if self._held or self._hold(True):
                self._held = self._waiting = True
                self._lost.start(WAITS_MS)
                hud.manager.caption.say("I am waiting. Say “go on”.", tag="WAITING", controls=False, linger_ms=4000)
                return None
            return "stop", True                 # a voice that cannot wait stops
        self._cut(turn.kind == "stop")
        if turn.kind == "stop" and not turn.rest:
            hud.research.record.add("heard", text=text, typed=False)
            hud.stop_everything()
            hud.manager.caption.say("Stopped.", controls=False, linger_ms=1800)
            return None
        self._said = turn.rest or text
        return self._said, True

    def _asks(self) -> bool:
        """Whether a yes would answer something."""
        return self.hud.asker.card is not None or self.hud.chat.offer is not None

    def _cut(self, stop: bool, typed: bool = False) -> None:
        """Somebody takes the floor. The model hears how far she got, and what was still to be said is not said."""
        hud = self.hud
        heard = hud._real_voice.so_far() if hasattr(hud._real_voice, "so_far") else ""
        said = hud.speaker.stop()
        self._let_go()
        if said is not None:
            hud.talk.cut_off(f"{heard} …" if heard and heard != said else said)
        hud.hearing.hers(False)
        if not typed:
            hud.hearing.exchange()
        if stop:
            hud.manager.director.stop()
            if hud.talk.busy:
                hud.talk.stop()

    def obey(self, order: Command, typed: bool) -> bool:
        self.whispering = order.name == "whisper"
        self.hud.hearing.detector.keen = 0.5 if self.whispering else 1.0       # a soft voice is enough then
        if not self.whispering:
            self._whispered = self._quietly = False
        self._look()
        self.say("I will keep it down." if self.whispering else "Back to my normal voice.")
        return True


class _Listened:
    """What she plays, for the ear that takes it out again; only while there is an ear."""

    def __init__(self, hud: Any, played: Any) -> None:
        self.hud, self._played = hud, played

    def add(self, stream: object, sound: bytes, rate: int) -> None:
        if self.hud.hearing.mode != "off":
            self._played.add(stream, sound, rate)

    def over(self, stream: object) -> None:
        self._played.over(stream)
