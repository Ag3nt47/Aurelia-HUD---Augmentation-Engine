"""Keys that reach Aurelia whatever app is in front."""

from __future__ import annotations

import logging
import os
import sys
import threading

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

log = logging.getLogger("aurelia.hud")

#: What each does: the keys wanted, and those taken instead when another app has them (graphics
#: drivers like to keep Ctrl+Alt+arrows). Each with its name under X11, its number under Windows,
#: and whether Shift goes with it.
KEYS = {
    "talk": (("Ctrl+Alt+Space", "space", 0x20, False), ("Ctrl+Alt+Enter", "Return", 0x0D, False)),
    "pin": (("Ctrl+Alt+L", "l", 0x4C, False), ("Ctrl+Alt+K", "k", 0x4B, False)),
    "widen": (("Ctrl+Alt+Up", "Up", 0x26, False), ("Ctrl+Alt+PgUp", "Prior", 0x21, False)),
    "narrow": (("Ctrl+Alt+Down", "Down", 0x28, False), ("Ctrl+Alt+PgDn", "Next", 0x22, False)),
    "board": (("Ctrl+Alt+B", "b", 0x42, False), ("Ctrl+Alt+J", "j", 0x4A, False)),
    "reticle": (("Ctrl+Alt+R", "r", 0x52, False), ("Ctrl+Alt+Y", "y", 0x59, False)),
    "visor": (("Ctrl+Alt+V", "v", 0x56, False), ("Ctrl+Alt+G", "g", 0x47, False)),
    "scan": (("Ctrl+Alt+S", "s", 0x53, False), ("Ctrl+Alt+E", "e", 0x45, False)),
    "wrong": (("Ctrl+Alt+W", "w", 0x57, False), ("Ctrl+Alt+X", "x", 0x58, False)),
    "ignore": (("Ctrl+Alt+I", "i", 0x49, False), ("Ctrl+Alt+Shift+I", "I", 0x49, True)),
    "menu": (("Ctrl+Alt+M", "m", 0x4D, False), ("Ctrl+Alt+Shift+M", "M", 0x4D, True)),
    "stop": (("Ctrl+Alt+Shift+F12", "F12", 0x7B, True), ("Ctrl+Alt+Shift+F11", "F11", 0x7A, True)),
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
        #: The keys that work for each, or "" where other apps have both.
        self.words = {name: wanted[0][0] for name, wanted in KEYS.items()}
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
                self.words = dict.fromkeys(KEYS, "")
        except Exception as error:
            log.warning("The keys could not be set up: %s", error)
            self.words = dict.fromkeys(KEYS, "")

    @property
    def missing(self) -> list[str]:
        return [name for name, words in self.words.items() if not words]

    def _windows(self) -> None:
        import ctypes
        self._filter = _Filter(lambda number: 0 <= number - 0x4100 < len(self._names) and self.pressed.emit(self._names[number - 0x4100]))
        QCoreApplication.instance().installNativeEventFilter(self._filter)
        for index, name in enumerate(self._names):
            self.words[name] = next((words for words, _, code, shift in KEYS[name]
                                     if ctypes.windll.user32.RegisterHotKey(None, 0x4100 + index, 0x0001 | 0x0002 | (0x0004 if shift else 0) | 0x4000, code)), "")

    def _x11(self) -> None:
        from Xlib import X, XK, display, error
        screen = display.Display()
        root = screen.screen().root
        codes = {}
        locks = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)  # with Caps Lock or Num Lock on as well

        def take(name: str, key: str, shift: bool) -> bool:
            code = screen.keysym_to_keycode(XK.string_to_keysym(key))
            mask = X.ControlMask | X.Mod1Mask | (X.ShiftMask if shift else 0)
            caught = error.CatchError(error.BadAccess)
            for extra in locks:
                root.grab_key(code, mask | extra, True, X.GrabModeAsync, X.GrabModeAsync, onerror=caught)
            screen.sync()
            if caught.get_error():
                for extra in locks:
                    root.ungrab_key(code, mask | extra)
                return False
            codes[(code, mask)] = name
            return True

        for name in self._names:
            self.words[name] = next((words for words, key, _, shift in KEYS[name] if take(name, key, shift)), "")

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
