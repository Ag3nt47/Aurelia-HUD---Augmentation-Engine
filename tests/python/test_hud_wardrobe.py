"""The window about what somebody wears: for the one the pointer rests on, and for nobody else."""

import json
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.hud import wardrobe as module
from aurelia.hud.follow import REST_S, Follower
from aurelia.hud.wardrobe import LOOKING
from aurelia.mind import clothes
from aurelia.mind.dive import View
from aurelia.mind.nets import Seen
from aurelia.mind.scholar import Look
from aurelia.mind.tracks import Track, Tracker
from aurelia.sense.snap import Target
from aurelia.spatial import themes
from aurelia.spatial.scene_manager import side_of
from test_hud_ambient import open_stories, playing  # noqa: F401 - fixture
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


def walker(number, x, name="person"):
    now = time.monotonic()
    one = Track(number, (x, 40, 100, 300), now, score=0.9, hits=5, since=now - 5)
    one.names[name] = 3
    return one


def street():
    """Two people in a video, red-green-blue as a screen gives it: each in a black jacket, blue trousers and white shoes."""
    picture = np.full((360, 640, 3), 120, np.uint8)
    for x in (100, 400):
        picture[80:200, x + 20:x + 80], picture[200:320, x + 25:x + 75], picture[320:340, x + 25:x + 50] = (20, 20, 20), (40, 80, 170), (245, 245, 245)
    return picture


class Nets:
    """Finds a jacket, trousers and a necklace on whoever stands in the picture, when it is let."""

    def __init__(self):
        self.go, self.sought, self.threads = threading.Event(), [], set()
        self.go.set()

    def seek(self, picture, names, least, each, soon):
        self.sought.append(picture.shape)
        self.threads.add(threading.current_thread().name)
        self.go.wait(5)
        h, w = picture.shape[:2]
        return [Seen("jacket", 0.6, (int(w * 0.24), int(h * 0.19), int(w * 0.5), int(h * 0.35))), Seen("jeans", 0.5, (int(w * 0.28), int(h * 0.53), int(w * 0.43), int(h * 0.35))),
                Seen("beard", 0.7, (int(w * 0.4), int(h * 0.1), int(w * 0.2), int(h * 0.06)))]

    def things(self, picture, least=0.4, soon=False):
        return []

    moving = things


@pytest.fixture
def people(playing, helper, monkeypatch):
    research = playing
    nets = research.nets = Nets()
    here = {"seeker", "finder"}
    monkeypatch.setattr(research.abilities, "has", lambda key: key in here)
    monkeypatch.setattr(research.abilities, "_allowed", lambda: False)
    monkeypatch.setattr(module.sight, "ready", lambda: False)
    one, other, now = walker(7, 100), walker(8, 400), time.monotonic()
    picture = street()
    research.follower.tracker.tracks, research.follower._newest = [one, other], (now, picture[..., ::-1].copy(), picture)
    research.follower._pointer = lambda: research.scholar.point
    research.wardrobe._timer.stop()
    research.opened = []
    monkeypatch.setattr(helper.guide, "_open", research.opened.extend)

    def point(track):
        x = track.box[0] + 50 if track is not None else 5000
        research.scholar.point = (x, 150, time.monotonic())
    research.point_at = point
    yield SimpleNamespace(research=research, one=one, other=other, nets=nets, here=here, wardrobe=research.wardrobe, point=point)
    nets.go.set()
    research.wardrobe.leave()
    research.follower.tracker.tracks, research.follower.tracker.locked, research.follower._newest = [], None, None


def rest(people, track):
    """As the follower does it: the pointer has rested on them for a moment."""
    people.point(track)
    people.research.follower._take(track)
    people.research.follower._by_pointer = track.number
    people.research.follower.rested.emit(track)


def window(helper, people):
    story = helper.manager.stories[people.wardrobe.on.story]
    return story, {w.id: w.payload for w in story.scene.windows}


def test_a_window_at_once_and_then_every_piece_with_its_button(app, helper, people):
    people.nets.go.clear()
    said = len(helper.said)
    rest(people, people.one)
    story, windows = window(helper, people)
    assert list(windows) == ["seen"] and windows["seen"]["caption"] == LOOKING and windows["seen"]["image"]
    assert side_of(story.scene.storyline_id, "image_canvas") == "right"
    people.nets.go.set()
    assert until(app, lambda: people.wardrobe.on.known)
    story, windows = window(helper, people)
    assert [r["label"] for r in windows["seen"]["regions"]] == ["black jacket", "blue jeans"] and windows["seen"]["caption"] == "Also to be seen: a beard"
    assert [a["label"] for a in windows["do"]["actions"]] == ["Black jacket", "Blue jeans"] and len(windows) == 2
    helper.research.outbound({"type": "USER_ACTION", "storyline_id": story.scene.storyline_id, "action_id": "link1"})
    assert len(people.research.opened) == 1 and people.research.opened[0].endswith("q=blue+jeans")
    assert len(helper.said) == said and people.nets.threads == {"aurelia-wardrobe"}


def test_on_the_next_one_the_old_window_goes_and_what_was_begun_for_it_is_dropped(app, helper, people):
    people.nets.go.clear()
    rest(people, people.one)
    before = people.wardrobe.on.story
    assert until(app, lambda: people.nets.sought)
    rest(people, people.other)
    app.processEvents()
    assert helper.manager.stories.get(before) is None or helper.manager.stories[before].state != "open"
    assert open_stories(helper) == [people.wardrobe.on.story]
    people.nets.go.set()
    assert until(app, lambda: people.wardrobe.on.known)
    assert people.wardrobe.on.number == 8 and open_stories(helper) == [people.wardrobe.on.story] and len(people.nets.sought) == 2


def test_who_walks_out_of_the_picture_is_looked_at_to_the_end(app, helper, people):
    people.nets.go.clear()
    rest(people, people.one)
    people.research.follower.tracker.tracks = [people.other]
    people.point(None)
    people.wardrobe.tick()
    assert people.research.follower.tracker.locked is None                 # the pointer may take somebody else
    one = people.wardrobe.on
    people.nets.go.set()
    assert until(app, lambda: one.known) and people.wardrobe.on is one and one.worn.pieces
    people.wardrobe.tick()
    assert people.wardrobe.on is one                                       # it is there to be read
    one.left -= module.READ_S + 1
    one.known -= module.READ_S + 1
    people.wardrobe.tick()
    app.processEvents()
    assert people.wardrobe.on is None and not open_stories(helper)


def test_it_stays_while_the_pointer_is_on_them_or_on_its_window(app, helper, people):
    rest(people, people.one)
    one = people.wardrobe.on
    assert until(app, lambda: one.known)
    one.known -= 100
    people.wardrobe.tick()
    assert one.left == 0.0 and people.wardrobe.on is one
    people.point(None)
    people.wardrobe.tick()
    assert one.left
    helper.manager.stories[one.story].under_pointer.add("do")              # the hand is on its way to a button
    people.wardrobe.tick()
    assert one.left == 0.0 and people.wardrobe.on is one


def test_closed_by_hand_it_does_not_come_back(app, helper, people):
    rest(people, people.one)
    helper.manager.take_back(people.wardrobe.on.story)
    people.wardrobe.tick()
    assert people.wardrobe.on is None and people.research.follower._left_alone == 7 and people.research.follower._pointed_at() is None


def test_nothing_of_the_picture_is_written_down(app, helper, people, monkeypatch, tmp_path):
    kept = []
    monkeypatch.setattr(people.research.record, "add", lambda what, **more: kept.append((what, more)) or "")
    rest(people, people.one)
    assert until(app, lambda: people.wardrobe.on.known)
    assert "clothes" in [what for what, _ in kept]
    assert "picture" not in json.dumps(kept, default=str) and "jacket" not in json.dumps(kept, default=str)
    assert not [path for path in tmp_path.rglob("*") if path.suffix in (".jpg", ".png")]
    assert not any(b"base64" in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())


def test_only_the_one_who_is_pointed_at(app, helper, people):
    people.research._came_by(people.one)
    people.research._study_one(people.one, [np.zeros((300, 100, 3), np.uint8)])       # locked on to by a word, and not by the pointer
    app.processEvents()
    assert people.wardrobe.on is None and not people.nets.sought and not open_stories(helper)


def test_what_she_needs_is_fetched_first_and_the_window_says_so(app, helper, people, monkeypatch):
    people.here.discard("seeker")
    wanted = []
    monkeypatch.setattr(people.research.abilities, "want", lambda key, why="", wait=False: wanted.append(key) or key in people.here)
    people.research.abilities.getting["seeker"] = 40
    rest(people, people.one)
    assert until(app, lambda: "40 %" in window(helper, people)[1]["seen"]["caption"]) and not people.nets.sought and wanted[0] == "seeker"
    people.research.abilities.getting.pop("seeker")
    people.here.add("seeker")
    assert until(app, lambda: people.wardrobe.on.known) and people.wardrobe.on.worn.pieces


def test_nothing_made_out_is_said_so_without_a_button(app, helper, people):
    people.nets.seek = lambda *a, **k: []
    rest(people, people.one)
    assert until(app, lambda: people.wardrobe.on.known)
    windows = window(helper, people)[1]
    assert list(windows) == ["seen"] and windows["seen"]["caption"] == module.NOTHING


def test_a_photo_has_it_too(app, helper, people, monkeypatch):
    research, picture = people.research, street()[..., ::-1].copy()
    monkeypatch.setattr(Follower, "on", property(lambda self: False))
    people.nets.things = lambda given, least=0.4, soon=False: [Seen("Person", 0.9, (100, 40, 100, 300)), Seen("Person", 0.8, (400, 40, 100, 300))] if given.shape[1] == 640 else []
    look = Look(Target("image", (1000, 100, 640, 360)), ("k",), 0.0, about="picture", state="named", name="street", picture=picture)
    look.sharp = View(picture, 1000, 100, 1.0)
    research.scholar.look = look
    monkeypatch.setattr(helper, "_covered", lambda point: False)
    research.scholar.point = (1150, 300, time.monotonic() - 5)

    def on(spot):
        people.wardrobe.tick()
        return people.wardrobe.on is not None and people.wardrobe.on.spot == spot
    assert until(app, lambda: on((1100, 140, 100, 300)))
    assert until(app, lambda: people.wardrobe.on.known) and [p.name for p in people.wardrobe.on.worn.pieces] == ["black jacket", "blue jeans"]
    research.scholar.point = (1450, 300, time.monotonic() - 5)             # on to the other one
    assert until(app, lambda: on((1400, 140, 100, 300)))
    research.scholar.point = (1300, 300, time.monotonic() - 5)             # between the two: nobody
    people.wardrobe.tick()
    assert people.wardrobe.on.left
    research._turns += 1                                                   # another photo
    people.wardrobe.tick()
    assert people.wardrobe.on is None


def test_the_sheet_holds_the_person_and_each_piece_by_itself():
    crop = np.full((40, 90, 3), 200, np.uint8)
    pieces = [clothes.Piece("over", "jacket", (0, 0, 90, 40), 0.5, "black", picture=crop) for _ in range(7)]
    jpeg, marks = module.sheet(np.zeros((400, 150, 3), np.uint8), pieces)
    assert jpeg[:2] == b"\xff\xd8" and len(marks) == 7
    assert all(0 <= m["x"] < m["x"] + m["w"] <= 1 and 0 <= m["y"] < m["y"] + m["h"] <= 1.001 for m in marks)
    assert len({(round(m["x"], 3), round(m["y"], 3)) for m in marks}) == 7


# -- the follower: whom the pointer is on
@pytest.fixture
def follower(app):
    at = [150, 100, time.monotonic() - 10]
    made = Follower(themes.resolve(None), app, find=lambda p: [], study=lambda *a: None, pointer=lambda: tuple(at))
    made.area, made.began, made.tracker, made.at = (0, 0, 640, 360), time.monotonic() - 20, Tracker(), at
    made.tracker.tracks = [walker(7, 100), walker(8, 400), walker(9, 250, "car")]
    yield made
    made.area = None


def test_going_along_with_somebody_counts_as_resting_on_them(follower):
    follower.at[2] = time.monotonic()                                      # the pointer moves all the while
    assert follower._pointed_at() is None
    follower._with = (7, time.monotonic() - 1.0)
    assert follower._pointed_at().number == 7
    follower.at[0], follower._with = 300, (9, time.monotonic() - 1.0)      # a car has to be rested on
    assert follower._pointed_at() is None
    follower.at[2] -= REST_S + 0.1
    assert follower._pointed_at().number == 9


def test_the_pointer_on_a_window_of_hers_is_on_nobody_under_it(follower):
    follower.covered = lambda x, y: True
    assert follower._pointed_at() is None


def test_what_the_pointer_took_makes_way_for_the_next_and_what_was_asked_for_does_not(follower):
    one, other = follower.tracker.tracks[:2]
    follower._take(one)
    follower.at[0] = 450
    assert not follower._makes_way(other)                                  # "lock on to the woman in red" holds
    follower._by_pointer = 7
    assert follower._makes_way(other)
    follower.at[0] = 150
    assert not follower._makes_way(other)                                  # still on the first one
    follower.tracker.tracks = [other]
    assert follower._makes_way(other)
    follower.lets_go(7)
    assert follower.tracker.locked is None and follower._left_alone is None


def test_who_walks_by_under_a_pointer_that_lies_still_is_not_taken(follower):
    follower._taken_at = (7, 150, 100)
    assert follower._pointed_at().number == 7
    follower.tracker.tracks = [walker(8, 100)]                             # the first one has gone, and another comes along
    assert follower._pointed_at() is None
    follower.at[0] = 190                                                   # the pointer goes to them
    follower._with = (8, time.monotonic() - 1.0)
    assert follower._pointed_at().number == 8


def test_two_people_within_one_step_of_the_clock_have_a_window_each(monkeypatch):
    from aurelia.spatial import storyteller
    monkeypatch.setattr(storyteller.time, "monotonic_ns", lambda: 1045875000000)       # Windows moves it every 16 ms
    assert storyteller.fresh() != storyteller.fresh()


def test_the_uniform_and_the_word_on_it_come_first_and_a_name_tag_is_not_told(app, helper, people, monkeypatch):
    research, nets = people.research, people.nets
    held, table = clothes.outfit._table("uniform")
    monkeypatch.setattr(module.sight, "ready", lambda: True)
    monkeypatch.setattr(research.eyes, "numbers", lambda picture: table[held.index("police")])
    monkeypatch.setattr(research.abilities, "has", lambda key: key in {"seeker", "finder", "reader"})
    nets.writing = lambda picture, least, longest, soon: [SimpleNamespace(text=text, box=(40, 90, 20, 10)) for text in ("POLICE", "MCKENZIE")]
    nets.go.clear()
    rest(people, people.one)
    caption = lambda: window(helper, people)[1]["seen"]["caption"]
    assert until(app, lambda: "police uniform" in caption())          # while she looks on for the rest
    shown = caption()
    assert "On it: POLICE" in shown and "MCKENZIE" not in shown
    nets.go.set()
