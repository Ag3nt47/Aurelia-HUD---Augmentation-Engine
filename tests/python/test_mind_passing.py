"""What passes in a video: the best views of each vehicle, what it may be called from them, and what is painted on an aircraft."""

from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.mind import registered, tails, vehicles
from aurelia.mind.eyes import Guess, Sight
from aurelia.mind.nets import Written
from aurelia.mind.sightings import CALLSIGN, VEHICLE, Album

RNG = np.random.default_rng(1)
CLEAR, SMEAR = RNG.integers(0, 255, (240, 320, 3), np.uint8), np.full((240, 320, 3), 90, np.uint8)


class Eyes:
    """Sees in the n-th picture what the n-th list says, and in all together what the last one says."""

    def __init__(self, *looks):
        self.looks, self.on = looks, -1

    def numbers(self, picture):
        self.on += 1
        return np.eye(8, dtype=np.float32)[self.on]

    def judge(self, numbers, most=5):
        alone = int(np.argmax(numbers)) if float(numbers.max()) > 0.99 and len(self.looks) > 1 else -1
        return Sight(tuple(sorted(self.looks[alone], key=lambda g: -g.score))[:most], numbers)


def g(name, score, sort="vehicle"):
    return Guess(name, sort, score)


@pytest.mark.parametrize("said", ["bus", "train", "truck"])
def test_a_tram_is_a_tram_whatever_the_finder_took_it_for(said):
    seen, kind, there = vehicles.judge(Eyes([g("tram", 0.14), g("city bus", 0.12), g("subway train", 0.11)]), [CLEAR], said)
    assert (kind, seen.best.name, there) == ("tram", "tram", True)


def test_a_bus_that_leads_is_a_bus_and_a_tie_is_left_to_the_finder():
    assert vehicles.judge(Eyes([g("city bus", 0.14), g("tram", 0.12)]), [CLEAR], "train").kind == "bus"
    assert vehicles.judge(Eyes([g("city bus", 0.13), g("tram", 0.13)]), [CLEAR], "train").kind == "train"
    seen = vehicles.judge(Eyes([g("city bus", 0.14), g("tram", 0.12)]), [CLEAR], "bus", {"bus"})
    assert seen.kind == "tram"                              # she was told that it is no bus


def test_a_make_needs_two_sharp_views_that_agree():
    golf, other = [g("Volkswagen Golf", 0.16, "car"), g("hatchback", 0.13, "car")], [g("Peugeot 205", 0.16, "car"), g("hatchback", 0.13, "car")]
    assert vehicles.judge(Eyes(golf, golf, golf), [CLEAR, CLEAR], "car").seen.best.name == "Volkswagen Golf"
    assert vehicles.judge(Eyes(golf, other, golf), [CLEAR, CLEAR], "car").seen.best.name == "hatchback"
    assert vehicles.judge(Eyes(golf), [CLEAR], "car").seen.best.name == "hatchback"                       # seen once only
    assert vehicles.judge(Eyes(golf, golf, golf), [CLEAR, SMEAR], "car").seen.best.name == "hatchback"


def test_a_smear_is_a_car_and_no_prius():
    seen, kind, _ = vehicles.judge(Eyes(*[[g("Toyota Prius", 0.15, "car"), g("sedan", 0.11, "car")]] * 3), [SMEAR, SMEAR], "car")
    assert seen.best is None and kind == "car"


def test_a_sun_shade_is_no_bus():
    assert not vehicles.judge(Eyes([g("cafe", 0.12, "place"), g("city bus", 0.09)]), [CLEAR], "bus").there


def test_views_of_a_vehicle_are_taken_apart_from_each_other():
    album = Album()
    small, large = CLEAR[:100, :100], CLEAR
    for at, picture in ((0.0, small), (0.1, large), (0.2, small), (0.6, small), (1.1, small)):
        one = album.vehicle(7, "grey car", "grey", picture, at, picture.shape[0] * picture.shape[1])
    assert len(one.views) == 3 and one.best is large        # of the first moment only the better one is left


def test_one_letter_more_is_another_aircraft():
    album = Album()
    a, b, c = (album.callsign(number, "tail", CLEAR, 1.0, 1.0) for number in ("G-ABCD", "G-ABCE", "G-ABCD"))
    assert a is c and a is not b and len(album.known(CALLSIGN)) == 2 and not album.known(VEHICLE)


@pytest.mark.parametrize("said, number", [
    ("G-ABCD", "G-ABCD"), ("G-A8CD", "G-ABCD"), ("6-ABCD", "G-ABCD"), ("D·ABCD", "D-ABCD"), ("PH-A8C", "PH-ABC"), ("N12OAB", "N120AB"), ("N 123 AB", "N123AB"), ("RA-85O43", "RA-85043"),
    ("VH-0AB", "VH-OAB"), ("JA8O57", "JA8057"), ("B-2O58", "B-2058"),
    ("DELTA", ""), ("NIKE", ""), ("NOSE", ""), ("HSBCT", ""), ("G-ABC", ""), ("G-1234", ""), ("SPIRIT", ""), ("VC-10", ""), ("USAF", ""), ("EXIT 12", ""), ("G-CLUB.CO.UK", "")])
def test_a_reading_is_put_right_only_where_the_pattern_leaves_no_choice(said, number):
    assert tails.number(said) == number


def test_airlines_and_their_flights():
    assert [tails.airline(said) for said in ("QANTA5", "UNTED", "BRITISHAIRWAYS", "Lufthansa Cargo", "TAXI", "Spirit of Australia")] == ["Qantas", "United", "British Airways", "Lufthansa", "", ""]
    assert (tails.flight("KL 1234"), tails.flight("A320"), tails.flight("GATE 12")) == ("KL1234", "", "")
    assert tails.state("PH-ABC") == "the Netherlands" and tails.state("N120AB") == "the United States" and tails.state("B-2058") == ""


def nets(*lines, where="G-ABCD"):
    lines = iter(lines)
    return SimpleNamespace(writing=lambda picture, least, longest=0: [Written(where, 0.95, (160, 120), (90, 20), 0.0)], line=lambda strip, turned=True: next(lines), sharpen=lambda strip: strip)


def test_an_aircrafts_number_is_believed_when_the_ways_to_read_it_agree():
    assert tails.read(nets(*[("G-ABCD", 0.95)] * 5), [CLEAR], True).number == "G-ABCD"
    assert tails.read(nets(("G-ABCD", 0.95), ("G-ABCO", 0.95), ("G-A3CO", 0.93), ("G-ABCO", 0.9), ("G-ABCD", 0.6)), [CLEAR], True).number == ""
    assert tails.read(nets(*[("G-ABCD", 0.7)] * 5, where="AURELIA"), [CLEAR], True).number == ""


def test_the_country_of_a_plate_comes_from_how_it_is_made():
    made = registered._made_like
    assert made("XX00 XXX", False, False) == "United Kingdom" and made("0000 BBB", True, False) == "Spain" and made("00-XX-00", True, False) == "Portugal"
    assert made("00-XX-00", False, False) == made("00-XX-00", True, True).replace("Netherlands", "") == made("AURELIA", True, False) == made("AURELIA", False, True) == ""


def test_a_plate_is_read_and_its_country_told_by_its_make():
    view = np.full((200, 400, 3), 40, np.uint8)
    view[100:130, 100:220] = 230
    view[100:130, 98:112] = (200, 60, 0)
    reader = SimpleNamespace(plates=lambda picture, least: [(98, 100, 122, 30, 0.9)], line=lambda strip, turned=True, letters="": ("AURELIA", 0.99))
    assert registered.country(reader, view) == ""
    reader.line = lambda strip, turned=True, letters="": ("00-XX-00", 0.99)
    assert registered.read(reader, view[100:130, 98:220]) == ("00-XX-00", 0.99, "Portugal")
    assert registered.country(reader, view) == "Portugal"
    reader.plates = lambda picture, least: [(98, 100, 40, 12, 0.9)]
    assert registered.country(reader, view) == ""           # too small to say


@pytest.mark.parametrize("said, text", [("ab·12·cd", "AB-12-CD"), ("  7ABC 123 ", "7ABC 123"), ("TAXI", ""), ("www.example.com", ""), ("2019", "2019"), ("A1", ""), ("DELIVERIES 24", "")])
def test_what_can_be_a_plate(said, text):
    assert registered.tidy(said) == text


def test_an_aircraft_is_asked_for_at_the_globe_by_its_code(monkeypatch):
    from aurelia.mind.globe import Globe
    asked, world = [], Globe()

    def call(tool, given=None):
        asked.append((tool, given))
        if tool == "find_aircraft":
            return "Found 1 aircraft", {"total": 1, "rows": [{"id": "abc123", "lat": 51.5, "lon": -0.5, "altitude_m": 10972, "on_ground": False, "speed_mps": 240.0}]}
        return "", {"url": "http://localhost:4173/?follow"}
    monkeypatch.setattr(world, "call", call)
    assert world.aircraft("ABC123") == ("10,972 m up, 864 km/h, at 51.50, -0.50", (51.5, -0.5), "http://localhost:4173/?follow")
    assert asked[0] == ("find_aircraft", {"icao24": "abc123"}) and asked[1][1]["follow"] == {"kind": "aircraft", "id": "abc123"}
    monkeypatch.setattr(world, "call", lambda tool, given=None: ("No aircraft", {"total": 0, "rows": []}))
    assert world.aircraft("abc123") == ("not in the air, or not heard there", None, "")
    monkeypatch.setattr(world, "call", lambda tool, given=None: ("", {"rows": []} if tool == "find_aircraft" else {"url": "http://localhost:4173/?there"}))
    words, spot, url = world.aircraft("abc123", (15.5, -76.9))              # another tracker hears it over the sea
    assert "other tracker" in words and spot == (15.5, -76.9) and url.endswith("?there")


def test_a_route_that_cannot_be_right_is_not_told():
    from aurelia.mind.lookup import off_route
    lhr, muc, jfk = {"lat": 51.47, "lon": -0.46}, {"lat": 48.35, "lon": 11.79}, {"lat": 40.64, "lon": -73.78}
    assert off_route([{"lat": 15.5, "lon": -76.9}, lhr, muc])               # near Jamaica, from London to Munich
    assert not off_route([{"lat": 50.0, "lon": 6.0}, lhr, muc]) and not off_route([{"lat": 60.0, "lon": -30.0}, lhr, jfk]) and not off_route([lhr])


def test_a_second_look_at_a_piece_of_a_board_does_not_swallow_the_whole_of_it():
    from aurelia.mind.sightings import Album
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    whole = album.sign(["\u771f\u5e78\u798f", "\u73fe\u70e4\u751c\u751c\u5708"], [], view, 8.0, 0.96, 30.0)
    piece = album._new("sign", 2.4)
    piece.lines, piece.text, piece.said = ("\u8d85\u9762",), "\u8d85\u9762", {("\u8d85\u9762",): (1, 0.67)}
    album.sign(["\u73fe\u70e4\u751c\u751c\u5708"], [], None, 2.4, 0.97, 0.0, of=piece)
    assert whole not in album.all and piece.lines == ("\u771f\u5e78\u798f", "\u73fe\u70e4\u751c\u751c\u5708")


def test_the_page_says_what_the_look_alikes_are():
    assert vehicles.named_in("Trams in Berlin, Germany - Video") == "tram" and not vehicles.named_in("Trams and buses in Berlin") and not vehicles.named_in("Berlin")
    close = Eyes([g("city bus", 0.14), g("tram", 0.12)])
    assert vehicles.judge(close, [CLEAR], "bus").kind == "bus" and vehicles.judge(close, [CLEAR], "bus", (), "tram").kind == "tram"
    assert vehicles.judge(Eyes([g("city bus", 0.18), g("tram", 0.10)]), [CLEAR], "bus", (), "tram").kind == "bus"      # a bus among the trams
