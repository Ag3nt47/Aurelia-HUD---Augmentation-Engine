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
        try:
            os.startfile(what if is_url else path)      # finds apps by name as well, as the Run box does
        except OSError:
            app = _in_start_menu(what)
            if not app:
                raise ValueError(f"No app, file or folder is called {what}.") from None
            os.startfile(f"shell:AppsFolder\\{app}")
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


_start_menu: dict[str, str] = {}


def _in_start_menu(name: str) -> str:
    """The key of the app that the Start menu lists under this name, or under the nearest one to it. Any installed app is there."""
    if not _start_menu:
        try:
            done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }"], capture_output=True, timeout=20,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return ""
        _start_menu.update(line.split("\t", 1) for line in done.stdout.decode("utf-8", "replace").splitlines() if "\t" in line)
    return nearest(name, _start_menu)


def nearest(name: str, apps: dict[str, str]) -> str:
    wanted = re.findall(r"[a-z0-9]+", name.lower())
    fits = [(len(shown), key) for shown, key in apps.items() if wanted and all(word in re.findall(r"[a-z0-9]+", shown.lower()) for word in wanted)]
    if not fits:                        # "note pad", "power point"
        run = "".join(wanted)
        fits = [(len(shown), key) for shown, key in apps.items() if len(run) > 3 and run in re.sub(r"[^a-z0-9]", "", shown.lower())]
    return min(fits)[1] if fits else ""


def volume(way: str, steps: int = 3) -> str:
    """Louder, quieter, or no sound at all and back."""
    if sys.platform == "win32":
        import ctypes
        key = {"up": 0xAF, "down": 0xAE, "mute": 0xAD}[way]
        for _ in range(1 if way == "mute" else steps):
            ctypes.windll.user32.keybd_event(key, 0, 0, 0)
            ctypes.windll.user32.keybd_event(key, 0, 2, 0)
    else:
        run = (["osascript", "-e", {"up": f"set volume output volume (output volume of (get volume settings) + {6 * steps})", "down": f"set volume output volume (output volume of (get volume settings) - {6 * steps})",
                                    "mute": "set volume output muted not (output muted of (get volume settings))"}[way]] if sys.platform == "darwin" else
               ["pactl", *(["set-sink-mute", "@DEFAULT_SINK@", "toggle"] if way == "mute" else ["set-sink-volume", "@DEFAULT_SINK@", f"{'+' if way == 'up' else '-'}{2 * steps}%"])])
        if not shutil.which(run[0]):
            raise ValueError("I cannot reach the volume on this computer.")
        subprocess.run(run, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
    return {"up": "Louder.", "down": "Quieter.", "mute": "The sound is switched."}[way]


def settle_half(side: str) -> str:
    """After Win+Left or Win+Right: Windows gives a window that was at its largest only its old place back, and on some
    computers snaps none at all. If the one in front is not on that half by then, it is put there. Says what it found."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")          # an own handle: the types set here are nobody else's
    user.GetForegroundWindow.restype = user.MonitorFromWindow.restype = wintypes.HANDLE
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

    class Screen(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("whole", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Screen)]
    window, pid, at, screen = user.GetForegroundWindow(), wintypes.DWORD(), wintypes.RECT(), Screen(size=ctypes.sizeof(Screen))
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    if not window or pid.value == os.getpid() or not user.GetWindowRect(window, ctypes.byref(at)) or not user.GetMonitorInfoW(user.MonitorFromWindow(window, 2), ctypes.byref(screen)):
        return f"no window to move: {window}, {pid.value}"
    work = screen.work
    half, tall = (work.right - work.left) // 2, work.bottom - work.top
    left = work.left if side == "left" else work.left + half
    if abs(at.left - left) <= 24 and abs(at.bottom - at.top - tall) <= 40:
        return "it is there"
    user.ShowWindow(window, 9)
    done = user.SetWindowPos(window, None, left, work.top, half, tall, 0x0014)      # its place among the windows stays, and so does the focus
    return f"window {window} of {pid.value} from {at.left}, {at.top} to {left}, {work.top}, {half} by {tall}: {'done' if done else 'refused'}"


def bare_desktop() -> bool:
    """Whether nothing but the desktop itself has the keyboard. Only Windows is asked; elsewhere the answer is no."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    name = ctypes.create_unicode_buffer(64)
    front = user.GetForegroundWindow()
    return bool(front) and bool(user.GetClassNameW(front, name, 64)) and name.value in DESKTOP


#: The window classes of the Windows desktop itself: the wallpaper with its icons.
DESKTOP = ("Progman", "WorkerW")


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
