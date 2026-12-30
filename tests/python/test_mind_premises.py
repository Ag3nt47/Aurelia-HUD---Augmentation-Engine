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
