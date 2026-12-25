"""A provider, the bus and the HUD together, over a real socket on this computer."""

import asyncio
import json
import subprocess
import sys
import threading

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aurelia.spatial import emit, paths
from aurelia.spatial.journal import Journal
from aurelia.spatial.narrator import SilentVoice
from aurelia.spatial.scene_manager import SceneManager
from aurelia.spatial.schema import SceneError, accept
from aurelia.spatial.storyteller import Story, resolve
from aurelia.spatial.wire_bus import BusRefused, open_peer
from aurelia.spatial.wire_client import WireClient
from conftest import FIXTURES, ROOT

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def running(tmp_path, monkeypatch):
    """A HUD hosting its own bus on a free port, as ``python -m aurelia.spatial`` does."""
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    manager = SceneManager("aurelia", journal=Journal(tmp_path / "j.jsonl"), voice=SilentVoice(), motion=False,
                           screen=QRect(0, 0, 1600, 900), pointer=lambda: QPoint(800, 400))
    client = WireClient(port=0)
    client.message.connect(manager.handle)
    manager.outbound.connect(client.send)
    client.start()
    wait_until(lambda: paths.read_bus_file() is not None and client.bus is not None)
    yield manager, client
    manager.shutdown()
    client.stop()
    app.processEvents()


def wait_until(condition, ms=4000):
    for _ in range(ms // 20):
        QTest.qWait(20)
        if condition():
            return
    raise AssertionError("timed out")


def in_background(coroutine_factory):
    """Runs provider code on its own thread while the Qt loop keeps the HUD alive."""
    box = {}

    def work():
        try:
            box["value"] = asyncio.run(coroutine_factory())
        except BaseException as error:  # reported to the test thread
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    wait_until(lambda: not thread.is_alive(), 8000)
    if "error" in box:
        raise box["error"]
    return box.get("value")


def test_a_provider_opens_a_storyline_and_hears_what_the_person_does(running):
    manager, client = running
    heard = []

    async def provider():
        peer = await open_peer("provider", "consilium")
        assert peer.hud_online
        await peer.send(load("scene-spawn.json"))
        while len(heard) < 3:
            heard.append(await peer.receive(5))
        await peer.send(load("scene-resolve.json"))
        await asyncio.sleep(0.3)
        await peer.close()

    def person():
        wait_until(lambda: "story_9042" in manager.stories)
        manager.director.stop()
        assert manager.stories["story_9042"].scene.provider == "consilium"
        manager._local_hover("story_9042", "win_metric", "09:10", True)
        wait_until(lambda: len(heard) >= 1)
        manager._local_action("story_9042", "win_actions", "rollback")
        manager.close_window("story_9042", "win_commit")

    box = {}

    def work():
        try:
            asyncio.run(provider())
        except BaseException as error:
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    person()
    wait_until(lambda: not thread.is_alive(), 8000)
    assert "error" not in box, box.get("error")
    assert [frame["type"] for frame in heard] == ["SYNC_FOCUS", "USER_ACTION", "WINDOW_CLOSED"]
    assert heard[0]["focus_key"] == "09:10" and heard[1]["action_id"] == "rollback"
    wait_until(lambda: manager.stories["story_9042"].state == "resolved")
    assert manager.dock.pills[0].text.startswith("Spike traced")


def test_a_consilium_card_is_shown_answered_and_updated_over_the_socket(running):
    """A card as Consilium's checker emits it, through the bridge, the bus and the HUD, and the
    person's answer all the way back to the provider that sent it."""
    from PySide6.QtCore import Qt

    from aurelia.spatial.cards import scene_from_card

    manager, client = running
    cards = load("consilium-cards.json")["cards"]
    poll = next(entry["card"] for entry in cards if entry["card"]["type"] == "poll" and entry["card"]["data"]["multiple"])
    newer = {**poll, "version": poll["version"] + 1, "title": "Cache store, again"}
    heard = []

    async def provider():
        peer = await open_peer("provider", "consilium")
        await peer.send(scene_from_card(poll, storyline_id="story_card"))
        heard.append(await peer.receive(5))
        await peer.send(scene_from_card(newer, storyline_id="story_card"))
        heard.append(await peer.receive(5))
        await peer.close()

    def person():
        wait_until(lambda: "story_card" in manager.stories)
        manager.director.stop()
        frame = manager.stories["story_card"].frames[poll["id"]]
        content = frame.content
        picked = [option["id"] for option in poll["data"]["options"]][:2]
        for option in picked:
            QTest.mouseClick(content, Qt.MouseButton.LeftButton, pos=content.regions[option].center().toPoint())
        QTest.mouseClick(content, Qt.MouseButton.LeftButton, pos=content.send.center().toPoint())
        wait_until(lambda: len(heard) >= 1)
        # The newer version arrives in the same window, and can be answered again.
        wait_until(lambda: frame.spec.version == newer["version"])
        assert manager.stories["story_card"].frames[poll["id"]] is frame and frame.spec.title == "Cache store, again"
        assert content.done is None and content.picked == []
        QTest.mouseClick(content, Qt.MouseButton.LeftButton, pos=content.regions[picked[1]].center().toPoint())
        QTest.mouseClick(content, Qt.MouseButton.LeftButton, pos=content.send.center().toPoint())
        return picked

    box = {}

    def work():
        try:
            asyncio.run(provider())
        except BaseException as error:
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    picked = person()
    wait_until(lambda: not thread.is_alive(), 8000)
    assert "error" not in box, box.get("error")
    assert heard == [
        {"type": "USER_ACTION", "storyline_id": "story_card", "source_window": poll["id"], "action_id": "vote",
         "version": poll["version"], "payload": {"options": picked}},
        {"type": "USER_ACTION", "storyline_id": "story_card", "source_window": poll["id"], "action_id": "vote",
         "version": newer["version"], "payload": {"options": picked[1:]}},
    ]


def test_emit_checks_before_sending_and_reports_refusals(running):
    manager, _ = running
    replies = in_background(lambda: emit.send([load("scene-spawn-minimal.json")], wait=0.3))
    assert replies == [] and "ab-1" in manager.stories
    with pytest.raises(SceneError):
        in_background(lambda: emit.send([load("invalid/trace-length.json")]))
    with pytest.raises(SceneError):
        in_background(lambda: emit.send([load("user-action.json")]))
    # Another sender may not touch a storyline it did not open; the bus says so.
    replies = in_background(lambda: emit.send([load("scene-resolve.json") | {"storyline_id": "ab-1"}], client_id="another-app", wait=0.3))
    assert replies[0]["code"] == "not_owner" and manager.stories["ab-1"].state == "open"


def test_the_command_line_sender(running, tmp_path):
    manager, _ = running
    scene = tmp_path / "scene.json"
    scene.write_text(json.dumps([load("scene-spawn-map.json"), {"type": "SYNC_FOCUS", "storyline_id": "outage-7", "source_window": "sites", "focus_key": "den"}]), encoding="utf-8")
    box = {}

    def work():
        box["done"] = subprocess.run([sys.executable, "-m", "aurelia.spatial.emit", str(scene)], cwd=ROOT, capture_output=True, text=True, timeout=30)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    wait_until(lambda: not thread.is_alive(), 30000)
    assert box["done"].returncode == 0, box["done"].stderr
    wait_until(lambda: manager.current_focus() is not None and manager.current_focus()[0] == "remote")
    assert manager.current_focus()[2:] == ("sites", "den")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(load("invalid/styled-payload.json")), encoding="utf-8")
    done = subprocess.run([sys.executable, "-m", "aurelia.spatial.emit", str(bad)], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert done.returncode == 2 and "Not sent" in done.stderr


def test_no_bus_is_reported_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    with pytest.raises(BusRefused, match="not running"):
        asyncio.run(emit.send([load("scene-spawn-minimal.json")]))


def test_a_story_built_in_python_is_a_valid_scene():
    story = Story("deploy-4411", "Latency spike on the edge gateway")
    story.chart_diff("metric", "Latency", ["09:00", "09:05", "09:10"], [12, 14, 13], [13, 15, 48], unit="ms", threshold=40, severity="warning")
    story.timeline("events", "Related events", [{"id": "ev_1", "ts": "09:10", "label": "Deploy v2.4.1", "entity_ref": "commit_8a3f"}])
    story.entity("commit", "Suspect change", "commit", "commit_8a3f", {"Author": "release-bot", "Files": 14})
    story.split_diff("pool", "Pool", "v2.4.0", "v2.4.1", {"Pool size": (64, 8)})
    story.map("sites", "Sites", [{"id": "den", "label": "Denver", "lat": 39.7, "lon": -104.9}])
    story.image("shot", "Board", "A status board", regions=[{"id": "r", "label": "Row", "x": 0.1, "y": 0.1, "w": 0.5, "h": 0.2}])
    story.actions("next", "Next step", {"rollback": "Propose rollback", "hold": "Keep watching"}, prompt="Roll back?", primary="rollback")
    story.auto_link().auto_link()  # asking twice adds nothing twice
    story.say("Latency tripled at ten past nine.", "metric", "09:10").source("Gateway metrics", "2026-12-24T09:16:00Z")
    built = story.build()
    scene = accept(built).message
    assert len(scene.windows) == 7 and scene.briefing.sources[0].label == "Gateway metrics"
    assert [(l.from_window, l.from_key, l.to_window, l.to_key, l.relation) for l in scene.links] == [
        ("metric", "09:10", "events", "ev_1", "CORRELATED"), ("events", "ev_1", "commit", "*", "SAME_ENTITY")]
    assert accept(resolve("deploy-4411", "Rolled back")).message.summary_badge == "Rolled back"
    with pytest.raises(SceneError):
        Story("x").chart_diff("m", "M", ["a", "b"], [1, 2], [1]).build()
    with pytest.raises(SceneError):
        Story("x").entity("e", "E", "generic", "Thing").link("e", "*", "missing").build()
