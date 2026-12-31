"""The plane trace: from an aircraft in a video to where it is now, step by step, and to the globe when asked."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.mind.commands import Command
from aurelia.mind.lookup import PRIVATE, Found
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


@pytest.fixture
def trace(app, helper, monkeypatch):  # noqa: F811
    research, one = helper.research, helper.features["trace"]
    monkeypatch.setattr(type(research.follower), "on", property(lambda self: True), raising=False)
    research.sightings.begin("Lukla", False)
    research.scholar.online = True
    one.on = True
    one._timer.stop()
    monkeypatch.setattr(research.scholar.lookup, "aircraft", lambda number: Found(number, "aircraft", number, code="70a0b1", facts={"Owner": "Tara Air", "Now": "9,000 feet, over Lukla"},
                                                                                 spots=[{"lat": 27.7, "lon": 86.7, "label": number}]))
    yield one
    one.on = False
    research.sightings.end()


def plane(trace, tail="9N-AIY", rows=None, spot=(27.6, 86.6)):
    album, picture = trace.hud.research.sightings.album, np.full((300, 600, 3), 90, np.uint8)
    album.vehicle(1, "white airplane", "white", picture, time.monotonic(), 180000.0)
    one = album.of("v1")
    if tail:
        one.tail, one.done = tail, True
        number = album.callsign(tail, f"tail{tail}", picture, time.monotonic(), 1.0)
        number.done, number.rows, number.spot = True, rows or {"Type": "DHC-6 Twin Otter", "Owner": "Tara Air", "Registered in": "Nepal"}, spot
    return one


def states(trace):
    return {step["id"]: step["state"] for step in trace.steps()}


def test_the_steps_are_ticked_off_from_the_scan_to_the_live_position(app, helper, trace):  # noqa: F811
    plane(trace, tail="")
    trace._look()
    assert states(trace) == {"scan": "doing", "tail": "doing", "register": "todo", "live": "todo", "globe": "todo"}
    plane(trace)
    trace._look()
    assert until(app, lambda: trace._spot == (27.7, 86.7))
    trace._look()
    assert states(trace) == {"scan": "done", "tail": "done", "register": "done", "live": "done", "globe": "todo"}
    assert until(app, lambda: {"steps", "spot", "do"} <= set(helper.manager.stories[trace.story_id()].frames))
    assert trace.words() == "9N-AIY is at 9,000 feet, over Lukla."


def test_asked_for_the_globe_opens_and_follows_it(app, helper, trace, monkeypatch):  # noqa: F811
    plane(trace)
    opened, asked = [], []
    earth = SimpleNamespace(_have=lambda wait: True, aircraft=lambda code, at: asked.append(code) or ("2,700 m up", (27.7, 86.7), "http://localhost:4173/#follow"), close=lambda: None)
    monkeypatch.setattr(helper.research.proof, "earth", earth)
    monkeypatch.setattr(helper.guide, "_open", opened.extend)
    trace._look()
    assert not opened                           # not over the video by itself
    helper.hear("show that plane in God's Eye View", typed=True)
    assert until(app, lambda: opened == ["http://localhost:4173/#follow"]) and asked == ["70a0b1"]
    assert states(trace)["globe"] == "done"
    assert trace.pressed({"type": "USER_ACTION", "action_id": "globe", "story_id": trace.story_id()})
    assert until(app, lambda: len(opened) == 2)


def test_a_plane_that_is_not_in_the_air_is_shown_where_it_was_filmed(app, helper, trace, monkeypatch):  # noqa: F811
    from aurelia.mind.places import Place
    lookup = helper.research.scholar.lookup
    monkeypatch.setattr(lookup, "aircraft", lambda number: Found(number, "aircraft", number, code="70a0b1", facts={"Owner": "Tara Air", "Now": "not in the air, or out of reach of the receivers"}))
    shown = []
    monkeypatch.setattr(helper.research.proof, "earth", SimpleNamespace(show=shown.append, close=lambda: None))
    monkeypatch.setattr(helper.research.ambient, "where", SimpleNamespace(name="Lukla", country="NP", lat=27.69, lon=86.73, exact=True, wide=False))
    plane(trace, spot=None)
    trace._look()
    assert until(app, lambda: bool(trace._now))
    trace.obey(Command("globe"), True)
    assert until(app, lambda: len(shown) == 1) and isinstance(shown[0], Place) and shown[0].name == "Lukla"
    assert states(trace)["live"] == "failed" and "not in the air" in helper.said[-1] and "filmed" in helper.said[-1]


def test_an_airlines_name_on_the_plane_does_where_the_register_has_nothing(app, helper, trace, monkeypatch):  # noqa: F811
    from aurelia.mind.skies import Aloft
    monkeypatch.setattr(helper.research.scholar.lookup.skies, "one", lambda number: (Aloft("70a0b1", "", number, "", 27.7, 86.7, 9000.0, 250.0), True))
    one = plane(trace, rows={"Registered in": "Nepal"}, spot=None)
    trace._look()
    assert states(trace)["live"] == "skipped" and "whose it is" in trace.words()
    one.airline = "Tara Air"
    trace._look()
    assert until(app, lambda: trace._spot == (27.7, 86.7)) and states(trace)["live"] == "done" and trace._code == "70a0b1"


def test_a_position_without_words_is_still_an_answer(app, helper, trace):  # noqa: F811
    plane(trace)
    trace._look()
    helper.hear("where is that plane right now", typed=True)
    assert until(app, lambda: any("9N-AIY" in said for said in helper.said))


def test_what_belongs_to_a_person_is_never_followed(app, helper, trace, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(helper.research.scholar.lookup, "aircraft", lambda number: asked.append(number))
    monkeypatch.setattr(helper.guide, "_open", asked.append)
    plane(trace, "N123AB", {"Type": "Cessna 172", "Owner": PRIVATE, "Now": "not followed: it belongs to a person"}, None)
    trace._look()
    assert trace.obey(Command("globe"), True)
    app.processEvents()
    assert not asked and states(trace)["live"] == "skipped" and states(trace)["globe"] == "skipped"
    assert "spot" not in helper.manager.stories[trace.story_id()].frames
    assert "not followed" in helper.said[-1]


def test_a_card_that_was_closed_does_not_come_back_by_itself(app, helper, trace):  # noqa: F811
    one = plane(trace)
    trace._look()
    trace._shown_at -= 5
    helper.manager.stories.pop(trace.story_id(), None)
    trace._look()
    trace._look()
    assert trace.plane is None and id(one) in trace._closed


@pytest.mark.parametrize("said, name", [("show that plane in God's Eye View", "trace.globe"), ("follow it on the globe", "trace.globe"), ("where is that plane right now?", "trace.where"),
                                        ("locate that plane in real time", "trace.globe"), ("scan the plane", "trace.where")])
def test_how_it_is_asked_for(helper, trace, said, name):  # noqa: F811
    plane(trace)
    assert any(pattern.fullmatch(said) and f"{key}.{order}" == name for key, order, pattern in helper.features._patterns)
