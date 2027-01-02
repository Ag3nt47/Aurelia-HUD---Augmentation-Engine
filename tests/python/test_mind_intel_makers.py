"""Whose name stands on a ship, a truck or a machine. The web here is made up, and so are the firms."""

import pytest

from aurelia.mind import intel_makers as makers
from aurelia.mind.intel import Piece, Tools


def item(key):
    return {"id": key}


def claim(value, rank="normal", **qualifiers):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}, "qualifiers": {name: [{"datavalue": {"value": held}}] for name, held in qualifiers.items()}}


def year(text):
    return {"time": f"+{text}-00-00T00:00:00Z", "precision": 9}


ITEMS = {
    "Q1": ("Nordsund Line", "Norwegian shipping company", {"P159": [claim(item("Q20"))], "P571": [claim(year("1959"))], "P856": [claim("http://www.nordsund.example/")], "P17": [claim(item("Q30"))]}, 12),
    "Q2": ("MS Nordsund Star", "cruiseferry owned by the shipping company Nordsund Line",
           {"P137": [claim(item("Q1"))], "P532": [claim(item("Q21"))], "P729": [claim(year("2008"))], "P176": [claim(item("Q22"))], "P458": [claim("9000000")]}, 6),
    "Q3": ("Aurora Nova", "ferry", {"P137": [claim(item("Q40"))], "P504": [claim(item("Q21"))]}, 3),
    "Q4": ("Windrose", "sailing yacht built in 1990", {"P532": [claim(item("Q21"))], "P137": [claim(item("Q40"))]}, 3),
    "Q5": ("Gripwell", "tyre manufacturer", {"P159": [claim(item("Q20"), P625={"latitude": 51.5, "longitude": 7.5})], "P856": [claim("https://gripwell.example")]}, 30),
    "Q6": ("Gripwell", "village in Kent", {}, 4),
    "Q7": ("Fizzo", "soft drink brand", {}, 50),
    "Q20": ("Havnby", "town", {"P625": [claim({"latitude": 59.1, "longitude": 10.2})]}, 20),
    "Q21": ("Sundvik", "port town", {"P625": [claim({"latitude": 60.1, "longitude": 20.0})]}, 20),
    "Q22": ("Sundvik Yard", "shipyard", {}, 3), "Q30": ("Norway", "country", {}, 300), "Q40": ("Jane Roe", "businesswoman", {}, 1),
}


class Web:
    def __init__(self, lists=None, broken=False):
        self.asked, self.lists, self.broken = [], lists or {}, broken

    def __call__(self, address, params=None, **_):
        params = params or {}
        self.asked.append((address, params))
        if self.broken:
            raise OSError("the line is down")
        if "summary" in address:
            return {"extract": "Nordsund Line is a shipping company that runs ferries across the sound. It has more."}
        if params["action"] == "wbsearchentities":
            return {"search": [{"id": key, "label": label, "description": about, "match": {"text": label.removeprefix("MS ")}} for key, (label, about, *_) in ITEMS.items()
                               if makers.flat(params["search"]) in makers.flat(label)]}
        if params["action"] == "wbgetentities":
            return {"entities": {key: {"labels": {"en": {"value": ITEMS[key][0]}}, "aliases": {"en": [{"value": ITEMS[key][0].removeprefix("MS ")}]}, "descriptions": {"en": {"value": ITEMS[key][1]}}, "claims": ITEMS[key][2],
                                       "sitelinks": {f"w{n}": {"title": "x"} for n in range(ITEMS[key][3])} | ({"enwiki": {"title": "Nordsund Line"}} if key == "Q1" else {})} for key in params["ids"].split("|")}}
        if params["action"] == "wbgetclaims":
            return {"claims": {"P625": ITEMS[params["entity"]][2].get("P625", [])}}
        if params.get("list") == "search":
            firm = params["srsearch"].split("=")[1]
            return {"query": {"search": [{"title": key} for key, (_, _, claims, _) in ITEMS.items() if any(one["mainsnak"]["datavalue"]["value"] == item(firm) for one in claims.get("P137", []))]}}
        return {"query": {"categorymembers": [{"title": name} for name in self.lists.get(params["cmtitle"], [])]}}


@pytest.fixture(autouse=True)
def fresh():
    makers.forget()
    yield
    makers.forget()


LISTS = {"Category:Ferry companies of Norway": ["Nordsund Line", "Fjellvik Ferries", "Skarhamn Line (1950)"]}


def test_a_line_on_a_ships_side_brings_up_the_firm_and_which_ship_it_is():
    found = makers.look(Piece("t1", "NORDSUNDLINE", score=0.95, on="boat", country="NO", town="Havnby", title="Ferry Nordsund Star in the harbour", carrier_is="cruise ship"), Tools(web=Web()))
    assert found.name == "Nordsund Line" and found.what == "Operator" and found.sure and found.site == "https://www.nordsund.example/"
    assert found.rows["Ship"] == "Nordsund Star · built 2008 · home port Sundvik" and found.rows["Head office"] == "Havnby, Norway" and len(found.rows) <= 4
    assert found.line == "Nordsund Line is a shipping company that runs ferries across the sound."
    assert [spot["label"] for spot in found.spots] == ["Nordsund Line, head office in Havnby", "Sundvik, home port of Nordsund Star"]
    assert "Nordsund Star is one of its ships" in found.ties and any("where the video is" in tie for tie in found.ties)


def test_letters_that_were_missed_are_mended_by_a_public_list():
    web = Web(LISTS)
    found = makers.look(Piece("t1", "NRDSUND LNE", score=0.8, on="boat", country="NO"), Tools(web=web))
    assert found.name == "Nordsund Line" and found.rows["Read as"] == "NRDSUND LNE"
    far = makers.look(Piece("t2", "QRSUND LNE", score=0.7, on="boat", country="NO"), Tools(web=web))
    assert far is None or not far.sure
    assert makers.look(Piece("t3", "KJOLEN", score=0.9, on="boat", country="NO"), Tools(web=web)) is None


def test_a_reading_between_two_names_is_neither():
    assert makers.nearest_name("TORLINE", ["Torvline", "Torsline"]) == ("", 1.0)
    assert makers.nearest_name("TORVLNE", ["Torvline", "Sundline"])[0] == "Torvline"
    assert makers.nearest_name("LINE", ["Torvline"]) == ("", 1.0)
    assert makers.off_by("TORVLNE", "Torvline") < makers.off_by("TORLINE", "Torvline")       # a narrow letter goes missing sooner than a broad one


def test_a_ships_own_name_is_sure_only_when_something_else_says_so():
    found = makers.look(Piece("t1", "NORDSUND STAR", score=0.95, on="boat", beside=("NORDSUND LINE",)), Tools(web=Web()))
    assert found.what == "Ship's name" and found.rows["Operator"] == "Nordsund Line" and found.rows["Built"] == "2008, Sundvik Yard" and found.sure and found.name == "Nordsund Star"
    assert any(tie.startswith("runs for Nordsund Line") for tie in found.ties)
    assert makers.look(Piece("t1", "NORDSUND STAR", score=0.95, on="boat", title="Nordsund Star leaving"), Tools(web=Web())).sure
    assert not makers.look(Piece("t1", "NORDSUND STAR", score=0.95, on="boat"), Tools(web=Web())).sure       # many a boat may bear that name


def test_nobody_is_named_and_a_yacht_is_left_alone():
    found = makers.look(Piece("t1", "AURORA NOVA", score=0.95, on="boat"), Tools(web=Web()))
    assert found.rows.get("Home port") == "Sundvik" and "Jane Roe" not in repr(found)
    assert makers.look(Piece("t1", "WINDROSE", score=0.95, on="boat"), Tools(web=Web())) is None


def test_a_makers_name_on_a_wall_and_an_advertisement_on_a_tram():
    found = makers.look(Piece("t1", "GRIPWELL", score=0.95), Tools(web=Web()))
    assert found.what == "Maker" and found.spots == [{"lat": 51.5, "lon": 7.5, "label": "Gripwell, head office in Havnby"}]
    assert makers.look(Piece("t1", "FIZZO", score=0.95, on="tram"), Tools(web=Web())) is None
    assert makers.look(Piece("t1", "FIZZO", score=0.95, on="truck"), Tools(web=Web())).name == "Fizzo"


def test_what_is_asked_once_is_kept_but_not_a_silence():
    web, piece = Web(LISTS), Piece("t1", "NORDSUND LINE", score=0.95, on="boat")
    makers.look(piece, Tools(web=Web(broken=True)))
    assert makers.look(piece, Tools(web=web)) is not None
    many = len(web.asked)
    assert makers.look(piece, Tools(web=web)) is not None and len(web.asked) == many


@pytest.mark.parametrize("piece", [Piece("t", "XX 000", plate=True, on="car"), Piece("t", "4711", on="boat"), Piece("t", "www.nordsund.example", on="truck"), Piece("t", "EXIT", on="train"), Piece("t", "Nordsund", score=0.6)])
def test_what_is_no_name_is_not_asked_for(piece):
    web = Web()
    assert makers.look(piece, Tools(web=web)) is None and not web.asked


def test_offline_nothing_is_asked():
    web = Web()
    assert makers.look(Piece("t", "NORDSUND LINE", on="boat"), Tools(web=web, online=False)) is None and not web.asked


def test_coast_guard_is_the_coast_guard_of_the_country_the_video_is_from(monkeypatch):
    here = {"Q50": ("Philippine Coast Guard", "armed service", {"P17": [claim(item("Q60"))], "P856": [claim("https://guard.example")]}, 9),
            "Q51": ("Elsewhere Coast Guard", "armed service", {"P17": [claim(item("Q30"))]}, 90), "Q60": ("Philippines", "country", {}, 300)}
    monkeypatch.setattr(makers, "_things", lambda ask, keys: [makers._Thing(key, here[key][0], here[key][1], here[key][2], "", here[key][3]) for key in keys])
    monkeypatch.setattr(makers, "_words_for", lambda ask, keys, sure=(): {key: {**here, **ITEMS}[key][0] for key in keys if key})

    def web(address, params=None, **_):
        return {"query": {"search": [{"title": "Q51"}, {"title": "Q50"}]}} if (params or {}).get("list") == "search" else {}
    found = makers.look(Piece("k", "COAST GUARD", ("COAST GUARD",), 0.97, on="helicopter", country="PH"), Tools(web))
    assert found.name == "Philippine Coast Guard" and found.sure and found.site == "https://guard.example"
    makers.forget()
    assert (found := makers.look(Piece("k", "COAST GUARD", ("COAST GUARD",), 0.97, on="helicopter"), Tools(web))) is None or found.name != "Philippine Coast Guard"


def test_a_name_that_ends_like_a_word_is_asked_for_as_it_stands():
    assert makers._readings(Piece("k", "Scandlines", ("Scandlines",), 0.97, on="ferry"))[0] == "Scandlines"
    web = Web()
    assert makers.look(Piece("k", "GUARD", ("GUARD",), 0.99, country="PH"), Tools(web)) is None and not web.asked
