"""Heavy thinking gives way to everything that has to move.

A network that names what is in a picture keeps every core busy for a second or two. Drawing the pointer, the video
that plays and the game in front must not wait for that. So its threads run one step behind other programs' and
Aurelia's own drawing, for as long as they count, and no longer: a thread that also holds Python's lock is never slowed.
"""

from __future__ import annotations

import contextlib
import logging
import os
import sys
import threading
from typing import Any, Callable, Iterator, TypeVar

log = logging.getLogger("aurelia.quiet")
_T = TypeVar("_T")
_making = threading.Lock()
LOWEST, SOON, NORMAL, HIGHEST = -2, -1, 0, 2          # ``SOON``: what is waited for in the same moment, such as where the ball is now


def _kernel() -> Any:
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


@contextlib.contextmanager
def counting(level: int = LOWEST) -> Iterator[None]:
    """Around the counting itself, which leaves Python's lock alone."""
    mine(level)
    try:
        yield
    finally:
        mine(NORMAL)
