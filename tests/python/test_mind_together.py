"""Shops with branches all over a town: only one street has all of those the camera went by."""

import math

from aurelia.mind import deduce, premises
from aurelia.mind.fieldreport import Gathered, ties
from aurelia.mind.premises import Premises

TOWN = (49.28, -123.12)


def shop(name, east, north, road="", kind="shop"):
    return Premises(name, kind, address=road, town="Vancouver", country="CA", lat=TOWN[0] + north / 111.2, lon=TOWN[1] + east / (111.2 * math.cos(math.radians(TOWN[0]))))


def chain(*branches):
    branches[0].branches = list(branches)
    return branches[0]


def test_the_street_where_all_of_them_stand():
    found = {"a": chain(shop("Roots", 5, 4, "West 4th Avenue 2000"), shop("Roots", 0, 0, "Robson Street 1001")),
             "b": chain(shop("Bell", -6, 2, "Oak Street 5"), shop("Bell", 0.1, 0.05, "Robson Street 1040")),
             "c": chain(shop("Ecco", 0.15, 0, "Robson Street 1080"))}
    chosen = premises.together(found)
    assert {one.address.split(" ")[0] for one in chosen.values()} == {"Robson"} and len(chosen) == 3
    assert premises.their_street(chosen) == "Robson Street"


def test_two_shops_are_no_proof():
    assert premises.together({"a": shop("Roots", 0, 0), "b": shop("Bell", 0.1, 0)}) == {}


def test_one_shop_read_three_times_is_one():
    assert premises.together({key: shop("Roots", 0, 0) for key in "abc"}) == {}


def test_two_streets_that_would_do_are_none():
    names = ("Roots", "Bell", "Ecco")
    assert premises.together({name: chain(shop(name, 0.1 * n, 0), shop(name, 5 + 0.1 * n, 3)) for n, name in enumerate(names)}) == {}


def test_a_street_sign_counts_with_the_shops_in_it():
    found = {"a": shop("Roots", 0, 0, "Robson Street 1001"), "b": shop("Bell", 0.1, 0, "Robson Street 9"), "c": shop("Robson Street", 1.2, 0.6, kind="street")}
    assert len(premises.together(found)) == 3


def test_the_report_says_so_first():
    said = ties(Gathered(agree=["Roots", "Bell", "Ecco"], street="Robson Street"))
    assert " on Robson Street" in said[0].what and len(said[0].from_) == 3


def test_a_bank_is_at_home_in_one_country():
    one = deduce.firm("bank hapoalim", "Bank Hapoalim is one of the largest banks in Israel")
    one = one or deduce.firm("bank hapoalim", "Bank Hapoalim is an Israeli bank, established in 1921")
    assert one is not None and one.lands == {"IL"}


def test_an_airline_says_nothing_about_where_its_plane_stands():
    assert deduce.firm("Ural Airlines", "Ural Airlines is an airline based in Yekaterinburg, Russia") is None
    assert deduce.firm("Citibank", "Citibank is an American bank with branches worldwide") is None


def test_the_mall_of_the_next_town_has_the_same_shops():
    found = {name: shop(name, 0.1 * n, 0, "Main Street 9") for n, name in enumerate(("Roots", "Bell", "Plenty"))}
    for one in found.values():
        one.town = "West Vancouver"
    assert premises.together(found) and not premises.together(found, "Vancouver")


def test_the_encyclopedia_says_it_without_the_name():
    assert deduce.firm("bank hapoalim", "Israeli bank", "Bank Hapoalim").lands == {"IL"}
    assert deduce.firm("bank hapoalim", "Israeli bank", "Discount Bank") is None


def test_one_line_of_a_sign_is_not_the_square_of_that_name():
    row = lambda name, sort, lat: {"name": name, "type": sort, "category": "shop", "lat": lat, "lon": -123.12, "address": {"city": "Vancouver"}}
    rows = [row("London Square", "retail", 49.27), row("London Drugs", "chemist", 49.28)]
    found = premises.find("London", (49.28, -123.12), "CA", ask=lambda *a, **k: rows, whole="LONDON DRUOS")
    assert found is not None and found.name == "London Drugs"
    assert premises.find("London", (49.28, -123.12), "CA", ask=lambda *a, **k: rows[:1], whole="LONDON DRUOS") is None
    assert premises.find("Roots", (49.28, -123.12), "CA", ask=lambda *a, **k: [row("Roots", "clothes", 49.28)], whole="Roots Canada 1973 goods").name == "Roots"


def test_a_word_in_the_middle_of_a_longer_name_is_not_that_place():
    row = lambda name: {"name": name, "type": "restaurant", "category": "amenity", "lat": 49.28, "lon": -123.12, "address": {"city": "Vancouver"}}
    ask = lambda name, theirs: premises.find(name, (49.28, -123.12), "CA", ask=lambda *a, **k: [row(theirs)])
    assert ask("Thurlow", "Guu Original Thurlow") is None and ask("Taiwan", "Taiwan Presbyterian Church In Canada") is None
    assert ask("Velhinho", "Restaurante Velhinho") is not None and ask("Steve Madden Shoes", "Steve Madden") is not None
