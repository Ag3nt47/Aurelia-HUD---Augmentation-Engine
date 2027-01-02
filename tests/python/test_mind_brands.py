"""Shops and makes by name, also where a letter was misread."""

from aurelia.mind import brands, intel_brands
from aurelia.mind.intel import Piece, Tools


def test_a_shop_is_known_although_letters_are_missing():
    found = brands.likely("MARKSPENOR", "GB")
    assert found is not None and found.name == "Marks & Spencer" and found.alike < 1
    assert brands.likely("MARKS & SPENCER", "GB").alike == 1


def test_what_is_only_near_is_left_alone():
    assert brands.likely("andlines", "SE") is None                  # its beginning is out of the picture
    assert brands.likely("behold", "GB") is None
    assert brands.likely("MARKSPENOR") is None                      # no country, and so nothing to choose from
    assert brands.likely("12345678", "GB") is None


def test_a_word_is_a_shop_only_where_there_is_one():
    assert brands.likely("Boots", "GB").kind == "chemist"
    assert brands.likely("Boots", "SI") is None


def test_half_a_name_is_told_by_what_was_found_in_the_same_video():
    assert brands.among("BrightonHo", ["Brighton & Hove Buses", "Hove"]) == "Brighton & Hove"
    assert brands.among("Brighton", ["Brighton & Hove Buses"]) == ""
    assert brands.among("andlines", ["Scandlines"]) == ""


def test_the_reader_says_what_it_read_and_asks_for_the_website_only():
    asked = []

    def web(address, params=None, **more):
        asked.append(params)
        return {"claims": {"P856": [{"rank": "normal", "mainsnak": {"datavalue": {"value": "http://shop.example"}}}]}}
    found = intel_brands.look(Piece("k", "MARKSPENOR", ("MARKSPENOR",), 0.9, country="GB"), Tools(web))
    assert found.name == "Marks & Spencer" and found.rows["Read as"] == "MARKSPENOR" and not found.sure
    assert found.site == "https://shop.example" and len(asked) == 1 and asked[0]["property"] == "P856"
    assert intel_brands.look(Piece("k", "MARKSPENOR", ("MARKSPENOR",), 0.9, country="GB", plate=True), Tools(web)) is None
