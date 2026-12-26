"""Does she stay on the screen? The real program, sampled ten times a second while other windows come and go.

She makes way for a full-screen app and comes back after it. Were she to take anything else for one,
least of all herself, she would come and go once a second.
"""

import ctypes
import os
import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("needs a Windows desktop", allow_module_level=True)

from ctypes import wintypes  # noqa: E402

user, shell = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
user.GetForegroundWindow.restype = wintypes.HWND
user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user.IsWindowVisible.argtypes = [wintypes.HWND]
Each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

WINDOW = """
import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel
app = QApplication([])
label = QLabel("another app", alignment=Qt.AlignmentFlag.AlignCenter)
label.setWindowTitle("another app")
getattr(label, sys.argv[1])()
app.exec()
"""
SHEET = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget
from aurelia.reticle.window import glass
app = QApplication([])
sheet = QWidget()
glass(sheet)
sheet.setGeometry(QGuiApplication.primaryScreen().geometry())
if sys.argv[1] == "marked":
    from aurelia.spatial.comfort import no_full_screen_app
    no_full_screen_app(sheet)
sheet.show()
QTimer.singleShot(4000, app.quit)
app.exec()
"""


def owner(window) -> int:
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value


def shown(pid: int) -> int:
    """How many windows this process has on the screen."""
    count = []

    def each(window, _):
        if owner(window) == pid and user.IsWindowVisible(window):
            count.append(window)
        return True
    user.EnumWindows(Each(each), 0)
    return len(count)


def state() -> int:
    value = ctypes.c_int(0)
    shell.SHQueryUserNotificationState(ctypes.byref(value))
    return value.value


def front() -> str:
    window, name = user.GetForegroundWindow(), ctypes.create_unicode_buffer(80)
    user.GetClassNameW(window, name, 80)
    return f"{name.value}/{owner(window)}"


def watch(pid: int, seconds: float, label: str) -> list[int]:
    """Her windows over time; what changed is printed."""
    counts, last, began = [], None, time.monotonic()
    while time.monotonic() - began < seconds:
        now = (shown(pid), state(), front())
        counts.append(now[0])
        if now != last:
            print(f"staying: {label}: {time.monotonic() - began:4.1f} s  her windows {now[0]:2}  Windows says {now[1]}  in front {now[2]}")
            last = now
        time.sleep(0.1)
    return counts


def turns(counts: list[int]) -> int:
    """How often she went away or came back."""
    here = [count > 3 for count in counts]
    return sum(a != b for a, b in zip(here, here[1:]))


def press(*codes: int) -> None:
    for code in codes:
        user.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        user.keybd_event(code, 0, 2, 0)


@pytest.fixture(scope="module", params=["", "story"], ids=["alone", "with a story"])
def her(request, tmp_path_factory):
    """With a story its lines lie over the whole screen, which Windows itself takes for a full-screen app."""
    home = tmp_path_factory.mktemp("home")
    code = "import sys; from aurelia.spatial.__main__ import assistant_main; sys.exit(assistant_main())"
    with open(home / "log", "w") as log:
        app = subprocess.Popen([sys.executable, "-c", code, "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", *(("--demo", request.param) if request.param else ())],
                               env={**os.environ, "LOCALAPPDATA": str(home), "AURELIA_HOME": str(home)}, stdout=log, stderr=log)
        began = time.monotonic()
        while shown(app.pid) < 5 and time.monotonic() - began < 90:
            time.sleep(0.2)
        # The first start after the clock was put forward is slow on the test computer: 40 s, and else 5 to 10.
        print(f"staying: she was there after {time.monotonic() - began:.0f} s")
        assert shown(app.pid) >= 5, (home / "log").read_text(errors="replace")
        yield app.pid
        app.kill()
    print((home / "log").read_text(errors="replace"))


@pytest.fixture
def other():
    started = []

    def start(code: str, *words: str):
        started.append(subprocess.Popen([sys.executable, "-c", code, *words]))
        time.sleep(2.5)
        user.SetCursorPos(500, 400)
        user.mouse_event(2, 0, 0, 0, 0)
        user.mouse_event(4, 0, 0, 0, 0)
        time.sleep(1.5)
    yield start
    for app in started:
        app.kill()


def test_windows_takes_a_sheet_of_glass_for_a_full_screen_app_unless_told():
    """2 is what it says while one runs. For an hour after the first login it says 6 whatever happens."""
    if state() == 6:
        pytest.skip("Windows is in its quiet first hour")
    said = {}
    for how in ("bare", "marked"):
        app = subprocess.Popen([sys.executable, "-c", SHEET, how])
        time.sleep(2.5)
        said[how] = state()
        app.kill()
        app.wait()
        time.sleep(1)
    print("staying: a sheet over the screen:", said)
    assert said["bare"] == 2 and said["marked"] != 2


def test_she_stays_from_the_start(her):
    assert turns(watch(her, 25, "just started")) == 0


def test_she_stays_over_the_bare_desktop(her):
    press(0x5B, 0x44)                   # Windows+D
    time.sleep(1)
    counts = watch(her, 6, "bare desktop")
    press(0x5B, 0x44)
    assert min(counts) > 3


def test_she_stays_over_a_maximised_window(her, other):
    other(WINDOW, "showMaximized")
    assert min(watch(her, 6, "maximised")) > 3


def test_she_makes_way_for_a_full_screen_app_once_and_comes_back_once(her, other):
    other(WINDOW, "showFullScreen")
    counts = watch(her, 8, "full screen")
    assert turns(counts) <= 1 and counts[-1] <= 3


def test_and_is_back_when_it_is_gone(her):
    assert watch(her, 5, "gone again")[-1] > 3
