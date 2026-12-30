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
