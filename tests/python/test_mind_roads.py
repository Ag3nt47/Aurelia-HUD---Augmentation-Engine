"""From a road sign to the spot and the way the camera looked, on a made-up map: road 245 leaves road 180 to the south."""

import json

import pytest

from aurelia.mind import roads
from aurelia.mind.roads import board, choose, stands, tidy

SIGN = ["245", "Woodlake", "Porterville", "TURN LEFT", "VA MILE"]


def test_the_sign_is_read_as_one_would():
    sign = board(SIGN, "US")
    assert (sign.road, sign.turn, round(sign.ahead, 2)) == ("245", "left", 0.4)
    assert [(t.name, t.state) for t in sign.towns] == [("Woodlake", "CA"), ("Porterville", "CA")]        # and not the Woodlake in Texas
    assert sign.said() == "245 to Woodlake and Porterville, left in a quarter of a mile"
    assert board(["Woodlake", "Porterville"], "US") is None and board(["245", "Fresh coffee"], "US") is None and board(["Bakersfield 40 miles", "Open 24 hours"], "US") is None


def test_two_readings_of_one_sign_are_laid_together():
    assert tidy(["Woodlake", "24", "Woodlake", "245", "TURN", "TURN LEFT", "Va MILE"]) == ["Woodlake", "245", "TURN LEFT", "1/4 MILE"]


def the_map(turned=1):
    """Road 180 from west to east, and 245 that leaves it to the south; far off, 245 meets road 198 in a T from the north."""
    at, ways = {}, []

    def way(ref, points):
        first = len(at)
        nodes = []
        for p in points:
            same = next((n for n, q in at.items() if q == p), None)
            nodes.append(same if same is not None else len(at))
            at.setdefault(nodes[-1], p)
        ways.append({"type": "way", "id": 1000 + first, "nodes": nodes, "tags": {"ref": ref, "highway": "secondary"}})
    way("CA 180", [(36.72, -119.02 + 0.005 * k) for k in range(9)])
    way("CA 245", [(36.72, -119.0), (36.715, -119.0), (36.70, -119.0), (36.45, -119.0)])
    way("CA 198", [(36.45, -119.02 + 0.005 * k) for k in range(9)])
    return {"elements": [*({"type": "node", "id": n, "lat": p[0], "lon": p[1]} for n, p in at.items()), *ways]}


def test_the_spot_and_the_angle_follow_from_the_sign():
    all_ = stands(board(SIGN, "US"), the_map())
    assert {s.on for s in all_} == {"CA 180", "CA 198"} and len(all_) == 2
    mine = next(s for s in all_ if s.on == "CA 180")
    # with 245 to the south on the left, the car came from the east, and looked west; it was 440 m before the turn
    assert mine.heading == pytest.approx(270, abs=2) and mine.lat == pytest.approx(36.72, abs=1e-3)
    assert roads._apart((mine.lat, mine.lon), (36.72, -119.0)) == pytest.approx(0.44, abs=0.02) and mine.lon > -119.0
    other = next(s for s in all_ if s.on == "CA 198")
    assert other.heading == pytest.approx(90, abs=2)                       # there 245 goes north: left for who looks east


def test_to_the_right_it_is_the_other_way_round():
    all_ = stands(board([*SIGN[:3], "TURN RIGHT", "1/4 MILE"], "US"), the_map())
    assert next(s for s in all_ if s.on == "CA 180").heading == pytest.approx(90, abs=2)


def test_the_land_in_the_picture_decides_between_two():
    all_ = stands(board(SIGN, "US"), the_map())
    best = choose(all_, lambda spots: [0.8 if lat > 36.6 else 0.2 for lat, _ in spots])
    assert best.on == "CA 180" and best.chance == 80 and best.others == 1
    assert choose([], lambda spots: []) is None


def test_the_map_is_asked_for_the_road_and_nothing_else():
    asked = []
    roads.roads(board(SIGN, "US"), lambda url, params, **more: asked.append(params["data"]) or json.dumps(the_map()).encode())
    assert "245" in asked[0] and "Woodlake" not in asked[0] and "out skel" in asked[0]
