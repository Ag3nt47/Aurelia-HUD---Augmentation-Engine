"""Once a morning, when somebody comes back to a computer that rested for long: a quiet line, and the day in one window.

It goes by how long nothing was touched, which the system tells anybody; no camera is opened for it, and which key was pressed is
never known. Who starts typing at once is left alone. The date of the last greeting is all it writes down.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from PySide6.QtCore import QTimer

from ...mind.agenda import local_now
from ...mind.commands import Command
from ...mind.presence import MORNING, Presence, greeting
from ...sense.person import open_person
from ...spatial.paths import data_dir
from ...spatial.storyteller import Story
from . import Feature

LOOK_MS = 500               # between two looks while somebody settles; else every three seconds is enough


class Morning(Feature):
    key, title, names = "presence", "A quiet good morning when I come back", ("the morning greeting", "morning greeting", "greeting me")
    orders = (("brief", r"(?:show me |give me |open |bring up )?(?:my |the )?(?:morning briefing|day at a glance|briefing window)"),)
    prompts = ("I will greet you once in the morning.", "I will not greet you.")

    def setup(self) -> None:
        self.who = Presence()
        self.person: Any = None
        self._locked = False
        self.now, self.clock = local_now, time.time     # the wall clock: the other one may stand still while the computer sleeps
        self._soon = QTimer(self, interval=LOOK_MS)
        self._soon.timeout.connect(self._look)

    def start(self) -> None:
        self.person = self.person or open_person()
        self.who = Presence(self._read())
        if self.hud.wakes and MORNING[0] <= self.now().hour < MORNING[1]:      # she says good morning as she starts: that was it
            self._spent()

    def stop(self) -> None:
        self._soon.stop()

    def _read(self) -> Any:
        try:
            return date.fromisoformat((data_dir() / "greeted").read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return None

    def _spent(self) -> None:
        self.who.greeted = self.now().date()
        try:
            data_dir().mkdir(parents=True, exist_ok=True)
            (data_dir() / "greeted").write_text(self.who.greeted.isoformat(), encoding="ascii")
        except OSError:
            pass

    def tick(self, now: float) -> None:
        if not self._soon.isActive():
            self._look()

    def quieted(self, quiet: bool) -> None:
        if quiet:
            self._soon.stop()
            self.who.back_at = 0.0
            self._locked = self.hud.prompted    # the lock screen counts as being away; a game or a film does not
        elif not self._locked:
            self.who.looked = self.clock()

    def _look(self) -> None:
        idle = self.person.idle()
        if idle == float("inf"):                # this desktop does not tell
            self._soon.stop()
            return
        spent = self.who.greeted
        pointer = time.monotonic() - self.hud._stirred < idle + 0.4
        found = self.who.look(self.clock(), idle, self.now(), pointer)
        if found == "settling":
            if not self._soon.isActive():
                self._soon.start()
            return
        self._soon.stop()
        if self.who.greeted != spent:
            self._spent()
        if found == "greet" and not (self.hud.talk.busy or self.hud.spoken_to(120) or self.hud.on_call):
            today = self._today()
            if self._rows():                    # with nothing to tell, the line is enough
                self._window()
            self.note(greeting(today[0][0] if today else "", len(today)), tag="GOOD MORNING")

    def heard(self, text: str) -> None:
        self.who.back_at = 0.0                  # they have begun themselves

    def _today(self) -> list[tuple[str, str]]:
        """What is left of today: how one says it, and the bare name."""
        now = self.now()
        return [(f"{event.title[:60]}{'' if event.all_day else f' at {event.start:%H:%M}'}", event.title) for event in self.hud.guide.agenda.coming(1, now) if event.start.astimezone(now.tzinfo).date() == now.date() and not event.done]

    def _rows(self) -> dict[str, str]:
        """What there is to tell of the day, or nothing."""
        rows = {f"Today {number}" if number > 1 else "Today": said[:155] for number, (said, _) in enumerate(self._today()[:6], 1)}
        lines = self.hud.braid.brief(most=4) if self.hud.braid.threads else []
        rows |= {("Where you were" if not number else f"And {number + 1}"): line[:155] for number, line in enumerate(lines)}
        rows |= {("Meanwhile" if not number else f"Meanwhile {number + 1}"): line[:155] for number, line in enumerate(self.hud._missed[-3:])}
        return rows

    def _window(self) -> None:
        rows = {"Today": "Nothing on your schedule"} | self._rows()
        self.show(Story(self.story_id(), "This morning", ttl_seconds=600).entity("day", f"{self.now():%A, %d %B}".replace(" 0", " "), "generic", "The day so far", rows))

    def obey(self, order: Command, typed: bool) -> bool:
        self._window()
        return True
