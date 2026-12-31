"""An AI that sees reads the signs in a video that she cannot make out herself. Off until the person switches it on.

Only small pictures cut out around the letters go out, several on one numbered sheet: never the whole video picture, no
snapshot with a person in it, and nothing that may be a number plate. First choice is a model on this computer, where
nothing leaves it at all; that one waits until the video is over, because it needs the same graphics card. One that is
paid for is asked while the video plays, for a limited number of sheets in each video.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

from ...mind import askread
from ...mind.brain import BrainError
from ...mind.commands import Command
from ...mind.sightings import SIGN
from . import Feature

log = logging.getLogger("aurelia.hud")

SHEETS = {"paid": 20, "free": 80}               # in one video
GATHER_S = 9.0                                  # signs are gathered so long, to go on one sheet together
NEARER = 1.5                                    # a view so much better is worth another question
_OFF = "I read signs only with my own eyes. To let an AI read the ones I cannot, type “turn on the AI sign reader”, or use the menu."


class SignReader(Feature):
    key, title = "reader", "Let an AI read signs I cannot"
    names = ("the ai sign reader", "ai sign reader", "sign reader", "reading signs with an ai", "the ai reader")
    on_by_default = False
    prompts = ("From now on an AI reads the signs I cannot make out. It gets small cut-outs of the letters only: never the whole picture, no people and no number plates.",
               "I read signs with my own eyes only again. Nothing more goes out.")
    when_off = {"who": _OFF}
    by_name = ("who",)
    orders = (("who", r"(?:who|which ai|what) (?:reads|is reading) (?:the |those |these )?signs(?: for you| you can(?:no|['’])t read)?"),)

    def setup(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self.asked: dict[int, askread.Asked] = {}       # by the sign's number
        self.sheets = self.read = 0
        self.video: Any = None
        self.busy, self.rest_until, self.told = False, 0.0, False
        self.who, self.name = "", ""
        self._brain: Any = None                         # the one that answered last
        self._stop = threading.Event()

    def start(self) -> None:
        self._begin()

    def stop(self) -> None:
        self._stop.set()

    def erase(self) -> None:
        self._begin()

    def quieted(self, quiet: bool) -> None:
        if quiet:                                       # she is to look away: what is under way ends too
            self._stop.set()

    # -- who is asked
    def _choose(self) -> tuple[str, Any]:
        """The one on this computer when it can see, else the one the person pays for. Off the window's thread."""
        advisers, first = self.hud.research.advisers, None
        for who in ("free", "paid"):
            if who == "paid" and not self.hud.research.scholar.online:
                break
            try:
                return who, advisers.reader(who, askread.SYSTEM)
            except BrainError as error:
                first = first or error
        raise first or BrainError("There is no AI that can see.")

    def tick(self, now: float) -> None:
        sightings = self.hud.research.sightings
        if sightings._video != self.video:
            self.video, self.asked, self.sheets, self.read, self.told, self.who = sightings._video, {}, 0, 0, False, ""
        if self.busy or now < self.rest_until or not sightings._may():
            return
        todo = self._todo(now, over=bool(sightings._ended))
        if not todo and self._brain is not None:        # through with it: the one on this computer gives the graphics card back
            brain, self._brain = self._brain, None
            self.work(brain.release)
        if not todo or self.sheets >= SHEETS.get(self.who, 80) or self.who == "free" and not sightings._ended:
            return
        self.busy = True
        stop = self._stop = threading.Event()
        video = self.video
        self.work(lambda: self._ask(todo, bool(sightings._ended), stop), lambda found: self._came(video, found))

    def _todo(self, now: float, over: bool) -> list[tuple[askread.Asked, Any]]:
        """The doubtful signs that are out of the picture or were gathered for long enough, with the view to be shown."""
        out, album = [], self.hud.research.sightings.album
        with album.lock:
            for one in reversed(album.known(SIGN)):
                if not askread.wanted(one) or not over and now - one.last < 2.0:
                    continue
                asked = self.asked.get(one.number) or askread.Asked(one)
                good, view = one.views[0]
                if asked.times and not asked.answers and good < NEARER * asked.seen or asked.times >= 3:
                    continue                            # nothing new to show
                if asked.answers:                       # it read something else than she did: another view decides
                    view = one.views[asked.times % len(one.views)][1]
                    if len(one.views) < 2:
                        continue
                out.append((asked, view))
        long = any(now - asked.one.first > GATHER_S for asked, _ in out)
        return out[:askread.ON_ONE] if over or long or len(out) >= askread.ON_ONE else []

    def _ask(self, todo: list, over: bool, stop: threading.Event) -> Optional[tuple]:
        """One sheet, on a thread of its own: who read it, and what stands for each sign. None when nobody was asked."""
        try:
            who, brain = self._choose()
        except BrainError as error:
            return "", "", str(error), [], {}
        if who == "free" and not over:                  # it is known now that it is the one on this computer: that waits for the end
            return who, brain.name, "", [], {}
        if stop.is_set():
            return None
        lines: dict[int, str] = {}
        done: list = []
        try:
            brain.say(askread.ASK.format(len(todo)), askread.sheet([view for _, view in todo]))
            reply = brain.think(lambda piece, kind: None, stop)
            if stop.is_set():
                return None
            lines, done = askread.answers(reply.text, len(todo)), todo
            self._brain = brain
        except BrainError as error:
            return who, brain.name, str(error), done, lines
        return who, brain.name, "", done, lines

    def _came(self, video: Any, found: Optional[tuple]) -> None:
        self.busy = False
        if found is None or video != self.video:
            return
        self.who, self.name, trouble, done, lines = found
        if trouble:
            log.info("No AI read the signs: %s", trouble)
            self.rest_until = time.monotonic() + 120
            if not self.told:
                self.told = True
                self.note(f"Nobody could read the signs for me. {trouble}"[:200], tag="SIGNS")
        if not done:
            return
        self.sheets += 1
        album, better = self.hud.research.sightings.album, 0
        others = [other for one in self.asked.values() for other in one.answers]       # of earlier sheets
        for number, (asked, _) in enumerate(done, 1):
            self.asked[asked.one.number] = asked
            asked.times, asked.seen = asked.times + 1, asked.one.views[0][0] if asked.one.views else asked.seen
            said = lines.get(number)
            stands = askread.believed(asked, said, others) if said else None
            if stands is not None:
                album.stands(asked.one, stands.split(" / "), self.name)
                asked.times, better = 9, better + 1     # that is settled
            elif said and asked.answers and asked.answers[-1] == said:
                asked.one.doubted = True
        self.read += better
        self.hud.research.record.add("signs asked", who=self.name, shown=len(done), read=better)
        if better:
            self.hud.research.sightings.changed.emit()
            with self.hud.research.sightings._wake:
                self.hud.research.sightings._wake.notify_all()

    def tag(self) -> str:
        return "AI READS SIGNS" if self.busy or self.sheets and not self.hud.research.sightings._ended else ""

    def obey(self, order: Command, typed: bool) -> bool:
        if not self.name:
            self.say("An AI on this computer if there is one that sees, else the one you pay for. I have not needed one yet.")
        else:
            where = "It runs on this computer, so nothing leaves it." if self.who == "free" else "It gets cut-outs of the letters only."
            self.say(f"{self.name}. {where} It read {self.read} sign{'' if self.read == 1 else 's'} for me in this video, from {self.sheets} sheet{'' if self.sheets == 1 else 's'}.")
        return True
