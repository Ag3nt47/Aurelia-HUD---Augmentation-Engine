"""Sensing in its own process, with the same face as ``Watch``, plus ``look`` for a whole picture."""

from __future__ import annotations

import faulthandler
import itertools
import logging
import os
import signal
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from .. import faults
from ..child import Child, Pipe
from .privacy import Privacy
from .profile import PROFILES, Profile
from .watch import Focus, Watch

log = logging.getLogger("aurelia.sense")


@dataclass(frozen=True)
class Look:
    """A picture of part of the screen, with private windows painted out.

    A point (px, py) in the picture is (left + px * scale, top + py * scale) on the desktop."""

    jpeg: bytes
    left: int
    top: int
    scale: float
    width: int
    height: int
    hidden: int = 0
    windows: tuple = ()


class Senses:
    def __init__(self, profile: Profile, *, on_focus: Callable[[Focus], None],
                 own: Callable[[], Iterable[tuple[int, int, int, int]]] = tuple, hide: Iterable[str] = ()) -> None:
        self.profile, self._on_focus, self._own = profile, on_focus, own
        self.paused = False
        self.words_from, self.names_from = "none", ""     # what reads the picture, and what asks the apps
        self.lost = False
        self._point = (0, 0)
        self._told: list = []
        self._numbers = itertools.count(1)
        self._waiting: dict[int, tuple[threading.Event, list]] = {}
        self._child = Child("aurelia.sense.process", (profile.name, str(os.getpid()), *hide), self._message, self._again, self._gone)

    def start(self) -> None:
        self._child.start()

    def stop(self) -> None:
        self._child.close()

    @property
    def pid(self) -> int:
        return self._child.pid

    def _again(self) -> None:
        self._release()
        self.pause(self.paused)
        self.point(*self._point)

    def _gone(self) -> None:
        self.lost = True
        self._release()

    def _release(self) -> None:
        for event, _ in list(self._waiting.values()):
            event.set()

    def point(self, x: int, y: int) -> None:
        self._point = (x, y)
        self._told = list(self._own())
        self._child.send(("point", x, y, self._told))

    def drawn(self) -> None:
        """Tells where Aurelia draws now, when that changed without the pointer moving."""
        boxes = list(self._own())
        if boxes != self._told:
            self._told = boxes
            self._child.send(("own", boxes))

    def give(self, inside: tuple, targets: list, turn: Optional[int] = None) -> None:
        """Things in a picture that no app tells of: from now on the reticle finds them too, for as long as the pointer stays inside."""
        self._child.send(("given", inside, targets, turn))

    def clicked(self) -> None:
        self._child.send(("clicked",))

    def ask(self, what: str, by: int = 0) -> None:
        self._child.send(("ask", what, by))

    def pause(self, on: bool) -> None:
        self.paused = on
        self._child.send(("pause", on))

    def look(self, box: Optional[tuple[int, int, int, int]] = None, longest: Optional[int] = None, timeout: float = 6.0) -> Optional[Look]:
        """Waits for the picture, so call it off the drawing thread. Refused while paused."""
        return None if self.paused else self._question(box, longest or self.profile.look_px, timeout)

    def what(self, x: int, y: int, timeout: float = 4.0) -> list:
        """What is at this point, smallest first. Waits, as ``look`` does."""
        return self._question((x, y), 0, timeout) or []

    def everything(self, timeout: float = 12.0) -> list:
        """All there is on the screen, in every window that can be seen. Waits, as ``look`` does."""
        return [] if self.paused else self._question(None, -1, timeout) or []

    def in_use(self, timeout: float = 3.0) -> Optional[tuple[str, str, str]]:
        """App, title and what can be read where the keyboard is: the terminal or the editor in front. None where the app does
        not tell, it is private, or she does not look. Waits, as ``look`` does."""
        return None if self.paused else self._question(None, -2, timeout)

    def _question(self, box, longest: int, timeout: float):
        number, event, answer = next(self._numbers), threading.Event(), []
        self._waiting[number] = (event, answer)
        try:
            if not self._child.send(("look", number, box, longest, list(self._own()))):
                return None
            event.wait(timeout)
            return answer[0] if answer else None
        finally:
            self._waiting.pop(number, None)

    def _message(self, message: tuple) -> None:
        what, *rest = message
        if what == "focus":
            self._on_focus(rest[0])
        elif what == "ready":
            self.words_from, self.names_from = rest
        elif what == "look":
            event, answer = self._waiting.get(rest[0], (None, None))
            if event is not None:
                if rest[1] is not None:
                    answer.append(rest[1])
                event.set()


class Drawn:
    """Where Aurelia draws, and drew a moment ago: a capture can be a frame or two older than what
    was told last, and a piece of the reticle left in it would be taken for a thing on the screen."""

    LAG_S = 0.07

    def __init__(self) -> None:
        self._told: deque[tuple[float, list]] = deque(maxlen=16)

    def now(self, boxes: list) -> None:
        self._told.append((time.monotonic(), boxes))

    def boxes(self) -> set:
        told, since = list(self._told), time.monotonic() - self.LAG_S
        # Each held until the next was told, so what counts is when it was replaced.
        return {tuple(box) for index, (_, boxes) in enumerate(told) if index + 1 == len(told) or told[index + 1][0] >= since for box in boxes}


def main(argv: list[str]) -> None:
    pipe = Pipe()
    faults.watch()
    if hasattr(signal, "SIGUSR1"):
        faulthandler.register(signal.SIGUSR1)  # says where it is, when it seems stuck
    logging.basicConfig(level=logging.WARNING, format="aurelia-sense: %(message)s")
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # so that its pixels are the screen's pixels
        except OSError:
            pass
    profile, parent, privacy = PROFILES[argv[0]], int(argv[1]), Privacy(argv[2:])
    own = Drawn()

    def finder():
        from .elements import open_finder
        return open_finder(privacy, {os.getpid(), parent})

    watch = Watch(profile, on_focus=lambda focus: pipe.send(("focus", focus)),
                  on_look=lambda number, look: pipe.send(("look", number, look)), on_ready=lambda words, names: pipe.send(("ready", words, names)),
                  own=own.boxes, privacy=privacy, finder=finder, own_pids=(os.getpid(), parent))
    watch.start()
    while (message := pipe.receive()) is not None:
        what, *rest = message
        if what == "point":
            own.now(rest[2])
            watch.point(rest[0], rest[1])
        elif what == "clicked":
            watch.clicked()
        elif what == "own":
            own.now(rest[0])
        elif what == "given":
            watch.give(*rest)
        elif what == "ask":
            watch.ask(*rest)
        elif what == "pause":
            watch.pause(rest[0])
        elif what == "look":
            own.now(rest[3])
            watch.look(rest[0], rest[1], rest[2])
    watch.stop()
    os._exit(0)  # without waiting for an app that does not answer


if __name__ == "__main__":
    main(sys.argv[1:])
