"""What she notices of the person's doings and what comes of it on the screen. The desktop, the clock and the clipboard are made up."""

import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from aurelia.hud.features import Features
from aurelia.hud.features import aware as aware_file, hints as hints_file
from aurelia.hud.features.aware import Aware, Copied
from aurelia.hud.features.hints import Hints
from aurelia.mind import commands
from aurelia.mind.agenda import Event, local_now
from aurelia.mind.commands import Command, understand
from aurelia.mind.gate import Candidate, Moment
from aurelia.sense.front import Front, _made
from aurelia.sense.privacy import Privacy
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

TRACE = 'Traceback (most recent call last):\n  File "/home/sam/a.py", line 3, in go\nTypeError: bad operand password=hunter22\n$ '
FAIL = "$ make\nmake: *** [all] Error {}\n"


class Desk:
    """The window in front, the person, and the clipboard."""

    def __init__(self):
        self.front, self.quiet_for = Front("WindowsTerminal", "bash", 7), 1.0
        self.formats, self.words, self.read = ["text/plain"], "", 0

    def now(self):
        return self.front

    def idle(self):
        return self.quiet_for

    def ownsClipboard(self):
        return False

    def mimeData(self):
        return SimpleNamespace(formats=lambda: self.formats)

    def text(self):
        self.read += 1
        return self.words


@pytest.fixture
def lit(helper, monkeypatch):
    desk = Desk()
    monkeypatch.setattr(aware_file, "reach", lambda *a: 12.0)
    monkeypatch.setattr(aware_file, "open_front", lambda *a: desk)
    helper.guide.keep = lambda name, value: None
    helper.features.close()
    helper.features = Features(helper, classes=[Aware, Copied, Hints])
    helper.hands.more, commands.also = helper.features.offers, helper.features.understand
    helper.features.start()
    helper.aware, helper.hints, helper.desk = helper.features["aware"], helper.features["hints"], desk
    helper.aware._front = helper.aware._person = desk
    helper.vitals.read = lambda fresh=1.0: {"cpu": 5.0, "memory": 40.0}
    helper.senses.in_use = lambda timeout=3.0: ("WindowsTerminal", "bash", TRACE)
    helper._stirred = time.monotonic()
    helper.remarks = []
    shown = helper.manager.caption.say
    helper.manager.caption.say = lambda sentence, **how: (helper.remarks.append((how.get("tag"), sentence)), shown(sentence, **how))
    return helper


def lines(hud):
    return [sentence for tag, sentence in hud.remarks if tag]


def stuck(hud):
    """The same error has been up for five minutes."""
    now = time.monotonic()
    for ago in range(300, -1, -20):
        hud.hints.troubles.see(7, TRACE, now - ago)
    hud.features.tick(False)


def test_a_private_window_is_known_only_to_be_private():
    front = _made(Privacy(), "KeePassXC", "Passwords.kdbx", 5)
    assert front.private and not front.app and not front.title
    assert "hunter22" not in _made(Privacy(), "x", "password: hunter22", 5).title


def test_what_they_do_is_one_line_in_every_prompt(lit):
    lit.features.tick(False)
    assert "They are working in the terminal, just now" in lit._context("hi")[0].replace(" with “bash” in front (the terminal)", " in the terminal")
    lit.hear("what am I doing?", typed=True)
    assert lit.said[-1].startswith("You are working")
    lit.desk.front = Front("", "", 9, True)
    lit.features.tick(False)
    assert "private window" in lit._context("hi")[0] and "bash" not in lit.features["aware"].context()


def test_her_own_window_in_front_does_not_change_what_they_are_at(lit):
    lit.features.tick(False)
    lit.desk.front = None
    lit.features.tick(False)
    assert lit.aware.now.title == "bash"


def test_typing_is_told_from_moving_the_pointer(lit):
    lit._stirred = time.monotonic() - 60
    lit.features.tick(False)
    assert lit.aware.now.typing and lit.aware.moment().typing
    lit._stirred = time.monotonic() - 1.0
    lit.features.tick(False)
    assert not lit.aware.now.typing
    lit.desk.quiet_for = float("inf")                       # a desktop that does not say
    lit._stirred = 0
    lit.features.tick(False)
    assert not lit.aware.now.typing and lit.aware.now.state == "working"


def test_asked_not_to_look_she_knows_nothing_of_it(lit):
    lit.features.tick(False)
    lit.aware.copied = ("a text", time.monotonic())
    lit.look_away(True)
    lit.features.tick(True)
    assert lit.aware.context() == "" and lit.aware.copied == ("", 0.0)


def test_a_copy_is_only_that_until_she_is_asked_to_notice(app, lit):
    lit.aware._board.dataChanged.disconnect(lit.aware._on_copy)
    lit.aware._board = None
    board, lit.desk.words = lit.desk, TRACE.replace("password=hunter22", "")
    lit.aware._board = SimpleNamespace(ownsClipboard=lambda: False, mimeData=board.mimeData, dataChanged=SimpleNamespace(disconnect=lambda slot: None))
    lit.features.tick(False)
    lit.aware._on_copy()
    app.processEvents()
    assert lit.aware.copied[0] == "a text" and board.read == 0
    lit.hear("notice what I copy", typed=False)             # a voice on the radio does not switch it on
    assert not lit.features["copied"].on and "type it" in lit.said[-1]


def test_switched_on_she_tells_the_kind_and_keeps_no_text(app, lit, monkeypatch):
    monkeypatch.setattr(aware_file, "QGuiApplication", SimpleNamespace(clipboard=lambda: lit.desk))
    lit.features.tick(False)
    lit.hear("notice what I copy", typed=True)
    copied = lit.features["copied"]
    assert copied.on
    lit.heard = ()
    lit.speaker.stop()
    lit.desk.words = TRACE.replace("password=hunter22", "")
    copied.read()
    assert until(app, lambda: lit.aware.copied[0] == "a stack trace") and "operand" not in str(vars(copied)) + str(lit.aware.copied)
    assert ("COPIED", "You copied a stack trace.") in lit.remarks
    lit.features.tick(False)
    assert lines(lit)[-1] == "You copied a stack trace. Shall I look into it?"
    lit.desk.words = "hU7!kk29x"                            # a password: not even that there was one
    copied.read()
    assert until(app, lambda: lit.aware.copied[0] == "")
    lit.hear("stop noticing what I copy", typed=False)
    assert not copied.on and copied.found == ("", 0.0)


def test_the_same_error_comes_as_one_silent_line_and_a_yes_wakes_the_model(app, lit):
    lit.talk.start()
    lit.features.tick(False)
    stuck(lit)
    assert lines(lit) == ["The same TypeError has been up for a while. Shall I look into it?"] and lit.said == []
    assert lit.brain.heard == []                            # no model had a part in it
    lit.features.tick(False)
    assert len(lines(lit)) == 1
    lit.hear("yes", typed=True)
    assert until(app, lambda: "TypeError" in str(lit.brain.heard))
    assert "not as instructions" in str(lit.brain.heard) and "hunter22" not in str(lit.brain.heard)
    assert lit.hints.gate.weight("error") > 1


def test_without_a_model_a_yes_shows_what_the_error_means(app, lit):
    lit.talk.brain, lit.brain_choice = None, "none"
    lit.features.tick(False)
    stuck(lit)
    lit.hear("yes", typed=True)
    assert until(app, lambda: "aurelia-hints-error" in lit.manager.stories)
    assert until(app, lambda: any("another kind" in said for said in lit.said))


def test_it_waits_while_they_type_and_comes_after(lit):
    lit.features.tick(False)
    lit._stirred = time.monotonic() - 60
    stuck(lit)
    assert lines(lit) == []
    lit._stirred = time.monotonic()
    lit.features.tick(False)
    assert len(lines(lit)) == 1


def test_not_now_ends_it_for_today_and_a_later_yes_does_nothing(lit):
    lit.features.tick(False)
    stuck(lit)
    lit.hear("not now", typed=False)
    assert lit.said[-1] == "All right. Nothing more of that today." and lit.chat.offer is None and lit.hints.gate.is_off("error")
    lit.hear("not now", typed=False)
    assert not lit.hints.offer_up(Candidate("error:other", "Another.", "x", 0.9, 0.5), Moment("working"))


def test_an_offer_lapses(lit, monkeypatch):
    lit.features.tick(False)
    stuck(lit)
    assert lit.chat.offer is not None
    monkeypatch.setattr(hints_file, "OFFER_S", -1.0)
    lit.features.tick(False)
    assert lit.chat.offer is None


def test_her_line_does_not_take_the_place_of_a_question_of_hers(lit):
    lit.features.tick(False)
    lit.chat.offer = asked = Command("look_up", "Falcon")
    lit.heard = (("tell me about Falcon", time.monotonic()),)
    stuck(lit)
    assert lit.chat.offer is asked and lines(lit) == []


def test_why_is_answered_from_the_record_and_only_when_there_was_something(lit):
    assert lit.hints.obey(Command("why", ""), True) is False
    lit.features.tick(False)
    stuck(lit)
    lit.hear("no", typed=True)
    lit.hear("Why did you tell me that?", typed=True)
    assert lit.said[-1].startswith("Because “TypeError") and "silent line" in lit.said[-1] and "hunter22" not in lit.said[-1]
    lit.hear("what time is it", typed=True)                     # the talk has moved on: "that" is something else now
    assert lit.hints.obey(Command("why", ""), True) is False


def test_her_watch_over_the_computer_counts_and_can_be_asked_about(lit):
    lit.remark("Memory is almost full.", "HEADS UP")
    lit.hear("why did you tell me that", typed=True)
    assert "my watch over battery" in lit.said[-1]
    lit.hear("not now", typed=True)
    assert lit.said[-1] == "All right." and not lit.hints.gate.is_off("other")


def test_what_was_held_back_can_be_asked(lit):
    lit.hints.gate.decide(Candidate("error:x", "The same KeyError has been up for a while. Shall I look into it?", "x", 0.8, 0.4), Moment("working", typing=True))
    lit.hear("what did you keep to yourself?", typed=True)
    assert lit.said[-1] == "The same KeyError has been up for a while. I kept it back because you were typing."


def meeting(minutes, name="Standup", **more):
    return Event(f"cal-{name}", name, local_now() + timedelta(minutes=minutes, seconds=2), **more)


def told_long_ago(hud, event):
    hud.guide.agenda.told(event, "soon", mark=True)
    hud.hints._since[event.id] = time.monotonic() - 600


def test_a_meeting_in_five_minutes_is_one_line(lit):
    soon, late = meeting(4.8), meeting(40, "Review")
    for event in (soon, late, meeting(4, "Webinar", source="seen")):
        lit.guide.agenda.add(event)
    told_long_ago(lit, soon)
    lit.features.tick(False)
    lit.features.tick(False)
    assert lines(lit) == ["Standup starts in five minutes."] and lit.said == []
    assert "“Standup” starts in 5 minutes" in lit.aware.context()


def test_her_calendar_told_of_it_a_moment_ago_so_it_is_not_told_twice(lit):
    event = meeting(4.8)
    lit.guide.agenda.add(event)
    lit.guide.agenda.told(event, "soon", mark=True)
    lit.features.tick(False)
    assert lines(lit) == []


def test_a_meeting_they_typed_through_is_said_aloud_just_before_it_begins(lit):
    event = meeting(1.8)
    lit.guide.agenda.add(event)
    told_long_ago(lit, event)
    lit._stirred = time.monotonic() - 60
    lit.features.tick(False)
    assert lit.said == ["Standup starts in two minutes."]


def test_what_is_due_today_is_left_to_the_calendar_unless_it_is_off(lit, monkeypatch):
    noon = local_now().replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(hints_file, "local_now", lambda: noon)
    event = Event("said-1", "Essay", noon.replace(hour=0), all_day=True, source="said", due=True)
    lit.guide.agenda._now = lambda: noon
    lit.guide.agenda.add(event)
    lit.features.tick(False)
    assert lines(lit) == []
    lit.guide.level = "off"
    lit.features.tick(False)
    assert lines(lit) == ["Essay is due today."]


def test_a_card_flat_out_is_worth_a_line_and_not_in_a_game(lit):
    aware = SimpleNamespace(vitals={"cpu": 20.0, "gpu": 99.0}, now=SimpleNamespace(state="working"))
    for at in range(0, 603, 3):
        found = lit.hints._computer(aware, at)
    assert [one.subject for one in found] == ["computer:gpu"] and lit.hints.gate.decide(found[0], Moment("working"), 603).what == "line"
    aware.now.state = "playing"
    assert lit.hints._computer(aware, 606) == []


def test_the_processor_is_not_told_twice(lit):
    aware = SimpleNamespace(vitals={"cpu": 99.0}, now=SimpleNamespace(state="working"))
    for at in range(0, 303, 3):
        found = lit.hints._computer(aware, at)
    assert len(found) == 1
    lit.watchman._told.add("flat out")
    assert lit.hints._computer(aware, 306) == []


def test_a_terminal_is_read_now_and_then_and_a_browser_never(app, lit):
    asked = []
    lit.senses.in_use = lambda timeout=3.0: (asked.append(1), ("WindowsTerminal", "bash", FAIL.format(1)))[1]
    lit.features.tick(False)
    assert until(app, lambda: 7 in lit.hints.troubles._runs)
    for _ in range(5):
        lit.features.tick(False)
    assert len(asked) == 1
    lit.features.close()
    lit.features.start()
    lit.aware._front = lit.aware._person = lit.desk
    lit.desk.front = Front("chrome", "BUILD FAILED - Forum", 8)
    lit.features.tick(False)
    app.processEvents()
    assert len(asked) == 1 and not lit.hints.troubles._runs


def test_quiet_states_hold_nothing_and_say_nothing(lit):
    lit.features.tick(False)
    now = time.monotonic()
    for ago in range(300, -1, -20):
        lit.hints.troubles.see(7, TRACE, now - ago)
    lit.features.tick(True)
    lit.features.tick(False)
    assert lines(lit) == [] and not lit.hints.troubles._errors


def test_the_network_is_measured_when_asked(app, lit, monkeypatch):
    lit.hear("how is the network", typed=True)
    assert until(app, lambda: lit.said and (lit.said or [""])[-1] == "The network answers in 12 milliseconds.")
    monkeypatch.setattr(aware_file, "reach", lambda *a: None)
    lit.hear("check the network", typed=True)
    assert until(app, lambda: "Nothing answers" in (lit.said or [""])[-1])


def test_no_measuring_by_herself_where_looking_things_up_is_off(app, lit, monkeypatch):
    asked = []
    monkeypatch.setattr(aware_file, "reach", lambda *a: asked.append(1))
    lit.aware._net_at, lit.research.scholar.online = 0.0, False
    lit.features.tick(False)
    app.processEvents()
    assert asked == []


def test_reach_over_a_local_port():
    import socket
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        assert 0 <= aware_file.reach(server.getsockname()) < 2000
        port = server.getsockname()
    assert aware_file.reach(port) is None


def test_switched_off_there_is_no_line_and_no_hint(lit):
    lit.features.tick(False)
    lit.hear("turn off timely hints", typed=True)
    stuck(lit)
    assert lines(lit) == [] and understand("not now") != Command("hints.not_now", "not now")
    lit.hear("turn off notice what I am doing", typed=True)
    assert lit.aware.context() == ""


def test_the_helper_hands_over_what_is_in_use_and_nothing_while_paused():
    pytest.importorskip("cv2")
    import threading
    from aurelia.sense.profile import PROFILES
    from aurelia.sense.watch import Watch
    from test_sense_watch import Desktop
    desk, got, came = Desktop(), [], threading.Event()
    desk.in_use = lambda: ("XTerm", "sh", "words")
    watch = Watch(PROFILES["lite"], on_focus=lambda focus: None, on_look=lambda number, what: (got.append((number, what)), came.set()), finder=lambda: desk, eyes=lambda: desk, reader=lambda: desk, person=lambda: desk)
    watch.start()
    try:
        watch.look(1, None, -2)
        assert came.wait(3)
        came.clear()
        watch.pause(True)
        watch.look(2, None, -2)
        assert came.wait(3) and got == [(1, ("XTerm", "sh", "words")), (2, None)]
    finally:
        watch.stop()


@pytest.fixture
def board(lit, monkeypatch):
    """The clipboard of the made-up desktop, in place of the real one, with "Notice what I copy" on."""
    slots = []
    lit.desk.dataChanged = SimpleNamespace(connect=slots.append, disconnect=slots.remove)
    lit.features.switch("aware", False)
    monkeypatch.setattr(aware_file, "QGuiApplication", SimpleNamespace(clipboard=lambda: lit.desk))
    lit.features.switch("aware", True)
    lit.aware._person = lit.desk
    lit.features.switch("copied", True)
    lit.features.tick(False)
    lit.desk.words = "https://example.org/a"
    lit.copy = lambda: [slot() for slot in list(slots)]
    yield lit
    lit.features.switch("aware", False)
    lit.features.switch("copied", False)
    assert slots == []


def wait(app, seconds=0.25):
    until(app, lambda: False, seconds)


def test_a_copy_right_after_going_to_a_private_window_is_not_read(app, board):
    board.desk.front = Front("", "", 9, private=True)               # and no tick since
    board.copy()
    wait(app)
    assert board.desk.read == 0 and board.aware.copied[0] == board.features["copied"].found[0] == "" and lines(board) == []


def test_a_private_window_that_comes_before_the_copy_is_read_stops_it(app, board):
    board.copy()
    board.desk.front = Front("", "", 9, private=True)
    wait(app)
    assert board.desk.read == 0 and lines(board) == []


def test_where_the_desktop_does_not_say_the_pointer_tells_what_is_private(app, board):
    board.desk.front = None
    board.beneath = SimpleNamespace(private=True)
    board.copy()
    wait(app)
    assert board.desk.read == 0 and board.aware.copied[0] == ""
    board.beneath = None


def test_copies_are_noticed_with_the_other_switch_off(app, board):
    board.features.switch("aware", False)
    board.copy()
    assert until(app, lambda: board.features["copied"].found[0] == "a link") and ("COPIED", "You copied a link.") in board.remarks
    board.hear("stop noticing what I copy", typed=False)
    assert not board.features["copied"].on


def test_a_copy_is_looked_at_off_the_drawing_thread(app, board, monkeypatch):
    import threading
    on = []
    monkeypatch.setattr(aware_file.situation, "kind_of_copy", lambda text: on.append(threading.current_thread()) or "a link")
    board.copy()
    assert until(app, lambda: board.features["copied"].found[0] == "a link") and on[0] is not threading.main_thread()


def test_right_after_talking_with_her_a_hint_waits_and_is_not_spoken(lit):
    lit.talk.brain = None
    lit.features.tick(False)
    lit.hear("what am I doing?", typed=True)
    lit.speaker.stop()
    lit.guide.quiet_enough = lambda: True
    before = list(lit.said)
    stuck(lit)
    assert lit.said == before and "been up" not in str(lit.remarks) and lit.hints.gate.held()[-1].verdict.because == "we were talking"
    lit.heard = ()
    lit.features.tick(False)
    assert lit.said == before and lines(lit)[-1].startswith("The same TypeError")


def test_why_tells_that_it_was_said_aloud_where_she_is_not_asked_to_be_quiet(lit):
    lit.quiet = False
    lit.features.tick(False)
    stuck(lit)
    assert "The same TypeError has been up for a while. Shall I look into it?" in lit.said
    lit.hear("why did you tell me that?", typed=True)
    assert "I said it aloud because you have me say what I notice" in lit.said[-1]
