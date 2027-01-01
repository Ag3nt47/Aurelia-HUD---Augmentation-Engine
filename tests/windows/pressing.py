"""Does a click of the real mouse on one of her buttons arrive? Run by the desktop tests, and by hand:

    python tests/windows/pressing.py [whole]

Puts up a row of buttons as she would, moves the real pointer onto one and clicks. With ``whole`` the whole assistant
runs, reticle and all. Prints what is under the pointer, each time the button slid away from it and why, and ``PRESSED True`` when the press came back out of her."""

import ctypes
import os
import sys
import tempfile
import threading
import time
import traceback
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("AURELIA_HOME", tempfile.mkdtemp(prefix="aurelia-press-"))
(Path(os.environ["AURELIA_HOME"]) / "welcomed").touch()

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aurelia.spatial.journal import Journal  # noqa: E402
from aurelia.spatial.scene_manager import SceneManager  # noqa: E402
from aurelia.spatial.storyteller import Story  # noqa: E402

STARTED, NOTES, PLAIN_TIDY = time.monotonic(), [], SceneManager.tidy


def tidy(self, *args, **more):
    """Each time she puts her windows in order: who asked, where the pointer was, and what it changed. Told when the button slid."""
    place = lambda: {f"{name}/{one}": frame.geometry().getRect()[1::2] for name, held in self.stories.items() for one, frame in held.frames.items() if frame.isVisible()}
    asked = [frame.name for frame in traceback.extract_stack(limit=5)[:-1]]
    here, room, was = self._pointer(), [value[0] for value in self._room.values()], place()
    PLAIN_TIDY(self, *args, **more)
    NOTES.append(f"TITLE    {time.monotonic() - STARTED:.2f} by {'>'.join(asked)} {args or ''}{more or ''} pointer {(here.x(), here.y())} under {[w for held in self.stories.values() for w in held.under_pointer]} "
                 f"room {room} to {[value[0] for value in self._room.values()]} guests {[(type(guest).__name__, guest.wanted()) for guest in self.guests if guest.wanted()]} {was} to {place()}")


SceneManager.tidy = tidy
user = ctypes.windll.user32
user.WindowFromPoint.restype = wintypes.HWND
user.WindowFromPoint.argtypes = [wintypes.POINT]
whole = "whole" in sys.argv[1:]
app = QApplication(["pressing"])
app.setQuitOnLastWindowClosed(False)
manager = SceneManager("aurelia", journal=Journal(enabled=False))
got, helper = [], None
manager.outbound.connect(lambda message: got.append(message))
if whole:
    from aurelia.hud.assistant import Assistant
    helper = Assistant(manager, profile="balanced", brain="none", listen="off", autonomy="advisor", updates="off")
    helper.start()


def under(x, y):
    handle = user.WindowFromPoint(wintypes.POINT(x, y))
    name, title, owner = ctypes.create_unicode_buffer(120), ctypes.create_unicode_buffer(120), wintypes.DWORD()
    user.GetClassNameW(handle, name, 120)
    user.GetWindowTextW(handle, title, 120)
    user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
    return {"window": handle, "class": name.value, "title": title.value, "mine": owner.value == os.getpid(), "style": hex(user.GetWindowLongW(handle, -20) & 0xFFFFFFFF)}


def stack(x, y):
    """Every window that is shown at this spot, the topmost first: what a click there meets on its way down."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        rect = wintypes.RECT()
        if user.IsWindowVisible(handle) and user.GetWindowRect(handle, ctypes.byref(rect)) and rect.left <= x < rect.right and rect.top <= y < rect.bottom:
            name, owner = ctypes.create_unicode_buffer(80), wintypes.DWORD()
            user.GetClassNameW(handle, name, 80)
            user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            alpha, key, how = wintypes.BYTE(), wintypes.DWORD(), wintypes.DWORD()
            layered = bool(user.GetLayeredWindowAttributes(handle, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(how)))
            found.append(f"{handle}:{name.value[:28]}:{'mine' if owner.value == os.getpid() else 'other'}:ex={user.GetWindowLongW(handle, -20) & 0xFFFFFFFF:#x}"
                         f":{(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)}:{f'alpha={alpha.value & 255} how={how.value}' if layered else 'per-pixel or not layered'}")
        return True
    user.EnumWindows(each, 0)
    return found[:7]


def hand():
    try:
        time.sleep(4.0 if whole else 1.0)
        story = Story("aurelia-found-77", "A test")
        story.actions("do", "Go further", {"enc": "Encyclopedia", "where_taken": "Where was this taken?"})
        QTimer.singleShot(0, app, lambda: ((helper._on_scene if whole else manager.handle)(story.build()), manager.open_all("aurelia-found-77")))
        time.sleep(3.5)
        spot = []

        def find():
            frame = manager.stories["aurelia-found-77"].frames["do"]
            point = frame.content.mapToGlobal(frame.content.regions["where_taken"].center().toPoint())
            spot.append((point.x(), point.y(), frame.geometry().getRect(), int(frame.winId()), frame.rolled, frame.isVisible()))

        def now():
            spot.clear()
            began = time.monotonic()
            QTimer.singleShot(0, app, find)
            time.sleep(0.4)
            while not spot and time.monotonic() - began < 15:
                time.sleep(0.05)
            if (took := time.monotonic() - began) > 0.6:
                print(f"TITLE the window's thread answered after {took:.1f} s", flush=True)
            return spot[0]
        # Her windows settle into their column, and move up when one above them goes: the button is pressed where it stands
        # once it stands still, as a person would. With the pointer over it, it does not move any more.
        def others():
            """What else of hers stands there, and where Windows has the button's own window."""
            real = wintypes.RECT()
            user.GetWindowRect(window, ctypes.byref(real))
            rows = [f"{name}/{one} {frame.geometry().getRect()}" for name, held in list(manager.stories.items()) for one, frame in list(held.frames.items()) if frame.isVisible()]
            rows += [f"{type(guest).__name__} {guest.wanted()}" for guest in manager.guests if guest.wanted()]
            return f"Windows has it at {(real.left, real.top)}; " + "; ".join(rows)

        began = time.monotonic()
        for attempt in range(6):
            x, y, rect, window, rolled, visible = now()
            if (then := now()[:3]) != (x, y, rect):
                print(f"TITLE {time.monotonic() - began:.1f} s, try {attempt + 1}: it moves by itself, {rect[1]} to {then[2][1]};", others(), flush=True)
                continue
            for step in range(1, 13):                   # the way a hand goes there: not in one jump
                user.SetCursorPos(round(400 + (x - 400) * step / 12), round(500 + (y - 500) * step / 12))
                time.sleep(0.04)
            time.sleep(0.8)
            if (then := now()[:3]) == (x, y, rect):
                break
            print(*NOTES[-14:], sep="\n", flush=True)
            print(f"TITLE {time.monotonic() - began:.1f} s, try {attempt + 1}: it went with the pointer on it, {rect[1]} to {then[2][1]};", others(), flush=True)
        print("BUTTON at", (x, y), "in", rect, "window", window, "rolled", rolled, "visible", visible, "tries", attempt + 1, flush=True)
        place = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(place))
        print("POINTER at", (place.x, place.y), "UNDER IT", under(x, y), flush=True)
        print("STACK", *stack(x, y), sep="\n      ", flush=True)
        user.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.07)
        user.mouse_event(4, 0, 0, 0, 0)
        time.sleep(1.5)
        pressed = [m for m in got if m.get("type") == "USER_ACTION"]
        print("PRESSED", bool(pressed) and pressed[0].get("action_id") == "where_taken", [m.get("type") for m in got], flush=True)
    except Exception as error:
        print("FAILED", repr(error), flush=True)
    finally:
        QTimer.singleShot(0, app, app.quit)


threading.Thread(target=hand, daemon=True).start()
app.exec()
if helper is not None:
    helper.close()
manager.shutdown()
os._exit(0)
