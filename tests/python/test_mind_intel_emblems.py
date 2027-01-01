"""Flags, builder's plates, railways and their numbers: only what the plate says, and what stands in an article beside the same name."""

import pytest

from aurelia.mind import intel_emblems as emblems
from aurelia.mind.intel import Piece, Tools

FORGE = {"title": "Norrvik Locomotive Works", "index": 1, "description": "Norwegian manufacturer", "extract": "Norrvik Locomotive Works was a Norwegian manufacturer of steam locomotives based in Bergen, Norway. It closed in 1931.",
         "fullurl": "https://en.wikipedia.org/wiki/Norrvik_Locomotive_Works"}
LINE = {"title": "Vestmark Coast Railway", "index": 2, "description": "railway company in Norway", "extract": "The Vestmark Coast Railway (VCR) was a railway in Norway between two towns.", "fullurl": "https://en.wikipedia.org/wiki/Vestmark_Coast_Railway",
        "coordinates": [{"lat": 60.1, "lon": 5.5}]}


def web(pages=(), rows=(), asked=None):
    def ask(address, params, **more):
        if asked is not None:
            asked.append((address, params))
        return {"query": {"search": list(rows)}} if params.get("list") == "search" else {"query": {"pages": list(pages)}}
    return Tools(web=ask)


def test_a_plate_is_taken_apart():
    assert emblems.plate("THE NORRVIK LOCOMOTIVE WORKS 40312 BERGEN") == {"who": "NORRVIK LOCOMOTIVE WORKS", "number": "40312", "rest": "BERGEN"}
    assert emblems.plate("Halden & Sons Ltd No. 2375 Leith 1908") == {"who": "Halden & Sons Ltd", "number": "2375", "year": "1908", "rest": "Leith"}
    assert emblems.plate("Lokomotivfabrik Adler Nr. 1921") == {"who": "Lokomotivfabrik Adler", "number": "1921"}
    assert emblems.plate("Northern Forge Works 1921") == {"who": "Northern Forge Works", "either": "1921"}          # a year or a number: nothing says which


def test_the_words_of_the_trade_are_put_right_and_names_are_left():
    assert emblems._mended("NORRVIH LOCOM0TIVE WDRKS") == "NORRVIH LOCOMOTIVE WORKS"
    assert emblems._mended("Bergen 1908") == "Bergen 1908"


def test_who_built_it_and_where_is_told_with_its_place_on_the_map():
    found = emblems.look(Piece("t1", "THE NORRVIH LOCOM0TIVE WORKS 40312", on="train"), web([FORGE]))
    assert found.what == "Builder's plate" and found.name == "Norrvik Locomotive Works" and found.sure
    assert found.rows["Works number"] == "40312" and "Class" not in found.rows and "Named in" not in found.rows
    assert found.rows["Works at"].startswith("Bergen") and abs(found.spots[0]["lat"] - 60.39) < 0.2
    assert found.line.startswith("Norrvik Locomotive Works was") and found.sources == ["Wikipedia"]


def test_an_article_is_named_only_when_the_very_number_stands_in_it():
    rows = [{"title": "Other class", "snippet": "forty engines, numbers 140312 and 40,312"}, {"title": "VCR class 7", "snippet": 'built by <span class="searchmatch">Norrvik</span> (works number <span>40312</span>) in 1929'}]
    found = emblems.look(Piece("t1", "NORRVIK LOCOMOTIVE WORKS 40312", on="train"), web([FORGE], rows))
    assert found.rows["Named in"] == "VCR class 7" and any(label == "Article" for label, _ in found.links)
    found = emblems.look(Piece("t1", "NORRVIK LOCOMOTIVE WORKS 40312", on="train"), web([FORGE], rows[:1]))
    assert "Named in" not in found.rows


def test_a_maker_nobody_wrote_about_is_what_the_plate_says_and_not_the_nearest_article():
    other = {**FORGE, "title": "Sandefjord Motor Company"}
    found = emblems.look(Piece("t1", "QUILLFORD ENGINE WORKS 812"), web([other]))
    assert found.name == "Quillford Engine Works" and not found.sure and not found.spots and not found.line
    assert emblems.look(Piece("t1", "QUILLFORD ENGINE WORKS 812"), Tools()).rows == {"Works number": "812"}


def test_what_is_no_plate_is_left_to_others():
    asked = []
    for text, on in (("Bar Central", ""), ("FISH & CHIPS", ""), ("36", "car"), ("Halden & Sons Ltd", "car"), ("EXIT", "train"), ("761", ""), ("", "train")):
        assert emblems.look(Piece("t1", text, on=on), web([FORGE, LINE], asked=asked)) is None
    assert not asked
    assert emblems.look(Piece("t1", "AB 12345", on="train", plate=True), web([LINE], asked=asked)) is None and not asked


def test_initials_on_an_engine_are_a_railway_of_that_country_or_nothing():
    piece = Piece("t1", "V.C.R.", on="train", country="NO", beside=("418",), carrier_is="steam locomotive")
    found = emblems.look(piece, web([{**LINE, "title": "VCR", "description": "recorder", "extract": "The videocassette recorder stores pictures on tape.", "index": 1}, LINE]))
    assert found.what == "Railway" and found.name == "Vestmark Coast Railway" and found.rows["On the side"] == "V.C.R."
    assert found.spots == [{"lat": 60.1, "lon": 5.5, "label": "Vestmark Coast Railway"}] and any("418" in tie for tie in found.ties)
    abroad = Piece("t1", "VCR", on="train", country="JP")
    assert emblems.look(abroad, Tools(web=lambda address, params, **more: {"query": {"pages": [LINE] if address.startswith("https://en.") else []}})) is None


def test_the_encyclopedia_of_the_country_is_asked_when_the_english_one_knows_nothing():
    asked = []
    page = {"title": "Ferrovia Verdemar", "extract": "A Ferrovia Verdemar era uma ferrovia.", "fullurl": "https://pt.wikipedia.org/wiki/Ferrovia_Verdemar"}

    def ask(address, params, **more):
        asked.append(address)
        return {"query": {"pages": [page] if address.startswith("https://pt.") else []}}
    found = emblems.look(Piece("t1", "VERDEMAR", on="train", country="PT"), Tools(web=ask))
    assert found.name == "Ferrovia Verdemar" and [a.split(".")[0] for a in asked] == ["https://en", "https://pt"]


def test_a_number_is_told_with_the_name_beside_it_or_not_at_all():
    assert emblems.look(Piece("t1", "418", on="train"), web()) is None
    rows = [{"title": "VCR class 7", "snippet": "Vestmark No. 418 is kept at the museum"}]
    found = emblems.look(Piece("t1", "418", on="train", beside=("VESTMARK",), carrier_is="steam locomotive"), web(rows=rows))
    assert found.what == "Locomotive number" and found.rows["Beside it"] == "VESTMARK" and found.rows["Named in"] == "VCR class 7"


def test_a_net_that_fails_leaves_what_the_plate_says():
    def ask(*args, **more):
        raise OSError
    found = emblems.look(Piece("t1", "NORRVIK LOCOMOTIVE WORKS 40312"), Tools(web=ask))
    assert found.rows == {"Works number": "40312"} and not found.sure
    assert emblems.look(Piece("t1", "VESTMARK", on="train"), Tools(web=ask)) is None


@pytest.mark.parametrize("country, tie", [("SE", "flag of the country the video is in, Sweden"), ("NO", "not the flag of Norway, where the video is"), ("", "")])
def test_a_flag_is_tied_to_the_place_of_the_video(country, tie):
    found = emblems.look(Piece("f1", "SE", on="flag", country=country), Tools())
    assert found.what == "Flag" and found.name == "Sweden" and found.sure and found.spots[0]["label"].startswith("Stockholm")
    assert found.ties == ([tie] if tie else [])


def test_a_flag_that_cannot_be_told_is_a_flag():
    from test_mind_flags import bands, hung
    picture, (x, y, w, h) = hung(bands("byr", True))
    found = emblems.look(Piece("f1", "", on="flag", picture=picture[y:y + h, x:x + w]), Tools())
    assert found.name == "A flag" and not found.sure and "Romania" in found.rows["It may be"]
    assert emblems.look(Piece("f1", "ZZ", on="flag"), Tools()) is None and emblems.look(Piece("f1", "", on="flag"), Tools()) is None
