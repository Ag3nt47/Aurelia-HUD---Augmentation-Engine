"""Whether a game or another full-screen app is in front, so that Aurelia can get out of its way."""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger("aurelia.hud")


class Unknown:
    def window(self) -> int:
        """The full-screen window in front, or 0."""
        return 0


class WindowsFullScreen:
    #: What Windows calls "busy" (a full-screen app) and "running a full-screen Direct3D app".
    STATES = (2, 3)

    def __init__(self) -> None:
        import ctypes
        self._ctypes, self._user, self._shell = ctypes, ctypes.windll.user32, ctypes.windll.shell32
        self._user.GetForegroundWindow.restype = ctypes.c_void_p

    def window(self) -> int:
        state = self._ctypes.c_int(0)
        if self._shell.SHQueryUserNotificationState(self._ctypes.byref(state)) != 0 or state.value not in self.STATES:
            return 0
        return int(self._user.GetForegroundWindow() or 1)


class X11FullScreen:
    def __init__(self) -> None:
        from Xlib import X, display
        self._any, self._display = X.AnyPropertyType, display.Display()
        self._root = self._display.screen().root
        self._active, self._state, self._full = (self._display.intern_atom(name) for name in ("_NET_ACTIVE_WINDOW", "_NET_WM_STATE", "_NET_WM_STATE_FULLSCREEN"))

    def window(self) -> int:
        try:
            active = self._root.get_full_property(self._active, self._any)
            handle = int(active.value[0]) if active and len(active.value) else 0
            state = self._display.create_resource_object("window", handle).get_full_property(self._state, self._any) if handle else None
            return handle if state and self._full in state.value else 0
        except Exception:  # it closed while being asked
            return 0


def open_fullscreen():
    try:
        if sys.platform == "win32":
            return WindowsFullScreen()
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            return X11FullScreen()
    except Exception as error:
        log.info("Full-screen apps cannot be noticed: %s", error)
    return Unknown()
