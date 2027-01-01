"""A number on a car at a race. Every name here is made up."""

import json

import pytest

from aurelia.mind import intel, intel_races
from aurelia.mind.intel import Piece, Tools

TITLE = "Vintage car rally in Dornbrück, Austria - YouTube"


@pytest.fixture(autouse=True)
def fresh():
    intel_races.clear()


def piece(text, carrier=1, **more):
    return Piece(**{"key": f"t{carrier}", "text": text, "score": 0.97, "on": "car", "carrier": carrier, "title": TITLE, **more})


def page(title, text, **more):
    return {"title": title, "extract": text, "fullurl": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"), "index": 1, **more}


class Web:
    def __init__(self, *pages, site="", places=()):
        self.pages, self.site, self.places, self.asked = pages, site, list(places), []

    def __call__(self, address, params=None, **_):
        self.asked.append((address, json.dumps(params)))
        if "nominatim" in address:
            return self.places
        if "wikidata" in address:
            return {"entities": {params["ids"]: {"claims": {"P856": [{"rank": "normal", "mainsnak": {"datavalue": {"value": self.site}}}]}}}}
        return {"query": {"pages": list(self.pages)}}


def test_a_number_on_a_car_at_a_rally():
    found = intel_races.look(piece("36", carrier_is="Morgan Plus 4", beside=("ACME OILS",), town="Dornbrück", spot=(47.4, 9.7)), Tools(online=False))
    assert (found.what, found.name, found.sure, found.kept) == ("Race number", "36", True, True)
    assert found.rows == {"On": "Morgan Plus 4", "Event": "Vintage car rally", "Beside it": "ACME OILS"}
    assert found.spots == [{"lat": 47.4, "lon": 9.7, "label": "Dornbrück"}] and found.site == ""


def test_the_numbers_are_listed_with_their_cars():
    intel_races.look(piece("34", 1, carrier_is="Fiat Balilla"), Tools(online=False))
    intel_races.look(piece("9", 2), Tools(online=False))
    found = intel_races.look(piece("36", 3, carrier_is="MG PA"), Tools(online=False))
    assert intel_races.seen(TITLE) == [("9", ""), ("34", "Fiat Balilla"), ("36", "MG PA")]
    assert found.rows["Numbers so far"] == "9, 34, 36" and found.ties == ["34 on a Fiat Balilla"]


@pytest.mark.parametrize("more", [{"on": ""}, {"on": "bus"}, {"on": "tram"}, {"title": "A walk through the old town"}, {"title": "Election rally in the capital"}, {"plate": True}])
def test_a_house_a_line_a_car_in_a_street_and_a_plate_are_none(more):
    assert intel_races.look(piece("36", **more), Tools(online=False)) is None


@pytest.mark.parametrize("text", ["1936 2", "4711", "ACME OILS", "AB 123"])
def test_other_lettering_on_the_car_is_left_to_the_others(text):
    assert intel_races.look(piece(text), Tools(online=False)) is None


def test_no_title_but_three_cars_with_a_number_and_one_sponsor():
    numbers = [intel_races.look(piece(str(n), n, title="Sunday", beside=("ACME OILS",)), Tools(online=False)) for n in (11, 12, 14)]
    assert numbers[0] is None and numbers[1] is None and numbers[2].name == "14"
    assert all(intel_races.look(piece(str(n), n, title="Taxis"), Tools(online=False)) is None for n in (11, 12, 14, 15))


def test_the_speed_on_the_back_of_a_lorry():
    for n in range(4):
        assert intel_races.look(piece("80", n, on="truck", title="Autobahn", beside=("ACME OILS",)), Tools(online=False)) is None


def test_a_lost_figure_is_found_again():
    intel_races.look(piece("3", 5, score=0.7), Tools(online=False))
    intel_races.look(piece("32", 5), Tools(online=False))
    found = intel_races.look(piece("3", 5, score=0.9), Tools(online=False))
    assert found.name == "32" and not found.sure and intel_races.seen(TITLE) == [("32", "")]


def test_one_poor_reading_is_doubtful_and_not_on_the_list():
    assert not intel_races.look(piece("37", score=0.7), Tools(online=False)).sure
    assert intel_races.seen(TITLE) == []


def test_two_makes_for_one_number_are_none():
    intel_races.look(piece("36", 1, carrier_is="MG PA"), Tools(online=False))
    intel_races.look(piece("36", 2, carrier_is="Austin 7"), Tools(online=False))
    assert intel_races.seen(TITLE) == [("36", "")]


def test_neither_who_drives_nor_a_plate_is_shown():
    found = intel_races.look(piece("36", beside=("K. Muster", "Driver Max Muster", "QQ 1234", "QQQ", "5678", "ACME OILS")), Tools(online=False))
    assert found.rows["Beside it"] == "ACME OILS" and "Muster" not in str(found) and "5678" not in str(found)


def test_the_event_is_looked_up_once_and_has_its_site():
    web = Web(page("Herald Classic Car Rally", "The Herald Classic Car Rally is a yearly rally of old cars in Dornbrück. It began in 1968.", pageprops={"wikibase_item": "Q1"}, coordinates=[{"lat": 47.41, "lon": 9.74}]), site="https://rally.example")
    board = "The Herald Classic Car Rally 2013"
    found = intel_races.look(piece("36", beside=(board,), town="Dornbrück"), Tools(web=web))
    assert found.rows["Event"] == "Herald Classic Car Rally" and found.site == "https://rally.example" and found.line.startswith("The Herald Classic Car Rally is")
    assert found.spots[0]["lat"] == 47.41 and [label for label, _ in found.links] == ["Encyclopedia", "Map"]
    asked = len(web.asked)
    intel_races.look(piece("37", 2, beside=(board,), town="Dornbrück"), Tools(web=web))
    event = intel_races.look(piece(board, town="Dornbrück"), Tools(web=web))
    assert len(web.asked) == asked and event.what == "Event" and event.rows["Year"] == "2013" and event.rows["Numbers so far"] == "36, 37"
    assert not any("36" in params for _, params in web.asked)           # the event is asked for, and not the car


@pytest.mark.parametrize("pages", [
    [page("Dornbrück", "Dornbrück is a town where a vintage car rally is held.")],                                 # the town is not the event
    [page("Monte Alto Rally", "The Monte Alto Rally is a rally in Spain.")],                                       # a race somewhere else
    [page("Dornbrück Rally", "A rally in Dornbrück."), page("Dornbrück Grand Prix", "A car race in Dornbrück.")],  # two, and nothing says which
])
def test_another_page_is_not_told_as_the_event(pages):
    found = intel_races.look(piece("36", town="Dornbrück"), Tools(web=Web(*pages)))
    assert found.rows["Event"] == "Vintage car rally" and not found.line and not found.sources


def test_the_grounds_the_title_names_are_on_the_map():
    title = "Classic car race - Westfeld Stadium - Dornbrück"
    web = Web(places=[{"name": "Westfeld Stadium", "category": "leisure", "type": "stadium", "lat": "47.42", "lon": "9.71", "extratags": {"website": "https://westfeld.example"}}])
    found = intel_races.look(piece("36", title=title, country="AT", town="Dornbrück", spot=(47.4, 9.7)), Tools(web=web))
    assert found.spots == [{"lat": 47.42, "lon": 9.71, "label": "Westfeld Stadium"}]
    assert ("The grounds", "https://westfeld.example") in found.links and found.site == ""


def test_no_net_leaves_the_number():
    def web(*_, **__):
        raise OSError
    found = intel_races.look(piece("36", town="Dornbrück"), Tools(web=web))
    assert found.name == "36" and found.rows["Event"] == "Vintage car rally" and not found.sources


def test_a_board_that_was_taken_for_one_piece():
    found = intel_races.look(piece("Herald Classic Car Rally 36 ACME OILS", lines=("Herald Classic Car Rally", "36", "ACME OILS"), title="Sunday"), Tools(online=False))
    assert found.name == "36" and found.rows["Event"] == "Herald Classic Car Rally" and found.rows["Beside it"] == "ACME OILS"


def test_it_is_among_the_readers():
    assert intel.look(piece("36"), Tools(online=False), ("intel_races",)).name == "36"
