"""Where aircraft are, and whose are followed. What signs and plates say."""

import json
import urllib.error

import pytest

from aurelia.mind import signs
from aurelia.mind.commands import understand
from aurelia.mind.lookup import Lookup
from aurelia.mind.skies import Aloft, Skies, ago, designators, where
from aurelia.mind.sureness import doubt, with_doubt

FLYING = {"hex": "400f01", "flight": "BAW123 ", "r": "G-EUUU", "t": "A320", "lat": 45.4, "lon": 4.9, "alt_baro": 35000, "gs": 440, "track": 92, "baro_rate": 0, "dbFlags": 0}
CHOPPER = {"hex": "ae1234", "flight": "DUKE11", "t": "H64", "lat": 32.6, "lon": -97.3, "alt_baro": 1200, "gs": 110, "track": 180, "dbFlags": 1}


class Web:
    """Answers by what the address holds; anything else is out of reach."""

    def __init__(self, **said):
        self.said, self.asked = said, []

    def __call__(self, url, params=None, **more):
        self.asked.append(url)
        for part, answer in self.said.items():
            if part in url:
                return answer
        raise urllib.error.URLError("no way there")


def plane(owner, flag="", number="400F01"):
    return {"response": {"aircraft": {"type": "A320 232", "manufacturer": "Airbus", "registered_owner": owner, "registered_owner_operator_flag_code": flag, "mode_s": number, "registered_owner_country_name": "United Kingdom"}}}


def raw(*args, **more):
    raise OSError("none")


def test_the_next_tracker_is_asked_when_one_is_away_or_does_not_know():
    web = Web(**{"api.adsb.lol": {"ac": []}, "airplanes.live": {"ac": [FLYING]}})
    found, answered = Skies(web).one("G-EUUU")
    assert answered and found.who == "airplanes.live" and found.call == "BAW123" and round(found.kmh) == 815
    assert [u.split("/")[2] for u in web.asked] == ["api.adsb.lol", "opendata.adsb.fi", "api.airplanes.live"]
    assert Skies(Web()).one("G-EUUU") == (None, False)


def test_opensky_is_the_last_to_be_asked():
    web = Web(**{"opensky": {"states": [["400f01", "BAW123  ", "United Kingdom", 1, 1, 4.9, 45.4, 10668.0, False, 226.4, 92.0, 0.0]]}})
    found, _ = Skies(web).one("G-EUUU", "400F01")
    assert found.who == "OpenSky" and round(found.feet) == 35000 and round(found.kmh) == 815


def test_where_it_is_in_words():
    assert where(Aloft(lat=51.471, lon=-0.46, ground=True)).startswith("on the ground at London Heathrow")
    said = where(Aloft(lat=45.4, lon=4.9, feet=35000, kmh=815, way=92, climb=-1500))
    assert said.startswith("35,000 feet, 815 km/h, descending, heading east")
    assert "does not say" in where(Aloft()) and ago(7300) == "2 hours ago" and ago(20) == "just now"


def test_an_airliner_that_nobody_hears(tmp_path):
    found = Lookup(Web(**{"adsbdb": plane("British Airways", "BAW"), "api.adsb.lol": {"ac": []}}), raw, tmp_path).aircraft("G-EUUU")
    assert found.facts["Now"].startswith("not in the air") and found.spots == []


def test_where_an_airline_is_stationed(tmp_path):
    item = lambda n: {"mainsnak": {"datavalue": {"value": {"id": n}}}}
    page = {"type": "standard", "title": "British Airways", "extract": "An airline.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/BA"}}, "wikibase_item": "Q8766"}

    def web(url, params=None, **more):
        if "adsbdb.com/v0/aircraft" in url:
            return plane("British Airways", "BAW")
        if "summary/British_Airways" in url and page:
            return page
        if "wikidata" in url and params["action"] == "wbsearchentities":
            return {"search": [{"id": "Q1", "label": "British Airways Museum", "description": "museum"}, {"id": "Q8766", "label": "British Airways", "description": "flag carrier airline"}]}
        if "wikidata" in url and params["props"] == "claims":
            return {"entities": {"Q8766": {"claims": {"P113": [item("Q1"), {**item("Q3"), "qualifiers": {"P582": []}}, item("Q2")]}}}}
        if "wikidata" in url:
            return {"entities": {"Q1": {"labels": {"en": {"value": "Heathrow Airport"}}}, "Q2": {"labels": {"en": {"value": "Gatwick Airport"}}}}}
        raise OSError(url)
    assert Lookup(web, raw, tmp_path / "a").aircraft("G-EUUU").facts["Stationed at"] == "Heathrow Airport, Gatwick Airport"
    page.clear()                                        # the encyclopedia asks for quiet
    assert Lookup(web, raw, tmp_path / "b").aircraft("G-EUUU").facts["Stationed at"] == "Heathrow Airport, Gatwick Airport"


def test_a_plane_that_lands_is_not_under_the_ground():
    from aurelia.mind.skies import Aloft, where
    assert where(Aloft("4010eb", "EZY19JF", "G-EZBW", "A319", 51.14, -0.2, -25.0, 206, 260, 0.0, False, 0, 0.0, "adsb.lol")).startswith("just above the ground, 206 km/h")


@pytest.mark.parametrize("owner, flags, now, spots", [("Jordan Example", 0, "not followed", 0), ("Falcon Rest LLC", 0, "not followed", 0), ("County Sheriff Department", 0, "35,000 feet", 1), ("County Sheriff Department", 8, "asked not to be shown", 0), ("County Sheriff Department", 4, "asked not to be shown", 0)])
def test_whose_is_followed(tmp_path, owner, flags, now, spots):
    web = Web(**{"adsbdb.com/v0/aircraft": plane(owner), "api.adsb.lol": {"ac": [{**FLYING, "flight": "N628TS", "dbFlags": flags}]}, "trace": {"timestamp": 0, "trace": [[0, 45.0, 4.0, 9000]]}})
    found = Lookup(web, raw, tmp_path).aircraft("N628TS")
    assert now in found.facts["Now"] and len(found.spots) == spots and "Stationed at" not in found.facts
    kept = "".join(p.read_text() for p in tmp_path.rglob("*.json")) + json.dumps(found.__dict__)
    assert not any("traces" in url for url in web.asked)
    if "Sheriff" not in owner:
        assert owner not in kept
        assert "400f01" not in kept.lower() and not any("adsb.lol" in url for url in web.asked)


def test_others_of_the_type_that_fly_now(tmp_path):
    summary = {"type": "standard", "title": "Boeing AH-64 Apache", "description": "Attack helicopter", "extract": "The Apache is a helicopter.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/x"}}}
    web = Web(**{"summary/Boeing_AH-64_Apache": summary, "/type/H64": {"ac": [CHOPPER, {**CHOPPER, "hex": "ae9", "flight": "", "dbFlags": 8}, {**CHOPPER, "hex": "ae8", "alt_baro": "ground"}]}})
    found = Lookup(web, raw, tmp_path).about("Boeing AH-64 Apache", "vehicle", news=False)
    assert found.facts["In the air now"] == "1 heard, over United States" and [s["label"] for s in found.spots] == ["DUKE11"]
    assert designators("Boeing 747-400") == ["B744", "B748"] and not designators("Aston Martin DB5")


def test_a_flight_by_its_number(tmp_path):
    route = {"response": {"flightroute": {"callsign_icao": "BAW123", "origin": {"municipality": "London", "iata_code": "LHR", "latitude": 51.47, "longitude": -0.45}, "destination": {"municipality": "Rome", "iata_code": "FCO", "latitude": 41.8, "longitude": 12.25}}}}
    web = Web(**{"callsign/BA123": route, "callsign/BAW123": {"ac": [FLYING]}})
    found = Lookup(web, raw, tmp_path).flight("BA 123")
    assert found.facts["From"] == "London (LHR)" and found.facts["Now"].startswith("35,000 feet") and [s["label"] for s in found.spots] == ["BA123", "LHR", "FCO"]


def test_orders_for_the_tracker():
    say = lambda text: (lambda c: (c.name, c.text) if c else None)(understand(text))
    assert say("Track flight BA117") == ("track_flight", "BA117") and say("where is N16TS?") == ("track_flight", "N16TS") and say("follow G-EUUU") == ("track_flight", "G-EUUU")
    assert say("What is flying over Tokyo?") == ("overhead", "Tokyo") and say("what's flying overhead")[0] == "overhead" and say("show me the planes near me") == ("overhead", "me")
    assert say("lock onto the white car")[0] == "follow_one" and say("track the ball")[0] == "follow_one" and say("what is over there") is None


@pytest.mark.parametrize("text, on, kind, rows", [
    ("STOP", False, "Road sign", {"Means": "Come to a full stop, and give way"}), ("SPEED LIMIT 55", False, "Road sign", {"Means": "No faster than 55"}), ("50", True, "Road sign", {"Means": "No faster than 50"}),
    ("EXIT 12", False, "Road sign", {"Exit": "12"}), ("I-95 North", False, "Road sign", {"Road": "I-95"}), ("Friedrichstraße", False, "Street sign", {"Street": "Friedrichstraße"}), ("HOTEL RITZ", False, "Sign", {"It is a": "hotel"}),
    ("Paris 23 km", False, "Road sign", {"Leads to": "Paris", "Still to go": "23 km"}), ("A1 Leeds", False, "Road sign", {"Road": "A1", "Leads to": "Leeds"}), ("Lyon", True, "Road sign", {"Leads to": "Lyon"})])
def test_what_a_sign_says(text, on, kind, rows):
    sign = signs.read(text, on_road_sign=on)
    assert sign.kind == kind and sign.rows == rows


def test_what_is_no_sign():
    assert signs.read("OPEN") is None and signs.read("50") is None and signs.read("x") is None and signs.read("AB12 CDE") is None and signs.read("B-MW 1234") is None
    assert "Road" not in signs.read("A5 Audi Sport").rows                 # the name of a car, not a road


def test_a_plate_tells_the_country_and_never_the_owner():
    assert signs.plate("AB12 CDE").rows["First registered"] == "March to August 2012" and "United Kingdom" in signs.plate("AB12 CDE").rows["Registered in"]
    assert signs.plate("LK69 XYZ").rows["First registered"] == "September 2019 to February 2020"
    assert signs.plate("7ABC123", "the golden state CALIFORNIA").rows["Registered in"] == "California, it says so"
    for one in ("AB12 CDE", "QQQ 777"):
        assert "private" in signs.plate(one).rows["Whose it is"] and not signs.plate(one).links and not signs.plate(one).look_up


def test_a_percentage_only_where_there_is_doubt():
    assert (doubt(60), doubt(61), doubt(0), doubt(34)) == ("60%", "", "", "34%")
    assert with_doubt("lion", 88) == "lion" and with_doubt("lion", 41) == "lion  41%"


def test_how_a_flight_and_a_sky_are_told():
    from aurelia.hud.radar import Radar
    from aurelia.mind.lookup import Found
    there = Found("RUK941", "aircraft", "Flight RUK941", facts={"From": "Frankfurt am Main (FRA)", "To": "Frankfurt am Main (FRA)", "Now": "10,300 feet"})
    assert Radar.words(there) == "Flight RUK941, out of Frankfurt am Main and back: 10,300 feet."
    assert Radar.words(Found("London", "sky", "", facts={"In the air": "1 within 90 km"})) == "One aircraft is within 90 kilometres of London."
    assert Radar.words(Found("London", "sky", "", facts={"In the air": "3 within 90 km"})) == "3 aircraft are within 90 kilometres of London."
