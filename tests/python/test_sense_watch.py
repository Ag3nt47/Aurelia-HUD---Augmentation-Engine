"""What the sensing thread asks for, and when. The desktop is made up."""

import time
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")
import numpy as np  # noqa: E402

from aurelia.sense.elements import UiaElements  # noqa: E402
from aurelia.sense.privacy import Privacy  # noqa: E402
from aurelia.sense.profile import PROFILES  # noqa: E402
from aurelia.sense.snap import Target  # noqa: E402
from aurelia.sense.watch import Watch  # noqa: E402

WINDOW = Target("window", (0, 0, 600, 400), "Form", app="demo")
SAVE = Target("control", (20, 20, 100, 30), "Save", app="demo")
SEND = Target("control", (300, 200, 100, 30), "Send", app="demo")


class Desktop:
    """Finder, eyes, reader and person at once."""

    name, kind = "made up", None

    def __init__(self):
        self.on, self.pressed, self.looks = SAVE, -1e9, 0
        self.picture = np.zeros((400, 600, 3), np.uint8)
        self.grabbed = []

    def at(self, x, y):
        self.looks += 1
        return [t for t in (WINDOW, SAVE, SEND) if t.rect[0] <= x < t.rect[0] + t.rect[2] and t.rect[1] <= y < t.rect[1] + t.rect[3]]

    def focused(self):
        return self.on

    def grab(self, box):
        self.grabbed.append(box)
        x, y, w, h = box
        return self.picture[max(0, y):y + h, max(0, x):x + w], (max(0, x), max(0, y))

    def idle(self):
        return time.monotonic() - self.pressed

    def tab_to(self, target):
        self.on, self.pressed = target, time.monotonic()


@pytest.fixture
def scene():
    desk, seen = Desktop(), []
    watch = Watch(PROFILES["full"], on_focus=seen.append, finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk)
    watch.start()
    yield desk, watch, seen
    watch.stop()


def until(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_the_keyboard_leads_until_the_pointer_moves(scene):
    desk, watch, seen = scene
    watch.point(50, 30)
    assert until(lambda: seen and seen[-1].locked and seen[-1].target == SAVE)
    time.sleep(0.5)
    desk.tab_to(SEND)
    assert until(lambda: seen[-1].target == SEND)
    assert seen[-1].keyboard and seen[-1].locked and seen[-1].rungs[-1] == WINDOW
    watch.point(51, 30)
    assert until(lambda: seen[-1].target == SAVE and not seen[-1].keyboard)


def test_what_a_click_or_an_app_brings_forward_does_not_pull_the_reticle_away(scene):
    desk, watch, seen = scene
    watch.point(50, 30)
    assert until(lambda: seen and seen[-1].locked)
    time.sleep(0.5)
    desk.on = SEND  # by the app itself: nothing was pressed
    time.sleep(0.3)
    desk.on, desk.pressed = SAVE, time.monotonic()
    watch.clicked()
    desk.tab_to(SEND)  # in the same moment as the click
    time.sleep(0.6)
    assert not any(focus.keyboard for focus in seen)


def test_at_rest_an_app_is_asked_again_only_when_its_window_changed(scene):
    desk, watch, seen = scene
    watch.point(50, 30)
    assert until(lambda: seen and seen[-1].locked)
    time.sleep(1.2)
    before = desk.looks
    time.sleep(0.8)
    assert desk.looks - before <= 1
    assert desk.grabbed[-1] == (0, 0, 600, 400)  # its window, not the whole screen
    desk.picture[200:300, 200:400] = 255
    before = desk.looks
    assert until(lambda: desk.looks > before, 0.8)


def node(kind, name, rect, pid=7, parent=None, password=False, focus=False):
    left, top, wide, tall = rect
    return SimpleNamespace(CurrentControlType=kind, CurrentName=name, CurrentHelpText="", CurrentProcessId=pid, CurrentIsPassword=password, CurrentIsOffscreen=False,
                           CurrentIsEnabled=True, CurrentHasKeyboardFocus=focus, CurrentNativeWindowHandle=1, parent=parent,
                           CurrentBoundingRectangle=SimpleNamespace(left=left, top=top, right=left + wide, bottom=top + tall), GetCurrentPattern=lambda number: None)


def windows_finder(focused):
    """The Windows finder with everything of Windows' own made up."""
    finder, root = object.__new__(UiaElements), object()
    finder.privacy, finder.own, finder._names = Privacy(), {1}, {7: "demo", 8: "KeePass"}
    finder._auto = SimpleNamespace(GetFocusedElement=lambda: focused, GetRootElement=lambda: root, CompareElements=lambda a, b: a is b)
    finder._walker = SimpleNamespace(GetParentElement=lambda n: n.parent or root)
    return finder


def test_windows_tells_what_the_keyboard_is_on():
    window = node(50032, "Form", (0, 0, 600, 400))
    found = windows_finder(node(50000, "Send", (300, 200, 100, 30), parent=window, focus=True)).focused()
    assert (found.kind, found.label, found.rect, found.app, found.states) == ("control", "Send", (300, 200, 100, 30), "demo", ("focused",))
    secret = windows_finder(node(50004, "hunter2", (300, 200, 100, 30), parent=window, password=True)).focused()
    assert secret.private and "hunter2" not in repr(secret)
    assert windows_finder(node(50004, "x", (1, 1, 50, 20), pid=8, parent=node(50032, "Vault", (0, 0, 9, 9), pid=8))).focused() is None
    assert windows_finder(node(50004, "x", (1, 1, 50, 20), pid=1, parent=node(50032, "Aurelia", (0, 0, 9, 9), pid=1))).focused() is None


def eyes_on(picture, own):
    from aurelia.sense.screen import Eyes
    eyes = object.__new__(Eyes)
    eyes.origin, eyes.size, eyes._clean, eyes._known, eyes._own = (0, 0), (picture.shape[1], picture.shape[0]), None, None, own
    eyes._grabber = SimpleNamespace(grab=lambda box: SimpleNamespace(
        height=box["height"], width=box["width"],
        bgra=np.dstack([picture[box["top"]:box["top"] + box["height"], box["left"]:box["left"] + box["width"], ::-1], np.full((box["height"], box["width"]), 255, np.uint8)]).tobytes()))
    return eyes


def test_its_own_drawing_is_no_shape_even_where_nothing_else_was_ever_seen():
    from aurelia.sense.shapes import find_shapes
    picture = np.full((200, 300, 3), 240, np.uint8)
    picture[80:106, 100:126] = (0, 240, 255)
    own = [(100, 80, 26, 26)]
    eyes = eyes_on(picture, lambda: own)
    seen, corner = eyes.grab((0, 0, 300, 200))
    assert (seen == 240).all() and find_shapes(seen, corner) == []


def test_what_was_seen_before_is_kept_until_it_is_out_of_date():
    picture, own = np.full((200, 300, 3), 240, np.uint8), []
    picture[90:95, 105:120] = 0  # a word
    eyes = eyes_on(picture, lambda: own)
    eyes.grab((0, 0, 300, 200))
    own.append((100, 80, 26, 26))
    picture[80:106, 100:126] = (0, 240, 255)
    assert (eyes.grab((0, 0, 300, 200))[0][90:95, 105:120] == 0).all()
    eyes.forget()
    assert (eyes.grab((0, 0, 300, 200))[0] == 240).all()


def test_a_window_that_opened_since_leaves_no_square_of_what_was_there():
    from aurelia.sense.shapes import find_shapes
    picture, own = np.full((200, 300, 3), 128, np.uint8), []
    eyes = eyes_on(picture, lambda: own)
    eyes.grab((0, 0, 300, 200))
    picture[:] = 245  # a window opens, and the pointer is already on it
    own.append((100, 80, 26, 26))
    picture[80:106, 100:126] = (0, 240, 255)
    seen, corner = eyes.grab((0, 0, 300, 200))
    assert (seen == 245).all() and find_shapes(seen, corner) == []


def test_what_was_drawn_a_frame_ago_still_counts_as_drawn():
    from aurelia.sense.process import Drawn
    drawn = Drawn()
    drawn.now([(0, 0, 10, 10)])
    time.sleep(0.12)
    drawn.now([(5, 0, 10, 10)])
    assert drawn.boxes() == {(0, 0, 10, 10), (5, 0, 10, 10)}
    time.sleep(0.12)
    assert drawn.boxes() == {(5, 0, 10, 10)}


def test_mending_is_quick_enough_for_every_look():
    picture, rng = np.random.default_rng(1).integers(0, 255, (340, 560, 3), np.uint8), np.random.default_rng(2)
    own = [(int(rng.integers(0, 500)), int(rng.integers(0, 280)), 54, 54) for _ in range(40)]
    eyes = eyes_on(picture, lambda: own)
    eyes.grab((0, 0, 560, 340))
    began = time.perf_counter()
    for _ in range(20):
        eyes.grab((0, 0, 560, 340))
    assert (time.perf_counter() - began) / 20 < 0.02


def test_what_appears_under_a_resting_pointer_is_locked_as_soon(scene):
    desk, watch, seen = scene
    watch.point(200, 300)  # on nothing but the window
    assert until(lambda: seen and seen[-1].locked)
    time.sleep(1.2)
    late = Target("control", (180, 280, 90, 40), "Late", app="demo")
    shown = desk.at
    desk.at = lambda x, y: [*shown(x, y), late]
    desk.picture[280:320, 180:270] = 200
    assert until(lambda: seen[-1].target == late and seen[-1].locked, 0.8)
