"""An aircraft's number, a flight or an airline in a video: whose it is, where it is now, and what is not told. All the sources here
are made up; their answers have the form the real ones give."""

import time
import urllib.error
from types import SimpleNamespace

import pytest

from aurelia.mind import intel_flights as flights
from aurelia.mind import tails
from aurelia.mind.intel import Piece, Tools
from aurelia.mind.lookup import COMPANY, PRIVATE, UNSHOWN, Lookup
from aurelia.mind.places import Place
from aurelia.mind.skies import Skies, designators

HERE = (45.7, 4.9)
FIELD = Place("Somefield", "FR", lat=HERE[0], lon=HERE[1])


def heard(number="5Y-XYZ", call="SMW12", lat=45.9, lon=5.1, **more):
    return {"hex": "04c123", "flight": call, "r": number, "t": "D228", "lat": lat, "lon": lon, "alt_baro": 9000, "gs": 160, "track": 90, "baro_rate": 0, "dbFlags": 0, **more}


class Web:
    """Answers by the first part of an address that fits. What is not there answers 404, as these services do."""

    def __init__(self, said):
        self.said, self.asked = said, []

    def __call__(self, url, params=None, **more):
        self.asked.append(url)
        for part, answer in self.said.items():
            if part in url:
                return answer
        raise urllib.error.HTTPError(url, 404, "none", {}, None)


def nobody(*asked, **more):
    raise OSError("none")


def tools(tmp_path, said):
    web = Web(said)
    return Tools(web=web, lookup=Lookup(web, nobody, tmp_path)), web


NONE_THERE = {"v2/reg/": {"ac": []}, "/registration/": {"ac": []}}
NAMES = {"v0/airline/SMW": {"response": [{"name": "Somewhere Air", "icao": "SMW", "iata": "S0"}]}, "v0/airline/OTH": {"response": [{"name": "Other Lines", "icao": "OTH"}]}}
ROUTE = {"v0/callsign/SMW12": {"response": {"flightroute": {"callsign_icao": "SMW12", "origin": {"municipality": "Lyon", "iata_code": "LYS", "latitude": 45.7, "longitude": 5.0},
                                                           "destination": {"municipality": "Turin", "iata_code": "TRN", "latitude": 45.2, "longitude": 7.6}}}}}


# -- names and marks
@pytest.mark.parametrize("said, names", [
    ("Dornier 228 Somewhere Air", ["Somewhere Air"]), ("SOMEWHERE AIR", ["Somewhere Air"]), ("Domier228 SomewhereAir", ["Somewhere Air"]), ("AirAsia A320", ["AirAsia"]), ("Some Air (Other Airlines)", ["Some Air", "Other Airlines"]), ("Boeing 737 Delta Air Lines landing", ["Delta Air Lines"]),
    ("Landing with Lufthansa in the rain", ["Lufthansa"]), ("An airport in the hills - Video", []), ("Alaska in winter", []), ("United we stand", []), ("Open Air Cinema", []), ("Royal Air Force display", []),
    ("Air Traffic Control", []), ("Nike Air Max", []), ("General Aviation", []), ("On Air", [])])
def test_airlines_in_running_text(said, names):
    assert tails.airlines_in(said) == names


def test_two_names_of_one_airline():
    assert tails.same_airline("Delta", "Delta Air Lines") and tails.same_airline("Somewhere Airlines Pvt. Ltd.", "Somewhere Air") and not tails.same_airline("Some Air", "Other Air") and not tails.same_airline("Air", "Airlines")


def test_the_country_is_known_without_the_net():
    assert [tails.state(number) for number in ("5Y-ABC", "VP-BXX", "VP-CXX", "B-HXX", "B-12345", "B-2058", "CU-T1234", "XX-ABC")] == ["Kenya", "Bermuda", "the Cayman Islands", "Hong Kong", "Taiwan", "", "Cuba", ""]
    assert tails.number("CU-T1234") == "CU-T1234" and tails.number("VP-BXX") == "VP-BXX"


def test_small_airliners_have_a_type():
    assert designators("Twin Otter") == ["DHC6"] and designators("Dornier 228-212") == ["D228"] and designators("Do 228") == designators("Domier228") == ["D228"] and designators("Let L-410 Turbolet") == ["L410"]


# -- whose it is
def test_what_is_followed_and_what_says_so():
    whose = flights.whose
    assert whose({"Owner": "Somewhere Air"}).by == flights.REGISTER
    assert whose({}, painted="Some Air") == flights.Whose("Some Air", flights.PAINT) and whose({}, caption="Some Air").by == flights.CAPTION and whose({}, title="Some Air").by == flights.TITLE
    for rows in ({"Owner": PRIVATE}, {"Now": UNSHOWN}):                         # whatever is written on it or under it
        assert not whose(rows, "Some Air", "Some Air", "Some Air") and whose(rows, "Some Air").private
    assert whose({"Owner": COMPANY}, caption="Some Air").private and whose({"Owner": COMPANY}, painted="Some Air").name == "Some Air"     # an airliner that a bank holds
    assert not whose({}) and not whose({}).private


def sign(*lines, first=0.0, last=10.0):
    return SimpleNamespace(lines=lines, first=first, last=last)


def test_a_caption_says_whose_it_is_with_the_type_beside_it():
    caption = lambda *signs, kind="", seen=(0.0, 20.0, 9.0), others=(): flights.caption_for("5Y-XYZ", kind, seen, signs, others)     # noqa: E731
    assert caption(sign("Dornier 228", "Somewhere Air")) == "Somewhere Air" and caption(sign("Dornier 228"), sign("Somewhere Air")) == "Somewhere Air"
    assert caption(sign("Somewhere Air")) == ""                                 # an office by the field may be called that
    assert caption(sign("5Y-XYZ Somewhere Air")) == "Somewhere Air" and caption(sign("5Y-AAA Somewhere Air")) == ""
    assert caption(sign("Twin Otter", "Somewhere Air"), kind="Dornier 228-212") == ""      # of another type than the register has for it
    assert caption(sign("Dornier 228", "Somewhere Air", first=30.0, last=40.0)) == ""
    assert caption(sign("Twin Otter", "Other Air", first=0.0, last=3.0), sign("Dornier 228", "Somewhere Air", first=5.0, last=20.0)) == "Somewhere Air"
    assert caption(sign("Twin Otter", "Other Air"), sign("Dornier 228", "Somewhere Air")) == ""         # one of them, and nobody can tell which


def test_a_caption_goes_with_the_aircraft_that_was_there_with_it():
    board = [sign("Dornier 228", "Somewhere Air", first=0.0, last=10.0)]
    assert flights.caption_for("5Y-XYZ", "", (9.0, 30.0, 9.0), board, [(0.0, 10.0, 5.0)]) == ""
    assert flights.caption_for("5Y-XYZ", "", (0.0, 30.0, 5.0), board, [(0.0, 30.0, 9.0)]) == "" and flights.caption_for("5Y-XYZ", "", (0.0, 30.0, 9.0), board, [(0.0, 30.0, 5.0)]) == "Somewhere Air"


def test_the_pages_title():
    assert flights.titled("5Y-XYZ", "", "Somewhere Air Dornier 228 landing") == "Somewhere Air" and flights.titled("5Y-XYZ", "", "Somewhere Air Dornier 228 landing", alone=False) == ""
    assert flights.titled("5Y-XYZ", "", "5Y-XYZ Somewhere Air", alone=False) == "Somewhere Air" and flights.titled("5Y-XYZ", "", "5Y-AAA Somewhere Air") == "" and flights.titled("5Y-XYZ", "", "Some Air and Other Airlines") == ""


def test_open_data_names_the_airline_by_the_call_sign_or_the_photos(tmp_path):
    asked, _ = tools(tmp_path, {"/reg/": {"ac": [heard()]}, **NAMES})
    assert flights.by_open_data("5Y-XYZ", asked.lookup) == flights.Whose("Somewhere Air", flights.CALLS)
    photos = lambda slug: {**NONE_THERE, "planespotters": {"photos": [{"link": f"https://www.planespotters.net/photo/1/{slug}?utm_source=api"}]}}     # noqa: E731
    asked, _ = tools(tmp_path, photos("5y-xyz-somewhere-air-dornier-do-228-212"))
    assert flights.by_open_data("5Y-XYZ", asked.lookup) == flights.Whose("Somewhere Air", flights.PHOTOS)
    asked, _ = tools(tmp_path, photos("5y-xyz-private-cessna-208"))
    assert flights.by_open_data("5Y-XYZ", asked.lookup) == flights.Whose()
    asked, _ = tools(tmp_path, {"/reg/": {"ac": [heard(call="5YXYZ")]}})                # it flies under its own number: anybody's
    assert flights.by_open_data("5Y-XYZ", asked.lookup) == flights.Whose()
    asked, _ = tools(tmp_path, {"/reg/": {"ac": [heard(dbFlags=8)]}, **NAMES})
    assert flights.by_open_data("5Y-XYZ", asked.lookup).private


# -- where it is
def test_heard_last_from_its_track_and_else_from_where_it_landed():
    now = time.time()
    track = {"traces/23/trace_full_04c123.json": {"timestamp": now - 9000, "trace": [[0, 45.7, 5.0, 3000], [1800, 45.726, 5.09, "ground"], [1810, None, None, None]]}}
    last = Skies(Web(track)).last("04C123")
    assert last.ground and last.who == "adsb.lol" and last.words(now).startswith("last heard 2 hours ago, at ") and "Lyon" in last.words(now)
    web = Web({"flights/aircraft": [{"lastSeen": now - 7200, "estArrivalAirport": "LFLL"}, {"lastSeen": now - 90000, "estArrivalAirport": "LFPG"}]})
    skies = Skies(web)
    assert skies.last("04c123").words(now) == "last heard 2 hours ago, at the airport LFLL" and skies.last("04c123") and len(web.asked) == 2        # asked once
    assert Skies(Web({})).last("04c123") is None and Skies(Web({})).last("5Y-XYZ") is None
    assert Skies(Web({"trace_full": {"dbFlags": 8, "timestamp": now, "trace": [[0, 1.0, 2.0, 100]]}})).last("04c123") is None


def test_the_same_airlines_flights_come_first():
    near = {"/point/": {"ac": [heard("F-AAAA", "OTH1", 45.71, 4.91), heard("F-PRIV", "FPRIV", 45.72, 4.92, t="C172"), heard("5Y-AAA", "SMW5", 46.2, 5.4), heard("F-HIDE", "FHIDE", 45.7, 4.9, dbFlags=8)]}, **NAMES}
    web = Web(near)
    found = flights.around(FIELD, "Somewhere Air", Skies(web))
    assert [one.call for one in found.flying] == ["SMW5", "OTH1", "FPRIV"] and found.same == 1 and "1 of them Somewhere Air" in found.words()
    spots = found.spots()
    assert [one["sort"] for one in spots] == ["place", "same", "other", "other"] and spots[3]["label"] == "Cessna 172 · 9,000 ft" and "FPRIV" not in str(spots) + str(found.rows())
    quiet = flights.around(FIELD, "Somewhere Air", Skies(Web({"/point/": {"ac": []}, "/dist/": {"ac": []}})))
    assert quiet.answered and quiet.words() == "nothing is heard within 90 km of Somefield" and flights.around(FIELD, "", Skies(Web({}))).words() == flights.NO_ANSWER


# -- a piece of lettering
TAIL = Piece("t1", "5Y-XYZ", ("5Y-XYZ",), 0.95, on="airplane", beside=("Somewhere Air",), spot=HERE, town="Somefield")


def test_a_tail_number_in_the_air(tmp_path):
    asked, _ = tools(tmp_path, {"/reg/": {"ac": [heard()]}, **ROUTE, **NAMES})
    found = flights.look(TAIL, asked)
    assert (found.what, found.name) == ("Tail number", "5Y-XYZ") and found.rows["Flies for"] == "Somewhere Air" and found.rows["Registered in"] == "Kenya" and found.rows["Now"].startswith("9,000 feet, 296 km/h, heading east")
    assert found.line == "Flight SMW12, from Lyon (LYS) to Turin (TRN)." and [spot["label"] for spot in found.spots] == ["5Y-XYZ", "LYS", "TRN"] and len(found.rows) <= 4
    assert found.links == [("Follow it", "https://globe.adsb.lol/?icao=04c123")] and found.sources == ["adsb.lol"] and found.sure and found.kept


def test_a_tail_number_that_is_not_in_the_air_brings_up_what_is(tmp_path):
    asked, _ = tools(tmp_path, {**NONE_THERE, "/point/": {"ac": [heard("F-AAAA", "OTH1", 45.71, 4.91), heard("5Y-AAA", "SMW5", 46.2, 5.4)]}, **NAMES})
    found = flights.look(TAIL, asked)
    assert found.rows["Now"] == flights.NOT_HEARD and "2 in the air within 90 km of Somefield, 1 of them Somewhere Air" in found.line
    assert [spot["label"].split(" ")[0] for spot in found.spots] == ["Somefield", "SMW5", "OTH1"]


def test_a_persons_aircraft_is_named_by_type_and_not_followed(tmp_path):
    register = {"v0/aircraft/": {"response": {"aircraft": {"type": "172", "manufacturer": "Cessna", "registered_owner": "Somebody", "registered_owner_operator_flag_code": "", "mode_s": "04C123", "registered_owner_country_name": "Kenya"}}}}
    asked, web = tools(tmp_path, {**register, "/reg/": {"ac": [heard()]}, **NAMES})
    found = flights.look(TAIL, asked)
    assert found.rows["Type"] == "Cessna 172" and found.rows["Now"].startswith("not followed") and not found.spots and not found.links and not found.kept
    assert "Somebody" not in str(found) and not any("/reg/" in url for url in web.asked)


def test_an_aircraft_nobody_knows_is_not_followed(tmp_path):
    asked, web = tools(tmp_path, {"/reg/": {"ac": [heard(call="5YXYZ")]}})
    found = flights.look(Piece("t1", "5Y-XYZ", score=0.9, on="airplane", spot=HERE), asked)
    assert "I don't know whose it is" in found.rows["Now"] and not found.spots and "9,000" not in str(found)


def test_without_the_net_the_country_is_told():
    assert flights.look(TAIL, Tools()).rows == {"Registered in": "Kenya"}


def test_an_airline_in_a_caption(tmp_path):
    asked, _ = tools(tmp_path, {"/point/": {"ac": [heard("5Y-AAA", "SMW5", 46.2, 5.4)]}, **NAMES, **ROUTE})
    found = flights.look(Piece("t2", "Dornier 228 Somewhere Air", ("Dornier 228", "Somewhere Air"), 0.95, spot=HERE, town="Somefield"), asked)
    assert (found.what, found.name) == ("Airline", "Somewhere Air") and found.rows["Aircraft"] == "Dornier 228" and "1 of them Somewhere Air" in found.line


def test_a_flight_on_a_board(tmp_path):
    asked, _ = tools(tmp_path, {"v0/callsign/KL1234": {"response": {"flightroute": {**ROUTE["v0/callsign/SMW12"]["response"]["flightroute"], "callsign_icao": "KLM1234"}}}, "/callsign/KLM1234": {"ac": [heard("PH-XXX", "KLM1234")]}})
    found = flights.look(Piece("t3", "KL 1234", score=0.9, beside=("Departures",)), asked)
    assert found.what == "Flight number" and found.rows["Airline"] == "KLM" and found.rows["From"] == "Lyon (LYS)" and found.spots[0]["label"] == "KL1234"


@pytest.mark.parametrize("piece", [Piece("a", "5Y-XYZ", score=0.9, on="car"), Piece("a", "5Y-XYZ", score=0.9, plate=True), Piece("a", "5Y-XYZ", score=0.9), Piece("a", "KL 1234", score=0.9), Piece("a", "Some Air", score=0.9), Piece("a", "Delta", score=0.9),
                                   Piece("a", "United Colors", score=0.9), Piece("a", "N123", score=0.9, title="Driving in winter"), Piece("a", "OPEN", score=0.9, on="airplane"), Piece("a", "36", score=0.9, on="motorcycle")])
def test_what_is_left_to_others(piece):
    assert flights.look(piece, Tools()) is None
