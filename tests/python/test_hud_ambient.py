"""What she does with a playing video by herself: one sign at a time is taken, looked up, shown and let go."""

import base64
import threading
import time

import cv2
import numpy as np
import pytest

from aurelia.hud import ambient as ambient_module
from aurelia.hud import research as research_module
from aurelia.hud.ambient import PLACE_STORY, SIGN_STORY, Where, named_in
from aurelia.hud.follow import Follower
from aurelia.mind import signs
from aurelia.mind.eyes import Guess
from aurelia.mind.finds import SIGN
from aurelia.mind.lookup import Found
from aurelia.mind.tracks import Track
from test_hud_assistant import app, helper, seen, until  # noqa: F401 - fixtures
from test_hud_follow import PAINT, StillEyes, reader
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


def a_car(number, colour, x=100):
    """A car the follower has had in sight for five seconds, standing still."""
    now = time.monotonic()
    car = Track(number, (x, 100, 120, 80), now, score=0.9, hits=5, since=now - 5)
    car.names["car"], car.colours[colour] = 3, 3
    return car


@pytest.fixture
def parked(playing):
    """A walk along parked cars: a grey one stands in the picture that plays, and nobody has been at the pointer for a while."""
    research, now = playing, time.monotonic()
    picture = np.full((360, 640, 3), 60, np.uint8)
    picture[100:180, 100:220] = (150, 150, 160)                                # the car, red-green-blue as a screen gives it
    car = a_car(25, "grey")
    research.follower.tracker.tracks, research.follower._newest = [car], (now, picture[..., ::-1].copy(), picture)
    research.ambient._rested = (5000, 5000, now - 10)
    yield car
    research.ambient.end()
    research.follower.tracker.tracks, research.follower.tracker.locked, research.follower._newest, research.scholar.standing = [], None, None, None


def window_about(helper, research):
    """The story of the thing she took up by herself, and its windows by their names."""
    story = helper.manager.stories[research.scholar.standing.story]
    return story, {window.id: window for window in story.scene.windows}


def rows(window):
    return {field["key"]: field["value"] for field in window.payload["fields"]}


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
    assert helper.manager.fixed() and all(matters <= 1 for _, matters in subject)       # her windows keep their places: the map does not dodge a sign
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
    assert {f["label"]: f["value"] for f in windows["place"].payload["fields"]}["Because"].startswith("Kavarna Zvezda is there")
    ambient._news_came([("The old town is closed to cars", "BBC", "2026-12-29"), ("A new bridge", "DW", "")])       # these were refused, and with them all that came later
    assert until(app, lambda: "news" in {w.id for w in helper.manager.stories[PLACE_STORY].scene.windows})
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
        about = research.scholar.standing.story                             # a window about it stands from the moment she took it up
        taken = []
        helper._back.connect(taken.append)
        ambient._thing_since -= 60                                          # its time is up
        ambient.tick()
        app.processEvents()
        assert tracker.locked is None and ambient.thing == 1 and about not in taken     # she lets go of it, and its window stands on to be read
        ambient._thing_known -= 60                                          # and it was
        ambient.tick()
        app.processEvents()
        assert ambient.thing is None and tracker.locked is None and research.by_herself is None and about in taken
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


def test_a_thing_she_takes_up_shows_a_window_at_once(app, helper, playing, parked, monkeypatch):
    """A walk along a row of parked cars, and nobody at the pointer. She takes up a grey car, and before she knows any more
    about it a window stands at the side: what the follower calls it, how it looks in the video, and a line that says
    she is looking into it. In the take that asked for this she took up five things, and not one of them got a window."""
    research, ambient = playing, playing.ambient
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    began = time.monotonic()
    ambient.tick()
    assert ambient.thing == 25 and research.by_herself == 25 and research.follower.tracker.locked == 25
    story, windows = window_about(helper, research)
    assert story.state == "open" and story.frames["seen"].isVisible() and time.monotonic() - began < 0.5
    assert (windows["seen"].component, windows["seen"].title, windows["seen"].payload["caption"]) == ("image_canvas", "Grey car", "Looking into it…")
    cut = cv2.imdecode(np.frombuffer(base64.b64decode(windows["seen"].payload["image"].split(",", 1)[1]), np.uint8), cv2.IMREAD_COLOR)
    assert cut.shape[:2] == (99, 139) and abs(int(cut[50, 70, 0]) - 160) < 12 and abs(int(cut[2, 2, 0]) - 60) < 12      # the car with a little around it, blue first
    screen = helper.manager._screen_for(story.anchor)
    assert story.frames["seen"].geometry().left() > screen.center().x()        # at the side, not over the middle


def test_in_a_halted_picture_she_takes_each_thing_up_once(app, helper, playing, parked):
    """A paused walk: the same two parked cars got a window in turn, over and over, for three minutes."""
    ambient, follower, now = playing.ambient, playing.follower, time.monotonic()
    kind = f"{parked.colour} {parked.name}".lower()
    ambient._kinds_done[kind] = now - 40            # looked into since the picture stands still
    follower._moved = now - 60
    ambient.tick()
    assert follower.still and ambient.thing is None
    follower._moved = now                           # it plays on
    ambient.tick()
    assert ambient.thing == parked.number


def test_what_she_finds_out_fills_the_window_in_where_it_stands(app, helper, playing, parked, monkeypatch):
    """The window about the grey car stands. Then she sees that it is a sedan, and then the encyclopedia answers: both go
    into what is there. The picture she cut from the video keeps its place and is not opened again, the line under it
    says what she is doing, and what she found out comes below it."""
    research, ambient, asked, answer = playing, playing.ambient, [], threading.Event()
    monkeypatch.setattr(research_module, "EVERYDAY", frozenset())              # as for a thing one may not know
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.eyes = StillEyes(Guess("sedan", "car", 0.14))
    research.scholar.lookup.about = lambda name, sort="", **more: (asked.append(name), answer.wait(5.0), Found(name, sort, line="A sedan is a car with a boot of its own.", text="A sedan is a passenger car in a three-box configuration.", sources=["Wikipedia"]))[2]
    ambient.tick()
    story, windows = window_about(helper, research)
    frame, place = story.frames["seen"], story.frames["seen"].geometry()
    assert windows["seen"].title == "Grey car" and list(windows) == ["seen"]
    threading.Thread(target=research._study_one, args=(parked, [PAINT]), daemon=True).start()     # as the follower hands it on
    assert until(app, lambda: window_about(helper, research)[1]["seen"].title == "Grey sedan")
    story, windows = window_about(helper, research)
    assert windows["seen"].payload["caption"] == "Looking it up…" and list(windows) == ["seen"] and not ambient._thing_known
    answer.set()
    assert until(app, lambda: "facts" in window_about(helper, research)[1])
    story, windows = window_about(helper, research)
    assert asked == ["sedan"] and windows["seen"].payload["caption"] == "As seen in the video" and ambient._thing_known
    assert rows(windows["facts"])["Colour"] == "grey" and rows(windows["facts"])["In short"] == "A sedan is a car with a boot of its own."
    assert story.frames["seen"] is frame and frame.isVisible() and frame.geometry() == place       # the same window, where it stood
    assert story.frames["facts"].isVisible() and not story.frames["facts"].geometry().intersects(place)
    assert len([name for name in helper.manager.stories if name.startswith("aurelia-found-track")]) == 1


def test_what_a_car_is_everybody_knows(app, helper, playing, parked, monkeypatch):
    """"A car, or an automobile, is a motor vehicle with wheels" stood beside every car of a street. How it looked is kept,
    and what is its own: no article is fetched about what anybody knows."""
    research, ambient, asked = playing, playing.ambient, []
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.eyes = StillEyes(Guess("sedan", "car", 0.14))
    research.scholar.lookup.about = lambda name, sort="", **more: asked.append(name)
    ambient.tick()
    threading.Thread(target=research._study_one, args=(parked, [PAINT]), daemon=True).start()
    assert until(app, lambda: ambient._thing_known)
    _, windows = window_about(helper, research)
    assert not asked and windows["seen"].title == "Grey sedan" and windows["seen"].payload["caption"] == "As seen in the video"


def test_the_window_of_a_thing_the_camera_walks_past_stays_until_it_was_read(app, helper, playing, parked, monkeypatch):
    """She takes up the grey car, and two seconds later the walk is past it: before she got to look at it closely. Its window
    stays. She looks closer from the picture she has, the encyclopedia answers after the car is long gone, and what it says
    is shown and stands for six seconds more. Only then is the next car taken up: two windows never stand for one look."""
    research, ambient, tracker, asked, answer = playing, playing.ambient, playing.follower.tracker, [], threading.Event()
    monkeypatch.setattr(research_module, "EVERYDAY", frozenset())              # as for a thing one may not know
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.eyes = StillEyes(Guess("taxi", "vehicle", 0.106), Guess("police car", "vehicle", 0.104), Guess("SUV", "car", 0.103))
    research.scholar.lookup.about = lambda name, sort="", **more: (asked.append(name), answer.wait(5.0), Found(name, sort, line="A car is a motor vehicle with wheels.", sources=["Wikipedia"]))[2]
    ambient.tick()
    story, windows = window_about(helper, research)
    tracker.tracks = [a_car(26, "red", x=400)]                                 # the grey one is out of the picture, and a red one is in it
    ambient.tick()
    assert tracker.locked is None and ambient.thing == 25 and story.state == "open"       # she lets go of it; its window stays
    assert until(app, lambda: asked == ["car"])                                # looked at from the picture she cut: a car, and no taxi
    assert until(app, lambda: window_about(helper, research)[1]["seen"].payload["caption"] == "Looking it up…")
    ambient._thing_next = 0.0
    ambient.tick()
    assert ambient.thing == 25 and tracker.locked is None and story.state == "open"       # the answer is still out: nothing else is taken up
    answer.set()
    assert until(app, lambda: bool(ambient._thing_known))
    story, windows = window_about(helper, research)
    assert windows["seen"].title == "Grey car" and windows["seen"].payload["caption"] == "As seen in the video"
    assert rows(windows["facts"])["In short"] == "A car is a motor vehicle with wheels."
    ambient._thing_known -= ambient_module.THING_READ_S - 1.0
    ambient.tick()
    assert ambient.thing == 25 and story.state == "open"                       # five seconds since the answer: still read
    ambient._thing_known -= 1.1
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and research.by_herself is None and story.state != "open" and research.scholar.standing is None
    ambient._thing_next = 0.0
    ambient.tick()
    assert ambient.thing == 26 and window_about(helper, research)[1]["seen"].title == "Red car"        # now the next one, with a window of its own


def test_a_window_whose_answer_never_comes_goes_twelve_seconds_after_the_thing_left(app, helper, playing, parked, monkeypatch):
    """The encyclopedia does not answer. The window about a car that is long out of the picture does not wait for it for ever."""
    research, ambient, answer = playing, playing.ambient, threading.Event()
    monkeypatch.setattr(research_module, "EVERYDAY", frozenset())              # as for a thing one may not know
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.eyes = StillEyes(Guess("sedan", "car", 0.14))
    research.scholar.lookup.about = lambda name, sort="", **more: (answer.wait(5.0), Found(name, sort))[1]
    try:
        ambient.tick()
        story, _ = window_about(helper, research)
        research.follower.tracker.tracks = []
        ambient.tick()
        assert until(app, lambda: window_about(helper, research)[1]["seen"].payload["caption"] == "Looking it up…")
        ambient._thing_left -= ambient_module.THING_LEFT_S - 1.0
        ambient.tick()
        assert ambient.thing == 25 and story.state == "open" and not ambient._thing_known
        ambient._thing_left -= 1.1
        ambient.tick()
        app.processEvents()
        assert ambient.thing is None and story.state != "open"
    finally:
        answer.set()
    time.sleep(0.05)
    app.processEvents()
    assert story.state != "open" and research.scholar.standing is None          # what comes after she let go of it for good opens nothing


def test_somebody_back_at_the_pointer_takes_her_window_about_a_thing_away_at_once(app, helper, playing, parked, monkeypatch):
    """What she took up by herself was for nobody in particular. When the person is back at the pointer it all goes at once,
    also while the window stands on after its thing: no six seconds are waited for then."""
    research, ambient = playing, playing.ambient
    ambient.tick()
    story, _ = window_about(helper, research)
    research.follower.tracker.tracks = []
    ambient.tick()
    assert ambient.thing == 25 and story.state == "open" and ambient._thing_left          # the car is gone and its window stays
    ambient._thing_since -= 3.0
    monkeypatch.setattr(ambient, "_pointer", lambda: (300, 200))               # a hand on the mouse
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and research.by_herself is None and research.scholar.standing is None and story.state != "open"


def test_a_thing_the_person_asks_for_while_her_window_about_it_stands_is_theirs(app, helper, playing, parked):
    """Her time on the grey car is up: she lets go of it, and its window stands on to be read. Then the person asks for that
    very car. From there it is theirs: it stays locked on to, and what she had put up about it by herself makes way."""
    research, ambient, tracker = playing, playing.ambient, playing.follower.tracker
    ambient.tick()
    story, _ = window_about(helper, research)
    ambient._thing_since -= 60
    ambient.tick()
    assert tracker.locked is None and ambient.thing == 25 and story.state == "open"
    assert research.follower.lock("25") is parked                              # asked for by word, with no hand on the mouse
    ambient.tick()
    app.processEvents()
    assert tracker.locked == 25 and ambient.thing is None and research.by_herself is None and story.state != "open"


def test_a_car_she_took_up_by_herself_is_never_read_for_what_stands_on_it(app, helper, playing, parked, monkeypatch):
    """Its plate is nobody's business. That holds when the person comes back in the middle of her look at the car too: she lets go
    of it then, and what she has in hand is not read after all as if it had been asked for."""
    from types import SimpleNamespace
    research, ambient, read, eyes = playing, playing.ambient, [], StillEyes(Guess("sedan", "car", 0.14))
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.abilities = SimpleNamespace(has=lambda key: True)                 # the reader is there
    research.nets = reader(lambda picture, least, **more: (read.append(picture.shape), [])[1])
    research.scholar.lookup.about = lambda name, sort="", **more: Found(name, sort)
    ambient.tick()
    story, _ = window_about(helper, research)
    judge = eyes.judge
    eyes.judge = lambda *given: (ambient._drop_thing(), judge(*given))[1]      # while she looks, it is let go of for good
    research.eyes = eyes
    research._study_one(parked, [np.full((80, 120, 3), 150, np.uint8)])
    app.processEvents()
    assert ambient.thing is None and read == [] and story.state != "open" and research.scholar.standing is None


def test_the_box_about_the_parked_pointer_goes_while_she_follows_a_video_by_herself(app, helper, playing, monkeypatch):
    """The pointer was left on a button and a video plays. The box that says what the pointer is on tells nobody anything
    now, and lies in the picture: it fades away once nobody has been at the pointer for a while, and is back the moment
    the pointer moves."""
    ambient, card = playing.ambient, helper.visor.card
    helper.show_visor(True)
    helper._on_focus(seen((110, 110)))                                         # rested on, not pinned: nobody asked for this box
    assert until(app, card.isVisible, 2.0)
    ambient.tick()
    assert card.isVisible()                                                    # the pointer has only just come to rest
    ambient._rested = (5000, 5000, time.monotonic() - 10)
    ambient.tick()
    assert not card.isVisible()                                                # nobody there for a while: gone
    helper.reticle.moved.emit(300, 200)
    assert card.isVisible() and not helper.visor.resting                       # the hand is back: so is the box, before her next look
    # Where things move on her screen it goes out softly and not at one blow, and a hand that comes back in the middle of that has it whole again.
    helper.visor.set_motion(True)
    ambient._rested = (5000, 5000, time.monotonic() - 10)
    ambient.tick()
    assert card.isVisible() and until(app, lambda: 0.0 < card.windowOpacity() < 1.0, 1.0)
    helper.reticle.moved.emit(310, 200)
    assert card.isVisible() and card.windowOpacity() == 1.0
    ambient._rested = (5000, 5000, time.monotonic() - 10)
    ambient.tick()
    assert until(app, lambda: not card.isVisible(), 2.0)
    ambient.end()                                                              # the video is over: the box is there again for what the pointer is on
    assert card.isVisible() and card.windowOpacity() == 1.0


def test_the_box_stays_for_somebody_who_holds_the_mouse_still_to_read_it(app, helper, playing):
    """A video plays, and beside it the person has pinned a button and holds the mouse still to read what the box says about
    it. That box was put there on purpose: it neither goes nor fades, however long the pointer rests."""
    ambient, card = playing.ambient, helper.visor.card
    helper.show_visor(True)
    helper._on_focus(seen((110, 110), pinned=True))
    assert until(app, card.isVisible, 2.0)
    ambient._rested = (5000, 5000, time.monotonic() - 10)
    ambient.tick()
    assert card.isVisible()
    helper.reticle.moved.emit(300, 200)
    helper.visor.set_motion(True)                                              # nor does it start to go out where things move softly
    ambient._rested = (5000, 5000, time.monotonic() - 10)
    ambient.tick()
    assert helper.visor.resting and not until(app, lambda: card.windowOpacity() < 1.0 or not card.isVisible(), 0.6)


def test_a_cut_in_the_film_leaves_her_window_about_a_thing_to_be_read(app, helper, playing, parked, monkeypatch):
    """She has taken up the grey car when the film cuts to another scene: the follower lets go of all it had, the car too.
    Nobody took it from her. Its window stands on as for a car the camera walked past, and goes when its time is over."""
    research, ambient, tracker = playing, playing.ambient, playing.follower.tracker
    ambient.tick()
    story, _ = window_about(helper, research)
    assert ambient.thing == 25 and story.state == "open"
    tracker.clear()                                                            # as the follower does on another scene
    ambient.tick()
    app.processEvents()
    assert ambient.thing == 25 and ambient._thing_left and story.state == "open"
    ambient._thing_left -= ambient_module.THING_LEFT_S + 0.1
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and research.by_herself is None and story.state != "open"


def test_a_sign_waits_its_turn_while_her_window_about_a_thing_stands(app, helper, playing, parked, monkeypatch):
    """A street with shop signs. She has taken up the grey car, the walk is past it, and its window stands to be read when a
    sign comes into the picture. She does not take the sign: its card would push the car's window out before it was read.
    When the window has gone the sign has its turn. A sign the person puts the pointer on is another matter: that is wanted now."""
    research, ambient, follower = playing, playing.ambient, playing.follower
    ambient.tick()
    story, _ = window_about(helper, research)
    follower.tracker.tracks = []
    ambient.tick()
    assert ambient.thing == 25 and ambient._thing_left and story.state == "open"
    ambient._thing_since -= 4.0                                                # well past the first seconds
    one = follower.finds.add(street(), SIGN, "KAVARNA ZVEZDA", (300, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(one.key, signs.read("KAVARNA ZVEZDA"))
    time.sleep(0.3)
    ambient.tick()
    app.processEvents()
    assert ambient.on is None and ambient.thing == 25 and story.state == "open"        # the sign waits
    ambient._thing_left -= ambient_module.THING_LEFT_S + 0.1
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and story.state != "open"                     # the window was read
    ambient.tick()
    assert ambient.on == one.key and ambient.thing is None                     # now the sign, and no car beside it
    # Once more, and this time the person puts the pointer on a sign while her window about a car stands.
    ambient._let_go()
    follower.finds.all.clear()
    follower.tracker.tracks, ambient._thing_next = [a_car(27, "blue")], 0.0
    ambient.tick()
    assert ambient.thing == 27 and ambient.on is None
    other = follower.finds.add(street(), SIGN, "HOTEL UNION", (300, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(other.key, signs.read("HOTEL UNION"))
    x, y, w, h = follower.sign_box(other.key)
    monkeypatch.setattr(ambient, "_pointer", lambda: (int(x + w / 2), int(y + h / 2)))
    ambient.tick()
    app.processEvents()
    assert ambient.on == other.key and ambient.thing is None                   # wanted now: her window about the car makes way


def test_a_hand_that_came_back_in_her_first_two_seconds_and_rests_is_noticed(app, helper, playing, parked, monkeypatch):
    """She takes up the grey car. A second later the person moves the mouse somewhere and leaves it there. They are back:
    once her first two seconds are over the car is let go of and its window goes, though the pointer has not moved since."""
    research, ambient, at = playing, playing.ambient, [time.monotonic()]
    monkeypatch.setattr(ambient_module.time, "monotonic", lambda: at[0])
    ambient._rested = (5000, 5000, at[0] - 10)
    ambient.tick()
    story, _ = window_about(helper, research)
    assert ambient.thing == 25
    at[0] += 1.0
    monkeypatch.setattr(ambient, "_pointer", lambda: (300, 200))               # the hand, once
    ambient.tick()
    assert ambient.thing == 25                                                 # within her first two seconds: not yet
    at[0] += 1.5                                                               # the pointer has rested for a second and a half since
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and research.by_herself is None and story.state != "open"


def test_with_nothing_to_look_closer_with_the_window_promises_nothing(app, helper, playing, parked, monkeypatch):
    """The model she tells cars apart with is not on this computer. The window about the grey car comes all the same, with its
    name and its picture, but the line under it does not say that she is looking into it: nothing more will come. When the
    car is out of the picture the window has been read, and goes after its six seconds without waiting for an answer."""
    research, ambient = playing, playing.ambient
    monkeypatch.setattr(research_module.sight, "ready", lambda: False)
    ambient.tick()
    story, windows = window_about(helper, research)
    assert (windows["seen"].title, windows["seen"].payload["caption"]) == ("Grey car", "As seen in the video")
    assert ambient._thing_known and research.scholar.standing.state == "ready"
    research.follower.tracker.tracks = []
    ambient.tick()
    assert ambient.thing == 25 and story.state == "open"
    ambient._thing_known -= ambient_module.THING_READ_S + 0.1
    ambient.tick()
    app.processEvents()
    assert ambient.thing is None and story.state != "open"


def test_what_the_pointer_rests_on_in_a_video_has_its_window_at_once_too(app, helper, playing, parked, monkeypatch):
    """The hand rests on the grey car: the same window as for what she takes up by herself, filled in where it stands. A
    person is followed and nothing opens about them."""
    research = playing
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    research.eyes = StillEyes(Guess("sedan", "car", 0.14))
    research.scholar.lookup.about = lambda name, sort="", **more: Found(name, sort, line="A sedan is a car with a boot of its own.")
    walker = a_car(26, "")
    walker.names.clear()
    walker.names["person"] = 3
    research.follower.tracker.tracks.append(walker)
    research.follower.tracker.locked = 26
    research.follower.rested.emit(walker)
    assert research.scholar.standing is None and research.pointed is None
    research.follower.tracker.locked = 25
    research.follower.rested.emit(parked)
    story, windows = window_about(helper, research)
    assert research.by_herself is None and research.pointed == 25
    assert story.state == "open" and windows["seen"].title == "Grey car" and windows["seen"].payload["caption"] == "Looking into it…"
    frame = story.frames["seen"]
    threading.Thread(target=research._study_one, args=(parked, [PAINT]), daemon=True).start()
    assert until(app, lambda: "ready" == research.scholar.standing.state)
    after, windows = window_about(helper, research)
    assert after is story and after.frames["seen"] is frame and windows["seen"].title == "Grey sedan" and windows["seen"].payload["caption"] != "Looking into it…"


def test_a_car_gone_before_she_saw_enough_of_it_is_still_looked_into(app, helper, playing, parked, monkeypatch):
    research, studied = playing, []
    monkeypatch.setattr(research_module.sight, "ready", lambda: True)
    monkeypatch.setattr(research, "_study_one", lambda track, pictures: studied.append((track.number, len(pictures))))
    research.follower.tracker.locked = 25
    research.follower.rested.emit(parked)
    research.follower.tracker.tracks, research.follower.tracker.locked = [], None          # the camera walked past it
    assert until(app, lambda: studied == [(25, 1)], 5.0)


def test_a_sign_nothing_is_known_about_gets_no_window(app, helper, playing, monkeypatch):
    """What it says can be read in the picture. A card that says "nothing by this name" only covers the street."""
    from aurelia.hud import ambient as module
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    monkeypatch.setattr(module.premises, "find", lambda *a, **k: None)
    ambient.begin("Walking in Ljubljana - Video")
    one = finds.add(street(), SIGN, "KAVARNA ZVEZDA", (200, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(one.key, signs.read("KAVARNA ZVEZDA"))
    time.sleep(0.3)
    ambient.tick()
    ambient.tick()
    assert until(app, lambda: not ambient.on)
    assert SIGN_STORY not in open_stories(helper) and not one.held


def test_a_country_in_the_title_puts_the_video_on_the_map(app, helper, playing):
    """"Shengli night market, Taiwan" names no town she knows. The country is on the map all the same, and gives way to the
    town once a sign tells it. Nothing is looked for near its largest city."""
    research, ambient = playing, playing.ambient
    ambient.title = ""
    ambient.begin("Shengli night market, Taiwan - Video")
    app.processEvents()
    assert ambient.where.name == "Taiwan" and ambient.where.country == ambient.land == "TW" and ambient.where.wide and not ambient.placed
    windows = {w.id: w for w in helper.manager.stories[ambient_module.PLACE_STORY].scene.windows}
    assert "Taiwan, Taiwan" not in str(windows["map"].payload)
    assert "250" in str(windows["map"].payload) and "Which town, I do not know" in str(windows["map"].payload)     # the country, and not the streets of its largest city
    assert "place" not in windows                                               # that the title says so needs no window
    ambient._placed.emit(ambient_module.Where("Tainan", 22.99, 120.2, "TW", "a sign says so"))
    app.processEvents()
    assert ambient.where.name == "Tainan" and ambient.placed
    ambient.title = ""
    ambient.begin("A walk in the park - Video")
    assert ambient.where is None and not ambient.land


def test_an_answer_that_comes_after_she_was_closed_opens_no_windows(app, helper, playing):
    ambient, manager = playing.ambient, helper.manager
    ambient.begin("IMG_2041.mp4 - Player")
    manager.shutdown()
    ambient._place_known(Where("Ljubljana", 46.0503, 14.5068, "SI", "Kavarna Zvezda is there, and nowhere else by that name", exact=True))
    until(app, lambda: False, 0.3)
    assert not manager.stories


def test_the_end_of_a_hauliers_name_is_no_village_the_video_was_filmed_in(helper):  # noqa: F811
    """OGER, read off a truck on a German motorway, put the whole video in Oger, France."""
    from types import SimpleNamespace

    from aurelia.mind.premises import Premises
    tells = helper.research.ambient._tells_where
    sign = lambda text: SimpleNamespace(text=text)          # noqa: E731
    assert not tells(Premises("Oger", "administrative", lat=48.9, lon=4.0, country="FR"), sign("OGER"))
    assert not tells(Premises("Oger", "restaurant", lat=48.9, lon=4.0, country="FR"), sign("OGER"))
    assert not tells(Premises("Blancs-Coteaux", "village", lat=48.9, lon=4.0, country="FR"), sign("BLANCS-COTEAUX"))
    assert tells(Premises("Kavarna Zvezda", "cafe", lat=46.05, lon=14.5, country="SI"), sign("KAVARNA ZVEZDA"))
    assert not tells(Premises("Kavarna Zvezda", "cafe", lat=46.05, lon=14.5, country="SI", others=2), sign("KAVARNA ZVEZDA"))


def test_half_of_a_name_is_no_second_witness_for_where_a_video_is(app, helper, playing, monkeypatch):
    from types import SimpleNamespace
    from aurelia.mind import spot
    ambient, asked = playing.ambient, []
    monkeypatch.setattr(spot, "candidates", lambda names, land, web: asked.append(names) or {})
    monkeypatch.setattr(spot, "meet", lambda found: None)
    playing.scholar.online, ambient.land = True, "PH"
    sign = lambda text: SimpleNamespace(text=text, kind=signs.BUILDING)      # noqa: E731
    ambient.read = {"a": sign("COAST GUARD"), "b": sign("GUARD")}
    ambient._work_out_where()
    assert not ambient._placing and not asked
    ambient.read = {"a": sign("COAST"), "b": sign("GUARD")}
    ambient._work_out_where()
    assert not ambient._placing and not asked
    ambient.read = {"a": sign("COAST GUARD"), "b": sign("MARIKINA HALL")}
    ambient._work_out_where()
    assert until(app, lambda: asked == [["Coast Guard", "Marikina Hall"]], 5)


def test_a_sign_nobody_knows_is_not_locked_again_and_again_while_the_pointer_rests_on_it(app, helper, playing, monkeypatch):
    research, ambient, finds = playing, playing.ambient, playing.follower.finds
    ambient.begin("Walking in Ljubljana - Video")
    one = finds.add(street(), SIGN, "ZVRK LINES", (200, 100, 120, 40), time.monotonic(), score=0.97)
    ambient.saw(one.key, signs.read("ZVRK LINES"))
    ambient.behind[one.key] = None                                              # the map was asked, and knows nothing
    box, noted = research.follower.sign_box(one.key), []
    monkeypatch.setattr(ambient, "_pointer", lambda: (round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)))
    monkeypatch.setattr(research.record, "add", lambda kind, **what: noted.append(kind))
    time.sleep(0.3)
    for _ in range(6):
        ambient.tick()
    assert noted.count("sign locked") == 1
