"""Does a click of the real mouse on one of her buttons arrive? Run by the desktop tests, and by hand:

    python tests/windows/pressing.py [whole]

Puts up a row of buttons as she would, moves the real pointer onto one and clicks. With ``whole`` the whole assistant
runs, reticle and all. Prints what is under the pointer, and ``PRESSED True`` when the press came back out of her."""

import ctypes
import os
import sys
import tempfile
import threading
import time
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


def hand():
    try:
        time.sleep(4.0 if whole else 1.0)
        story = Story("aurelia-found-77", "A test")
        story.actions("do", "Go further", {"enc": "Encyclopedia", "where_taken": "Where was this taken?"})
        QTimer.singleShot(0, app, lambda: (helper._on_scene if whole else manager.handle)(story.build()))
        time.sleep(3.0)
        spot = []

        def find():
            frame = manager.stories["aurelia-found-77"].frames["do"]
            point = frame.content.mapToGlobal(frame.content.regions["where_taken"].center().toPoint())
            spot.append((point.x(), point.y(), frame.geometry().getRect(), int(frame.winId()), frame.rolled, frame.isVisible()))
        QTimer.singleShot(0, app, find)
        time.sleep(0.5)
        x, y, rect, window, rolled, visible = spot[0]
        print("BUTTON at", (x, y), "in", rect, "window", window, "rolled", rolled, "visible", visible, flush=True)
        for step in range(1, 13):                       # the way a hand goes there: not in one jump
            user.SetCursorPos(round(400 + (x - 400) * step / 12), round(500 + (y - 500) * step / 12))
            time.sleep(0.04)
        time.sleep(0.8)
        place = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(place))
        print("POINTER at", (place.x, place.y), "UNDER IT", under(x, y), flush=True)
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
