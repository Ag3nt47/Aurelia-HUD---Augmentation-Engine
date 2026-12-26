"""Seeing, looking up, researching, remembering and being checked, without the internet or a model."""

import json
import time
from pathlib import Path

import numpy as np
import pytest

from aurelia.mind.braid import Braid
from aurelia.mind.commands import understand
from aurelia.mind.eyes import Eyes, Guess, Sight
from aurelia.mind.knowledge import Knowledge
from aurelia.mind.lookup import Found, Lookup, sentences, spot_in_address
from aurelia.mind.record import Record, read
from aurelia.mind.scholar import Scholar, picture_like
from aurelia.review.__main__ import learn, page, problems, requests, verify
from aurelia.sense.snap import Target
from aurelia.spatial import paths


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_STORE", str(tmp_path / "store"))
    return tmp_path


LION = {"title": "Lion", "index": 2, "extract": "The lion (Panthera leo) is a large cat native to Africa and India. It lives in prides. More follows.", "description": "Large cat", "fullurl": "https://en.wikipedia.org/wiki/Lion",
        "thumbnail": {"source": "https://upload.wikimedia.org/lion.jpg"}, "pageprops": {"wikibase_item": "Q140"}}


def web(url, params=None, **more):
    params = params or {}
    if "wikipedia" in url and params.get("generator"):
        return {"query": {"pages": [{"title": "Lion (disambiguation)", "index": 1, "pageprops": {"disambiguation": ""}}, LION]}} if "lion" in params["gsrsearch"].lower() else {}
    if "wikipedia" in url:
        return {"query": {"search": [{"title": "Tiger"}, {"title": "List of cats"}]}}
    if "wikidata.org/w" in url and params["props"] == "claims":
        return {"entities": {"Q140": {"claims": {"P225": [{"mainsnak": {"datavalue": {"value": "Panthera leo"}}}], "P141": [{"mainsnak": {"datavalue": {"value": {"id": "Q278113"}}}}]}}}}
    if "wikidata.org/w" in url:
        return {"entities": {"Q278113": {"labels": {"en": {"value": "Vulnerable"}}}}}
    if "species/match" in url:
        return {"usageKey": 5219404, "matchType": "EXACT"}
    if "occurrence" in url:
        return {"results": [{"decimalLatitude": -2.3, "decimalLongitude": 34.8, "country": "Tanzania"}, {"decimalLatitude": -2.4, "decimalLongitude": 34.7, "country": "Tanzania"},
                            {"decimalLatitude": 21.1, "decimalLongitude": 70.8, "country": "India"}], "endOfRecords": True}
    if "adsbdb" in url and "N628TS" in url:
        return {"response": {"aircraft": {"type": "G650", "manufacturer": "Gulfstream", "registered_owner": "Jane Roe", "mode_s": "A835AF"}}}
    if "aircraft/G-EUUU" in url:
        return {"response": {"aircraft": {"type": "A320 232", "manufacturer": "Airbus", "registered_owner": "British Airways", "registered_owner_operator_flag_code": "BAW", "mode_s": "400F01", "registered_owner_country_name": "United Kingdom"}}}
    if "adsb.lol" in url:
        return {"ac": [{"lat": 50.1, "lon": 3.2, "alt_baro": 35000, "gs": 440, "flight": "BAW123 "}]}
    if "callsign/BAW123" in url:
        return {"response": {"flightroute": {"origin": {"municipality": "London", "iata_code": "LHR", "latitude": 51.47, "longitude": -0.45}, "destination": {"municipality": "Rome", "iata_code": "FCO", "latitude": 41.8, "longitude": 12.25}}}}
    raise OSError(url)


RSS = b"""<?xml version="1.0"?><rss><channel><item><title>Lion cubs born in Gir - The Herald</title><link>https://example.com/a</link><pubDate>Fri, 25 Dec 2026 10:00:00 GMT</pubDate><source>The Herald</source></item></channel></rss>"""


def raw(url, params=None, **more):
    if "news.google" in url:
        return RSS
    if url.endswith(".jpg"):
        return b"\xff\xd8\xff picture"
    raise OSError(url)


def test_an_animal_is_found_with_its_facts_places_news_and_picture():
    found = Lookup(web, raw).about("lion", "animal")
    assert (found.title, found.facts["Scientific name"], found.facts["Status"]) == ("Lion", "Panthera leo", "Vulnerable")
    assert found.facts["Seen in"] == "Tanzania, India" and len(found.spots) == 2     # one spot for one part of the world
    assert found.news[0] == {"title": "Lion cubs born in Gir", "link": "https://example.com/a", "source": "The Herald", "at": "25 Dec 2026"}
    assert found.picture.startswith("data:image/jpeg;base64,") and found.related == ["Tiger"]


def test_what_was_found_is_kept():
    Lookup(web, raw).about("lion", "animal", news=False)

    def none(*a, **k):
        raise OSError("no internet")
    assert Lookup(none, none).about("lion", "animal", news=False).title == "Lion"


def test_an_airliner_is_shown_with_its_owner_and_flight():
    found = Lookup(web, raw).aircraft("G-EUUU")
    assert found.facts["Owner"] == "British Airways" and found.facts["Flight"] == "BAW123" and found.facts["To"] == "Rome (FCO)"
    assert [s["label"] for s in found.spots] == ["G-EUUU", "LHR", "FCO"]


def test_a_private_owner_is_neither_named_nor_followed():
    found = Lookup(web, raw).aircraft("N628TS")
    assert found.facts["Owner"] == "privately owned" and not found.spots and not found.links
    assert "Jane" not in json.dumps(found.__dict__) and "Roe" not in "".join(p.read_text() for p in paths.store_dir().rglob("*.json"))


def test_the_address_of_a_map_is_a_place():
    assert spot_in_address("https://earth.google.com/web/@35.0116,135.7681,50a,3000d") == (35.0116, 135.7681)
    assert spot_in_address("https://www.openstreetmap.org/#map=12/48.85/2.35") == (48.85, 2.35)
    assert spot_in_address("https://example.com/@35.0116,135.7681,50a") is None


def test_first_sentences_come_without_brackets():
    assert sentences(LION["extract"], 1) == "The lion is a large cat native to Africa and India."


class FakeEyes(Eyes):
    """Sees what it is told."""

    def __init__(self, folder, names, better=()):
        super().__init__(where=folder)
        self.given, self.better, self.asked = names, better, []

    def numbers(self, picture):
        return np.ones(768, np.float32) / np.sqrt(768)

    def see(self, picture, most=5):
        return Sight(tuple(Guess(*g) for g in self.given), self.numbers(None))

    def judge(self, found, most=5, began=None):
        return Sight(tuple(Guess(*g) for g in (self.better if self.packs else self.given)), found)

    def parts(self, picture, whole, most=6):
        return [(Guess("bicycle helmet", "thing", 0.14), (10, 10, 60, 60))]

    def can_name(self):
        return True

    def add_pack(self, name, things):
        self.packs[name] = (list(things), np.zeros((1, 768)))
        return len(things)


def scholar(tmp_path, eyes, monkeypatch, online=True, lookup=None):
    monkeypatch.setattr("aurelia.mind.scholar.ready", lambda: True)
    told, shown = [], []
    braid = Braid()
    made = Scholar(eyes=eyes, lookup=lookup or Lookup(web, raw), knowledge=Knowledge(), braid=braid, record=Record(), see=lambda rect: (np.zeros((200, 200, 3), np.uint8), b"\xff\xd8jpeg"),
                   tell=lambda what, data: told.append((what, data if what == "notice" else data.state)), show=shown.append, online=online, rest=(0.05, 0.1))
    return made, told, shown


def until(test, seconds=5.0):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it did not come"
        time.sleep(0.01)


PICTURE = Target("image", (0, 0, 300, 200), label="", window="Zoo - Chrome", app="chrome")


def test_a_lion_is_analysed_named_researched_and_shown(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)]), monkeypatch)
    made.braid.add("Mail from Sam", "The lion exhibit opens on Friday.")
    made.on(PICTURE)
    until(lambda: len(shown) == 2)
    states = [s for w, s in told if w == "state"]
    assert states[:4] == ["analyzing", "named", "researching", "ready"]
    first, last = shown
    assert {w["id"] for w in first["windows"]} >= {"picture", "facts", "where", "do"}
    assert {"news", "parts"} <= {w["id"] for w in last["windows"]}
    said = " ".join(b["say"] for b in last["briefing"]["beats"])
    assert "This is a lion" in said and "Tanzania and India" in said and "The Herald" in said and "Mail from Sam" in said
    rows = dict((k, v) for k, v, _ in made.rows())
    assert rows["This is"] == "lion" and "Mail from Sam" in rows["Linked to"]
    made.close()


def test_leaving_early_looks_nothing_up(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("asked the internet")
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.15)]), monkeypatch, lookup=Lookup(never, never))
    made.rest_s = 5
    made.on(PICTURE)
    until(lambda: ("state", "named") in told)
    made.on(None)
    time.sleep(0.1)
    assert not shown
    made.close()


def test_what_is_only_a_kind_makes_her_get_every_kind(tmp_path, monkeypatch):
    eyes = FakeEyes(tmp_path, [("helicopter", "vehicle", 0.14)], [("Bell UH-1 Iroquois", "helicopter", 0.15), ("helicopter", "vehicle", 0.14)])
    lookup = Lookup(web, raw)
    lookup.kinds = lambda name: [f"Helicopter {n}" for n in range(20)]
    lookup.about = lambda name, sort="", news=True: Found(name, sort, name, text=f"{name} flies. It is known.", sources=["Wikipedia"])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch, lookup=lookup)
    made.on(PICTURE)
    until(lambda: len(shown) == 2)
    notices = [d for w, d in told if w == "notice"]
    assert any("not which" in n for n in notices) and any("20 kinds of helicopter" in n for n in notices)
    assert shown[-1]["title"] == "Bell UH-1 Iroquois" and made.knowledge.get("Bell UH-1 Iroquois")
    made.close()


def test_people_are_not_named(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("woman", "thing", 0.16)]), monkeypatch)
    made.on(PICTURE)
    until(lambda: ("state", "nothing") in told)
    assert not shown and made.rows() == ()
    made.close()


def test_private_things_are_not_looked_at(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch)
    made.on(Target("image", (0, 0, 300, 200), private=True))
    assert made.look is None and not told


def test_a_picture_is_told_from_a_button():
    assert picture_like(PICTURE) and not picture_like(Target("control", (0, 0, 100, 100), label="Save")) and not picture_like(Target("image", (0, 0, 16, 16)))


def test_her_own_eyes_learn_a_name_and_keep_it(tmp_path):
    eyes = Eyes(where=tmp_path)
    one = np.random.default_rng(1).normal(size=768).astype(np.float32)
    one /= np.linalg.norm(one)
    eyes.learn("Rex", one)
    assert Eyes(where=tmp_path).judge(one).best.name == "Rex"
    assert eyes.unlearn("rex") and Eyes(where=tmp_path).judge(one).best.name != "Rex"


def test_what_was_passed_by_is_dropped_and_what_matters_stays(tmp_path):
    know = Knowledge()
    for name in ("teapot", "lion", "Kyoto"):
        know.met(name, where="Trip notes" if name == "Kyoto" else "")
    know.get("lion").keep = "asked"
    gone = know.tidy(["Trip notes"], now=time.time() + 30 * 86400)
    assert gone == ["teapot"] and set(Knowledge().notes) == {"lion", "kyoto"}


def test_a_need_is_counted_and_settled():
    know = Knowledge()
    assert know.need("fold laundry", "no hands", "build")[1] and not know.need("Fold laundry", "", "build")[1]
    assert Knowledge().open("build")[0].times == 2
    know.settle("fold laundry")
    assert not know.open()


def test_large_things_go_to_another_drive_and_take_what_is_there_along(tmp_path, monkeypatch):
    monkeypatch.delenv("AURELIA_STORE")
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "home")
    (tmp_path / "home" / "voice").mkdir(parents=True)
    (tmp_path / "home" / "voice" / "a.bin").write_text("x")
    paths.set_store(str(tmp_path / "big"))
    assert paths.store_dir() == tmp_path / "big" and (tmp_path / "big" / "voice" / "a.bin").exists() and not (tmp_path / "home" / "voice").exists()


def test_the_record_is_read_back_without_what_is_secret():
    record = Record()
    step = record.add("saw", label="Card 4111 1111 1111 1111", rect=[1, 2, 3, 4], nothing="")
    record.add("looked", picture=b"jpeg", of=step)
    record.close()
    steps = list(read())
    assert [s["kind"] for s in steps] == ["saw", "looked"] and "4111 1111" not in steps[0]["label"] and "nothing" not in steps[0]
    assert (Path(steps[1]["day"]) / steps[1]["picture"]).read_bytes() == b"jpeg"


def test_the_review_finds_what_looks_wrong_and_puts_names_right(tmp_path):
    import cv2
    record = Record()
    jpeg = cv2.imencode(".jpg", np.zeros((40, 40, 3), np.uint8))[1].tobytes()
    step = record.add("saw", label="", window="Shop")
    record.add("looked", picture=jpeg, of=step)
    record.add("named", name="iPod", sure="likely", about="picture", guesses=[["iPod", 0.12], ["tablet computer", 0.119]], of=step)
    record.add("looked_up", name="iPod", empty=True, of=step)
    record.add("error", where="scholar", error="ValueError: x")
    record.close()
    steps = list(read())
    found = problems(steps)
    assert [p["what"] for p in found] == ["Something failed", "Found nothing about iPod", "Not sure: iPod"]
    verdicts = verify(steps, lambda question, picture: 'Sure: {"right": false, "should_be": "iPad", "why": "It is a tablet.", "fix": "Add tablets."}')
    assert verdicts[0]["should_be"] == "iPad"
    eyes = FakeEyes(tmp_path, [])
    assert learn(verdicts, eyes) == ["iPod → iPad"] and "iPad" in eyes.own
    text = page(steps, found, verdicts, [])
    assert "0 of 1 names checked were right" in text and "iPod → iPad" in text
    assert "iPod should be iPad" in requests(found, verdicts, [])


@pytest.mark.parametrize("said, name, text", [
    ("ask Claude what this is", "ask", "paid|"), ("ask the council about lions", "ask", "council|lions"), ("ask everyone about this", "ask", "all|this"),
    ("store large files on my F drive", "store", "F:\\Aurelia"), ("put the big databases on F:\\Models", "store", "F:\\Models"),
    ("this is my dog Rex", "call_it", "my dog Rex"), ("no, that's a Ferrari F40", "call_it", "Ferrari F40"), ("look up lions", "look_up", "lions"),
    ("what do you need?", "needs", "what do you need?"), ("what could this mark be?", "skin", "what could this mark be?")])
def test_what_is_said_is_understood(said, name, text):
    order = understand(said)
    assert (order.name, order.text) == (name, text)


def test_ordinary_talk_is_not_an_order():
    assert understand("this is great") is None
