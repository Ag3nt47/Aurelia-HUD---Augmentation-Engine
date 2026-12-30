"""What the sensing thread asks for, and when. The desktop is made up."""

import time
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")
import numpy as np  # noqa: E402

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

    def desktop(self):
        return (0, 0, 600, 400)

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


def test_something_large_is_looked_into_though_the_app_names_it(scene):
    """A video, a game or a drawing is one big picture to its app; what is in it is found all the same."""
    desk, watch, seen = scene
    big = Target("image", (100, 60, 460, 320), "Player", app="demo")
    desk.at = lambda x, y: [WINDOW, big]
    desk.picture[180:230, 250:350] = 255
    watch.point(300, 205)
    assert until(lambda: seen and seen[-1].target and seen[-1].target.kind == "shape")
    assert abs(seen[-1].target.rect[2] - 100) < 8


def test_everything_is_what_can_be_seen(scene):
    from aurelia.sense.elements import Window
    desk, watch, seen = scene
    front, back, vault = Window("a", "Front", 1, (0, 0, 200, 200), 1), Window("b", "Back", 2, (0, 0, 600, 400), 2), Window("k", "Vault", 3, (0, 0, 600, 400), 3, True)
    things = {1: [Target("control", (10 * n, 10, 8, 8), f"f{n}") for n in range(5)], 2: [SAVE, SEND, *(Target("link", (300, 20 * n, 50, 10), f"b{n}") for n in range(4))], 3: [Target("field", (300, 300, 50, 10), "secret")]}
    desk.windows, desk.everything, got = lambda: [front, back, vault], lambda w: things[w.handle], []
    watch._on_look = lambda number, found: got.append(found)
    watch.look(1, None, -1)
    assert until(lambda: got)
    names = {t.label for t in got[0]}
    assert "Send" in names and "f3" in names and "b2" in names
    assert "Save" not in names and "secret" not in names      # behind the window in front, and private
    assert not any(t.kind == "shape" for t in got[0])
    # Painted, and named by nobody: found in the picture though the app names plenty of other things.
    desk.picture[300:360, 400:520] = 255
    watch.look(2, None, -1)
    assert until(lambda: len(got) == 2)
    shape = next(t for t in got[1] if t.kind == "shape")
    assert shape.window == "Back" and abs(shape.rect[0] - 400) < 5 and abs(shape.rect[2] - 120) < 8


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
    took = []
    for _ in range(5):                  # the best of a few rounds: what else the computer does is not measured
        began = time.perf_counter()
        for _ in range(5):
            eyes.grab((0, 0, 560, 340))
        took.append((time.perf_counter() - began) / 5)
    assert min(took) < 0.02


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


def a_photo(seed):
    """Many tones that flow into each other, and scraps that would pass for things."""
    import cv2
    picture = cv2.resize(np.random.default_rng(seed).integers(0, 255, (13, 20, 3), np.uint8), (600, 400), interpolation=cv2.INTER_CUBIC)
    picture[190:220, 280:330] = (90, 60, 40)
    return picture


def test_another_picture_in_the_same_place_is_another_picture(scene):
    """A slide show, or a page that scrolled under a pointer at rest: what was found in the last one is over."""
    desk, watch, seen = scene
    frame = Target("image", (20, 20, 560, 360), app="demo", source="access")
    desk.picture, desk.at = a_photo(1), lambda x, y: [WINDOW, frame]
    watch.point(300, 205)
    assert until(lambda: seen and seen[-1].locked)
    wheel = Target("image", (250, 150, 120, 120), "wheel", source="vision", extra={"detail": 0, "of": "one"})
    watch.give((20, 20, 560, 360), [wheel])
    assert until(lambda: seen[-1].target and seen[-1].target.label == "wheel")
    time.sleep(0.7)
    assert seen[-1].target.label == "wheel" and not seen[-1].target.extra.get("turn")
    desk.picture = a_photo(2)
    assert until(lambda: seen[-1].target and seen[-1].target.label != "wheel" and seen[-1].locked)
    time.sleep(0.4)
    first = seen[-1].target.extra.get("turn", 0)
    desk.picture = a_photo(3)
    assert until(lambda: seen[-1].target.extra.get("turn", 0) > first)


def test_the_next_photo_in_the_same_place_is_known_when_the_pointer_comes_back_to_it(scene):
    """A row of photos, each shown where the last one was while the pointer is elsewhere. What is found in the one that
    is there now belongs to it: it is not taken for something found in the photo before."""
    desk, watch, seen = scene
    frame = Target("image", (20, 20, 560, 360), app="demo", source="access")
    desk.picture, desk.at = a_photo(1), lambda x, y: [WINDOW, frame] if 20 <= x < 580 and 20 <= y < 380 else [WINDOW]
    watch.point(300, 205)
    assert until(lambda: seen and seen[-1].locked and seen[-1].target.kind == "image")
    watch.point(590, 390)                                   # off the photo
    assert until(lambda: seen[-1].target is None or seen[-1].target.kind != "image")
    desk.picture = a_photo(2)                               # the next one comes
    time.sleep(1.5)                                         # and the screen is known to be at rest again
    watch.point(300, 205)
    assert until(lambda: seen[-1].locked and seen[-1].target is not None and seen[-1].target.kind == "image")
    time.sleep(0.6)
    gone = seen[-1].gone
    boat = Target("image", (250, 150, 120, 120), "boat", source="vision", extra={"detail": 0, "of": "one"})
    watch.give((20, 20, 560, 360), [boat], seen[-1].target.extra.get("turn"))
    assert until(lambda: seen[-1].target and seen[-1].target.label == "boat")
    time.sleep(1.4)
    assert seen[-1].target.label == "boat" and seen[-1].gone == gone, (seen[-1].target.label, seen[-1].gone, gone)


def test_what_was_found_in_the_last_picture_is_not_put_into_the_next(scene):
    """She takes seconds to find the details of a picture, and by then another one may be there."""
    desk, watch, seen = scene
    frame = Target("image", (20, 20, 560, 360), app="demo", source="access")
    desk.picture, desk.at = a_photo(1), lambda x, y: [WINDOW, frame]
    watch.point(300, 205)
    assert until(lambda: seen and seen[-1].locked)
    desk.picture = a_photo(2)
    assert until(lambda: seen[-1].target and seen[-1].target.extra.get("turn", 0) > 0)
    wheel = Target("image", (250, 150, 120, 120), "wheel", source="vision", extra={"detail": 0, "of": "one"})
    watch.give((20, 20, 560, 360), [wheel], 0)
    time.sleep(0.5)
    assert seen[-1].target.label != "wheel"
    watch.give((20, 20, 560, 360), [wheel], seen[-1].target.extra["turn"])
    assert until(lambda: seen[-1].target.label == "wheel")


def test_a_photo_that_an_app_names_is_not_taken_apart_into_scraps(scene):
    desk, watch, seen = scene
    desk.picture, desk.at = a_photo(4), lambda x, y: [WINDOW, Target("image", (20, 20, 560, 360), "A garden", app="demo", source="access")]
    watch.point(300, 205)
    assert until(lambda: seen and seen[-1].locked)
    time.sleep(0.5)
    assert not any(t.label.endswith(("shape", "rectangle", "circle")) for focus in seen for t in (focus.target, *focus.rungs) if t)


class SlowAsking(Desktop):
    """A computer that takes a second to ask the app, while a video plays."""

    def __init__(self):
        super().__init__()
        self.plays, self.step = True, 0

    def at(self, x, y):
        time.sleep(1.0)
        return [WINDOW]

    def grab(self, box):
        if self.plays:
            self.step += 1
            noise = np.random.default_rng(self.step).integers(0, 255, (9, 16, 3), np.uint8)
            self.picture = np.zeros((400, 600, 3), np.uint8)
            self.picture[40:310, 60:540] = np.kron(noise, np.ones((30, 30, 1), np.uint8))
        return super().grab(box)


def _over(desk, plays):
    desk.plays, seen = plays, []
    watch = Watch(PROFILES["lite"], on_focus=seen.append, finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk)
    watch.start()
    watch.point(300, 180)
    return watch, seen


def test_a_video_is_noticed_on_a_computer_that_is_slow_to_answer():
    watch, seen = _over(SlowAsking(), True)
    try:
        assert until(lambda: any(f and f.target.extra.get("video") for f in seen), 15.0)
    finally:
        watch.stop()


class Spreading(SlowAsking):
    """A video in which at first only a part moves, and then all of it."""

    def at(self, x, y):
        return [WINDOW]

    def grab(self, box):
        self.step += 1
        noise = np.random.default_rng(self.step).integers(0, 255, (11, 18, 3), np.uint8)
        self.picture = np.zeros((400, 600, 3), np.uint8)
        self.picture[30:360, 30:570] = (70, 90, 110)                    # one plain colour: nothing says how far the video goes
        if self.step > self.late:
            self.picture[30:360, 30:570] = np.kron(noise, np.ones((30, 30, 1), np.uint8))
        else:
            self.picture[150:270, 200:410] = np.kron(noise[:4, :7], np.ones((30, 30, 1), np.uint8))     # too little of the window to be taken for all of it
        return Desktop.grab(self, box)


def test_a_video_of_which_a_part_moved_first_is_held_as_a_whole_once_all_of_it_moves():
    desk = Spreading()
    desk.late = 14
    watch, seen = _over(desk, True)
    try:
        assert until(lambda: any(f and f.target.extra.get("video") for f in seen), 15.0)
        first = next(f.target.rect for f in seen if f and f.target.extra.get("video"))
        assert first[2] <= 300, first                                   # where it moved first
        assert until(lambda: any(f and f.target.extra.get("video") and f.target.rect[2] >= 500 for f in seen), 15.0), [f.target.rect for f in seen if f][-3:]
    finally:
        watch.stop()


def test_a_still_page_is_no_video_there():
    watch, seen = _over(SlowAsking(), False)
    try:
        time.sleep(4.0)
        assert not any(f and f.target.extra.get("video") for f in seen)
    finally:
        watch.stop()


class Elsewhere(Desktop):
    """A video plays in one half of the screen; the pointer rests in the other half, on nothing."""

    def __init__(self, plays=True):
        super().__init__()
        self.step, self.plays = 0, plays

    def desktop(self):
        return (0, 0, 1200, 400)

    def at(self, x, y):
        player = Target("window", (600, 0, 600, 400), "Walk - Player", app="player", pid=7)
        return [player] if x >= 600 else []

    def grab(self, box):
        self.step += 1
        self.picture = np.zeros((400, 1200, 3), np.uint8)
        if self.plays:
            noise = np.random.default_rng(self.step).integers(0, 255, (10, 16, 3), np.uint8)
            self.picture[50:350, 660:1140] = np.kron(noise, np.ones((30, 30, 1), np.uint8))
        return Desktop.grab(self, box)


def test_with_nobody_at_the_pointer_a_video_that_plays_elsewhere_is_found_and_given_up_when_the_pointer_moves():
    desk, seen = Elsewhere(), []
    watch = Watch(PROFILES["lite"], on_focus=seen.append, finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk)
    watch.start()
    try:
        watch.point(100, 200)                                           # far from it, and left alone
        assert until(lambda: any(f.playing for f in seen), 15.0)
        area, window, app, pid = next(f.playing for f in seen if f.playing)
        assert window == "Walk - Player" and pid == 7 and 600 <= area[0] <= 700 and area[2] >= 400, (area, window)
        assert not any(f.target is not None and f.target.extra.get("video") for f in seen)      # the reticle is not on it, and is not said to be
        watch.point(120, 210)                                           # somebody is at the mouse again
        assert until(lambda: seen[-1].playing is None, 5.0)
    finally:
        watch.stop()


def test_with_nobody_at_the_pointer_a_still_screen_is_no_video():
    desk, seen = Elsewhere(plays=False), []
    watch = Watch(PROFILES["lite"], on_focus=seen.append, finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk)
    watch.start()
    try:
        watch.point(100, 200)
        time.sleep(6.5)
        assert not any(f.playing for f in seen)
    finally:
        watch.stop()


def test_the_password_field_that_is_typed_in_is_painted_out_wherever_the_pointer_is():
    import io
    from PIL import Image
    desk = Desktop()
    desk.picture[:] = 255
    desk.windows = lambda: []
    desk.on = Target("field", (300, 200, 100, 30), label="Password", private=True)
    watch = Watch(PROFILES["full"], finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk, on_focus=lambda focus: None)
    look = watch._picture(desk, desk, None, 600)
    picture = Image.open(io.BytesIO(look.jpeg))
    assert look.hidden == 1 and max(picture.getpixel((350, 215))) < 100 and min(picture.getpixel((100, 100))) > 200
