"""The small movements, each tied to something that is really so: her caption moves with her voice or with yours, the scanline
goes over what is being analysed, figures count to their value, text comes line by line, and a silent notice lights two corners.

None of it moves when the person, or their system, asked for less motion. The drawing is in ``hud.small_motion``, the
reticle and the windows themselves; this only says when.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from PySide6.QtCore import QEvent, QTimer

from ...sense.snap import overlap
from ...spatial.micro import small
from ..small_motion import Pulse, Wave
from . import Feature

WORKING = ("analyzing", "researching")
LONGEST_S = 45.0            # whatever takes longer is waiting for something, and the line does not go on for that
CHECK_MS = 250


class Motion(Feature):
    key = "motion"
    title = "Small animations"
    names = ("animations", "small movements", "micro animations")
    prompts = ("The small animations are on.", "The small animations are off.")

    def setup(self) -> None:
        self.wave: Optional[Wave] = None
        self.pulse: Optional[Pulse] = None
        self._work: Optional[tuple[Any, str, float]] = None     # the look that is being worked at, at what, and since when
        self._asked: Optional[tuple[Any, float]] = None         # what an order such as "is this real" is at work on
        self._check = QTimer(self, interval=CHECK_MS)
        self._check.timeout.connect(self._judge)

    def start(self) -> None:
        caption = self.hud.manager.caption
        self.wave, self.pulse = Wave(caption, self.heard_now), Pulse(caption)
        caption.installEventFilter(self)
        self.hud.research._told.connect(self._told)
        self._follow_wish()

    def stop(self) -> None:
        self._check.stop()
        self.hud.reticle.set_scanning(False)
        small.on = False
        self._work = self._asked = None
        if self.wave is None:
            return
        self.hud.manager.caption.removeEventFilter(self)
        self.hud.research._told.disconnect(self._told)
        self.wave.rest()
        self.pulse.rest()
        for piece in (self.wave, *self.pulse.corners, self.pulse):
            piece.deleteLater()
        self.wave = self.pulse = None

    always = True               # a wish for less motion holds in the quiet states too

    def tick(self, now: float) -> None:
        self._follow_wish()

    def moves(self) -> bool:
        """Whether anything may move at all: the program's own choice and the system's, as the reticle was told of them."""
        return self.on and self.hud.manager.motion and self.hud.reticle.motion

    def _follow_wish(self) -> None:
        small.on = self.moves()
        if not small.on:
            self.wave.rest()
            self.pulse.rest()
        elif self.hud.manager.caption.isVisible():
            self.wave.wake()
        self._judge()

    # -- the caption
    def eventFilter(self, piece, event) -> bool:
        if self.wave is not None and event.type() == QEvent.Type.Show and self.moves():
            self.wave.wake()
        elif self.wave is not None and event.type() == QEvent.Type.Hide:
            self.wave.rest()
            self.pulse.rest()
        return False

    def heard_now(self) -> Optional[tuple[float, str]]:
        """The person first: she gives way to them. Then the voice that is saying something. A voice that cannot tell how loud
        it is, as the computer's own, has no waveform: one that is made up would say something that is not so."""
        hearing = self.hud.hearing
        if hearing.detector.speaking and (hearing.holding or hearing.mode != "off"):
            return hearing.detector.level, "text"
        for voice in (self.hud._real_voice, self.hud.manager.director._voice):
            loud = getattr(voice, "loudness", None)
            level = loud() if loud is not None else None
            if level is not None:
                return level, "accent"
        return None

    def noticed(self, sentence: str, tag: str) -> None:
        if self.moves() and self.hud.manager.caption.isVisible():
            self.pulse.beat()

    # -- the scanline
    def _told(self, what: str, data: Any) -> None:
        if what == "examining":
            self._asked = (data, time.monotonic()) if data is not None else None
        elif what == "state" and data.target is None:
            self._asked = None
        elif what != "state":
            return
        self._judge()

    def focused(self, attention: Any) -> None:
        self._judge()

    def _judge(self) -> None:
        """Looked at again while it runs, since work may also end without a word, as when the pointer went elsewhere."""
        looking = self.moves() and self.working()
        self.hud.reticle.set_scanning(looking)
        if looking != self._check.isActive():
            self._check.start() if looking else self._check.stop()

    def working(self) -> bool:
        """Whether what the reticle is on is being analysed at this moment."""
        now, on, look = time.monotonic(), self.hud._on, self.hud.research.scholar.look
        if on is None or on.target is None:
            return False
        if look is None or look.state not in WORKING:
            self._work = None
        elif self._work is None or self._work[0] is not look or self._work[1] != look.state:
            self._work = (look, look.state, now)
        if self._work is not None and now - self._work[2] < LONGEST_S and self._same(look, on):
            return True
        return self._asked is not None and now - self._asked[1] < LONGEST_S and self._same(self._asked[0], on)

    @staticmethod
    def _same(look: Any, on: Any) -> bool:
        return look.target is not None and overlap(look.target.rect, on.target.rect) > 0.3
