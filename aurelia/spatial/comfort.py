"""What the person asked of their whole system, and Aurelia keeps to."""

from __future__ import annotations

import sys
from typing import Callable


_held: list = []  # PySide drops the accessibility hints along with the style hints they were asked of


def _hints():
    from PySide6.QtGui import QGuiApplication
    hints = QGuiApplication.styleHints() if QGuiApplication.instance() else None
    found = hints.accessibility() if hasattr(hints, "accessibility") else None
    _held[:] = [hints, found]
    return found if hasattr(found, "motionPreference") else None  # older releases of Qt do not know


def less_motion() -> bool:
    """Whether the person asked their system for less motion."""
    hints = _hints()
    if hints is not None:
        from PySide6.QtCore import Qt
        if hints.motionPreference() == Qt.MotionPreference.ReducedMotion:
            return True
    if sys.platform == "win32":
        import ctypes
        shown = ctypes.c_int(1)  # "Show animations in Windows"
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(shown), 0):  # SPI_GETCLIENTAREAANIMATION
            return not shown.value
    return False


def no_full_screen_app(widget) -> None:
    """Tells Windows that this window, though it covers the screen, is not a full-screen app. Else the
    taskbar gives way to it and notifications are held back."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        mark = ctypes.WinDLL("user32").SetPropW
        mark.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE]
        mark(int(widget.winId()), "NonRudeHWND", 1)


def over_everything(widgets) -> None:
    """Puts these above whatever came to the front since, without taking the keyboard from it."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    place = ctypes.WinDLL("user32").SetWindowPos
    place.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    for widget in widgets:
        place(int(widget.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200 | 0x4000)     # topmost; no size, move, focus or owner; not waited for


def on_motion_change(call: Callable[[], None]) -> None:
    """Calls when the person changes their mind while Aurelia runs, where Qt can tell."""
    hints = _hints()
    if hints is not None:
        hints.motionPreferenceChanged.connect(lambda *_: call())
