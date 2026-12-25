"""Sensing in its own process, with the same face as ``Watch``, plus ``look`` for a whole picture."""

from __future__ import annotations

import faulthandler
import itertools
import logging
import os
import signal
import sys
import threading
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from ..child import Child, Pipe
from .privacy import Privacy
from .profile import PROFILES, Profile
from .watch import Change, Focus, Watch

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
    def __init__(self, profile: Profile, *, on_focus: Callable[[Focus], None], on_change: Callable[[Change], None] = lambda change: None,
                 own: Callable[[], Iterable[tuple[int, int, int, int]]] = tuple, hide: Iterable[str] = ()) -> None:
        self.profile, self._on_focus, self._on_change, self._own = profile, on_focus, on_change, own
        self.paused = False
        self.words_from = "none"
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
        elif what == "change":
            self._on_change(rest[0])
        elif what == "ready":
            self.words_from = rest[0]
        elif what == "look":
            event, answer = self._waiting.get(rest[0], (None, None))
            if event is not None:
                if rest[1] is not None:
                    answer.append(rest[1])
                event.set()


def main(argv: list[str]) -> None:
    pipe = Pipe()
    faulthandler.enable()
    if hasattr(signal, "SIGUSR1"):
        faulthandler.register(signal.SIGUSR1)  # says where it is, when it seems stuck
    logging.basicConfig(level=logging.WARNING, format="aurelia-sense: %(message)s")
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # so that its pixels are the screen's pixels
        except OSError:
            pass
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal
    else:
        os.nice(5)
    profile, parent, privacy = PROFILES[argv[0]], int(argv[1]), Privacy(argv[2:])
    own: list[tuple[int, int, int, int]] = []

    def finder():
        from .elements import open_finder
        return open_finder(privacy, {os.getpid(), parent})

    watch = Watch(profile, on_focus=lambda focus: pipe.send(("focus", focus)), on_change=lambda change: pipe.send(("change", change)),
                  on_look=lambda number, look: pipe.send(("look", number, look)), on_ready=lambda words: pipe.send(("ready", words)),
                  own=lambda: list(own), privacy=privacy, finder=finder)
    watch.start()
    while (message := pipe.receive()) is not None:
        what, *rest = message
        if what == "point":
            own[:] = rest[2]
            watch.point(rest[0], rest[1])
        elif what == "own":
            own[:] = rest[0]
        elif what == "ask":
            watch.ask(*rest)
        elif what == "pause":
            watch.paused = rest[0]
        elif what == "look":
            own[:] = rest[3]
            watch.look(rest[0], rest[1], rest[2])
    watch.stop()
    os._exit(0)  # without waiting for an app that does not answer


if __name__ == "__main__":
    main(sys.argv[1:])
