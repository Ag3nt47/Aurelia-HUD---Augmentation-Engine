"""Vehicles and aircraft that come by in a video: what stands in the list "Seen on the way", and on the tag over the video."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.hud import sightings as module
from aurelia.mind import tails
from aurelia.mind.eyes import Guess
from aurelia.mind.lookup import Found
from aurelia.mind.nets import Written
from aurelia.mind.tracks import Track
from test_hud_assistant import app, helper  # noqa: F401 - fixtures
from test_mind_passing import CLEAR, Eyes, g


@pytest.fixture
def work(app, helper, monkeypatch):  # noqa: F811
    monkeypatch.setattr(module.sight, "ready", lambda: True)
    research = helper.research
    research.abilities = SimpleNamespace(has=lambda key: key == "reader", want=lambda *a, **k: False, getting={})
    research.scholar.online = False
    return research.sightings


def comes_by(work, kind, number=7, colour="red"):
    track = Track(number, (10, 10, 200, 150), time.monotonic(), score=0.9, hits=5, since=time.monotonic() - 5)
    track.names[kind], track.colours[colour] = 3, 3
    work.research.follower.tracker.tracks = [track]
    for n in range(3):
        work.passes(track, CLEAR, 1.0, time.monotonic() + n, f"{colour} {kind.lower()}")
    return track, work.album.of(f"v{number}")


def test_a_tram_that_was_taken_for_a_bus_is_a_tram_in_the_list_and_over_the_video(work):
    follower = work.research.follower
    track, one = comes_by(work, "Bus")
    follower._met.add(7)
    follower.counted["Bus"] = 1
    follower._names[7] = ("double-decker bus", 90, 500.0, 1)            # a quick look at one blurred picture
    work.research.eyes = Eyes([g("tram", 0.15), g("city bus", 0.12)])
    work._finish(one)
    assert one.title == "red tram" and follower.words(track) == "red tram" and dict(follower.counted) == {"Tram": 1}
    assert work._row(one).name == "Red tram"


def test_what_the_person_said_goes_before_her_own_look(work):
    follower = work.research.follower
    track, one = comes_by(work, "Bus")
    follower.corrected(7, "bus", "trolleybus", 90)
    follower.settled(7, "tram", 90)
    assert follower.words(track) == "red trolleybus"


def test_a_sun_shade_does_not_stand_in_the_list(work):
    _, one = comes_by(work, "Bus")
    work.research.eyes = Eyes([g("cafe", 0.13, "place"), g("city bus", 0.09)])
    work._finish(one)
    assert one.nothing and one.done


def test_an_airliner_is_read_looked_up_and_called_by_its_type(work, monkeypatch):
    research = work.research
    track, one = comes_by(work, "Airplane", colour="white")
    research.eyes = Eyes([Guess("airliner", "vehicle", 0.15)])
    monkeypatch.setattr(module.tails, "read", lambda nets, views, sharpener: tails.Painted("G-ABCD", "", "British Airways", views[0]))
    research.scholar.online = True
    asked = []
    research.scholar.lookup.aircraft = lambda number: (asked.append(number), Found(number, "aircraft", f"Airbus A320 {number}", facts={"Number": number, "Type": "Airbus A320", "Owner": "British Airways", "Now": "on the ground"}))[1]
    work._finish(one)
    assert one.title == "British Airways airliner" and module.vehicle_line(one) == "G-ABCD"
    number = work.album.known("aircraft number")[0]
    work._finish(number)
    assert asked == ["G-ABCD"] and module.vehicle_line(one) == "G-ABCD · British Airways" and one.title == "British Airways Airbus A320" and research.follower.words(track) == "white Airbus A320"
    row = work._row(number)
    assert (row.mark, row.name) == ("✈", "G-ABCD") and row.line == "Airbus A320 · British Airways · on the ground"


def test_a_private_owner_is_never_named(work):
    """The look-up gives the type alone, and that is all that is shown."""
    from aurelia.mind.lookup import PRIVATE
    research = work.research
    research.scholar.online = True

    def web(url, *a, **k):
        if "adsbdb" in url:
            return {"response": {"aircraft": {"registered_owner": "A. Person", "manufacturer": "Cessna", "type": "172", "registered_owner_country_name": "Germany"}}}
        raise OSError
    research.scholar.lookup._web = web
    research.scholar.lookup.kept = lambda *a, **k: None
    one = work.album.callsign("D-ABCD", "tailD-ABCD", CLEAR, time.monotonic(), 1.0)
    work._finish(one)
    assert one.rows["Owner"] == PRIVATE and "Person" not in repr(one) + work._row(one).line and work._row(one).line == "Cessna 172 · privately owned"


def test_lettering_on_an_aircraft_is_no_sign(work):
    comes_by(work, "Airplane")
    work.read([Written("Harbour Cafe", 0.95, (100, 60), (90, 16), 0.0)], {}, CLEAR, time.monotonic())
    assert not work.album.known("sign")
    work.read([Written("Harbour Cafe", 0.95, (280, 220), (60, 16), 0.0)], {}, CLEAR, time.monotonic())
    assert [one.text for one in work.album.known("sign")] == ["Harbour Cafe"]


def test_a_plate_is_shown_beside_its_car_and_goes_into_no_file(work, monkeypatch):
    research, kept = work.research, []
    research.abilities.has = lambda key: True
    research.record.add = lambda what, **more: kept.append((what, more))
    _, one = comes_by(work, "Car", colour="grey")
    research.eyes = Eyes([Guess("station wagon", "car", 0.14)])
    research.nets = SimpleNamespace(plates=lambda picture, least=0.3: [(40, 40, 120, 30, 0.9)], line=lambda strip, turned=True, letters="": ("XX00XXX", 0.99))
    work._finish(one)
    assert one.title == "grey station wagon" and work._row(one).line == "Plate: United Kingdom"
    follower, number = research.follower, int(next(iter(one.keys))[1:])
    follower._plate_said = {number: {"XX00XXX": [0.99]}}
    follower.plate_lands, follower.plate_views = {number: "United Kingdom"}, {number: np.full((20, 90, 3), 200, np.uint8)}
    row = work._row(one)
    assert row.line == "Plate XX00XXX · United Kingdom" and row.name == "Grey station wagon"
    assert "XX00" not in repr(kept) + repr(one) + repr(module.rows_of(one))            # not in the record, and not in a window that may be kept


@pytest.mark.parametrize("owner, now, followed", [("Lufthansa", "over Leipzig", True), ("privately owned", "not followed: it belongs to a person", False),
                                                  ("held by a company", "not followed", False), ("Lufthansa", "its owner asked not to be shown", False)])
def test_only_an_aircraft_that_may_be_followed_is_asked_for_at_the_globe(work, owner, now, followed):
    asked, research = [], work.research
    research.scholar.online = True
    research.scholar.lookup = SimpleNamespace(aircraft=lambda number: SimpleNamespace(facts={"Type": "Airbus A300", "Owner": owner, "Now": now}, code="3c0001", spots=[]))
    research.proof.earth.aircraft = lambda code, at=None: asked.append(code) or ("9,000 m up", (51.4, 12.2), "http://localhost:4173/x")
    one = work.album.callsign("D-AEAA", "tail", np.zeros((40, 90, 3), np.uint8), 1.0, 1.0)
    work._callsign(one)
    assert asked == (["3c0001"] if followed else [])
    assert (one.spot, one.globe) == (((51.4, 12.2), "http://localhost:4173/x") if followed else (None, "")) and ("God's Eye View" in one.rows) == followed


def test_what_the_quick_look_missed_is_found_in_the_kept_picture(app, work, monkeypatch):
    """And what was hers or the browser's when the picture was taken is no sign later either."""
    from aurelia.mind.nets import Written
    from test_hud_follow import until
    research, asked = work.research, []

    def pieces(nets, picture, letters, go_on, only=None):
        asked.append(picture.shape)
        yield [Written("O PIANO", 0.95, (400.0, 200.0), (180.0, 40.0), 0.0), Written("Her own card", 0.95, (900.0, 600.0), (180.0, 40.0), 0.0)]
    monkeypatch.setattr(module.closer, "pieces", pieces)
    research.nets = SimpleNamespace(threads=1, line=lambda *_, **__: ("", 0.0), writing=lambda *_, **__: [])
    picture = np.random.default_rng(1).integers(0, 255, (720, 1280, 3), np.uint8)
    work.begin("a street", False)
    try:
        work.read([], {}, picture, time.monotonic(), theirs=lambda one: "card" in one.text)
        assert work.to_read == 0 and not asked          # the moment is not over yet
        work.moments.settle()
        assert until(app, lambda: any(one.text == "O PIANO" for one in work.album.known("sign")), 5.0)
        assert asked == [(720, 1280, 3)] and not any("card" in one.text for one in work.album.known("sign"))
        assert until(app, lambda: work.to_read == 0, 3.0)
        work.read([], {}, picture[::-1].copy(), time.monotonic(), keep=False)      # another program's window lies over the video
        work.moments.settle()
        assert work.to_read == 0
    finally:
        work.end()


def test_the_close_look_waits_for_room_and_goes_on_after_the_video(app, work, monkeypatch):
    from aurelia.mind.nets import Written
    from test_hud_follow import until
    use, parts = [0.95], []

    def pieces(nets, picture, letters, go_on, only=None):
        if go_on():
            parts.append(1)
            yield [Written("O PIANO", 0.95, (400.0, 200.0), (180.0, 40.0), 0.0)]
    monkeypatch.setattr(module.closer, "pieces", pieces)
    monkeypatch.setattr(module.quiet, "busy", lambda *_: use[0])
    said = []
    monkeypatch.setattr(work.host, "say", lambda text, *a, **k: said.append(text))
    work.research.nets = SimpleNamespace(threads=1, line=lambda *_, **__: ("", 0.0), writing=lambda *_, **__: [])
    work.begin("a street", False)
    work.read([], {}, np.random.default_rng(1).integers(0, 255, (720, 1280, 3), np.uint8), time.monotonic())
    work.end()                                          # the video is over before the moment was
    assert until(app, lambda: work.closely_now, 3.0)
    until(app, lambda: False, 0.8)
    assert not parts and work.to_read == 1              # everything is busy: she waits, and knows what is left
    work.tell()
    assert "1 picture to go through" in said[-1]
    use[0] = 0.2
    assert until(app, lambda: any(one.text == "O PIANO" for one in work.album.known("sign")), 4.0)
    assert until(app, lambda: work.to_read == 0, 3.0)
    work.tell()
    assert said[-1] == "1 sign."


def test_how_busy_the_processor_is():
    from aurelia import quiet
    assert 0.0 <= quiet.busy(0.05) <= 1.0


@pytest.mark.parametrize("said", ["what signs did you see", "which signs have you read so far?", "show me all the signs", "how many signs did you catch in this video", "did you miss any signs"])
def test_she_is_asked_for_the_signs(said):
    from aurelia.mind.commands import understand
    assert understand(said).name == "signs_seen"


def test_two_pictures_are_read_side_by_side_only_while_nothing_plays(app, work, monkeypatch):
    import threading
    from test_hud_follow import until
    at_once, most, lock = [0], [0], threading.Lock()

    def pieces(nets, picture, letters, go_on, only=None):
        with lock:
            at_once[0] += 1
            most[0] = max(most[0], at_once[0])
        time.sleep(0.25)
        with lock:
            at_once[0] -= 1
        yield []
    monkeypatch.setattr(module.closer, "pieces", pieces)
    monkeypatch.setattr(module.os, "cpu_count", lambda: 4)
    monkeypatch.setattr(module.quiet, "busy", lambda *_: 0.1)
    calm = [False]
    monkeypatch.setattr(work, "_calm", lambda: calm[0])
    work.research.nets = SimpleNamespace(threads=1, line=lambda *_, **__: ("", 0.0), writing=lambda *_, **__: [])
    rng = np.random.default_rng(1)

    def keep(count):
        for _ in range(count):
            work.read([], {}, rng.integers(0, 255, (360, 640, 3), np.uint8), time.monotonic())
            work.moments.settle()
    work.begin("a street", False)
    try:
        keep(3)
        assert until(app, lambda: work.to_read == 0, 6.0) and most[0] == 1       # it plays
        calm[0] = True
        keep(6)
        assert until(app, lambda: work.to_read == 0, 8.0) and most[0] == 2       # it is paused
    finally:
        work.end()


def test_a_paused_video_leaves_room_for_two_behind_and_a_playing_one_for_one():
    import threading
    from aurelia.quiet import Turns
    turns, inside, go = Turns(4), [], threading.Event()
    turns.beside_video(True)

    def one():
        with turns.turn(False):
            inside.append(1)
            go.wait(5)
    paused = [False]
    turns.halted = lambda: paused[0]
    threads = [threading.Thread(target=one, daemon=True) for _ in range(2)]
    [t.start() for t in threads]
    time.sleep(0.3)
    assert len(inside) == 1
    paused[0] = True
    late = threading.Thread(target=one, daemon=True)
    late.start()
    time.sleep(0.3)
    assert len(inside) == 2
    go.set()
    [t.join(5) for t in (*threads, late)]


def test_where_lettering_stands_is_looked_for_before_the_rest_of_what_waits():
    import threading
    from aurelia.quiet import Turns
    turns, order, go = Turns(4), [], threading.Event()
    turns.beside_video(True)

    def holds():
        with turns.turn(False):
            go.wait(5)

    def names():
        with turns.turn(False):
            order.append("name")

    def spots():
        with turns.ahead():
            order.append("spot")
            with turns.turn(True):                  # a line read within it is part of the same turn
                order.append("line")
    threads = []
    for one in (holds, names, spots):
        threads.append(threading.Thread(target=one, daemon=True))
        threads[-1].start()
        time.sleep(0.15)
    assert order == []
    go.set()
    [t.join(5) for t in threads]
    assert order == ["spot", "line", "name"] and turns._ahead == 0 and turns._busy == {True: 0, False: 0}
