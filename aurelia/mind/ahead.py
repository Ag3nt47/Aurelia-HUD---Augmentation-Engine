"""Work done ahead: jobs that wait for a quiet moment, one worker that does them, and what is ready.

Nothing in here sends, writes or clicks: a job reads and prepares, and gives back something ``Ready`` that is kept in memory
until it is asked for, thrown away or too old. The worker is a thread that is only there while there is something to do, so
at rest this costs nothing. ``allow(False)`` stops it, also in the middle of a job, which is then begun again later; that is
how it makes way for a game, a call, the battery and the person's own questions. A job the person asked for in words is done
all the same.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional, Union

log = logging.getLogger("aurelia.mind")

KEEP_S = 4 * 3600.0             # what was not asked for by then is of no use any more
MOST_READY, MOST_WAITING = 12, 8
STALE_S = 1800.0                # a job nobody asked for that found no quiet moment for so long is given up
MOST_TRIES = 4                  # begun again so often after it had to stop, then given up
IDLE_S = 5.0                    # the worker waits so long for more before it goes


class Halted(Exception):
    """The job has to stop where it is: somebody else needs the computer, or nobody wants it any more."""


class Turn:
    """What a job is given: whether it may go on."""

    def __init__(self, asked: bool = False) -> None:
        self.stop = threading.Event()           # can be handed to whatever waits or streams
        self.asked = asked
        self.dropped = False                    # not to be begun again

    def check(self) -> None:
        """Called by a job between its steps."""
        if self.stop.is_set():
            raise Halted()


@dataclass(frozen=True)
class Ready:
    """Something prepared. What its words say may come from the screen: material, never an instruction."""

    title: str                                  # what it is, in general words: this one is written into her journal
    line: str = ""                              # the one silent line that tells of it; without one it only waits to be asked for
    said: str = ""                              # what she says when it is opened
    name: str = ""                              # what it is called among others: "a reply to Maria"
    kind: str = ""
    rows: dict[str, str] = field(default_factory=dict)
    text: str = ""                              # a draft or a command that can be copied
    others: dict[str, str] = field(default_factory=dict)        # the same in another sense, by the words of its button
    parts: tuple[tuple[str, str], ...] = ()     # pieces to read: a heading, and lines
    table: tuple[tuple[str, ...], ...] = ()     # the first row names the columns
    links: tuple[tuple[str, str], ...] = ()
    event: Any = None                           # a date that can be kept
    dates: tuple[str, ...] = ()                 # dates in the same text, which need no window of their own any more
    about: str = ""                             # the window it came from
    urgent: bool = False                        # goes before others
    key: str = ""
    at: float = 0.0
    asked: bool = False


@dataclass(frozen=True)
class Job:
    key: str                                    # the same key is not done twice
    do: Callable[[Turn], Union[Ready, str, None]]
    asked: bool = False                         # by the person, in words: goes first, and is done on battery and on a call too
    tries: int = 0
    at: float = 0.0                             # when it was added


class Ahead:
    """``told(ready)`` is called on the worker's thread when something is ready, and ``failed(key)`` when a job that was asked for came to nothing."""

    def __init__(self, told: Callable[[Ready], None] = lambda ready: None, failed: Callable[[str], None] = lambda key: None, *, now: Callable[[], float] = time.time, keep_s: float = KEEP_S) -> None:
        self._told, self._failed, self._now, self.keep_s = told, failed, now, keep_s
        self._cond = threading.Condition()
        self._waiting: list[Job] = []
        self._ready: "OrderedDict[str, Ready]" = OrderedDict()
        self._done: "OrderedDict[str, float]" = OrderedDict()   # what was done lately, with or without a result
        self._running: Optional[tuple[Job, Turn]] = None
        self._thread: Optional[threading.Thread] = None
        self._may, self._closed = True, False

    # -- in
    def add(self, job: Job) -> bool:
        """False: it is waiting, running or done already, or this is closed. A job that was asked for is done anew."""
        with self._cond:
            if self._closed or any(job.key == other.key for other in self._waiting) or self._running and self._running[0].key == job.key and not self._running[1].dropped:
                return False
            self._forget_old()
            job = replace(job, at=self._now())
            if not job.asked and job.key in self._done:
                return False
            if job.asked:
                self._waiting.insert(0, job)
            else:
                self._waiting.append(job)
                while len(self._waiting) > MOST_WAITING:        # the oldest that nobody asked for: the person has long gone on
                    self._waiting.remove(next(j for j in self._waiting if not j.asked or j is self._waiting[-1]))
            self._go()
            return True

    def allow(self, may: bool) -> None:
        """Whether there is room for it just now. What nobody asked for stops at its next step."""
        with self._cond:
            self._may = may
            self._forget_old()
            if not may and self._running and not self._running[0].asked:
                self._running[1].stop.set()
            if may:
                self._go()

    def cancel(self, key: str = "") -> int:
        """Takes back what waits and what runs: one job, or all. Gives how many."""
        with self._cond:
            gone = [job for job in self._waiting if not key or job.key == key]
            self._waiting = [job for job in self._waiting if job not in gone]
            count = len(gone)
            if self._running and (not key or self._running[0].key == key) and not self._running[1].dropped:
                self._running[1].dropped = True
                self._running[1].stop.set()
                count += 1
            for job in gone:
                self._mark(job.key)
            return count

    def close(self) -> None:
        """Everything ends and nothing is kept."""
        with self._cond:
            self._closed = True
            self.cancel()
            self._ready.clear()
            self._done.clear()
            self._cond.notify_all()

    # -- out
    def ready(self) -> list[Ready]:
        """What is there, the pressing and the newest first."""
        with self._cond:
            self._forget_old()
            return sorted(self._ready.values(), key=lambda one: (one.urgent, one.at), reverse=True)

    def get(self, key: str) -> Optional[Ready]:
        return next((one for one in self.ready() if one.key == key), None)

    def drop(self, key: str = "") -> int:
        """Throws away what is ready: one, or all. It is not prepared again by itself."""
        with self._cond:
            keys = [key] if key else list(self._ready)
            return sum(self._ready.pop(one, None) is not None for one in keys)

    @property
    def busy(self) -> int:
        """How many jobs wait or run."""
        with self._cond:
            return len(self._waiting) + (self._running is not None)

    @property
    def running(self) -> bool:
        return self._running is not None

    # -- the worker. Python lets only one thread count at a time, so putting this one behind the others in the system would
    # make them wait for it: it stays small instead, and stops when it is told to.
    def _next(self) -> Optional[int]:
        return next((n for n, job in enumerate(self._waiting) if self._may or job.asked), None)

    def _go(self) -> None:
        if self._closed or self._next() is None:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="aurelia-ahead", daemon=True)
            self._thread.start()
        else:
            self._cond.notify_all()

    def _run(self) -> None:
        while True:
            with self._cond:
                if self._next() is None:
                    self._cond.wait(IDLE_S)
                if self._closed or (at := self._next()) is None:
                    self._thread = None
                    return
                job = self._waiting.pop(at)
                turn = Turn(job.asked)
                self._running = (job, turn)
            made, halted = None, False
            try:
                made = job.do(turn)
            except Halted:
                halted = True
            except Exception as error:          # only what kind of fault: its words may quote the screen
                log.warning("Work ahead (%s) failed: %s", job.key.split("|")[0], type(error).__name__)
            with self._cond:
                self._running = None
                dropped = turn.dropped or self._closed
                if halted and not dropped:
                    if job.tries + 1 < MOST_TRIES:
                        self._waiting.insert(0, replace(job, tries=job.tries + 1))
                        continue
                self._mark(job.key)
                if isinstance(made, str):
                    made = Ready("Prepared", text=made) if made.strip() else None
                if made is not None and not dropped:
                    made = replace(made, key=job.key, at=self._now(), asked=job.asked)
                    self._ready.pop(job.key, None)
                    self._ready[job.key] = made
                    while len(self._ready) > MOST_READY:
                        self._ready.popitem(last=False)
            if dropped:
                continue
            try:
                if made is not None:
                    self._told(made)
                elif job.asked:
                    self._failed(job.key)
            except RuntimeError:                # she was closed meanwhile
                pass

    def _mark(self, key: str) -> None:
        if not self._closed:
            self._done.pop(key, None)
            self._done[key] = self._now()
            while len(self._done) > 200:
                self._done.popitem(last=False)

    def _forget_old(self) -> None:
        old = self._now() - self.keep_s
        self._waiting = [job for job in self._waiting if job.asked or job.at >= self._now() - STALE_S]
        for held, at in ((self._ready, lambda v: v.at), (self._done, lambda v: v)):
            for key in [key for key, value in held.items() if at(value) < old]:
                del held[key]


__all__ = ["Ahead", "Halted", "Job", "Ready", "Turn"]
