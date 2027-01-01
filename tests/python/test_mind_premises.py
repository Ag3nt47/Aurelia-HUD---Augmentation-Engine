"""A sign leads to a place only when it names one."""

import pytest

from aurelia.mind import premises


def answer(name, lat=38.71231, lon=-9.13057):
    return lambda url, query, **how: [{"name": name, "type": "travel_agency", "lat": str(lat), "lon": str(lon), "address": {"road": "Largo das Portas do Sol", "city": "Lisboa", "country_code": "pt"}}]


@pytest.mark.parametrize("sign", ["TICKETS", "Tickets", "Tourist Information", "COFFEE SHOP", "Tour 2", "Hotel", "Souvenirs & Gifts", "Open"])
def test_what_stands_on_any_door_is_not_looked_up(sign):
    asked = []
    assert premises.find(sign, (38.72, -9.14), ask=lambda *a, **k: asked.append(a) or answer("Tour tickets for less")(*a, **k)) is None
    assert not asked


@pytest.mark.parametrize("sign, theirs", [("CORAL", "Cervejaria Coral"), ("Hotel Mundial", "Hotel Mundial"), ("Café Central", "Central"), ("Tour tickets for less", "Tour tickets for less")])
def test_a_name_is(sign, theirs):
    found = premises.find(sign, (38.72, -9.14), ask=answer(theirs))
    if sign == "Tour tickets for less":
        assert found is not None            # "less" is no word of any door: this is its name
    else:
        assert found is not None and found.name == theirs


def test_a_platform_is_not_the_restaurant_with_a_number_to_its_name():
    from aurelia.mind.premises import _alike, says_whose
    assert not says_whose("人民 Peoples 2 8".split()[1])
    assert not _alike("Velhinho", "Velhinho 7") and _alike("Velhinho", "Restaurante Velhinho") and _alike("Bar 52", "Bar 52")


def test_a_first_name_is_no_street():
    from aurelia.mind.premises import _read
    found = {"name": "Yasin Sokağı", "category": "highway", "type": "residential", "lat": "40.99", "lon": "29.03", "address": {"road": "Yasin Sokağı", "city": "Istanbul"}}
    hangar = {**found, "name": "Außenweg", "address": {"road": "Außenweg"}}
    assert _read(hangar, "Außen") is None                                   # "Außenwaschplatz", half hidden: a place to wash aircraft
    assert _read(found, "Yasin") is None and _read(found, "Yasin Sokağı").kind == "street"


def test_a_dish_is_not_searched_on_the_map():
    from aurelia.mind.premises import find, says_whose
    assert not says_whose("魚小丸子") and not says_whose("石板烤肉") and says_whose("Restaurante Velhinho") and says_whose("小上海香")
    assert find("魚小丸子", country="TW", ask=lambda *_a, **_k: 1 / 0) is None        # not even asked


def test_a_word_of_it_is_enough_for_a_shop_and_not_for_a_sight():
    from aurelia.mind.premises import _read
    hall = {"name": "Carnegie Hall", "category": "amenity", "type": "arts_centre", "lat": "40.76", "lon": "-73.98"}
    park = {"name": "Etele tér", "category": "leisure", "type": "park", "lat": "47.46", "lon": "19.02"}
    museum = {"name": "Museum Ludwig", "category": "tourism", "type": "museum", "lat": "50.9", "lon": "6.9"}
    shop = {"name": "Cervejaria Coral", "category": "amenity", "type": "restaurant", "lat": "38.7", "lon": "-9.1"}
    assert _read(hall, "Carnegie") is None and _read(park, "Etele") is None
    assert _read(hall, "Carnegie Hall") is not None and _read(museum, "Ludwig") is not None and _read(shop, "Coral") is not None


def test_an_everyday_word_in_an_advert_is_no_church():
    from aurelia.mind.premises import _read
    church = {"name": "The Message", "category": "amenity", "type": "place_of_worship", "lat": "40.68", "lon": "-73.8"}
    assert _read(church, "Message") is None and _read(church, "The Message") is not None
    assert _read({**church, "name": "Target", "category": "shop", "type": "department_store"}, "Target") is not None
