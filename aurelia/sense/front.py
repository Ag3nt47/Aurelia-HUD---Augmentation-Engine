"""Which window the person has in front: its app, its title and whether it is private. A few questions to the desktop
itself, none to the app, so it takes well under a millisecond and an app that hangs cannot hold it up.

The reticle knows what is under the pointer; this knows what the keyboard is in, wherever the pointer rests."""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from typing import Optional

from .privacy import Privacy, redact

log = logging.getLogger("aurelia.sense")


@dataclass(frozen=True)
class Front:
    app: str = ""
    title: str = ""             # empty for a private one
    handle: int = 0
    private: bool = False


class Unknown:
    def now(self) -> Optional[Front]:
        """None: nothing is in front, or a window of her own is, or the desktop does not say."""
        return None


def _made(privacy: Privacy, app: str, title: str, handle: int) -> Front:
    if privacy.private(app, title):
        return Front("", "", handle, True)      # that there is a private window is all that is known of it
    return Front(app[:60], redact(title)[:200], handle)


class WindowsFront:
    def __init__(self, privacy: Privacy, own: set[int]) -> None:
        from .elements import UiaElements, _Desktop
        self._screen, self._privacy, self._own = _Desktop(), privacy, own
        self._names: dict[int, str] = {}
        self._name = UiaElements._app           # the name of a process, asked the way her senses ask it
        self._shell = UiaElements.SHELL

    def _app(self, pid: int) -> str:
        if len(self._names) > 200:              # numbers of processes are used again, and nobody needs them all
            self._names.clear()
        return self._name(self, pid)

    def now(self) -> Optional[Front]:
        handle = int(self._screen.user.GetForegroundWindow() or 0)
        handle = self._screen.top(handle) if handle else 0
        pid = self._screen.pid(handle) if handle else 0
        if not handle or pid in self._own:
            return None
        kind = self._screen.kind(handle)
        if kind in self._shell:
            return Front(self._shell[kind], "", handle)
        # A console belongs to the program that runs in it, by the system's word: it is a console all the same.
        return _made(self._privacy, "Console" if kind == "ConsoleWindowClass" else self._app(pid), self._screen.title(handle), handle)


class X11Front:
    def __init__(self, privacy: Privacy, own: set[int]) -> None:
        from Xlib import X, display
        self._any, self._display, self._privacy, self._own = X.AnyPropertyType, display.Display(), privacy, own
        self._root = self._display.screen().root
        self._active, self._pid, self._title = (self._display.intern_atom(name) for name in ("_NET_ACTIVE_WINDOW", "_NET_WM_PID", "_NET_WM_NAME"))

    def now(self) -> Optional[Front]:
        try:
            active = self._root.get_full_property(self._active, self._any)
            handle = int(active.value[0]) if active and len(active.value) else 0
            if not handle:
                return None
            window = self._display.create_resource_object("window", handle)
            pid = window.get_full_property(self._pid, self._any)
            if pid and len(pid.value) and int(pid.value[0]) in self._own:
                return None
            title = window.get_full_property(self._title, self._any)
            said = title.value.decode("utf-8", "replace") if title and isinstance(title.value, bytes) else str(window.get_wm_name() or "")
            return _made(self._privacy, (window.get_wm_class() or ("", ""))[1], said, handle)
        except Exception:           # it closed while being asked
            return None


def open_front(privacy: Optional[Privacy] = None, own: Optional[set[int]] = None):
    """For the thread that will ask it."""
    try:
        if sys.platform == "win32":
            return WindowsFront(privacy or Privacy(), own or {os.getpid()})
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            return X11Front(privacy or Privacy(), own or {os.getpid()})
    except Exception as error:
        log.info("The window in front is not known: %s", error)
    return Unknown()
