"""Hides the system's mouse pointer while the reticle stands in for it, and always gives it back.

The pointer itself keeps working: every click, drag and hover reaches the app as before. Only its
picture is gone. Losing it for good would leave a person unable to use the computer, so it comes
back when the reticle is turned off, when Aurelia quits, and when Aurelia crashes or is killed:

- **Windows** changes the picture for the whole session, so a tiny second process waits for this
  one to end, however it ends, and puts the pointers back.
  It does the same when this one no longer answers.
- **An admin prompt, the lock screen**: Windows shows them on a desktop of its own, where no other
  program may draw. The pointer is given back for as long as that is in front.
- **X11** ties the hiding to the connection that asked for it, and shows the pointer again by
  itself when that connection is gone.
"""

from __future__ import annotations

import atexit
import logging
import math
import os
import struct
import subprocess
import sys
import threading
import time

log = logging.getLogger("aurelia.reticle")


SIZE = 64
SILENT_S = 4.0                  # not heard of for this long, she is stuck and the pointer is given back


def reticle_cursor() -> bytes:
    """The reticle as a pointer picture (.cur): a ring in four parts and a dot, cyan with a dark edge."""
    def part(x: int, y: int) -> tuple[float, float]:
        """How much of the drawing, and of its dark edge, is at this point."""
        dx, dy = x - SIZE / 2, y - SIZE / 2
        far = math.hypot(dx, dy)
        turn = math.degrees(math.atan2(dy, dx)) % 90
        ring = abs(far - 22) if 14 < turn < 76 else 99.0
        tick = max(abs(min(abs(dx), abs(dy))), 0.0) if 24 < far < 30 else 99.0
        near = min(ring, tick, max(0.0, far - 1.5))
        return max(0.0, min(1.0, 1.6 - near)), max(0.0, min(1.0, 3.0 - near))
    rows = b""
    for y in reversed(range(SIZE)):                 # a bitmap goes from the bottom up
        for x in range(SIZE):
            line, edge = part(x, y)
            alpha = max(line, edge * 0.7)
            rows += bytes((round(255 * line), round(229 * line), round(30 * line), round(255 * alpha)))     # blue, green, red
    mask = bytes(SIZE * (SIZE // 8))
    head = struct.pack("<IiiHHIIiiII", 40, SIZE, SIZE * 2, 1, 32, 0, len(rows) + len(mask), 0, 0, 0, 0)
    return struct.pack("<HHH", 0, 2, 1) + struct.pack("<BBBBHHII", SIZE, SIZE, 0, 0, SIZE // 2, SIZE // 2, len(head) + len(rows) + len(mask), 22) + head + rows + mask


class NoCursor:
    """For a desktop where the pointer cannot be hidden: the reticle is drawn around it."""

    can_hide = False
    hidden = False

    def hide(self) -> bool:
        return False

    def show(self) -> None:
        pass

    def stand_in(self, on: bool) -> None:
        """The pointer itself looks like the reticle, where the reticle cannot be drawn."""

    def away(self) -> bool:
        """Whether the computer shows a desktop that is not ours, where nothing can be drawn."""
        return False

    def beat(self) -> None:
        """Told now and then, for as long as she answers."""

    def pressed(self) -> bool:
        return False

    def touch(self) -> bool:
        """Whether the last thing used was a finger and not a mouse."""
        return False


class X11Cursor(NoCursor):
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


class WindowsCursor(NoCursor):
    can_hide = True
    #: Every pointer picture Windows lets a program replace.
    IDS = (32512, 32513, 32514, 32515, 32516, 32640, 32641, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650, 32651)
    SPI_SETCURSORS = 0x57
    PROMPTS = ("Credential Dialog Xaml Host", "$$$Secure UAP Background Window")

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
        self._user.OpenInputDesktop.restype, self._user.OpenInputDesktop.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self._user.CloseDesktop.argtypes = [wintypes.HANDLE]
        self._user.GetThreadDesktop.restype, self._user.GetThreadDesktop.argtypes = wintypes.HANDLE, [wintypes.DWORD]
        self._user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        self._ours = self._name(self._user.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId()))
        self._user.GetForegroundWindow.restype = wintypes.HWND
        self._user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._beat_at = 0.0
        atexit.register(self.show)

    def hide(self) -> bool:
        if self.hidden:
            return True
        if self._guard is None or self._guard.poll() is not None:
            # Before the pointer goes, not after: nothing is hidden without something to bring it back.
            self._guard = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), str(os.getpid())], stdin=subprocess.PIPE,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           creationflags=0x08000000 | 0x00000008 | 0x00000200)  # no window, detached, own group
        self._dress(lambda: self._user.CreateCursor(None, 0, 0, 32, 32, b"\xff" * 128, b"\x00" * 128))
        self.hidden = True
        return True

    def _dress(self, picture) -> None:
        for cursor in self.IDS:
            # Windows keeps and destroys each picture it is given, so every id needs its own.
            made = picture()
            if made:
                self._user.SetSystemCursor(made, cursor)

    def stand_in(self, on: bool) -> None:
        if not self.hidden:
            return
        if not on:
            self.hidden = False
            self.hide()
            return
        import tempfile
        path = os.path.join(tempfile.gettempdir(), f"aurelia-{os.getpid()}.cur")
        try:
            with open(path, "wb") as out:
                out.write(reticle_cursor())
            load = self._user.LoadImageW
            load.restype, load.argtypes = self._ctypes.c_void_p, [self._ctypes.c_void_p, self._ctypes.c_wchar_p, *[self._ctypes.c_uint] * 4]
            self._dress(lambda: load(None, path, 2, SIZE, SIZE, 0x10))          # a cursor, as large as it is, from a file
        except OSError as error:
            log.warning("The pointer could not be dressed as the reticle: %s", error)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _name(self, desktop) -> str:
        name = self._ctypes.create_unicode_buffer(256)
        return name.value if desktop and self._user.GetUserObjectInformationW(desktop, 2, name, 512, None) else ""

    def away(self) -> bool:
        desktop = self._user.OpenInputDesktop(0, False, 0x0001)
        if not desktop:
            return True             # the one for admin prompts and the lock screen may not even be opened
        try:
            name = self._name(desktop)
        finally:
            self._user.CloseDesktop(desktop)
        if name and self._ours and name != self._ours:
            return True
        # With the screen not dimmed the prompt is on this desktop. So are those for a password, a PIN or a fingerprint.
        kind = self._ctypes.create_unicode_buffer(64)
        front = self._user.GetForegroundWindow()
        return bool(front and self._user.GetClassNameW(front, kind, 64)) and kind.value in self.PROMPTS

    def beat(self) -> None:
        now = time.monotonic()
        if now - self._beat_at < 0.5 or self._guard is None:
            return
        late, self._beat_at = self._beat_at and now - self._beat_at > SILENT_S - 0.6, now
        try:
            self._guard.stdin.write(b".")
            self._guard.stdin.flush()
        except OSError:
            pass
        if late and self.hidden:            # the other one took her for stuck, and gave the pointer back
            self.hidden = False
            self.hide()

    def show(self) -> None:
        self._user.SystemParametersInfoW(self.SPI_SETCURSORS, 0, None, 0)
        self.hidden = False

    def pressed(self) -> bool:
        return bool(self._user.GetAsyncKeyState(1) & 0x8000)

    def touch(self) -> bool:
        """Windows puts the pointer away while a finger or a pen is used, and says that it did. It says the same where
        no mouse is plugged in, as over a remote connection: so there has to be something to touch, too."""
        if not self._user.GetSystemMetrics(94) & 0x0F:      # SM_DIGITIZER: no touch screen and no pen
            return False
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
    """Waits for the HUD's process to end, however it ends, then restores the pointers. It also watches for an admin
    prompt or the lock screen itself, many times a second: the pointer is back at once then, however busy the HUD is."""
    import ctypes
    from ctypes import wintypes
    kernel, user = ctypes.windll.kernel32, ctypes.windll.user32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    user.OpenInputDesktop.restype, user.OpenInputDesktop.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    user.GetThreadDesktop.restype, user.GetThreadDesktop.argtypes = wintypes.HANDLE, [wintypes.DWORD]
    user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]

    def name(desktop) -> str:
        said = ctypes.create_unicode_buffer(256)
        return said.value if desktop and user.GetUserObjectInformationW(desktop, 2, said, 512, None) else ""

    ours = name(user.GetThreadDesktop(kernel.GetCurrentThreadId()))

    def elsewhere() -> bool:
        desktop = user.OpenInputDesktop(0, False, 0x0001)
        if not desktop:
            return True
        try:
            shown = name(desktop)
        finally:
            user.CloseDesktop(desktop)
        return bool(shown and ours and shown != ours)

    handle = kernel.OpenProcess(0x00100000, False, pid)
    heard, stuck, was_away = [time.monotonic()], False, False

    def listen() -> None:
        while sys.stdin and sys.stdin.buffer.raw.read(64):
            heard[0] = time.monotonic()
    threading.Thread(target=listen, daemon=True).start()
    while handle and kernel.WaitForSingleObject(handle, 40) == 0x102:       # still running
        silent, away = time.monotonic() - heard[0] > SILENT_S, elsewhere()
        if silent and not stuck or away and not was_away:
            ctypes.windll.user32.SystemParametersInfoW(WindowsCursor.SPI_SETCURSORS, 0, None, 0)
        stuck, was_away = silent, away
    ctypes.windll.user32.SystemParametersInfoW(WindowsCursor.SPI_SETCURSORS, 0, None, 0)
    os._exit(0)


if __name__ == "__main__" and sys.platform == "win32":
    _guard(int(sys.argv[1]))
