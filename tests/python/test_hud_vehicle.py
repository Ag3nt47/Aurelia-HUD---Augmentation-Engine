"""The vehicle scan: every car, tram, bus and boat in a video gets the card that an aircraft gets, with steps of its own."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.hud.ambient import Where
from aurelia.mind import lines
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

NODES = [{"type": "node", "id": n, "lat": 52.50 + n / 100, "lon": 13.40, "tags": {"name": name}} for n, name in enumerate(("Hauptbahnhof", "Eberswalder Str.", "Warschauer Str."), 1)]
MEMBERS = [{"type": "node", "ref": n, "role": "stop"} for n in (1, 2, 3)] + [{"type": "way", "ref": 9, "role": ""}]


def route(**tags):
    return {"type": "relation", "id": 5, "tags": {"ref": "M10", "operator": "Berliner Verkehrsbetriebe", **tags}, "members": MEMBERS}


def test_a_line_is_found_on_the_open_map_with_its_ends_and_who_runs_it():
    asked = []
    web = lambda url, params: asked.append(params["data"]) or {"elements": [route(**{"from": "S+U Hauptbahnhof", "to": "S+U Warschauer Str."}), *NODES]}     # noqa: E731
    line = lines.find("m10", "tram", (52.52, 13.41), web)
    assert line.said == "S+U Hauptbahnhof to S+U Warschauer Str., 3 stops" and line.operator == "Berliner Verkehrsbetriebe"
    assert [stop.name for stop in line.stops] == ["Hauptbahnhof", "Eberswalder Str.", "Warschauer Str."]
    assert '"ref"="M10"' in asked[0] and "tram|light_rail" in asked[0]


def test_a_line_that_two_towns_have_or_that_is_no_line_is_not_guessed():
    two = lambda url, params: {"elements": [route(), route(operator="Somebody Else"), *NODES]}       # noqa: E731
    never = lambda url, params: pytest.fail("it was asked")                                          # noqa: E731
    assert lines.find("M10", "tram", (52.5, 13.4), two) is None
    assert lines.find("M10", "tram", (52.5, 13.4), lambda url, params: {"elements": []}) is None
    assert lines.find('M10"];node(1);out;', "tram", (52.5, 13.4), never) is None and lines.find("M10", "car", (52.5, 13.4), never) is None


@pytest.fixture
def scan(app, helper, monkeypatch):  # noqa: F811
    research, one = helper.research, helper.features["vehicle"]
    monkeypatch.setattr(type(research.follower), "on", property(lambda self: True), raising=False)
    research.sightings.begin("Berlin", False)
    research.scholar.online = True
    research.ambient.where = Where("Berlin", 52.52, 13.40, "DE")
    monkeypatch.setattr(lines, "find", lambda ref, kind, at: lines.Line(ref, "Hauptbahnhof", "Warschauer Str.", "Berliner Verkehrsbetriebe",
                                                                       (lines.Stop("Hauptbahnhof", 52.52, 13.37), lines.Stop("Warschauer Str.", 52.50, 13.45))))
    monkeypatch.setattr(research.scholar.lookup, "about", lambda name, sort="", news=True: SimpleNamespace(line="It runs Berlin's trams and buses.", facts={}))
    one.on = True
    one._timer.stop()
    yield one
    one.on = False
    research.sightings.end()


def seen(scan, number, words, colour, size=(300, 600), **known):
    album, picture = scan.hud.research.sightings.album, np.full((*size, 3), 90, np.uint8)
    album.vehicle(number, words, colour, picture, time.monotonic(), float(size[0] * size[1]))
    one = album.of(f"v{number}")
    for name, value in known.items():
        setattr(one, name, value)
    return one


def states(scan):
    return {step["id"]: step["state"] for step in scan.steps()}


def test_a_tram_is_scanned_from_its_line_to_where_it_runs(app, helper, scan):  # noqa: F811
    one = seen(scan, 1, "yellow tram", "yellow")
    scan._look()
    assert scan.one is one and states(scan) == {"scan": "doing", "marks": "doing", "line": "todo"}
    one.written, one.done = {"Line": "M10", "Vehicle number": "9068", "Written on it": "BVG"}, True
    scan._look()
    assert until(app, lambda: scan._firms and scan._lines)
    scan._look()
    assert set(states(scan).values()) == {"done"} and {"scan", "marks", "says", "line", "firm"} == set(states(scan))
    assert until(app, lambda: {"steps", "line", "do"} <= set(helper.manager.stories[scan.story_id()].frames))
    helper.hear("where does that tram go?", typed=True)
    assert until(app, lambda: any("Line M10 runs from Hauptbahnhof to Warschauer Str." in said for said in helper.said)), helper.said


def test_a_map_that_does_not_answer_is_not_taken_for_one_that_knows_no_such_line(app, scan, monkeypatch):  # noqa: F811
    def broken(ref, kind, at):
        raise OSError("no answer")
    monkeypatch.setattr(lines, "find", broken)
    seen(scan, 1, "yellow tram", "yellow", written={"Line": "M10"}, done=True)
    scan._look()
    assert until(app, lambda: scan._silent) and not scan._lines
    assert {s["id"]: s.get("output") for s in scan.steps()}["line"] == "the open map does not answer"


def test_a_car_shows_its_make_and_never_its_plate(app, helper, scan, monkeypatch):  # noqa: F811
    one = seen(scan, 2, "grey car", "grey", size=(200, 330))
    scan._look()
    assert scan.one is None                     # a small one that nobody points at, and of which nothing is known, is not worth the card
    one.name, one.done, one.rows = "Volkswagen Golf", True, {"Plate": "Germany", "What it is": "A small family car", "Made by": "Volkswagen"}
    scan._look()
    steps = {step["id"]: step.get("output", "") for step in scan.steps()}
    assert scan.one is one and steps["model"] == "Volkswagen Golf" and steps["plate"] == "from Germany. I don't look plates up" and "Made by: Volkswagen" in steps["facts"]
    opened = []
    monkeypatch.setattr(helper.guide, "_open", opened.extend)
    assert scan.pressed({"type": "USER_ACTION", "action_id": "sale"}) and opened == ["https://www.google.com/search?q=Volkswagen+Golf+for+sale"]
    helper.hear("scan that car", typed=True)
    assert until(app, lambda: any("Volkswagen Golf" in said for said in helper.said))


def test_whose_a_ship_is_is_read_off_it_and_a_word_that_is_no_company_is_dropped(app, scan, monkeypatch):  # noqa: F811
    lookup = scan.hud.research.scholar.lookup
    monkeypatch.setattr(lookup, "about", lambda name, sort="", news=True: SimpleNamespace(line="A Finnish shipping company." if name == "Viking Line" else "A 1987 film.", facts={}))
    one = seen(scan, 5, "red boat", "red", written={"Written on it": "VIKING LINE"}, done=True)
    scan.hud.research.follower.tracker.locked = 5
    scan._look()
    assert until(app, lambda: "Viking Line" in scan._firms)
    assert {s["id"]: s.get("output") for s in scan.steps()}["firm"] == "Viking Line: A Finnish shipping company."
    one.written = {"Written on it": "SUNSET"}
    scan._look()
    assert until(app, lambda: "Sunset" in scan._firms) and "firm" not in states(scan)


def test_what_her_closer_look_found_goes_into_the_card_and_no_second_window_stands(helper, scan):
    one = seen(scan, 2, "grey car", "grey", name="Volkswagen Golf", done=True)
    look = SimpleNamespace(track=2, state="ready", rows={"Colour": "grey", "In short": "A small family car"}, deeper={"Built": "2008 to 2012"}, sort="car", links=[("For sale", "https://example.org/golf")])
    monkey = helper.research.scholar
    before, monkey.standing = monkey.standing, look
    try:
        scan.one = one
        facts = {s["id"]: s.get("output") for s in scan.steps()}["facts"]
        assert facts == "A small family car. Built: 2008 to 2012" and scan._links() == {"link0": ("For sale", "https://example.org/golf")}
    finally:
        monkey.standing = before
    assert helper.research._scanned("car") and not helper.research._scanned("dog") and not helper.research._scanned("airplane")


def test_an_old_engine_is_told_of_as_what_it_is_and_takes_the_card_from_a_parked_car(app, scan, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scan.hud.research.scholar.lookup, "about", lambda name, sort="", news=True: SimpleNamespace(line="An engine that runs on steam.", facts={"Invented": "1804"}))
    car = seen(scan, 1, "grey car", "grey", done=True)
    scan._look()
    assert scan.one is car
    engine = seen(scan, 2, "black train", "black", name="steam locomotive", done=True)
    scan._since -= 60
    scan._look()
    assert scan.one is engine and until(app, lambda: scan._sorts)
    steps = {s["id"]: s.get("output", "") for s in scan.steps()}
    assert steps["sort"] == "steam locomotive" and steps["facts"] == "An engine that runs on steam. Invented: 1804" and "marks" not in steps and "line" not in steps


def test_the_vehicle_under_the_pointer_has_the_card_before_the_lock(scan, monkeypatch):
    seen(scan, 1, "yellow tram", "yellow", written={"Line": "M10"}, done=True)
    car = seen(scan, 2, "grey car", "grey", size=(60, 90))
    follower = scan.hud.research.follower
    monkeypatch.setattr(follower, "_pointer", lambda: (50, 50, 0.0))
    monkeypatch.setattr(follower, "area", (0, 0, 800, 600))
    monkeypatch.setattr(follower, "covered", lambda x, y: False)
    monkeypatch.setattr(follower, "_scale", 1.0)
    monkeypatch.setattr(follower.tracker, "tracks", follower.tracker.tracks, raising=False)
    monkeypatch.setattr(type(follower.tracker), "shown", property(lambda self: [SimpleNamespace(number=2, lost=False, box=(0, 0, 100, 100))]), raising=False)
    scan._look()
    assert scan.one is car


def test_one_card_at_a_time_and_what_is_locked_on_to_comes_first(app, helper, scan):  # noqa: F811
    tram = seen(scan, 1, "yellow tram", "yellow", written={"Line": "M10"}, done=True)
    van = seen(scan, 3, "white van", "white", size=(60, 90))
    scan._look()
    assert scan.one is tram
    helper.research.follower.tracker.locked = 3
    first = scan.story_id()
    scan._look()
    assert scan.story_id() != first and until(app, lambda: first not in helper.manager.stories or helper.manager.stories[first].state != "open")
    assert scan.one is van and states(scan)["model"] == "doing"
    van.done = True
    assert "can't tell which one" in {s["id"]: s.get("output", "") for s in scan.steps()}["model"]
    helper.research.follower.tracker.locked = None
    assert until(app, lambda: scan.story_id() in helper.manager.stories)
    scan._shown_at -= 5
    helper.manager.stories[scan.story_id()].state = "closed"        # the person closed it: it stays away
    scan._look()
    assert scan.one is None and id(van) in scan._closed


def test_aircraft_keep_the_trace_of_their_own(scan):
    seen(scan, 4, "white airplane", "white")
    scan._look()
    assert scan.one is None and not scan._known()


def test_the_kind_that_was_named_is_the_one_that_is_scanned(helper, scan):
    seen(scan, 1, "yellow tram", "yellow")
    van = seen(scan, 3, "white van", "white")
    assert scan.obey(helper.features.understand("scan that van"), True) and scan.one is van


def test_the_orders_are_heard_as_the_scans(helper, scan):
    seen(scan, 1, "yellow tram", "yellow")
    seen(scan, 4, "white airplane", "white")
    helper.features["trace"].on = True
    for text, name in (("scan that tram", "vehicle.scan"), ("research this car", "vehicle.scan"), ("where does that bus go", "vehicle.goes"), ("scan that plane", "trace.where")):
        order = helper.features.understand(text)
        assert order is not None and order.name == name, (text, order)


def test_what_stands_on_the_scanned_vehicle_is_read_again_as_it_turns(scan, monkeypatch):
    """A tram shows its line only from the front. The first look at it was from the side."""
    sightings = scan.hud.research.sightings
    one = seen(scan, 5, "red tram", "red", done=True)
    monkeypatch.setattr(type(sightings.research.abilities), "has", lambda self, key: key == "reader", raising=False)
    monkeypatch.setattr(sightings, "_read_view", lambda one, view, fine: [SimpleNamespace(text="22", score=0.99, x=10, y=10, w=40, h=30, size=(40, 30), box=(10, 10, 40, 30))])
    scan._look()
    assert sightings.scanning == "v5"
    track = SimpleNamespace(number=5, name="tram", box=(10, 10, 500, 260), colour="red")
    for n in range(5):
        sightings.passes(track, np.full((400, 700, 3), 90, np.uint8), 1.0, 1000.0 + 2 * n, "red tram")
        sightings._read_again()
    assert one.written.get("Line") == "22"
    sightings._again["v5"] = (99, 0.0)
    sightings.passes(track, np.full((400, 700, 3), 90, np.uint8), 1.0, 1050.0, "red tram")
    monkeypatch.setattr(sightings, "_read_view", lambda *given: pytest.fail("it is not read for ever"))
    sightings._read_again()


def sight(*names):
    from aurelia.mind.eyes import Guess, Sight
    return Sight(tuple(Guess(name, sort, score) for name, sort, score in names))


def judged(kind, *names):
    from aurelia.mind import vehicles
    eyes = SimpleNamespace(numbers=lambda picture: np.ones(4, np.float32), judge=lambda numbers, most=5, began=None: sight(*names))
    return vehicles.judge(eyes, [np.random.default_rng(1).integers(0, 255, (300, 400, 3), np.uint8)], kind)


def test_an_old_open_car_is_no_motorcycle_and_a_steam_engine_no_plain_train():
    old = judged("motorcycle", ("race car", "vehicle", 0.118), ("rally car", "car", 0.117), ("vintage car", "car", 0.111), ("coupe", "car", 0.106))
    assert old.kind == "car" and old.seen.best.name == "vintage car"
    assert judged("motorcycle", ("motorcycle", "vehicle", 0.13), ("vintage car", "car", 0.10)).kind == "motorcycle"
    assert judged("truck", ("semi-trailer truck", "vehicle", 0.123), ("sedan", "car", 0.110)).kind == "truck"
    steam = judged("train", ("train", "vehicle", 0.119), ("steam locomotive", "vehicle", 0.116), ("subway train", "vehicle", 0.085))
    assert steam.kind == "train" and steam.seen.best.name == "steam locomotive"
    assert judged("train", ("train", "vehicle", 0.130), ("steam locomotive", "vehicle", 0.110)).seen.best.name == "train"


def test_a_vehicle_that_stands_there_keeps_its_card(scan):
    """Its views were good enough, so none was taken any more, and after 25 s it was held to be gone."""
    sightings = scan.hud.research.sightings
    one = seen(scan, 6, "red tram", "red", done=True)
    began = one.last
    track = SimpleNamespace(number=6, name="tram", box=(10, 10, 500, 260), colour="red")
    for n in range(8):
        sightings.passes(track, np.full((400, 700, 3), 90, np.uint8), 1.0, began + 10 * n, "red tram")
    assert one.last == began + 70


def test_a_card_held_back_was_not_closed_by_the_person(app, helper, scan):  # noqa: F811
    """With seven stories open the card was held back, that was taken for a closed one, and the car never had a card again."""
    from aurelia.spatial.storyteller import Story
    for n in range(8):
        helper.manager.handle(_small(Story, n))
    one = seen(scan, 1, "red tram", "red")
    scan._look()
    until(app, lambda: scan.story_id() in helper.manager.stories)
    assert helper.manager.stories[scan.story_id()].state == "open"
    helper.manager.stories[scan.story_id()].state = "held"
    scan._shown_at -= 5
    scan._look()
    assert scan.one is one and not scan._closed


def _small(Story, n):  # noqa: N803
    story = Story(f"other-{n}", f"Other {n}", ttl_seconds=600)
    story.card("steps", "steps", "OTHER", {"steps": [{"id": "a", "title": "A", "state": "done"}]})
    return story.build()


def test_a_ship_that_comes_back_under_another_number_keeps_its_card(scan):
    sightings = scan.hud.research.sightings
    one, picture = seen(scan, 6, "grey cruise ship", "grey", done=True), np.full((400, 700, 3), 90, np.uint8)
    track = lambda number, name, box: SimpleNamespace(number=number, name=name, box=box, colour="grey")      # noqa: E731
    now = one.last
    scan.hud.research.follower._moved = time.monotonic() + 60       # the video plays
    sightings.passes(track(6, "boat", (10, 10, 500, 260)), picture, 1.0, now, "grey boat")
    sightings.passes(track(9, "boat", (14, 12, 498, 258)), picture, 1.0, now + 0.5, "grey boat")
    assert sightings.album.of("v9") is one
    sightings.passes(track(11, "boat", (300, 100, 90, 60)), picture, 1.0, now + 0.8, "white boat")
    assert sightings.album.of("v11") is not one
    sightings.passes(track(12, "boat", (14, 12, 498, 258)), picture, 1.0, now + 9.0, "red boat")       # the video moves: another by now
    assert sightings.album.of("v12") is not one
    scan.hud.research.follower._moved = 0.0                         # it is halted: the ship lies there, whatever it is called
    sightings.passes(track(13, "truck", (14, 12, 498, 258)), picture, 1.0, now + 9.0, "red truck")
    assert sightings.album.of("v13") is sightings.album.of("v12")


def test_what_the_desktop_and_her_own_windows_say_stands_on_no_train(scan):
    research = scan.hud.research
    research.ambient.title = "Steam locomotive arriving at the station"
    for text in ("QSearch", "Q Search", "12/31/2026", "11:36 PM", "IN THIS VIDEO", "locomotive arriving a", "ANAL", "IALYZING", "In English, or what i", "[vio] grey crunse sr VIKING L"):
        assert research.is_hers(SimpleNamespace(text=text)), text
    for text in ("MOGIANA", "VIKING LINE", "761", "7094", "Research Vessel", "locomotive", "ANALOG PHOTO", "English Tea Room"):
        assert not research.is_hers(SimpleNamespace(text=text)), text


def test_the_gap_in_a_ships_name_that_was_missed():
    from aurelia.mind.lettering import apart
    assert apart("VIKINGLINE") == "VIKING LINE" and apart("AIRLINES") == "AIRLINES" and apart("MOGIANA") == "MOGIANA"


def test_a_locked_vehicle_the_finder_lost_keeps_its_card(scan, monkeypatch):
    """It was dropped as gone and chosen again as locked, every second: the card began anew a hundred times."""
    one = seen(scan, 1, "grey car", "grey")
    scan.hud.research.follower.tracker.locked = 1
    try:
        scan._look()
        turn = scan._turn
        one.last -= 60
        for _ in range(4):
            scan._look()
        assert scan.one is one and scan._turn == turn
        other = seen(scan, 2, "red car", "red")             # the pointer comes to rest on another
        monkeypatch.setattr(scan, "_under_pointer", lambda: other)
        scan._look()
        assert scan.one is one
        scan._rests_from -= 2
        scan._look()
        assert scan.one is other
    finally:
        scan.hud.research.follower.tracker.locked = None


def test_a_tag_at_the_edge_of_a_view_is_taken_out_and_ends_nothing(scan, monkeypatch):
    sightings, follower = scan.hud.research.sightings, scan.hud.research.follower
    monkeypatch.setattr(follower, "area", (0, 0, 700, 400), raising=False)
    monkeypatch.setattr(type(follower), "unseen", None, raising=False)
    for tag in ((10, 80, 60, 20), (10, 0, 60, 20), (0, 0, 200, 96), (10, 95, 60, 20), (10, 300, 60, 20)):
        monkeypatch.setattr(follower, "tags_lately", lambda taken=None, tag=tag: [tag])
        view = np.full((96, 200, 3), 90, np.uint8)
        sightings._without_tags(view, 0, 0, 1.0)
        assert view.shape == (96, 200, 3)


def test_an_awning_taken_for_a_truck_loses_its_card_its_window_and_its_box(app, helper, scan, monkeypatch):  # noqa: F811
    from aurelia.hud import sightings as module
    research = helper.research
    one, gone = seen(scan, 4, "red truck", "red"), []
    scan._look()
    assert scan.one is one
    monkeypatch.setattr(module.sight, "ready", lambda: True)
    monkeypatch.setattr(module.vehicles, "judge", lambda *a, **k: (SimpleNamespace(best=None, chance=50, sure="no"), "truck", False))
    monkeypatch.setattr(helper, "_back", SimpleNamespace(emit=gone.append))
    monkeypatch.setattr(research, "by_herself", 4)
    monkeypatch.setattr(research.scholar, "standing", SimpleNamespace(track=4, story="aurelia-video-track-9"))
    research.sightings._vehicle(one)
    assert one.nothing and research.follower.denied == {4} and gone == ["aurelia-video-track-9"]
    awning, real = (SimpleNamespace(number=n, name="Truck", names={}, score=0.9, box=(0, 0, 300, 300), stays=True) for n in (4, 5))
    assert research.follower._doubts(awning) and not research.follower._doubts(real)
    scan._look()
    assert scan.one is None
