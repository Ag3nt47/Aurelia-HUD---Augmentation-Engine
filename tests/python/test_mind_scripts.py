"""Lettering that runs from right to left, and which reader knows it."""

from collections import deque
from types import SimpleNamespace

import numpy as np

from aurelia.mind import lettering, scripts, signs, tongues
from aurelia.mind.nets import Nets, Written


def test_a_line_read_from_the_left_is_turned_round_and_its_numbers_and_latin_words_are_not():
    for seen, said in (("ناتسلگ", "گلستان"), ("12 km زاريش", "شيراز 12 km"), ("(هام) راهب", "بهار (ماه)"), ("Grand Hotel لته", "هتل Grand Hotel"), ("۱۲۵ مق", "قم ۱۲۵"), ("3.5m ىندنب", "بندنى 3.5m"), ("םולש", "שלום")):
        assert scripts.in_order(seen) == said
    for same in ("Exit 12", "", "24/7", "出口", "Ελλάς"):
        assert scripts.in_order(same) == same


def test_the_reader_for_arabic_gives_words_as_they_are_typed(monkeypatch, tmp_path):
    """The network says the letters as they stand from left to right."""
    (tmp_path / "signs.yml").write_text("character_dict:\n- ب\n- ن\n- ك\n- ا\n", encoding="utf-8")
    nets = Nets(SimpleNamespace(has=lambda key: key == "reader_arabic", file=lambda key, name: tmp_path / name))
    said = np.zeros((1, 9, 6), np.float32)
    for n, letter in enumerate((3, 0, 2, 0, 4, 0, 1, 0, 0)):           # k, n, a, b: "bank" from its end
        said[0, n, letter] = 1.0
    monkeypatch.setattr(nets, "_net", lambda *a: SimpleNamespace(run=lambda *a: [said], get_inputs=lambda: [SimpleNamespace(name="x")]))
    assert nets._line("reader_arabic", np.zeros((48, 120, 3), np.uint8), False, False) == ("بانك", 1.0)


def test_pieces_of_one_line_are_joined_from_the_right():
    piece = lambda text, x: Written(text, 0.95, (x, 50.0), (60.0, 20.0), 0.0)      # noqa: E731
    row = lambda *pieces: [one.text for one in signs.whole(list(pieces))[0][0]]      # noqa: E731
    assert row(piece("گلستان", 50), piece("خیابان", 115)) == ["خیابان", "گلستان"]
    assert row(piece("Rose", 50), piece("Street", 115)) == ["Rose", "Street"]


def test_persian_letters_and_figures():
    assert scripts.as_written("كافي", "IR") == "کافی" and scripts.as_written("كافي", "EG") == "كافي"
    assert scripts.figures("۸۰ ٤٥٫٥") == "80 45.5"
    assert scripts.folded("إِلى الكويت") == scripts.folded("الی الکویت")


def test_a_plate_in_arabic_letters_is_a_plate_also_with_the_country_on_it():
    for plate in ("11 ب 222 ایران 33", "۱۱ب۲۲۲ ایران ۳۳", "أ ب ج 1234", "11ب222"):
        assert scripts.plate(plate) and lettering.is_plate(plate), plate
    for sign in ("۵۰۰ م", "کم 300", "خیابان ۱۲", "ایران", "میدان ۷ تیر", "Gate 12"):
        assert not scripts.plate(sign), sign


class Shelf:
    """A machine with these readers."""

    def __init__(self, *here):
        self.here, self.asked = {f"reader_{one}" for one in here}, []

    def has(self, key):
        return key in self.here

    def want(self, key, *a, **k):
        self.asked.append(key)
        return key in self.here


def nets(knows, *here):
    strip = np.zeros((24, 120, 3), np.uint8)
    out = SimpleNamespace(abilities=Shelf(*here), unread=deque(), strip=strip, tried=[])
    out._line = lambda reader, *a: out.tried.append(reader) or (("выход", 0.95) if reader == f"reader_{knows}" else ("хl", 0.4))
    return out


def test_the_country_says_it_first_then_the_title():
    assert scripts.Letters(nets("", "arabic")).ask("IR") == "arabic"
    assert scripts.Letters(nets("", "arabic")).ask("", "رانندگی در شهر") == "arabic"
    assert scripts.Letters(nets("", "latin")).ask("DE") == "latin"
    assert scripts.Letters(nets("", "latin")).ask("US", "Driving downtown") == ""


def test_what_nobody_could_read_says_it_where_the_country_does_not():
    """A street in Germany with signs in Russian: two that are read plainly in letters of their own, and the reader is asked from then on."""
    n = nets("eslav", "latin", "eslav", "arabic")
    letters = scripts.Letters(n)
    n.unread.append((n.strip, 0.5))
    assert letters.ask("DE") == "latin"
    n.unread.append((n.strip, 0.5))
    letters.ask("DE")
    assert letters.ask("DE") == "latin eslav"
    tried = len(n.tried)
    assert letters.ask("DE") == "latin eslav" and len(n.tried) == tried         # nothing new: nothing is tried
    letters.clear()
    assert letters.ask("DE") == "latin"


def test_one_reader_is_fetched_for_what_is_hopeless_and_none_where_the_country_is_known():
    n = nets("")
    letters = scripts.Letters(n)
    for _ in range(scripts.AT_LEAST):
        n.unread.append((n.strip, 0.3))
    assert letters.ask("") == "" and letters.ask("") == "" and n.abilities.asked == ["reader_arabic"]
    n = nets("", "latin")
    for _ in range(scripts.AT_LEAST):
        n.unread.append((n.strip, 0.3))
    scripts.Letters(n).ask("DE")
    assert n.abilities.asked == ["reader_latin"]


def test_a_second_reader_is_asked_only_where_the_first_two_are_not_sure():
    n = Nets(SimpleNamespace(has=lambda key: True))
    asked = []
    says = {"reader": ("Cafe", 0.7), "reader_latin": ("Café", 0.97), "reader_arabic": ("كافيه", 0.96)}
    n._line = lambda reader, *a: asked.append(reader) or says[reader]
    assert n.line(None, letters="latin arabic") == ("Café", 0.97) and asked == ["reader", "reader_latin"]
    says["reader_latin"] = ("Cofe", 0.6)
    assert n.line(None, letters="latin arabic") == ("كافيه", 0.96)


def test_what_sort_of_place_it_is_stands_first_in_persian_and_arabic():
    t = tongues.Translator(Shelf())
    assert t.english("داروخانه گلستان", "IR")[:2] == ("Pharmacy: گلستان", "fa")
    assert t.english("بانك گلستان", "IR").english == "Bank: گلستان"
    assert t.english("صيدلية النور", "EG")[:2] == ("Pharmacy: النور", "ar")
    assert t.english("بیمارسنان", "IR").english == "Hospital"                # one dot fewer
    assert t.english("گلستان", "IR") is None


def test_the_map_has_the_persian_letters_and_the_reader_gave_the_arabic_ones():
    from aurelia.mind import premises
    answer = [{"name": "کافه گلستان", "lat": "35.7", "lon": "51.4", "category": "amenity", "type": "cafe", "address": {"city": "Tehran", "country_code": "ir"}}]
    found = premises.find("كافه گلستان", near=(35.7, 51.4), country="IR", ask=lambda *a, **k: answer)
    assert found is not None and found.kind == "café"
    assert premises.find("بيمارستان", near=(35.7, 51.4), country="IR", ask=lambda *a, **k: answer) is None          # a hospital, and not whose


def test_no_arabic_translator_is_asked_about_persian():
    """Most of the letters are the same and hardly a word is: what came out of it was never written there."""
    shelf = Shelf()
    tongues.Translator(shelf).english("لطفا درب را ببندید گچ", "")
    tongues.Translator(shelf).english("لطفا درب را ببندید", "IR")
    assert not shelf.asked and tongues.tongue("كافي", "IR") == "fa" and tongues.tongue("كافي", "EG") == "ar"
    tongues.Translator(shelf).english("الرجاء إغلاق الباب", "EG", read=0.7)
    assert not shelf.asked                                                          # read badly: a dot more or less is another word
    tongues.Translator(shelf).english("الرجاء إغلاق الباب", "EG", read=0.95)
    assert shelf.asked == ["translate_ar"]
