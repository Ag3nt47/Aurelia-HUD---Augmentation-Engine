"""Holograms on the HUD: opened, turned, taken apart and coloured by word, and what runs as a net that keeps itself up to date."""

import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from aurelia.hud.features.hologram import AGAIN_S, KEPT_S, NO_SOLVER
from aurelia.hud.holo_view import ModelView, NetView, heat
from aurelia.mind import commands, mesh
from aurelia.sense import files, twin
from aurelia.sense.snap import Target
from aurelia.sense.watch import Focus
from aurelia.sense.twin import Net, Node
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures
from test_mind_mesh import ball, box, obj, stl

MODEL, SYSTEM = "aurelia-hologram-model", "aurelia-hologram-system"


@pytest.fixture
def hud(helper, tmp_path, monkeypatch):  # noqa: F811 - the assistant of the other tests, with what plugs in switched on as when the program starts
    monkeypatch.setattr(files, "_folders", lambda: [tmp_path])
    monkeypatch.setattr(files, "open_folders", lambda: [])
    helper.guide.keep = lambda *_: None
    helper.features.start()
    obj(tmp_path / "gear.obj", Housing=box((4, 4, 4)), Shaft=box((1, 1, 9), (1.5, 1.5, -2)), Lid=box((4, 4, 1), (0, 0, 5)))
    return helper


def is_open(helper, story):
    there = helper.manager.stories.get(story)
    return there is not None and there.state == "open"


def view(helper, story=MODEL):
    return helper.manager.stories[story].frames["view"].content


def tell(app, hud, words):  # noqa: F811
    """Something is typed, and she answers."""
    before = len(hud.said)
    hud.hear(words, typed=True)
    assert until(app, lambda: len(hud.said) > before), words
    return hud.said[-1]


def opened(app, hud, words="show me the model gear.obj"):  # noqa: F811
    told = tell(app, hud, words)
    assert until(app, lambda: is_open(hud, MODEL)), told
    return told


def at(window, **more):
    return Focus(Target("window", (0, 0, 800, 600), window=window, **more), locked=True)


def mouse(shown, kind, at, down=True):
    left = Qt.MouseButton.LeftButton
    QApplication.sendEvent(shown, QMouseEvent(kind, at, shown.mapToGlobal(at), left if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton, left if down else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def test_a_model_by_word_says_what_it_is(app, hud):  # noqa: F811
    told = opened(app, hud)
    assert "gear. 4 by 4 by 9" in told and "36 triangles, 3 parts, closed, 89 cubic units" in told and not hud.brain.heard
    shown = view(hud)
    assert isinstance(shown, ModelView) and hud.manager.stories[MODEL].scene.windows[0].slot == "secondary_right" and hud.manager.stories[MODEL].scene.ttl_seconds is None
    assert hud.features.all["hologram"].up["model"].stands.mesh.points is None              # only what is drawn is kept
    assert "4 by 4 by 9" in tell(app, hud, "how big is it")


@pytest.mark.parametrize("words", ["show me gear.obj in 3d", "open the 3d model gear", "show me the mesh Gear.OBJ", "please load gear.obj"])
def test_it_is_asked_for_in_many_ways(app, hud, words):  # noqa: F811
    assert opened(app, hud, words).startswith("gear.")


def test_this_model_is_the_one_they_are_at(app, hud, tmp_path):  # noqa: F811
    assert "Rest on a model's file" in tell(app, hud, "show me this model") and not is_open(hud, MODEL)
    stl(tmp_path / "cup.stl", ball(12, 6))
    hud._on = at("cup.stl - Slicer")
    assert opened(app, hud, "show me this model").startswith("cup.")
    hud._on = at("cup.stl - Slicer", private=True)
    assert "private" in tell(app, hud, "show me this model")


def test_what_cannot_be_shown_is_told(app, hud, tmp_path):  # noqa: F811
    (tmp_path / "broken.stl").write_bytes(b"\0" * 90)
    for words, says in (("show me the model broken.stl", "."), ("show me the model lost.stl", "no model"), (r"show me \\server\share\x.stl", "another computer")):
        assert says in tell(app, hud, words) and not is_open(hud, MODEL)


def test_it_turns_and_rests(app, hud):  # noqa: F811
    opened(app, hud)
    shown, pose = view(hud), hud.features.all["hologram"].up["model"].stands.pose
    pose.motion = True
    hud.hear("stop turning", typed=True)
    assert until(app, lambda: not shown.clock.isActive()) and not pose.turning                  # at rest there is no clock
    hud.hear("turn it", typed=True)
    assert until(app, lambda: shown.clock.isActive())
    before = pose.turn
    assert until(app, lambda: pose.turn != before) and shown.clock.interval() >= 40
    hud.features.tick(True)                             # a game in front: nothing is drawn
    assert not shown.clock.isActive()
    hud.features.tick(False)
    assert shown.clock.isActive()
    pose.until = time.monotonic() - 1
    assert until(app, lambda: not shown.clock.isActive() and not pose.turning)
    pose.turning = True
    shown.wake()
    shown.hide()
    assert not shown.clock.isActive()
    shown.show()
    hud.hear("show it from above", typed=True)
    assert until(app, lambda: pose.want is None and pose.tilt > 1.4 and not shown.clock.isActive())


def test_the_hand_turns_it_and_the_wheel_brings_it_nearer(app, hud):  # noqa: F811
    opened(app, hud)
    shown, pose = view(hud), hud.features.all["hologram"].up["model"].stands.pose
    middle = shown.room.center()
    turn, tilt = pose.turn, pose.tilt
    mouse(shown, QEvent.Type.MouseButtonPress, middle)
    for step in range(1, 6):
        mouse(shown, QEvent.Type.MouseMove, middle + QPointF(step * 10, step * 6))
    mouse(shown, QEvent.Type.MouseButtonRelease, middle + QPointF(50, 30), down=False)
    assert abs((pose.turn - turn) % 6.2832) > 0.3 and pose.tilt > tilt and not pose.turning and not pose.picked
    wheel = lambda way: QApplication.sendEvent(shown, QWheelEvent(middle, shown.mapToGlobal(middle), QPoint(), QPoint(0, way), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))       # noqa: E731
    wheel(240)
    assert 1.2 < pose.zoom < 1.5
    for _ in range(80):
        wheel(120)
    assert pose.zoom == 8.0
    mouse(shown, QEvent.Type.MouseButtonDblClick, middle)
    assert pose.zoom == 1.0


def test_a_click_picks_a_part_and_its_facts_stand_beside_it(app, hud):  # noqa: F811
    opened(app, hud)
    shown, pose = view(hud), hud.features.all["hologram"].up["model"].stands.pose
    pose.turning = False
    tell(app, hud, "explode it")
    pose.apart = 1.0
    shown.grab()
    told = []
    beside = shown._beside
    shown._beside = lambda painter, at, title, rows, tone: told.append((title, dict(rows))) or beside(painter, at, title, rows, tone)
    at = shown._to_room(shown._picture[1].middles[2])
    mouse(shown, QEvent.Type.MouseButtonPress, at)
    mouse(shown, QEvent.Type.MouseButtonRelease, at, down=False)
    shown.grab()
    assert pose.picked == "Lid" and told[-1][0] == "Lid" and told[-1][1]["Volume"] == "16 cubic units"
    mouse(shown, QEvent.Type.MouseButtonPress, at)
    mouse(shown, QEvent.Type.MouseButtonRelease, at, down=False)
    assert not pose.picked
    assert "Shaft" in tell(app, hud, "highlight the shaft") and pose.picked == "Shaft"


def test_taken_apart_and_put_together(app, hud, tmp_path):  # noqa: F811
    opened(app, hud)
    pose = hud.features.all["hologram"].up["model"].stands.pose
    assert tell(app, hud, "take it apart") == "3 parts." and until(app, lambda: pose.apart == 1.0)
    hud.hear("put it back together", typed=True)
    assert until(app, lambda: pose.apart == 0.0)
    stl(tmp_path / "cup.stl", ball(12, 6))
    opened(app, hud, "show me cup.stl")
    assert "one piece" in tell(app, hud, "explode it")


def test_temperatures_are_never_made_up(app, hud, tmp_path):  # noqa: F811
    opened(app, hud)
    stands = hud.features.all["hologram"].up["model"].stands
    told = tell(app, hud, "put the temperatures on it")
    assert "I have no temperatures" in told and "gear.csv" in told and stands.span() is None
    (tmp_path / "gear.csv").write_text("part,temperature\nHousing,41\nShaft,88\n")
    told = tell(app, hud, "put the temperatures on it")
    assert told == "Temperature from gear.csv: from 41 °C at Housing to 88 °C at Shaft." and stands.span() == (41, 88)
    assert any("1 part has none" in line for line in view(hud).lines())
    assert tell(app, hud, "the lid is at 95 degrees") and stands.span() == (41, 95)
    colours, _ = view(hud)._colours()
    assert colours.shape == (3, 3) and tuple(colours[2]) == pytest.approx(heat(1, 0, 1))
    view(hud).grab()
    hud.hear("take the temperatures off", typed=True)
    assert until(app, lambda: stands.span() is None)


@pytest.mark.parametrize("words", ["stress test it", "run a stress test on it", "how much can it hold", "will it break", "simulate the airflow"])
def test_there_is_no_pretend_stress_test(app, hud, words):  # noqa: F811
    opened(app, hud)
    assert tell(app, hud, words) == NO_SOLVER


@pytest.mark.parametrize("words", ["turn it", "explode it", "how big is it", "stress test it", "what has failed", "show me the weather", "the meeting is at 5", "turn on dark mode", "open the report", "show me the news", "show me my calendar"])
def test_with_nothing_up_the_words_are_left_to_others(app, hud, words):  # noqa: F811
    claimed = hud.features.understand(words)
    assert claimed is None or not claimed.name.startswith("hologram")


def test_with_a_model_up_other_words_are_still_left_alone(app, hud):  # noqa: F811
    opened(app, hud)
    for words in ("the meeting is at 5", "show me the weather", "set the volume to 30", "where is Lisbon", "tell me about the moon", "turn it off"):
        claimed = hud.features.understand(words)
        assert claimed is None or not claimed.name.startswith("hologram"), words
    hud.features.all["hologram"].up["model"].touched -= 1000
    hud._under_pointer = lambda: ""                                     # wherever the pointer of this computer is
    assert hud.features.understand("how big is it") is None             # the talk is on something else by now


def test_closed_it_can_come_back_and_then_its_memory_is_free(app, hud):  # noqa: F811
    opened(app, hud)
    holo = hud.features.all["hologram"]
    hud.hear("explode it", typed=True)
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, MODEL))
    hud.hear("bring it back", typed=True)
    assert until(app, lambda: is_open(hud, MODEL)) and isinstance(view(hud), ModelView) and holo.up["model"].stands.pose.want_apart == 1.0
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, MODEL))
    now = time.monotonic()
    holo.tick(now)
    holo.tick(now + KEPT_S / 2)
    assert "model" in holo.up
    holo.tick(now + KEPT_S + 1)
    assert "model" not in holo.up and MODEL not in hud.manager.makers


def test_switched_off_all_of_it_is_gone(app, hud):  # noqa: F811
    opened(app, hud)
    hud.hear("turn off holograms", typed=True)
    assert until(app, lambda: not is_open(hud, MODEL)) and not hud.features.all["hologram"].up and not hud.manager.makers
    assert hud.features.understand("show me this model") is None


# -- for a model that thinks ---------------------------------------------------------------------------------------------
def test_the_tool(app, hud):  # noqa: F811
    call = hud.features.all["hologram"].call
    assert not call({})[0] and not call({"show": "car"})[0] and not call({"do": "turn"})[0] and call({"show": "model", "path": "lost"}) == (False, "I find no model “lost”. There are gear.obj.")
    good, told = call({"show": "model", "path": "gear", "do": "values", "values": {"Lid": 71.5, "shaft": "40 °C"}, "measure": "temperature", "unit": "°C", "source": "from the log"})
    assert good and "Parts: Housing, Shaft, Lid" in told and "from 40 °C at Shaft to 71.5 °C at Lid" in told and until(app, lambda: is_open(hud, MODEL))
    stands = hud.features.all["hologram"].up["model"].stands
    assert not call({"do": "values", "values": {"Lid": 1, "door": 2}})[0] and stands.span() == (40, 71.5)          # all or none
    assert not call({"do": "values", "values": {"Lid": "hot"}})[0] and not call({"do": "dance"})[0] and not call({"do": "pick", "name": "door"})[0]
    assert call({"do": "pick", "name": "lid"})[0] and stands.pose.picked == "Lid" and call({"do": "apart"}) == (True, "3 parts.")
    assert hud.features.offers()["hologram"].unasked is False and "gear" in hud.features.all["hologram"].context()


# -- what runs -----------------------------------------------------------------------------------------------------------------
def machine(*failing):
    names = ["web", "db", "cache"]
    nodes = [Node("computer", "This computer", "computer")] + [Node(name, name, "container", "fail" if name in failing else "ok", [("State", "x"), ("Ports", "80")], why="ended with error 1" if name in failing else "") for name in names]
    return Net("This computer", nodes, [("computer", name, "") for name in names] + [("web", "db", "waits for")])


def test_my_system_stands_as_a_net_and_a_node_tells_its_facts(app, hud, monkeypatch):  # noqa: F811
    monkeypatch.setattr(twin, "system", lambda **_: machine("cache"))
    assert tell(app, hud, "show me my system") == "3 containers. cache: ended with error 1." and until(app, lambda: is_open(hud, SYSTEM))
    shown = view(hud, SYSTEM)
    holo = hud.features.all["hologram"]
    pose = holo.up["system"].stands.pose
    assert isinstance(shown, NetView)
    shown.grab()
    x, y, *_ = shown.spots["web"]
    mouse(shown, QEvent.Type.MouseButtonPress, QPointF(x, y))
    mouse(shown, QEvent.Type.MouseButtonRelease, QPointF(x, y), down=False)
    told = []
    shown._beside = lambda painter, at, title, rows, tone: told.append((title, dict(rows)))
    shown.grab()
    assert pose.picked == "web" and told[-1] == ("web", {"State": "x", "Ports": "80", "Connected": "waits for db"})
    assert tell(app, hud, "what has failed") == "cache: ended with error 1." and pose.picked == "cache"
    pose.motion = True
    shown.wake()
    assert shown.clock.isActive() and shown.clock.interval() >= 100     # what fails pulses, slowly
    holo.up["system"].stands.net = machine()
    shown.wake()
    assert not shown.clock.isActive() and tell(app, hud, "what has failed") == "Nothing has failed."


def test_a_net_that_is_up_is_read_again_and_a_new_fault_is_one_line(app, hud, monkeypatch):  # noqa: F811
    now, reads = [machine()], []
    monkeypatch.setattr(twin, "system", lambda **_: reads.append(1) or now[0])
    assert tell(app, hud, "show me my containers").endswith("None has failed.") and until(app, lambda: is_open(hud, SYSTEM))
    holo, noted = hud.features.all["hologram"], []
    holo.note = lambda sentence, *_, **__: noted.append(sentence)
    places = holo.up["system"].stands.places
    clock = time.monotonic()
    holo.tick(clock + 1)
    assert len(reads) == 1
    now[0] = machine("db")
    holo.tick(clock + AGAIN_S + 1)
    holo.tick(clock + AGAIN_S + 1)                      # one at a time
    assert until(app, lambda: noted) and noted == ["db: ended with error 1."] and len(reads) == 2 and holo.up["system"].stands.places == places
    holo.tick(clock + 2 * AGAIN_S + 2)
    assert until(app, lambda: not holo._reading) and len(noted) == 1        # told once
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, SYSTEM))
    holo.tick(clock + 9 * AGAIN_S)
    assert len(reads) == 3                              # nothing is read when none is up


def test_my_branches(app, hud, monkeypatch, tmp_path):  # noqa: F811
    asked = []
    net = Net("engine", [Node("branch:main", "main", "main"), Node("branch:fuel", "fuel", "branch", facts=[("Against main", "3 ahead")])], [("branch:main", "branch:fuel", "")])
    monkeypatch.setattr(twin, "branches", lambda folder, **_: asked.append(folder) or net)
    monkeypatch.setattr(twin, "repository_in_front", lambda window, pid, folders=(): (tmp_path, "") if "engine" in window else (None, ""))
    assert "no repository in front" in tell(app, hud, "show my branches")
    hud._on, hud.beneath = None, at("a.py - engine - Editor").target        # typed into her own bar: what lies under it counts
    assert tell(app, hud, "show my branches") == "engine: 2 branches, 1 not merged." and asked == [tmp_path] and until(app, lambda: is_open(hud, "aurelia-hologram-branches"))
    assert "3 ahead" in tell(app, hud, "where is fuel")
    hud.beneath = at("a.py - engine - Editor", private=True).target
    assert "private" in tell(app, hud, "show my branches")


def test_a_picture_that_takes_too_long_is_followed_by_a_coarser_one(app, hud):  # noqa: F811
    opened(app, hud)
    shown = view(hud)
    shown.took_ms = 30.0
    for _ in range(20):
        shown._measured()
    assert shown.detail == pytest.approx(0.3)
    shown.took_ms = 1.0
    for _ in range(40):
        shown._measured()
    assert shown.detail == 1.0


@pytest.mark.parametrize("words, end", [("show me my system", "switch"), ("show me my system", "close"), ("show me the model gear.obj", "switch")])
def test_switched_off_while_it_reads_nothing_comes_up(app, hud, monkeypatch, words, end):  # noqa: F811
    holo, asked, go, load = hud.features.all["hologram"], threading.Event(), threading.Event(), mesh.load

    def slow(give):
        def run(*given, **_):
            asked.set()
            go.wait(10)
            return give(*given)
        return run
    monkeypatch.setattr(twin, "system", slow(lambda *_: machine("db")))
    monkeypatch.setattr(mesh, "load", slow(load))
    hud.hear(words, typed=True)
    assert asked.wait(5)
    hud.features.switch("hologram", False) if end == "switch" else hud.features.close()
    go.set()
    assert until(app, lambda: not any(thread.name == "aurelia-hologram" for thread in threading.enumerate()))
    app.processEvents()
    assert not holo.up and not hud.manager.makers and not any(name.startswith("aurelia-hologram") for name in hud.manager.stories)
    assert holo.call({"show": "system"}) == (False, "Holograms are switched off.")


def test_open_with_the_name_of_a_node_starts_the_program(app, hud, monkeypatch):  # noqa: F811
    names = ("chrome", "spotify")
    monkeypatch.setattr(twin, "system", lambda **_: Net("This computer", [Node(name, name, "program") for name in names]))
    phrases = ("open chrome", "open the chrome", "bring up chrome", "load spotify", "pull up spotify", "open spotify")
    before = [commands._understand(words) for words in phrases]
    tell(app, hud, "show me my system")
    assert until(app, lambda: is_open(hud, SYSTEM))
    assert [commands._understand(words) for words in phrases] == before and before[0].name == "start"
    assert commands._understand("highlight chrome").name == commands._understand("show me the spotify").name == "hologram.pick"


def test_the_turn_button_too_comes_to_rest(app, hud):  # noqa: F811
    opened(app, hud)
    shown, pose = view(hud), hud.features.all["hologram"].up["model"].stands.pose
    pose.turning = False
    shown.press("turn")
    assert pose.turning and 0 < pose.until - time.monotonic() <= 600 + 0.001


def test_one_whose_memory_is_free_is_not_brought_back_empty(app, hud):  # noqa: F811
    opened(app, hud)
    holo = hud.features.all["hologram"]
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, MODEL)) and hud.features.understand("bring it back") is not None
    now = time.monotonic()
    holo.tick(now)
    holo.tick(now + KEPT_S + 1)
    assert hud.features.understand("bring it back") is None
