"""Where a picture was taken: what the writing says, the chain of steps, where names meet, and which way the camera looked."""

import json
import math

import numpy as np
import pytest

from aurelia.mind import deduce as d
from aurelia.mind import spot
from aurelia.mind.cluebook import BY_KEY, CLUES, LEFT
from aurelia.mind.hunch import World, km, unit
from aurelia.mind.places import _countries, _load, _place


class Globe:
    """A small world: the larger towns stand for the spots."""

    def __init__(self):
        self.towns = [t for held in _load().values() for t in map(_place, held) if t.people > 150_000]
        self.spots = np.array([[t.lat, t.lon] for t in self.towns])
        self.at, self.town = unit(self.spots), np.arange(len(self.towns))
        self.country, self.state = np.array([t.country for t in self.towns]), np.array([t.state for t in self.towns])

        self.lands, self.land = np.unique(self.country, return_inverse=True)
        self.states, self.of_state = np.unique(self.state, return_inverse=True)

    within = World.within

    def like(self, lat, lon, wide=800.0):
        """A hunch that takes the picture to be from around there."""
        logs = -km(self.at, unit(np.array([[lat, lon]]))[0]) / wide
        logs -= logs.max()
        return logs - np.log(np.exp(logs).sum())


@pytest.fixture(scope="module")
def globe():
    return Globe()


def test_the_clue_book_names_real_countries_and_each_clue_once():
    codes = set(_countries())
    assert len(BY_KEY) == len(CLUES) and LEFT <= codes
    assert all(c.lands and c.lands <= codes and c.looks for c in CLUES)


@pytest.mark.parametrize("words,label,land", [
    (["www.baeckerei-huber.de"], "A web address ends in", "DE"), (["Tel. +51 84 223344"], "A telephone number starts with", "PE"), (["R$ 12,90"], "A price is in", "BR"),
    (["ラーメン 営業中"], "The writing is", "JP"), (["Calle Mayor", "Farmacia"], "The words are", "ES"), (["Cusco 12 km"], "A sign names", "PE"), (["US-89"], "A road is called", "US")])
def test_what_is_written_points_to_a_country(words, label, land):
    assert any(w.label == label and land in w.lands for w in d.written(words)), d.written(words)


def test_an_address_that_anyone_can_have_says_nothing():
    assert not [w for w in d.written(["cool.io", "maps.co", "tv.me", "hello.com"]) if w.label.startswith("A web")]


def test_a_sign_beats_the_hunch_and_says_what_it_rules_out(globe):
    found = d.deduce(globe, globe.like(43.7, 11.2, 300), read=d.written(["Farmácia", "www.cafe-central.pt", "+351 21 123 4567"]))
    assert found.step(d.COUNTRY).name == "Portugal"
    assert found.steps[0].name == "Northern hemisphere"
    assert any(name == "Italy" and ".pt" in why or "Portuguese" in why or "+351" in why for name, why in found.out)


def test_the_chain_goes_from_the_half_of_the_world_to_the_state(globe):
    found = d.deduce(globe, globe.like(33.4, -112.0, 90), seen=[(BY_KEY["saguaro"], 0.4)])
    assert [s.level for s in found.steps[:3]] == [d.HALF, d.COUNTRY, d.STATE]
    assert found.step(d.STATE).name == "Arizona" and "saguaro cacti" in found.step(d.COUNTRY).why
    assert "Arizona" in d.sentence(found, lambda p: "" if p > 60 else f"{p} percent")


def test_a_town_on_a_road_sign_puts_the_picture_near_it(globe):
    found = d.deduce(globe, globe.like(-13.5, -72.0, 900), read=d.written(["Cusco 12 km"]))
    assert found.step(d.COUNTRY).name == "Peru" and found.spot.name == "Cusco" and found.within < 25
    assert found.steps[0].name == "Southern hemisphere"


def test_the_chain_ends_where_the_evidence_does(globe):
    found = d.deduce(globe, np.full(len(globe.spots), -math.log(len(globe.spots))))
    assert [s.level for s in found.steps] == [d.HALF] and found.stopped
    assert "one country" in d.sentence(found, lambda p: "")


def test_of_a_person_or_a_home_only_the_country_is_worked_out(globe):
    assert not d.may_go_closer("woman") and not d.may_go_closer("brick house") and not d.may_go_closer("lamp", "a living room") and not d.may_go_closer("street", people=[0.3])
    assert d.may_go_closer("street", people=[0.01]) and d.may_go_closer("lighthouse") and d.may_go_closer("oak tree")
    found = d.deduce(globe, globe.like(-13.5, -72.0, 300), read=d.written(["Cusco 12 km"]), closer=False)
    assert found.step(d.AREA) is None and found.spot is None and "no closer" in d.sentence(found, lambda p: "")


# -- the spot
def test_two_common_names_meet_in_one_place():
    found = {"Station Road": [{"lat": 51.0 + n / 10, "lon": -1.0} for n in range(8)], "The Crown": [{"lat": 51.301, "lon": -1.002}, {"lat": 54.0, "lon": -2.0}]}
    met = spot.meet(found)
    assert met.lat == pytest.approx(51.3, abs=0.01) and set(met.names) == {"Station Road", "The Crown"} and met.others == 0
    alone = spot.meet({"Station Road": found["Station Road"]})
    assert alone.others == 7


def test_the_corner_of_two_streets_is_found():
    reply = {"elements": [{"type": "way", "tags": {"highway": "residential", "name": "Elm Street"}, "geometry": [{"lat": 50.0, "lon": 8.0}, {"lat": 50.0, "lon": 8.01}]},
                          {"type": "way", "tags": {"highway": "primary", "name": "Oak Avenue", "ref": "B3"}, "geometry": [{"lat": 49.99, "lon": 8.004}, {"lat": 50.01, "lon": 8.004}]}]}
    asked = []

    def ask(url, params, **_):
        asked.append(params["data"])
        return json.dumps(reply).encode()
    met = spot.narrow(spot.Meeting(50.003, 8.001, ["Elm Street", "Oak Avenue"]), ["Elm Street", "Oak Avenue"], ask=ask)
    assert (met.lat, met.lon) == (pytest.approx(50.0, abs=3e-4), pytest.approx(8.004, abs=3e-4)) and met.road
    assert '"^Elm Street$"' in asked[0]


def test_names_cannot_write_the_question_to_the_map():
    asked = []
    spot.narrow(spot.Meeting(50, 8, ["x"]), ['Bar"];out;node["a'], ask=lambda url, params, **_: asked.append(params["data"]) or b"{}")
    assert asked[0].count('"') % 2 == 0 and "];out;node[" not in asked[0]


@pytest.fixture(scope="module")
def around():
    """What one sees from one spot, all the way round: 360 degrees in 4,000 columns."""
    import cv2
    rng = np.random.default_rng(5)
    scene = np.full((1200, 4000, 3), 200, np.uint8)
    for _ in range(1600):
        x, y, w, h = int(rng.integers(0, 4000)), int(rng.integers(150, 1050)), int(rng.integers(8, 90)), int(rng.integers(8, 90))
        cv2.rectangle(scene, (x, y), (x + w, y + h), [int(c) for c in rng.integers(0, 255, 3)], -1)
    return scene


def looking(scene, heading, wide=68.0, size=(960, 720)):
    """The photo a camera takes in that direction."""
    import cv2
    w, h = size
    f = w / 2 / math.tan(math.radians(wide / 2))
    x, y = np.meshgrid(np.arange(w) - w / 2, np.arange(h) - h / 2)
    side = np.degrees(np.arctan2(x, f)) + heading
    up = np.degrees(np.arctan2(y, np.hypot(x, f)))
    return cv2.remap(scene, ((side % 360) / 360 * scene.shape[1]).astype(np.float32), (scene.shape[0] / 2 + up * scene.shape[1] / 360).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


@pytest.mark.parametrize("ours,theirs", [(100.0, 118.0), (240.0, 215.0), (350.0, 12.0)])
def test_which_way_the_camera_looked_is_read_off_another_photo(around, ours, theirs):
    match = spot.compare(spot._corners(looking(around, ours), 1100), spot.View(0, 0, "", "test", theirs, 68.0), looking(around, theirs))
    assert match.shared >= spot.SURE and abs((match.heading - ours + 180) % 360 - 180) < 3


def test_it_is_read_off_a_picture_that_goes_all_the_way_round(around):
    whole = np.roll(around, 2000 - round(77 / 360 * 4000), axis=1)         # its middle looks at 77 degrees
    whole = np.pad(whole, ((400, 400), (0, 0), (0, 0)), constant_values=90)
    assert np.abs(spot.plain_view(whole, 0.0, 68.0, (960, 720)).astype(int) - looking(around, 77.0)).mean() < 12
    match = spot.compare(spot._corners(looking(around, 60.0), 1100), spot.View(0, 0, "", "test", 77.0, 360.0), whole)
    assert match.shared >= spot.SAME and abs((match.heading - 60 + 180) % 360 - 180) < 3


def test_another_place_is_not_taken_for_this_one(around):
    import cv2
    other = np.random.default_rng(9)
    scene = np.full((720, 960, 3), 200, np.uint8)
    for _ in range(300):
        x, y = int(other.integers(0, 960)), int(other.integers(0, 720))
        cv2.rectangle(scene, (x, y), (x + int(other.integers(8, 90)), y + int(other.integers(8, 90))), [int(c) for c in other.integers(0, 255, 3)], -1)
    assert spot.compare(spot._corners(looking(around, 100), 1100), spot.View(0, 0, "", "test", 0.0), scene).shared < spot.SAME


def test_a_place_with_nobodys_photos_is_no_error():
    def refused(*_, **__):
        raise OSError("no")
    assert spot.views(50, 8, ask=refused) == [] and spot.candidates(["Elm Street"], "GB", ask=refused) == {}
    assert spot.meet({}) is None


def test_a_step_to_the_side_does_not_turn_the_camera():
    """Things near and far, seen from two spots three metres apart: the near ones shift, and the direction is still told."""
    rng = np.random.default_rng(3)
    things = np.stack([rng.uniform(-30, 30, 900), rng.uniform(-6, 6, 900), rng.uniform(6, 60, 900)], 1)

    def seen(at, heading, wide, size=(750, 1000)):
        turn = math.radians(heading)
        rel = things - np.array(at)
        x, z = rel[:, 0] * math.cos(turn) - rel[:, 2] * math.sin(turn), rel[:, 0] * math.sin(turn) + rel[:, 2] * math.cos(turn)
        f = size[1] / 2 / math.tan(math.radians(wide / 2))
        return np.stack([x / z * f + size[1] / 2, rel[:, 1] / z * f + size[0] / 2], 1), z > 1
    a, there = seen((0, 0, 0), 20.0, 68.0)
    b, also = seen((3, 0, 1), 5.0, 90.0)
    both = there & also & (np.abs(a - (500, 375)) < (500, 375)).all(1) & (np.abs(b - (500, 375)) < (500, 375)).all(1)
    turn, many = spot._turn(a[both].astype(np.float32), b[both].astype(np.float32), (750, 1000), (750, 1000), 68.0, 90.0)
    assert many > 40 and turn == pytest.approx(15.0, abs=1.0)


def test_one_camera_with_a_poor_compass_is_not_believed():
    view = spot.View(0, 0, "", "test", 0.0)
    assert spot.agreed([spot.Match(view, 40, 100.0), spot.Match(view, 30, 112.0), spot.Match(view, 20, 250.0)]) == pytest.approx(105, abs=3)
    assert spot.agreed([spot.Match(view, 40, 100.0), spot.Match(view, 30, 200.0)]) is None and spot.agreed([]) is None
    assert spot.agreed([spot.Match(view, 200, 100.0)]) == pytest.approx(100)


def test_an_address_on_a_board_gives_the_town_and_not_the_spot():
    from aurelia.mind.deduce import names_in, written
    lines = ["MERCATC", "Via Ada Negri", "Abbiategrasso (MI", "Cel1.320.350524", "Abbiglsmoalo-Bigiottona-B", "Cassleghl-oiocato.scon"]
    read = written(lines)
    board = next(w for w in read if w.label == "An address on a board is in")
    assert board.near.name == "Abbiategrasso" and board.lands == {"IT"}
    assert not [w for w in read if w.said == "miles"]                       # (MI) is Milan
    assert names_in(lines)[0] == "Via Ada Negri" and not any("oiocato" in n or "Bigiott" in n for n in names_in(lines))        # small print is no name


def test_she_stands_by_only_what_is_sure():
    assert d.commit({"ES": 0.97, "PT": 0.02}) == ("Spain", frozenset({"ES"}), 0.97)
    name, lands, share = d.commit({"ES": 0.6, "PT": 0.37, "IT": 0.02})
    assert name == "Spain or Portugal" and lands == {"ES", "PT"} and share == pytest.approx(0.97)
    name, lands, _ = d.commit({"ES": 0.5, "IT": 0.25, "GR": 0.22})
    assert name == "southern Europe" and {"ES", "IT", "GR"} <= lands
    assert d.commit({"FR": 0.4, "PL": 0.3, "JP": 0.26})[0] == "Europe or Asia"
    assert d.commit({"FR": 0.4, "BR": 0.3, "JP": 0.3}) is None                 # nothing narrower than the world: she says so
    codes = set(d._codes().values())
    assert all(code in codes for _, part in d.PARTS for code in part.split() if code != "XK")


def test_what_she_stands_by_is_said_apart_from_her_best_guess():
    sure = lambda chance: "" if chance > 60 else f"{chance} percent"       # noqa: E731
    guess = d.Deduction(sure=("southern Europe", frozenset({"ES", "IT"}), 0.96), countries=[("Spain", 48), ("Italy", 40)],
                        steps=[d.Step(d.HALF, "Northern hemisphere", 97), d.Step(d.PART, "Southern Europe", 95), d.Step(d.COUNTRY, "Spain", 48, ("how the streets and the land look",))])
    assert d.sentence(guess, sure) == "Southern Europe: that much I stand by. Perhaps Spain, 48 percent, going by how the streets and the land look. If not, Italy."
    lost = d.Deduction(countries=[("Spain", 40), ("Chile", 30)], steps=[d.Step(d.HALF, "Northern hemisphere", 60), d.Step(d.COUNTRY, "Spain", 40, ("how the streets and the land look",))])
    assert d.sentence(lost, sure).startswith("I stand by no more than the northern hemisphere here. Perhaps Spain, 40 percent")
    known = d.Deduction(sure=("Spain", frozenset({"ES"}), 0.97), countries=[("Spain", 96)], steps=[d.Step(d.HALF, "Northern hemisphere", 97), d.Step(d.COUNTRY, "Spain", 96, ("a sign that names Sevilla",))])
    assert d.sentence(known, sure) == "This is Spain, going by a sign that names Sevilla."
