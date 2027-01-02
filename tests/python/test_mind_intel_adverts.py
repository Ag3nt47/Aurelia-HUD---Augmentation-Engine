"""An advertisement: whom it is for, its website, its place, and nothing when the name could be anybody's. Every firm here is made up."""

from datetime import date
from types import SimpleNamespace

import pytest

from aurelia.mind import intel_adverts as adverts
from aurelia.mind.intel import Piece, Tools

SPOT = (48.2, 16.4)


def item(label, line, *, kind="Q4830453", aliases=(), site="", home=None, seat="", enwiki="", since="", ended=False, more=None, fame=0):
    say = lambda value, **extra: {"mainsnak": {"datavalue": {"value": value}}, "rank": "normal", **extra}      # noqa: E731
    claims = {"P31": [say({"id": kind})], **(more or {})}
    if site:
        claims["P856"] = [say(site)]
    if seat:
        claims["P159"] = [say({"id": seat}, qualifiers={"P625": [{"datavalue": {"value": {"latitude": home[0], "longitude": home[1]}}}]} if home else {})]
    if since:
        claims["P571"] = [say({"time": f"+{since}-00-00T00:00:00Z"})]
    if ended:
        claims["P576"] = [say({"time": "+1999-00-00T00:00:00Z"})]
    return {"labels": {"en": {"value": label}}, "aliases": {"en": [{"value": one} for one in aliases]}, "descriptions": {"en": {"value": line}}, "claims": claims,
            "sitelinks": {**{f"{n}wiki": {"title": label} for n in range(fame)}, **({"enwiki": {"title": enwiki}} if enwiki else {})}}


SEAT = {"labels": {"en": {"value": "Oberdorf"}}, "claims": {"P625": [{"mainsnak": {"datavalue": {"value": {"latitude": 48.3, "longitude": 16.3}}}}]}}


class Web:
    """Wikidata and the open map, as far as they are made up here."""

    def __init__(self, things=None, map_=()):
        self.things, self.map, self.asked = things or {}, list(map_), []

    def __call__(self, address, params=None, **more):
        self.asked.append((address, dict(params or {})))
        if "nominatim" in address:
            return [one for one in self.map if adverts._flat(one["name"]) == adverts._flat(params["q"].split(",")[0])]
        if params["action"] == "wbsearchentities":
            want = adverts._flat(params["search"])
            return {"search": [{"id": key, "label": one["labels"]["en"]["value"], "match": {"text": one["labels"]["en"]["value"]}}
                               for key, one in self.things.items() if key != "Q9" and any(adverts._flat(name).startswith(want) for name in adverts._called(one))]}
        if params["action"] == "wbgetentities":
            return {"entities": {key: self.things[key] for key in params["ids"].split("|") if key in self.things}}
        words = [word.split("~")[0] for word in params["srsearch"].split()]
        return {"query": {"search": [{"title": key} for key, one in self.things.items()
                                     if key != "Q9" and all(any(adverts._off(word, part, 2) <= 2 for name in adverts._called(one) for part in adverts.bare(name).split()) for word in words)]}}


def door(name, lat=48.21, lon=16.41, site="", brand="", road="Long Street"):
    return {"name": name, "lat": str(lat), "lon": str(lon), "category": "shop", "type": "supermarket", "address": {"road": road, "house_number": "4", "city": "Oberdorf", "country_code": "at"},
            "extratags": {key: value for key, value in (("website", site), ("brand", brand)) if value}}


@pytest.fixture(autouse=True)
def nothing_kept():
    adverts._kept.clear()


def piece(text, on="tram", lines=None, score=0.95, **more):
    return Piece("t1", text, tuple(lines) if lines else (text,), score, on=on, **{"country": "AT", "town": "Oberdorf", "spot": SPOT, **more})


BREWERY = item("Zumbrauer Bier", "Austrian brewery in Oberdorf", site="http://www.zumbrauer.at", seat="Q9", home=(48.3, 16.3), enwiki="Zumbrauer Bier")


def test_a_firm_on_a_tram_brings_its_site_its_home_and_a_sentence():
    lookup = SimpleNamespace(about=lambda name, sort="", news=True: SimpleNamespace(title=name, text="Zumbrauer Bier is a brewery in Oberdorf. It is old.", page="https://en.wikipedia.org/wiki/Zumbrauer"))
    found = adverts.look(piece("ZUMBRAUER BIER"), Tools(web=Web({"Q1": BREWERY, "Q9": SEAT}), lookup=lookup))
    assert found.name == "Zumbrauer Bier" and found.site == "https://www.zumbrauer.at" and found.sure
    assert found.line == "Zumbrauer Bier is a brewery in Oberdorf." and "Wikipedia" in found.sources and "Wikidata" in found.sources
    assert found.rows["At home in"] == "Oberdorf" and found.spots == [{"lat": 48.3, "lon": 16.3, "label": "Zumbrauer Bier, head office"}]


def test_the_branch_near_the_picture_comes_before_the_head_office():
    web = Web({"Q1": BREWERY, "Q9": SEAT}, [door("Zumbrauer Bier", 48.29, 16.5, "https://zumbrauer.at/far", road="Far Road"), door("Zumbrauer Bier", site="https://zumbrauer.at")])
    found = adverts.look(piece("Zumbrauer Bier"), Tools(web=web))
    assert found.rows["Where"] == "Long Street 4, Oberdorf" and found.spots[0]["lat"] == 48.21 and "At home in" not in found.rows


def test_the_encyclopedias_page_of_something_else_is_not_told():
    lookup = SimpleNamespace(about=lambda name, sort="", news=True: SimpleNamespace(title="Zumbrauer", text="Zumbrauer is a surname.", page=""))
    found = adverts.look(piece("ZUMBRAUER BIER"), Tools(web=Web({"Q1": BREWERY, "Q9": SEAT}), lookup=lookup))
    assert found.line == "Austrian brewery in Oberdorf." and "Wikipedia" not in found.sources


@pytest.mark.parametrize("text, things", [
    ("Novotny", {"Q1": item("Novotny", "Austrian company"), "Q2": item("Novotny", "family name", kind="Q101352")}),            # a surname, and a firm of that name somewhere
    ("Meadow", {"Q1": item("Meadow", "software company in Ohio"), "Q2": item("meadow", "field vegetated by grass", kind="Q1")}),        # an ordinary word
    ("Oberdorf", {"Q1": item("Oberdorf", "manufacturer of pumps"), "Q2": item("Oberdorf", "town in Austria", kind="Q3957")}),
    ("KLB", {"Q1": item("KLB", "Austrian company")}),                                                                       # three letters are many things
    ("Zumbra", {"Q1": BREWERY}),                                                                                           # the beginning of a name is not the name
    ("Karl Huber", {"Q1": item("Karl Huber", "Austrian politician", kind="Q5")}),                                          # a person is not looked into
    ("Lutz Weber", {"Q1": item("Lutz Weber", "Austrian singer", kind="Q5")}),                                              # a singer without a concert: anybody of that name
    ("Trelavo", {"Q1": item("Trelavo", "Italian company"), "Q2": item("Trelavo", "Chilean bank")}),                         # two firms, and nothing says which
    ("Trelavo", {"Q1": item("Trelavo", "defunct Italian company")}),
    ("Trelavo", {"Q1": item("Trelavo", "Italian company", ended=True)}),
    ("Trelavo", {"Q1": item("Trelavo", "Chilean company")}),                                                                # one firm, far away, that few know of
    ("Smooth 12.5.2030", {"Q1": item("Smooth", "American band", kind="Q215380"), "Q2": item("smooth", "texture", kind="Q1")}),
    ("Trelavo", {}),
    ("TICKETS", {"Q1": item("Tickets", "Spanish company")}),
    ("36", {"Q1": item("36", "company")}),
])
def test_a_name_that_could_be_anybodys_is_left_out(text, things):
    assert adverts.look(piece(text), Tools(web=Web(things))) is None


def test_a_firm_from_far_away_counts_when_the_world_knows_it():
    found = adverts.look(piece("TRELAVO"), Tools(web=Web({"Q1": item("Trelavo", "Chilean company", fame=40)})))
    assert found.name == "Trelavo" and not found.sure
    assert adverts.look(piece("TRELAVO COLA"), Tools(web=Web({"Q1": item("Trelavo Cola", "soft drink", fame=40)}))).sure


def test_a_surname_counts_with_a_branch_near_by_or_with_its_address_beside_it():
    things = {"Q1": item("Novotny", "Austrian supermarket chain", site="https://www.novotny.at/"), "Q2": item("Novotny", "family name", kind="Q101352")}
    assert adverts.look(piece("Novotny"), Tools(web=Web(things, [door("Novotny", site="https://novotny.at")]))).name == "Novotny"
    adverts._kept.clear()
    assert adverts.look(piece("Novotny", on="tram"), Tools(web=Web(things, [door("Novotny", site="https://pub-novotny.at")]))) is None      # a pub of that name is not the chain
    adverts._kept.clear()
    found = adverts.look(piece("Novotny www.novotny.at", lines=("Novotny", "www.novotny.at")), Tools(web=Web(things)))
    assert found.site == "https://novotny.at" and found.name == "Novotny" and found.what == "Advertisement"


def test_a_slip_of_the_reader_needs_the_only_near_name_and_a_second_witness():
    things = {"Q1": BREWERY, "Q9": SEAT}
    assert adverts.look(piece("ZUMBPAUER BIFR"), Tools(web=Web(things))) is None
    adverts._kept.clear()
    found = adverts.look(piece("ZUMBPAUER BIFR"), Tools(web=Web(things, [door("Zumbrauer Bier", site="https://zumbrauer.at")])))
    assert found.name == "Zumbrauer Bier" and not found.sure
    adverts._kept.clear()                                                   # a second name as near as the first: not known which
    both = {**things, "Q2": item("Zumbpauer Bier", "Austrian brewery"), "Q3": item("Zumbrauer Bifr", "Danish brewery")}
    both.pop("Q1")
    assert adverts.look(piece("ZUMBPAUER BIFR"), Tools(web=Web(both, [door("Zumbrauer Bifr")]))) is None


def test_short_names_are_never_mended():
    assert adverts.allowed("Lidel") == 0 and adverts.allowed("Trelavo") == 1 and adverts.allowed("Zumbrauer Bier") == 2
    assert adverts._off("mirlatonnet", "mirlatonner", 2) == 1 and adverts._off("trelavonia", "zumbrauer", 2) == 3


def test_accents_that_the_reader_missed_are_no_slip():
    things = {"Q1": item("Žluťák Pekárny", "Austrian company", site="https://zlutak.at", home=(48.3, 16.3), seat="Q9"), "Q9": SEAT}
    found = adverts.look(piece("ZLUTAK PEKARNY"), Tools(web=Web(things)))
    assert found.name == "Žluťák Pekárny" and found.sure


def test_a_concert_poster_tells_whom_when_and_where_but_not_where_the_performer_lives(monkeypatch):
    things = {"Q1": item("Mirla Tonn", "Austrian singer", kind="Q5", site="https://mirlatonn.com"), "Q2": item("Mirla Tonn", "album by Mirla Tonn")}
    web = Web(things, [door("Zirkel Arena", site="https://zirkel.at")])
    found = adverts.look(piece("MIRLA TONM 18.11.2010 ZIRKEL ARENA OBERDORF", lines=("MIRLA TONM", "18.11.2010", "ZIRKEL ARENA OBERDORF")), Tools(web=web))
    assert found is None or found.name != "Mirla Tonn"                      # the singer and the album are as near, and a poster that was misread does not choose
    adverts._kept.clear()
    things.pop("Q2")
    found = adverts.look(piece("MIRLA TONM 18.11.2010 ZIRKEL ARENA OBERDORF", lines=("MIRLA TONM", "18.11.2010", "ZIRKEL ARENA OBERDORF")), Tools(web=web))
    assert found.name == "Mirla Tonn" and not found.sure and found.site == "https://mirlatonn.com"
    assert found.rows["When"] == "18 November 2010, past" and found.rows["Where"].startswith("Zirkel Arena, Long Street 4") and found.spots[0]["label"] == "Zirkel Arena"
    assert "At home in" not in found.rows and len(found.rows) <= 4


def test_what_is_printed_on_it():
    says = adverts.printed("Firma Zum www.zum-brauer.at Tel. +43 1 234 56 78 od 12.5.2030 za 199 Kč", "AT")
    assert says.sites == ["zum-brauer.at"] and says.phones == ["+43 1 234 56 78"] and says.day == date(2030, 5, 12) and says.prices == ["199 Kč"]
    assert adverts.printed("zumbrauer.at", "AT").sites == ["zumbrauer.at"] and adverts.printed("www. zumbrauer. at", "DE").sites == ["zumbrauer.at"]
    for text in ("18.11.2010", "Dr.No", "St.Co", "7095", "3.50", "Mo-Fr 8.00-18.30", "No.it"):
        says = adverts.printed(text, "AT")
        assert not says.sites and not says.phones, text
    assert adverts.printed("info@zumbrauer.at", "AT").sites == ["zumbrauer.at"] and not adverts.printed("karl.huber@gmail.com", "AT").sites


def test_an_address_read_badly_is_shown_and_not_opened():
    found = adverts.look(piece("www.zurnbrauer.at", score=0.8), Tools(web=Web()))
    assert not found.site and not found.sure and "not read surely" in found.rows["Printed"]
    found = adverts.look(piece("www.zumbrauer.at", score=0.97), Tools())
    assert found.site == "https://zumbrauer.at" and found.sure


def test_who_sells_his_own_car_is_left_alone():
    web = Web()
    assert adverts.look(piece("ZU VERKAUFEN 0664 123 45 67", on="car"), Tools(web=web)) is None and not web.asked


class Said(SimpleNamespace):
    pass


def test_a_slogan_in_another_language_is_told_in_english_without_a_name():
    translator = SimpleNamespace(english=lambda text, land, read=1.0: Said(english="We do not put up with it", exact=False))
    found = adverts.look(piece("WIR FINDEN UNS NICHT AB"), Tools(web=Web(), translator=translator))
    assert found.english == "We do not put up with it" and found.what == "Advertisement" and not found.sure and not found.site and not found.spots
    common = SimpleNamespace(english=lambda text, land, read=1.0: Said(english="Exit", exact=True))
    assert adverts.look(piece("AUSGANG HIER"), Tools(web=Web(), translator=common)) is None
    assert adverts.look(piece("WIR FINDEN UNS NICHT AB", on=""), Tools(web=Web(), translator=translator)) is None          # a sentence on a wall may be anything


def test_the_sign_over_a_shops_own_door_is_left_to_the_map():
    web = Web({"Q1": BREWERY, "Q9": SEAT}, [door("Zumbrauer Bier", site="https://zumbrauer.at")])
    assert adverts.look(piece("Zumbrauer Bier", on=""), Tools(web=web)) is None
    assert adverts.look(piece("Zumbrauer Bier", on="tram"), Tools(web=web)) is not None


def test_a_plate_and_an_offline_computer_ask_nobody():
    web = Web({"Q1": BREWERY})
    assert adverts.look(piece("ZUMBRAUER BIER", plate=True), Tools(web=web)) is None
    assert adverts.look(piece("ZUMBRAUER BIER"), Tools(web=web, online=False)) is None and not web.asked


def test_a_silent_net_costs_the_name_and_not_what_is_printed():
    def silent(*_, **__):
        raise OSError("no")
    found = adverts.look(piece("Zumbrauer Bier www.zumbrauer.at", lines=("Zumbrauer Bier", "www.zumbrauer.at")), Tools(web=silent))
    assert found.site == "https://zumbrauer.at" and not adverts._kept
    assert adverts.look(piece("Zumbrauer Bier"), Tools(web=silent)) is None


def test_the_same_name_is_asked_for_once_and_nothing_of_the_person_goes_along():
    web = Web({"Q1": BREWERY, "Q9": SEAT})
    adverts.look(piece("ZUMBRAUER BIER", title="Somebody's holiday"), Tools(web=web))
    asked = len([one for one in web.asked if "wikidata" in one[0]])
    adverts.look(piece("ZUMBRAUER BIER"), Tools(web=web))
    assert len([one for one in web.asked if "wikidata" in one[0]]) == asked <= 4
    assert "holiday" not in str(web.asked)


def test_an_address_that_is_no_plain_website_is_not_opened():
    assert adverts._secure("http://firma.at/a") == "https://firma.at/a"
    assert not adverts._secure("javascript:alert(1)") and not adverts._secure("https://firma.at/\" onclick=") and not adverts._secure("ftp://firma.at")


@pytest.mark.parametrize("line, kind", [("bank in New York City", "firm"), ("Czech radio station", "product"), ("German family business, maker of hats", "firm"), ("album by The Somebodies", ""), ("town in Austria", ""),
                                        ("family name", ""), ("railway station in Oberdorf", ""), ("former Austrian bank", ""), ("English singer (1950-2020)", "performer"), ("political party in Austria", "party"), ("texture", "")])
def test_what_something_is_goes_by_its_description(line, kind):
    assert adverts._sort(line) == kind


def test_a_known_performer_on_a_tram_is_told_of_as_likely_and_a_name_on_a_van_is_not():
    things = {"Q1": item("Mirla Tonner", "Austrian singer", kind="Q5", fame=40)}
    found = adverts.look(piece("MIRLA TONNEX", score=0.82), Tools(web=Web(things)))
    assert found.name == "Mirla Tonner" and not found.sure and not found.spots
    for on in ("van", "car", "taxi", ""):
        adverts._kept.clear()
        assert adverts.look(piece("MIRLA TONNER", on=on), Tools(web=Web(things))) is None


def test_a_capital_i_in_an_address_of_small_letters_is_an_l():
    assert adverts.printed("www.sport-Ijubljana.si", "SI").sites == ["sport-ljubljana.si"]
    assert adverts.printed("www.IKEA.com").sites == ["ikea.com"]
