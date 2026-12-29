"""The chain on the HUD: the first answer from the picture alone, the clues after it, a match with another photo, and where she stops."""

from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.hud.whereabouts import STORY
from aurelia.mind import spot
from aurelia.mind.cluebook import BY_KEY
from aurelia.mind.deduce import COUNTRY, FACING, SPOT
from aurelia.mind.places import Place

from test_hud_assistant import app, helper, until  # noqa: F401 - the fixtures
from test_mind_deduce import globe  # noqa: F401
from test_proof import shown

PICTURE = np.zeros((300, 400, 3), np.uint8)


@pytest.fixture
def where(helper, globe, monkeypatch):  # noqa: F811
    found = helper.research.proof.whereabouts
    monkeypatch.setattr(found.hunch, "ready", lambda: True)
    monkeypatch.setattr(found.hunch, "world", lambda: globe)
    found.near = (48.2, 16.4)
    monkeypatch.setattr(found.hunch, "look", lambda pictures: globe.like(*found.near, 60.0))
    monkeypatch.setattr(helper.research.eyes, "numbers", lambda p: np.zeros(4), raising=False)
    monkeypatch.setattr(found, "_read", lambda pictures: list(found.words))
    monkeypatch.setattr(found, "_people", lambda picture: list(found.people))
    monkeypatch.setattr(found, "_clues", lambda picture, looks: list(found.seen))
    monkeypatch.setattr(spot, "views", lambda *a, **k: [])
    found.words, found.people, found.seen = [], [], []
    helper.research.scholar.online = False
    return found


def subject():
    return SimpleNamespace(look=None, name="street", picture=PICTURE)


def test_the_answer_comes_in_steps_and_is_said(app, helper, where):  # noqa: F811
    assert where.tell(subject(), [PICTURE], "street", "street")
    story = shown(app, helper, STORY)
    assert {"steps", "map"} <= set(story.frames)
    assert until(app, lambda: any("Austria" in said for said in helper.said))


def test_a_clue_that_fits_is_told_and_one_that_does_not_is_left_out(app, helper, where):  # noqa: F811
    fits = next(c for c in BY_KEY.values() if "AT" in c.lands and len(c.lands) < 40)
    strange = next(c for c in BY_KEY.values() if "AT" not in c.lands and "TH" in c.lands and len(c.lands) < 12)
    where.seen = [(strange, 0.1)]
    where.tell(subject(), [PICTURE], "street", "street")
    app.processEvents()
    assert not any("I also see" in said for said in helper.said), helper.said
    where.seen = [(fits, 0.4)]
    where.tell(subject(), [PICTURE], "street", "street")
    assert until(app, lambda: any(said.startswith("I also see") and "fits" in said for said in helper.said))


def test_of_a_person_she_names_the_country_and_goes_no_closer(app, helper, where, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(where, "_closer", lambda *a: asked.append(a))
    helper.research.scholar.online = True
    where.people = [0.4]
    where.tell(subject(), [PICTURE], "street", "street")
    assert asked == []
    where.people = []
    where.tell(subject(), [PICTURE], "street", "street")
    assert len(asked) == 1


def test_a_landmark_leads_to_the_spot_and_the_way_the_camera_looked(app, helper, where, monkeypatch):  # noqa: F811
    helper.research.scholar.online = True
    view = spot.View(48.8585, 2.2930, "x", "Panoramax", 90.0)
    kept = []
    monkeypatch.setattr(where, "_show", lambda found, *a: kept.append(found))
    monkeypatch.setattr(spot, "beside", lambda *a, **k: SimpleNamespace(view=view, shared=60, heading=95.0))
    where.landmark("Eiffel Tower", Place("Eiffel Tower", "FR", lat=48.8584, lon=2.2945), 90, subject(), PICTURE)
    found = kept[-1]
    assert found.step(COUNTRY).name == "France" and found.step(SPOT).name.startswith("48.858") and found.step(FACING).name.startswith("east")
    assert until(app, lambda: any("the camera looked east" in said for said in helper.said))


def test_an_older_question_is_dropped(app, helper, where, monkeypatch):  # noqa: F811
    helper.research.scholar.online = True
    kept = []
    monkeypatch.setattr(where, "_show", lambda found, *a: kept.append(found))

    def slow(*a, **k):
        where._turn += 1                # another question came while the photos were compared
        return SimpleNamespace(view=None, shared=60, heading=None)
    monkeypatch.setattr(spot, "beside", slow)
    where.landmark("Eiffel Tower", Place("Eiffel Tower", "FR", lat=48.8584, lon=2.2945), 90, subject(), PICTURE)
    assert len(kept) == 1 and not any("Got it" in said for said in helper.said)
