"""The reticle's windows, with a clock that only moves when a test says so."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("numpy")

from PySide6.QtCore import QPoint, QRectF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aurelia.reticle.cursor import NoCursor  # noqa: E402
from aurelia.reticle.motion import Phase, Timing  # noqa: E402
from aurelia.reticle.window import Reticle  # noqa: E402
from aurelia.sense.snap import Target  # noqa: E402
from aurelia.sense.watch import Focus  # noqa: E402
from aurelia.spatial import themes  # noqa: E402


class Cursor(NoCursor):
    finger = elsewhere = False

    def hide(self):
        self.hidden = True
        return True

    def show(self):
        self.hidden = False

    def touch(self):
        return self.finger

    def away(self):
        return self.elsewhere


class Bench:
    def __init__(self, **options):
        self.app = QApplication.instance() or QApplication([])
        self.now, self.at, self.cursor = 0.0, QPoint(300, 300), Cursor()
        self.reticle = Reticle(themes.resolve("aurelia"), clock=lambda: self.now, pointer=lambda: self.at, cursor=self.cursor, **options)
        self.reticle.start()

    def run(self, frames=1):
        for _ in range(frames):
            self.now += 1000 / 60
            self.reticle._tick()

    def on(self, target, locked=True):
        self.reticle.show_focus(Focus(target, locked))

    def shown(self):
        return {type(piece).__name__.strip("_") for piece in self.reticle.pieces() if piece.isVisible() and piece.lit}


@pytest.fixture
def bench():
    made = []

    def make(**options):
        made.append(Bench(**options))
        return made[-1]
    yield make
    for one in made:
        one.reticle.close()


BUTTON = Target("control", (260, 280, 120, 40), "Save", app="demo")
WORD = Target("word", (500, 500, 60, 18), "Friday", app="demo")


def test_no_window_takes_a_click_a_key_or_the_focus(bench):
    for piece in bench().reticle.pieces():
        assert piece.windowFlags() & Qt.WindowType.WindowTransparentForInput
        assert piece.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert piece.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_the_dot_is_on_the_pointer_while_the_ring_lags_and_ghosts_trail(bench):
    b = bench()
    b.run(2)
    b.at = QPoint(700, 300)
    b.run(4)
    r = b.reticle
    assert r.dot.geometry().center() + QPoint(1, 1) == b.at
    assert 300 < r.follower.at[0] < 700
    assert "Ghost" in b.shown()
    b.run(120)
    assert r.follower.at == (700, 300) and "Ghost" not in b.shown()


def test_a_lock_from_first_sight_to_telemetry(bench):
    b = bench()
    b.run(3)
    b.on(BUTTON)
    seen = []
    for _ in range(60):
        b.run()
        seen.append((b.reticle.sequence.phase, b.shown(), b.reticle.tone().name()))
    tokens = b.reticle.tokens
    amber = [tone for phase, _, tone in seen if phase in (Phase.FLASH, Phase.ACQUIRE)]
    assert set(amber) == {tokens["severity"]["warning"].lower()}
    assert all(("Scan" in shown) == (phase is Phase.LOCK) for phase, shown, _ in seen)
    assert all(("Tag" in shown) == (phase is Phase.LOCKED) for phase, shown, _ in seen)
    assert {"Corner", "Tether", "Tag"} <= b.shown() and b.reticle.tag.shown == "[BTN] Save"
    # Flush: the elbow of the first bracket lies one pixel outside the button's corner.
    first = b.reticle.corners[0]
    assert (first.x() + 7, first.y() + 7) == (259, 279)


def test_the_same_target_seen_again_does_not_start_over_and_a_new_one_does(bench):
    b = bench()
    b.on(BUTTON)
    b.run(60)
    b.on(Target("control", (262, 296, 120, 40), "Save", app="demo"))  # it scrolled a little
    assert b.reticle.sequence.phase is Phase.LOCKED
    b.run(40)
    assert b.reticle._box.top() == 296
    b.on(WORD, locked=False)
    assert b.reticle.sequence.phase is Phase.FLASH and not {"Tag", "Tether"} & b.shown()


def test_what_is_being_read_is_not_reported_as_covered_by_the_tether(bench):
    b = bench()
    b.at = QPoint(320, 380)
    big = Target("panel", (100, 200, 500, 300), "Notes", app="demo")
    b.on(big)
    b.run(90)
    boxes = b.reticle.boxes()
    covered = sum(w * h for _, _, w, h in boxes)
    assert "Tether" in b.shown() and covered < 0.12 * 500 * 300


def test_less_motion_is_a_still_ring_and_a_name_at_once(bench):
    b = bench(motion=False)
    b.on(BUTTON)
    assert b.shown() == {"Dot", "Ring", "Edge", "Tag"} and b.reticle.tag.shown == "[BTN] Save"
    before = [piece.geometry() for piece in b.reticle.pieces()]
    b.run(30)
    assert before == [piece.geometry() for piece in b.reticle.pieces()]
    b.at = QPoint(340, 300)
    b.run()
    assert b.reticle.follower.at == (340, 300)


def test_motion_can_be_turned_off_in_the_middle_of_a_lock(bench):
    b = bench()
    b.on(BUTTON)
    b.run(4)
    b.reticle.set_motion(False)
    assert b.shown() == {"Dot", "Ring", "Edge", "Tag"}
    b.reticle.set_motion(True)
    b.run(60)
    assert {"Corner", "Tag"} <= b.shown() and "Edge" not in b.shown()


def test_with_a_finger_only_what_was_tapped_is_marked(bench):
    b = bench()
    b.run(2)
    assert b.reticle._timer.interval() == 16  # 62.5 a second
    b.cursor.finger = True
    b.at = QPoint(520, 505)
    b.run()
    assert b.shown() == set() and b.reticle._timer.interval() == 50
    b.on(WORD)
    b.run()
    assert b.reticle._timer.interval() == 16
    b.run(60)
    assert b.shown() == {"Corner", "Tether", "Tag"} and b.reticle._timer.interval() == 50
    b.cursor.finger = False
    b.run()
    assert {"Dot", "Ring"} <= b.shown()


def test_the_pointer_is_not_hidden_when_nothing_stands_in_for_it(bench):
    assert bench().cursor.hidden
    assert not bench(touch="on").cursor.hidden


def test_nothing_is_done_at_rest(bench):
    b = bench()
    b.on(BUTTON)
    b.run(120)
    calls = []
    b.reticle._place = lambda now: calls.append(now)
    b.run(60)
    assert calls == []


def test_nothing_is_left_behind(bench):
    b = bench()
    b.on(BUTTON)
    b.run(12)
    b.reticle.stop()
    assert not b.reticle._timer.isActive() and not b.cursor.hidden and not b.reticle.boxes()
    assert not any(piece.isVisible() for piece in b.reticle.pieces())


def test_the_number_of_ghosts_is_a_setting(bench):
    assert len(bench(timing=Timing(ghosts=0)).reticle.ghosts) == 0
    assert len(bench(timing=Timing(ghosts=8)).reticle.ghosts) == 8


def test_the_ring_goes_where_the_keyboard_is_and_back_to_the_pointer(bench):
    b = bench()
    b.run(3)
    b.reticle.show_focus(Focus(WORD, True, keyboard=True))
    b.run(90)
    assert b.reticle.follower.at == (530, 509) and b.reticle._at.x() == 300  # the dot stays: a click lands there
    assert {"Corner", "Tag"} <= b.shown()
    b.at = QPoint(301, 300)
    b.run(90)
    assert b.reticle.follower.at == (301, 300)


def test_the_ring_steps_back_for_reading_and_returns_with_the_pointer(bench):
    b = bench()
    b.on(BUTTON)
    b.run(40)
    assert b.reticle.calm == 1.0
    b.run(60)
    assert b.reticle.calm == b.reticle.timing.calm
    b.at = QPoint(302, 300)
    b.run()
    assert b.reticle.calm == 1.0
    b.run(120)
    b.reticle.set_state("act")
    b.run()
    assert b.reticle.calm == 1.0


def test_one_message_tells_of_a_move(bench):
    b, told = bench(), []
    b.run(2)
    b.reticle.moved.connect(lambda x, y: told.append(("moved", b.reticle.dot.x())))
    b.reticle.placed.connect(lambda: told.append("placed"))
    b.at = QPoint(400, 300)
    b.run()
    assert told == [("moved", 387)]  # after the drawing: its boxes are already right


def test_a_curving_sweep_is_not_painted_anew_in_every_frame(bench):
    import math
    b, seen = bench(), set()
    for frame in range(120):
        b.at = QPoint(round(800 + 400 * math.cos(frame / 12)), round(500 + 300 * math.sin(frame / 12)))
        b.run()
        seen.add(b.reticle.follower.fringe())
    assert len(seen) <= 17


def test_when_nobody_is_there_the_pointer_is_looked_for_less(bench):
    b = bench()
    b.run(2)
    b.now += 61_000
    b.run(2)
    assert b.reticle._timer.interval() == 50
    b.at = QPoint(310, 300)
    b.run()
    assert b.reticle._timer.interval() == 16


def test_the_tag_stays_near_the_reticle_in_something_tall(bench):
    b = bench()
    b.at = QPoint(300, 500)
    b.on(Target("window", (10, 10, 600, 560), "Notes", app="demo"))
    b.run(90)
    assert 0 < 500 - b.reticle.tag.geometry().bottom() < 60


def test_it_snaps_to_what_moves_in_a_video_and_lets_go(bench):
    """On to a car, along with it, off it: each of these is seen on the reticle itself."""
    one = bench()
    video = Target("image", (0, 0, 780, 780), "Video", app="demo")
    one.on(video)
    one.run(30)
    corner = one.reticle.corners[0]
    far = corner.x()
    one.reticle.ride(7, QRectF(260, 280, 90, 50), "7 white car")
    one.run(30)
    assert corner.x() > far + 200 and one.reticle.tag.words == "7 white car" and one.reticle.locked
    one.on(video)                                               # the senses still see the video there
    one.reticle.ride(7, QRectF(300, 280, 90, 50), "7 white car")
    one.run(30)
    assert abs(corner.x() - 300) < 20 and one.reticle.tag.words == "7 white car"
    one.reticle.ride(None)
    one.run(30)
    assert abs(corner.x() - far) < 4 and one.reticle.tag.words == "Video"
    one.reticle.ride(8, QRectF(260, 280, 90, 50), "8 bus")
    one.reticle.show_focus(Focus(None))                          # one of her own windows is there now
    one.run(5)
    assert "Corner" not in one.shown()


def test_over_a_video_the_ring_stays_easy_to_see(bench):
    one = bench()
    screen = one.app.primaryScreen().geometry()
    one.on(Target("image", (0, 0, screen.width(), screen.height()), "Video", app="demo"))
    one.run(120)
    assert one.reticle.calm >= 0.75
    one.on(BUTTON)
    one.run(120)
    assert one.reticle.calm == one.reticle.timing.calm


def test_an_admin_prompt_gives_the_pointer_back_at_once_and_after_it_all_goes_on(bench):
    """Windows shows it on a desktop of its own: nothing can be drawn there, and there was no pointer at all."""
    bench = bench()
    reticle, told = bench.reticle, []
    reticle.elsewhere.connect(told.append)
    bench.run(10)
    assert bench.cursor.hidden and reticle.dot.isVisible()
    bench.cursor.elsewhere = True
    reticle.look_out()
    assert not bench.cursor.hidden and not any(piece.isVisible() for piece in reticle.pieces()) and told == [True]
    bench.on(BUTTON)           # one that was still on its way
    reticle.look_out()
    assert not bench.cursor.hidden and not any(piece.isVisible() for piece in reticle.pieces()) and told == [True]
    bench.cursor.elsewhere = False
    reticle.look_out()
    bench.run(10)
    assert bench.cursor.hidden and reticle.dot.isVisible() and told == [True, False]
    bench.cursor.elsewhere = True               # turned off during a prompt, it stays off after it
    reticle.look_out()
    reticle.stop()
    bench.cursor.elsewhere = False
    reticle.look_out()
    assert not bench.cursor.hidden and not reticle.dot.isVisible()


def test_the_corners_go_to_the_edge_of_her_own_windows_and_not_onto_them(bench):
    from PySide6.QtCore import QRectF
    bench = bench()
    reticle = bench.reticle
    wide = Target("image", (100, 200, 600, 400), label="photo")
    window = QRectF(560, 100, 230, 300)                 # over the picture's upper right corner
    bench.on(wide)
    reticle.keep_off([window])
    bench.run(60)
    spots = [QRectF(corner.geometry()) for corner in reticle.corners]
    assert not any(window.intersects(spot) for spot in spots)
    upper = next(c for c in reticle.corners if c.right and not c.bottom)
    lower = next(c for c in reticle.corners if c.right and c.bottom)
    assert upper.geometry().right() < 560 and lower.geometry().right() > 690        # the lower one is free, and stays
    reticle.keep_off([])
    bench.run(10)
    assert upper.geometry().right() > 690
