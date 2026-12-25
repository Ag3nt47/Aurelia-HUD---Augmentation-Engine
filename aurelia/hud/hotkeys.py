"""Keys that reach Aurelia whatever app is in front."""

from __future__ import annotations

import logging
import os
import sys
import threading

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

log = logging.getLogger("aurelia.hud")

#: What each does, its keys, and the key's name under X11 and number under Windows.
KEYS = {
    "talk": ("Ctrl+Alt+Space", "space", 0x20, False),
    "pin": ("Ctrl+Alt+L", "l", 0x4C, False),
    "widen": ("Ctrl+Alt+Up", "Up", 0x26, False),
    "narrow": ("Ctrl+Alt+Down", "Down", 0x28, False),
    "board": ("Ctrl+Alt+B", "b", 0x42, False),
    "reticle": ("Ctrl+Alt+R", "r", 0x52, False),
    "stop": ("Ctrl+Alt+Shift+F12", "F12", 0x7B, True),
}


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, fire) -> None:
        super().__init__()
        self._fire = fire

    def nativeEventFilter(self, kind, message):
        if bytes(kind) == b"windows_generic_MSG":
            from ctypes import wintypes
            found = wintypes.MSG.from_address(int(message))
            if found.message == 0x0312:  # WM_HOTKEY
                self._fire(int(found.wParam))
        return False, 0


class Hotkeys(QObject):
    pressed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.missing: list[str] = []        # keys another app has already taken
        self._names = list(KEYS)
        self._stop = threading.Event()
        self._thread = None
        self._filter = None

    def start(self) -> None:
        try:
            if sys.platform == "win32":
                self._windows()
            elif sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
                self._x11()
            else:
                self.missing = [KEYS[name][0] for name in self._names]
        except Exception as error:
            log.warning("The keys could not be set up: %s", error)
            self.missing = [KEYS[name][0] for name in self._names]

    def _windows(self) -> None:
        import ctypes
        self._filter = _Filter(lambda number: 0 <= number - 0x4100 < len(self._names) and self.pressed.emit(self._names[number - 0x4100]))
        QCoreApplication.instance().installNativeEventFilter(self._filter)
        for index, name in enumerate(self._names):
            words, _, code, shift = KEYS[name]
            if not ctypes.windll.user32.RegisterHotKey(None, 0x4100 + index, 0x0001 | 0x0002 | (0x0004 if shift else 0) | 0x4000, code):
                self.missing.append(words)

    def _x11(self) -> None:
        from Xlib import X, XK, display, error
        screen = display.Display()
        root = screen.screen().root
        codes = {}
        for name in self._names:
            words, key, _, shift = KEYS[name]
            code = screen.keysym_to_keycode(XK.string_to_keysym(key))
            mask = X.ControlMask | X.Mod1Mask | (X.ShiftMask if shift else 0)
            caught = error.CatchError(error.BadAccess)
            for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):  # with Caps Lock or Num Lock on as well
                root.grab_key(code, mask | extra, True, X.GrabModeAsync, X.GrabModeAsync, onerror=caught)
            screen.sync()
            if caught.get_error():
                self.missing.append(words)
            else:
                codes[(code, mask)] = name

        def listen() -> None:
            import select
            while not self._stop.is_set():
                if screen.pending_events() or select.select([screen.fileno()], [], [], 0.3)[0]:
                    while screen.pending_events():
                        event = screen.next_event()
                        if event.type == X.KeyPress:
                            name = codes.get((event.detail, event.state & (X.ControlMask | X.Mod1Mask | X.ShiftMask)))
                            if name:
                                self.pressed.emit(name)
            screen.close()

        self._thread = threading.Thread(target=listen, name="aurelia-keys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._filter is not None:
            import ctypes
            for index in range(len(self._names)):
                ctypes.windll.user32.UnregisterHotKey(None, 0x4100 + index)
            QCoreApplication.instance().removeNativeEventFilter(self._filter)
            self._filter = None
        if self._thread is not None:
            self._thread.join(timeout=1)
