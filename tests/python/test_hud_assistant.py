"""The pieces drawn for the assistant, and the rules between them. No desktop is touched."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aurelia.control.operator import Ask
from aurelia.hud.ask import AskCard, Asker
from aurelia.hud.assistant import Assistant, outside_only
from aurelia.hud.storyboard import Storyboard, weave
from aurelia.mind.braid import Braid
from aurelia.mind.brain import Reply, ScriptedBrain
from aurelia.spatial import themes
from aurelia.spatial.journal import Journal
from aurelia.spatial.narrator import QtVoice, SilentVoice
from aurelia.spatial.scene_manager import SceneManager

TOKENS = themes.resolve("aurelia")


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def question(risk="medium", session=True):
    return Ask(1, "Run a command", risk, "it writes a file", "echo hi > x", ("Where: here",), "Cannot be undone.", "d", session)


def until(app, check, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if check():
            return True
        time.sleep(0.01)
    return False


def test_the_yes_button_sleeps_at_first_and_no_does_not(app):
    given = []
    card = AskCard(question(), TOKENS, given.append)
    QTest.mouseClick(card.buttons["once"], Qt.MouseButton.LeftButton)
    assert given == [] and card.buttons["no"].isEnabled()
    assert until(app, card.buttons["once"].isEnabled)
    card.buttons["once"].click()
    card.buttons["no"].click()
    assert given == ["once"]  # one answer, once


def test_high_risk_has_no_yes_for_later(app):
    assert "session" not in AskCard(question("high", False), TOKENS, lambda a: None).buttons


def test_a_new_question_answers_the_old_one_with_no(app):
    given, asker = [], Asker(TOKENS)
    asker.show(question(), lambda a: given.append(("first", a)))
    asker.show(question(), lambda a: given.append(("second", a)))
    assert given == [("first", "no")]
    asker.dismiss()


def test_strands_cross_and_swap(app):
    braid = Braid()
    braid.add("notes", "The Falcon release moves to Friday.")
    braid.add("mail", "The Falcon release is set for Monday.")
    events, paths, order = weave(braid.snapshot(), 20)
    assert len(events) >= 3 and sorted(order) == sorted(paths)
    a, b = paths[order[0]], paths[order[1]]
    assert any(x == y for x, y in zip(a, b))  # they meet
    assert {a[-1][1], b[-1][1]} == {0.0, 1.0}  # and end apart


def test_the_storyboard_draws_empty_and_full(app):
    braid = Braid()
    board = Storyboard(braid, TOKENS)
    board.show_board()
    assert not board.grab().isNull()
    for number in range(40):
        braid.add(f"file{number % 6}", f"The Falcon budget is ${number},000.")
    board.refresh()
    assert not board.grab().isNull() and len(board._spots) > 10
    board.hide()


def test_a_provider_cannot_pass_for_aurelia():
    assert not outside_only({"storyline_id": "aurelia-card-1"}) and outside_only({"storyline_id": "incident-7"})


@pytest.fixture
def helper(app, tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    brain = ScriptedBrain([Reply("It is due Friday.")])
    manager = SceneManager("aurelia", journal=Journal(enabled=False), voice=SilentVoice(), motion=False)
    made = Assistant(manager, profile="lite", make_brain=lambda system, tools: brain, listen="off", replace_cursor=False, voice=SilentVoice(), hotkeys=False)
    made.set_brain("auto")
    made.brain = brain
    said = []
    say = made.speaker.say
    made.speaker.say = lambda text: (said.append(text), say(text))
    made.said = said
    yield made
    made.talk.close()
    made.asker.dismiss()
    made.operator.close()
    manager.shutdown()


def test_a_question_reaches_the_brain_and_is_answered(app, helper):
    helper.talk.start()
    helper.hear("When is Falcon due?", typed=True)
    assert until(app, lambda: "It is due Friday." in helper.said)
    assert "When is Falcon due?" in str(helper.brain.heard)


def test_a_spoken_yes_is_enough_for_medium_only(app, helper):
    given = []
    helper._on_question(question("high", False), given.append)
    helper.hear("yes", typed=False)
    assert given == [] and helper.asker.card is not None
    helper.hear("yes", typed=True)
    assert given == ["once"]
    helper._on_question(question("medium"), given.append)
    helper.hear("yes", typed=False)
    assert given == ["once", "once"]


def test_a_voice_can_take_freedom_but_not_give_it(app, helper):
    helper.hear("operator mode", typed=False)
    assert helper.operator.autonomy == "assistant"
    helper.hear("observer mode", typed=False)
    assert helper.operator.autonomy == "observer"


def test_stop_answers_every_open_question_with_no(app, helper):
    given = []
    helper._on_question(question(), given.append)
    helper.stop_everything()
    assert given == ["no"] and helper.operator.stopped


def test_a_card_from_the_model_is_shown_and_its_faults_are_told(app, helper):
    good, words = helper._show_card("Falcon", 'root = Scene("Falcon", [w])\nw = Window("w", "Money", EntityCard("generic", "Falcon", "", [EntityField("b", "Budget", "$1")]))')
    assert good and until(app, lambda: "aurelia-card-1" in helper.manager.stories)
    story = helper.manager.stories["aurelia-card-1"]
    assert all(frame.isVisible() for frame in story.frames.values())  # at once, whatever is being said
    good, words = helper._show_card("Bad", "this is not a card")
    assert not good and words


def test_the_short_card_guide_teaches_a_card_that_works():
    from aurelia.openui import SceneStream
    guide = Assistant._card_guide(short=True)
    stream = SceneStream("x", title="t")
    messages = [*stream.push(guide[guide.index("root"):guide.index("Other bodies")]), *stream.finish()]
    assert stream.problems == [] and messages[-1]["windows"][0]["payload"]["fields"][0]["value"] == "$5,900"


def test_a_speech_engine_that_never_answers_does_not_hang_a_briefing(app, monkeypatch):
    """Seen on a computer whose speech plug-in did not load: no sentence ever ended."""
    speech = pytest.importorskip("PySide6.QtTextToSpeech")

    class Dead:
        State = speech.QTextToSpeech.State

        def __init__(self): self.stateChanged = type("S", (), {"connect": lambda *a: None})()
        def state(self): return self.State.Error
        def availableLocales(self): return []

    monkeypatch.setattr(speech, "QTextToSpeech", Dead)
    with pytest.raises(RuntimeError):
        QtVoice()


def test_a_briefing_waits_for_aurelia_and_then_goes_on(app, helper):
    scene = {"type": "SCENE_SPAWN", "storyline_id": "incident-7", "title": "T", "windows": [
        {"id": "a", "title": "A", "component": "entity_card", "payload": {"kind": "generic", "name": "A"}}]}
    assert helper.manager.handle(scene) and helper.manager.director.active
    helper.say("One moment.")
    assert helper.manager.director.paused
    assert until(app, lambda: not helper.manager.director.paused)
