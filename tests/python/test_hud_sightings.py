"""Vehicles and aircraft that come by in a video: what stands in the list "Seen on the way", and on the tag over the video."""

import time
from types import SimpleNamespace

import pytest

from aurelia.hud import sightings as module
from aurelia.mind import tails
from aurelia.mind.eyes import Guess
from aurelia.mind.lookup import Found
from aurelia.mind.nets import Written
from aurelia.mind.tracks import Track
from test_hud_assistant import app, helper  # noqa: F401 - fixtures
from test_mind_sightings import CLEAR, Eyes, g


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


def test_only_the_country_of_a_plate_is_told(work, monkeypatch):
    research, kept = work.research, []
    research.abilities.has = lambda key: True
    research.record.add = lambda what, **more: kept.append((what, more))
    _, one = comes_by(work, "Car", colour="grey")
    research.eyes = Eyes([Guess("station wagon", "car", 0.14)])
    research.nets = SimpleNamespace(plates=lambda picture, least=0.3: [(40, 40, 120, 30, 0.9)], line=lambda strip, turned=True: ("XX00XXX", 0.99))
    work._finish(one)
    assert one.title == "grey station wagon" and work._row(one).line == "Plate: United Kingdom"
    assert "XX00" not in repr(kept) + repr(one)
