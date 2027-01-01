"""What a road sign means, where it leads and where it stands. The places are made up, or known to everybody."""

import numpy as np
import pytest

from aurelia.mind import intel_roads as roads
from aurelia.mind.intel import Piece, Tools

cv2 = pytest.importorskip("cv2")


def piece(*lines, **more):
    return Piece("t1", " ".join(lines), lines=lines, **{"score": 0.95, "country": "DE", "town": "Berlin", **more})


OFF = Tools(web=None, online=False)


def street(name, lat, lon, half=0.001, category="highway", kind="residential", **more):
    return {"name": name, "display_name": f"{name}, Berlin", "lat": str(lat), "lon": str(lon), "category": category, "type": kind, "boundingbox": [str(lat - half), str(lat + half), str(lon - half), str(lon + half)],
            "address": {"city": "Berlin", "country_code": "de"}, **more}


class Map:
    """Answers by the name that is asked for."""

    def __init__(self, **known):
        self.known, self.asked = known, []

    def __call__(self, address, params, **more):
        self.asked.append((address, params))
        if "overpass" in address:
            return self.known.get("meet", {"elements": []})
        return self.known.get(params["q"].split()[0], [])


def test_what_a_driver_has_to_do_in_many_languages():
    for text, land, means in (("Einbahnstraße", "DE", "one way"), ("توقف ممنوع", "IR", "not stop"), ("止まれ", "JP", "full stop"), ("PROIBIDO ESTACIONAR", "BR", "not park"), ("NO PARKING 8AM-6PM MON-FRI", "US", "not park"),
                              ("NO STANDING ANYTIME", "US", "not stop"), ("Ralentir", "FR", "Slow down"), ("Объезд", "RU", "another way"), ("예시", "KR", None)):
        found = roads.look(piece(text, country=land, town=""), OFF)
        assert (found is None) if means is None else means in found.rows["Means"], text
        if found and land not in ("US",):
            assert found.english and found.rows["Written in"]


def sign_with_ring(red=True):
    picture = np.full((120, 120, 3), 200, np.uint8)
    cv2.circle(picture, (60, 60), 50, (30, 30, 200) if red else (90, 90, 90), 12)
    return picture


def test_limits_and_a_number_alone_only_in_a_red_ring():
    assert roads.look(piece("SPEED LIMIT", "55", country="US"), OFF).rows["Means"] == "No faster than 55"
    assert roads.look(piece("سرعت", "۸۰", country="IR"), OFF).name == "80"
    found = roads.look(piece("50", picture=sign_with_ring()), OFF)
    assert found.name == "50" and found.sure
    assert roads.look(piece("50", picture=sign_with_ring(red=False)), OFF) is None and roads.look(piece("50"), OFF) is None
    assert roads.look(piece("3,8 m", picture=sign_with_ring()), OFF).sure and not roads.look(piece("3,8 m"), OFF).sure
    red = np.full((120, 120, 3), (30, 30, 200), np.uint8)               # a red shop front is no ring
    assert roads.ring(red) is None and roads.ring(None) is None


def test_how_high_and_how_wide_are_told_apart_by_the_wedges():
    for way, wedges in (("higher", ([(48, 21), (72, 21), (60, 33)], [(48, 99), (72, 99), (60, 87)])), ("wider", ([(21, 48), (21, 72), (33, 60)], [(99, 48), (99, 72), (87, 60)]))):
        picture = sign_with_ring()
        cv2.circle(picture, (60, 60), 43, (235, 235, 235), -1)
        for wedge in wedges:
            cv2.fillPoly(picture, [np.array(wedge)], (10, 10, 10))
        assert roads.look(piece("3.8 m", picture=picture), OFF).rows["Means"] == f"No {way} than 3.8 m"


def board_with_arrow(turn, white_on_blue=False, flat=False):
    picture = np.full((160, 260, 3), (120, 60, 20) if white_on_blue else 235, np.uint8)
    one = np.zeros((100, 100), np.uint8)
    if flat:
        cv2.rectangle(one, (42, 34), (58, 60), 255, -1)
        cv2.fillPoly(one, [np.array([(50, 30), (88, 54), (12, 54)])], 255)
    else:
        cv2.rectangle(one, (45, 30), (55, 85), 255, -1)
        cv2.fillPoly(one, [np.array([(50, 15), (70, 42), (30, 42)])], 255)
    one = cv2.warpAffine(one, cv2.getRotationMatrix2D((50, 50), -turn, 1.0), (100, 100))
    picture[30:130, 150:250][one > 127] = 250 if white_on_blue else 20
    cv2.putText(picture, "Town", (12, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (250, 250, 250) if white_on_blue else (20, 20, 20), 3)
    return picture


def test_the_arrow_on_a_sign():
    for turn, way in ((0, "ahead"), (45, "half right"), (90, "right"), (-90, "left"), (-45, "half left")):
        assert roads.arrow(board_with_arrow(turn)) == way and roads.arrow(board_with_arrow(turn, True)) == way
    assert roads.arrow(board_with_arrow(180, flat=True)) == "this lane"
    plain = np.full((160, 260, 3), 235, np.uint8)
    cv2.putText(plain, "TAXI Ltd", (12, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (20, 20, 20), 4)
    assert roads.arrow(plain) == "" and roads.arrow(None) == ""


def test_names_distances_numbers_and_exits_are_taken_apart():
    said = roads.take_apart(["↗ A 9", "Leipzig 180 km", "Ausfahrt 12"])
    assert said.names == [("Leipzig", "")] and said.far == [("180 km", 180.0)] and said.roads == ["A9"] and said.out == "12" and said.way == "half right"
    said = roads.take_apart(["Hamburg 289", "Rostock 220"])
    assert [n for n, _ in said.names] == ["Hamburg", "Rostock"] and [km for _, km in said.far] == [289.0, 220.0]
    assert roads.take_apart(["Centre 1/2 mile"]).far[0][1] == pytest.approx(0.8045)


def test_a_sign_that_leads_somewhere_gives_the_way_and_the_towns_with_their_places():
    found = roads.look(piece("A 9", "Leipzig 180 km", "→"), OFF)
    assert found.what == "Direction sign" and found.rows == {"Leads to": "Leipzig", "Which way": "to the right", "Still to go": "180 km", "Road": "A9"}
    assert found.sure and found.spots[0]["label"] == "Leads to Leipzig" and abs(found.spots[0]["lat"] - 51.34) < 0.1
    assert roads.look(piece("Hamburg 289", "Rostock 220"), OFF).rows["Still to go"] == "289 km to Hamburg, 220 km to Rostock"


def test_a_small_place_far_away_that_is_called_like_a_street_here_is_not_meant():
    here = (52.5, 13.4)
    assert roads._town("Oberstdorf", here, "DE") is None and roads._town("Oberstdorf", here, "DE", 690.0) is None        # beyond reach by any sign
    assert roads._town("Passau", here, "DE", 600.0).name == "Passau" and roads._town("Passau", here, "DE") is None


def test_names_in_two_scripts_are_one_place_each():
    web = Map(Musterabad=[street("Musterabad", 35.80, 51.43, 0.01, "place", "suburb")])
    found = roads.look(piece("موستراباد", "Musterabad", "↑", country="IR", town="Tehran"), Tools(web=web))
    assert found.rows["Leads to"] == "Musterabad" and found.rows["Which way"] == "straight ahead" and len(found.spots) == 1 and found.sure
    assert web.asked[0][1]["bounded"] == 1 and set(web.asked[0][1]) >= {"q", "viewbox"}


def test_two_names_in_two_scripts_lead_somewhere_also_without_an_arrow():
    there = dict(country="IR", town="Tehran")
    for lines in (("گلستان", "Golestan", "کرج", "Karaj"), ("گلستان", "Golestan", "Karaj")):             # one of the four is behind a lamp
        assert roads.look(piece(*lines, **there), OFF).rows["Leads to"] == "Golestan, Karaj"
    assert roads.look(piece("بانک گلستان", "Golestan Bank", "Karaj", **there), OFF) is None
    assert roads.look(piece("گلستان", "Golestan", **there), OFF) is None


def test_a_shop_with_an_arrow_or_a_distance_is_left_to_others():
    for lines in (("Pizza →",), ("Döner 200 m",), ("Toiletten →",), ("Edeka 200 m",), ("A5",), ("Parkplatz",), ("Coffee Place",), ("Musterbank",), ("Alexanderplatz", "U2"), ("Haltestelle", "Musterstraße")):
        assert roads.look(piece(*lines), OFF) is None, lines
    assert roads.look(piece("STOP", on="truck"), OFF) is None and roads.look(piece("XX 000", plate=True), OFF) is None


def test_a_short_street_is_the_spot_and_a_long_one_only_says_along_it():
    short = roads.look(piece("Kurze Gasse"), Tools(web=Map(Kurze=[street("Kurze Gasse", 52.5, 13.4)])))
    assert short.what == "Street sign" and short.sure and short.spots == [{"lat": 52.5, "lon": 13.4, "label": "Here: Kurze Gasse"}] and short.rows["In"] == "Berlin"
    long = roads.look(piece("Lange Straße"), Tools(web=Map(Lange=[street("Lange Straße", 52.5, 13.4, 0.02), street("Lange Straße", 52.53, 13.4, 0.01)])))
    assert not long.sure and long.spots[0]["label"].startswith("On this street") and "long" in long.rows["Where"]


def test_what_the_map_gives_for_another_name_or_a_shop_of_that_name_is_not_believed():
    for answer in ([street("Kurzer Weg", 52.5, 13.4)], [street("Kurze Gasse", 52.5, 13.4, category="amenity", kind="restaurant")], []):
        found = roads.look(piece("Kurze Gasse"), Tools(web=Map(Kurze=answer)))
        assert not found.spots and not found.sure
    assert roads.look(piece("Market Place", country="GB", town="Oxford"), Tools(web=Map())) is None


def test_two_streets_on_one_post_are_a_corner():
    web = Map(Kurze=[street("Kurze Gasse", 52.5, 13.4, 0.02)], Lange=[street("Lange Straße", 52.501, 13.401, 0.02)], meet={"elements": [{"lat": 52.5005, "lon": 13.4005}]})
    found = roads.look(piece("Kurze Gasse", "Lange Straße"), Tools(web=web))
    assert found.sure and (found.spots[0]["lat"], found.spots[0]["lon"]) == (52.5005, 13.4005) and "corner" in found.line
    web.known["meet"] = {"elements": []}
    assert not roads.look(piece("Kurze Gasse", "Lange Straße"), Tools(web=web)).sure


def test_the_map_out_of_reach_leaves_what_the_sign_says():
    def down(*a, **k):
        raise OSError("no line")
    found = roads.look(piece("Kurze Gasse"), Tools(web=down))
    assert found.name == "Kurze Gasse" and not found.spots and not found.sure


def test_a_street_is_known_by_its_own_letters_though_the_map_answers_in_english():
    asked = []

    def web(address, params=None, **more):
        asked.append(params)
        return [{"lat": "31.2352", "lon": "121.4835", "name": "Sichuan Middle Road", "display_name": "Sichuan Middle Road, Huangpu District, Shanghai", "category": "highway", "type": "secondary",
                 "namedetails": {"name": "\u56db\u5ddd\u4e2d\u8def", "name:en": "Sichuan Middle Road"} if params.get("namedetails") else {}, "address": {"city": "Shanghai"}, "boundingbox": ["31.230", "31.240", "121.483", "121.485"]}]
    found = roads.look(Piece("t1", "\u56db\u5ddd\u4e2d\u8def", country="CN", town="Shanghai", spot=(31.23, 121.47), score=0.95), Tools(web, None))
    assert found.english == "Sichuan Middle Road" and found.spots and found.rows["In"] == "Shanghai" and asked[0]["accept-language"] == "en"
