"""Trips: the order of the places, how one gets there, what does not fit, and the pages to book it."""

from datetime import datetime
from urllib.parse import parse_qs, urlparse

import pytest

from aurelia.mind.agenda import Agenda
from aurelia.mind.braid import Braid
from aurelia.mind.commands import understand
from aurelia.mind.foresight import Foresight
from aurelia.mind.places import look_up
from aurelia.mind.trip import leg_between, plan_trip, search_page
from aurelia.mind.workspace import Shelf, Workspaces
from aurelia.spatial.schema import accept

JAPAN = """The flight to Tokyo is on 6 January at 6pm.
Dinner with Aiko is in Kyoto on {day} January at 8pm.
Train tickets: https://example.com/kyoto-train
Hotel budget: $1,200. https://example.com/kyoto-hotel"""
FRANCE = """Flight to Paris is on 3 March at 9am.
Meeting with Ana in Paris on 4 March at 10am.
Train to Lyon is on 5 March at 2pm.
Conference in Lyon on 6 March."""


def known(text):
    agenda, shelf = Agenda(clock_now=lambda: datetime(2026, 12, 25, 20).astimezone()), Shelf()
    agenda.see(text, "trip.txt")
    shelf.put("trip.txt", text)
    return agenda, shelf


def test_a_flight_that_lands_after_the_dinner_is_noticed_and_mended():
    trip = plan_trip("Kyoto trip", *known(JAPAN.format(day=7)), look_up("Boston, Massachusetts"))
    assert [stop.place.short for stop in trip.stops] == ["Tokyo", "Kyoto"] and [leg.mode for leg in trip.legs] == ["flight", "train"]
    assert trip.legs[0].lands == datetime(2027, 1, 7, 21, 0)        # 13 hours, and Tokyo is 14 ahead
    clash, = trip.clashes
    assert "about 21:00 on 7 January" in clash.text and "dinner with Aiko in Kyoto is at 20:00" in clash.text and clash.fix == "Leaving on 5 January instead would fit."
    assert trip.pages["hotels"].what == "https://example.com/kyoto-hotel" and trip.pages["trains"].why == "trip.txt" and trip.pages["flights"].why == "a search"
    assert not plan_trip("Japan", *known(JAPAN.format(day=8)), look_up("Boston, Massachusetts")).clashes


def test_the_days_are_in_order_and_nights_are_counted():
    trip = plan_trip("trip to France", *known(FRANCE), look_up("London"))
    assert trip.title == "Trip to France" and [(s.place.short, s.nights) for s in trip.stops] == [("Paris", 2), ("Lyon", 2)]
    kinds = [kind for _, _, kind in trip.days()]
    assert kinds[:2] == ["leg", "leg"] and kinds.count("night") == 2 and not trip.clashes
    stay = parse_qs(urlparse(trip.pages["hotels"].what).query)
    assert stay["ss"] == ["Paris, France"] and stay["checkin"] == ["2027-03-03"] and stay["checkout"] == ["2027-03-05"]


def test_without_dates_or_a_place():
    agenda, shelf = known("Nothing here.")
    trip = plan_trip("trip to Lisbon", agenda, shelf, look_up("Boston, Massachusetts"))
    assert trip.first is None and list(trip.pages) == ["flights", "hotels"] and "checkin" not in trip.pages["hotels"].what
    assert plan_trip("dinner", agenda, shelf) is None and plan_trip("", agenda, shelf) is None
    assert leg_between(look_up("Paris"), look_up("London")).mode == "train"
    assert urlparse(search_page("trains", look_up("Tokyo"), look_up("Kyoto"))).hostname == "www.google.com"


@pytest.mark.parametrize("day", [7, 8])
def test_the_scene_is_one_the_hud_takes(day):
    agenda, shelf = known(JAPAN.format(day=day))
    foresight = Foresight(Braid(), agenda, Workspaces())
    foresight.shelf, foresight.atlas.home = shelf, look_up("Boston, Massachusetts")
    showing = foresight.trip("my Kyoto trip")
    assert accept(showing.scene)
    assert any("does not fit" in line for line in showing.said) == (day == 7)
    assert {window["id"] for window in showing.scene["windows"]} == {"plan", "map", "do"}


@pytest.mark.parametrize("text, name", [
    ("plan my Kyoto trip", "trip"), ("build an itinerary for Japan", "trip"), ("plan a trip to Lisbon and Porto and open the hotel page", "trip"),
    ("open the hotel page", "pages"), ("open the train tickets", "pages"), ("find flights to Lisbon", "pages"), ("open the hotel and train pages", "pages"),
    ("show me the flight from JFK to Heathrow", "route"), ("get me ready for the Kyoto trip", "prepare")])
def test_how_it_is_asked_for(text, name):
    assert understand(text).name == name


def test_other_plans_are_no_trips():
    for text in ("make a plan for the sprint", "open the training plan", "build the project", "create a visitor counter in python"):
        order = understand(text)
        assert order is None or order.name not in ("trip", "pages"), text


def test_where_no_train_runs_it_is_a_drive():
    arusha, park = look_up("Arusha"), look_up("Serengeti National Park")
    leg = leg_between(arusha, park)
    assert leg.mode == "drive" and 4 <= leg.hours <= 8 and leg.line.startswith("Drive Arusha")
    assert "travelmode=driving" in search_page("roads", arusha, park)
