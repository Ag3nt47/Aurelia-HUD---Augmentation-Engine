"""The switch that lets an AI read the signs she cannot: off at first, small cut-outs only, the free one before the paid one."""

import threading
import time

import numpy as np
import pytest

from aurelia.hud.features import Features
from aurelia.hud.features import reader as module
from aurelia.hud.features.reader import SHEETS, SignReader
from aurelia.mind import commands
from aurelia.mind.advisers import Advisers
from aurelia.mind.brain import BrainError, Reply
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

VIEW = np.full((40, 200, 3), 120, np.uint8)


class Seeing:
    sees, local = True, False

    def __init__(self, name, *replies):
        self.name, self.replies, self.shown, self.given_back = name, list(replies), [], 0

    def release(self):
        self.given_back += 1

    def reset(self):
        pass

    def say(self, text, jpeg=None):
        self.shown.append((text, jpeg))

    def think(self, on_text, stop):
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return Reply(text=reply)


@pytest.fixture
def off(app, helper, monkeypatch):  # noqa: F811
    helper.guide.keep = lambda name, value: None
    helper.features.close()
    helper.features = Features(helper, classes=[SignReader])
    commands.also = helper.features.understand
    helper.features.start()
    helper.lines = []
    monkeypatch.setattr(helper, "remark", lambda sentence, tag="": helper.lines.append(sentence))
    helper.brains = {}
    helper.research.scholar.online = True
    helper.research.advisers = Advisers(helper.profile, allow=lambda *a: pytest.fail("the switch is the consent"), council=None, make=lambda who: helper.brains.get(who))
    helper.research.sightings._video, helper.research.sightings._ended = 1, 0.0
    return helper.features["reader"]


@pytest.fixture
def work(helper, off):  # noqa: F811
    helper.hear("turn on the AI sign reader", typed=True)
    helper.said.clear()
    assert off.on
    return off


def hazy(helper, *lines, ago=20.0, score=0.7):  # noqa: F811
    one = helper.research.sightings.album.sign(lines, [], VIEW, time.monotonic() - ago, score, 20.0)
    one.tries, one.done = 1, True
    return one


def asks(app, helper, work):  # noqa: F811
    helper.features.tick(False)
    assert until(app, lambda: not work.busy)


def test_nothing_is_asked_until_it_is_switched_on(app, helper, off):  # noqa: F811
    helper.brains["paid"] = brain = Seeing("Claude", "1: Restaurante Taverna")
    hazy(helper, "Reitouante Ton")
    helper.features.tick(False)
    assert not off.on and not off.busy and not brain.shown


def test_a_voice_in_the_room_cannot_switch_it_on(helper, off):  # noqa: F811
    helper.hear("turn on the AI sign reader", typed=False)
    assert not off.on


def test_the_paid_one_reads_while_the_video_plays(app, helper, work):  # noqa: F811
    helper.brains["paid"] = brain = Seeing("Claude", "1: Restaurante Taverna")
    one = hazy(helper, "Reitouante Taven")
    asks(app, helper, work)
    assert one.text == "Restaurante Taverna" and one.by == "Claude" and work.read == 1
    assert brain.shown[0][1][:2] == b"\xff\xd8" and "Reitouante" not in brain.shown[0][0]
    helper.features.tick(False)
    assert not work.busy and len(brain.shown) == 1              # asked once, and not again


def test_the_one_on_this_computer_goes_first_and_waits_for_the_end_of_the_video(app, helper, work):  # noqa: F811
    helper.brains |= {"free": (mine := Seeing("qwen", "1: Restaurante Taverna")), "paid": (paid := Seeing("Claude", "1: x"))}
    one = hazy(helper, "Reitouante Taven")
    asks(app, helper, work)
    assert not mine.shown and not paid.shown
    helper.research.sightings._ended = time.monotonic()
    asks(app, helper, work)
    assert one.by == "qwen" and not paid.shown
    helper.features.tick(False)
    assert until(app, lambda: mine.given_back == 1)             # nothing left to read: the graphics card is free again


def test_no_paid_one_where_she_is_kept_offline(app, helper, work):  # noqa: F811
    helper.research.scholar.online = False
    helper.brains["paid"] = brain = Seeing("Claude", "1: Restaurante Taverna")
    hazy(helper, "Reitouante Taven")
    asks(app, helper, work)
    assert not brain.shown


def test_people_and_plates_stay_here(app, helper, work):  # noqa: F811
    helper.brains["paid"] = brain = Seeing("Claude", "1: x")
    hazy(helper, "Embaindo Mad").private = True
    hazy(helper, "AB 12 CDE")
    helper.features.tick(False)
    assert not work.busy and not brain.shown


def test_a_made_up_answer_changes_nothing(app, helper, work):  # noqa: F811
    helper.brains["paid"] = Seeing("Claude", "1: Farmacia Central")
    one = hazy(helper, "DIGNO")
    asks(app, helper, work)
    assert one.text == "DIGNO" and not one.by


def test_there_is_an_end_to_what_one_video_may_cost(app, helper, work):  # noqa: F811
    helper.brains["paid"] = brain = Seeing("Claude", "1: ?")
    work.video, work.who, work.sheets = 1, "paid", SHEETS["paid"]
    hazy(helper, "Reitouante Taven")
    helper.features.tick(False)
    assert not work.busy and not brain.shown


def test_a_failure_is_told_once_and_then_it_rests(app, helper, work):  # noqa: F811
    helper.brains["paid"] = Seeing("Claude", BrainError("The line is down."))
    hazy(helper, "Reitouante Taven")
    asks(app, helper, work)
    asks(app, helper, work)
    assert len(helper.lines) == 1 and "line is down" in helper.lines[0] and work.rest_until > time.monotonic()


def test_switched_off_while_it_reads_nothing_comes_back(app, helper, work, monkeypatch):  # noqa: F811
    gate, brain = threading.Event(), Seeing("Claude", "1: Restaurante Taverna")
    think = brain.think
    brain.think = lambda on_text, stop: (gate.wait(5), think(on_text, stop))[1]
    helper.brains["paid"] = brain
    one = hazy(helper, "Reitouante Taven")
    helper.features.tick(False)
    helper.hear("turn off the AI sign reader", typed=True)
    gate.set()
    until(app, lambda: False, 0.4)
    assert one.text == "Reitouante Taven" and work._stop.is_set() is False or not one.by


def test_she_says_who_reads(app, helper, work):  # noqa: F811
    helper.brains["paid"] = Seeing("Claude", "1: Restaurante Taverna")
    hazy(helper, "Reitouante Taven")
    asks(app, helper, work)
    helper.hear("who reads the signs?", typed=True)
    assert "Claude" in helper.said[-1] and "1 sign " in helper.said[-1]


def test_a_line_copied_onto_its_neighbours_confirms_nothing(app, helper, work):  # noqa: F811
    helper.brains["paid"] = Seeing("Claude", "1: HILLS THAMNOR TOUR\n2: HILLS THAMNOR TOUR")
    pair = hazy(helper, "Dloiwistu"), hazy(helper, "Embaindo")
    asks(app, helper, work)
    assert not any(one.by for one in pair)
