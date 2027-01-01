"""The last reader: every number and every word gets a meaning, or is honestly called a number or a word."""

import numpy as np
import pytest

from aurelia.mind.intel import Piece, Tools
from aurelia.mind.intel_numbers import figures, look, right_way, square


def read(text, **more):
    return look(Piece("t1", text, **more), Tools())


@pytest.mark.parametrize("text, more, what, name, rows", [
    ("10:30", {}, "Time", "10:30", {}), ("7:45 pm", {}, "Time", "7:45 pm", {"That is": "19:45"}), ("9:00-18:00", {}, "Hours", "9:00-18:00", {"That is": "9 hours"}),
    ("营业时间 9:00-21:00", {}, "Hours", "9:00-21:00", {"To": "21:00"}), ("Abierto 24h", {}, "Hours", "24h", {"Open": "day and night"}),
    ("2023年5月1日", {}, "Date", "2023年5月1日", {"That is": "1 May 2023"}), ("12. května 2023", {}, "Date", "12. května 2023", {"That is": "12 May 2023"}), ("03/04/2023", {"country": "US"}, "Date", "03/04/2023", {"That is": "4 March 2023"}),
    ("Since 1887", {}, "Year", "1887", {}), ("MDCCCXCII", {}, "Year", "MDCCCXCII", {"That is": "1892"}), ("1403", {"country": "IR"}, "Year", "1403", {"Elsewhere": "2024 to 2025"}),
    ("12,90 €/kg", {}, "Price", "12,90 €", {"That is": "12.90 euros", "For each": "kg"}), ("¥38", {"country": "JP"}, "Price", "¥38", {"That is": "38 yen"}), ("1.299,- Kč", {}, "Price", "1.299,- Kč", {"That is": "1,299 Czech koruna"}),
    ("kr 45", {"country": "NO"}, "Price", "kr 45", {"That is": "45 Norwegian kroner"}), ("-30%", {}, "Discount", "-30%", {"Left to pay": "70%"}), ("7折", {}, "Discount", "7折", {"Left to pay": "70%"}),
    ("Exit 3", {}, "Exit", "3", {}), ("3号口", {}, "Exit", "3", {}), ("Gleis 7", {}, "Platform", "7", {}), ("4F", {"country": "CN"}, "Floor", "4F", {"Counted": "the one at the street is floor 1 there"}), ("地下1階", {}, "Floor", "地下1階", {"Where": "below the street"}),
    ("Zimmer 302", {}, "Room", "302", {}), ("138号", {}, "House number", "138", {}), ("12", {"beside": ("Rua Nova",)}, "House number", "12", {"Street": "Rua Nova"}), ("12", {"beside": ("Platform",)}, "Platform", "12", {}),
    ("限速60公里/小时", {}, "Speed limit", "60公里/小时", {"That is": "37.3 mph"}), ("max 3.5 t", {}, "Weight limit", "3.5 t", {}), ("2,5 km", {}, "Distance", "2,5 km", {"That is": "1.6 mi"}), ("23°C", {}, "Temperature", "23°C", {"That is": "73 °F"}),
    ("2:1", {"beside": ("FT",)}, "Score", "2:1", {}), ("www.example.cz", {}, "Web address", "example.cz", {"Ends in": ".cz, Czechia"}), ("S/N AB12345", {}, "Serial number", "AB12345", {}), ("SOS 112", {}, "Emergency number", "112", {}),
    ("WC", {}, "Sign", "WC", {"Means": "Toilets"}), ("Via Nuova 12", {}, "Address", "Via Nuova 12", {"House number": "12"}), ("24/7", {}, "Sign", "24/7", {})])
def test_what_it_is_is_told_by_its_shape_and_by_what_stands_beside_it(text, more, what, name, rows):
    found = read(text, **more)
    assert (found.what, found.name) == (what, name) and found.sure == (what != "Year" or "country" not in more)
    assert rows.items() <= found.rows.items() and len(found.rows) <= 4


@pytest.mark.parametrize("text, more", [("138", {}), ("7", {}), ("12 000", {}), ("A12", {}), ("2:1", {}), ("1887", {}), ("03/04/2023", {}), ("138", {"on": "tram"}), ("HAIRON", {}), ("K", {}), ("B1", {}), ("No. 5", {})])
def test_what_cannot_be_told_is_said_to_be_doubtful(text, more):
    found = read(text, **more)
    assert found is not None and not found.sure


def test_a_telephone_number_tells_the_country_and_the_town_and_never_whose_it_is():
    lisbon = read("+351 21 000 00 00")
    assert lisbon.rows == {"Country": "Portugal", "Town": "Lisbon"} and lisbon.sure and lisbon.kept
    assert read("Tel. 021 0000 0000", country="CN").rows["Town"] == "Shanghai"
    assert read("Tel. 021 0000 0000").rows == {"Country": "not said in the number"}        # Tehran has the same figures
    mobile = read("+44 7700 900123")
    assert mobile.rows["It is"] == "a mobile telephone" and "Town" not in mobile.rows and not mobile.kept and not mobile.links
    assert not read("+49 30 0000000", on="car").kept
    assert not read("138 0000 0000").kept                    # may be one, where the country is not known
    for date in ("2024-05-01", "01.05.2024", "1998-2004", "12 000 000"):
        assert read(date).what != "Phone number"


def test_nothing_of_a_person_is_looked_up_or_kept():
    asked = []
    tools = Tools(web=lambda *a, **k: asked.append(a))
    for text in ("anna@example.com", "@anna_example", "+420 700 000 000"):
        found = look(Piece("t1", text, score=0.99), tools)
        assert not found.kept and not found.links and not found.site
    both = look(Piece("t1", "Since 1990 +420 700 000 000", score=0.99), tools)
    assert not both.kept and not asked


def test_a_plate_is_nobodys_business_even_when_it_was_not_known_for_one():
    assert read("XX 00 XXX", plate=True) is None
    for found in (read("XK72 PQR", on="car"), read("XK72PQR")):
        assert not found.kept and not found.sure and not found.links


def test_the_bars_figure_proves_itself():
    found = read("4006381333931")
    assert found.what == "Bar code number" and found.rows["Firm registered in"] == "Germany" and "not where" in found.line
    assert read("4006381333932").what != "Bar code number"
    assert read("9780306406157").what == "Book number"
    assert read("CSQU 305438 3").what == "Shipping container" and read("CSQU 305438 4").what != "Shipping container"


def test_figures_of_other_scripts_are_read():
    assert figures("۱۲۳ ٤٥ ３Ｆ") == "123 45 3F"
    found = read("۱۲۳")
    assert found.name == "123" and found.rows["As it stands"] == "۱۲۳"


def test_a_sign_written_from_the_right_to_the_left_is_turned_round():
    assert right_way("司公昌大") == "大昌公司" and right_way("大昌公司") == "大昌公司" and right_way("公司") == "公司"
    assert read("司公昌大").name == "大昌公司"


def test_several_things_on_one_sign_are_told_together():
    found = read("Apotheke Tel. +49 30 0000000 9:00-18:00")
    assert found.what == "Phone number" and found.rows["Hours"] == "9:00-18:00" and len(found.rows) <= 4


def test_words_of_any_language():
    exit_ = read("出口")
    assert exit_.english == "Way out" and exit_.sure
    assert read("segunda-feira").english == "Monday"
    japan = read("JAPAN")
    assert japan.what == "Country"
    for text in ("☺", "", "—"):
        assert read(text) is None


def test_one_word_is_looked_up_in_a_dictionary_and_a_family_name_is_not_told():
    asked = []

    def web(address, params):
        asked.append(address)
        if address.endswith("vlak"):
            return {"cs": [{"partOfSpeech": "Noun", "language": "Czech", "definitions": [{"definition": "<a href='x'>train</a> (line of cars)"}]}]}
        if address.endswith("blorf"):
            raise OSError
        return {"en": [{"partOfSpeech": "Noun", "language": "English", "definitions": [{"definition": "A surname."}]}]}
    found = look(Piece("t1", "VLAK", score=0.95, country="CZ"), Tools(web=web))
    assert found.english == "train (line of cars)" and found.rows["Language"] == "Czech" and found.sources == ["Wiktionary"]
    for word in ("Blorf", "Novotny"):
        found = look(Piece("t1", word, score=0.95, country="CZ"), Tools(web=web))
        assert found.what == "A word" and not found.sure and not found.english
    before = len(asked)
    look(Piece("t1", "VLAK", score=0.95, country="CZ"), Tools(web=web, online=False))
    look(Piece("t1", "VLAK", score=0.7, country="CZ"), Tools(web=web))         # read too badly to be looked up
    assert len(asked) == before


def test_what_a_translator_makes_is_marked_and_half_a_word_is_not_given_to_it():
    import types
    translator = types.SimpleNamespace(english=lambda text, land, read: types.SimpleNamespace(english="Sea wind", exact=False, language="Chinese"))
    good, bad = (look(Piece("t1", "海之风", score=score), Tools(translator=translator)) for score in (0.97, 0.7))
    assert good.english == "Sea wind" and not good.sure and "word for word" in good.line
    assert not bad.english and not bad.sure
    assert look(Piece("t1", "香", score=0.97), Tools()).what == "A word"


def test_a_square_code_is_told_and_never_opened():
    import cv2
    found = square("https://shop.example.com/a?b=1")
    assert found.name == "shop.example.com" and found.links == [("shop.example.com", "https://shop.example.com")]
    for held in ("WIFI:S:home;P:secret;;", "BEGIN:VCARD\nN:Somebody", "https://wa.me/0000", "https://a@b.example"):
        found = square(held)
        assert not found.kept and not found.links and not any(part in str(found) for part in ("secret", "Somebody", "0000"))
    code = cv2.QRCodeEncoder.create().encode("https://example.com")
    picture = cv2.cvtColor(cv2.copyMakeBorder(cv2.resize(code, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST), 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255), cv2.COLOR_GRAY2BGR)
    assert look(Piece("t1", "", picture=picture), Tools()).what == "Square code"
    assert read("SALE", picture=np.zeros((60, 200, 3), np.uint8)).what != "Square code"


def test_what_need_not_be_turned_round_keeps_its_spaces():
    from aurelia.mind.intel_numbers import right_way
    assert right_way("DOBRE PNEUMATIKY") == "DOBRE PNEUMATIKY" and right_way("\u53f8 \u516c \u7f85 \u60e0") == "\u60e0\u7f85\u516c\u53f8"
