"""Following things in a video: over a made-up one, with a made-up finder."""

import re
import threading
import time
from types import SimpleNamespace
from collections import Counter

import cv2
import numpy as np
import pytest

from aurelia.hud.follow import Follower
from aurelia.mind.eyes import Guess, Sight, fitting, holds
from aurelia.mind.nets import Seen
from aurelia.mind.tracks import Track, Tracker
from aurelia.sense.snap import Target
from aurelia.spatial import themes
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

BACK = cv2.GaussianBlur(np.random.default_rng(3).integers(40, 160, (360, 640, 3), np.uint8), (0, 0), 3)


def reader(writing):
    """Stands in for the networks: reads this, whichever part of the picture is looked at."""
    nets = SimpleNamespace(writing=writing)
    nets.street = lambda picture, turn, both=True, **more: nets.writing(picture, 0.6, **more)
    return nets


class Film:
    """A white car goes to the right and a red one to the left. Pictures are red-green-blue, as a screen gives them."""
    sure = 0.9

    def __init__(self):
        self.began = time.monotonic()

    def places(self):
        gone = (time.monotonic() - self.began) * 40
        return [("Car", (60 + gone, 120, 90, 50), (240, 240, 240)), ("Car", (480 - gone, 230, 90, 50), (200, 20, 20)), ("Person", (300, 60, 24, 60), (20, 40, 200))]

    def grab(self, box):
        picture = BACK.copy()
        for _, (x, y, w, h), colour in self.places():
            cv2.rectangle(picture, (int(x), int(y)), (int(x + w), int(y + h)), colour, -1)
            cv2.rectangle(picture, (int(x) + 12, int(y) + 8), (int(x) + 40, int(y) + 22), (30, 30, 30), -1)
        return picture, (box[0], box[1])

    def find(self, picture):
        time.sleep(0.02)
        return [Seen(name, self.sure, box) for name, box, _ in self.places()]


@pytest.fixture
def film(app):
    made, studied = Film(), []
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: studied.append((track, pictures)), profile="lite", screen=lambda: made)
    follower.studied = studied
    follower.start((0, 0, 640, 360))
    yield follower
    follower.close()


def test_each_thing_gets_its_number_and_its_name(app, film):
    assert until(app, lambda: film.sheet and len(film.sheet.things) == 2 and len(film.tracker.shown) == 3)
    assert {text for _, text, _ in film.sheet.things} == {"white car", "red car"}       # who walks there is followed and counted, and gets no box
    assert until(app, lambda: film.summary() == "2 cars and 1 person")
    film.stop()
    assert film.sheet is None and not film.on


def test_it_stays_on_the_white_car_and_studies_its_best_views(app, film):
    assert until(app, lambda: film.lock("that white car") is not None)
    number = film.locked.number
    assert until(app, lambda: film.studied)
    track, pictures = film.studied[0]
    assert track.number == number and track.colour == "white" and pictures and pictures[0].shape[0] >= 50
    began = film.locked.middle[0]
    time.sleep(0.6)
    assert film.locked.number == number and film.locked.middle[0] > began + 10
    assert film.lock("the red one").colour == "red"
    assert until(app, lambda: len(film.studied) == 2) and film.studied[1][1][0][..., 2].max() > 180       # blue-green-red, as her eyes want it


def test_what_is_not_there_yet_is_taken_when_it_comes(app):
    made = Film()
    places, came = made.places, []
    made.places = lambda: places() if came else places()[1:]
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda *_: None, profile="lite", screen=lambda: made)
    follower.start((0, 0, 640, 360))
    assert until(app, lambda: follower.looks > 2) and follower.lock("the white car") is None
    came.append(1)
    assert until(app, lambda: follower.locked is not None and follower.locked.colour == "white")
    follower.close()


def test_it_ends_when_something_else_is_there(app):
    made, there = Film(), [True]
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda *_: None, profile="lite", screen=lambda: made, valid=lambda: there[0])
    follower.start((0, 0, 640, 360))
    assert until(app, lambda: follower.frames > 1)
    there.clear(), there.append(False)
    assert until(app, lambda: not follower.on)
    follower.close()


def test_a_part_is_not_the_thing():
    seen = Sight((Guess("car mirror", "thing", 0.13), Guess("barcode", "screen", 0.12), Guess("Jaguar F-Type", "car", 0.11), Guess("bicycle", "vehicle", 0.1), Guess("SUV", "vehicle", 0.1)))
    assert [g.name for g in fitting(seen, "Car").guesses] == ["Jaguar F-Type", "SUV"]
    assert [g.name for g in fitting(seen, "Bicycle").guesses] == ["bicycle"]
    assert fitting(seen, "Cup").guesses[0].name == "car mirror"
    street = Sight((Guess("tram", "vehicle", 0.13), Guess("cable car", "vehicle", 0.12), Guess("pickup truck", "vehicle", 0.09), Guess("city bus", "vehicle", 0.08)))
    for taken_for in ("Truck", "Bus", "Train"):         # a finder of things takes a tram for any of the three
        assert fitting(street, taken_for).guesses[0].name == "tram"
    assert [g.name for g in fitting(street, "Car").guesses] == ["pickup truck"]     # and a cable car is no car


def track(name="Car", colour="white", number=4):
    return Track(number, (10, 10, 90, 50), 0.0, 0.9, 8, names=Counter({name: 1.0}), colours=Counter([colour]))


PAINT = np.random.default_rng(2).integers(0, 255, (120, 200, 3), np.uint8)       # a picture with something on it: of a smear nothing is said


class StillEyes:
    def __init__(self, *guesses):
        self.guesses = guesses

    def numbers(self, picture):
        return np.ones(4, np.float32) / 2

    def judge(self, numbers, most=5, began=None):
        return Sight(tuple(self.guesses), numbers)


def test_the_locked_one_is_named_and_can_be_looked_for(app, helper, monkeypatch):
    work, opened = helper.research, []
    work.scholar.online = False
    work.eyes = StillEyes(Guess("car mirror", "thing", 0.12), Guess("sedan", "car", 0.111), Guess("Toyota Camry", "car", 0.109))
    monkeypatch.setattr("aurelia.mind.eyes.ready", lambda: True)
    monkeypatch.setattr(helper.guide, "_open", opened.extend)
    work._study_one(track(), [PAINT])
    look = work.scholar.standing
    assert look.name == "sedan" and look.rows["Colour"] == "white" and look.rows["Could be a"] == "Toyota Camry"
    helper.hear("find one for sale", typed=True)
    assert opened and "white+sedan+for+sale" in opened[0]
    assert any("white sedan for sale" in line for line in helper.said)


def test_nobody_is_told_who_they_are(app, helper, monkeypatch):
    monkeypatch.setattr("aurelia.mind.eyes.ready", lambda: True)
    monkeypatch.setattr(helper.research.eyes, "numbers", lambda picture: pytest.fail("a person was studied"))
    helper.research._study_one(track("Person"), [np.zeros((90, 40, 3), np.uint8)])
    assert helper.research.scholar.standing is None


def test_what_was_spoken_of_is_locked_on_to_by_herself(app, helper, monkeypatch):
    work, locked = helper.research, []
    helper.braid.add("Mail from Dana", "The buyer drives a white Honda car and arrives at noon.", kind="seen", app="Mail")
    monkeypatch.setattr(type(work.follower), "on", property(lambda self: True))
    monkeypatch.setattr(work.follower, "lock", lambda words, pointer=None: locked.append(words) or track())
    work._video = Target("image", (0, 0, 640, 360), window="Road film - Player")
    work._came_by(track(colour="red"))
    work._came_by(track("Person"))
    assert not locked
    work._came_by(track())
    assert locked == ["4"] and any(re.search("Mail from Dana speaks of one", line) for line in helper._missed)       # noted in one line: she was not asked
    assert not any(re.search("Mail from Dana", line) for line in helper.said)
    work._came_by(track(number=5))
    assert locked == ["4"]                      # once is enough


def test_what_she_opened_herself_is_no_coincidence(app, helper, monkeypatch):
    work, locked = helper.research, []
    monkeypatch.setattr(type(work.follower), "on", property(lambda self: True))
    monkeypatch.setattr(work.follower, "lock", lambda words, pointer=None: locked.append(words) or track())
    work._video = Target("image", (0, 0, 640, 360), window="Road film - Player")
    helper.braid.add("white sedan for sale - Search", "Used white sedan for sale near you", kind="seen", app="Edge")
    helper.braid.add("What I did", "Looked for a white car", kind="did")
    work._searched.append("white sedan")
    work._came_by(track())
    assert not locked
    helper.braid.add("Mail from Dana", "The buyer drives a white Honda car.", kind="seen", app="Mail")
    work.follow_one("the white car")
    work._came_by(track())
    assert locked == ["the white car"]          # the person locked on to it: there is nothing to point out


def test_words_about_a_video_without_one(app, helper):
    from aurelia.mind.commands import understand
    assert helper.research.obey(understand("stop following")) is False
    assert helper.research.obey(understand("follow up on the mail to Priya")) is False


def test_the_pointer_alone_locks_on_and_each_gets_a_closer_name(app):
    made, at = Film(), [0.0, 0.0, 0.0]

    def pointer():
        return made.places()[1][1][0] + 40, 250, at[2]
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda *_: None, profile="full", screen=lambda: made, pointer=pointer, name=lambda picture, kind, but: ("Honda Civic", 88))
    follower.start((0, 0, 640, 360))
    assert until(app, lambda: follower.locked is not None and follower.locked.colour == "red")
    assert until(app, lambda: {text for _, text, _ in follower.sheet.things} == {"white Honda Civic", "red Honda Civic"})
    follower.unlock()
    time.sleep(0.4)
    assert follower.locked is None              # let go of on purpose
    follower.close()


class Throws(Film):
    """A white ball crosses the picture every second and a half. The finder only knows it large, in the close look."""

    def ball(self, at=None):
        gone = ((time.monotonic() if at is None else at) - self.began) % 1.5
        return 30 + 420 * gone, 260 - 420 * gone + 300 * gone * gone

    def grab(self, box):
        picture = BACK.copy()
        x, y = self.ball()
        cv2.circle(picture, (int(x), int(y)), 8, (245, 245, 245), -1, cv2.LINE_AA)
        return picture, (box[0], box[1])

    def find(self, picture):
        time.sleep(0.02)
        if picture.shape[:2] != (640, 640):
            return []
        white = (picture.min(axis=2) > 225).astype(np.uint8)
        number, _, boxes, _ = cv2.connectedComponentsWithStats(white)
        return [Seen("Sports ball", 0.6, tuple(map(float, box[:4]))) for box in boxes[1:number] if box[4] > 200]


def test_a_ball_that_is_asked_for_is_locked_in_flight(app):
    made, studied = Throws(), []
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: studied.append(track), profile="balanced", screen=lambda: made)
    try:
        follower.start((0, 0, 640, 360))
        assert follower.lock("the ball") is None                                # it is watched for
        assert until(app, lambda: follower.sheet.ball is not None, 12)
        ball = follower.sheet.ball
        x, y = made.ball(ball["at"])
        assert abs(ball["rect"].center().x() - x) < 60 and abs(ball["rect"].center().y() - y) < 60
        assert follower.locked is follower.ball and ball["name"] == "ball"
        number = ball["number"]
        assert until(app, lambda: bool(studied), 12)
        assert follower.lock("that frisbee") in (None, follower.ball) and follower.ball.number == number
        follower.sheet.grab()                                                   # it can be drawn
    finally:
        follower.close()


def test_a_window_that_lies_over_the_video_is_not_part_of_it(app):
    from types import SimpleNamespace as Some
    from aurelia.hud.follow import Follower
    follower = Follower.__new__(Follower)
    follower._pid, follower.area, follower._scale = 5, (100, 100, 640, 360), 0.5
    follower._beneath = Some(windows=lambda: [1, 2], pid=lambda handle: {1: 9, 2: 5}[handle], seen=lambda handle: {1: (400, 100, 500, 500), 2: (0, 0, 1920, 1080)}[handle])
    on_the_road, in_the_shop = Some(box=(50, 50, 40, 20)), Some(box=(200, 50, 40, 20))
    assert follower._in_front([on_the_road, in_the_shop]) == [on_the_road]
    follower._beneath = None
    assert len(follower._in_front([on_the_road, in_the_shop])) == 2


def test_the_count_goes_on_after_something_lay_over_the_video(app, film):
    assert until(app, lambda: film.summary() == "2 cars and 1 person")
    film.stop()
    assert film.summary() == "2 cars and 1 person"         # asked for when the video is covered
    film.start((40, 40, 300, 200))                          # a small film on the page that came over it
    film.stop()
    film.start((0, 0, 640, 360))
    assert film.counted["Car"] >= 2


def test_a_guess_is_not_said_to_be_the_car(app, helper, monkeypatch):
    """White, and a sedan: that is sure. Which one it is, is not."""
    from aurelia.hud import research
    monkeypatch.setattr(research.sight, "ready", lambda: True)
    helper.research.eyes = StillEyes(Guess("Jaguar F-Type", "car", 0.112), Guess("sedan", "car", 0.108), Guess("coupe", "car", 0.100))
    opened = []
    helper.guide._open = lambda pages: opened.extend(pages)
    helper.research._study_one(track(), [PAINT])
    look = helper.research.scholar.standing
    assert look.name == "sedan" and look.rows["Could be a"] == "Jaguar F-Type"
    helper.hear("find one for sale", typed=True)
    assert "white+sedan+for+sale" in opened[0]


def test_the_shops_are_asked_for_what_is_certain(app, helper, monkeypatch):
    """A white car that may be a taxi: a white car is looked for, not a taxi."""
    from aurelia.hud import research
    monkeypatch.setattr(research.sight, "ready", lambda: True)
    helper.research.eyes = StillEyes(Guess("taxi", "vehicle", 0.108), Guess("van", "vehicle", 0.100))       # far enough ahead to be taken for one, and not far enough to be sure
    opened = []
    helper.guide._open = lambda pages: opened.extend(pages)
    helper.research._study_one(track(), [PAINT])
    assert helper.research.scholar.standing.name == "car"
    helper.hear("find one for sale", typed=True)
    assert "white+car+for+sale" in opened[0]


def test_a_closer_name_is_taken_only_when_it_clearly_leads(app, helper, monkeypatch):
    """A grey car in a row of parked ones, cut small out of a walk: taxi 0.106, police car 0.104, SUV 0.103. That says it is a
    car and nothing more. It stays a car, nothing is looked up for that word, and the tag over it says no taxi either. With the
    taxi clearly ahead of the rest it is one."""
    from aurelia.hud import research
    from aurelia.mind.lookup import Found
    monkeypatch.setattr(research.sight, "ready", lambda: True)
    work, asked, piece = helper.research, [], PAINT
    work.scholar.online = True
    work.scholar.lookup.about = lambda name, sort="", **more: (asked.append(name), Found(name, sort))[1]
    work.eyes = StillEyes(Guess("taxi", "vehicle", 0.106), Guess("police car", "vehicle", 0.104), Guess("SUV", "car", 0.103))
    work._study_one(track(colour="grey"), [piece])
    look = work.scholar.standing
    assert (look.name, look.sort, look.rows["Colour"]) == ("car", "vehicle", "grey") and asked == []        # what a car is everybody knows
    assert work._name_moving(piece, "Car") == ("", 0)
    work.eyes = StillEyes(Guess("taxi", "vehicle", 0.126), Guess("police car", "vehicle", 0.104), Guess("SUV", "car", 0.103))
    work._study_one(track(colour="grey"), [piece])
    assert work.scholar.standing.name == "taxi" and asked == []
    assert work._name_moving(piece, "Car")[0] == "taxi"
    # What kind of body a car has and which car it is are two questions: a sedan is one though a Camry, which is a sedan, comes right behind it.
    work.eyes = StillEyes(Guess("sedan", "car", 0.111), Guess("Toyota Camry", "car", 0.109), Guess("hatchback", "car", 0.100))
    assert work._name_moving(piece, "Car")[0] == "sedan"
    work.eyes = StillEyes(Guess("sedan", "car", 0.111), Guess("hatchback", "car", 0.109))
    assert work._name_moving(piece, "Car") == ("", 0)                          # a sedan or a hatchback: a car


def test_signs_the_video_goes_by_are_read_and_listed(app, helper):
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    research = helper.research
    research.abilities = SimpleNamespace(has=lambda key: True)
    research.nets = reader(lambda picture, least, **more: [Written("EXIT 12", 0.95, (100, 40), (90, 24), 0.0), Written("STOP", 0.97, (300, 60), (40, 20), 0.0), Written("AB12 CDE", 0.95, (300, 200), (60, 18), 0.0), Written("STOP", 0.9, (30, 9), (12, 6), 0.0),
                                                                             Written("157 white sedan", 0.9, (300, 90), (60, 14), 0.0), Written("Black Bear Diner", 0.9, (500, 90), (90, 14), 0.0), Written("Search", 0.9, (300, 355), (60, 14), 0.0), Written("Video - Google Chrome", 0.9, (300, 200), (90, 14), 0.0)])
    research.follower.area = (0, 0, 640, 360)
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    research._gone_since = 1.0                              # what was read there was a page that came over it
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    research._gone_since = 0.0
    assert not research._passed
    for _ in range(2):
        research._read_signs(np.zeros((360, 640, 3), np.uint8))
    app.processEvents()
    assert [s.text for s in research._passed.values()] == ["EXIT 12", "STOP", "Black Bear Diner"]       # each once, and no plate of who passes
    kept = research.sightings.album.known("sign")
    assert [one.text for one in kept] == ["EXIT 12", "STOP", "Black Bear Diner"] and all(one.best is not None for one in kept)      # and a snapshot of each
    page = [Written(f"Pre owned cars number {n} at low prices near you", 0.95, (300, 20 + 30 * n), (400, 16), 0.0) for n in range(5)]
    research.nets.writing = lambda picture, least, **more: [Written("Vehicles for sale", 0.95, (300, 200), (90, 16), 0.0), *page]
    for _ in range(3):
        research._read_signs(np.zeros((360, 640, 3), np.uint8))
    assert len(research._passed) == 3                       # a page full of sentences came over it: that is no street
    helper.heard = (("where was this taken", time.monotonic()),)      # her own bar, caught in the picture as it was typed
    research.nets.writing = lambda picture, least, **more: [Written("where", 0.95, (300, 300), (60, 16), 0.0), Written("taken", 0.95, (420, 300), (60, 16), 0.0), Written("Harbour Cafe", 0.95, (200, 250), (90, 16), 0.0)]
    for _ in range(2):
        research._read_signs(np.zeros((360, 640, 3), np.uint8))
    app.processEvents()
    assert [s.text for s in research._passed.values()][3:] == ["Harbour Cafe"]
    # A card of hers opens over the video: the picture is read before its place is known, and what it says is still no sign.
    research.nets.writing = lambda picture, least, **more: [Written("How much it tells", 0.95, (420, 200), (120, 16), 0.0)]
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    helper._boxes = [*helper._boxes, (380, 170, 200, 90)]
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    app.processEvents()
    assert [s.text for s in research._passed.values()][3:] == ["Harbour Cafe"]
    helper._boxes = [box for box in helper._boxes if box != (380, 170, 200, 90)]
    research.follower.area = None


def test_an_advert_that_moves_does_not_make_a_page_a_video(app, helper):
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    from aurelia.sense.snap import Target
    research = helper.research
    began = []
    research.follower.start = lambda area, pid=0: (began.append(area), setattr(research.follower, "area", area))
    page = [Written(f"Mistletoe claims world record for its genome {n}", 0.95, (300, 20 + 30 * n), (400, 16), 0.0) for n in range(6)]
    research.abilities = SimpleNamespace(has=lambda key: True)
    research.nets = reader(lambda picture, least, **more: page)
    news, street = Target("image", (0, 0, 640, 360), window="News - Browser"), Target("image", (0, 0, 640, 360), window="Street - Browser")
    research._follow(news.rect, news)
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    assert not research._no_video[0]                        # once may be a timetable that fills the picture
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    assert not research._still_there() and not research._passed
    research._follow(news.rect, news)
    assert len(began) == 1                                  # it is a page to read, and stays one
    research._follow(street.rect, street)
    research.nets.writing = lambda picture, least, **more: []
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    research.nets.writing = lambda picture, least, **more: page     # a shop's page comes over the street
    research._read_signs(np.zeros((360, 640, 3), np.uint8))
    research._follow(street.rect, street)
    assert len(began) == 3                                  # and the street is still a video when one comes back to it
    research.follower.area = None


def test_a_flight_is_followed_in_a_window_until_it_is_closed(app, helper, monkeypatch):
    from aurelia.hud import radar
    from aurelia.mind.lookup import Found
    monkeypatch.setattr(radar, "EACH_S", 0.05)
    asked = []

    def flight(call):
        asked.append(call)
        return Found(call, "aircraft", f"Flight {call}", facts={"Flight": call, "Now": f"{30000 + 100 * len(asked):,} feet, 800 km/h", "From": "London (LHR)", "To": "Rome (FCO)"},
                     spots=[{"lat": 45 + len(asked) / 10, "lon": 5, "label": call}, {"lat": 51.47, "lon": -0.45, "label": "LHR"}, {"lat": 41.8, "lon": 12.25, "label": "FCO"}],
                     links=[("Follow it", "https://globe.adsb.lol/?icao=400f01")], sources=["adsb.lol"])
    helper.research.scholar.online = True
    helper.research.scholar.lookup.flight = flight
    helper.hear("track flight BA117", typed=True)
    assert until(app, lambda: len(asked) >= 3 and any("from London to Rome" in said for said in helper.said)) and set(asked) == {"BA117"}
    app.processEvents()
    assert helper.manager.stories["aurelia-radar"].state == "open"
    assert sum("from London to Rome" in said for said in helper.said) == 1          # said once, shown again and again
    helper.research.radar.close()
    time.sleep(0.2)
    many = len(asked)
    time.sleep(0.2)
    assert len(asked) == many


def test_a_plane_of_a_person_is_not_followed(app, helper):
    from aurelia.mind.lookup import PRIVATE, Found
    helper.research.scholar.online = True
    helper.research.scholar.lookup.aircraft = lambda number: Found(number, "aircraft", f"Cessna 172 {number}", facts={"Number": number, "Owner": PRIVATE, "Now": "not followed: it belongs to a person"})
    helper.hear("where is N12345?", typed=True)
    assert until(app, lambda: any("I do not follow where it goes" in said for said in helper.said))


def test_unlock_lets_go_of_the_one_in_the_video(app, helper):
    from types import SimpleNamespace
    gone = []
    helper.research.follower = SimpleNamespace(on=True, locked=track(), unlock=lambda: gone.append(True), close=lambda: None)
    helper.hear("unlock", typed=True)
    assert gone == [True] and any("Let go" in said for said in helper.said)


class Held(Film):
    """Somebody holds a frisbee and does not throw it."""

    def places(self):
        return [("Person", (200, 60, 80, 200), (20, 40, 200)), ("Frisbee", (270, 150, 60, 30), (120, 250, 40))]


def test_a_frisbee_in_the_hand_is_locked_too_and_stays_a_frisbee(app, helper, monkeypatch):
    made, studied = Held(), []
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: studied.append(track.name), profile="balanced", screen=lambda: made)
    try:
        follower.start((0, 0, 640, 360))
        follower.lock("the frisbee")
        assert until(app, lambda: follower.locked is not None and follower.locked.name == "Frisbee", 12)
        assert until(app, lambda: studied == ["Frisbee"], 12)
    finally:
        follower.close()
    from aurelia.hud import research
    monkeypatch.setattr(research.sight, "ready", lambda: True)
    helper.research.eyes = StillEyes(Guess("traffic sign", "thing", 0.108), Guess("stop sign", "thing", 0.102))
    helper.research._study_one(track("Frisbee", "green"), [np.full((80, 160, 3), 200, np.uint8)])
    assert helper.research.scholar.standing.name == "frisbee"


def test_a_game_is_played_along_with_and_not_followed(app, helper):
    helper.research._follow((0, 0, 640, 360), Target("image", (0, 0, 640, 360), window="2048 - Play the Free Online Game - Google Chrome", app="chrome"))
    assert not helper.research.follower.on


def test_a_drawing_that_fails_does_not_end_her(app, caplog):
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QWidget
    from aurelia.spatial.widgets import paint

    class Broken(QWidget):
        tries = 0

        @paint.safely
        def paintEvent(self, event):
            painter = QPainter(self)
            painter.save()
            Broken.tries += 1
            raise AttributeError("'list' object has no attribute 'items'")
    widget = Broken()
    widget.resize(40, 40)
    for _ in range(3):
        widget.grab()
    assert Broken.tries == 3 and sum("could not be drawn" in r.message for r in caplog.records) == 1


@pytest.mark.parametrize("said, name, text", [("track flight RYR12XK", "track_flight", "RYR12XK"), ("where is N78008", "track_flight", "N78008"), ("track the car 2", "follow_one", "car 2"), ("follow bus 12", "follow_one", "bus 12")])
def test_a_flight_is_told_from_a_car(said, name, text):
    from aurelia.mind.commands import understand
    order = understand(said)
    assert (order.name, order.text) == (name, text)


def test_the_reticle_takes_hold_of_what_the_pointer_is_on(app, film, monkeypatch):
    from PySide6.QtCore import QPoint
    from aurelia.hud import follow
    at, told = [QPoint(5, 5)], []
    monkeypatch.setattr(follow.QCursor, "pos", staticmethod(lambda: at[0]))
    film.held.connect(lambda number, rect, words: told.append((number, rect, words)))
    assert until(app, lambda: film.sheet and len(film.sheet.things) == 2)
    assert not told
    def on_white():
        car = next((t for t in film.sheet.things if t[1] == "white car"), None)
        if car:
            at[0] = car[2].center().toPoint()
        return told and told[-1][0] is not None
    assert until(app, on_white)
    number, rect, words = told[-1]
    assert "white car" in words and rect.width() > 60 and film.sheet.held == number
    at[0] = QPoint(5, 5)
    assert until(app, lambda: told[-1][0] is None) and film.sheet.held is None


def test_what_lies_under_another_window_is_not_the_videos(app, film):
    assert until(app, lambda: film.sheet)
    assert film.place_check() is None                           # nothing is known about windows here

    class Beneath:
        places = {9: (1, (100, 100, 200, 100)), 5: (2, (0, 0, 640, 360))}       # a page, and the video behind it
        def windows(self): return list(self.places)
        def pid(self, handle): return self.places[handle][0]
        def seen(self, handle): return self.places[handle][1]
    film._beneath, film._pid = Beneath(), 2
    its_own = film.place_check()
    assert its_own(20, 20) and its_own(400, 150) and not its_own(150, 150)
    del Beneath.places[5]                                       # the video was closed: what is seen there now is the desktop
    assert not film.place_check()(20, 20)


class Glimpses(Film):
    """A horse with its rider. The quick finder calls the two a person; only the thorough one, close by, sees the horse."""

    asked: list = []

    def grab(self, box):
        x = 150 + (time.monotonic() - self.began) * 20
        picture = BACK.copy()
        cv2.rectangle(picture, (int(x), 140), (int(x + 110), 230), (40, 70, 130), -1)
        cv2.rectangle(picture, (int(x) + 14, 160), (int(x) + 50, 190), (230, 230, 230), -1)
        return picture, (box[0], box[1])

    def place(self, picture):
        brown = (np.abs(picture[..., :3].astype(int) - (40, 70, 130)).max(axis=2) < 12).astype(np.uint8)
        brown = brown if brown.sum() > 300 else (np.abs(picture[..., :3].astype(int) - (130, 70, 40)).max(axis=2) < 12).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(brown)
        return (x, y, w, h) if w > 20 else None

    def find(self, picture):
        time.sleep(0.02)
        box = self.place(picture)
        return [Seen("Person", 0.8, box)] if box else []

    def close(self, picture):
        time.sleep(0.03)
        box = self.place(picture)
        self.asked.append(picture.shape[:2])
        return [Seen("Horse", 0.7, box), Seen("Dog", 0.6, box)] if box else []


def test_what_was_asked_for_is_looked_for_closely_and_kept(app):
    made = Glimpses()
    follower = Follower(themes.resolve(None), app, find=made.find, close=made.close, study=lambda track, pictures: None, profile="lite", screen=lambda: made)
    try:
        follower.start((0, 0, 640, 360))
        assert until(app, lambda: follower.summary() == "1 person")             # not known to be a horse
        assert not made.asked                                                   # nobody asked: no slow looks
        assert follower.lock("the horse") is None
        assert until(app, lambda: follower.locked is not None, 6)
        assert follower.locked.name == "Horse"
        assert not until(app, lambda: follower.locked is None or follower.locked.name != "Horse", 1.5)      # and it is not taken for its rider
    finally:
        follower.close()


def test_what_is_looked_for_is_searched_piece_by_piece():
    follower = Follower.__new__(Follower)
    follower._lock, follower.tracker, follower.ball, follower._newest, follower._scale = threading.RLock(), Tracker(), None, (5.0, None, None), 0.5
    follower._wanted = ""
    assert [follower._piece(n, 1920, 1080) for n in range(4)] == [None] * 4
    follower._wanted = "the horse"
    spots = [follower._piece(n, 1920, 1080) for n in range(8)]
    assert spots == [(0, 0, 1920, 1080), None, (0, 0, 960, 1080), None, (960, 0, 960, 1080), None, (480, 0, 960, 1080), None]
    follower._wanted = ""
    follower.tracker.tracks = [Track(4, (400, 200, 60, 40), 4.0, 0.9, 8, names=Counter({"Horse": 1.0}))]
    follower.tracker.locked = 4                             # held, and not seen for a second: right there
    left, top, wide, tall = follower._piece(2, 1920, 1080)
    assert (wide, tall) == (360, 360) and left <= 800 and left + wide >= 920 and top <= 400 and top + tall >= 480


def test_the_one_that_is_locked_is_looked_for_though_it_was_not_studied_yet(app, helper, monkeypatch):
    """The black car was studied. Now the white one is locked: a white car is meant."""
    from aurelia.hud import research
    monkeypatch.setattr(research.sight, "ready", lambda: True)
    helper.research.eyes = StillEyes(Guess("sedan", "car", 0.14))
    opened = []
    helper.guide._open = lambda pages: opened.extend(pages)
    helper.research._study_one(track(colour="black", number=4), [np.full((80, 160, 3), 20, np.uint8)])
    helper.research.follower.tracker.tracks = [track(colour="white", number=9)]
    helper.research.follower.tracker.locked = 9
    helper.hear("find one for sale", typed=True)
    assert "white+car+for+sale" in opened[0] and any("white car for sale" in line for line in helper.said)
    helper.research.follower.tracker.clear()




def test_a_ball_that_was_asked_for_is_taken_again_when_it_comes_back():
    from collections import deque
    from types import SimpleNamespace
    follower = Follower.__new__(Follower)
    follower.flights = SimpleNamespace(_scale=0.5)
    speck = SimpleNamespace(points=deque([(0.0, 300.0, 300.0, 4.0), (0.1, 320.0, 300.0, 4.0)]))
    thrown = SimpleNamespace(points=deque([(0.0, 105.0, 104.0, 4.0), (0.1, 130.0, 100.0, 4.0)]))
    assert not follower._left_from(speck, (180, 190, 40, 40)) and follower._left_from(thrown, (180, 190, 40, 40))
    follower._lock, follower.tracker, follower.ball, follower._wanted, follower.area, follower.sheet, follower._scale = threading.RLock(), Tracker(), None, "", (0, 0, 640, 360), None, 1.0
    follower._ball_at, follower._asked_at, follower._told_of, follower._shots, follower._left_alone, follower._throws = 0.0, None, None, [], None, ""
    assert follower.lock("the ball") is None and follower._throws == "the ball" and follower._looked_for == "the ball"
    held = Track(4, (10, 10, 30, 30), 0.0, names=Counter({"Sports ball": 1.0}))
    follower.tracker.tracks, follower.tracker.locked, follower._wanted = [held], 4, ""
    assert follower._looked_for == ""
    held.lost = True
    assert "ball" in follower._looked_for                   # out of sight: looked for closely at once
    follower.unlock()
    assert not follower._throws and not follower._looked_for
    assert follower.lock("the red car") is None and not follower._throws      # another red car later on is not the one that was meant


def test_her_own_labels_are_no_signs_and_not_written_on_the_car(app, helper):
    """Where her windows cannot be kept out of a picture of the screen, what they say is left out."""
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    research, seen = helper.research, []
    research.abilities = SimpleNamespace(has=lambda key: True)
    research.nets = reader(lambda picture, least, **more: (seen.append(picture.copy()), [])[1])
    research.follower.area, helper._boxes = (100, 50, 640, 360), [(500, 60, 200, 80), (100, 50, 640, 360)]
    research._read_signs(np.full((360, 640, 3), 200, np.uint8))
    assert not seen[0][20:80, 410:590].any() and seen[0][200:].all() and seen[0][:, :390].all()      # the panel is blank, the street is not
    research.nets.writing = lambda picture, least, **more: [Written(t, 0.95, (50, 20 * n), (60, 14), 0.0) for n, t in enumerate(("white", "car", "ANALYZING", "Police"))]
    assert research._written_on([np.zeros((80, 160, 3), np.uint8)]) == {"Written on it": "Police"}
    # The tag at her reticle says what window it is in, and moves with the hand: a piece of it, read near the pointer, is no sign.
    # The same words on a wall across the picture are one.
    found, helper._boxes = [], []
    research.follower.found = lambda kind, text, box, picture, shot, score: (found.append(text), None)[1]
    research.follower.laid_over = lambda box: False
    research.follower.place_check = lambda: None
    research._video, research._gone_since, research._own_lately = SimpleNamespace(window="Hotel Union, Ljubljana - Video", app="chrome"), 0.0, []
    research.scholar.point = (400, 250, 0.0)
    research.nets.writing = lambda picture, least, **more: [Written("tel Union, Ljub", 0.95, (330, 196), (120, 16), 0.0), Written("HOTEL UNION", 0.95, (500, 60), (160, 30), 0.0)]
    research._read_signs(np.full((360, 640, 3), 200, np.uint8))
    assert found == ["HOTEL UNION"], found
    # All of the tag, read where the hand was a moment ago and with its bracket for a word: so much of a window's title is on no shop.
    found.clear()
    research.nets.writing = lambda picture, least, **more: [Written("IMG Hotel Union, Ljubljana - Vid", 0.95, (150, 320), (260, 16), 0.0)]
    research._read_signs(np.full((360, 640, 3), 200, np.uint8))
    assert found == [], found
    # Another program's window lies over the left of the video: what it says there is no sign either.
    from aurelia.hud import research as research_module
    found.clear()
    research._video_root, kept = 11, research_module.window_at
    research_module.window_at = lambda x, y: (22, 5) if x < 400 else (11, 4)
    try:
        research.nets.writing = lambda picture, least, **more: [Written("GRAND CAFE", 0.95, (100, 60), (160, 30), 0.0), Written("HOTEL UNION", 0.95, (500, 60), (160, 30), 0.0)]
        research._read_signs(np.full((360, 640, 3), 200, np.uint8))
        assert found == ["HOTEL UNION"], found
    finally:
        research_module.window_at, research._video_root = kept, 0
    research.follower.area, research._video = None, None


def test_a_ball_that_is_gone_is_not_pinned_to_where_it_was():
    from aurelia.hud.follow import _is_there_yet
    then = np.random.default_rng(1).integers(0, 80, (200, 300, 3), np.uint8)
    now, box = then.copy(), (100, 80, 24, 24)
    then[80:104, 100:124] = np.random.default_rng(2).integers(150, 255, (24, 24, 3), np.uint8)
    assert not _is_there_yet(box, then, now)
    now[86:110, 108:132] = then[80:104, 100:124]            # in a hand that moves a little
    assert _is_there_yet(box, then, now)


def test_the_brackets_go_on_with_the_ball_between_two_pictures():
    from PySide6.QtCore import QPointF, QRectF

    from aurelia.hud.follow import where_now
    ball = {"at": 10.0, "rect": QRectF(90, 90, 20, 20), "drift": (100.0, 0.0), "goes": []}
    assert abs(where_now(ball, 10.1).x() - 111.2) < 0.1
    assert abs(where_now(ball, 14.0).x() - 115.0) < 0.1         # not known to fly, it is not carried far
    ball["goes"] = [(100 + 40 * n, 100 + 4 * n * n) for n in range(1, 6)]
    now = where_now(ball, 10.0 + 0.16 - 0.012)
    assert abs(now.x() - 180) < 0.5 and abs(now.y() - 116) < 0.5
    assert where_now(ball, 99.0).x() < 301 and isinstance(now, QPointF)


def test_her_own_labels_over_a_video_are_no_signs():
    from types import SimpleNamespace
    from aurelia.hud.research import Research
    me = SimpleNamespace(follower=SimpleNamespace(sheet=SimpleNamespace(things=[(27, "27 person", None), (3, "grey gondola", None)]), counted={"Person": 3, "Boat": 1}))
    own = lambda text: Research._own_label(me, text)
    assert own("27 person") and own("29 persor") and own("[viD] grey gondola gondola") and own("22 pers") and own("3 Gondola")
    assert own("E person") and not own("E 45")
    assert own("son 0 person") and own("49 persop.ite boat son") and not own("Boat Hire") and not own("Pier 3 Tickets") and not own("Gate 4 Ferry Terminal North")
    from aurelia.hud.research import _OWN_TAG
    assert _OWN_TAG.search("ogle chrome") and _OWN_TAG.search("To exit full screen, press and hold") and not _OWN_TAG.search("Hotel Riverside")
    assert not own("EXIT 12 Springfield") and not own("Hotel Riverside") and not own("KL 07 AB 1234")


def test_one_that_is_lost_and_found_again_is_not_counted_twice():
    from aurelia.hud.follow import same_one
    past = {3: ("Boat", (400, 500, 300, 90), (60.0, 0.0), 10.0)}
    assert same_one("Gondola", (520, 505, 280, 84), 12.0, past)         # two seconds on, where it would be, under another name
    assert same_one("Boat", (410, 498, 310, 92), 10.4, past)
    assert not same_one("Person", (520, 505, 60, 120), 12.0, past)      # not of its kind
    assert not same_one("Boat", (1500, 300, 300, 90), 12.0, past)       # another one, elsewhere
    assert not same_one("Boat", (520, 505, 280, 84), 40.0, past)        # long after: the next one
    assert not same_one("Boat", (520, 505, 900, 300), 12.0, past)       # far larger


class Plated(Film):
    """One large car that stands, with a plate low on it."""

    def places(self):
        return [("Car", (200, 120, 240, 160), (200, 200, 205))]

    def grab(self, box):
        picture = BACK.copy()
        picture[120:280, 200:440] = np.clip(picture[120:280, 200:440] * 0.5 + 120, 0, 255).astype(np.uint8)      # its paint, with something on it to follow
        cv2.rectangle(picture, (230, 135), (410, 185), (30, 30, 35), -1)           # its rear window
        cv2.rectangle(picture, (285, 235), (355, 255), (240, 240, 240), -1)        # and its plate
        cv2.putText(picture, "KA 271 B", (288, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (15, 15, 15), 1)
        return picture, (box[0], box[1])


def test_the_plate_of_a_car_is_marked_and_a_sign_is_carried_along(app):
    from aurelia.mind.finds import PLATE, SIGN
    made, looked = Plated(), []

    def lettering(piece):                               # the detector, asked about the car alone: where writing stands on it
        looked.append(piece.shape)
        return [(85, 115, 70, 20)]
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: None, profile="full", screen=lambda: made, lettering=lettering)
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)                   # two looks agreed on where it is
        number, (x, y, w, h) = next(iter(follower.plates.items()))
        assert abs(x - 285) <= 8 and abs(y - 235) <= 8 and looked               # where it is in the picture: from here on it is carried along with the car
        picture, _ = made.grab((0, 0, 640, 360))
        key = follower.found(SIGN, "Harbour Cafe", (180, 100, 120, 40), picture, time.monotonic(), 0.96)   # where there is something to know it by
        assert key == "harbourcafe" and follower.sign_box(key) is not None
        assert until(app, lambda: follower.sheet is not None and {kind for _, kind, _, _, _ in follower.sheet.marks} == {PLATE, SIGN}, 4.0)
        words = {kind: text for _, kind, text, _, _ in follower.sheet.marks}
        assert words[PLATE] == "PLATE" and words[SIGN] == "Harbour Cafe"       # what the plate says is nowhere
    finally:
        follower.close()


def test_the_tags_she_draws_over_what_she_follows_are_known_as_her_own(app, film):
    """She is on the white car and has written its number, what it is and ANALYZING over it. Where that stands on the screen
    is known, as it was for her words under a sign: and since the car drives on, also where it stood when the picture that
    is read now was taken."""
    assert until(app, lambda: film.lock("that white car") is not None)
    number = film.locked.number
    assert until(app, lambda: film.sheet.note == "ANALYZING" and film.sheet.locked == number and len(film.tags_lately()) >= 3)
    box = next(rect for n, _, rect in film.sheet.things if n == number)
    tag = max(film.sheet.drawn[-1][1], key=lambda place: place[2])             # the long one: the others carry a number only
    assert tag[2] > 100 and abs(tag[0] - box.left()) <= 4 and box.top() - 30 <= tag[1] < box.top()       # right above the car, wide enough for its words
    assert film.labels() == []                                                 # no sign is in sight: nothing of hers stands under one
    film._read_of = time.monotonic()                                           # a picture is taken to be read, and the car drives on
    assert until(app, lambda: max(film.sheet.drawn[-1][1], key=lambda place: place[2])[0] > tag[0] + 8, 3.0)
    lately, now = film.tags_lately(), max(film.sheet.drawn[-1][1], key=lambda place: place[2])
    assert now in lately and any(abs(place[0] - tag[0]) <= 3 and place[2] > 100 for place in lately)     # where it is, and where it was then
    film._read_of = time.monotonic() + 5.0                                     # a later picture: only where they stand by then
    assert set(film.tags_lately()) == set(film.sheet.drawn[-1][1])


def test_what_is_read_off_her_own_tag_is_no_sign(app, helper):
    """She had written "25 white car  ANALYZING" over a car, and the picture of the screen showed it. Her reader took the cut
    off end of that for a sign, "ANALYZIN", locked on to it and opened a card about it. What lies in the rectangle of one of
    her tags is blanked before it is read, a word that lies only partly in one is hers too, and so is a piece of her own
    note wherever it was read. The hotel across the street is still a sign."""
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    research, found, seen = helper.research, [], []
    research.abilities = SimpleNamespace(has=lambda key: True)
    research.follower.area, helper._boxes = (100, 50, 640, 360), []
    research.follower.found = lambda kind, text, box, picture, shot, score: (found.append(text), None)[1]
    research.follower.laid_over = lambda box: False
    research.follower.place_check = lambda: None
    research._video, research._gone_since, research._own_lately = SimpleNamespace(window="A walk - Video", app="chrome"), 0.0, []
    research.scholar.point = (20, 20, 0.0)
    # Her tag stood at 300, 150 on the screen when the picture was taken, and has gone 40 to the right with its car since.
    research.follower.sheet = SimpleNamespace(things=[(25, "white car", None)], note="ANALYZING", tags=[], drawn=((1.0, [(300, 150, 190, 18)]), (2.0, [(340, 150, 190, 18)])))
    research.follower._read_of = 1.5
    try:
        # A word that reaches out of the tag by more than half its length, and one under the tag at the reticle. Neither says anything of hers.
        helper.reticle.tag_box = (500, 300, 120, 20)
        research.nets = reader(lambda picture, least, **more: (seen.append(picture.copy()), [Written("KIOSK", 0.95, (410, 109), (60, 16), 0.0), Written("BAKERY", 0.95, (490, 262), (100, 18), 0.0),
                                                                                           Written("HOTEL UNION", 0.95, (500, 60), (160, 30), 0.0)])[1])
        research._read_signs(np.full((360, 640, 3), 200, np.uint8))
        assert found == ["HOTEL UNION"], found
        assert not seen[0][102:116, 202:428].any() and not seen[0][252:268, 402:518].any() and seen[0][130:240].all()      # both places of her tag and the reticle's are blank, the street is not
        # No rectangle is known for it this time: a piece of her note is hers by what it says.
        found.clear()
        research.follower.sheet, helper.reticle.tag_box = None, None
        research.nets.writing = lambda picture, least, **more: [Written("ANALYZIN", 0.95, (300, 109), (80, 16), 0.0), Written("ANALYZINI", 0.95, (300, 209), (84, 16), 0.0), Written("25 white car ANALYZI", 0.95, (200, 309), (150, 16), 0.0),
                                                        Written("ANALYSIS LAB", 0.95, (500, 160), (160, 30), 0.0), Written("HOTEL UNION", 0.95, (500, 60), (160, 30), 0.0)]
        research._read_signs(np.full((360, 640, 3), 200, np.uint8))
        assert found == ["ANALYSIS LAB", "HOTEL UNION"], found
    finally:
        research.follower.sheet, research.follower.area, research._video, helper.reticle.tag_box = None, None, None, None


def test_the_tag_at_her_reticle_is_told_apart_from_the_rest_of_it(app, helper):
    """The reticle says where it is drawn, so a picture of the screen can leave it out. Which of that is its tag is said too:
    words, and so what her reader could take for a sign."""
    reticle = helper.reticle
    assert reticle.tag_box is None and reticle.boxes() == [] and reticle.tag_box is None
    reticle.tag.name("VID", "white car")
    reticle.tag.move(300, 200)
    reticle.tag.show()
    try:
        boxes = reticle.boxes()
        assert reticle.tag_box == (300, 200, reticle.tag.width(), reticle.tag.height()) and boxes == [reticle.tag_box]
        reticle.tag.kept_out = True                                            # where a capture is said to leave it out, it is known all the same
        assert reticle.boxes() == [] and reticle.tag_box == (300, 200, reticle.tag.width(), reticle.tag.height())
        reticle.tag.hide()
        reticle.boxes()
        assert reticle.tag_box is None
    finally:
        reticle.tag.hide()
        reticle.tag.kept_out = False


def white_board(looked=None, sure=0.7):
    """A plate finder for the film: where the white board is in the piece it is handed, the way the real one answers - left, top,
    width, height and how sure. Like the real one it has nothing to say about what stands on it."""
    def plates(piece):
        if looked is not None:
            looked.append(piece.shape)
        white = np.argwhere((piece > 225).all(axis=2))
        if not len(white):
            return []
        (top, left), (bottom, right) = white.min(axis=0), white.max(axis=0)
        return [(int(left), int(top), int(right - left + 1), int(bottom - top + 1), sure)]
    return plates


def test_somebody_gets_a_box_when_the_pointer_is_on_them(app):
    made, at = Film(), [600.0, 10.0]
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda *_: None, profile="full", screen=lambda: made, pointer=lambda: (at[0], at[1], time.monotonic()))
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: any(t.name.lower() == "person" and t.shown for t in follower.tracker.tracks))
        until(app, lambda: False, 0.3)
        assert "person" not in {text for _, text, _ in follower.sheet.things}

        def on_them():
            one = next((t for t in list(follower.tracker.shown) if t.name.lower() == "person"), None)
            if one:
                at[:] = [one.middle[0], one.middle[1]]
            return "person" in {text for _, text, _ in follower.sheet.things}
        assert until(app, on_them)
        at[:] = [600.0, 10.0]
        assert until(app, lambda: "person" not in {text for _, text, _ in follower.sheet.things})
    finally:
        follower.close()


def plate_film(app, made, **how):
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: None, profile="full", screen=lambda: made, **how)
    follower.start((0, 0, 640, 360))
    return follower


def test_a_plate_is_marked_when_two_looks_of_the_plate_finder_agree(app):
    """With the plate finder she has: it is handed a square around the car, and the plate it finds is marked when a second look has
    found it in the same place. The mark is a box in the picture and the word PLATE, as long as it has not been read."""
    from aurelia.mind.finds import PLATE
    made, looked = Plated(), []
    follower = plate_film(app, made, plates=white_board(looked))
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)
        assert len(looked) >= 2 and all(height == width for height, width, _ in looked)        # not at the first look, and each time a square
        [(x, y, w, h)] = list(follower.plates.values())
        assert abs(x - 285) <= 6 and abs(y - 235) <= 6 and abs(w - 70) <= 8 and abs(h - 20) <= 8      # where the plate is in the picture
        assert until(app, lambda: follower.sheet is not None and [text for _, kind, text, _, _ in follower.sheet.marks if kind == PLATE] == ["PLATE"], 4.0)
    finally:
        follower.close()


def test_a_plain_find_is_marked_at_the_first_look(app):
    """By the second one a car that drives by may be gone."""
    looked = []
    follower = plate_film(app, Plated(), plates=white_board(looked, sure=0.8))
    try:
        assert until(app, lambda: bool(follower.plates), 8.0) and len(looked) == 1
    finally:
        follower.close()


def test_a_plate_is_read_and_shown_and_gone_with_the_video(app, caplog):
    from aurelia.mind.finds import PLATE
    caplog.set_level("DEBUG")
    made, strips, says = Plated(), [], [("AURELIA 1", 0.7, "")]
    follower = plate_film(app, made, plates=white_board([]))
    follower.reads = lambda strip: strips.append(strip.shape) or says[0]
    try:
        assert until(app, lambda: bool(strips), 8.0)
        number = next(iter(follower._plate_said))
        assert strips[0][1] > 2 * strips[0][0] and follower.plate_text(number) == ""       # read once, and not well: that is not shown
        says[0] = ("AURELIA 1", 0.8, "Portugal")
        assert until(app, lambda: follower.plate_text(number) == "AURELIA 1", 6.0)          # twice alike
        assert until(app, lambda: [text for _, kind, text, _, _ in follower.sheet.marks if kind == PLATE] == ["AURELIA 1"], 3.0)
        assert follower.plate_lands[number] == "Portugal" and follower.plate_views[number] is not None
        follower.stop()
        assert not follower._plate_said and not follower.plate_views and not follower.plate_lands and follower.plate_text(number) == ""
    finally:
        follower.close()
    assert "AURELIA" not in caplog.text


def test_a_plate_that_only_one_look_found_is_not_marked(app):
    """One look marks nothing. The plate finder also answers to things that are no plates, and those it does not find twice in one place."""
    made, looked, board = Plated(), [], white_board()

    def plates(piece):
        looked.append(piece.shape)
        return board(piece) if len(looked) == 1 else []
    follower = plate_film(app, made, plates=plates)
    try:
        assert until(app, lambda: len(looked) >= 3, 10.0)
        assert not follower.plates
    finally:
        follower.close()


def test_two_looks_that_find_a_plate_in_two_places_mark_nothing(app):
    """A look that finds a plate at the left of the car and one that finds it at the right do not agree."""
    made, looked, board = Plated(), [], white_board()

    def plates(piece):                                  # none of them plain; now beside the plate on this side, now on that
        looked.append(piece.shape)
        x, y, _, _, _ = board(piece)[0]
        return [(x - 75 if len(looked) % 2 else x + 85, y, 60, 20, 0.7)]
    follower = plate_film(app, made, plates=plates)
    try:
        assert until(app, lambda: len(looked) >= 4, 12.0)
        assert not follower.plates
    finally:
        follower.close()


def test_as_long_as_she_has_no_plate_finder_she_goes_by_the_lettering(app):
    """The plate finder is fetched the first time a car is large enough to show a plate. Until it is there it answers nothing, and
    she goes by where lettering stands on the car, as she did before."""
    made, asked = Plated(), []
    follower = plate_film(app, made, lettering=lambda piece: [(85, 115, 70, 20)], plates=lambda piece: asked.append(piece.shape))
    try:
        assert until(app, lambda: bool(follower.plates), 8.0) and asked
        [(x, y, _, _)] = list(follower.plates.values())
        assert abs(x - 285) <= 8 and abs(y - 235) <= 8
    finally:
        follower.close()


class Passing(Plated):
    """The same car, going slowly to the right."""

    def gone(self):
        return int((time.monotonic() - self.began) * 12)

    def places(self):
        return [("Car", (200 + self.gone(), 120, 240, 160), (200, 200, 205))]

    def grab(self, box):
        still, _ = super().grab(box)
        picture, gone = BACK.copy(), self.gone()
        picture[120:280, 200 + gone:440 + gone] = still[120:280, 200:440]
        return picture, (box[0], box[1])


def test_the_mark_goes_along_with_the_plate_as_the_car_drives_on(app):
    """Once marked, a plate is carried from each picture to the next with the piece of the car around it. So the mark stays on the
    plate between two looks of the finder, and does not jump when the box round the car is drawn anew."""
    made = Passing()
    follower = plate_film(app, made, plates=white_board())
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)
        began = made.gone()
        assert until(app, lambda: made.gone() >= began + 18, 4.0)              # the car has gone on by a quarter of the plate's width
        assert until(app, lambda: any(abs(x - (285 + made.gone())) <= 10 and abs(y - 235) <= 8 for x, y, _, _ in list(follower.plates.values())), 3.0)
    finally:
        follower.close()


BLOCK = cv2.GaussianBlur(np.random.default_rng(9).integers(0, 255, (90, 150, 3), np.uint8), (0, 0), 2)


class Crossed(Plated):
    """The same car, and from when ``go`` is set something that goes by in front of it, over its plate, from the left to the right."""
    go = None

    def block(self):
        return None if self.go is None else int(100 + (time.monotonic() - self.go) * 40)

    def grab(self, box):
        picture, at = super().grab(box)
        x = self.block()
        if x is not None and x < 640 - 150:
            picture[200:290, x:x + 150] = BLOCK
        return picture, at


def test_a_mark_does_not_ride_along_on_what_goes_by_in_front_of_the_car(app):
    """Someone walks by in front of a parked car whose plate is marked. What carries the mark from picture to picture follows whatever
    is in that place, and would go along with the passer-by. The mark is let go instead: it is never drawn off the plate, and when
    the plate is in view again it is marked anew."""
    made = Crossed()
    follower = plate_film(app, made, plates=white_board())
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)
        made.go, off, bare = time.monotonic(), [], False

        def watch():
            marks = list(follower.plates.values())
            off.extend((x, y, w, h) for x, y, w, h in marks if not (281 <= x + w / 2 <= 360 and 231 <= y + h / 2 <= 260))       # on the plate and nowhere else
            return made.block() > 400                               # it has gone by and the plate is in view again
        while not until(app, watch, 0.05):
            bare = bare or not follower.plates
        assert not off and bare                                     # nowhere but on the plate, and no mark while all of it was covered
        assert until(app, lambda: any(abs(x - 285) <= 8 and abs(y - 235) <= 8 for x, y, _, _ in list(follower.plates.values())), 6.0)
    finally:
        follower.close()


def test_a_plate_that_is_marked_is_looked_at_again_and_let_go_when_it_is_not_seen_there(app):
    """A mark is not kept on trust. The plate finder is asked about its place again every second or two, and when it does not see a
    plate there any more the mark goes: here the finder sees the plate twice, which marks it, and then never again."""
    made, looked, board = Plated(), [], white_board()

    def plates(piece):
        looked.append(piece.shape)
        return board(piece) if len(looked) <= 2 else []
    follower = plate_film(app, made, plates=plates)
    try:
        assert until(app, lambda: bool(follower.plates), 8.0) and len(looked) == 2
        assert until(app, lambda: not follower.plates, 4.0) and len(looked) == 3       # the next look was at the mark, and it was the last of it
    finally:
        follower.close()


def test_a_car_whose_mark_was_lost_is_taken_up_again(app):
    """A car that stays in view for long, like the one ahead in a drive: its mark can be lost many times, when the piece around the plate
    cannot be made out for one picture. Each time it is looked at again and marked again: looks that found its plate do not use up
    the few looks that a car without one is given."""
    made, looked = Plated(), []
    follower = plate_film(app, made, plates=white_board(looked))
    try:
        for _ in range(5):
            assert until(app, lambda: bool(follower.plates), 8.0)
            with follower._lock:
                follower.plates = {}                    # as when it cannot be carried on to the next picture
        assert len(looked) >= 10
    finally:
        follower.close()


class Gone(Plated):
    """The car, and then another scene without it."""
    cut = False

    def places(self):
        return [] if self.cut else super().places()

    def grab(self, box):
        return (255 - BACK[::-1].copy(), (box[0], box[1])) if self.cut else super().grab(box)


def test_a_mark_is_let_go_when_the_scene_changes(app):
    """The video cuts to something else. The mark is gone with the car it was on, and nothing about that car's plate is kept."""
    made = Gone()
    follower = plate_film(app, made, plates=white_board())
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)
        made.cut = True
        assert until(app, lambda: not follower.plates and not follower._plate_kept, 3.0)
        assert until(app, lambda: follower.sheet is not None and not follower.sheet.marks, 3.0)
    finally:
        follower.close()


class Bare(Plated):
    """The car, whose plate is covered from when ``covered`` is set, as by a bumper bar or a tarpaulin: the car itself does not move."""
    covered = False

    def grab(self, box):
        picture, at = super().grab(box)
        if self.covered:
            picture[225:265, 270:370] = BLOCK[:40, :100]
        return picture, at


def test_a_mark_is_let_go_at_once_when_its_place_does_not_look_like_the_plate_any_more(app):
    """Between two looks of the plate finder the mark is held against what the plate looked like when it was last seen. Something
    else in that place, and it goes with the next picture: the finder is not asked first, and here it would even say the plate is
    still there."""
    made, looked, board, last = Bare(), [], white_board(), []

    def plates(piece):
        looked.append(piece.shape)
        last[:] = board(piece) or last
        return list(last)
    follower = plate_film(app, made, plates=plates)
    try:
        assert until(app, lambda: bool(follower.plates), 8.0)
        with follower._lock:                            # the next look at this mark is a while off
            follower._plate_seen = {number: (times, time.monotonic(), waits, wide) for number, (times, _, waits, wide) in follower._plate_seen.items()}
        before, made.covered = len(looked), True
        assert until(app, lambda: not follower.plates, 1.0) and len(looked) == before
    finally:
        follower.close()


class Two(Plated):
    """Two cars side by side whose boxes lie over one another, and one plate, which is on both boxes."""

    def places(self):
        return [("Car", (200, 120, 240, 160), (200, 200, 205)), ("Truck", (330, 100, 250, 190), (90, 90, 95))]


def test_a_plate_found_on_two_cars_is_marked_once_and_the_other_car_is_asked_again_when_that_mark_is_gone(app):
    """The boxes of two cars that stand close lie over each other, and one plate is found on both. It is marked once. The other car
    is left alone as long as that mark is there, and not for good: when the mark is lost it is looked at again like any other."""
    made, looked = Two(), []
    follower = plate_film(app, made, plates=white_board(looked))
    try:
        assert until(app, lambda: bool(follower._plate_by), 10.0)
        (other, marked), = follower._plate_by.items()
        assert list(follower.plates) == [marked] and other != marked
        assert not until(app, lambda: len(follower.plates) != 1, 2.0)           # and it stays one mark
        with follower._lock:
            follower.plates = {}
        assert until(app, lambda: bool(follower.plates) and (other in follower.plates or other in follower._plate_by), 10.0)   # asked again: it has the mark now or stands behind it once more
    finally:
        follower.close()


class Edge(Film):
    """A large car of which only a strip is in the picture, at the bottom, and a smaller one that is half out of it at the right."""

    def places(self):
        return [("Car", (100, 335, 400, 200), (200, 200, 205)), ("Car", (460, 100, 240, 160), (60, 60, 160))]


def test_a_car_of_which_too_little_is_in_the_picture_does_not_keep_the_others_from_their_look(app):
    """Without the plate finder a car is looked at in its own cut-out, and a strip of a car is not worth a look. It has had its turn
    all the same, and the next car gets its own: else the strip would be chosen round after round."""
    made, asked = Edge(), []
    follower = plate_film(app, made, lettering=lambda piece: asked.append(piece.shape) or [])
    try:
        assert until(app, lambda: bool(asked), 20.0)
        assert all(height >= 40 for height, _, _ in asked)
    finally:
        follower.close()


def test_without_what_finds_plates_she_says_so_and_does_not_guess(app, helper):
    """As long as the plate finder is not on the machine, the follower is told so with None, which is not the same as "no plate in
    this piece": it then goes by the lettering. Once it is there, it is asked, and what comes back is boxes and nothing else."""
    from types import SimpleNamespace
    research, wanted = helper.research, []
    research.nets = SimpleNamespace(plates=lambda picture: [(4, 5, 60, 18, 0.8)])
    research.abilities = SimpleNamespace(want=lambda key, why="": wanted.append(key) and False)
    assert research._find_plates(np.zeros((64, 64, 3), np.uint8)) is None and wanted == ["plates"]
    research.abilities = SimpleNamespace(want=lambda key, why="": True)
    assert research._find_plates(np.zeros((64, 64, 3), np.uint8)) == [(4, 5, 60, 18, 0.8)]


def test_the_chairs_of_a_street_are_left_out_once_somebody_is_in_it():
    from types import SimpleNamespace
    from aurelia.hud.follow import Follower
    one = lambda name, x, score=0.8: SimpleNamespace(name=name, score=score, box=(x, 100, 80, 80))
    follower = SimpleNamespace(locked=None, _pointer=lambda: (1000, 500, 0.0), area=(0, 0, 1280, 720), _scale=1.0, _looked_for="")
    names = lambda seen: [thing.name for thing in Follower._worth(follower, seen)]
    street = [one("Person", 0), one("Chair", 200), one("Umbrella", 400), one("Car", 600)]
    assert names(street) == ["Person", "Car"]
    assert names(street[1:3]) == ["Chair", "Umbrella"]                         # nobody there: then the room is what there is
    follower._looked_for = "the umbrella"
    assert "Umbrella" in names(street)
    follower._looked_for, follower._pointer = "", lambda: (240, 140, 0.0)
    assert names(street) == ["Person", "Chair", "Car"]                         # the pointer is on it


def test_a_crowd_is_one_line_in_the_list_and_leaves_room_for_the_rest():
    from aurelia.hud.research import _in_the_video
    crowd = [(n, "person", None) for n in range(1, 15)] + [(20, "red tram", None), (21, "white car", None)]
    rows = _in_the_video(crowd, 20, None, "ANALYZING")
    assert [row.mark for row in rows] == ["20", "21", "×14"]
    assert len(_in_the_video(crowd[:2], None, None, "")) == 2                  # two people are two lines


def test_looks_go_on_while_signs_are_read(app, monkeypatch):
    """Reading what stands on the signs takes a second and more. Meanwhile somebody walks through the picture."""
    import numpy as np
    import threading
    import time
    from aurelia.hud.follow import Follower
    begun, let_go, looks = threading.Event(), threading.Event(), []
    follower = Follower.__new__(Follower)
    follower._run, follower._newest, follower._fresh = 1, (time.monotonic(), None, np.zeros((90, 160, 3), np.uint8)), threading.Condition()
    follower._chasing, follower.looks, follower._read_of, follower._moved, follower.share, follower.profile = False, 1, 0.0, time.monotonic(), 0.65, "balanced"
    follower._best = (False, 1.0, time.monotonic(), np.zeros((90, 160, 3), np.uint8), None)
    follower._name_one = follower._plate_one = lambda full, run: 0.0
    follower._watching = lambda now: False
    def read(picture):
        begun.set()
        let_go.wait(5)
    follower._read = read
    thread = threading.Thread(target=Follower._signs_on, args=(follower, 1), daemon=True)
    thread.start()
    assert begun.wait(3)
    assert follower._fresh.acquire(timeout=0.5)                                # the finder can go on: nothing is held while it reads
    follower._fresh.release()
    follower._run = 2
    let_go.set()
    thread.join(3)
    assert not thread.is_alive()


def test_plates_are_looked_for_while_a_name_takes_long(app):
    """A car that comes by shows its plate for two seconds, and a name or a sign may take as long."""
    import numpy as np
    import threading
    import time
    from aurelia.hud.follow import Follower
    follower, naming, let_go, looks = Follower.__new__(Follower), threading.Event(), threading.Event(), []
    follower._run, follower._newest, follower._fresh = 1, (time.monotonic(), None, np.zeros((90, 160, 3), np.uint8)), threading.Condition()
    follower._chasing, follower.looks, follower._read, follower.share, follower.profile = False, 1, None, 0.65, "balanced"
    follower._name_one = lambda full, run: (naming.set(), let_go.wait(5), 0.0)[2]
    follower._plate_one = lambda full, run: looks.append(1) or 0.0
    threads = [threading.Thread(target=loop, args=(follower, 1), daemon=True) for loop in (Follower._read_on, Follower._plates_on)]
    for thread in threads:
        thread.start()
    assert naming.wait(3)
    before, end = len(looks), time.monotonic() + 3
    while len(looks) < before + 2 and time.monotonic() < end:                  # each new picture brings a look of its own
        with follower._fresh:
            follower._newest = (time.monotonic(), None, np.zeros((90, 160, 3), np.uint8))
            follower._fresh.notify_all()
        time.sleep(0.02)
    assert len(looks) >= before + 2 and not let_go.is_set()
    follower._run = 2
    let_go.set()
    for thread in threads:
        thread.join(3)
        assert not thread.is_alive()


def _sight(*named):
    return Sight(tuple(Guess(name, sort, score) for name, sort, score in named))


def test_a_second_look_tells_rocks_from_a_boat():
    """What the eye said of cut-outs from street videos, and what the finder had called them."""
    assert not holds(_sight(("breakwater", "thing", 0.107), ("dock", "place", 0.1), ("watercraft", "thing", 0.085)), "Boat")
    assert not holds(_sight(("stairs", "thing", 0.1), ("mortar", "thing", 0.096), ("bench", "thing", 0.072)), "Bench")
    assert not holds(_sight(("prison", "thing", 0.12), ("seat belt", "thing", 0.119)), "Bench")
    assert not holds(_sight(("cafe", "place", 0.102), ("recreational vehicle", "vehicle", 0.08)), "Truck")
    assert not holds(_sight(("mobile home", "thing", 0.117), ("recreational vehicle", "vehicle", 0.093)), "Truck")
    assert not holds(_sight(("donkey", "animal", 0.09)), "Horse") and not holds(Sight(), "Kite") and not holds(_sight(("digital clock", "thing", 0.12)), "Kite")
    assert holds(_sight(("motorboat", "vehicle", 0.123), ("speedboat", "thing", 0.12)), "Boat") and holds(_sight(("park bench", "thing", 0.124)), "Bench")
    assert holds(_sight(("wheelchair", "thing", 0.124), ("bicycle", "vehicle", 0.112)), "Bicycle")
    for taken_for in ("Truck", "Bus", "Train"):
        assert holds(_sight(("tram", "vehicle", 0.139)), taken_for)
    assert holds(Sight(), "Person") and holds(_sight(("stairs", "thing", 0.1)), "Car")           # these are not doubted
    assert _sight(("tram", "vehicle", 0.131), ("billboard", "thing", 0.13)).words() == "tram"
    assert _sight(("tram", "vehicle", 0.131), ("trolleybus", "vehicle", 0.13)).words() == "tram or trolleybus"


class Harbour(Film):
    """A boat, and rocks that the finder takes for one."""
    sure = 0.7

    def places(self):
        return [("Boat", (60, 120, 90, 50), (240, 240, 240)), ("Boat", (400, 230, 90, 50), (200, 20, 20)), ("Person", (300, 60, 24, 60), (20, 40, 200))]


def _harbour(app, check, seen=None):
    made, met = seen or Harbour(), []
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda *_: None, profile="full", screen=lambda: made, check=check)
    follower.met.connect(lambda track: met.append((track.name, track.box[0] < 200)))
    follower.start((0, 0, 640, 360))
    return follower, met


def test_what_a_second_look_does_not_call_a_boat_is_never_shown_as_one(app):
    asked = []
    def check(piece, kind):
        asked.append(kind)
        return piece[..., 0].mean() > 150                   # the white one. The rocks are red
    follower, met = _harbour(app, check)
    try:
        boats = lambda: [box.x() for _, text, box in (follower.sheet.things if follower.sheet else ()) if "boat" in text]
        wrong = lambda: any(x > 200 for x in boats())
        assert until(app, lambda: wrong() or boats() and ("Boat", True) in met) and not wrong()
        assert until(app, lambda: wrong() or follower.looks > 30) and not wrong() and ("Boat", False) not in met
        assert follower.counted["Boat"] == 1 and set(asked) == {"boat"} and len(asked) < 9         # nobody is looked at twice for being a person
        assert "2" not in follower.summary()
        assert follower.lock("the red boat") is not None or follower._wanted
        assert until(app, lambda: any(x > 200 for x in boats())), "what is asked for by name is shown"
    finally:
        follower.close()


def test_without_an_eye_only_what_is_steady_and_sure_is_a_boat(app):
    unsure = Harbour()
    unsure.find = lambda picture: [Seen(name, 0.75 if box[0] < 200 else 0.65, box) for name, box, _ in unsure.places()]
    follower, met = _harbour(app, lambda piece, kind: None, unsure)
    try:
        assert until(app, lambda: ("Boat", True) in met and follower.looks > 20)
        assert ("Boat", False) not in met and not any(box.x() > 200 for _, text, box in follower.sheet.things if "boat" in text)
    finally:
        follower.close()


def test_a_tram_the_finder_is_sure_of_does_not_wait_for_a_second_look(app):
    street, asked = Harbour(), []
    street.places = lambda: [("Bus", (60, 120, 90, 50), (240, 240, 240))]
    street.sure = 0.8
    follower, met = _harbour(app, lambda piece, kind: asked.append(kind) or False, street)
    try:
        assert until(app, lambda: follower.sheet and follower.sheet.things) and not asked
        street.sure = 0.5                                   # and it stays, also when it is less plain for a while
        looks = follower.looks
        assert until(app, lambda: follower.looks > looks + 5) and follower.sheet.things and not asked
    finally:
        follower.close()


def test_a_market_full_of_signs_is_no_page(app, helper):
    """She stopped following a night market after twenty seconds: more than two dozen signs hung there, and she took it for a page of text."""
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    research = helper.research
    research.abilities = SimpleNamespace(has=lambda key: True)
    names = ["Noodle", "Grill", "Oyster", "Mango", "Bubble", "Taro", "Squid"]
    boards = [Written(f"{names[n % 7]} {names[n // 7]}", 0.95, (40 + 140 * (n % 9), 30 + 60 * (n // 9)), (90, 20), 0.0) for n in range(36)]
    research.nets = reader(lambda picture, least, **more: boards)
    research.follower.area = (0, 0, 1300, 400)
    research._video = SimpleNamespace(window="Night market - Video", pid=0)
    research._read_signs(np.zeros((400, 1300, 3), np.uint8))
    research._read_signs(np.zeros((400, 1300, 3), np.uint8))
    assert research._no_video[0] == "Night market - Video"          # nobody there: a page
    research._no_video, research._scenery = ("", 0.0), False
    research.follower.tracker = SimpleNamespace(shown=[SimpleNamespace(stays=True, lost=False, name="person", box=(10, 390, 5, 5), number=n) for n in range(3)], locked=None)
    research._read_signs(np.zeros((400, 1300, 3), np.uint8))
    assert not research._no_video[0] and research._scenery
    assert len(research.sightings.album.known("sign")) >= 15


def test_a_sign_beneath_her_own_window_is_read_where_she_could_look_there(app, helper):
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    research = helper.research
    research.abilities = SimpleNamespace(has=lambda key: True)
    given = []
    research.nets = reader(lambda picture, least, **more: given.append(picture.copy()) or [Written("Harbour Cafe", 0.95, (100, 60), (90, 16), 0.0)])
    research.follower.area = (0, 0, 640, 360)
    helper._boxes = [(40, 30, 200, 90)]                             # her own window stands over the sign
    research._read_signs(np.full((360, 640, 3), 200, np.uint8))
    assert not research.sightings.album.known("sign") and not given[0][60, 100].any()
    research._own_lately = []
    hidden = np.zeros((360, 640), bool)
    hidden[300:, 500:] = True                                       # only this could not be seen
    research.follower.unseen = hidden
    research._read_signs(np.full((360, 640, 3), 200, np.uint8))
    assert [one.text for one in research.sightings.album.known("sign")] == ["Harbour Cafe"]
    assert given[1][60, 100].all() and not given[1][320, 600].any()


def test_a_closed_video_is_not_followed_on_the_desktop(app, helper):
    """The browser was closed, and she went on with the wallpaper behind it: "book", "laptop"."""
    research = helper.research
    research.follower.area, research.scholar.point = (0, 0, 640, 360), (300, 200, 0.0)
    left = [100]                                                    # how far from the left the video's window begins
    research.follower.place_check = lambda: lambda x, y: x >= left[0]
    assert research._still_there()                                  # a part of it is hidden, no more
    left[0] = 9999
    assert research._still_there()                                  # not asked again within the half second
    research._window_at = 0.0
    assert not research._still_there()


def test_a_video_is_taken_up_again_when_the_browser_answers_again(app, helper, monkeypatch):
    """The browser did not answer for two seconds. Another process seemed to lie over the video, she let go, and never came back to it."""
    from types import SimpleNamespace
    from aurelia.hud import research as research_module
    research, begun = helper.research, []
    monkeypatch.setattr(research, "_follow", lambda area, target: begun.append(area))
    research._video, research._area, research._video_root = SimpleNamespace(window="A street - Video", pid=7), (0, 0, 640, 360), 11
    research.scholar.point = (300, 200, 0.0)
    monkeypatch.setattr(research_module, "window_at", lambda x, y: (22, 9))
    research._take_up_again(2)
    assert not begun                                                # something else lies there
    monkeypatch.setattr(research_module, "window_at", lambda x, y: (11, 7))
    research._take_up_again(0)
    assert begun == [(0, 0, 640, 360)]
    research.scholar.point = (900, 200, 0.0)
    research._take_up_again(0)
    assert len(begun) == 1                                          # the pointer has left it


def test_places_are_fixed_while_a_video_plays(app, helper):
    assert not helper.manager.fixed()
    helper.research.follower.area = (0, 0, 1280, 720)
    helper.research.ambient.subject = lambda: (10, 40, 200, 80)             # a sign at the left edge, where the map stands
    keep, subject = helper._room()
    assert helper.manager.fixed() and all(matters <= 1 for _, matters in subject) and (2, 32, 216, 120) not in keep
    helper.research.follower.area = None


def test_the_desktop_is_no_video(app, helper):
    from aurelia.sense.snap import Target
    begun = []
    helper.research.follower.start = lambda area, pid=0: begun.append(area)
    helper.research._follow((0, 0, 1920, 1080), Target("image", (0, 0, 1920, 1080), window="Desktop", app="explorer"))
    assert not begun


def test_her_own_captions_are_no_signs(app, helper):
    from types import SimpleNamespace
    said = lambda text: helper.research._own_words(SimpleNamespace(text=text), None)
    assert all(map(said, ("In English", "It says", "AURELIA", "IN THIS VIDEO", "SEEN ON THE WAY")))
    assert not any(map(said, ("Accessible Elevator", "Bank Sepah", "Restaurante Velhinho", "Exit")))
