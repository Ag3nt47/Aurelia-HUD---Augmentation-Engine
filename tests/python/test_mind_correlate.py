"""What belongs together is tied, and what does not is left alone."""

import time

from aurelia.mind.correlate import Seen, ties
from aurelia.mind.intel import Finding


def test_the_same_firm_on_a_tram_and_a_wall():
    tram = Seen(Finding("Advertisement", "Norvalis"), 65.0, "tram 7001")
    assert ties(Finding("Shop sign", "NORVALIS"), [tram]) == ["Same name as the advertisement “Norvalis” on the tram 7001 at 1:05."]
    assert "Norvalis" in ties(Finding("Builder's plate", "No. 812", rows={"Maker": "Norvalis"}), [tram])[0]
    assert ties(Finding("Shop sign", "Norvalis Bank Centre"), [tram])
    assert "same website" in ties(Finding("Poster", "Winter tyres", site="https://www.norvalis.example.com/x"), [Finding("Shop sign", "Tyres", site="https://norvalis.example.com")])[0].lower()
    assert ties(Finding("Ferry", "Aurinda", rows={"Operator": "Norvalis"}), [Finding("Ferry", "Belmonda", rows={"Operator": "Norvalis"})]) == ["Same firm as the ferry “Belmonda”: Norvalis."]


def test_a_telephone_number_fits_the_town_and_the_flag_and_is_not_said_again():
    phone = Finding("Phone number", "+351 21 000 00 00", rows={"Country": "Portugal", "Town": "Lisbon"})
    cafe = Finding("Café", "Zelmira", rows={"Town": "Lisbon"})
    assert ties(phone, [cafe]) == ["The telephone number is of Lisbon, and so is the café “Zelmira”."]
    assert all("000" not in said for said in ties(cafe, [phone])) and ties(cafe, [phone])
    assert ties(phone, [Finding("Flag", "Portugal")]) == ["The telephone number fits the flag seen before: both Portugal."]


def test_a_language_fits_a_country():
    assert ties(Finding("A word", "vchod", rows={"Language": "Czech"}), [Finding("Flag", "Czechia")]) == ["The Czech on it fits the flag seen before: Czechia."]
    assert not ties(Finding("A word", "salida", rows={"Language": "Spanish"}), [Finding("Flag", "Czechia")])


def test_a_number_seen_again():
    assert ties(Finding("Fleet number", "7001"), [Seen(Finding("A number", "7001", sure=False), 5)]) == ["The same number as the number “7001” at 0:05."]
    assert ties(Finding("Race number", "36"), [Finding("Race number", "36")])
    assert not ties(Finding("Race number", "36"), [Finding("Price", "36"), Finding("A number", "36"), Finding("Floor", "36"), Finding("Exit", "36")])


def test_what_contradicts_is_said():
    one, other = Finding("Shop sign", "Norvalis", rows={"Founded": "1901"}), Finding("Poster", "Norvalis", rows={"Founded": "since 1911"})
    assert "does not agree" in ties(other, [one])[0]
    assert "does not agree" not in " ".join(ties(Finding("Poster", "Norvalis", rows={"Founded": "in 1901"}), [one]))
    phone = Finding("Phone number", "+34 91 000 00 00", rows={"Country": "Spain", "Town": "Madrid"})
    said = ties(phone, [Finding("Flag", "Portugal"), Finding("Shop sign", "Zelmira", site="https://zelmira.pt")])
    assert said and "though" in said[0] and "Spain" in said[0]


def test_near_on_the_map():
    a, b, far = ({"lat": 10.0, "lon": 20.0, "label": "a"}, {"lat": 10.001, "lon": 20.0, "label": "b"}, {"lat": 10.1, "lon": 20.0, "label": "c"})
    assert ties(Finding("Shop sign", "Zelmira", spots=[a]), [Finding("Hotel", "Norvalis", spots=[b])]) == ["110 m from the hotel “Norvalis”."]
    assert not ties(Finding("Shop sign", "Zelmira", spots=[a]), [Finding("Hotel", "Norvalis", spots=[far])])


def test_unrelated_things_are_not_tied():
    earlier = [Finding("Shop sign", "Pharmacy"), Finding("A word", "Exit"), Finding("Price", "€ 5"), Finding("Year", "1901"), Finding("Time", "10:30"), Finding("Road sign", "50"), Finding("A number", "12", sure=False),
               Finding("Advertisement", "Norvalis", site="https://facebook.com/norvalis"), Finding("Flag", "Japan"), Finding("Shop sign", "Hotel Zelmira")]
    for one in (Finding("Advertisement", "Pharmacy Brandole"), Finding("A word", "Exit"), Finding("Price", "€ 5"), Finding("Year", "1901"), Finding("Time", "10:30"), Finding("Road sign", "50"), Finding("A number", "12"),
                Finding("Shop sign", "Brandole", site="https://facebook.com/brandole"), Finding("Hotel", "Hotel Brandole"), Finding("Phone number", "+351 21 000 00 00", rows={"Country": "Portugal", "Town": "Lisbon"})):
        assert ties(one, earlier) == [], one


def test_nobody_is_followed_from_sign_to_sign():
    for private in (Finding("Number plate", "XX 00 XX"), Finding("Letters and figures", "XK72PQR", sure=False, kept=False), Finding("Mail address", "a@example.com", kept=False), Finding("Phone number", "+44 7700 900123", rows={"Country": "United Kingdom"}, kept=False)):
        assert ties(private, [private, Finding(private.what, private.name, rows=dict(private.rows), kept=private.kept)]) == []


def test_it_is_quick_and_a_finding_filled_in_later_is_seen_anew():
    ties(Finding("Shop sign", "Norvalis"), [])                  # the tables are read once
    earlier = [Seen(Finding("Shop sign", f"Norvalis {n}", rows={"Town": "Lisbon", "Country": "Portugal", "Operator": f"Zelmira {n}"}, spots=[{"lat": n / 9, "lon": 1.0}], site=f"https://n{n}.example.com"), n) for n in range(200)]
    new = Finding("Shop sign", "Brandole", rows={"Country": "Portugal"}, spots=[{"lat": 80.0, "lon": 1.0}])
    ties(new, earlier)
    took = []
    for _ in range(7):
        start = time.perf_counter()
        ties(new, earlier)
        took.append(time.perf_counter() - start)
    assert min(took) < 0.005
    assert not any("Zelmira 7," in said for said in ties(new, earlier))
    new.rows["Operator"] = "Zelmira 7"
    assert any("Zelmira 7" in said for said in ties(new, earlier))
