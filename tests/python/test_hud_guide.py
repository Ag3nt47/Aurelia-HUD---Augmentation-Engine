"""Cards that grow and change, the instruments, the updater and priority."""

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, QPointF, QRect, QRectF
from PySide6.QtWidgets import QApplication

from aurelia.hud import priority, update, update_helper
from aurelia.hud.cards import Cards, Written
from aurelia.hud.visor import Blip, Mark, Readings, Visor
from aurelia.mind import fetch
from aurelia.mind.braid import Braid
from aurelia.spatial.scene_manager import SceneManager
from aurelia.spatial.schema import accept
from aurelia.spatial.themes import AURELIA

PROGRAM = ('root = Scene("Costs", [a, b])\na = Window("a", "Money", EntityCard("generic", "Falcon", "", [EntityField("b", "Budget", "$1")]))\n'
           'b = Window("b", "Load", Stats([Stat("Processor", now.cpu, "%")]))\nnow = Query("computer", {}, {cpu: 0}, 2)\n')


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def until(app, done, seconds=8.0):
    ends = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < ends, "it took too long"
        app.processEvents()
        time.sleep(0.01)


# -- cards -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", [1, 2, 3, 7, 1000])
def test_text_is_read_out_of_json_that_is_still_arriving(step):
    given = {"title": "A \"quoted\" one", "ui": 'line\n\t\\ é ☃ 😀 "x": {[,', "more": {"ui": "not this"}, "list": ["ui", "x"]}
    for ascii_only in (True, False):
        text, written = json.dumps(given, ensure_ascii=ascii_only), Written()
        for at in range(0, len(text), step):
            written.feed(text[at:at + step])
        assert written.values["title"] == given["title"] and written.values["ui"] == given["ui"]
        assert "title" in written.whole and "ui" in written.whole


class Screen:
    def __init__(self):
        self.sent, self.gone, self.load = [], [], 10
        self.cards = Cards(self.sent.append, self.gone.append, {"computer": lambda _: {"cpu": self.load}})


def test_a_card_grows_while_it_is_written_and_is_one_card_at_the_end():
    s, body = Screen(), json.dumps({"title": "Costs", "ui": PROGRAM})
    seen = []
    for at in range(0, len(body), 9):
        s.cards.draft("t1", body[at:at + 9])
        seen.append(len(s.sent))
    assert seen[len(seen) * 3 // 4] >= 1, "nothing showed before the end"
    good, words = s.cards.show("Costs", PROGRAM, "", "t1")
    assert good and "card c1" in words
    assert {m["storyline_id"] for m in s.sent} == {"aurelia-card-1"}
    assert s.cards.title("aurelia-card-1") == "Costs" and not s.gone


def test_a_card_goes_by_itself_after_the_time_it_was_given_or_stays_until_closed():
    s, body = Screen(), json.dumps({"title": "Costs", "ui": PROGRAM})
    for at in range(0, len(body), 9):
        s.cards.draft("t1", body[at:at + 9])            # drawn while written, with the usual five minutes
    assert s.sent and all(m.get("ttl_seconds", 300) == 300 for m in s.sent)
    assert s.cards.show("Costs", PROGRAM, "", "t1", 20)[0] and s.sent[-1]["ttl_seconds"] == 20 and s.sent[-1]["windows"]
    assert s.cards.show("Kept", PROGRAM, "", "", 0)[0] and s.sent[-1]["ttl_seconds"] is None        # until it is closed
    assert s.cards.show("Short", PROGRAM, "", "", 1)[0] and s.sent[-1]["ttl_seconds"] == 5          # never gone before it can be read
    assert s.cards.show("Usual", PROGRAM)[0] and s.sent[-1].get("ttl_seconds", 300) == 300


def test_a_card_that_was_never_finished_goes_again():
    s, body = Screen(), json.dumps({"title": "Costs", "ui": PROGRAM})
    s.cards.draft("t1", body[:-30])
    assert s.sent
    s.cards.settle()
    assert s.gone == ["aurelia-card-1"] and s.cards.title("aurelia-card-1") == ""


def test_a_card_is_changed_where_it_stands_and_a_wrong_change_leaves_it():
    s = Screen()
    s.cards.show("Costs", PROGRAM)
    s.sent.clear()
    good, words = s.cards.show("", 'a = Window("a", "Money", EntityCard("generic", "Falcon", "", [EntityField("b", "Budget", "$2")]))', "c1")
    assert good and words.startswith("Card c1 has changed")
    assert "$2" in json.dumps(s.sent) and s.sent[-1]["storyline_id"] == "aurelia-card-1" and not s.gone
    assert s.cards.title("aurelia-card-1") == "Costs"
    s.sent.clear()
    assert s.cards.show("", "root = Nonsense(", "c1")[0] is False and not s.sent
    assert s.cards.show("", "x = 1", "c9")[1].startswith("There is no card c9")
    # Taking a window out starts the scene anew, since a scene cannot lose one.
    good, _ = s.cards.show("", 'root = Scene("Costs", [a])', "c1")
    assert good and s.gone == ["aurelia-card-1"]


def test_a_figure_on_a_card_stays_up_to_date_while_the_card_stands(monkeypatch):
    s = Screen()
    s.cards.show("Costs", PROGRAM)
    assert '"value": 10' in json.dumps(s.sent)
    s.sent.clear()
    assert not s.cards.live
    later = time.monotonic() + 5
    monkeypatch.setattr("aurelia.hud.cards.time.monotonic", lambda: later)
    s.load = 55
    assert s.cards.live
    s.cards.refresh(lambda story: True)
    assert [w["id"] for m in s.sent for w in m["windows"]] == ["b"] and '"value": 55' in json.dumps(s.sent)
    assert all("briefing" not in m for m in s.sent)
    later += 5
    s.sent.clear()
    s.cards.refresh(lambda story: False)
    later += 50
    assert not s.sent and not s.cards.live


# -- windows ------------------------------------------------------------------------------------------------
def test_a_new_window_stays_off_what_is_being_read(app):
    from PySide6.QtCore import QPoint
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1600, 900), pointer=lambda: QPoint(700, 420))
    manager.set_muted(True)
    reading = (450, 200, 700, 450)
    manager.room = lambda: ([], [(reading, 1.0)])
    scene = json.loads((Path(__file__).parents[2] / "wire/scene/v1/fixtures/scene-spawn-route.json").read_text())
    assert manager.handle(scene, narrate=False)
    frame, = manager.stories["trip-3"].frames.values()
    assert not frame.geometry().intersects(QRect(*reading))
    manager.take_back("trip-3")
    assert "trip-3" not in manager.stories
    # A window being read that fills the screen: then at the edge of it, and off the lines around the reticle there.
    manager.room = lambda: ([(1100, 380, 500, 80)], [((0, 0, 1600, 900), 1.0)])
    manager.handle(scene, narrate=False)
    frame, = manager.stories["trip-3"].frames.values()
    assert not frame.geometry().intersects(QRect(1100, 380, 500, 80))
    assert not frame.geometry().intersects(QRect(420, 0, 760, 900))        # and never in the middle
    manager.shutdown()


def test_a_scene_that_follows_one_of_the_same_name_leaves_nothing_of_it_standing(app):
    from PySide6.QtCore import QPoint
    manager = SceneManager(motion=True, screen=QRect(0, 0, 1600, 900), pointer=lambda: QPoint(700, 420))
    manager.set_muted(True)
    scene = json.loads((Path(__file__).parents[2] / "wire/scene/v1/fixtures/scene-spawn-route.json").read_text())
    manager.handle(scene, narrate=False)
    manager.open_all("trip-3")
    until(app, lambda: not manager.animator._running)
    old, = manager.stories["trip-3"].frames.values()
    gone = []
    old.destroyed.connect(lambda *_: gone.append(1))
    manager.take_back("trip-3")
    manager.handle(scene, narrate=False)
    new, = manager.stories["trip-3"].frames.values()
    until(app, lambda: gone, 4)
    assert new.isVisible()
    manager.shutdown()


def test_a_map_can_be_moved_zoomed_and_put_back(app):
    from aurelia.spatial.widgets import build
    scene = accept(json.loads((Path(__file__).parents[2] / "wire/scene/v1/fixtures/scene-spawn-route.json").read_text())).message
    frame = build(scene.windows[0], AURELIA)
    frame.place(QRect(0, 0, 420, 320))
    view = frame.content
    assert set(view.regions) == {"p0", "p1"} and all(view.plot.contains(r.center()) for r in view.regions.values())
    before = view._wide
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    at = view.regions["p0"].center()
    view.wheelEvent(QWheelEvent(at, at, QPoint(), QPoint(0, 240), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    assert view._wide > before and abs(view.regions["p0"].center().x() - at.x()) < 0.5     # what is under the pointer stays there
    view.mouseDoubleClickEvent(None)
    assert view._wide == before
    assert not frame.grab().isNull()


def test_a_map_after_a_map_is_not_told_as_a_follow_up(app):
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1600, 900))
    manager.set_muted(True)
    scene = json.loads((Path(__file__).parents[2] / "wire/scene/v1/fixtures/scene-spawn-route.json").read_text())
    for alone, first in ((False, "follows"), (True, None)):
        manager.afresh = {"trip-3"} if alone else set()
        told = []
        for _ in range(3):
            manager.handle(scene)
            told += [beat.id for beat in manager.director.beats if beat.id == "follows"]
            manager.take_back("trip-3")
        assert told == ([first] if first else [])           # said once, and not at each showing
    manager.shutdown()


def test_two_sides_of_the_pacific_are_shown_as_neighbours(app):
    from aurelia.spatial.schema import MapPin
    from aurelia.spatial.widgets.map_pin import MapPinView
    pins = [{"id": "a", "label": "Auckland", "lat": -36.85, "lon": 174.76}, {"id": "b", "label": "Anchorage", "lat": 61.22, "lon": -149.9}, {"id": "c", "label": "Suva", "lat": -18.1, "lon": 178.4}]
    view = MapPinView(MapPin.model_validate({"pins": pins, "routes": [{"from_pin": "b", "to_pin": "a", "label": "11,364 km"}]}), AURELIA)
    view.resize(420, 320)
    view.layout(view._area())
    a, b, c = (view.regions[key].center() for key in "abc")
    assert a.x() < c.x() < b.x() and all(view.plot.contains(p) for p in (a, b, c))
    route, way = view._ways[0]
    ends = [view._spot(*way[0]), view._spot(*way[-1])]
    assert abs(ends[0].x() - b.x()) < 0.5 and abs(ends[1].x() - a.x()) < 0.5
    assert not view.grab().isNull()
    # Europe stays as one knows it.
    view.set_data(MapPin.model_validate({"pins": [{"id": "a", "label": "Lisbon", "lat": 38.7, "lon": -9.1}, {"id": "b", "label": "Oslo", "lat": 59.9, "lon": 10.7}]}), "info")
    assert 0.4 < view._cx < 0.6


def test_streets_ask_for_nothing_until_they_are_allowed(app, tmp_path):
    from aurelia.spatial.streets import Streets
    asked = []

    class Web(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers["User-Agent"]))
            if self.path.startswith("/search"):
                body = b'[{"lat": "38.7", "lon": "-9.1"}]'
            else:
                from PySide6.QtCore import QBuffer, QIODevice
                from PySide6.QtGui import QImage
                image, out = QImage(256, 256, QImage.Format.Format_RGB32), QBuffer()
                image.fill(0xF2EFE9)
                out.open(QIODevice.OpenModeFlag.WriteOnly)
                image.save(out, "PNG")
                body = bytes(out.data())
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_port}"
    s = Streets(tmp_path, tiles=here + "/{z}/{x}/{y}.png", search=here + "/search")
    found = []
    assert s.tile(3, 1, 2, "#000000", "#00f0ff") is None
    s.locate("1 High Street", found.append)
    assert found == [None] and not asked
    s.on = True
    assert s.tile(3, 1, 2, "#000000", "#00f0ff") is None
    until(app, lambda: s.tile(3, 1, 2, "#000000", "#00f0ff") is not None)
    s.locate("1 High Street", found.append)
    until(app, lambda: len(found) == 2)
    assert found[1] == (38.7, -9.1)
    before = len(asked)
    s.locate("1 High Street", found.append)           # known now, and not asked again
    assert len(found) == 3 and len(asked) == before
    assert list(dict.fromkeys(path.split("?")[0] for path, _ in asked)) == ["/3/1/2.png", "/search"] and "Aurelia" in asked[0][1]
    assert list(tmp_path.glob("*.png"))
    s.forget()
    assert not list(tmp_path.glob("*.png")) and not s.on
    s.close()
    server.shutdown()


# -- the instruments ------------------------------------------------------------------------------------------
def test_instruments_show_what_is_there_and_are_painted_only_when_it_changes(app):
    now = datetime(2026, 12, 25, 14, 17)
    readings = Readings(now, [Mark(now + timedelta(minutes=43), "Falcon review")], [Blip("mail", 4, 0.1), Blip("notes", 2, 3, True)], [(0, 1, True)], "mail",
                        (("KIND", "WORD"), ("THING", "Lisbon")), True, (("Budget", "$5", "conflict"), ("notes", "$6", "conflict")), {"cpu": 30.0, "memory": 60.0})
    told, parent = [], QObject()
    visor = Visor(AURELIA, parent, lambda: readings, lambda: told.append(1))
    visor.hold(QRectF(300, 300, 120, 30))
    visor.start()
    assert len(visor.visible()) == 8 and all(not piece.grab().isNull() for piece in visor.pieces)
    told.clear()
    visor.sync()
    assert not told
    readings.vitals = {"cpu": 32.0, "memory": 60.0}       # a tremble is not a change
    visor.sync()
    assert not told
    readings.vitals = {"cpu": 70.0}
    visor.sync()
    assert told and visor.dials._shown == (("CPU", 70),)
    readings.held, readings.target, readings.blips = False, (), []
    visor.sync()
    assert visor.visible() == [visor.tape, visor.dials, visor.day]
    x, y = visor.tape.geometry().center().x(), visor.tape.geometry().center().y()
    visor.pointer(x, y)
    assert visor.tape._dim and not visor.dials._dim
    visor.stop()
    assert not visor.visible()


def test_what_is_rested_on_gets_a_ring_and_a_box_that_says_what_it_is(app):
    from aurelia.hud.details import details, title
    from aurelia.sense.snap import Target
    save = Target("control", (300, 300, 120, 30), "Save file", role="button", app="writer", window="Letter", states=("disabled",), extra={"can": ("press",), "keys": "Ctrl+S"})
    rows = dict((name, value) for name, value, _ in details(save))
    assert title(save) == "BUTTON" and rows == {"Name": "Save file", "State": "disabled", "Keys": "Ctrl+S", "Window": "Letter", "App": "writer"}
    tick = Target("control", (0, 0, 9, 9), "Keep a copy", role="check box", states=("on",), extra={"can": ("switch",)})
    assert ("You can", "switch it", "") in details(tick) and ("State", "on", "") in details(tick)
    secret = Target("field", (0, 0, 9, 9), "Password field", text="hunter2", private=True)
    assert "hunter2" not in repr(details(secret)) and len(details(secret)) == 1
    clash = details(Target("word", (0, 0, 9, 9), "$900", text="Hotel budget: $900."), (("Budget", "$1,200", "conflict"),))
    assert ("Budget", "$1,200", "conflict") in clash
    readings = Readings(datetime(2026, 12, 25, 14, 17), locked=True, title="BUTTON", known=details(save))
    parent = QObject()
    visor = Visor(AURELIA, parent, lambda: readings, lambda: None)
    visor.start()
    assert not visor.ring.isVisible()
    visor.hold(QRectF(300, 300, 120, 30), QPointF(350, 310))
    assert visor.ring.isVisible() and visor.card.isVisible() and not visor.card.grab().isNull()
    assert not visor.card.geometry().intersects(QRectF(300, 300, 120, 30).toRect())
    visor.hold(None)
    assert not visor.ring.isVisible() and not visor.card.isVisible()


def test_a_large_target_gets_a_box_by_the_pointer_and_no_ring(app):
    parent = QObject()
    visor = Visor(AURELIA, parent, lambda: None, lambda: None)
    visor.hold(QRectF(0, 0, 900, 500), QPointF(200, 100))
    assert visor.ring.rect_of is None and visor.card.rect_of.center() == QPointF(200, 100)


def test_everything_on_the_screen_is_marked_and_can_be_gone_to(app):
    from aurelia.hud.sweep import Sweep, in_words, named
    from aurelia.sense.snap import Target
    from aurelia.mind.commands import understand
    save, send = Target("control", (20, 20, 100, 30), "Save file", window="A"), Target("control", (200, 22, 100, 30), "Send", window="A")
    link, words = Target("link", (20, 90, 100, 20), "Read the manual", window="B"), Target("line", (20, 130, 100, 20), "Save your work first", window="B")
    parent = QObject()
    sweep = Sweep(AURELIA, parent, lambda: None)
    sweep.motion = False
    sweep.show([link, send, words, save])
    assert sweep.shown and list(sweep.numbered.values()) == [save, send, link] and not sweep.sheets[0].grab().isNull()
    assert in_words([link, send, words, save]) == "I see 2 controls, 1 link and 1 piece of text, in 2 windows. Say a number, and I lock on to it."
    assert named([words, save], "save file") is save and named([words, save], "print") is None
    sweep.clear()
    assert not sweep.shown and sweep.boxes() == []
    told = {text: understand(text) for text in ("scan the screen", "what's on my screen", "lock on to 14", "14", "where is the save button", "find the wifi setting", "where is Kyoto", "hide details")}
    assert [told[text].name for text in told] == ["scan", "scan", "go", "go", "find", "find", "map", "details_off"]
    assert told["lock on to 14"].text == "14" and told["where is the save button"].text == "save button"


# -- priority ----------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="niceness by thread is Linux's")
def test_priority_follows_what_is_in_front():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert priority.take("behind", child.pid)
        assert os.getpriority(os.PRIO_PROCESS, child.pid) == 10
        if priority.comes_back():
            assert priority.take("ahead", child.pid) and os.getpriority(os.PRIO_PROCESS, child.pid) == -8
    finally:
        child.kill()
        child.wait()


def test_priority_is_only_set_when_something_changed(monkeypatch):
    calls = []
    monkeypatch.setattr(priority, "comes_back", lambda: True)
    monkeypatch.setattr(priority, "take", lambda level, pid=0: calls.append((level, pid)) or True)
    p = priority.Priority(lambda: 77)
    p.set(True, False)
    p.set(True, False)
    p.set(True, True)
    p.set(False, False)
    assert calls == [("ahead", 0), ("helper", 77), ("behind", 0), ("behind", 77), ("normal", 0), ("normal", 77)]


def test_she_never_steps_behind_for_good(monkeypatch):
    calls = []
    monkeypatch.setattr(priority, "take", lambda level, pid=0: calls.append(level) or True)
    monkeypatch.setattr(priority, "comes_back", lambda: False)      # an ordinary user on Linux may only go down
    p = priority.Priority(lambda: 0)
    p.set(True, False)
    p.set(True, True)
    assert calls == ["ahead", "normal"]


# -- updates -------------------------------------------------------------------------------------------------------
def git(folder, *words):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *words], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def clone(tmp_path):
    """A repository standing in for GitHub, with a clone that follows it."""
    origin, here = tmp_path / "origin", tmp_path / "here"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    (origin / "pyproject.toml").write_text('[project]\nname = "aurelia-hud"\nversion = "1.0.0"\ndependencies = []\n')
    (origin / "app.py").write_text("print('old')\n")
    git(origin, "add", ".")
    git(origin, "commit", "-qm", "First")
    subprocess.run(["git", "clone", "-q", str(origin), str(here)], check=True)

    def release(body, version="1.1.0"):
        (origin / "app.py").write_text(body)
        (origin / "pyproject.toml").write_text(f'[project]\nname = "aurelia-hud"\nversion = "{version}"\ndependencies = []\n')
        git(origin, "commit", "-qam", "Answer sooner")
        return git(origin, "rev-parse", "HEAD")
    return here, release


def test_a_clone_finds_what_is_newer_and_leaves_hand_made_changes_alone(clone):
    here, release = clone
    source, seen = update.Clone(here), []
    assert source.look(seen.append) is None
    new = release("print('new')\n")
    found = source.look(seen.append)
    assert found.version == f"1.1.0 ({new[:7]})" and found.news == ["Answer sooner"] and found.new == new and seen == [found.version]
    (here / "app.py").write_text("print('mine')\n")
    with pytest.raises(update.UpdateError, match="changed by hand"):
        source.look(seen.append)
    git(here, "commit", "-qam", "Mine")
    with pytest.raises(update.UpdateError, match="commits of its own"):
        source.look(seen.append)


NEW_ONE = "import os, time\nopen(os.environ['AURELIA_RECEIPT'], 'w').write('running')\nopen('ran', 'a').write('new ')\ntime.sleep(1)\n"


@pytest.mark.parametrize("body, ends_as, commit", [(NEW_ONE, "installed", "new"), ("raise SystemExit(3)\n", "undone", "old")])
def test_the_helper_swaps_and_puts_the_old_one_back_when_the_new_one_fails(clone, tmp_path, body, ends_as, commit):
    here, release = clone
    old = git(here, "rev-parse", "HEAD")
    release(body)
    found = update.Clone(here).look(lambda _: None)
    running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.6)"])
    threading.Thread(target=running.wait, daemon=True).start()
    result = tmp_path / "result.json"
    plan = {"pid": running.pid, "kind": "git", "version": found.version, "news": found.news, "needs": [], "python": sys.executable, "patience": 10, "old": found.old, "new": found.new,
            "repo": str(here), "package": "", "next": "", "previous": "", "start": [sys.executable, str(here / "app.py")], "folder": str(tmp_path), "log": str(tmp_path / "log"), "result": str(result)}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    done = subprocess.run([sys.executable, "-I", update_helper.__file__, str(tmp_path / "plan.json")], timeout=40)
    assert json.loads(result.read_text())["went"] == ends_as and done.returncode == (0 if ends_as == "installed" else 1)
    assert git(here, "rev-parse", "HEAD") == (found.new if commit == "new" else old)
    assert git(here, "status", "--porcelain") == ""


def _wheel(path, good=True):
    with zipfile.ZipFile(path, "w") as out:
        out.writestr("aurelia/__init__.py" if good else "../evil.py", '__version__ = "9.0.0"\n')
        out.writestr("aurelia_hud-9.0.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: aurelia-hud\nRequires-Dist: pytest>=1\nRequires-Dist: surely-not-there>=2; extra == 'assistant'\nRequires-Dist: other; extra == 'test'\n\nText")
    return path.read_bytes()


@pytest.fixture
def releases(tmp_path):
    """GitHub's releases, as a server on this computer."""
    raw = _wheel(tmp_path / "w.whl")
    state = {"raw": raw, "digest": "sha256:" + hashlib.sha256(raw).hexdigest(), "tag": "v9.0.0", "asked": []}

    class Web(BaseHTTPRequestHandler):
        def do_GET(self):
            state["asked"].append(self.path)
            here = f"http://127.0.0.1:{self.server.server_port}"
            if self.path == "/latest":
                if state["tag"] is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps({"tag_name": state["tag"], "body": "- Answers sooner\n- More", "assets": [
                    {"name": "aurelia_hud-9.0.0-py3-none-any.whl", "browser_download_url": state.get("url") or here + "/files/v9.0.0/aurelia_hud-9.0.0-py3-none-any.whl", "digest": state["digest"]}]}).encode()
            else:
                body = state["raw"]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_port}"
    yield state, update.Package(tmp_path / "home", api=here + "/latest", files=here + "/files/")
    server.shutdown()


def test_a_release_is_fetched_checked_and_staged_once(releases):
    state, source = releases
    seen = []
    found = source.look(seen.append)
    assert found.version == "9.0.0" and found.needs == ["surely-not-there>=2"] and found.news == ["Answers sooner", "More"]
    assert "9.0.0" in (Path(found.staged) / "__init__.py").read_text()
    source.look(seen.append)
    assert seen == ["9.0.0"] and state["asked"].count("/latest") == 2 and len(state["asked"]) == 3


def test_working_offline_stops_an_update_that_is_coming_in(releases, monkeypatch):
    _, source = releases
    monkeypatch.setattr(fetch, "held", False)
    with pytest.raises(fetch.Offline):
        source.look(lambda version: setattr(fetch, "held", True))
    fetch.held = False
    assert source.look(lambda _: None).version == "9.0.0"           # and it comes whole the next time


def test_a_release_that_is_not_what_it_should_be_is_left(releases, tmp_path):
    state, source = releases
    state["tag"] = None
    assert source.look(print) is None
    state["tag"] = "v0.0.1"
    assert source.look(print) is None
    state["tag"], good = "v9.0.0", state["digest"]
    state["digest"] = "sha256:" + "0" * 64
    with pytest.raises(update.UpdateError, match="did not arrive"):
        source.look(lambda _: None)
    state["digest"] = None
    with pytest.raises(update.UpdateError, match="no checksum"):
        source.look(lambda _: None)
    state["digest"], state["url"] = good, "https://example.com/files/v9.0.0/aurelia_hud-9.0.0-py3-none-any.whl"
    with pytest.raises(update.UpdateError, match="not one of"):
        source.look(lambda _: None)
    state["url"] = None
    state["raw"] = _wheel(tmp_path / "bad.whl", good=False)
    state["digest"] = "sha256:" + hashlib.sha256(state["raw"]).hexdigest()
    with pytest.raises(update.UpdateError, match="not a package"):
        source.look(lambda _: None)
    assert not (tmp_path / "home" / "update" / "next").exists() and not list(tmp_path.glob("evil*"))


def test_a_package_is_swapped_in_and_back(tmp_path):
    package, following, previous = tmp_path / "aurelia", tmp_path / "next", tmp_path / "previous"
    for folder, word in ((package, "old"), (following, "new")):
        folder.mkdir()
        (folder / "v").write_text(word)
    plan = {"kind": "package", "needs": [], "package": str(package), "next": str(following), "previous": str(previous)}
    update_helper.put_in(plan)
    assert (package / "v").read_text() == "new" and (previous / "v").read_text() == "old"
    update_helper.take_out(plan)
    assert (package / "v").read_text() == "old" and (following / "v").read_text() == "new"


class _Source:
    def __init__(self, found=None, trouble=""):
        self.found, self.trouble = found, trouble

    def version(self):
        return "1.0"

    def look(self, on_download):
        if self.trouble:
            raise update.UpdateError(self.trouble)
        return self.found


def test_an_update_waits_until_nothing_is_going_on(app, tmp_path, monkeypatch):
    parent, idle, ended, told = QObject(), [False], [], []
    u = update.Updater(parent, tmp_path, idle=lambda: idle[0], quit=lambda: ended.append(1), source=_Source(update.Ready("2.0", "package", news=["x"])), quiet_s=0.15)
    monkeypatch.setattr(u, "install", lambda: ended.append("installed") or u._to("installing"))
    u.told.connect(told.append)
    u.begin(0)
    until(app, lambda: u.state == "ready")
    assert u.words() == "Update now · 2.0" and not told
    ends = time.monotonic() + 0.6
    while time.monotonic() < ends:
        app.processEvents()
    assert not ended
    idle[0] = True
    until(app, lambda: ended == ["installed"])
    assert u.words() == "Updating…"


def test_a_download_is_told_on_the_window_thread(app, tmp_path):
    parent, seen = QObject(), []

    class Slow(_Source):
        def look(self, on_download):
            on_download("2.0")
            return update.Ready("2.0", "package")
    u = update.Updater(parent, tmp_path, idle=lambda: False, quit=lambda: None, source=Slow())
    u.changed.connect(lambda: seen.append((u.state, threading.current_thread() is threading.main_thread())))
    u.check()
    until(app, lambda: u.state == "ready")
    assert seen == [("checking", True), ("downloading", True), ("ready", True)]


def test_a_version_that_failed_is_not_tried_again_by_itself_and_trouble_is_told_when_asked(app, tmp_path):
    (tmp_path / "update").mkdir()
    (tmp_path / "update" / "result.json").write_text(json.dumps({"version": "2.0", "went": "undone", "why": "it ended at once", "news": []}))
    told, ended = [], []
    parent = QObject()
    u = update.Updater(parent, tmp_path, idle=lambda: True, quit=lambda: ended.append(1), source=_Source(update.Ready("2.0", "package")), quiet_s=0.05)
    u.told.connect(told.append)
    u.begin(0)
    until(app, lambda: u.state == "ready")
    ends = time.monotonic() + 0.4
    while time.monotonic() < ends:
        app.processEvents()
    assert not ended and "put the old one back" in told[0] and "Version 2.0 is here" in told[1]
    v = update.Updater(parent, tmp_path / "b", idle=lambda: True, quit=lambda: None, source=_Source(trouble="GitHub could not be asked."))
    v.told.connect(told.append)
    v.press()
    until(app, lambda: v.state == "blocked")
    assert told[-1] == v.words() == "GitHub could not be asked."


def test_the_place_of_an_instrument_is_kept_free_while_it_shows_nothing(app):
    visor = Visor(AURELIA, parent := QObject(), lambda: Readings(datetime(2026, 12, 25), [], [], [], ""), lambda: None)
    visor.start()
    block = next(piece for piece in visor.pieces if type(piece).__name__ == "TargetBlock")
    assert block not in visor.visible() and block.geometry().width() > 100
    visor.stop()
    assert parent is not None


def test_what_is_known_about_what_is_held_and_where_it_is_told(app):
    braid = Braid()
    braid.add("notes.txt", "Budget for Falcon is $5,900.")
    braid.add("mail", "Budget for Falcon is $6,500.")
    rows = braid.known("mail", "Budget for Falcon is $6,500.", "Falcon")
    assert rows[0] == ("notes.txt", "$5,900", "conflict") and rows[1][1:] == ("$6,500", "conflict")
    assert ("Also in", "notes.txt", "") in rows
    assert braid.known("mail", "Nothing is stated here", "is") == []
    visor = Visor(AURELIA, parent := QObject(), lambda: Readings(datetime(2026, 12, 25), held=True, known=tuple(rows)), lambda: None)
    visor.start()
    area = visor.area
    for x, y in ((area.left() + 40, area.top() + 40), (area.right() - 80, area.top() + 40), (area.left() + 40, area.bottom() - 60), (area.right() - 80, area.bottom() - 60)):
        visor.hold(QRectF(x, y, 60, 20))        # in every corner it opens towards the middle
        assert area.contains(visor.card.geometry()) and visor.card.isVisible() and not visor.card.grab().isNull()
    visor.stop()
    assert parent is not None


# -- a trip, asked for in words ----------------------------------------------------------------------------------------
def test_a_trip_is_shown_and_its_pages_open_only_when_that_is_asked(app, tmp_path):
    from types import SimpleNamespace
    from aurelia.hud.guide import Guide
    from aurelia.mind.commands import understand
    from aurelia.mind.places import look_up
    opened, said, host = [], [], QObject()
    host.manager = SceneManager(motion=False, screen=QRect(0, 0, 1600, 900))
    host.manager.set_muted(True)
    host.braid, host.say, host.attention, host._on_scene = Braid(), said.append, None, host.manager.handle
    host.memory = SimpleNamespace(lines=lambda: [])
    host.operator = SimpleNamespace(open=lambda what: (opened.append(what), SimpleNamespace(ok=True))[1])
    guide = Guide(host, tmp_path)
    guide.foresight.atlas.home = look_up("Boston, Massachusetts")
    text = "The flight to Tokyo is on 6 January at 6pm.\nDinner with Aiko is in Kyoto on 7 January at 8pm.\nhttps://example.com/kyoto-hotel https://example.com/kyoto-train"
    guide.foresight.shelf.put("trip.txt", text)
    guide.agenda.see(text, "trip.txt")
    assert guide.obey(understand("plan my Kyoto trip")) and until(app, lambda: "aurelia-plan" in host.manager.stories) is None
    assert set(host.manager.stories["aurelia-plan"].frames) == {"plan", "map", "do"} and not opened
    assert guide.obey(understand("open the hotel page"))
    until(app, lambda: opened)
    assert opened == ["https://example.com/kyoto-hotel"]
    app.processEvents()
    deck = host.manager.stories["aurelia-plan"].frames["do"].content
    assert [a.id for a in deck.data.actions] == ["pages", "flights", "trains", "schedule"] and deck.chosen is None
    assert deck.data.actions[0].label == "Open the other 2"
    assert guide.outbound({"type": "USER_ACTION", "storyline_id": "aurelia-plan", "action_id": "pages"})
    until(app, lambda: len(opened) == 3)
    assert opened[1].startswith("https://www.google.com/travel/flights") and guide.standing
    guide.outbound({"type": "USER_ACTION", "storyline_id": "aurelia-plan", "action_id": "schedule"})
    assert len(guide.agenda._mine) == 2 and "2 things are on your schedule." in said
    assert guide.obey(understand("plan a trip to nowhere in particular")) and said[-1].startswith("Where to?")
    host.manager.shutdown()
