"""Hides the system's mouse pointer while the reticle stands in for it, and always gives it back.

The pointer itself keeps working: every click, drag and hover reaches the app as before. Only its
picture is gone. Losing it for good would leave a person unable to use the computer, so it comes
back when the reticle is turned off, when Aurelia quits, and when Aurelia crashes or is killed:

- **Windows** changes the picture for the whole session, so a tiny second process waits for this
  one to end, however it ends, and puts the pointers back.
- **X11** ties the hiding to the connection that asked for it, and shows the pointer again by
  itself when that connection is gone.
"""

from __future__ import annotations

import atexit
import logging
import os
import subprocess
import sys

log = logging.getLogger("aurelia.reticle")


class NoCursor:
    """For a desktop where the pointer cannot be hidden: the reticle is drawn around it."""

    can_hide = False
    hidden = False

    def hide(self) -> bool:
        return False

    def show(self) -> None:
        pass

    def pressed(self) -> bool:
        return False

    def touch(self) -> bool:
        """Whether the last thing used was a finger and not a mouse."""
        return False


class X11Cursor:
    can_hide = True

    def __init__(self) -> None:
        from Xlib import display
        self._display = display.Display()
        if not self._display.has_extension("XFIXES"):
            raise RuntimeError("the display has no XFIXES")
        self._display.xfixes_query_version()
        self._root = self._display.screen().root
        self.hidden = False
        atexit.register(self.show)

    def hide(self) -> bool:
        if not self.hidden:
            self._root.xfixes_hide_cursor()
            self._display.sync()
            self.hidden = True
        return True

    def show(self) -> None:
        if self.hidden:
            self.hidden = False
            self._root.xfixes_show_cursor()
            self._display.sync()

    def pressed(self) -> bool:
        return bool(self._root.query_pointer().mask & 0x100)

    def touch(self) -> bool:
        return False  # X11 turns a finger into a mouse and does not say so: --touch on


class WindowsCursor:
    can_hide = True
    #: Every pointer picture Windows lets a program replace.
    IDS = (32512, 32513, 32514, 32515, 32516, 32640, 32641, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650, 32651)
    SPI_SETCURSORS = 0x57

    def __init__(self) -> None:
        import ctypes
        self._ctypes, self._user = ctypes, ctypes.windll.user32
        self._user.CreateCursor.restype = ctypes.c_void_p
        self._user.CreateCursor.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p]
        self._user.SetSystemCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.hidden = False
        self._guard = None
        from ctypes import wintypes

        class CursorInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", ctypes.c_void_p), ("ptScreenPos", wintypes.POINT)]

        self._info = CursorInfo()
        atexit.register(self.show)

    def hide(self) -> bool:
        if self.hidden:
            return True
        if self._guard is None or self._guard.poll() is not None:
            # Before the pointer goes, not after: nothing is hidden without something to bring it back.
            self._guard = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), str(os.getpid())], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           creationflags=0x08000000 | 0x00000008 | 0x00000200)  # no window, detached, own group
        for cursor in self.IDS:
            # Windows keeps and destroys each picture it is given, so every id needs its own.
            blank = self._user.CreateCursor(None, 0, 0, 32, 32, b"\xff" * 128, b"\x00" * 128)
            if blank:
                self._user.SetSystemCursor(blank, cursor)
        self.hidden = True
        return True

    def show(self) -> None:
        self._user.SystemParametersInfoW(self.SPI_SETCURSORS, 0, None, 0)
        self.hidden = False

    def pressed(self) -> bool:
        return bool(self._user.GetAsyncKeyState(1) & 0x8000)

    def touch(self) -> bool:
        """Windows puts the pointer away while a finger or a pen is used, and says that it did."""
        info = self._info
        info.cbSize = self._ctypes.sizeof(info)
        return bool(self._user.GetCursorInfo(self._ctypes.byref(info))) and bool(info.flags & 0x2)  # CURSOR_SUPPRESSED


def open_cursor():
    try:
        if sys.platform == "win32":
            return WindowsCursor()
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            return X11Cursor()
    except Exception as error:
        log.warning("The mouse pointer cannot be hidden here (%s); the reticle is drawn around it.", error)
    return NoCursor()


def _guard(pid: int) -> None:
    """Waits for the HUD's process to end, however it ends, then restores the pointers."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if handle:
        kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
    ctypes.windll.user32.SystemParametersInfoW(WindowsCursor.SPI_SETCURSORS, 0, None, 0)


if __name__ == "__main__" and sys.platform == "win32":
    _guard(int(sys.argv[1]))
