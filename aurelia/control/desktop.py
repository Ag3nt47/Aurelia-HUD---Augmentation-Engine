"""Opening things and bringing a window to the front, the desktop's own way."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

from ..child import safe_environment


def open_thing(what: str) -> str:
    """Opens a web page, a file, a folder or an app by name. Says what it did."""
    what = what.strip()
    if not what or what.startswith("-"):
        raise ValueError("Nothing to open.")
    if what.startswith("www."):
        what = f"https://{what}"
    is_url, path = bool(re.match(r"https?://", what, re.IGNORECASE)), os.path.expanduser(what)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": safe_environment()}
    if sys.platform == "win32":
        os.startfile(what if is_url else path)  # finds apps by name as well, as the Run box does
        return f"Opened {what}."
    if sys.platform == "darwin":
        run = ["open", what] if is_url or os.path.exists(path) else ["open", "-a", what]
        subprocess.Popen(run, **quiet)
        return f"Opened {what}."
    if not is_url and not os.path.exists(path):
        program = shutil.which(what) or shutil.which(what.lower().replace(" ", "-"))
        if not program:
            raise ValueError(f"No app, file or folder is called {what}.")
        subprocess.Popen([program], start_new_session=True, **quiet)
        return f"Started {what}."
    if not shutil.which("xdg-open"):
        raise ValueError("This desktop has nothing to open it with.")
    subprocess.Popen(["xdg-open", what if is_url else path], start_new_session=True, **quiet)
    return f"Opened {what}."


def bring_forward(pid: int, title: str) -> bool:
    if sys.platform == "win32":
        return _bring_windows(pid, title)
    if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
        return _bring_x11(pid, title)
    return False


def _bring_x11(pid: int, title: str) -> bool:
    from Xlib import X, display, protocol
    screen = display.Display()
    try:
        root = screen.screen().root
        atom = screen.intern_atom
        listed = root.get_full_property(atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
        for handle in listed.value if listed else []:
            window = screen.create_resource_object("window", handle)
            owner = window.get_full_property(atom("_NET_WM_PID"), X.AnyPropertyType)
            name = window.get_full_property(atom("_NET_WM_NAME"), X.AnyPropertyType)
            shown = name.value.decode("utf-8", "replace") if name and isinstance(name.value, bytes) else (window.get_wm_name() or "")
            if (not pid or (owner and owner.value[0] == pid)) and shown == title:
                event = protocol.event.ClientMessage(window=window, client_type=atom("_NET_ACTIVE_WINDOW"), data=(32, [2, X.CurrentTime, 0, 0, 0]))
                root.send_event(event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
                screen.sync()
                return True
        return False
    finally:
        screen.close()


def _bring_windows(pid: int, title: str) -> bool:
    import ctypes
    from ctypes import wintypes
    user = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        owner, text = wintypes.DWORD(), ctypes.create_unicode_buffer(512)
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        user.GetWindowTextW(handle, text, 512)
        if user.IsWindowVisible(handle) and (not pid or owner.value == pid) and text.value == title:
            found.append(handle)
        return True

    user.EnumWindows(each, 0)
    if not found:
        return False
    window = wintypes.HWND(found[0])
    if user.IsIconic(window):
        user.ShowWindow(window, 9)
    user.GetForegroundWindow.restype = wintypes.HWND
    for attempt in range(3):
        # Windows only lets the program that got the last key or click choose who comes to the front.
        # A key that no keyboard has counts as one and means nothing to any app.
        user.keybd_event(0xE8, 0, 0, 0)
        user.keybd_event(0xE8, 0, 2, 0)
        user.SetForegroundWindow(window)
        for _ in range(10):
            if user.GetForegroundWindow() == found[0]:
                return True
            time.sleep(0.03)
        if attempt == 1:                # the last means: as if the person had chosen it with Alt+Tab
            user.SwitchToThisWindow(window, True)
    return user.GetForegroundWindow() == found[0]
