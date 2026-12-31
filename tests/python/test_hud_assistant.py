"""The pieces drawn for the assistant, and the rules between them. No desktop is touched."""

import threading
import time

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aurelia.control.operator import Ask
from aurelia.hud import priority as hud_priority
from aurelia.hud.ask import AskCard, Asker
from aurelia.hud.assistant import Assistant, outside_only
from aurelia.hud.storyboard import Storyboard, weave
from aurelia.mind.braid import Braid
from aurelia.mind.brain import Reply, ScriptedBrain
from aurelia.mind.commands import understand
from aurelia.reticle import space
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


def begun():
    """All that was to start in the background until now has started: they begin one after the other."""
    from aurelia import quiet
    last = quiet.start(threading.Thread(target=lambda: None, daemon=True))
    ends = time.monotonic() + 5
    while last.ident is None and time.monotonic() < ends:
        time.sleep(0.005)


@pytest.fixture
def helper(app, tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    # Full-screen tests exercise the decision to step aside, not the kernel call. If
    # pytest itself is made nice on Linux, an unprivileged run cannot restore it and
    # every later scheduler test inherits the altered priority. The real call is
    # covered on a disposable child process in test_hud_guide.py.
    monkeypatch.setattr(hud_priority, "take", lambda level, pid=0: True)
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
    made.asker.dismiss()
    made.close()                        # as the program ends it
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
    good, words = helper.cards.show("Falcon", 'root = Scene("Falcon", [w])\nw = Window("w", "Money", EntityCard("generic", "Falcon", "", [EntityField("b", "Budget", "$1")]))')
    assert good and until(app, lambda: "aurelia-card-1" in helper.manager.stories)
    story = helper.manager.stories["aurelia-card-1"]
    assert all(frame.isVisible() for frame in story.frames.values())  # at once, whatever is being said
    good, words = helper.cards.show("Bad", "this is not a card")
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


class Front:
    """A made-up full-screen app."""

    handle = 0

    def window(self):
        return self.handle


def test_it_makes_way_for_a_game_and_comes_back(app, helper):
    helper.fullscreen, helper.brain.released = Front(), 0
    helper.brain.release = lambda: setattr(helper.brain, "released", helper.brain.released + 1)
    helper.reticle.start()
    helper._mind_games()
    assert helper.reticle.on and not helper.aside
    helper.fullscreen.handle = 77
    helper._mind_games()
    assert not helper.reticle.on and helper.senses.paused and not helper.looks_away
    assert until(app, lambda: helper.brain.released == 1)
    helper.fullscreen.handle = 0
    helper._mind_games()
    assert helper.reticle.on and not helper.senses.paused


def test_she_never_comes_and_goes_without_end(app, helper):
    """Were she herself what looks like a full-screen app, each going would call her back."""
    helper.fullscreen = type("Herself", (), {"window": lambda self: 77 if helper.reticle.on else 0})()
    helper.reticle.start()
    seen = []
    for _ in range(20):
        helper._mind_games()
        seen.append(helper.reticle.on)
    assert sum(a != b for a, b in zip(seen, seen[1:])) <= 4 and all(seen[-12:])


def test_called_over_a_game_it_stays_with_that_one(app, helper):
    helper.fullscreen = Front()
    helper.reticle.start()
    helper.fullscreen.handle = 77
    helper._mind_games()
    helper.key("reticle")
    helper._mind_games()
    assert helper.reticle.on and not helper.aside
    helper.fullscreen.handle = 78  # another game
    helper._mind_games()
    assert helper.aside == 78
    helper.look_away(True)
    helper.fullscreen.handle = 0
    helper._mind_games()
    assert helper.senses.paused  # it was asked not to look, and still does not


def test_it_does_not_leave_in_the_middle_of_something(app, helper):
    helper.fullscreen, helper.fullscreen.handle = Front(), 0
    helper.reticle.start()
    helper.fullscreen.handle = 77
    helper.key("talk")
    helper._mind_games()
    assert not helper.aside
    helper.bar.dismiss()
    helper.set_step_aside(False)
    assert not helper.aside


def test_the_model_is_made_ready_as_soon_as_the_bar_opens(app, helper):
    ready = []
    helper.brain.warm = lambda: ready.append(1)
    helper.key("talk")
    assert until(app, lambda: ready == [1])
    helper.bar.dismiss()


def test_the_first_start_says_what_it_is_for_and_later_ones_do_not(app, helper):
    helper._welcome()
    assert "I am Aurelia" in helper.said[0]
    assert until(app, lambda: "aurelia-help" in helper.manager.stories)
    helper._welcome()
    assert len(helper.said) == 1
    helper.hear("what can I say?", typed=True)
    assert len(helper.said) == 2


def test_a_model_started_later_is_found(app, helper):
    helper.talk.brain = None
    helper.hear("Is the launch at risk?", typed=True)
    assert helper.talk.brain is helper.brain


def test_nothing_of_its_own_is_left_over_a_game(app, helper):
    helper.fullscreen = Front()
    helper.reticle.start()
    helper.help()
    assert until(app, lambda: any(helper.manager.surfaces()) and "aurelia-help" in helper.manager.stories)
    shown = len(helper.manager.surfaces())
    helper.make_way(5)
    helper.say("This is said, not shown.")
    helper.manager.handle({**helper.manager.stories["aurelia-help"].scene.model_dump(mode="json", exclude_none=True), "storyline_id": "late"})
    app.processEvents()
    assert helper.manager.surfaces() == [] and shown
    helper.come_back()
    assert helper.manager.stories["late"].state == "held" and helper.manager.dock.isVisible()
    assert helper.manager.stories["aurelia-help"].frames["help"].isVisible()


def test_a_long_sentence_fits_its_caption(app, helper):
    caption = helper.manager.caption
    caption.say("Short.")
    low = caption.height()
    caption.say("The Falcon release moves to Friday in your notes, while the mail from Sam still says Monday. " * 3, footnote="A picture went out")
    assert caption.height() > low and caption.height() >= 26 + caption._room + 20


def test_the_senses_know_of_a_window_before_it_is_on_the_screen(app, helper):
    told = []
    helper.senses.drawn = lambda: told.append(list(helper._solid))
    helper.cards.show("Falcon", 'root = Scene("Falcon", [w])\nw = Window("w", "Money", EntityCard("generic", "Falcon", "", [EntityField("b", "Budget", "$1")]))')
    assert until(app, lambda: "aurelia-card-1" in helper.manager.stories and told)
    frame, = helper.manager.stories["aurelia-card-1"].frames.values()
    box = lambda: tuple(round(v) for v in space.rect_to_pixels(QRectF(frame.geometry())))
    near = lambda: any(tuple(round(v) for v in one) == box() for one in told[-1])
    assert near()
    frame.move(frame.x() + 40, frame.y())   # with the pointer still: nothing else would tell
    assert near()
    frame.hide()
    assert not near()


def test_a_storyboard_that_came_by_itself_makes_room_for_what_comes_next(app, helper):
    from aurelia.mind.braid import Crossing
    crossing = Crossing("conflict", "t1", "t2", "Aiko", "hotel budget", "$900", "$1,200")
    helper._last_insight = -1e9
    helper._notice([crossing])
    assert helper.board.isVisible() and helper._board_came.isActive()
    helper._board_goes()
    assert not helper.board.isVisible()
    # One that the person opened stays.
    helper.toggle_board()
    helper._on_scene({"type": "SCENE_SPAWN", "storyline_id": "x", "title": "X", "windows": [], "briefing": {"beats": [{"say": "Hello."}]}})
    assert helper.board.isVisible()
    helper.toggle_board()


def seen(point, pinned=False, rect=(100, 100, 80, 20), kind="control"):
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    return Focus(Target(kind, rect, "Save", window="Letter"), locked=True, pinned=pinned, point=point)


def test_what_lies_hidden_under_her_own_window_is_never_held(helper):
    asked = []
    helper.senses.ask = lambda what, by=0: asked.append(what)
    helper._on_focus(seen((110, 110)))
    helper.key("pin")
    helper._on_focus(seen((110, 110), pinned=True))
    helper.key("pin")
    assert asked == ["pin", "unpin"]
    helper._solid = [(0, 0, 400, 400)]
    helper._on_focus(seen((120, 110)))              # something of an app, but one of her windows is over it
    assert helper._on.target is None
    helper.key("pin")
    assert asked[-1] == "unpin"
    helper._on_focus(seen((120, 110), pinned=True))  # held before the pointer went onto her window: still held
    assert helper._on.target is not None


def test_what_one_of_her_windows_hid_is_held_again_when_it_goes(helper):
    """The senses told it once and will not tell it again: the pointer has not moved."""
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    note = Target((300, 300, 400, 200), "panel", "access", text="The budget is 2000 euros", window="Notes")
    helper._solid = [(250, 250, 600, 400)]
    helper._on_focus(Focus(note, point=(400, 380)))
    assert not (helper._on and helper._on.target)
    helper._uncovered((400, 380))
    assert not (helper._on and helper._on.target)
    helper._solid = []
    helper._uncovered((400, 380))
    assert helper._on.target is note and helper._hidden is None


def test_the_box_comes_for_what_is_rested_on_and_not_for_a_whole_window(helper, app):
    helper._on_focus(seen((110, 110)))
    assert until(app, lambda: helper.visor.card.rect_of is not None, 1.5)
    helper._on_focus(seen((400, 300), rect=(0, 0, 5000, 5000), kind="panel"))
    assert not until(app, lambda: helper.visor.card.rect_of is not None, 0.5)
    helper.set_details(False)
    helper._on_focus(seen((110, 110)))
    assert not until(app, lambda: helper.visor.card.rect_of is not None, 0.5)


def test_a_number_said_after_a_scan_takes_the_pointer_there(helper, app):
    from aurelia.sense.snap import Target
    save, link = Target("control", (100, 100, 80, 20), "Save", window="Letter"), Target("link", (100, 200, 80, 20), "Manual", window="Letter")
    went = []
    helper._warp.disconnect()
    helper._warp.connect(lambda x, y: went.append((x, y)))
    helper.senses.everything = lambda timeout=12.0: [link, save]
    assert not helper._obey(understand("lock on to 2"), True)    # nothing is numbered yet
    helper.scan()
    assert until(app, lambda: helper.sweep.shown)
    assert "1 control and 1 link" in helper.said[-1]
    helper._obey(understand("lock on to 2"), True)
    assert went == [(140, 210)] and not helper.sweep.shown
    helper.scan("save button")
    assert until(app, lambda: len(went) == 2) and went[-1] == (140, 110)


def test_what_the_scholar_tells_reaches_the_hud(app, helper):
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    assistant = helper[0] if isinstance(helper, tuple) else helper
    look = Look(Target("image", (10, 10, 90, 90)), ("image",), 0.0)
    for state in ("analyzing", "named", "researching", "ready"):
        look.state = state
        assistant.research._on_told("state", look)      # must not raise: Qt would only print it
    assistant.research._on_told("notice", "New to me: lion.")


def test_windows_that_came_by_themselves_go_by_themselves(app, helper, monkeypatch):
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    assistant = helper[0] if isinstance(helper, tuple) else helper
    monkeypatch.setattr(module, "LEAVE_S", 0.2)
    here = [150, 150]
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(*here)))
    work = assistant.research
    look = Look(Target("image", (100, 100, 90, 90)), ("image", "", 1), 0.0, about="picture", name="lion", sort="animal", sure="sure", found=Found("lion", "animal", title="Lion", text="The lion is a large cat."))
    look.state = "ready"
    work.scholar.standing = look
    work._show(work.scholar.scene(look))
    up = lambda: (story := assistant.manager.stories.get(look.story)) is not None and story.state == "open"
    assert until(app, up)
    assistant.manager.director.stop()
    until(app, lambda: False, 1.2)
    assert up()                         # the pointer is still on it
    here[:] = [1500, 900]
    assert until(app, lambda: not up(), 5)


def test_her_windows_about_a_photo_stay_while_the_pointer_is_on_another_part_of_it(app, helper, monkeypatch):
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    assistant = helper[0] if isinstance(helper, tuple) else helper
    monkeypatch.setattr(module, "LEAVE_S", 0.2)
    here = [150, 150]
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(*here)))
    work = assistant.research
    photo = Look(Target("image", (100, 100, 600, 400)), ("image", "", 1), 0.0, about="picture", name="square", sort="place", sure="sure", found=Found("square", "place", title="Square", text="A square."))
    photo.state = "ready"
    spot = Look(Target("image", (130, 130, 40, 40)), ("image", "", 2), 0.0, about="picture", story=photo.story)     # a lamp post in it was rested on
    spot.whole = photo
    work.scholar.standing = spot
    work._show(work.scholar.scene(photo))
    up = lambda: (story := assistant.manager.stories.get(photo.story)) is not None and story.state == "open"
    assert until(app, up)
    assistant.manager.director.stop()
    here[:] = [620, 430]                # on to a tower at the other end of the photo
    until(app, lambda: False, 1.2)
    assert up()
    here[:] = [1500, 900]               # and off the photo altogether
    assert until(app, lambda: not up(), 5)


def test_what_lies_under_a_window_of_hers_is_not_looked_at_while_the_pointer_is_on_it(app, helper, monkeypatch):
    """The hand goes to a button of hers. The page behind that button is not what the person looks at: nothing is gone
    into, and what is up stays for the press."""
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    assistant = helper[0] if isinstance(helper, tuple) else helper
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(150, 150)))
    work, asked = assistant.research, []
    photo = Look(Target("image", (100, 100, 600, 400)), ("image", "", 1), 0.0, about="picture", name="tram", sort="vehicle", sure="sure", found=Found("tram", "vehicle", title="Tram", text="A tram."))
    photo.state = "ready"
    work.scholar.standing = photo
    work._show(work.scholar.scene(photo))
    up = lambda: (story := assistant.manager.stories.get(photo.story)) is not None and story.state == "open"
    assert until(app, up)
    assistant.manager.director.stop()
    monkeypatch.setattr(work.scholar, "on", lambda *given: asked.append(given[0] if given else None))
    field = Target("text", (0, 87, 1920, 945), "Photo. To get missing image descriptions, open the context menu.", app="msedge", window="Photo - Edge", pid=7)
    page = Focus(field, locked=True, rungs=(field, Target("window", (0, 0, 1920, 1040), "Photo - Edge", app="msedge", window="Photo - Edge", pid=7)), point=(1400, 500))
    story = assistant.manager.stories[photo.story]
    story.under_pointer.add(next(iter(story.frames)))       # the pointer is on her window
    work.on_focus(page)
    assert asked == [None] and up()
    story.under_pointer.clear()                             # and off it, on the page itself: now that is looked at
    work.on_focus(page)
    assert asked[-1] is field


def test_a_focus_she_makes_up_herself_is_not_another_picture(app, helper, monkeypatch):
    """Another picture came once this session, so the count of that stands at one. Then the hand goes to her button:
    the focus the HUD makes up for "on one of her own windows" knows no count, and what is up must stay for the press."""
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    assistant = helper[0] if isinstance(helper, tuple) else helper
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(150, 150)))
    work = assistant.research
    picture = Target("image", (100, 100, 600, 400))
    work.on_focus(Focus(picture, locked=True, rungs=(picture,), point=(150, 150), gone=1))      # the senses: another picture once
    photo = Look(picture, ("image", "", 1), 0.0, about="picture", name="harbour", sort="place", sure="sure", found=Found("harbour", "place", title="Harbour", text="A harbour."))
    photo.state = "ready"
    work.scholar.standing = photo
    work._show(work.scholar.scene(photo))
    up = lambda: (story := assistant.manager.stories.get(photo.story)) is not None and story.state == "open"
    assert until(app, up)
    assistant.manager.director.stop()
    left = []
    monkeypatch.setattr(work.record, "add", lambda kind, **facts: left.append((kind, facts.get("why"))))
    assert Focus(None).gone < 0
    work.on_focus(Focus(None, point=(1400, 500)))           # made up by the HUD: the pointer is on a window of hers
    work.on_focus(Focus(picture, locked=True, rungs=(picture,), point=(150, 150), gone=1))      # and back on the picture
    assert up() and not [w for k, w in left if k == "left"], left
    work.on_focus(Focus(picture, locked=True, rungs=(picture,), point=(150, 150), gone=2))      # now another one really is there
    assert ("left", "another picture is where it was") in left


def test_what_is_up_about_a_page_goes_when_the_page_changes(app, helper, monkeypatch):
    """Also when the pointer rests on one of her windows: a new page must not carry the last one's."""
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(150, 150)))
    work = helper.research
    page = lambda title: Target("window", (0, 0, 1000, 800), title, app="chrome", window=title, pid=7)
    look = Look(Target("image", (100, 100, 90, 90), window="Photos - Google Chrome", app="chrome", pid=7), ("image", "", 1), 0.0, about="picture", name="lion", sort="animal", sure="sure", found=Found("lion", "animal", title="Lion", text="The lion is a large cat."))
    look.state = "ready"
    work.scholar.standing, helper.beneath = look, page("Photos - Google Chrome")
    work._show(work.scholar.scene(look))
    up = lambda: (story := helper.manager.stories.get(look.story)) is not None and story.state == "open"
    assert until(app, up)
    helper.manager.director.stop()
    until(app, lambda: False, 1.2)
    assert up()
    helper.beneath = page("Google Earth - Google Chrome")
    assert until(app, lambda: not up(), 4)


def test_the_tray_menu_moves_large_files(app, helper, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QFileDialog, QMenu
    from aurelia.spatial.__main__ import _assistant_menu
    assistant = helper[0] if isinstance(helper, tuple) else helper
    asked = []
    monkeypatch.setattr(assistant.research, "_store", asked.append)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a: str(tmp_path)))
    menu = QMenu()
    _assistant_menu(menu, assistant, QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    next(a for a in menu.actions() if a.text().startswith("Put large files")).trigger()
    assert asked == [str(tmp_path)]


def test_the_clock_says_what_is_next(app, helper):
    from aurelia.mind.understanding import Attention
    clock = Attention("Taskbar", "", "Clock 5:15 PM 12/26/2026", "control", "", "")
    assert helper._known(clock) == (("Next", "nothing I know of", ""),)
    helper.guide.agenda.note("Dentist tomorrow at 10am")
    (what, value, _), = helper._known(clock)
    assert what == "Next" and "Dentist" in value and "tomorrow" in value


def test_ignoring_the_screen_is_silent_until_called_back(app, helper):
    played = []
    helper.sounds.played = played.append
    helper.senses.pause = lambda on: setattr(helper.senses, "paused", on)
    helper.key("ignore")
    assert helper.ignoring and helper.senses.paused and not helper.reticle.on and not helper.visor.on
    assert played == ["ignore"]
    said = len(helper.said)
    helper.say("The dentist is in ten minutes.")
    helper.sounds.play("notice")
    helper.key("scan")                                      # her other keys do nothing either
    helper._mind_games()                                    # no full-screen app is in front: that does not bring her back
    assert helper.ignoring and len(helper.said) == said and played == ["ignore"]
    assert until(app, lambda: not helper.manager.caption.isVisible(), 4)
    helper.key("ignore")
    assert not helper.ignoring and not helper.senses.paused
    assert until(app, lambda: "The dentist is in ten minutes." in helper.said)      # what came up is told then
    assert played[-1] == "back"


def test_talking_to_her_ends_the_ignoring_without_a_word(app, helper):
    helper.hear("ignore the screen", typed=True)
    assert helper.ignoring
    said = len(helper.said)
    helper.key("talk")
    assert not helper.ignoring and helper.bar.isVisible() and len(helper.said) == said
    helper.bar.dismiss()


def test_sounds_can_be_turned_off_and_stay_apart(app, helper, tmp_path):
    from aurelia.hud.sounds import NAMES, Sounds, make, write
    played = []
    sounds = Sounds(tmp_path, played=played.append)
    sounds._broken = True                                   # no loudspeaker is needed here
    assert sounds.play("lock") and not sounds.play("lock")  # not twice in a breath
    sounds.on = False
    assert not sounds.play("found") and played == ["lock"]
    assert set(make()) == set(NAMES)
    files = write(tmp_path / "made")
    assert all(path.stat().st_size > 1000 for path in files.values())
    helper.hear("turn off the sound effects", typed=True)
    assert not helper.sounds.on
    helper.hear("sounds on", typed=True)
    assert helper.sounds.on


def test_a_detail_gets_brackets_and_an_enlarged_picture(app, helper):
    import numpy
    from aurelia.mind.clearing import Cleared
    from aurelia.mind.dive import Detail
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    look = Look(Target("image", (60, 60, 400, 300)), ("p",), 0.0, about="picture", name="cyclist", sort="scene", sure="sure", state="ready", story="aurelia-found-9")
    helper.research.scholar.look = look
    given = []
    helper.senses.give = lambda inside, targets, turn=None: given.append(targets)
    hat = Detail("Giro bicycle helmet", "thing", 82, (10, 10, 80, 60), rect=(70, 70, 80, 60), rows={"Made by": "Giro, read off it"}, crop=numpy.zeros((60, 80, 3), numpy.uint8))
    look.details = [hat, Detail("chair", "thing", 53, (200, 200, 60, 60), rect=(260, 260, 60, 60), crop=numpy.zeros((60, 60, 3), numpy.uint8))]
    helper.research._on_told("detail", (look, hat))
    assert not given                    # while she is still at it the reticle stays with the picture
    look.layers.add("Finding the details")
    helper.research._on_told("deeper", look)
    assert [t.label for t in given[-1]] == ["Giro bicycle helmet"]      # and a guess is no reason to go there
    look.details = [hat]
    closeups = helper.research.closeups
    panel = helper.research.panel
    assert closeups.isVisible() and panel.isVisible() and [(row.mark, row.name, row.line) for row in panel.rows] == [("1", "Giro bicycle helmet", "Made by: Giro, read off it")]
    assert not panel.grab().isNull() and panel.geometry().right() == QGuiApplication.primaryScreen().availableGeometry().right() - 14     # with the research, at the edge
    assert given[-1][0].label == "Giro bicycle helmet" and given[-1][0].extra == {"detail": 0, "of": "aurelia-found-9"}
    assert not closeups.grab().isNull()
    number = Detail("Tail number PH-KZR", "number", 91, (10, 100, 60, 14), rect=(70, 160, 60, 14), rows={"Read": "PH-KZR", "How sure": "91%, 7 of 8 ways agree"}, how="lettering", crop=hat.crop)
    number.cleared = Cleared("PH-KZR", 0.91, hat.crop, hat.crop, [("Enlarged", "PH-KZR"), ("Sharpened", "PH-KZR")])
    look.details.append(number)
    helper.research._on_told("clearing", (look, number))
    assert "aurelia-clearing" in helper.manager.stories
    assert until(app, lambda: any(s.endswith("It reads P H - K Z R.") for s in helper.said)) and not any("percent" in s for s in helper.said)
    asked = Look(Target("image", (60, 60, 400, 300)), ("q",), 0.0, about="picture", name="tram")      # asked for, and no longer what is looked at
    hazy = Detail("Number 769", "number", 86, (10, 100, 60, 14), rect=(70, 160, 60, 14), rows={"Read": "769", "How sure": "7 of 8 ways agree"}, how="lettering", crop=hat.crop)
    hazy.cleared = Cleared("769", 0.86, hat.crop, hat.crop, [("Enlarged", "769"), ("Sharpened", "769")])
    asked.details = [hazy]
    helper.research._asked_to_clear = asked
    helper.research._on_told("clearing", (asked, hazy))
    assert until(app, lambda: any(s.startswith("It reads 7 6 9.") for s in helper.said)) and helper.research._asked_to_clear is None
    helper.research.scholar.look = None
    closeups.about = closeups.about.translated(5000, 0)     # the pointer is elsewhere
    helper.research._details_go()
    assert not closeups.isVisible()


def test_what_she_can_add_is_listed_and_got_when_asked(app, helper):
    asked = []
    helper.research.abilities._bring = lambda key: asked.append(key) or True
    helper.hear("what can you add?", typed=True)
    assert "aurelia-abilities" in helper.manager.stories
    helper.hear("download the image tools", typed=True)
    assert until(app, lambda: asked == ["sharpener"])


def test_waking_up_checks_each_part_and_says_what_is_missing(app, helper):
    from aurelia.hud.startup import Check, Startup
    lit, ended, late = [], [], iter([None, None, (True, "watching")])
    startup = Startup(helper, [Check("Sight", lambda: next(late)), Check("Voice", lambda: (False, "none"), "I have no voice"), Check("Broken", lambda: 1 / 0)], lit=lit.append, done=ended.append)
    startup._timer.setInterval(5)
    startup.start()
    assert until(app, lambda: ended)
    assert lit == [1, 2, 3] and ended == [["I have no voice"]]
    assert [ok for _, ok, _ in startup.lines] == [True, False, False] and not startup.grab().isNull()
    startup.close()


def test_the_real_checks_answer(app, helper):
    from aurelia.hud.startup import checks
    helper.senses.names_from = "at-spi"
    for check in checks(helper):
        ok, words = check.ask()
        assert isinstance(ok, bool) and words


def test_warnings_come_once_and_again_after_it_was_well():
    from aurelia.hud.startup import Watchman
    free = [100.0]
    man = Watchman(lambda: free[0])
    assert man.look({"battery": 60}, 0) == []
    assert man.look({"battery": 17}, 1) == ["The battery is down to 17 percent."] and man.look({"battery": 16}, 2) == []
    assert man.look({"battery": 16, "charging": 1}, 3) == [] and man.look({"battery": 17}, 4) != []
    assert man.look({"memory": 96}, 10) == [] and "Memory" in man.look({"memory": 96}, 31)[0]       # a moment is no warning
    free[0] = 2.0
    assert "2.0 gigabytes" in man.look({}, 40)[0]
    assert man.urgent == {"The disk is nearly full: 2.0 gigabytes are left."}       # a full disk cannot wait; it is said aloud


def test_a_warning_names_the_program_at_fault_and_only_the_urgent_is_said_aloud(app, helper):
    from aurelia.hud.startup import Watchman
    man = Watchman(lambda: 100.0, most=lambda what: {"memory": "chrome holds the most, 3.1 gigabytes", "flat out": "ffmpeg is using the most of it"}[what])
    assert man.look({"memory": 96}, 0) == [] and man.look({"memory": 96}, 21) == ["Memory is almost full: chrome holds the most, 3.1 gigabytes."] and not man.urgent
    assert man.look({"cpu": 99}, 30) == [] and man.look({"cpu": 99}, 100) == []                # a busy minute is no news
    assert man.look({"cpu": 99}, 121) == ["The processor has been flat out for a minute and a half: ffmpeg is using the most of it."]
    assert man.look({"cpu": 99}, 300) == [] and man.look({"cpu": 20}, 301) == []                # once, until it was well again
    assert Watchman(lambda: 100.0, most=lambda what: "").look({"memory": 96, "battery": 5}, 0) == ["The battery is at 5 percent. Plug in now, or save your work."]
    # On the HUD: the memory is a quiet line while she was not spoken to, the battery is said.
    helper.quiet, helper.said[:] = True, []
    lines = []
    helper.manager.caption.say = lambda text, **how: lines.append((text, how.get("tag")))
    helper.watchman = Watchman(lambda: 100.0, most=lambda what: "")
    helper.vitals.read = lambda fresh=1.0: {"memory": 96.0, "battery": 5.0}
    helper.watchman._since["memory"] = -100.0
    helper._tidy()
    assert helper.said == ["The battery is at 5 percent. Plug in now, or save your work."]
    assert ("Memory is almost full. Closing a program would help.", "HEADS UP") in lines


def test_short_questions_get_one_sentence(app, helper):
    helper.vitals.read = lambda fresh=1.0: {"cpu": 12.0, "memory": 40.0, "battery": 81.0, "charging": 0.0}
    for asked, part in (("what time is it?", "It is "), ("how is the battery?", "81 percent"), ("how's the computer doing?", "All is well"), ("how much memory is left", "40 percent")):
        helper.hear(asked, typed=True)
        assert part in helper.said[-1], asked


def test_a_window_replaced_while_it_opens_leaves_no_line_behind(app):
    from PySide6.QtCore import QPointF, QRect
    from aurelia.spatial.animator import Animator, Sweep
    sweeps = {}

    class Overlay:
        def set_sweep(self, key, sweep):
            sweeps.update({key: sweep}) if sweep else sweeps.pop(key, None)
    moves = Animator(Overlay())
    moves._run("a/b", 5000, lambda amount: moves.overlay.set_sweep("a/b", Sweep(QPointF(0, 0), QRect(9, 9, 50, 50), amount)))
    assert until(app, lambda: sweeps)
    moves.cancel("a/b")
    assert not sweeps and not moves.busy("a/b")


def test_the_detail_box_is_in_no_picture_she_takes(app, helper):
    card = helper.visor.card
    card._shown = "x"
    card.show()
    for left, top, wide, tall in ((400, 380, 320, 60), (400, 380, 320, 160)):         # and as it grows
        card.setGeometry(left, top, wide, tall)
        helper.visor._changed()
        assert any(b[0] <= left and b[1] <= top and b[0] + b[2] >= left + wide and b[1] + b[3] >= top + tall for b in helper._boxes)


def test_her_voice_changes_when_asked(app, helper, monkeypatch):
    from aurelia.mind import natural
    monkeypatch.setattr(natural.style, "name", "jane")
    monkeypatch.setattr(natural.style, "pace", 1.2)
    kept = {}
    monkeypatch.setattr(helper.guide, "keep", lambda name, value: kept.__setitem__(name, value))
    helper.hear("speak faster", typed=True)
    assert natural.style.pace == pytest.approx(1.32) and kept["voice_pace"] == 1.32
    helper.hear("speak a bit slower", typed=True)
    helper.hear("use another voice", typed=True)
    assert natural.style.name == "anna" and natural.style.pace == pytest.approx(1.2) and kept["voice_name"] == "anna"


def test_clear_the_screen_closes_every_window_of_hers(app, helper):
    from aurelia.mind.commands import understand
    from aurelia.spatial.storyteller import Story
    for words in ("clear the screen", "close all the windows", "close everything", "clean up", "close all your cards", "dismiss it all"):
        assert understand(words).name == "clear_windows", words
    for words in ("close the door", "clear this up", "clear the marks", "what is on the screen"):
        assert (understand(words) or understand("clear the marks")).name != "clear_windows", words
    for name in ("one", "two"):
        story = Story(name, name)
        story.entity("e", "A thing", "generic", "A thing", {"Is": "here"}, slot="secondary_right")
        helper._on_scene(story.build())
    app.processEvents()
    assert {"one", "two"} <= set(helper.manager.stories)
    run = helper.research.radar._run
    helper.hear("clear the screen", typed=True)
    app.processEvents()
    assert not [s for s, there in helper.manager.stories.items() if there.state == "open"] and helper.research.radar._run > run


def test_at_an_admin_prompt_she_waits_and_then_goes_on(app, helper):
    """It comes unasked, so nobody can tell her beforehand."""
    helper.senses.pause = lambda on: setattr(helper.senses, "paused", on)
    stopped = []
    helper.talk.stop = lambda: stopped.append(1)
    helper.reticle.start()
    helper.show_visor(True)
    away = [True]
    helper.reticle.cursor.away = lambda: away[0]
    helper.reticle.look_out()
    said = len(helper.said)
    assert helper.prompted and helper.senses.paused and stopped and not helper.visor.on
    helper.say("The dentist is in ten minutes.")
    helper._mind_games()
    assert len(helper.said) == said
    away[0] = False
    helper.reticle.look_out()
    assert not helper.prompted and not helper.senses.paused and helper.visor.on and helper.reticle.on
    assert until(app, lambda: "The dentist is in ten minutes." in helper.said)


def test_windows_left_open_do_not_hold_up_an_update_for_ever(helper):
    """An old copy found the newest version and never put it in: a window of hers was open, and nobody was there to close it."""
    from types import SimpleNamespace as Some
    helper.manager.stories["left"] = Some(state="open")
    try:
        helper.speaker.stop()
        helper._stirred = time.monotonic() - 30
        assert helper.busy_with() == "windows of mine are open"
        helper._stirred = time.monotonic() - 90
        assert helper.busy_with() == "" and helper._idle()
        helper._stirred = time.monotonic()
        assert helper.busy_with() == "the pointer moved"
    finally:
        del helper.manager.stories["left"]


def _jpeg_of(picture):
    import cv2
    return cv2.imencode(".jpg", picture)[1].tobytes()


def test_a_dimmed_picture_is_the_same_one_and_the_next_one_is_not():
    import numpy
    from aurelia.hud.research import another, glimpse
    lion, other = a_picture(3), a_picture(4)
    dimmed = (lion * 0.75).astype("uint8")
    faint, faint_other = (128 + (lion.astype("int16") - 128) // 12).astype("uint8"), (128 + (other.astype("int16") - 128) // 12).astype("uint8")
    assert another(glimpse(_jpeg_of(faint)), glimpse(_jpeg_of(faint_other))) and not another(glimpse(_jpeg_of(faint)), glimpse(_jpeg_of(faint)))
    assert not another(glimpse(_jpeg_of(lion)), glimpse(_jpeg_of(lion)))
    assert not another(glimpse(_jpeg_of(lion)), glimpse(_jpeg_of(dimmed)))
    assert another(glimpse(_jpeg_of(lion)), glimpse(_jpeg_of(other)))
    plain = numpy.full((120, 160, 3), 250, "uint8")
    assert another(glimpse(_jpeg_of(lion)), glimpse(_jpeg_of(plain)))          # the page scrolled on to white
    assert not another(glimpse(_jpeg_of(plain)), glimpse(_jpeg_of(plain)))


def a_picture(seed):
    """Blocks of colour on a slope of light, as a photo has them."""
    import numpy
    rng = numpy.random.default_rng(seed)
    across, down = numpy.meshgrid(numpy.linspace(-1, 1, 160), numpy.linspace(-1, 1, 120))
    turn = rng.uniform(0, 6.28)
    picture = numpy.repeat((120 + 80 * (across * numpy.cos(turn) + down * numpy.sin(turn)))[:, :, None], 3, 2)
    for _ in range(9):
        x, y, w, h = rng.integers(0, 120), rng.integers(0, 90), rng.integers(20, 60), rng.integers(15, 50)
        picture[y:y + h, x:x + w] = rng.integers(0, 255, 3)
    return picture.clip(0, 255).astype("uint8")


def test_her_windows_go_once_the_picture_is_gone_though_the_pointer_rests_on_them(app, helper, monkeypatch):
    """Reported: windows from an earlier picture stayed up and blocked the screen. The pointer was on one of them."""
    import numpy
    from types import SimpleNamespace as Some
    from aurelia.hud import research as module
    from aurelia.mind.lookup import Found
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    monkeypatch.setattr(module, "THERE_MS", 60)
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: module.QPoint(150, 150)))      # on the picture, and so near her windows
    shown = [a_picture(5)]
    helper.senses.look = lambda box=None, longest=None, timeout=6.0: Some(jpeg=_jpeg_of(shown[0]), hidden=0)
    work = helper.research
    work._there.setInterval(60)
    look = Look(Target("image", (100, 100, 90, 90), window="Photos - Google Chrome", app="chrome", pid=7), ("image", "", 1), 0.0, about="picture", name="lion", sort="animal", sure="sure",
                found=Found("lion", "animal", title="Lion", text="The lion is a large cat."))
    look.state = "ready"
    work.scholar.standing = look
    work._show(work.scholar.scene(look))
    up = lambda: (story := helper.manager.stories.get(look.story)) is not None and story.state == "open"
    assert until(app, up)
    helper.manager.director.stop()
    until(app, lambda: False, 0.8)
    assert up()                         # it is still there, and so are they
    shown[0] = (shown[0] * 0.8).astype("uint8")
    until(app, lambda: False, 0.5)
    assert up()                         # dimmed by the page: the same picture
    shown[0] = a_picture(6)
    assert until(app, lambda: not up(), 4)


def test_without_a_model_she_answers_from_the_box_the_pointer_is_in(app, helper):
    """Asked what a text says, she says it at once, and a yes takes up what she offered."""
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    mail = ("Hi Luke, the Kyoto trip is nearly set. We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. "
            "The hotel budget is $1,200 for the stay. Please confirm the dinner on Friday at 7pm by tomorrow.")
    line = "The hotel budget is $1,200 for the stay."
    word = Target("word", (300, 210, 50, 16), label="$1,200", text=line, window="Trip - Mail", app="mail", extra={"boxed": True})
    row = Target("line", (100, 210, 500, 16), label=line, text=line, window="Trip - Mail", app="mail", extra={"boxed": True})
    paragraph = Target("text", (100, 190, 500, 80), label=mail[:60], role="paragraph", text=mail, window="Trip - Mail", app="mail")
    window = Target("window", (0, 0, 1400, 900), label="Trip - Mail", window="Trip - Mail", app="mail")
    said = []
    helper.say = said.append
    helper.talk.brain = None
    helper._on_focus(Focus(word, True, False, (word, row, paragraph, window), (320, 218)))
    assert helper.box is paragraph
    readings = helper._readings()
    rows = dict((name, value) for name, value, _ in readings.known)
    assert readings.title == "WORD" and rows["Says"] == "$1,200" and rows["Is"] == "an amount of money, the budget"
    helper.hear("what does this say", typed=True)
    assert said and said[0].startswith("In short:") and any("confirm the dinner" in s for s in said)
    said.clear()
    helper.hear("how much is the hotel?", typed=True)
    assert said == ["It says: The hotel budget is $1,200 for the stay."]
    helper._on_focus(Focus(paragraph, True, False, (paragraph, window), (320, 236)))       # between the lines: the box as a whole
    readings = helper._readings()
    assert readings.title == "TEXT" and "Kyoto" in dict((n, v) for n, v, _ in readings.known)["Says"]
    looked = []
    helper.research.obey = lambda order: looked.append(order) or True
    said.clear()
    helper.hear("who is Granvia", typed=True)
    assert said == ["It says: We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia."]         # the text names it: that is the answer
    helper.hear("who is Napoleon", typed=True)
    assert "look up Napoleon" in said[-1] and helper.chat.offer is not None
    helper.hear("yes", typed=True)
    assert [(o.name, o.text) for o in looked] == [("look_up", "Napoleon")]


def test_lay_this_out_makes_a_card_of_the_box_and_its_buttons_are_her_own_orders(app, helper):
    from aurelia.mind.commands import Command, understand
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    assert understand("lay this out").name == "lay_out" and understand("break this down").name == "lay_out"
    mail = ("The Kyoto trip is nearly set. We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. "
            "Please confirm the dinner on Friday at 7pm by tomorrow.")
    word = Target("word", (300, 300, 60, 18), label="Kyoto", text="The Kyoto trip is nearly set.", app="mail", window="Trip - Mail", extra={"boxed": True})
    box = Target("text", (200, 250, 600, 160), label=mail[:120], role="paragraph", text=mail, app="mail", window="Trip - Mail")
    window = Target("window", (0, 0, 1400, 900), label="Trip - Mail", window="Trip - Mail", app="mail")
    helper.say = lambda words: None
    helper._on_focus(Focus(word, True, False, (word, box, window), (320, 305)))
    shown = []
    helper.cards.show = lambda title, ui, name="", call="": (shown.append((title, ui)), (True, "It is on the HUD as card 1."))[1]
    helper.hear("lay this out", typed=True)
    assert shown and "MapPin" in shown[0][1] and "Timeline" in shown[0][1]
    obeyed = []
    helper._obey = lambda order, typed: obeyed.append(order) or True
    helper.cards.title = lambda story: "Trip - Mail"
    helper._on_outbound({"type": "USER_ACTION", "storyline_id": "aurelia-card-1", "action_id": "look_up:Hotel Granvia"})
    assert obeyed == [Command("look_up", "Hotel Granvia")]


def test_her_windows_keep_off_the_text_that_is_being_read(app, helper):
    """The detail box takes the side of the word where it hides least of the paragraph, and windows keep clear of the paragraph."""
    from PySide6.QtCore import QRect
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    mail = "We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. " * 6
    window = Target("window", (20, 20, 760, 740), label="Trip - Mail", window="Trip - Mail", app="mail")
    paragraph = Target("text", (60, 250, 680, 200), label=mail[:60], role="paragraph", text=mail, window="Trip - Mail", app="mail")
    helper.say = lambda words: None
    helper.show_visor(True)
    covered = {}
    for name, y in (("first", 254), ("last", 430)):
        word = Target("word", (340, y, 50, 16), label="Kyoto", text="We fly from Tokyo to Kyoto", window="Trip - Mail", app="mail", extra={"boxed": True})
        helper._on_focus(Focus(word, True, False, (word, paragraph, window), (360, y + 8)))
        helper._show_detail()
        helper._readings()
        helper.visor.sync()
        card = helper.visor.card.geometry()
        covered[name] = card.intersected(QRect(60, 250, 680, 200)).height()
        assert helper.visor.card.reading == QRect(60, 250, 680, 200)
        assert helper._room()[1][0] == ((60, 250, 680, 200), 1.0)
    # On the first line it opens upwards and on the last downwards: next to nothing of the paragraph is under it.
    assert covered["first"] <= 40 and covered["last"] <= 40, covered


def test_where_a_text_fills_the_screen_her_windows_hide_as_little_of_it_as_can_be(app, helper):
    from PySide6.QtCore import QRect
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    from aurelia.spatial.rails import Piece, arrange
    mail = "We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. " * 12
    window = Target("window", (0, 0, 800, 800), label="Trip - Mail", window="Trip - Mail", app="mail")
    page = Target("text", (20, 60, 760, 700), label=mail[:60], role="paragraph", text=mail, window="Trip - Mail", app="mail")
    word = Target("word", (340, 204, 50, 16), label="Kyoto", text="We fly from Tokyo to Kyoto", window="Trip - Mail", app="mail", extra={"boxed": True})
    helper.say = lambda words: None
    helper._on_focus(Focus(word, True, False, (word, page, window), (360, 212)))
    keep, subject = helper._room()
    assert subject[0] == ((20, 60, 760, 700), 1.0)
    spots = arrange((0, 0, 800, 800), [Piece("a", 160), Piece("b", 96)], keep, subject)
    assert len(spots) == 2 and not any(QRect(*spot.rect).intersects(QRect(190, 152, 340, 120)) for spot in spots.values())     # never the place one looks at
    button = Target("control", (340, 204, 80, 24), label="Save", window="Trip - Mail", app="mail")
    helper._on_focus(Focus(button, True, False, (button, window), (360, 212)))
    assert helper._room()[1] == [((0, 0, 800, 800), 0.5)]               # on a button nothing is being read


def test_what_was_copied_is_read_when_asked_and_is_what_this_means_for_a_while(app, helper):
    from PySide6.QtGui import QGuiApplication
    from aurelia.hud import assistant as module
    from aurelia.mind.commands import understand
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    for said, name in (("what did I copy", "copied"), ("read what I copied", "copied"), ("what's in my clipboard", "copied"), ("summarize the selection", "copied"),
                       ("what does what I copied say", "copied"), ("lay out what I copied", "lay_out_copied"), ("make a card from my clipboard", "lay_out_copied"),
                       ("lay this out", "lay_out")):
        assert understand(said).name == name, said
    said, noted = [], []
    helper.say = said.append
    helper.research.record.add = lambda kind, **more: noted.append((kind, more))
    board = QGuiApplication.clipboard()
    board.setText("")
    helper.hear("what did I copy", typed=True)
    assert said == ["Nothing is copied. Mark the text, copy it, and ask again."]
    board.setText("hunter2-Xy9!kLm")
    helper.hear("what did I copy", typed=True)
    assert said[-1] == "That looks like a password or a key. I leave it alone." and helper._copied is None
    board.setText("Kyoto")
    helper.hear("what did I copy", typed=True)
    assert said[-1] == "You copied “Kyoto”."
    mail = ("The Kyoto trip is nearly set. We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. "
            "The hotel is 1,200 dollars. Please confirm the dinner on Friday at 7pm by tomorrow.")
    board.setText(mail)
    del said[:]
    helper.hear("what did I copy", typed=True)
    assert said and said[0].startswith("In short:") and any("confirm the dinner" in line for line in said)
    assert ("copied", {"chars": len(mail)}) in noted and "Granvia" not in str(noted)      # that it was read, and never what it said
    assert "Granvia" not in helper.braid.words(9, 9)                 # and it is no part of the story
    assert "They copied a text" in helper._context("and the dinner?")[0]      # a model that is asked next is told of it
    brain, helper.talk.brain = helper.talk.brain, None
    del said[:]
    helper.hear("how much is the hotel", typed=True)                 # "this" is what was copied, for now
    assert said and "1,200" in " ".join(said)
    del helper.say                                                  # her own way of saying, with its note in the record
    spoken = []
    helper.speaker.say = spoken.append
    del noted[:]
    helper.hear("what does it ask", typed=True)
    assert spoken and "confirm the dinner" in spoken[0]
    assert ("said", {"text": "(about what was copied: not written down)"}) in noted and "dinner" not in str(noted).replace("what does it ask", "")
    helper.say = said.append
    helper.talk.brain = brain
    shown = []
    helper.cards.show = lambda title, ui, name="", call="": (shown.append((title, ui)), (True, "It is on the HUD as card 1."))[1]
    helper.hear("lay out what I copied", typed=True)
    assert shown and shown[0][0] == "What you copied" and "Timeline" in shown[0][1]
    button = Target("control", (340, 204, 80, 24), label="Save", window="Notes", app="notes")
    helper._on_focus(Focus(button, True, False, (button,), (360, 212)))
    assert helper._copied is None                                   # the reticle went on: the screen is meant again
    board.setText(mail)
    helper.hear("what did I copy", typed=True)
    helper._copied = (helper._copied[0], helper._copied[1] - module.COPIED_S - 1)
    assert helper._scene_now().box != mail                           # and after two minutes too
    for secret, is_one in (("password: tulips", True), ("-----BEGIN OPENSSH PRIVATE KEY-----\nabc", True), ("sk_live_51H8xYzAbCdEfGhIjKlMnOp", True),
                           ("https://example.com/a/b?c=D1", False), ("antidisestablishmentarianism", False), ("Meet at 7pm tomorrow", False), ("2026-12-28", False)):
        assert module.secret_like(secret) is is_one, secret


def test_her_windows_about_what_was_copied_stand_beside_the_window_in_front(helper):
    """Seen in the real program: the card and the map for a copied mail lay over the editor, with the desktop free beside it."""
    import time as clock

    from aurelia.sense.snap import Target
    helper._on = None
    helper.beneath = Target("window", (100, 80, 900, 600), label="mail.txt", app="gedit")
    helper._last_window = None
    assert helper._room()[1] == []
    helper._copied = ("We fly to Oslo on 9 February.", clock.monotonic())
    _, soft = helper._room()
    assert [tuple(round(v) for v in box) for box, _ in soft] == [(100, 80, 900, 600)]
    helper._copied = ("We fly to Oslo on 9 February.", clock.monotonic() - 10_000)
    assert helper._room()[1] == []                   # long ago: no longer what is talked about


def test_the_list_of_keys_goes_once_one_has_read_it_and_moved_on(helper):
    """Seen in the real program: the list stood for a minute and a half over what was looked at."""
    import time as clock

    from aurelia.hud import assistant as module
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    taken = []
    helper._take_back = taken.append
    helper.say = lambda sentence: None
    helper._covered = lambda point: False               # wherever the list lands on this screen, the pointer is not on it
    helper.help()
    button = Target("control", (300, 300, 80, 30), label="Save", app="notes", window="Notes")
    helper._on_focus(Focus(button, point=(320, 310), locked=True, rungs=(button,)))
    assert taken == []                                      # just put up: it stays while it is read
    helper._help_since = clock.monotonic() - module.HELP_READ_S - 1
    other = Target("control", (500, 300, 80, 30), label="Open", app="notes", window="Notes")
    helper._on_focus(Focus(other, point=(520, 310), locked=True, rungs=(other,)))
    assert taken == [f"{module.OWN}help"] and helper._help_since == 0.0
    helper.help()
    helper._help_since = clock.monotonic() - module.HELP_READ_S - 1
    helper._covered = lambda point: True                # with the pointer on the list itself it is being read: it stays
    helper._on_focus(Focus(button, point=(320, 310), locked=True, rungs=(button,)))
    assert taken == [f"{module.OWN}help"]


def test_a_timer_is_set_asked_after_rings_and_is_taken_away(helper):
    import time as clock

    from aurelia.mind.commands import understand
    for said, name in (("set a timer for 10 minutes", "timer"), ("timer 5 min", "timer"), ("start a countdown of an hour", "timer"), ("wake me in 20 minutes", "timer"),
                       ("how long is left", "timer_left"), ("how much time is left on the timer", "timer_left"), ("cancel the timer", "timer_off"), ("stop all timers", "timer_off"),
                       ("remind me in 20 minutes to call Sam", "remind")):
        assert understand(said).name == name, said
    said, played = [], []
    helper.say = said.append
    helper.sounds.play = played.append
    helper.hear("set a timer for 10 minutes for the pasta", typed=True)
    assert said == ["10 minutes for the pasta, starting now."] and len(helper._timers) == 1
    helper.hear("how long is left", typed=True)
    assert said[-1].startswith(("10 minutes left for the pasta.", "9 minutes left for the pasta."))
    helper.hear("set a timer for a while", typed=True)
    assert said[-1].startswith("For how long?") and len(helper._timers) == 1
    helper.ignoring = True                                  # it was asked for: it rings also while she leaves the screen alone
    helper._timers = [(clock.monotonic() - 0.1, "the pasta")]
    helper._tick()
    assert said[-1] == "Time is up: the pasta." and played == ["timer"] and helper._timers == [] and helper.ignoring
    helper.ignoring = False
    helper.hear("cancel the timer", typed=True)
    assert said[-1] == "No timer was running."
    helper.hear("timer 5 min", typed=True)
    helper.hear("stop all timers", typed=True)
    assert said[-1] == "The timer is off." and helper._timers == []


def test_a_sum_is_answered_at_once_also_with_a_model(helper):
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    said = []
    helper.say = said.append
    helper.talk.brain = type("Brain", (), {"name": "a model"})()
    helper.talk.hear = lambda text: said.append(f"(to the model: {text})")
    amount = Target("word", (300, 300, 60, 20), label="$1,200", text="Three nights, budget $1,200.", app="notes", window="Notes")
    helper._on_focus(Focus(amount, point=(320, 310), locked=True, rungs=(amount,)))
    helper.hear("what is 15% of this", typed=True)
    assert said == ["15% of $1,200 is $180."]
    helper.hear("why is the sky blue", typed=True)
    assert said[-1] == "(to the model: why is the sky blue)"


def test_everyday_orders_are_understood_and_sayings_are_left_alone():
    from aurelia.mind.commands import understand
    wanted = {"what time is it in Tokyo": ("time_in", "Tokyo"), "what is the time difference to New York": ("time_in", "New York"), "how far is it from Tokyo": ("route", "it from Tokyo"), "put this on the map": ("map", "this"),
              "how far is Kyoto": ("far", "Kyoto"), "how far away is Osaka": ("far", "Osaka"), "what did I miss": ("missed", None), "what abilities do you have": ("abilities", None),
              "remind me about this": ("remind", "this"), "add this to my schedule": ("remind", "this to my schedule"), "remind me to call Sam at 5": ("remind", "call Sam at 5"),
              "open notepad": ("open_app", "notepad"), "open the storyboard": ("board", None), "start research": ("research_on", None), "copy the line": ("copy", None),
              "type hello world": ("type", "hello world"), "double click": ("click", None), "right-click this": ("click", None), "scroll down a lot": ("scroll", None), "page up": ("scroll", None),
              "take a note: buy milk": ("note", "buy milk"), "note that the hotel is booked": ("note", "the hotel is booked"), "show my notes": ("notes", None), "count the words": ("counts", None),
              "spell this": ("spell", None), "press ctrl s": ("press", "ctrl s"), "hit escape": ("press", "escape"), "press this": ("click", None), "switch to gedit": ("switch", "gedit"),
              "bring the browser forward": ("switch", "browser"), "close this tab": ("close_window", "tab"), "set a timer for 5 minutes": ("timer", "5 minutes")}
    for said, (name, text) in wanted.items():
        order = understand(said)
        assert order is not None and order.name == name and (text is None or order.text == text), (said, order)
    for said in ("go to sleep", "run the tests", "type", "start the engine", "press on regardless", "why is the sky blue"):
        assert understand(said) is None, said


def test_distances_the_time_elsewhere_and_a_reminder_of_what_the_reticle_is_on(helper):
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    said, shown = [], []
    helper.say = said.append
    helper.guide.show = lambda showing, quiet=False: shown.append(showing)
    helper.hear("how far is Paris from London", typed=True)
    assert said[-1].startswith("London is 344 km north-west of Paris, 214 miles") and len(shown) == 1
    helper.hear("how far is Tokyo", typed=True)         # from the place asked about last
    assert said[-1].startswith("Tokyo is ") and "of London" in said[-1]
    helper.hear("how far is that in miles", typed=True)     # no place: left to the sums, or to thinking
    assert not said[-1].startswith("in miles")
    helper.hear("what time is it in Tokyo", typed=True)
    assert said[-1].startswith("It is ") and "in Tokyo" in said[-1] and ("ahead of you" in said[-1] or "behind you" in said[-1] or "same time" in said[-1])
    word = Target("word", (300, 300, 60, 20), label="January", text="Dinner at Kikunoi is on 5 January at 7pm.", app="notes", window="Notes")
    helper._on_focus(Focus(word, point=(320, 310), locked=True, rungs=(word,)))
    helper.hear("remind me of this", typed=True)
    assert said[-1].startswith("Dinner at Kikunoi") and "I will speak up" in said[-1]
    helper._on_focus(Focus(None, point=(5, 5)))
    helper.attention = None
    helper.hear("remind me of this", typed=True)
    assert said[-1] == "Remind you of what? Rest the reticle on it, or say it."


def test_copying_counting_spelling_notes_and_what_was_missed(helper):
    from PySide6.QtGui import QGuiApplication

    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    said = []
    helper.say = said.append
    line = "Three nights at the Hotel Granvia, budget $1,200."
    word = Target("word", (300, 300, 60, 20), label="Granvia", text=line, app="notes", window="Notes")
    helper._on_focus(Focus(word, point=(320, 310), locked=True, rungs=(word,)))
    helper.hear("copy this", typed=True)
    assert QGuiApplication.clipboard().text() == "Granvia" and said[-1] == "Copied “Granvia”."
    helper.hear("copy the line", typed=True)
    assert QGuiApplication.clipboard().text() == line
    assert said[-1] == f"Copied “{line}”"
    helper.hear("spell this", typed=True)
    assert said[-1] == "G, R, A, N, V, I, A."
    helper.hear("how many words is this", typed=True)
    assert said[-1].startswith("This line has 8 words and 49 characters, in 1 sentence.")
    helper.hear("what did I miss", typed=True)
    assert said[-1] == "Nothing came up that I have not told you."
    helper.hear("show my notes", typed=True)
    assert said[-1].startswith("You have given me no notes yet.")
    helper.hear("take a note: buy rail passes by Friday", typed=True)
    helper.hear("show my notes", typed=True)
    assert said[-1] == "You have 1 note. The latest: buy rail passes by Friday"


def test_asked_outright_she_answers_also_while_she_ignores_the_screen(helper):
    spoken = []
    helper.speaker.say = spoken.append
    helper.ignore_screen(True)
    spoken.clear()
    helper.say("A thing she noticed herself.")
    assert spoken == []                                 # not asked for: kept for later
    helper.hear("what time is it", typed=True)
    assert len(spoken) == 1 and spoken[0].startswith("It is ")
    helper.hear("what time is it", typed=False)         # heard, and not called by name: a film may have said it
    assert len(spoken) == 2 or helper.ignoring
    helper.ignore_screen(False)


def test_a_click_a_key_and_typing_by_word_go_through_the_operator(helper):
    import threading
    from contextlib import contextmanager
    from types import SimpleNamespace

    done, said, worded = [], [], []
    helper.say = said.append
    helper._speak = SimpleNamespace(emit=said.append)
    view = SimpleNamespace(id="v1", corner=(0, 0), scale=1.0)

    class Hand:
        def begin(self): done.append(("begin",))
        def windows(self): return [{"title": "trip_notes.txt - gedit", "app": "gedit", "private": False}, {"title": "Bank", "app": "browser", "private": True}]
        def see(self, window, picture=True): return SimpleNamespace(ok=True, view=view, text="")
        def click(self, view, **how): done.append(("click", how["x"], how["y"], how["button"], how["count"])); return SimpleNamespace(ok=True, text="")
        def scroll(self, view, way, amount, **where): done.append(("scroll", way, amount)); return SimpleNamespace(ok=True, text="")
        def type_text(self, view, text, **how): done.append(("type", text)); return SimpleNamespace(ok=True, text="")
        def press(self, view, keys, intent=""): done.append(("press", keys)); return SimpleNamespace(ok=False, text="Not done: I am set to only look. A person has to do this.")
        def open(self, what): done.append(("open", what)); return SimpleNamespace(ok=True, text="")
        def focus(self, window): done.append(("focus", window)); return SimpleNamespace(ok=True, text="")
        def close(self): pass

        @contextmanager
        def at_a_word(self):
            worded.append(True)
            yield

    helper.operator = Hand()
    helper.talk.brain = None                            # with a model, "open …" is the model's to work out
    from aurelia.sense.watch import Focus
    helper._on = Focus(None, point=(640, 360))

    def ask(text):
        helper.hear(text, typed=True)
        begun()
        for thread in [t for t in threading.enumerate() if t.name == "aurelia-hand"]:
            thread.join(5)
    ask("double click this")
    ask("right-click")
    ask("scroll down a lot")
    ask("page down")
    ask("type Dear Sam, see you Friday.")
    ask("press ctrl shift t")
    ask("open notepad")
    ask("switch to gedit")
    acts = [d for d in done if d[0] != "begin"]
    assert acts == [("click", 640.0, 360.0, "left", 2), ("click", 640.0, 360.0, "right", 1), ("scroll", "down", 15), ("press", ["pagedown"]), ("type", "Dear Sam, see you Friday."),
                    ("press", ["ctrl", "shift", "t"]), ("open", "notepad"), ("focus", "gedit")]
    assert len(worded) == 8 and "Not done: I am set to only look." in said and "Opening notepad." in said and "Here is gedit." in said
    done.clear()
    helper.hear("switch to the bank", typed=True)       # a private window, and one that is not there: not hers to bring up
    helper.hear("switch to dark mode", typed=True)
    assert [d for d in done if d[0] == "focus"] == []


def test_she_names_the_picture_when_asked_what_it_is_and_says_plainly_what_she_lacks(helper):
    from aurelia.mind.eyes import Guess, Sight
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    from aurelia.sense.watch import Focus
    said = []
    helper.say = said.append
    helper.talk.brain = None                            # with a model these are the model's to answer
    for asked, answer in (("how sure are you", "I have named nothing here"), ("lock on to 3", "Nothing is marked yet."), ("compare this with the last one", "I have looked at no picture yet"),
                          ("no, that is the Moon", "Rest on what you mean first"), ("find one for sale", "Rest on the thing you mean first")):
        helper.hear(asked, typed=True)
        assert said[-1].startswith(answer), (asked, said[-1])
    picture = Target("image", (100, 100, 400, 300), window="Photos", app="photos")
    helper._on_focus(Focus(picture, point=(300, 250), locked=True, rungs=(picture,)))
    look = Look(picture, ("k",), 0.0, about="picture", name="Samoyed or Maltese", sort="dog", sure="likely", sight=Sight((Guess("Samoyed", "dog", 0.2), Guess("Maltese", "dog", 0.18))))
    helper.research.scholar.look = look
    helper.hear("what is this", typed=True)
    assert said[-1].startswith("It looks like a Samoyed in Photos, but I am only ") or said[-1] == "That is a Samoyed in Photos."
    helper.hear("find one for sale", typed=True)
    assert said[-1] == "I look for things for sale, not for animals."
    look.name, look.sort, look.sure = "Mia", "own", "sure"
    helper.hear("what is this", typed=True)
    assert said[-1] == "That is Mia: you told me so."
    helper._on_focus(Focus(None, point=(900, 600)))         # off the picture: the name is not for what is here now
    helper.attention = None
    helper.hear("what is this", typed=True)
    assert said[-1] == "The reticle is on nothing I can name."


def test_a_word_is_changed_and_a_map_is_steered_and_searched_by_word(helper):
    import threading
    from contextlib import contextmanager
    from types import SimpleNamespace
    from aurelia.mind.understanding import Attention
    from aurelia.sense.watch import Focus

    done, said = [], []
    helper.say = said.append
    helper._speak = SimpleNamespace(emit=said.append)
    field = SimpleNamespace(ref="e7", role="ComboBox", name="Search Google Maps", inside="", rect=(40, 60, 300, 30), protected=False)
    bar = SimpleNamespace(ref="e1", role="Edit", name="Address and search bar", inside="", rect=(200, 10, 900, 30), protected=False)
    view = SimpleNamespace(id="v1", corner=(0, 0), scale=1.0, elements={"e1": bar, "e7": field})
    fine = SimpleNamespace(ok=True, text="")

    class Hand:
        def begin(self): pass
        def windows(self): return []
        def see(self, window, picture=True): return SimpleNamespace(ok=True, view=view, text="")
        def click(self, view, **how): done.append(("click", how["count"])); return fine
        def scroll(self, view, way, amount, **where): done.append(("scroll", way, amount)); return fine
        def drag(self, view, x, y, to_x, to_y, intent=""): done.append(("drag", round(to_x - x), round(to_y - y))); return fine
        def type_text(self, view, text, ref="", replace_all=False, intent=""): done.append(("type", text, ref, replace_all)); return fine
        def press(self, view, keys, intent=""): done.append(("press", keys)); return fine
        def close(self): pass

        @contextmanager
        def at_a_word(self):
            yield

    helper.operator = Hand()
    helper.talk.brain = None
    helper._on = Focus(None, point=(640, 360))

    def ask(text):
        helper.hear(text, typed=True)
        begun()
        for thread in [t for t in threading.enumerate() if t.name == "aurelia-hand"]:
            thread.join(5)
        acts = list(done)
        done.clear()
        return acts
    helper.attention = Attention("Peru notes - Writer", "soffice", "Tuesday", "word", "We leave on Tuesday.", "We leave on Tuesday.")
    assert ask("replace this with Thursday") == [("click", 2), ("type", "Thursday", "", False)]
    assert ask("delete this word") == [("click", 2), ("press", ["delete"])]
    assert ask("make this bold") == [("click", 2), ("press", ["ctrl", "b"])]
    assert ask("select this paragraph") == [("click", 3)] and ask("undo") == [("press", ["ctrl", "z"])] and ask("save the document") == [("press", ["ctrl", "s"])]
    climbed = []
    helper.senses.ask = lambda what, *more: climbed.append((what, *more))
    assert ask("zoom in") == [] and climbed == [("climb", -1)]                          # off a map: her own hold, as it always was
    helper.attention = Attention("Machu Picchu - Google Maps", "chrome", "", "shape", "", "")
    assert ask("zoom in") == [("scroll", "up", 4)] and ask("zoom out a lot") == [("scroll", "down", 6)]
    assert ask("pan left") == [("drag", 300, 0)] and ask("move the map north a bit") == [("drag", 0, 140)]
    assert ask("search the map for Cusco") == [("type", "Cusco", "e7", True), ("press", ["enter"])]             # the app's own search field, and never the address bar
    view.elements = {"e1": bar}
    assert ask("fly to Lima on the map") == [("press", ["/"]), ("type", "Lima", "", False), ("press", ["enter"])]


def test_another_voice_that_is_not_here_yet_is_fetched_and_said_so(app, helper, monkeypatch):
    from aurelia.mind import natural
    monkeypatch.setattr(natural.style, "name", natural.ANGERONA)
    monkeypatch.setattr(helper.guide, "keep", lambda name, value: None)
    said, fetched = [], []
    monkeypatch.setattr(helper, "say", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(helper, "_fetch_voice", lambda: fetched.append(natural.style.name))
    helper.voice_choice, helper._fetching = "natural", False
    monkeypatch.setattr(natural, "vera_installed", lambda: False)
    helper.set_style("jane")
    assert "one more package" in said[-1] and not fetched
    monkeypatch.setattr(natural, "vera_installed", lambda: True)
    monkeypatch.setattr(natural, "ready", lambda: False)
    monkeypatch.setattr(natural, "megabytes", lambda: 240)
    helper.set_style("anna")
    for _ in range(50):
        if fetched:
            break
        time.sleep(0.01)
    assert "fetching that voice, 240 megabytes" in said[-1] and fetched == ["anna"]
    helper._fetching = False
    helper.set_style(natural.ANGERONA)              # her own needs nothing more
    assert said[-1] == "This is how I sound now."


def test_quiet_what_she_notices_is_one_line_and_kept_and_said_when_spoken_to(app, helper):
    noted = []
    helper.manager.caption.say = lambda text, **more: noted.append((text, more.get("tag")))
    assert helper.quiet and helper.research.scholar.quiet               # as she comes: she speaks when spoken to
    helper.remark("Two notes disagree on the budget.")
    assert noted == [("Two notes disagree on the budget.", "NOTICED")] and "Two notes disagree on the budget." not in helper.said
    assert "Two notes disagree on the budget." in helper._missed       # "what did I miss" has it
    helper.heard = (("what is this", time.monotonic()),)                # in the middle of a talk it is simply said
    helper.remark("The flight lands after dinner starts.")
    assert "The flight lands after dinner starts." in helper.said
    helper.hear("narrate what you see", typed=True)
    assert not helper.quiet and not helper.research.scholar.quiet and "I will say what I see as I go." in helper.said
    helper.hear("only speak when spoken to", typed=True)
    assert helper.quiet and helper.research.scholar.quiet


def test_a_place_in_the_title_of_a_video_she_follows_brings_no_second_map(helper):
    from types import SimpleNamespace
    from aurelia.mind.understanding import Attention
    shown = []
    helper.guide.show = lambda showing, quiet=False: shown.append(showing)
    helper.guide.level, helper.guide.quiet_enough = "all", lambda: True
    helper.guide.foresight._last = -1e9
    about = Attention(subject="A walk through Piran, Slovenia - Video", app="chrome", kind="line", thing="A walk through Piran, Slovenia", sentence="A walk through Piran, Slovenia", text="A walk through Piran, Slovenia")
    helper.research._video = SimpleNamespace(window="A walk through Piran, Slovenia - Video", app="chrome")
    try:
        helper.guide.read(about, "A walk through Piran, Slovenia - Video")
        assert not shown                        # where it is stands in the video's own windows
        helper.research._video = None
        helper.guide.foresight._last = -1e9
        helper.guide.read(about, "A walk through Piran, Slovenia - Video")
        assert shown and shown[0].kind.startswith("map")
        taken = []
        helper.guide.standing[shown[0].story] = shown[0]     # it came up a moment before the video was noticed
        helper.manager.take_back, kept = taken.append, helper.manager.take_back
        try:
            helper.guide.video_began()
            assert taken == [shown[0].story] and shown[0].story not in helper.guide.standing
            helper.guide.standing[shown[0].story] = shown[0]
            helper.guide.video_began()                      # only the unasked one, and only once
            assert taken == [shown[0].story]
        finally:
            helper.manager.take_back = kept
            helper.guide.standing.pop(shown[0].story, None)
    finally:
        helper.research._video = None


def test_short_words_after_an_answer_are_about_what_the_talk_is_on(app, helper, monkeypatch):
    """"The time there", "how do I get there", "shorter", "close it", "read the article" and "go on" name nothing: each
    stands for an order about the place last shown, what she said last, her window under the pointer, the article at hand."""
    from aurelia.hud import assistant as module
    from aurelia.mind.articles import Article
    helper.talk.brain = None
    said, shown, opened = [], [], []
    say = helper.say
    helper.say = lambda text, *a, **k: (said.append(text), helper.chat.said(text))[0]
    helper.guide.show = lambda showing, quiet=False: shown.append(showing)
    helper.guide._open = opened.append
    helper.hear("what time is it there", typed=True)            # she knows of no place yet
    assert said[-1].startswith("Where is there?")
    helper.hear("show me a map of Lisbon", typed=True)
    assert len(shown) == 1
    helper.hear("what time is it there", typed=True)
    assert said[-1].startswith("It is ") and "in Lisbon" in said[-1]
    helper.hear("how do I get there", typed=True)
    assert said[-1].startswith("From where?") and "Lisbon" in said[-1]
    helper.hear("my home is Porto", typed=True)
    helper.hear("how do I get there", typed=True)
    assert any(line.startswith("Lisbon is 2") and "of Porto" in line for line in said[-2:]) and said[-1].endswith("Shall I open the route by road?"), said[-3:]
    helper.hear("yes", typed=True)
    assert opened and opened[-1][0].startswith("https://www.openstreetmap.org/directions?") and "%3B38.7" in opened[-1][0]
    helper.hear("how far is that", typed=True)
    assert said[-1].startswith("Lisbon is 2") and "of Porto" in said[-1]
    helper.hear("shorter", typed=True)                          # one sentence is as short as it gets
    assert said[-1] == "That was the short of it."
    # What she said in her last turn, in one sentence
    helper.hear("directions", typed=True)
    assert said[-1].endswith("Shall I open the route by road?")
    helper.hear("shorter", typed=True)
    assert said[-1].startswith("Lisbon is 2") and said[-1].endswith("in a straight line.")
    # An article at hand is read out a few sentences at a time
    text = " ".join(f"This is sentence number {n} of the report." for n in range(1, 8))
    monkeypatch.setattr(helper.research.proof.desk, "_at_hand", lambda near=False: None if near else Article("A report", text=text))
    helper.hear("read the article", typed=True)
    assert said[-module.READ_AT_ONCE:] == [f"This is sentence number {n} of the report." for n in range(1, module.READ_AT_ONCE + 1)]
    helper.hear("go on", typed=True)
    assert said[-2:] == ["This is sentence number 7 of the report.", "That is the end of it."]
    helper.hear("read the article", typed=True)
    helper.hear("that is enough", typed=True)
    assert said[-1] == "All right." and helper._read_from is None
    # Her own window under the pointer is what "close it" closes
    from aurelia.spatial.storyteller import Story
    story = Story("aurelia-test-note", "A note", ttl_seconds=60)
    story.card("note", "table", "A note", {"columns": ["What"], "rows": [["x"]]}, slot="secondary_right")
    helper.manager.handle(story.build(), narrate=False)
    up = lambda: (there := helper.manager.stories.get("aurelia-test-note")) is not None and there.state == "open" and any(f.isVisible() for f in there.frames.values())
    assert until(app, up)
    frame = next(f for f in helper.manager.stories["aurelia-test-note"].frames.values() if f.isVisible())
    monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: frame.geometry().center()))
    helper.hear("close it", typed=True)
    assert until(app, lambda: helper.manager.stories.get("aurelia-test-note") is None or helper.manager.stories["aurelia-test-note"].state != "open")
    helper.say = say
