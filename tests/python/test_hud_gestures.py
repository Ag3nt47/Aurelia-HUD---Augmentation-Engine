"""Her windows by hand: when the camera may be on, what each gesture does, and what none of them can."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPointF, QRect

from aurelia.control.operator import Ask
from aurelia.hud import carry as carrying
from aurelia.hud.carry import beyond
from aurelia.hud.features import Features
from aurelia.hud.features import gestures as feature
from aurelia.hud.features.gestures import VIEW, HandGestures
from aurelia.mind import commands
from aurelia.mind.commands import understand
from aurelia.mind.gestures import Event, State
from aurelia.spatial import rails
from aurelia.spatial.storyteller import Story
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

SCREEN, NEXT = QRect(0, 0, 1920, 1080), QRect(1920, 0, 1920, 1080)


class Camera:
    """In place of the process with the camera."""
    made: list = []

    def __init__(self, folder, told):
        self.folder, self.told, self.on, self.stopped = folder, told, False, False
        Camera.made.append(self)

    def start(self):
        self.on = True

    def stop(self):
        self.stopped = True


@pytest.fixture
def room(helper, monkeypatch):
    """She, with the feature switched on, a camera made of nothing, and one large screen."""
    Camera.made = []
    kept = {}
    helper.guide.keep = kept.__setitem__
    helper.manager._screen = SCREEN
    helper.manager._pointer = lambda: QPointF(960, 540).toPoint()
    helper.manager.room = lambda: ([], [])
    helper.features.close()
    helper.features = Features(helper, classes=[HandGestures])
    commands.also = helper.features.understand
    helper.research.abilities = SimpleNamespace(has=lambda key: True, folder=lambda key: Path("nowhere"), getting={}, want=lambda key: True)
    one = helper.features["gestures"]
    one.watches = Camera
    helper.features.start()
    helper.kept, helper.one = kept, one
    yield helper
    for piece in (one._mark, one._ring):
        if piece is not None:
            piece.hide()


def table(helper, name, rows=24, wish="right"):
    slot = {"left": "primary_left", "right": "secondary_right"}[wish]
    story = Story(name, name, ttl_seconds=200).card("win", "table", name, {"columns": ["what", "value"], "rows": [[f"line {n}", f"value {n}"] for n in range(rows)]}, slot=slot)
    assert helper.manager.handle(story.build(), narrate=False)
    return helper.manager.stories[name].frames["win"]


def turn_on(helper):
    helper.hear("turn on hand gestures", typed=True)
    Camera.made[-1].told(("camera", "on"))
    return helper.one


def card(helper, name, rows=3, wish="left"):
    slot = {"left": "primary_left", "right": "secondary_right"}[wish]
    story = Story(name, name, ttl_seconds=200).entity("win", name, "generic", name, {f"Line {n}": f"value {n}" for n in range(rows)}, slot=slot)
    assert helper.manager.handle(story.build(), narrate=False)
    return helper.manager.stories[name].frames["win"]


def spot(x, y, screen=SCREEN):
    """Where a hand is in the camera's picture when it is there on the screen."""
    left, top, right, bottom = VIEW
    return left + (x - screen.left()) / screen.width() * (right - left), top + (y - screen.top()) / screen.height() * (bottom - top)


def do(helper, kind, x=0.0, y=0.0, way="", state=None):
    at = spot(x, y)
    Camera.made[-1].told(("hands", state or State(1, *at, pinch=1.0, holds=kind in ("grab", "drag")), [Event(kind, *at, way)]))


def middle(frame):
    return frame.geometry().center().x(), frame.geometry().center().y()


# -- the camera
def test_the_camera_is_off_until_it_is_switched_on_in_writing(room):
    assert not room.one.on and Camera.made == []
    room.hear("turn on hand gestures", typed=False)                 # a voice on the radio opens no camera
    assert not room.one.on and Camera.made == [] and "type it" in room.said[-1]
    turn_on(room)
    assert room.one.on and Camera.made[0].on and room.kept == {"feature_gestures": True} and "mark" in room.said[-1]


def test_the_mark_stands_from_before_the_camera_is_on_until_it_has_been_let_go(app, room):
    room.hear("turn on hand gestures", typed=True)
    one, camera = room.one, Camera.made[-1]
    assert one._mark.isVisible() and one._mark in room.features.pieces()
    assert one._mark.geometry().bottom() < rails.EDGE               # above her columns, so that nothing of hers goes over it
    assert not one._mark.grab().isNull()
    camera.told(("camera", "on"))
    assert one._mark.isVisible() and "camera is on only for that" in room.features.context()[0]
    room.hear("turn off hand gestures", typed=False)                # taking it away may be said by anyone
    assert camera.stopped and one._mark.isVisible()                 # asked to go, and not gone yet
    camera.told(("camera", "gone"))
    assert not one._mark.isVisible() and room.features.pieces() == []


@pytest.mark.parametrize("name, value", [("ignoring", True), ("prompted", True), ("aside", 7), ("_away", True), ("on_call", ["Meeting"])])
def test_the_camera_is_let_go_in_every_quiet_state_and_comes_back(room, name, value):
    one = turn_on(room)
    was = getattr(room, name)
    setattr(room, name, value)
    room.changed.emit()                                             # at once, not at the next slow tick
    assert Camera.made[0].stopped and one.watching is None
    frame = card(room, "note")
    before = frame.geometry()
    do(room, "grab", *middle(frame))                                # what was on its way when she was told not to look
    do(room, "drag", 900, 500)
    assert frame.geometry() == before
    Camera.made[0].told(("camera", "gone"))
    assert not one._mark.isVisible()
    one._look()
    assert len(Camera.made) == 1                                    # still quiet, still off
    setattr(room, name, was)
    one.tick(0.0)
    assert len(Camera.made) == 2 and Camera.made[1].on and one._mark.isVisible()


def test_what_an_earlier_run_of_the_camera_still_says_does_not_count(room):
    one = turn_on(room)
    room.hear("turn off hand gestures", typed=True)
    turn_on(room)
    Camera.made[0].told(("camera", "gone"))
    assert one._mark.isVisible()                                    # the second one is on


def test_without_a_camera_she_says_so_once_in_a_line_and_shows_no_mark(room):
    room.hear("turn on hand gestures", typed=True)
    one, notes = room.one, []
    one.note = lambda sentence, tag="", offer=None: notes.append(sentence)
    for _ in range(3):
        Camera.made[-1].told(("camera", "none"))
    assert len(notes) == 1 and "no picture from a camera" in notes[0] and not one._mark.isVisible()
    Camera.made[-1].told(("camera", "trying"))
    assert one._mark.isVisible()                                    # it may be on from here
    Camera.made[-1].told(("camera", "none"))
    assert len(notes) == 1 and not one._mark.isVisible()
    Camera.made[-1].told(("camera", "unready"))
    assert len(notes) == 2 and Camera.made[-1].stopped
    one.tick(0.0)
    assert len(Camera.made) == 1                                    # not started over and over


def test_the_networks_are_fetched_first_and_only_if_she_may(room):
    have, asked, notes = [], [], []
    room.research.abilities = SimpleNamespace(has=lambda key: bool(have), folder=lambda key: Path("nowhere"), getting={}, want=lambda key: asked.append(key))
    room.one.note = lambda sentence, tag="", offer=None: notes.append(sentence)
    room.hear("turn on hand gestures", typed=True)
    room.one.tick(0.0)
    assert Camera.made == [] and set(asked) == {"hands"} and len(notes) == 1 and "may not fetch" in notes[0] and not room.one._mark.isVisible()
    have.append(1)
    room.one.tick(0.0)
    assert Camera.made[0].on
    order = understand("get the hand tracker")
    assert order.name == "get_ability"
    from aurelia.mind.abilities import Abilities
    assert Abilities().match(order.text).key == "hands"


# -- what each gesture does
def test_a_window_is_taken_carried_and_stays_where_it_is_put(room):
    turn_on(room)
    frame = card(room, "note")
    x, y = middle(frame)
    was = frame.pos()
    do(room, "grab", x + 30, y)                                     # beside its middle: it does not jump there
    assert frame.pos() == was
    do(room, "drag", x + 630, y + 200)
    assert (frame.x() - was.x(), frame.y() - was.y()) == (pytest.approx(600, abs=2), pytest.approx(200, abs=2))
    do(room, "drag", 9000, 9000)
    assert SCREEN.contains(frame.geometry())                        # never lost beyond the screen
    do(room, "drag", 960, 500)
    do(room, "drop", 960, 500)
    left = frame.geometry()
    assert frame.by_hand
    room.manager.tidy()
    assert frame.geometry() == left


def test_put_down_at_an_edge_it_takes_its_place_in_the_column_there(room):
    turn_on(room)
    frame = card(room, "note")
    assert frame.x() < 900
    do(room, "grab", *middle(frame))
    do(room, "drag", 1750, 700)
    do(room, "drop", 1750, 700)
    column = rails.strip(SCREEN.getRect(), "right")
    assert not frame.by_hand and frame.geometry().getRect()[:3] == (column[0], column[1], column[2])


def test_a_hand_far_from_her_windows_takes_nothing_and_shows_nothing(room):
    one = turn_on(room)
    frame = card(room, "note")
    before = frame.geometry()
    for kind, x in (("grab", 960), ("drag", 1200), ("throw", 1500)):
        do(room, kind, x, 900, "right" if kind == "throw" else "")
    assert frame.geometry() == before and one.carry.held is None and not one._ring.isVisible()
    x, y = middle(frame)
    do(room, "none", x, y)
    assert one._ring.isVisible() and not one._ring.grab().isNull()  # near one of them the ring says which spot is meant
    Camera.made[-1].told(("hands", State(), []))
    assert not one._ring.isVisible()


def test_a_flick_goes_to_the_edge_where_there_is_no_other_screen(room):
    turn_on(room)
    frame = card(room, "note")
    do(room, "grab", *middle(frame))
    do(room, "throw", 700, 300, "right")
    assert frame.x() == rails.strip(SCREEN.getRect(), "right")[0] and not frame.by_hand
    do(room, "grab", *middle(frame))
    do(room, "throw", 700, 300, "left")
    assert frame.x() == rails.EDGE


def test_a_flick_goes_to_the_next_screen_with_the_rest_of_its_storyline(room, monkeypatch):
    turn_on(room)
    monkeypatch.setattr(carrying, "screens", lambda: [SCREEN, NEXT])
    room.manager._screen_for = lambda point: NEXT if point.x() >= NEXT.left() else SCREEN
    story = Story("two", "two").entity("a", "a", "generic", "a", {"x": "1"}, slot="primary_left").entity("b", "b", "generic", "b", {"x": "2"}, slot="secondary_right")
    room.manager.handle(story.build(), narrate=False)
    frames = room.manager.stories["two"].frames
    other = card(room, "other")
    do(room, "grab", *middle(frames["b"]))
    do(room, "throw", 1000, 300, "right")
    assert all(NEXT.contains(frame.geometry()) for frame in frames.values()) and SCREEN.contains(other.geometry())
    assert frames["b"].x() == NEXT.left() + rails.EDGE              # it lands on the side it came from
    do(room, "none", 100, 100)
    assert room.one.carry.screen() in (SCREEN, NEXT)


def test_which_screen_lies_that_way():
    above, left = QRect(0, -1080, 1920, 1080), QRect(-1280, 100, 1280, 800)
    every = [SCREEN, NEXT, above, left]
    assert [beyond(SCREEN, way, every) for way in ("right", "left", "up", "down")] == [NEXT, left, above, None]


def test_a_palm_makes_her_windows_stay_and_a_second_one_lets_them_go(app, room):
    turn_on(room)
    manager, frame = room.manager, card(room, "note")
    room.speaker.say("A long sentence that nobody wants to hear.")
    do(room, "held", 960, 500)
    assert manager.frozen and manager.caption.tag == "HELD" and room.speaker.current is None
    story = manager.stories["note"]
    manager._expire(story)                                          # its time is up, its app takes it back, another comes
    manager.take_back("note")
    newer = card(room, "newer")
    assert story.state == "open" and frame.isVisible() and newer.isVisible()
    manager.close_window("newer", "win")                            # by the person's own hand it closes
    assert "newer" not in manager.stories or manager.stories["newer"].state == "resolved"
    do(room, "held", 960, 500)
    assert not manager.frozen and "note" not in manager.stories     # what was to go meanwhile goes now


def test_a_window_shown_again_while_all_stay_is_not_taken_away_afterwards(room):
    turn_on(room)
    card(room, "note")
    room.manager.freeze(True)
    room.manager.take_back("note")
    card(room, "note", rows=5)
    room.manager.freeze(False)
    assert room.manager.stories["note"].state == "open"


def test_a_palm_kept_up_puts_all_of_them_away_but_no_question(room):
    turn_on(room)
    for name in ("one", "two", "three"):
        card(room, name)
    given = []
    room._on_question(Ask(1, "Run a command", "medium", "it writes a file", "echo hi > x", ("Where: here",), "Cannot be undone.", "d", True), given.append)
    do(room, "held", 960, 500)
    do(room, "away", 960, 500)
    assert room.one.carry.windows() == [] and not room.manager.frozen
    assert room.asker.card is not None and given == []              # a gesture answers nothing, neither yes nor no


def test_an_empty_screen_makes_a_palm_mean_nothing(room):
    turn_on(room)
    do(room, "held", 960, 500)
    do(room, "away", 960, 500)
    assert not room.manager.frozen and room.manager.caption.tag != "HELD"


def test_two_hands_open_the_card_that_is_meant_to_all_it_holds_and_fold_it_again(room):
    turn_on(room)
    small, long = card(room, "small"), table(room, "long")
    before = long.geometry()
    assert long.content.reach() > 0                                 # it holds more than it shows
    do(room, "apart", 960, 500, state=State(2))                     # the newest, as nothing points at one
    assert long.height() > before.height() and long.content.reach() == 0 and SCREEN.contains(long.geometry())
    assert long.geometry().right() < SCREEN.width() * 0.45          # and the middle stays free
    room.manager.tidy()
    assert long.height() > before.height()
    do(room, "together", 960, 500, state=State(2))
    assert long.geometry() == before
    do(room, "together", 960, 500, state=State(2))
    assert long.rolled and long.height() == rails.TITLE and not small.rolled
    room.manager.tidy()
    assert long.rolled
    room.manager.unroll("long", "win")                              # a click on its title
    assert not long.rolled and long.geometry() == before
    do(room, "together", 960, 500, state=State(2))
    do(room, "apart", 960, 500, state=State(2))
    assert not long.rolled and long.geometry() == before


def test_opening_one_wide_closes_none_of_the_others(room):
    turn_on(room)
    others = [card(room, f"n{n}", rows=6, wish="right") for n in range(4)]
    long = table(room, "long", rows=60)
    room.one.carry.last = ("long", "win")
    assert room.one.carry.widen(("long", "win"))
    assert all(frame.isVisible() for frame in (*others, long))


def test_a_window_that_goes_while_it_is_held_breaks_nothing(room):
    one = turn_on(room)
    frame = card(room, "note")
    do(room, "grab", *middle(frame))
    room.manager.take_back("note")
    do(room, "drag", 900, 500)
    do(room, "drop", 900, 500)
    assert one.carry.held is None


def test_switched_off_while_holding_lets_go_and_leaves_nothing_behind(room):
    one = turn_on(room)
    frame = card(room, "note")
    do(room, "grab", *middle(frame))
    do(room, "drag", 900, 500)
    room.manager.freeze(True)
    room.hear("turn off gestures", typed=True)
    assert one.carry.held is None and not one._ring.isVisible() and not room.manager.frozen and not one._easing.isActive() and not one._thaw.isActive()
    do(room, "grab", *middle(frame))
    assert one.carry.held is None and room.features.context() == []


def test_with_motion_the_window_glides_after_the_hand(app, room):
    one = turn_on(room)
    frame = card(room, "note")
    room.manager.motion = True
    x, y = middle(frame)
    was = frame.x()
    do(room, "grab", x, y)
    do(room, "drag", x + 400, y)
    assert was <= frame.x() < was + 400
    assert until(app, lambda: abs(frame.x() - was - 400) <= 2 and not one._easing.isActive())      # it arrives, and the clock rests


def test_by_word(room):
    turn_on(room)
    room.hear("what gestures are there?", typed=False)
    assert "aurelia-gestures-help" in room.manager.stories
    room.hear("freeze the windows", typed=False)
    assert room.manager.frozen
    room.hear("unfreeze", typed=False)
    assert not room.manager.frozen
    room.hear("hold the windows", typed=False)
    room.clear_windows()
    assert not room.manager.frozen and room.one.carry.windows() == []
    room.hear("freeze the windows", typed=False)
    assert room.said[-1] == "None of my windows is up."


# -- what it cannot do
def test_no_gesture_reaches_a_program_or_the_mouse(room, monkeypatch):
    turn_on(room)
    frame = card(room, "note")
    touched = []
    for name in ("click", "scroll", "drag", "type_text", "press", "run", "write_file", "open", "focus"):
        monkeypatch.setattr(room.operator, name, lambda *a, name=name, **k: touched.append(name))
    for kind in ("grab", "drag", "drop", "grab", "throw", "apart", "together", "held", "away"):
        do(room, kind, *middle(frame), way="left" if kind == "throw" else "")
    assert touched == []
    for module in (feature, carrying):
        source = Path(module.__file__).read_text(encoding="utf-8")
        for word in ("operator", "SendInput", "xtest", "setPos(", "mouseClick", ".click()", "_answer", "key("):
            assert word not in source, (module.__name__, word)


def test_the_camera_module_is_asked_for_by_nothing_else():
    root = Path(feature.__file__).parents[2]
    users = [path.relative_to(root).as_posix() for path in root.rglob("*.py") if "sense.camera" in path.read_text(encoding="utf-8")]
    assert sorted(users) == ["hud/features/gestures.py", "sense/camera.py"]


@pytest.mark.skipif(sys.platform == "win32", reason="the made-up screens come from a file named behind a colon, and a Windows path has one itself")
def test_two_real_screens(tmp_path):
    """The same throw with Qt's own two screens, in a process of its own: this one has only one."""
    screens = {"synchronousWindowSystemEvents": True, "windowFrameMargins": False,
               "screens": [{"name": n, "x": x, "y": 0, "width": 1920, "height": 1080, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1} for n, x in (("one", 0), ("two", 1920))]}
    (tmp_path / "screens.json").write_text(json.dumps(screens))
    code = """
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication
app = QApplication([])
from aurelia.hud.carry import Carry, screens
from aurelia.spatial.journal import Journal
from aurelia.spatial.narrator import SilentVoice
from aurelia.spatial.scene_manager import SceneManager
from aurelia.spatial.storyteller import Story
assert len(screens()) == 2, screens()
m = SceneManager("aurelia", journal=Journal(enabled=False), voice=SilentVoice(), motion=False, pointer=lambda: QPoint(900, 500))
m.handle(Story("s", "s").entity("w", "w", "generic", "n", {"a": "b"}).build(), narrate=False)
f, c = m.stories["s"].frames["w"], Carry(m)
first = f.x()
print(first < 1920, c.throw(("s", "w"), "right"), f.x() >= 1920, c.throw(("s", "w"), "right"), f.x() >= 1920, c.throw(("s", "w"), "left"), f.x() < 1920)
m.shutdown()
"""
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parents[2],
                         env={**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={tmp_path / 'screens.json'}", "AURELIA_HOME": str(tmp_path)})
    assert ran.stdout.strip() == "True screen True edge True screen True", ran.stderr[-2000:]
