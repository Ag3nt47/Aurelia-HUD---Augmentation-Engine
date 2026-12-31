"""Watching over the computer, as it is seen and said: the shield, one line with one offer, the windows, and that nothing is
closed or stopped without a yes to the exact command."""

import threading
import time
from types import SimpleNamespace

import pytest

from aurelia.control.operator import Outcome, Stopped
from aurelia.hud.features import Features
from aurelia.hud.features import perimeter as module
from aurelia.hud.features.perimeter import CALM, RAISED, WATCHING, Perimeter
from aurelia.mind import commands
from aurelia.mind.commands import Command, understand
from aurelia.sense.containers import Container
from aurelia.sense.programs import Program
from aurelia.sense.sentinel import Finding, State
from aurelia.spatial.schema import accept
from test_hud_assistant import app, helper, until  # noqa: F401


@pytest.fixture
def watch(helper, monkeypatch):
    """The feature with nothing measured by itself: what it finds is put there by the test."""
    kept = {}
    helper.guide.keep = kept.__setitem__
    helper.features.close()
    monkeypatch.setattr(Perimeter, "_look", lambda self: [])
    helper.features = Features(helper, classes=[Perimeter])
    helper.hands.more, commands.also = helper.features.offers, helper.features.understand
    helper.features.start()
    made = helper.features["perimeter"]
    made.sentinel.look = lambda *a, **k: []
    made.sentinel.days = [1, 2, 3]
    made.unusual.programs.whole = lambda: made.unusual.programs.table
    made.lines, made.shown = [], []
    made.note = lambda sentence, tag="", offer=None: (made.lines.append(sentence), setattr(helper.chat, "offer", offer))
    show = made.show
    made.show = lambda story: (made.shown.append(story.build()), show(story))
    helper.vitals.read = lambda fresh=1.0: {"cpu": 12.0, "memory": 41.0}
    yield made
    helper.features.close()


def finding(key="out x", what="Tool went out to the internet.", **more):
    return Finding(key, what, (("Program", "tool"), ("Seen", "10:00")), "what it sends", at=time.time(), **more)


def texts(scene):
    return str(scene["windows"])


def test_what_is_asked_for_is_understood_and_common_talk_is_left_alone(watch):
    for said, name in (("how is the computer?", "how"), ("How's my PC doing", "how"), ("run a system check", "how"), ("anything unusual?", "unusual"), ("is there anything odd going on?", "unusual"),
                       ("show me the perimeter", "edges"), ("what is open to the network?", "edges"), ("who is using the camera?", "devices"), ("is my microphone on", "devices"), ("what holds the memory?", "memory"),
                       ("show my containers", "containers"), ("that's mine", "fine"), ("forget what is usual", "forget")):
        assert understand(said) == Command(f"perimeter.{name}", ""), said
    for said in ("how are you", "is there anything unusual in this picture", "that's fine", "how is the battery", "show me the shield of Achilles", "forget it"):
        assert not (found := understand(said)) or not found.name.startswith("perimeter"), said


def test_the_shield_is_calm_then_watching_then_raised_and_goes_with_the_feature(app, watch, helper):
    helper.visor.start()
    assert watch.shield in helper.visor.pieces and watch.level() == CALM
    helper.visor.sync()
    assert watch.shield.isVisible() and 0 <= watch.shield.geometry().left() - helper.visor.dials.end() <= 8
    watch._looked([finding()])
    assert watch.level() == WATCHING and watch.open_ones() == 1
    helper.visor.sync()
    assert watch.shield._shown == (WATCHING, 1) and not watch.shield.grab().isNull()
    watch._looked([finding("logins", "Three failed.", raised=True)])
    assert watch.level() == RAISED
    watch.findings = []
    watch.sentinel.state = State(microphone=["Zoom"])
    assert watch.level() == WATCHING
    helper.features.switch("perimeter", False)
    assert not [piece for piece in helper.visor.pieces if type(piece).__name__ == "Shield"] and watch.findings == [] and watch.sentinel is None
    helper.visor.sync()


def test_what_lasts_is_open_only_while_it_lasts(watch):
    watch._looked([finding("memory", "Chrome holds most of it.", raised=True, lasts=True)])
    watch.unusual.lasting.told.add("memory")
    assert watch.level() == RAISED and "Chrome holds most" in watch.context()
    watch.unusual.lasting.told.clear()
    assert watch.level() == CALM and watch.context() == ""


def test_one_silent_line_with_one_offer_and_then_quiet_for_a_while(app, watch, helper):
    watch._looked([finding("memory", "Docker holds 13 gigabytes.", raised=True, lasts=True, step=("containers", ""), ask="Shall I show its containers?")])
    helper.heard = (("something", time.monotonic()),)
    watch._tell(1000.0)
    assert watch.lines == []                            # not into a talk
    helper.heard = ()
    watch._tell(1000.0)
    assert watch.lines == ["Docker holds 13 gigabytes. Shall I show its containers?"] and helper.chat.offer == Command("perimeter.containers", "")
    watch._looked([finding("out a"), finding("out b")])
    watch._tell(1300.0)
    assert len(watch.lines) == 1
    watch._tell(1700.0)
    assert watch.lines[1] == "2 new things at the edges of this computer. Shall I show them?"
    helper.hear("yes", typed=True)
    assert until(app, lambda: watch.shown) and watch.shown[-1]["storyline_id"] == "aurelia-perimeter-edges"
    assert not any(word in " ".join(watch.lines).lower() for word in ("attack", "threat", "percent"))


def test_more_of_the_same_takes_its_place_without_a_line_or_a_new_entry(app, watch, helper):
    helper.heard = ()
    watch._looked([finding("ports game", "Game went out to port 20000.")])
    watch._looked([finding("ports game", "Game went out to several ports.", more=True)])
    assert [one.what for one in watch._waiting] == [one.what for one in watch.findings] == ["Game went out to several ports."]
    watch._tell(time.monotonic())
    helper.hear("that's mine", typed=True)
    assert watch.level() == CALM
    watch._looked([finding("ports game", "Game went out to several ports.", more=True)])
    assert watch.level() == CALM and not watch._waiting


def test_the_perimeter_shows_what_there_is_what_shows_it_and_what_cannot_be_seen(app, watch, helper):
    watch.sentinel.state = State(out={f"program{n}": {"1.2.3.4"} for n in range(40)}, listening=[("sshd", 22), ("", 8000), ("x", 50000)], nameless=True, camera=[], logins="the log of sign-ins is for administrators", starts=[("Chat", "x")])
    watch._looked([finding(f"out {n}", f"Tool{n} went out. " + "x" * 400) for n in range(5)])
    helper.hear("show me the perimeter", typed=True)
    assert until(app, lambda: watch.shown)
    scene = watch.shown[-1]
    assert not accept(scene).dropped
    shown = texts(scene)
    for part in ("22 SSH (sshd)", "8000 a web server", "1 port given by chance", "cannot be known on this system", "nobody", "administrators", "1 thing", "programs of other users", "what it sends", "Also new"):
        assert part in shown, part
    assert "40 programs I can name are out on the internet, and 3 ports are open to the network." in helper.said[-1]
    helper._on_outbound({"type": "USER_ACTION", "storyline_id": "aurelia-perimeter-edges", "action_id": "fine"})
    assert watch.level() == CALM and helper.said[-1] == "Noted."


def test_how_the_computer_is_in_a_sentence_and_beside_what_is_usual(app, watch, helper):
    helper.hear("how is the computer?", typed=True)
    assert until(app, lambda: watch.shown) and (helper.said or [""])[-1] == "The computer is well. Nothing is unusual for this hour, and nothing new at its edges."
    assert "Processor" in texts(watch.shown[-1])
    watch.sentinel.days = [1]
    helper.hear("anything unusual?", typed=True)
    assert until(app, lambda: "day 1 of 3" in (helper.said or [""])[-1])
    watch._looked([finding("memory", "Chrome holds most of it.", raised=True, lasts=True, step=("details", "chrome"), ask="Shall I show its processes?")])
    watch.unusual.lasting.told.add("memory")
    helper.hear("anything unusual?", typed=True)
    assert until(app, lambda: (helper.said or [""])[-1] == "Chrome holds most of it. Shall I show its processes?") and helper.chat.offer == Command("perimeter.details", "chrome")


def test_who_has_the_microphone(app, watch, helper):
    watch.sentinel.state = State(microphone=["Zoom", "Firefox"], camera=None)
    helper.hear("who is using the microphone?", typed=True)
    assert until(app, lambda: helper.said and (helper.said or [""])[-1] == "Zoom and Firefox have the microphone. Who uses the camera cannot be known on this computer.")


def test_that_is_mine_counts_only_right_after_her_line(app, watch, helper):
    assert watch.obey(Command("fine"), True) is False
    watch._looked([finding()])
    watch._line = time.monotonic()
    assert watch.obey(Command("fine"), True) is True and watch.level() == CALM


def test_a_model_gets_the_facts_and_starts_nothing(watch, helper):
    watch.sentinel.state = State(out={"tool": {"1.2.3.4"}})
    watch._looked([finding()])
    from aurelia.mind.brain import Call
    got = helper.hands.run(Call("1", "check_computer", {}), asked=False)
    assert not got.failed and "On the internet: tool." in got.text and "Not known: what it sends" in got.text


class Hand:
    """An operator that is asked and answers as told."""
    def __init__(self, outcome):
        self.ran, self.outcome, self.pid, self.own_pids = [], outcome, 0, set()
        self.computer = self.terminal = SimpleNamespace(pid=0)

    def begin(self):
        pass

    def run(self, command, intent=""):
        assert threading.current_thread() is not threading.main_thread()
        self.ran.append(command)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def hand(helper):
    before = helper.operator
    def put(outcome):
        helper.operator = Hand(outcome)
        return helper.operator
    yield put
    helper.operator = before


def press(helper, window, action):
    helper._on_outbound({"type": "USER_ACTION", "storyline_id": f"aurelia-perimeter-{window}", "action_id": action})


def test_containers_are_listed_and_stopping_one_goes_through_the_operator(app, watch, helper, hand, monkeypatch):
    listed = [Container("web", "nginx", True, "Up 2 hours", "1.5GiB / 8GiB"), Container("bad; name", "x", True, "Up"), Container("old", "alpine", False, "Exited (0)")]
    monkeypatch.setattr(module.containers, "read", lambda: listed)
    helper.hear("show my containers", typed=True)
    assert until(app, lambda: watch.shown)
    buttons = next(w for w in watch.shown[-1]["windows"] if w["component"] == "action_deck")["payload"]["actions"]
    assert [b["label"] for b in buttons] == ["Stop web", "Delete the stopped ones"]     # nothing is offered for a name that could be more than a name
    operator = hand(Outcome(True, "Exit code 0 in / (proof p1).\nweb"))
    press(helper, "containers", "stop-0")
    assert until(app, lambda: "web is stopped." in helper.said) and operator.ran == ["docker stop web"]
    press(helper, "containers", "prune")
    assert until(app, lambda: "The stopped containers are gone." in helper.said) and operator.ran[-1] == "docker container prune --force"
    press(helper, "containers", "stop-9")
    assert len(operator.ran) == 2
    for outcome, said in ((Outcome(False, "The person said no. Do not try it another way.", result="refused"), "All right, I leave it."), (Outcome(False, "Not done: I am set to only look. A person has to do this.", result="refused"), "Not done: I am set to only look."),
                          (Outcome(False, "Exit code 1 in /\npermission denied", result="failed"), "That did not work: permission denied"), (Stopped(), "Stopped.")):
        hand(outcome)
        before = len(helper.said)               # the fresh list of containers may be told of just after it
        press(helper, "containers", "stop-0")
        assert until(app, lambda said=said, before=before: said in helper.said[before:]), (said, helper.said)


def test_the_operators_rules_ask_about_every_command_offered_here():
    from aurelia.control.policy import judge_command
    for command in ("docker stop web", "docker container prune --force", 'taskkill /IM "chrome.exe"', "kill 123 456"):
        assert judge_command(command).risk == "high"


def test_docker_that_does_not_answer_is_said_so(app, watch, helper, monkeypatch):
    monkeypatch.setattr(module.containers, "read", lambda: None)
    monkeypatch.setattr(module.containers, "there", lambda: True)
    helper.hear("show my containers", typed=True)
    assert until(app, lambda: helper.said and (helper.said or [""])[-1] == "Docker does not answer.")


def test_programs_can_be_closed_but_not_those_the_computer_needs_and_not_herself(app, watch, helper, hand, monkeypatch):
    operator = hand(Outcome(True, "Exit code 0"))
    operator.own_pids = {7}
    table = watch.unusual.programs.table = {"chrome": Program("chrome", 4e9, 0, [5]), "explorer": Program("explorer", 3e9, 0, [6]), "python": Program("python", 2e9, 0, [7]), "my tool": Program("my tool", 1e9, 0, [8])}
    helper.hear("what holds the memory?", typed=True)
    assert until(app, lambda: watch.shown) and (helper.said or [""])[-1] == "Chrome holds the most, 4.0 gigabytes, then Explorer with 3.0 gigabytes."
    buttons = next(w for w in watch.shown[-1]["windows"] if w["component"] == "action_deck")["payload"]["actions"]
    assert [b["label"] for b in buttons] == ["Close Chrome", "Close My tool"]
    monkeypatch.setattr(module.sys, "platform", "linux")
    watch.unusual.programs.roots = lambda name: [5]
    monkeypatch.setattr(module.time, "sleep", lambda s: table.pop("chrome", None))
    press(helper, "program", "close-0")
    end = time.monotonic() + 3
    while time.monotonic() < end and "Chrome is closed." not in helper.said:
        app.processEvents()
    assert helper.said[-1] == "Chrome is closed." and operator.ran == ["kill 5"]
    monkeypatch.setattr(module.sys, "platform", "win32")
    press(helper, "program", "close-3")
    while time.monotonic() < end and len(operator.ran) < 2:
        app.processEvents()
    assert operator.ran[-1] == 'taskkill /IM "my tool.exe"'     # asked to close, never forced


def test_a_real_look_runs_on_a_thread_and_ends(app, helper):
    helper.guide.keep = lambda *a: None
    helper.features.close()
    helper.features = Features(helper, classes=[Perimeter])
    helper.features.start()
    watch = helper.features["perimeter"]
    began = time.perf_counter()
    helper.features.tick(False)
    assert time.perf_counter() - began < 0.1 and watch._looking
    assert until(app, lambda: not watch._looking) and watch.sentinel.cost
    helper.features.tick(False)
    assert not watch._looking                           # not due yet
    watch.sentinel.changed = True
    helper.features.close()
    from aurelia.spatial.paths import data_dir
    assert (data_dir() / "edges.json").exists()
