"""The sign of a shop, and never another shop's website. All names and places here are made up."""

import pytest

from aurelia.mind import intel_shops as shops
from aurelia.mind.intel import Piece, Tools

HERE = (25.0, 121.5)


@pytest.fixture(autouse=True)
def nothing_known():
    shops._known.clear()


def place(name, kind="restaurant", lat=25.001, lon=121.501, category="amenity", english="", **tags):
    return {"name": name, "category": category, "type": kind, "lat": str(lat), "lon": str(lon), "extratags": tags, "namedetails": {"name": name, **({"name:en": english} if english else {})},
            "address": {"road": "Lantern Road", "house_number": "7", "city": "Harbourton", "country_code": "tw"}}


class Web:
    def __init__(self, *places, facts=None):
        self.places, self.facts, self.asked = list(places), facts or {}, []

    def __call__(self, url, params, **how):
        self.asked.append((url, params))
        if url == shops.WIKIDATA:
            return self.facts.get(params["action"] if params.get("props") != "labels" else "labels", {})
        return self.places


def sign(*lines, land="TW", spot=HERE, score=0.95, **more):
    return Piece("t1", " ".join(lines), lines, score, country=land, spot=spot, **more)


def test_a_dish_is_explained_and_no_shop_is_looked_for():
    web = Web(place("Bubble Tea", site="https://other.example"))
    for lines in (("珍珠奶茶",), ("Bubble Tea",), ("BUBBLE TEA",), ("現炸排骨酥",), ("Donuts",), ("FRIED CHICKEN",)):
        found = shops.look(sign(*lines), Tools(web=web))
        assert found.rows["Sold here"] and not found.site and not found.spots and not found.links, lines
    assert not web.asked
    assert "tapioca" in shops.look(sign("珍珠奶茶"), Tools()).line


def test_whose_stall_it_is_and_what_it_costs():
    found = shops.look(sign("吳記", "現炸排骨酥", "大份100元"), Tools())
    assert found.rows == {"Sold here": "Fried pork ribs", "Name": "Wu's", "Price": "Large portion: NT$100"} and found.name == "吳記"
    assert shops.look(sign("新港都香酥雞"), Tools()).name == "新港都"


def test_a_shop_that_is_there_has_its_page_hours_and_place():
    web = Web(place("金魚牛肉麵", english="Goldfish Noodles", website="http://www.goldfish.example/", phone="+886 2 0000 0000", opening_hours="Mo-Fr 11:00-20:00"))
    found = shops.look(sign("金魚牛肉麵"), Tools(web=web))
    assert found.site == "https://www.goldfish.example/" and found.rows["Address"] == "Lantern Road 7, Harbourton" and found.rows["Phone"].startswith("+886")
    assert "Monday to Friday" in found.rows["Open"] and found.spots[0]["lat"] == 25.001 and found.english.startswith("Goldfish Noodles") and found.sure
    _, asked = web.asked[0]
    assert asked["bounded"] == 1 and asked["countrycodes"] == "tw" and set(asked) <= {"q", "format", "limit", "addressdetails", "extratags", "namedetails", "dedupe", "viewbox", "bounded", "countrycodes"}


@pytest.mark.parametrize("sign_, theirs, kind", [
    ("金魚牛肉麵", "真金魚牛肉麵", "restaurant"), ("金魚牛肉麵", "金魚羊肉麵", "restaurant"), ("Hotel Marina", "Hotel Marinara", "hotel"), ("Hotel Mar", "Hotel Marina", "hotel"), ("The Old Crown", "The Crown", "pub"),
    ("Café Central", "Farmácia Central", "pharmacy"), ("Café Central", "Central", "pharmacy"), ("Farmácia Coral", "Coral", "restaurant"), ("Goldfish Hotel", "Goldfish Bistro", "restaurant"), ("Sunrise Bakery", "Sunrise Beach Bakery", "bakery"),
    ("花園大飯店", "花園餐廳", "restaurant"), ("Lantern Museum", "Lantern Road", "residential")])
def test_a_shop_of_nearly_that_name_is_not_it(sign_, theirs, kind):
    category = "highway" if kind == "residential" else "shop" if kind == "bakery" else "tourism" if kind == "hotel" else "amenity"
    found = shops.look(sign(sign_), Tools(web=Web(place(theirs, kind, category=category, website="https://wrong.example"))))
    assert found is None or not found.site and not found.spots and "wrong" not in repr(found)


@pytest.mark.parametrize("sign_, theirs, kind", [("CORAL", "Cervejaria Coral", "restaurant"), ("Hotel Mundo Novo", "Hotel Mundo Novo", "hotel"), ("金魚牛肉麵", "金魚牛肉麵 台北站前店", "restaurant"), ("金魚牛肉面", "金魚牛肉麵", "restaurant"),
                                               ("Goldfish Bistro", "The Goldfish", "restaurant"), ("Farmácia Coral", "Farmacia Coral", "pharmacy")])
def test_the_same_shop_written_another_way_is_it(sign_, theirs, kind):
    found = shops.look(sign(sign_, land="PT"), Tools(web=Web(place(theirs, kind))))
    assert found is not None and found.name == theirs and found.spots


def test_a_chain_gives_its_own_page_and_the_nearest_branch():
    branches = [place("Lantern Coffee", "cafe", 25.05, 121.5, website="https://lantern.example/shops/2", brand="Lantern Coffee"), place("Lantern Coffee", "cafe", 25.002, 121.5, website="https://lantern.example/shops/1", brand="Lantern Coffee")]
    found = shops.look(sign("Lantern Coffee"), Tools(web=Web(*branches)))
    assert found.site == "https://lantern.example/" and found.spots == [{"lat": 25.002, "lon": 121.5, "label": "Lantern Coffee"}] and "chain" in found.rows["It is"] and found.rows["Nearest branch"]
    # With nothing but the country known, no branch is said to be the one.
    shops._known.clear()
    found = shops.look(sign("Lantern Coffee", spot=None), Tools(web=Web(*branches)))
    assert found.site == "https://lantern.example/" and "Nearest branch" not in found.rows and len(found.spots) == 2


def test_two_of_that_name_that_are_no_chain_are_not_told_apart():
    found = shops.look(sign("Café Aurora"), Tools(web=Web(place("Café Aurora", "cafe", 25.01, 121.5, website="https://one.example"), place("Café Aurora", "cafe", 25.06, 121.5, website="https://two.example"))))
    assert not found.site and not found.spots and found.rows["On the map"].startswith("2 of that name")


def test_nothing_is_looked_for_when_nobody_knows_where_it_is_or_it_was_read_badly():
    web = Web(place("Café Aurora", "cafe"))
    shops.look(sign("Café Aurora", land="", spot=None), Tools(web=web))
    shops.look(sign("Café Aurora", score=0.6), Tools(web=web))
    shops.look(sign("Café Aurora"), Tools(web=web, online=False))
    assert not [url for url, _ in web.asked if url != shops.WIKIDATA]
    assert shops.look(sign("Harbourton", town="Harbourton"), Tools(web=web)) is None and shops.look(sign("Café Aurora", on="tram"), Tools(web=web)) is None
    assert shops.look(sign("Café Aurora", plate=True), Tools(web=web)) is None


def test_a_museum_the_map_does_not_have_is_known_by_name_sort_and_country():
    def facts(land, description="museum in Harbourton"):
        return {"wbsearchentities": {"search": [{"id": "Q1", "label": "Lantern Museum", "description": description, "match": {"text": "Lantern Museum"}}]},
                "wbgetentities": {"entities": {"Q1": {"claims": {"P856": [{"mainsnak": {"datavalue": {"value": "https://museum.example/"}}}], "P17": [{"mainsnak": {"datavalue": {"value": {"id": "Q9"}}}}]}}}},
                "labels": {"entities": {"Q9": {"labels": {"en": {"value": land}}}}}}
    assert shops.look(sign("Lantern Museum", land="PT"), Tools(web=Web(facts=facts("Portugal")))).site == "https://museum.example/"
    for wrong in (facts("Chile"), facts("Portugal", "novel")):
        shops._known.clear()
        assert not shops.look(sign("Lantern Museum", land="PT"), Tools(web=Web(facts=wrong))).site


def test_signs_for_everybody():
    found = shops.look(sign("禁止停車"), Tools())
    assert found.what == "Public sign" and found.english == "No parking"
    assert shops.look(sign("一盒75元"), Tools()).english == "NT$75 a box"
    assert shops.look(sign("36"), Tools()) is None and shops.look(sign("Hello there"), Tools()) is None


def test_a_page_on_the_map_that_is_no_address_is_left_out():
    assert shops._web_address("javascript:alert(1)") == "" and shops._web_address("shop.example") == "https://shop.example" and shops._web_address("http://a.example; http://b.example") == "https://a.example"


def test_a_word_from_a_web_page_on_a_screen_is_no_shop():
    """An advert showed an encyclopedia's page, and "Article" became a clothes shop two streets away."""
    found = shops.look(sign("Article"), Tools(web=Web(place("Article&", "clothes", category="shop", website="https://wrong.example"))))
    assert found is None or not found.spots and "wrong" not in repr(found)
