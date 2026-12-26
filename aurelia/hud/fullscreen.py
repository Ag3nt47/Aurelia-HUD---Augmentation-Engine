"""Whether a game or another full-screen app is in front, so that Aurelia can get out of its way."""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger("aurelia.hud")


class Unknown:
    def front(self) -> int:
        """Whatever window is in front, or 0."""
        return 0

    def window(self) -> int:
        """The full-screen window in front, or 0."""
        return 0


class WindowsFullScreen:
    """The window in front, when it fills its screen and has no title bar.

    Windows has a word of its own for this, SHQueryUserNotificationState, but it does not say which
    window it means. That can be one of Aurelia's, and she would come and go once a second.
    """

    #: The desktop, the taskbar, the Start menu and the switcher fill the screen too, and are no app.
    SYSTEM = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
              "MultitaskingViewFrame", "ForegroundStaging", "TaskSwitcherWnd"}
    CAPTION = 0x00C00000

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        self._ctypes, self._types, self._info = ctypes, wintypes, MonitorInfo
        user = self._user = ctypes.WinDLL("user32")     # its own copy: the types set here are nobody else's
        user.GetForegroundWindow.restype = wintypes.HWND
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user.MonitorFromWindow.argtypes, user.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HANDLE
        user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        self._last = 0

    def front(self) -> int:
        return int(self._user.GetForegroundWindow() or 0)

    def window(self) -> int:
        front = self._user.GetForegroundWindow()
        if front:                       # none for a moment, while one gives way to the next: as it was
            self._last = int(front) if self._fills(front) else 0
        return self._last

    def _fills(self, window) -> bool:
        user, by = self._user, self._ctypes.byref
        pid, name = self._types.DWORD(), self._ctypes.create_unicode_buffer(64)
        user.GetWindowThreadProcessId(window, by(pid))
        user.GetClassNameW(window, name, 64)
        if pid.value == os.getpid() or name.value in self.SYSTEM:
            return False
        if user.GetWindowLongW(window, -16) & self.CAPTION == self.CAPTION:
            return False                # only maximised, though the taskbar may be hidden
        rect, info = self._types.RECT(), self._info()
        info.cbSize = self._ctypes.sizeof(info)
        if not user.GetWindowRect(window, by(rect)) or not user.GetMonitorInfoW(user.MonitorFromWindow(window, 2), by(info)):
            return False
        screen = info.rcMonitor
        return rect.left <= screen.left and rect.top <= screen.top and rect.right >= screen.right and rect.bottom >= screen.bottom


class X11FullScreen(Unknown):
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
