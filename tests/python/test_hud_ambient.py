"""What she does with a playing video by herself: one sign at a time is taken, looked up, shown and let go."""

import time

import cv2
import pytest

from aurelia.hud import ambient as ambient_module
from aurelia.hud.ambient import PLACE_STORY, SIGN_STORY, Where, named_in
from aurelia.hud.follow import Follower
from aurelia.mind import signs
from aurelia.mind.finds import SIGN
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures
from test_mind_finds import CAFE, street


@pytest.fixture
def playing(app, helper, monkeypatch):
    """A video is followed, as far as she knows, and the map answers with one café."""
    research = helper.research
    monkeypatch.setattr(Follower, "on", property(lambda self: True))
    research.follower.area = (0, 0, 640, 360)
    monkeypatch.setattr(research.ambient, "_pointer", lambda: (5000, 5000))     # wherever the mouse of this computer is: not on the video
    asked = []

    def web(url, params=None, **more):
        asked.append((url, dict(params or {})))
        if "nominatim" in url and str((params or {}).get("q", "")).lower().startswith("kavarna"):
            return [CAFE]
        raise OSError("not in this test")
    research.scholar.lookup._web = web
    research.asked = asked
    yield research
    research.ambient.end()
    research.follower.area = None


def open_stories(helper):
    return sorted(name for name, story in helper.manager.stories.items() if story.state == "open" and name.startswith("aurelia-video"))


def test_the_town_in_a_videos_title():
    assert [p.name for p in named_in("Road traffic on Stritarjeva street, Ljubljana - Video")] == ["Ljubljana"]
    assert [p.name for p in named_in("Old Town Square Prague walking tour")] == ["Prague"]
    assert not named_in("Nice walk in the park") and not named_in("My Video - VLC") and not named_in("")


def test_a_sign_is_taken_looked_up_shown_beside_it_and_let_go(app, helper, playing, monkeypatch):
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    said = len(helper.said)
    ambient.begin("Walking in Ljubljana - Video")
    assert ambient.where is not None and ambient.where.name == "Ljubljana" and "title" in ambient.where.how
    assert until(app, lambda: PLACE_STORY in open_stories(helper))             # the map of where it is, from the title alone
    one = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(one.key, signs.read("KAVARNA ZVEZDA"))
    time.sleep(0.3)
    ambient.tick()
    assert ambient.on == one.key and one.held and one.note == "ANALYSING"
    ambient.tick()                                                             # read well: the map is asked at once
    assert until(app, lambda: SIGN_STORY in open_stories(helper))
    assert research.asked and "viewbox" in research.asked[0][1]                # near where the video is, and nowhere else
    card = helper.manager.stories[SIGN_STORY].scene.windows[0].payload
    fields = {f["label"]: f["value"] for f in card["fields"]}
    assert fields["Where"] == "Wolfova ulica 14, Ljubljana" and "Monday to Saturday" in fields["Open"] and "On the map" not in fields
    assert one.note in ("CAFÉ", "CAFE") and ambient.subject() is not None
    assert len(helper.said) == said                                            # and not a word was said
    keep, subject = helper._room()
    x, y, w, h = ambient.subject()
    assert any(k[0] <= x and k[1] <= y and k[0] + k[2] >= x + w for k in keep)  # none of her windows goes over the sign itself
    # It leaves the picture: what she found out is read for a moment longer, then comes down. The map of the street stays.
    finds.gone.append(finds.all.pop(one.key))
    ambient.tick()
    assert ambient.on == one.key and SIGN_STORY in open_stories(helper)
    monkeypatch.setattr(ambient_module, "LINGER_S", 0.0)
    ambient.tick()
    assert ambient.on is None and until(app, lambda: open_stories(helper) == [PLACE_STORY])
    again = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 40), time.monotonic(), score=0.97)
    time.sleep(0.3)
    ambient.tick()
    assert ambient.on is None and not again.held                               # she has been on it: not again so soon


def test_the_sign_under_the_pointer_is_taken_at_once_and_held_while_the_pointer_stays(app, helper, playing, monkeypatch):
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    monkeypatch.setattr(ambient_module, "HOLD_S", 0.0)
    monkeypatch.setattr(ambient_module, "LONGEST_S", 0.0)
    ambient.begin("Walking in Ljubljana - Video")
    cafe = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 40), time.monotonic(), score=0.97)
    two = street()
    cv2.putText(two, "HOTEL", (424, 264), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 240, 3)
    hotel = finds.add(two, SIGN, "HOTEL UNION", (420, 240, 150, 30), time.monotonic(), score=0.97)
    assert hotel is not None and hotel is not cafe
    ambient.saw(cafe.key, signs.read("KAVARNA ZVEZDA"))
    ambient.saw(hotel.key, signs.read("HOTEL UNION"))
    time.sleep(0.3)
    ambient.tick()
    first = ambient.on
    assert first in (cafe.key, hotel.key) and not ambient.by_hand
    other = hotel if first == cafe.key else cafe
    box = research.follower.sign_box(other.key)
    monkeypatch.setattr(ambient, "_pointer", lambda: (round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)))
    ambient.tick()                                                             # the pointer is on the other one: that one, now
    assert ambient.on == other.key and other.held and ambient.by_hand and not finds.all[first].held
    for _ in range(4):
        ambient.tick()                                                         # nothing takes its place while the pointer stays, however long
    assert ambient.on == other.key
    monkeypatch.setattr(ambient, "_pointer", lambda: (5, 5))
    ambient.tick()
    assert not ambient.by_hand                                                 # the pointer left: it goes the way any other does
    time.sleep(0.05)                                                           # a clock that ticks every 16 ms must have moved on
    ambient.tick()
    assert ambient.on != other.key


def test_a_sign_read_once_and_badly_waits_for_a_second_reading(app, helper, playing, monkeypatch):
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    monkeypatch.setattr(ambient_module, "UNSURE_S", 30.0)
    ambient.begin("Walking in Ljubljana - Video")
    one = finds.add(street(), SIGN, "KAVARNA ZVEZOA", (200, 100, 120, 40), time.monotonic(), score=0.86)
    ambient.saw(one.key, signs.read("KAVARNA ZVEZOA"))
    time.sleep(0.3)
    ambient.tick()
    ambient.tick()
    assert ambient.on == one.key and not research.asked                        # taken hold of, but the map is not asked by a name she may have misread
    for n in range(2):
        finds.add(street(), SIGN, "KAVARNA ZVEZDA", (201, 100, 120, 40), time.monotonic(), score=0.9)
    assert one.text == "KAVARNA ZVEZDA" and one.settled
    ambient.tick()
    assert until(app, lambda: bool(research.asked)) and research.asked[0][1]["q"] == "Kavarna Zvezda"


def test_the_second_line_of_a_board_is_not_a_sign_of_its_own(app, helper, playing):
    ambient, finds = playing.ambient, playing.follower.finds
    ambient.begin("A street - Video")
    top = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 24), time.monotonic(), score=0.97)
    under = finds.add(street(), SIGN, "Fine Cakes", (205, 126, 110, 14), time.monotonic(), score=0.97)
    for one, text in ((top, "KAVARNA ZVEZDA"), (under, "Fine Cakes")):
        ambient.saw(one.key, signs.read(text))
    time.sleep(0.3)
    ambient.tick()
    assert ambient.on == top.key                                               # the larger line is what the board is called
    ambient.since -= 60                                                        # she has been on it long enough
    ambient.tick()
    assert ambient.on is None
    ambient.tick()
    assert ambient.on is None and not under.held                               # the line under it went with it


def test_where_the_street_is_once_a_sign_says_so(app, helper, playing):
    ambient, finds = playing.ambient, playing.follower.finds
    ambient.begin("IMG_2041.mp4 - Player")                                     # the title names no town
    assert ambient.where is None and PLACE_STORY not in open_stories(helper)
    ambient._place_known(Where("Ljubljana", 46.0503, 14.5068, "SI", "Kavarna Zvezda is there, and nowhere else by that name", exact=True))
    assert until(app, lambda: PLACE_STORY in open_stories(helper))
    windows = {w.id: w for w in helper.manager.stories[PLACE_STORY].scene.windows}
    assert {f["label"]: f["value"] for f in windows["place"].payload["fields"]}["How I know"].startswith("Kavarna Zvezda is there")
    # The button under its map: the globe over that very spot, and the globe was made ready as soon as the place was known.
    shown = []
    helper.research.proof.earth.show = lambda place=None: shown.append(place)
    assert "go" in windows and helper.research.outbound({"type": "USER_ACTION", "storyline_id": PLACE_STORY, "action_id": "globe"})
    assert until(app, lambda: bool(shown)) and shown[0].name == "Ljubljana" and shown[0].exact and round(shown[0].lat, 2) == 46.05
    ambient.end()
    assert until(app, lambda: not open_stories(helper))                        # the video is over: all of it goes


def test_a_street_named_after_a_town_is_not_in_that_town():
    from aurelia.hud.ambient import named_in
    assert [p.name for p in named_in("Nanjing Road, Shanghai - Video")] == ["Shanghai"]
    assert [p.name for p in named_in("Old town of Funchal, Madeira - Video")] == ["Funchal"]
    assert [p.name for p in named_in("Lisbon trams - Video")] == ["Lisbon"]


def test_a_sign_the_camera_walks_past_before_the_map_answers_still_gets_its_card(app, helper, playing, monkeypatch):
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    ambient.begin("Walking in Ljubljana - Video")
    one = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(one.key, signs.read("KAVARNA ZVEZDA"))
    time.sleep(0.3)
    ambient.tick()
    assert ambient.on == one.key
    finds.gone.append(finds.all.pop(one.key))                                  # three seconds, and the walk is past the café
    ambient.tick()
    assert ambient.on == one.key                                               # she was on it: the map is asked all the same
    assert until(app, lambda: SIGN_STORY in open_stories(helper))
    fields = {f["label"]: f["value"] for f in helper.manager.stories[SIGN_STORY].scene.windows[0].payload["fields"]}
    assert fields["Where"] == "Wolfova ulica 14, Ljubljana"
    monkeypatch.setattr(ambient_module, "LINGER_S", 0.0)
    ambient.tick()
    assert ambient.on is None and until(app, lambda: SIGN_STORY not in open_stories(helper))


def test_with_nobody_at_the_pointer_a_video_is_followed_and_things_in_it_are_taken_in_turn(app, helper, monkeypatch):
    from types import SimpleNamespace
    from aurelia.mind.tracks import Track
    research, ambient = helper.research, helper.research.ambient
    began, on = [], [False]
    monkeypatch.setattr(Follower, "on", property(lambda self: on[0]))
    monkeypatch.setattr(Follower, "start", lambda self, area, pid=0: (began.append(area), on.__setitem__(0, True), setattr(self, "area", area))[0])
    monkeypatch.setattr(research.ambient, "_pointer", lambda: (5000, 5000))
    research.scholar.lookup._web = lambda *a, **k: (_ for _ in ()).throw(OSError("not in this test"))
    try:
        research.playing(((700, 100, 640, 360), "A walk in Piran - Player", "player", 7))
        assert began == [(700, 100, 640, 360)] and research.hands_off and research._video.window == "A walk in Piran - Player"
        research.scholar.point = (20, 20, 0.0)                              # far from it
        assert research._still_there()                                      # and it goes on all the same
        research.playing(((702, 101, 640, 360), "A walk in Piran - Player", "player", 7))
        assert len(began) == 1                                              # the same one: not begun again
        # A car and a person are followed. Only the car is worth a look of its own, and only once nobody has been at the pointer for a while.
        tracker, now = research.follower.tracker, time.monotonic()
        car = Track(1, (100, 100, 120, 80), now, score=0.9, hits=5, since=now - 5)
        car.names["car"], car.colours["white"] = 3, 3
        person = Track(2, (300, 80, 60, 160), now, score=0.9, hits=5, since=now - 5)
        person.names["person"] = 3
        tracker.tracks = [car, person]
        locked = []
        monkeypatch.setattr(Follower, "lock", lambda self, words, pointer=None: (locked.append(words), setattr(self.tracker, "locked", int(words)), tracker.track(int(words)))[2])
        ambient.tick()
        assert ambient.thing is None and not locked                         # the pointer has only just come to rest
        ambient._rested = (5000, 5000, now - 10)
        # A larger car right at the camera sweeps out of the picture: it would be gone before a word about it shows.
        near = Track(3, (380, 150, 240, 200), now, score=0.9, hits=5, since=now - 5, speed=(260.0, 0.0))
        near.names["car"], near.colours["red"] = 3, 3
        tracker.tracks.append(near)
        ambient.tick()
        assert locked == ["1"] and ambient.thing == 1 and research.by_herself == 1
        tracker.tracks.remove(near)
        research.scholar.standing = SimpleNamespace(track=1, story="aurelia-found-track-1")
        taken = []
        helper._back.connect(taken.append)
        ambient._thing_since -= 60                                          # its time is up
        ambient.tick()
        app.processEvents()
        assert ambient.thing is None and tracker.locked is None and research.by_herself is None and "aurelia-found-track-1" in taken
        ambient._thing_next = 0.0
        ambient.tick()
        assert locked == ["1"]                                              # not the same car again so soon, and never the person
        # Somebody is at the mouse again: from here it is followed only as long as the pointer is on it.
        research.playing(None)
        assert not research.hands_off
    finally:
        research.follower.tracker.tracks, research.follower.tracker.locked = [], None
        research.scholar.standing = None
        ambient.end()
        research.follower.area, research._video, research.hands_off = None, None, False
