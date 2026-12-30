"""What plugs into the HUD: one class, and it has its orders, tools, switch, tick, buttons and a line in every prompt."""

import re
import time

import pytest
from pydantic import BaseModel, Field

from aurelia.hud.features import FAILS, Feature, Features, found, offered
from aurelia.mind import commands
from aurelia.mind.brain import Call
from aurelia.mind.commands import Command, understand
from aurelia.spatial.storyteller import Story
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


class Ping(BaseModel):
    """Answers with the words given to it."""
    words: str = Field(min_length=2)


class Lamp(Feature):
    key, title, names = "lamp", "Desk lamp", ("the light",)
    orders = (("glow", r"(?:make it )?glow(?: (\w+))?"), ("tell", r"tell me about the lamp"))
    prompts = ("The lamp is lit.", "The lamp is out.")

    def setup(self):
        self.log = []

    def start(self):
        self.log.append("start")

    def stop(self):
        self.log.append("stop")

    def tick(self, now):
        self.log.append("tick")

    def quieted(self, quiet):
        self.log.append(("quiet", quiet))

    def obey(self, order, typed):
        self.log.append((order.name, order.text))
        if order.name == "tell":
            self.work(lambda: 6 * 7, lambda n: self.log.append(n))
        return True

    def heard(self, text):
        self.log.append(("heard", text))

    def tools(self):
        return [offered("ping", Ping, lambda a: f"pong {a.words}", unasked=True)]

    def context(self):
        return "The lamp glows"

    def pressed(self, message):
        self.log.append(message["action_id"])


class Broken(Feature):
    key, title = "broken", "Broken thing"
    orders = (("go", r"go broken"),)

    def tick(self, now):
        raise ValueError("on purpose")

    obey = context = lambda self, *a: 1 / 0


class Eye(Feature):
    key, title, on_by_default = "eye", "Camera eye", False


@pytest.fixture
def plugged(helper):
    kept = {}
    helper.guide.keep = kept.__setitem__
    helper.features.close()
    helper.features = Features(helper, classes=[Lamp, Broken, Eye])
    helper.hands.more, commands.also = helper.features.offers, helper.features.understand
    helper.features.start()
    helper.kept = kept
    return helper


def test_orders_reach_it_and_her_own_stay_hers(app, plugged):
    lamp = plugged.features["lamp"]
    plugged.hear("make it glow blue", typed=True)
    assert ("glow", "blue") in lamp.log and ("heard", "make it glow blue") in lamp.log
    assert understand("what time is it").name == "time" and understand("please glow!") == Command("lamp.glow", "")
    plugged.hear("tell me about the lamp", typed=True)
    assert until(app, lambda: 42 in lamp.log)


def test_it_is_switched_by_word_and_the_choice_is_kept(plugged):
    lamp = plugged.features["lamp"]
    plugged.hear("turn off the light", typed=False)
    assert not lamp.on and lamp.log[-1] == "stop" and plugged.kept == {"feature_lamp": False} and plugged.said[-1] == "The lamp is out."
    assert understand("glow") is None                               # what is off takes no orders
    plugged.hear("turn the desk lamp on", typed=False)
    assert lamp.on and plugged.said[-1] == "The lamp is lit."


def test_what_opens_an_eye_is_off_at_first_and_no_voice_in_the_room_opens_it(plugged):
    eye = plugged.features["eye"]
    assert not eye.on
    plugged.hear("turn on the camera eye", typed=False)
    assert not eye.on and "type it" in plugged.said[-1]
    plugged.hear("turn on the camera eye", typed=True)
    assert eye.on


def test_what_it_kept_goes_when_it_is_switched_off_and_not_when_she_closes(plugged):
    eye, gone = plugged.features["eye"], []
    eye.erase = lambda: gone.append(eye.on)
    plugged.features.switch("eye", True)
    plugged.features.close()
    assert gone == []
    eye.on = True
    plugged.features.switch("eye", False)
    assert gone == [False]
    plugged.features.switch("eye", False)                           # it rested by itself before: what it kept is still there, and goes
    assert gone == [False, False]


def test_what_is_off_can_say_how_to_have_it(plugged, monkeypatch):
    monkeypatch.setattr(Lamp, "when_off", {"glow": "The lamp is off."})
    plugged.features.switch("lamp", False)
    plugged.hear("make it glow blue", typed=False)
    assert plugged.said[-1:] != ["The lamp is off."]                 # a model is there: it may know the answer
    plugged.talk.brain, plugged.brain_choice = None, "none"
    plugged.hear("make it glow blue", typed=False)
    assert plugged.said[-1] == "The lamp is off." and ("glow", "blue") not in plugged.features["lamp"].log
    assert understand("tell me about the lamp") is None


def test_what_is_off_leaves_words_to_all_who_know_them(plugged, monkeypatch):
    patterns = [("lamp", "time", re.compile("what time is it")), ("lamp", "name", re.compile("is the lamp there")), *plugged.features._patterns]
    monkeypatch.setattr(plugged.features, "_patterns", patterns)
    monkeypatch.setattr(Lamp, "when_off", {"time": "Off.", "name": "Off."})
    monkeypatch.setattr(Lamp, "by_name", ("time", "name"))
    plugged.features.switch("lamp", False)
    assert understand("what time is it").name == "time"             # one of her own orders
    assert understand("is the lamp there").name == "lamp.name"      # it speaks of the feature, so also with a model


def test_a_choice_made_before_comes_back(helper):
    helper.features.close()
    later = Features(helper, lambda name, default: {"feature_lamp": False, "feature_eye": True}.get(name, default), [Lamp, Eye])
    later.start()
    assert not later["lamp"].on and later["eye"].on
    later.close()


def test_it_rests_in_the_quiet_states_and_is_told_of_them(plugged):
    lamp = plugged.features["lamp"]
    plugged.features.tick(False)
    plugged.features.tick(True)
    plugged.features.tick(False)
    assert [x for x in lamp.log if x == "tick" or isinstance(x, tuple)] == ["tick", ("quiet", True), ("quiet", False), "tick"]


def test_one_that_fails_takes_nothing_down_and_rests_in_the_end(plugged):
    broken = plugged.features["broken"]
    assert plugged.features.obey(Command("broken.go", ""), True) is False
    assert plugged.features.context() == ["The lamp glows"]
    for _ in range(FAILS):
        plugged.features.tick(False)
    assert not broken.on and plugged.features["lamp"].on


def test_a_model_has_its_tools_and_a_line_in_its_prompt(plugged):
    run = plugged.hands.run
    assert run(Call("1", "ping", {"words": "hello"})).text == "pong hello"
    assert run(Call("2", "ping", {"words": "x"})).failed and run(Call("3", "pong", {})).failed
    assert run(Call("4", "ping", {"words": "hello"}), asked=False).text == "pong hello"
    assert "The lamp glows" in plugged._context("hi")[0]
    plugged.features.switch("lamp", False)
    assert run(Call("5", "ping", {"words": "hello"})).failed and "The lamp glows" not in plugged._context("hi")[0]


def test_a_press_on_its_window_is_its_own(plugged):
    lamp = plugged.features["lamp"]
    story = Story(lamp.story_id("dim"), "Lamp")
    story.actions("do", "Lamp", {"dim": "Dimmer"})
    lamp.show(story)
    plugged._on_outbound({"type": "USER_ACTION", "storyline_id": lamp.story_id("dim"), "action_id": "dim"})
    assert lamp.log[-1] == "dim"


def test_what_she_noticed_can_be_answered_with_a_yes(plugged):
    lamp = plugged.features["lamp"]
    lamp.note("It is getting dark. Shall I light the lamp?", offer=lamp.order("glow", "warm"))
    plugged.hear("yes", typed=True)
    assert ("glow", "warm") in lamp.log


def test_every_feature_there_is_is_well_made(helper):
    keys = [made.key for made in found()]
    assert len(keys) == len(set(keys)) and not [key for key in keys if "." in key or "-" in key or not key.isidentifier()]
    helper.features.start()
    tools = helper.features.offers()
    from aurelia.mind.tools import TOOLS
    assert not set(tools) & set(TOOLS)
    began = time.monotonic()
    for _ in range(20):
        helper.features.tick(False)
    assert time.monotonic() - began < 2.0                           # a tick is measured in milliseconds: what takes longer goes to a thread
