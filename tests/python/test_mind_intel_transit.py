"""What stands on a tram, a bus or a train, and the names of stations. All names and numbers here are made up."""

from types import SimpleNamespace

import pytest

from aurelia.mind import intel, intel_transit, lines
from aurelia.mind.intel import Piece, Tools

SPOT = (50.10, 14.40)
NAMES = ("Hafen Hauptbahnhof", "Lindenplatz", "Mühlenstraße", "Alte Werft", "Nordtor")
NODES = [{"type": "node", "id": n, "lat": 50.10 + n / 100, "lon": 14.40, "tags": {"name": name}} for n, name in enumerate(NAMES, 1)]


def route(number, order, **tags):
    return {"type": "relation", "id": number, "members": [{"type": "node", "ref": n, "role": "stop"} for n in order],
            "tags": {"type": "route", "route": "tram", "ref": "K12", "operator": "Hafenbahn", "operator:wikidata": "Q5", "from": NAMES[order[0] - 1], "to": NAMES[order[-1] - 1], **tags}}


BOTH = [route(71, (1, 2, 3, 4, 5)), route(72, (5, 4, 3, 2, 1)), *NODES]


@pytest.fixture(autouse=True)
def forgotten():
    intel_transit._held.clear()
    intel_transit._routes.clear()


class Web:
    def __init__(self, lines_there=BOTH, station=(), firms=()):
        self.asked, self.lines, self.station, self.firms = [], lines_there, station, firms

    def __call__(self, address, params=None, **more):
        self.asked.append((address, params))
        if "wikidata" in address:
            if params["action"] == "wbsearchentities":
                return {"search": [{"id": "Q5", "label": params["search"]}]}
            return {"entities": {"Q5": {"claims": {"P856": [{"mainsnak": {"datavalue": {"value": "http://www.hafenbahn.example.org/"}}}]}}}}
        said = params["data"]
        return {"elements": list(self.station if "tram_stop" in said else self.firms if "out tags 80" in said else self.lines if '"ref"="K12"' in said and "tram|" in said else ())}


def tools(web, **more):
    return Tools(web=web, lookup=SimpleNamespace(about=lambda name, sort="", news=True: SimpleNamespace(line="public transport company of a harbour", sources=["Wikipedia"])), **more)


def tram(text, **more):
    return Piece("t1", text, **{"on": "tram", "spot": SPOT, "town": "Hafen", **more})


def test_a_line_with_its_destination_is_told_in_that_direction():
    web = Web()
    found = intel_transit.look(tram("K12 Hafen Hbf"), tools(web))
    assert found.what == "Tram line" and found.name == "K12 to Hafen Hbf" and found.sure
    assert found.rows == {"Runs": "Nordtor to Hafen Hauptbahnhof", "Stops": "5", "Last stops": "Alte Werft, Mühlenstraße, Lindenplatz", "Run by": "Hafenbahn"}
    assert found.site == "https://www.hafenbahn.example.org/" and ("The route on the map", "https://www.openstreetmap.org/relation/72") in found.links
    assert [spot["label"] for spot in found.spots] == list(reversed(NAMES)) and len(found.rows) <= 4


def test_a_tram_that_the_finder_takes_for_a_train_has_its_line_all_the_same():
    web = Web()
    found = intel_transit.look(tram("K12", on="train", beside=("Nordtor", "Bitter Cola")), tools(web))
    assert found.what == "Tram line" and found.name == "K12 to Nordtor" and found.rows["Runs"].endswith("to Nordtor")
    assert len([asked for asked in web.asked if '"ref"="K12"' in str(asked)]) == 2       # once as a train's line, once as a tram's


def test_the_destination_by_itself_is_known_by_the_line_beside_it_and_an_advertisement_is_not():
    web = Web()
    found = intel_transit.look(tram("Mühlenstr.", beside=("K12",)), tools(web))
    assert found.name == "K12 to Mühlenstr." and found.sure and found.rows["This one"] == "ends at Mühlenstraße, on the way"
    assert intel_transit.look(tram("Bitter Cola", beside=("K12",)), tools(web)) is None
    assert intel_transit.look(tram("Bitter Cola"), tools(web)) is None


def test_what_the_map_does_not_know_or_does_not_answer_is_told_as_it_was_read_only():
    found = intel_transit.look(tram("K99 Westend"), tools(Web()))
    assert not found.sure and found.rows["On the map"] == "no such line near there" and not found.spots and not found.site

    def silent(*_, **__):
        raise OSError
    found = intel_transit.look(tram("K12"), tools(silent))
    assert not found.sure and found.rows["On the map"] == "the map did not answer"
    assert intel_transit.look(tram("K12"), tools(Web())).sure                    # and it is asked again later
    found = intel_transit.look(tram("K12", beside=("BVG",)), Tools(web=lambda *_, **__: pytest.fail("it was asked"), online=False))
    assert not found.sure and found.rows["Run by"] == lines.BADGES["BVG"] and not found.site


def test_a_vehicles_own_number_is_no_line_and_its_firm_is_told_only_where_there_is_one():
    one = [{"type": "relation", "id": n, "tags": {"type": "route", "ref": str(n), "operator": "Hafenbahn"}} for n in range(3)]
    found = intel_transit.look(tram("4711", beside=("K12",)), tools(Web(firms=one)))
    assert found.what == "Vehicle number" and found.name == "4711" and found.rows == {"On": "a tram", "Line": "K12", "Run by": "Hafenbahn"}
    intel_transit._held.clear()
    found = intel_transit.look(tram("4711"), tools(Web(firms=[*one, {"type": "relation", "tags": {"type": "route", "operator": "Somebody Else"}}])))
    assert "Run by" not in found.rows and not found.site


def test_a_number_plate_goes_nowhere():
    never = Tools(web=lambda *_, **__: pytest.fail("it was asked"))
    assert intel_transit.look(Piece("t1", "XX YY 000", on="bus", spot=SPOT), never) is None
    assert intel_transit.look(Piece("t1", "K12", on="tram", spot=SPOT, plate=True), never) is None
    assert intel_transit.look(Piece("t1", "K12", on="car", spot=SPOT), never) is None


def test_a_station_by_its_name_with_the_lines_that_call_there():
    there = [{"type": "node", "id": 9, "lat": 50.11, "lon": 14.41, "tags": {"railway": "station", "name": "Hafen Hauptbahnhof", "operator": "Hafenbahn"}},
             *({"type": "relation", "id": n, "tags": {"type": "route", "ref": ref}} for n, ref in enumerate(("K12", "3", "K12")))]
    found = intel_transit.look(Piece("t1", "Hafen Hbf", spot=SPOT, town="Hafen"), tools(Web(station=there)))
    assert found.what == "Station" and found.name == "Hafen Hauptbahnhof" and found.sure
    assert found.rows["Lines"] == "K12, 3" and found.rows["Run by"] == "Hafenbahn" and found.spots[0]["lat"] == 50.11
    for text in ("Police Station", "Station", "PlayStation", "Bitter Cola"):
        assert intel_transit.look(Piece("t1", text, spot=SPOT), tools(Web(station=there))) is None


def test_a_station_of_which_there_are_two_is_not_put_on_the_map():
    two = [{"type": "node", "id": n, "lat": 50.11 + n / 10, "lon": 14.41, "tags": {"railway": "station", "name": "Lindenplatz Bahnhof"}} for n in (0, 1)]
    found = intel_transit.look(Piece("t1", "Lindenplatz Bahnhof", spot=SPOT), tools(Web(station=two)))
    assert not found.sure and not found.spots


def test_nothing_of_a_sign_can_change_what_the_map_is_asked():
    web = Web()
    intel_transit.look(Piece("t1", 'Hafen"];node(1);out; Bahnhof', spot=SPOT), tools(web))
    assert all('Hafen"]' not in params["data"] and "node(1)" not in params["data"] for _, params in web.asked if "data" in params)


def test_it_is_among_the_readers(monkeypatch):
    found = intel.look(tram("K12"), tools(Web()), ("intel_transit",))
    assert found is not None and found.name == "K12"


@pytest.mark.parametrize("a, b, same", [("S+U Hauptbahnhof", "Hauptbahnhof", True), ("Warthestr.", "Warthestraße", True), ("Lindenplatz", "Lindenstraße", False), ("Nordtor", "Südtor", False), ("Str", "Hafenstr.", False)])
def test_two_writings_of_one_stop(a, b, same):
    assert lines.alike(a, b) is same
