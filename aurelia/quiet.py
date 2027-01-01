"""Heavy thinking gives way to everything that has to move.

A network that names what is in a picture keeps every core busy for a second or two. Drawing the pointer, the video
that plays and the game in front must not wait for that. So its threads run one step behind other programs' and
Aurelia's own drawing, for as long as they count, and no longer: a thread that also holds Python's lock is never slowed.
"""

from __future__ import annotations

import contextlib
import functools
import logging
import os
import queue
import sys
import threading
import time
from typing import Any, Callable, Iterator, Optional, TypeVar

log = logging.getLogger("aurelia.quiet")
_T = TypeVar("_T")
_making, _making_starter = threading.Lock(), threading.Lock()
LOWEST, SOON, NORMAL, HIGHEST = -2, -1, 0, 2          # ``SOON``: what is waited for in the same moment, such as where the ball is now


@functools.lru_cache(maxsize=1)
def _kernel() -> Any:
    """Asked for once. Asking takes the lock that Windows also takes for every new thread, and a thread that stands behind all others
    can be stopped with it in its hand: then nothing new began for up to nine seconds, and the HUD that waited for it stood still."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentThread.restype = kernel.OpenThread.restype = kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
    kernel.GetThreadPriority.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Thread32First.argtypes = kernel.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    return kernel


def threads() -> set[int]:
    """The numbers of this process's threads."""
    if sys.platform.startswith("linux"):
        return {int(name) for name in os.listdir("/proc/self/task")}
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread", wintypes.DWORD), ("process", wintypes.DWORD),
                    ("base", wintypes.LONG), ("delta", wintypes.LONG), ("flags", wintypes.DWORD)]
    kernel, entry, found = _kernel(), Entry(), set()
    entry.size = ctypes.sizeof(Entry)
    shot = kernel.CreateToolhelp32Snapshot(0x4, 0)       # every thread there is
    try:
        more = kernel.Thread32First(shot, ctypes.byref(entry))
        while more:
            if entry.process == os.getpid():
                found.add(int(entry.thread))
            more = kernel.Thread32Next(shot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(shot)
    return found


_to_start: "queue.SimpleQueue[threading.Thread]" = queue.SimpleQueue()
_starter: Optional[threading.Thread] = None


def start(thread: threading.Thread) -> threading.Thread:
    """Starts it without waiting until it runs. Python's own start does wait, and where the processor is busy that is seconds in which
    the HUD would stand still: so another thread does the waiting."""
    global _starter
    if _starter is None or not _starter.is_alive():
        with _making_starter:
            if _starter is None or not _starter.is_alive():
                _starter = threading.Thread(target=_start_them, name="aurelia-starter", daemon=True)
                _starter.start()
    _to_start.put(thread)
    return thread


def _start_them() -> None:
    while True:
        thread = _to_start.get()
        try:
            thread.start()
        except RuntimeError as error:           # the program is ending, or there is no room for one more
            log.warning("%s could not begin: %s", thread.name, error)


def under_way(thread: Optional[threading.Thread]) -> bool:
    """Whether it runs, or is about to."""
    return thread is not None and (thread.ident is None or thread.is_alive())


def mine(level: int) -> None:
    """The thread that calls this. Only Windows lets one go back up again."""
    if sys.platform == "win32":
        kernel = _kernel()
        kernel.SetThreadPriority(kernel.GetCurrentThread(), level)


def give_back() -> None:
    """Hands memory that was let go back to the system. Linux keeps it for the next time otherwise: 120 MB of what
    reading a picture model needed for a moment, and all 400 MB of the model after it was dropped (measured)."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def workers(make: Callable[[], _T], level: int = LOWEST) -> _T:
    """Makes a network, and puts the threads it brought along behind the rest for good."""
    with _making:
        try:
            before = threads()
        except OSError:
            return make()
        made = make()
        try:
            new = threads() - before - {threading.get_native_id()} - {t.native_id for t in threading.enumerate()}
            if sys.platform == "win32":
                kernel = _kernel()
                for number in new:
                    handle = kernel.OpenThread(0x0020, False, number)
                    if handle:
                        kernel.SetThreadPriority(handle, level)
                        kernel.CloseHandle(handle)
            else:
                own = os.getpriority(os.PRIO_PROCESS, 0)       # she may stand behind a game: her counting never runs ahead of her
                for number in new:
                    os.setpriority(os.PRIO_PROCESS, number, max(own, 5 if level == LOWEST else 2))
        except OSError as error:
            log.info("The threads of a network could not be put back: %s", error)
        return made


def _times() -> Optional[tuple[float, float]]:
    """How long all cores together have been idle, and how long there was in all."""
    if sys.platform == "win32":
        import ctypes
        idle, kernel, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
        if not ctypes.WinDLL("kernel32").GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        return float(idle.value), float(kernel.value + user.value)         # Windows counts the idle time as the kernel's
    try:
        with open("/proc/stat", encoding="ascii") as file:
            spent = [float(v) for v in file.readline().split()[1:9]]
        return spent[3] + spent[4], sum(spent)
    except (OSError, ValueError, IndexError):
        return None


def busy(over_s: float = 0.4) -> float:
    """How much of the processor is in use by everything together, 0 to 1, over so long. 0 where it cannot be told."""
    before = _times()
    time.sleep(over_s)
    after = _times()
    if before is None or after is None or after[1] <= before[1]:
        return 0.0
    return min(1.0, max(0.0, 1 - (after[0] - before[0]) / (after[1] - before[1])))


class Turns:
    """While a video plays, the networks take turns: one that is waited for and one that is not, at the same time, and no more
    on a computer with few cores. Five of them at once left a video 5 pictures a second of its 57 (measured on four cores)."""

    def __init__(self, cores: int = 0) -> None:
        self.each = 2 if (cores or os.cpu_count() or 4) >= 10 else 1
        self.on = False
        self.halted: Callable[[], bool] = lambda: False         # whether the video is paused just now: then there is room for one more behind
        self._busy = {True: 0, False: 0}
        self._short = 0                 # how many wait with something that takes a hundredth of a second
        self._ahead = 0                 # how many wait that go before the rest of those that are not waited for
        self._pressing = 0              # how many wait whose answer is about what is on the screen now
        self._free = threading.Condition()
        self._mine = threading.local()

    def beside_video(self, on: bool) -> None:
        with self._free:
            self.on = on
            self._free.notify_all()

    @contextlib.contextmanager
    def patient(self) -> Iterator[None]:
        """What this thread asks meanwhile lets everyone else go first: old pictures are gone through between what is asked about now."""
        self._mine.patient = True
        try:
            yield
        finally:
            self._mine.patient = False

    @contextlib.contextmanager
    def first(self) -> Iterator[None]:
        """What this thread asks meanwhile is short and comes before all else: one line of lettering used to wait behind looks at whole
        pictures, and of some twenty boxes in a street hardly one was read in three minutes."""
        self._mine.first = True
        try:
            yield
        finally:
            self._mine.first = False

    @contextlib.contextmanager
    def ahead(self) -> Iterator[None]:
        """All of it is one turn, and the next one: where lettering stands has to be known before the sign is gone. Naming things and going
        through kept pictures used to come in between, and a tram's number stood in plain view for ten seconds without a box."""
        self._mine.ahead = True
        try:
            with self.turn(False):
                yield
        finally:
            self._mine.ahead = False

    @contextlib.contextmanager
    def turn(self, soon: bool) -> Iterator[None]:
        if getattr(self._mine, "has", False):           # one within another: it is this thread's turn already
            yield
            return
        patient, short = getattr(self._mine, "patient", False), soon and getattr(self._mine, "first", False)
        ahead = not soon and getattr(self._mine, "ahead", False)
        with self._free:
            self._ahead += ahead
            self._pressing += not patient
            self._short += short
            try:
                self._free.wait_for(lambda: not self.on or self._busy[soon] < self.each + (not soon and self.halted()) and not (patient and self._pressing)
                                    and not (soon and not short and self._short) and not (not soon and not ahead and self._ahead), timeout=20.0)
            finally:
                self._ahead -= ahead
                self._pressing -= not patient
                self._short -= short
            self._busy[soon] += 1
        self._mine.has = True
        try:
            yield
        finally:
            self._mine.has = False
            with self._free:
                self._busy[soon] -= 1
                self._free.notify_all()


turns = Turns()


@contextlib.contextmanager
def counting(level: int = LOWEST) -> Iterator[None]:
    """Around the counting itself. The thread that asks for it stays level with the rest: put behind, it could be stopped with Python's
    turn in its hand, and the HUD stood still until it went on. What has to stand behind runs apart (see ``mind.apart``)."""
    with turns.turn(level > LOWEST):
        yield
