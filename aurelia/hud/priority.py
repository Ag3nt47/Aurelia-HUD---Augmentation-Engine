"""Aurelia before other programs, while she is in use.

She draws the pointer, so a busy computer must not make her wait. On Windows she runs above normal
priority with the drawing first of all, and what only counts one step back (see ``quiet``), all free of the power saving Windows puts background programs
under. Linux lets a program step forward only where it has been given that right. While a full-screen
game is in front it is the other way round: she steps back behind it. While she follows a video she stands level with other
programs: one step back from above normal is still level with the program that plays it, and took its time away. Her
drawing stays ahead.
"""

from __future__ import annotations

import logging
import os
import sys

from .. import quiet

log = logging.getLogger("aurelia.hud")
#: Linux and macOS: niceness, where less is more.
_NICE = {"video": 0, "ahead": -8, "helper": -4, "normal": 0, "behind": 10, "apart": 5}
_CLASS = {"video": 0x20, "ahead": 0x8000, "helper": 0x8000, "normal": 0x20, "behind": 0x4000, "apart": 0x4000}  # above normal twice, normal, below normal


def take(level: str, pid: int = 0) -> bool:
    """Puts a process at this level. False where the computer does not allow it."""
    pid = pid or os.getpid()
    try:
        return _windows(level, pid) if sys.platform == "win32" else _unix(level, pid)
    except Exception as error:
        log.info("The priority could not be set: %s", error)
        return False


def _unix(level: str, pid: int) -> bool:
    try:
        # On Linux a niceness belongs to a thread, and the threads there already have their own.
        tasks = [int(name) for name in os.listdir(f"/proc/{pid}/task")] if sys.platform.startswith("linux") else [pid]
    except OSError:
        tasks = [pid]
    good = True
    for task in tasks:
        try:
            os.setpriority(os.PRIO_PROCESS, task, _NICE[level])
        except PermissionError:
            good = False
        except ProcessLookupError:
            continue
    return good


def _windows(level: str, pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    class Throttling(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x0200, False, pid)  # PROCESS_SET_INFORMATION
    if not handle:
        return False
    try:
        good = bool(kernel.SetPriorityClass(handle, _CLASS[level]))
        # Said to control the saving (1: execution speed, 4: timer) and then not to want it. Behind a
        # game Windows decides again.
        wanted = Throttling(1, 0 if level == "behind" else 0x5, 0)
        kernel.SetProcessInformation(handle, 4, ctypes.byref(wanted), ctypes.sizeof(wanted))
        return good
    finally:
        kernel.CloseHandle(handle)


def comes_back() -> bool:
    """Whether a step behind can be taken back. Linux and macOS let an ordinary user only ever go down."""
    if sys.platform == "win32":
        return True
    if not sys.platform.startswith("linux"):
        return os.geteuid() == 0
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as told:
            if any(line.startswith("CapEff:") and int(line.split()[1], 16) >> 23 & 1 for line in told):      # the right to set any priority
                return True
        import resource
        limit = resource.getrlimit(resource.RLIMIT_NICE)[0]
        return limit == resource.RLIM_INFINITY or limit >= 20 - _NICE["normal"]
    except (ImportError, AttributeError, OSError, ValueError):
        return False


class Priority:
    """The HUD and its helper together. ``helper`` gives the helper's process number, or 0."""

    def __init__(self, helper, on: bool = True) -> None:
        self._helper, self.on, self.aside = helper, on, False
        self.level = ""
        self.video = False                  # whether she follows one that plays
        self.allowed = True

    def beside_video(self, video: bool) -> None:
        self.video = video
        self.set(self.on, self.aside)

    def set(self, on: bool, aside: bool) -> None:
        self.on = on
        self.aside = aside
        level = ("behind" if comes_back() else "normal") if aside else "normal" if not on else "video" if self.video and comes_back() else "ahead"
        helper = self._helper()
        if (level, helper) == self.level:
            return
        self.level = (level, helper)
        self.allowed = take(level)
        quiet.mine(quiet.HIGHEST if level in ("ahead", "video") else quiet.NORMAL)     # this is the thread that draws
        if helper:
            take("helper" if level == "ahead" else level, helper)
