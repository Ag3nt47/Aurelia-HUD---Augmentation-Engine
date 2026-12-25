"""When the person last used the mouse or the keyboard. Which key it was is never known here."""

from __future__ import annotations

import os
import sys


class Unknown:
    def idle(self) -> float:
        """Seconds since anything was pressed or moved. Endless where the desktop does not say."""
        return float("inf")


class WindowsPerson:
    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        self._byref, self._user, self._kernel = ctypes.byref, ctypes.windll.user32, ctypes.windll.kernel32
        self._last = LastInput(ctypes.sizeof(LastInput), 0)

    def idle(self) -> float:
        if not self._user.GetLastInputInfo(self._byref(self._last)):
            return float("inf")
        return ((self._kernel.GetTickCount() - self._last.dwTime) & 0xFFFFFFFF) / 1000  # the count starts again every 49 days


class X11Person:
    def __init__(self) -> None:
        from Xlib import display
        from Xlib.ext import screensaver  # noqa: F401  (adds the call used below)
        self._display = display.Display()
        if not self._display.has_extension("MIT-SCREEN-SAVER"):
            raise RuntimeError("the display does not tell when it was last used")
        self._root = self._display.screen().root

    def idle(self) -> float:
        return self._root.screensaver_query_info().idle / 1000


def open_person():
    try:
        if sys.platform == "win32":
            return WindowsPerson()
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            return X11Person()
    except Exception:
        pass
    return Unknown()
