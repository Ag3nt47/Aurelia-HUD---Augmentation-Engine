"""Seeing, looking up, researching, remembering and being checked, without the internet or a model."""

import json
import time
import urllib.error
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.mind import code, games, pages
from aurelia.mind.braid import Braid
from aurelia.mind.commands import understand
from aurelia.mind.eyes import Eyes, Guess, Sight
from aurelia.mind.knowledge import Knowledge
from aurelia.mind.lookup import Found, Lookup, brief, sentences, spoken, spot_in_address
from aurelia.mind.record import Record, read
from aurelia.mind.scholar import Look, Scholar, photo_of_a_place, picture_like
from aurelia.review.__main__ import learn, page, problems, requests, verify
from aurelia.sense.snap import Target
from aurelia.spatial import paths


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_STORE", str(tmp_path / "store"))
    return tmp_path


LION = {"title": "Lion", "index": 2, "extract": "The lion (Panthera leo) is a large cat native to Africa and India. It lives in prides. More follows.", "description": "Large cat", "fullurl": "https://en.wikipedia.org/wiki/Lion",
        "thumbnail": {"source": "https://upload.wikimedia.org/lion.jpg"}, "pageprops": {"wikibase_item": "Q140"}}

#: Stands for a picture: something is on it, unlike an empty page.
STRIPES = np.repeat(np.arange(200, dtype=np.uint8)[None, :, None], 200, 0).repeat(3, 2)


def web(url, params=None, **more):
    params = params or {}
    if "/page/summary/" in url:
        if not url.endswith("/Lion"):
            raise urllib.error.HTTPError(url, 404, "no such page", {}, None)
        return {"type": "standard", "title": LION["title"], "description": LION.get("description", ""), "extract": LION["extract"], "content_urls": {"desktop": {"page": LION["fullurl"]}},
                "thumbnail": LION.get("thumbnail"), "wikibase_item": (LION.get("pageprops") or {}).get("wikibase_item", "")}
    if "duckduckgo" in url:
        return {"AbstractText": ""}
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
        seen = {"AFRICA": [(-2.3, 34.8, "Tanzania")] * 6, "ASIA": [(21.1, 70.8, "India")] * 5, "EUROPE": [(52.5, 13.4, "Germany")] * 9}.get(params["continent"], [])
        return {"count": {"AFRICA": 30000, "ASIA": 900}.get(params["continent"], len(seen)), "results": [{"decimalLatitude": a + n / 100, "decimalLongitude": b, "country": c} for n, (a, b, c) in enumerate(seen)]}
    if "adsbdb" in url and "N628TS" in url:
        return {"response": {"aircraft": {"type": "G650", "manufacturer": "Gulfstream", "registered_owner": "Falcon Rest LLC", "mode_s": "A835AF"}}}
    if "aircraft/G-EUUU" in url:
        return {"response": {"aircraft": {"type": "A320 232", "manufacturer": "Airbus", "registered_owner": "British Airways", "registered_owner_operator_flag_code": "BAW", "mode_s": "400F01", "registered_owner_country_name": "United Kingdom"}}}
    if "adsb.lol" in url:
        return {"ac": [{"lat": 50.1, "lon": 3.2, "alt_baro": 35000, "gs": 440, "flight": "BAW123 "}]}
    if "callsign/BAW123" in url:
        return {"response": {"flightroute": {"origin": {"municipality": "London", "iata_code": "LHR", "latitude": 51.47, "longitude": -0.45}, "destination": {"municipality": "Rome", "iata_code": "FCO", "latitude": 41.8, "longitude": 12.25}}}}
    raise OSError(url)


RSS = b"""<?xml version="1.0"?><rss><channel><item><title>Lion cubs born in Gir - The Herald</title><link>https://example.com/a</link><pubDate>Fri, 25 Dec 2026 10:00:00 GMT</pubDate><source>The Herald</source></item></channel></rss>"""


TWO = RSS.replace(b"</item></channel>", b"</item><item><title>Osaka flights resume after the storm - The Post</title><link>https://example.com/b</link><pubDate>Fri, 25 Dec 2026 12:00:00 GMT</pubDate><source>The Post</source></item></channel>")


def raw(url, params=None, **more):
    if "news.google" in url:
        return RSS
    if url.endswith(".jpg"):
        return b"\xff\xd8\xff picture"
    raise OSError(url)


def test_an_animal_is_found_with_its_facts_places_news_and_picture():
    found = Lookup(web, raw).about("lion", "animal")
    assert (found.title, found.facts["Scientific name"], found.facts["Status"]) == ("Lion", "Panthera leo", "Vulnerable")
    assert found.facts["Seen in"] == "Tanzania, India" and len(found.spots) == 2     # one spot for one part of the world, and none for the one that got out in Berlin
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
    assert found.facts["Owner"] == "held by a company" and not found.spots and not found.links
    assert "Falcon" not in json.dumps(found.__dict__) and "Falcon" not in "".join(p.read_text() for p in paths.store_dir().rglob("*.json"))


def test_the_address_of_a_map_is_a_place():
    assert spot_in_address("https://earth.google.com/web/@35.0116,135.7681,50a,3000d") == (35.0116, 135.7681)
    assert spot_in_address("https://www.openstreetmap.org/#map=12/48.85/2.35") == (48.85, 2.35)
    assert spot_in_address("http://localhost:4173/#v=2&lat=38.7251&lon=-9.1498&alt=9000&heading=0") == (38.7251, -9.1498)      # God's Eye View
    assert spot_in_address("https://example.com/#v=2&lat=38.7251&lon=-9.1498") is None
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

    def parts(self, picture, whole, most=6, still=None, first=None):
        found = [(Guess("bicycle helmet", "thing", 0.14), (10, 10, 60, 60))]
        if first is not None:
            self.early = True
            first(found)
        return found

    def can_name(self):
        return True

    def add_pack(self, name, things):
        self.packs[name] = (list(things), np.zeros((1, 768)))
        return len(things)


def scholar(tmp_path, eyes, monkeypatch, online=True, lookup=None, quiet=False):
    monkeypatch.setattr("aurelia.mind.scholar.ready", lambda: True)
    told, shown = [], []
    braid = Braid()
    made = Scholar(eyes=eyes, lookup=lookup or Lookup(web, raw), knowledge=Knowledge(), braid=braid, record=Record(), see=lambda rect: (STRIPES, b"\xff\xd8jpeg"),
                   tell=lambda what, data: told.append((what, data if what == "notice" else data[1] if what in ("speak", "note") else data.state if hasattr(data, "state") else data)), show=shown.append, online=online, rest=(0.05, 0.1))
    made.quiet = quiet                          # most tests here are about what she says when she does talk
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
    # The parts go up as soon as the large pieces are looked at, and once more with the news: two or three times shown.
    until(lambda: len(shown) >= 2 and {"news", "parts"} <= {w["id"] for w in shown[-1]["windows"]})
    states = [s for w, s in told if w == "state"]
    assert states[:3] == ["analyzing", "named", "researching"] and "ready" in states
    first, last = shown[0], shown[-1]
    assert {w["id"] for w in first["windows"]} >= {"picture", "facts", "where", "do"}
    assert {"news", "parts"} <= {w["id"] for w in last["windows"]}
    until(lambda: any(w == "speak" for w, _ in told))
    said = " ".join([*(b["say"] for b in first["briefing"]["beats"]), *(s for w, s in told if w == "speak")])     # nothing is told twice
    assert "This is a lion" in said and "Tanzania and India" in said and "The Herald" in said and "Mail from Sam" in said
    rows = dict((k, v) for k, v, _ in made.rows())
    assert rows["This is"] == "lion" and "Mail from Sam" in rows["Linked to"]
    made.close()


def test_a_photo_taken_out_of_doors_can_be_asked_where_with_one_press():
    look = SimpleNamespace(about="picture", whole=None, picture=np.zeros((300, 400, 3), np.uint8), deeper={})
    assert not photo_of_a_place(look)                                   # nothing says yet that it was taken outside
    look.deeper = {"Where": "a city street, by the look of it"}
    assert photo_of_a_place(look)
    look.deeper = {"Street sign": "Avenue des Champs-Élysées"}          # a sign she read in it will do as well
    assert photo_of_a_place(look)
    look.deeper, look.sort, look.sure = {}, "place", "sure"             # and so will a harbour that she named as one
    assert photo_of_a_place(look)
    look.sort = "thing"
    look.deeper = {"Where": "a kitchen, by the look of it"}
    assert not photo_of_a_place(look)
    look.deeper = {"Where": "a city street, by the look of it"}
    part = SimpleNamespace(about="picture", whole=look, picture=np.zeros((40, 60, 3), np.uint8), deeper={})
    assert photo_of_a_place(part)                                       # on the wheel of a car in it, the question is about the photo
    look.deeper = {"Where": "a kitchen, by the look of it"}
    assert not photo_of_a_place(part)
    look.whole, look.picture = None, np.zeros((120, 400, 3), np.uint8)
    assert not photo_of_a_place(look)                                   # nor is a thumbnail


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
    lookup.kinds = lambda name, sort="": [f"Helicopter {n}" for n in range(20)]
    lookup.about = lambda name, sort="", news=True: Found(name, sort, name, text=f"{name} flies. It is known.", sources=["Wikipedia"])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch, lookup=lookup)
    made.on(PICTURE)
    until(lambda: len(shown) >= 2 and shown[-1]["title"] == "Bell UH-1 Iroquois")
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


PAGE = b"""<!doctype html><html><head><title>Storm shuts Kyoto airport | The Herald</title><meta property="og:site_name" content="The Herald">
<meta name="description" content="Flights to Osaka were cancelled on Friday."><script type="application/ld+json">{"@type": "NewsArticle", "headline": "Storm shuts Osaka airport",
"datePublished": "2026-12-25T08:00:00Z", "author": [{"@type": "Person", "name": "A. Writer"}]}</script></head><body><nav><p>Subscribe to all of our newsletters today, please do.</p></nav>
<h1>Storm shuts Osaka airport</h1><p>Osaka airport closed on Friday morning as a storm crossed Japan, and trains to Kyoto stopped.</p><script>var p = "<p>not text at all, this is code of the page</p>";</script></body></html>"""
NEWS = "https://www.herald.example.com/news/storm-shuts-osaka-airport?session=abc"


def test_a_page_is_read_from_its_source():
    page = pages.read_page(NEWS, lambda url, **more: PAGE if "?" not in url else b"")
    assert (page.title, page.kind, page.at, page.by, page.site) == ("Storm shuts Osaka airport", "article", "2026-12-25", "A. Writer", "The Herald")
    assert "trains to Kyoto" in page.text and "Subscribe" not in page.text and "code of the page" not in page.text


@pytest.mark.parametrize("address", ["https://mail.example.com/inbox", "http://192.168.1.4/", "https://localhost/", "https://user:pw@example.com/", "https://example.com:8443/", "https://www.mybank.com/",
                                     "https://example.com/account/7", "file:///C:/notes.html", "https://www.google.com/search?q=x", "https://example.com/s/9f8Asd7f98a7sdf98a7sdf98a7sd9f87a9sd8f7a"])
def test_private_pages_are_never_asked_for(address):
    assert pages.public(address) == ""


def test_an_article_is_tied_to_a_mail_and_to_what_others_wrote(tmp_path, monkeypatch):
    lookup = Lookup(web, lambda url, *a, **k: PAGE if "herald" in url else TWO)
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, lookup=lookup)
    made.braid.add("Kyoto trip", "Fly from Boston to Osaka on 5 January. Dinner in Kyoto.")
    line = Target("line", (0, 0, 300, 20), label="Osaka airport closed on Friday morning", window="Storm shuts Osaka airport - Chrome", app="chrome")
    made.on(line, NEWS)
    until(lambda: shown)
    said = " ".join(b["say"] for b in shown[0]["briefing"]["beats"])
    assert "I read the page. The Herald wrote this on 25 December 2026." in said and "Kyoto trip" in said and "Osaka flights resume after the storm" in said
    assert "Lion cubs" not in said                                    # the news search gave that too, and it is another story
    made.on(None)
    made.on(Target("line", (0, 40, 300, 20), label="Another line", window=line.window, app="chrome"), NEWS)
    time.sleep(0.4)
    assert len(shown) == 1          # once for each page
    made.close()


def draw_2048(board, side=430):
    import cv2
    picture, scale = np.full((side + 160, side + 260, 3), (239, 248, 250), np.uint8), side / 500
    cv2.rectangle(picture, (90, 70), (90 + side, 70 + side), games._LOOKS[0][0][::-1], -1)
    for r, c in np.ndindex(4, 4):
        x, y = 90 + scale * (15 + c * 121.25), 70 + scale * (15 + r * 121.25)
        cv2.rectangle(picture, (round(x), round(y)), (round(x + scale * 106.25), round(y + scale * 106.25)), games._TILES[board[r][c]][::-1], -1)
    return cv2.imdecode(cv2.imencode(".jpg", picture, [1, 80])[1], 1)


BOARD = ((2, 0, 0, 2), (4, 8, 16, 0), (128, 64, 32, 4), (1024, 512, 256, 2))


def test_the_board_of_2048_is_read_from_its_picture_and_a_move_is_found():
    assert games.read_2048(draw_2048(BOARD))[0] == BOARD
    assert games.read_2048(np.zeros((300, 300, 3), np.uint8)) is None
    assert games.best_move(((2, 4, 8, 16), (4, 8, 16, 32), (8, 16, 32, 64), (16, 32, 64, 64))) 
    assert games.best_move(((2, 4, 2, 4), (4, 2, 4, 2), (2, 4, 2, 4), (4, 2, 4, 2))) == ""


def test_she_plays_along(tmp_path, monkeypatch):
    lookup = Lookup(web, raw)
    lookup.about = lambda name, sort="", news=True: Found(name, sort, name, "2014 video game", "It is a puzzle. By Gabriele Cirulli.", sources=["Wikipedia"])
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, lookup=lookup)
    made._see = lambda rect: (draw_2048(BOARD), b"\xff\xd8jpeg")
    made.on(Target("shape", (0, 0, 400, 400), window="2048 - Google Chrome", app="chrome"))
    until(lambda: "Best move" in made.look.rows)
    assert "How to win at 2048" in [w["title"] for w in shown[0]["windows"]] and dict((k, v) for k, v, _ in made.rows())["Largest"] == "1024"
    made.close()


MINES = Path(__file__).parent / "pictures" / "mines.png"            # a real board, as a browser on Windows drew it


def test_a_field_of_mines_is_read_and_only_what_is_proven_is_said():
    import cv2
    field, (left, top, wide, high) = games.read_mines(cv2.imread(str(MINES)))
    assert len(field) == 9 and all(len(row) == 9 for row in field) and abs(wide - high) < 3
    assert field[0] == (0, 0, 0, 0, 0, 0, 1, -1, -1) and field[3] == (0, 1, -1, 2, 1, 2, -1, -1, -1) and field[4][:3] == (1, 1, -1)
    safe, mines = games.solve_mines(field)
    assert mines == {(2, 2), (2, 6)} and {(3, 2), (4, 2), (2, 7), (3, 6)} <= safe and not safe & mines
    assert all(field[r][c] == games.CLOSED for r, c in safe | mines)
    rows = games.advise_mines(field)
    assert rows["A mine for certain"] == "row 3, column 3; row 3, column 7" and rows["Safe to open"].startswith("row 3, column 8") and rows["Closed"] == "55"
    assert games.read_mines(np.zeros((300, 300, 3), np.uint8)) is None and games.read_mines(draw_2048(BOARD)) is None
    for larger, how in ((0.75, cv2.INTER_AREA), (1.5, cv2.INTER_CUBIC), (2, cv2.INTER_NEAREST), (2.5, cv2.INTER_LINEAR)):       # the page shown smaller or larger: the same field
        assert games.read_mines(cv2.resize(cv2.imread(str(MINES)), None, fx=larger, fy=larger, interpolation=how))[0] == field, larger
    closed = tuple(tuple(games.CLOSED for _ in range(9)) for _ in range(9))
    assert games.advise_mines(closed)["Next"].startswith("Open a square near the middle") and games.solve_mines(closed) == (set(), set())
    # Where nothing is proven she says so, and gives the odds and no certainty.
    stuck = ((1, -1), (-1, -1))
    assert games.solve_mines(stuck) == (set(), set()) and "least bad guess" in games.advise_mines(stuck)["Nothing is certain"]
    assert games.known("Mines, from Simon Tatham's Portable Puzzle Collection - Google Chrome") == "minesweeper" and games.known("Coal mines of Wales") == ""


def test_she_marks_the_safe_squares_of_a_field(tmp_path, monkeypatch):
    import cv2
    from aurelia.mind.dive import View
    lookup = Lookup(web, raw)
    lookup.about = lambda name, sort="", news=True: Found(name, sort, name, "puzzle video game", "It is a puzzle.", sources=["Wikipedia"])
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, lookup=lookup)
    made.diver = SimpleNamespace(_view=lambda rect, longest: View(cv2.imread(str(MINES)), 100.0, 50.0, 1.0), close=lambda: None)
    made.on(Target("shape", (100, 50, 420, 420), window="Mines, from Simon Tatham's Portable Puzzle Collection - Google Chrome", app="chrome"))
    until(lambda: "Safe to open" in made.look.rows)
    until(lambda: any(what == "squares" for what, _ in told))
    squares = next(data[1] for what, data in told if what == "squares")
    assert [tone for _, tone in squares].count("critical") == 2 and squares[0][1] == "success" and 100 < squares[0][0][0] < 520 and 50 < squares[0][0][1] < 470
    assert any(what == "speak" and "is safe" in data and "I have marked them" in data for what, data in told)
    made.close()


def test_a_game_is_known_by_its_build_whatever_its_page_is_called(tmp_path, monkeypatch):
    import cv2
    from aurelia.mind.dive import View
    board = cv2.imread(str(MINES))
    assert games.seen(board) == "minesweeper" and games.seen(draw_2048(BOARD)) == "2048" and games.seen(STRIPES) == "" and games.seen(None) == ""
    rules = games.rules_in("Welcome to my page. Try to expose every cell of the grid that does not contain one of the hidden mines, without opening any cell that does contain a mine. "
                           "Click in a grid cell to open it. I wrote this in 2004. Cookies help us.")
    assert rules == ["Try to expose every cell of the grid that does not contain one of the hidden mines, without opening any cell that does contain a mine.", "Click in a grid cell to open it."]
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, online=False)
    made.diver = SimpleNamespace(_view=lambda rect, longest: View(board, 0.0, 0.0, 1.0), close=lambda: None)
    made.on(Target("shape", (0, 0, 420, 420), window="Bombs Away! - Free Puzzles - Chrome", app="chrome"))
    until(lambda: made.look is not None and "Safe to open" in made.look.rows)
    assert made.look.name == "minesweeper" and made.look.about == "game"
    made.close()


def test_what_comes_by_in_a_video_is_noted(tmp_path, monkeypatch):
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.15)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch)
    frames, names = iter(range(10 ** 6)), iter(["lion", "zebra", "elephant"])
    made._see = lambda rect: (STRIPES + np.uint8(next(frames) * 40 % 256), b"\xff\xd8jpeg")
    eyes.see = lambda picture, most=5: Sight((Guess(next(names, "elephant"), "animal", 0.15),), eyes.numbers(None))
    made.on(PICTURE)
    until(lambda: "In the video" in made.look.rows and "elephant" in made.look.rows["In the video"], 8)
    assert made.look.rows["In the video"] == "lion → zebra → elephant"
    made.close()


def test_back_on_a_video_it_goes_on_and_is_not_named_again(tmp_path, monkeypatch):
    eyes = FakeEyes(tmp_path, [("street", "place", 0.15)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch)
    frames = iter(range(10 ** 6))
    made._see = lambda rect: (STRIPES + np.uint8(next(frames) * 40 % 256), b"\xff\xd8jpeg")
    made.on(PICTURE)
    until(lambda: made.look.moving, 8)
    first = made.look
    made.on(None)
    made.on(replace(PICTURE, extra={"turn": 4}))
    assert made.look is first
    made.close()


def test_a_correction_on_a_part_names_the_whole(tmp_path, monkeypatch):
    eyes = FakeEyes(tmp_path, [("car", "vehicle", 0.15)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch)
    made.on(PICTURE)
    until(lambda: made.look.sight is not None and made.look.name)
    whole = made.look
    part = type(whole)(PICTURE, ("part",), 0.0, about="detail", name="door handle")
    part.whole = whole
    made.look = made.standing = part
    assert made.call_it("BMW M6") and whole.name == "BMW M6"
    made.close()


def test_an_error_is_explained_and_nothing_private_goes_into_the_search():
    name, rows, links = code.error_in('File "/home/ada/secret/main.py", line 12, in run\nKeyError: \'total\' in /home/ada/secret/data.json')
    assert name == "KeyError" and rows["At"] == "main.py, line 12" and rows["Means"] and all("ada" not in address and "secret" not in address for _, address in links)


def test_a_file_of_code_is_outlined():
    name, rows = code.outline("main.py - Notepad", "import os\n\ndef one(:\n    pass\n\nclass Two:\n    pass\n")
    assert name == "main.py" and rows["In it"] == "one, Two" and rows["Problem"].startswith("line 3")


def test_a_thing_is_cut_out_of_a_photo():
    import cv2
    from aurelia.sense.shapes import like_a_photo, thing_at
    dots = np.random.default_rng(3)
    grass = np.clip(dots.normal((40, 120, 50), 22, (300, 420, 3)), 0, 255).astype(np.uint8)
    lion = np.clip(dots.normal((60, 140, 205), 22, (300, 420, 3)), 0, 255).astype(np.uint8)
    where = cv2.ellipse(np.zeros((300, 420), np.uint8), (210, 150), (90, 60), 0, 0, 360, 1, -1)
    photo = np.where(where[..., None] > 0, lion, grass)
    assert like_a_photo(photo) and not like_a_photo(np.full((300, 420, 3), 240, np.uint8))
    left, top, wide, tall = thing_at(photo, (1000, 500), 1210, 650).rect
    assert abs(left - 1120) < 12 and abs(top - 590) < 12 and abs(wide - 180) < 20 and abs(tall - 120) < 20


def test_a_host_that_asks_for_quiet_gets_it(monkeypatch):
    from aurelia.mind import fetch
    asked = []

    def busy(url, most, timeout):
        asked.append(1)
        raise urllib.error.HTTPError(url, 429, "slower", {"Retry-After": "60"}, None)
    monkeypatch.setattr(fetch, "_ask", busy)
    monkeypatch.setattr(fetch, "_shut", {})
    monkeypatch.setattr(fetch, "_most", {})
    for _ in range(3):
        with pytest.raises(OSError):
            fetch.get("https://example.com/x")
    assert len(asked) == 1


def test_answers_come_over_one_kept_connection_and_a_refusal_is_told_as_before(monkeypatch):
    """One client serves every question; a refusal still carries its number, and what cannot be reached is an OSError."""
    httpx = pytest.importorskip("httpx")
    from aurelia.mind import fetch
    seen = []

    def site(request):
        seen.append(str(request.url))
        if request.url.path == "/gone":
            return httpx.Response(404, text="no")
        if request.url.path == "/down":
            raise httpx.ConnectError("no route")
        return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "application/json"})
    client = httpx.Client(transport=httpx.MockTransport(site), headers=fetch.AGENT)
    monkeypatch.setattr(fetch, "_http", client)
    monkeypatch.setattr(fetch, "_shut", {})
    monkeypatch.setattr(fetch, "_most", {})
    assert fetch.get("https://example.com/a", {"q": "lion"}) == b"x" * 5000 and seen == ["https://example.com/a?q=lion"]
    with pytest.raises(ValueError):
        fetch.get("https://example.com/a", most=100)                 # more than was allowed is not taken
    with pytest.raises(urllib.error.HTTPError) as refused:
        fetch.get("https://example.com/gone")
    assert refused.value.code == 404
    with pytest.raises(OSError):
        fetch.get("https://example.com/down")
    assert fetch._client() is client


def test_what_does_not_wait_for_one_another_is_asked_side_by_side(tmp_path):
    """The picture, the facts and what is like it are fetched at the same time: three waits take the time of one."""
    import threading
    import time as clock
    from aurelia.mind.lookup import Lookup
    at_once, most = [], [0]
    lock = threading.Lock()

    def web(url, params=None, **more):
        with lock:
            at_once.append(url)
            most[0] = max(most[0], len(at_once))
        clock.sleep(0.15)
        with lock:
            at_once.remove(url)
        if "rest_v1/page/summary" in url:
            return {"type": "standard", "title": "Lion", "description": "species of big cat", "extract": "The lion is a large cat.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Lion"}},
                    "thumbnail": {"source": "https://upload.wikimedia.org/lion.jpg"}, "wikibase_item": "Q140"}
        if "wbgetentities" in str(params):
            return {"entities": {"Q140": {"claims": {"P225": [{"mainsnak": {"datavalue": {"value": "Panthera leo"}}}]}}}}
        if "srsearch" in str(params):
            return {"query": {"search": [{"title": "Tiger"}]}}
        raise OSError("not asked for in this test")

    def raw(url, **more):
        return web(url) or b""
    began = clock.monotonic()
    found = Lookup(web, raw, tmp_path).about("lion", "thing", news=False)
    took = clock.monotonic() - began
    assert found.title == "Lion" and found.facts["Scientific name"] == "Panthera leo" and found.related == ["Tiger"]
    assert most[0] >= 2 and took < 0.15 * 4.5           # one after the other it would be five waits and more


def test_a_second_source_stands_in_for_the_first(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))

    def web(url, params=None, **more):
        if "duckduckgo" in url:
            return {"AbstractText": "The lion is a large cat.", "Heading": "Lion", "AbstractURL": "https://en.wikipedia.org/wiki/Lion", "AbstractSource": "Wikipedia", "Type": "A",
                    "Infobox": {"content": [{"data_type": "string", "label": "Family", "value": "Felidae"}]}, "RelatedTopics": [{"Text": "Tiger - A cat"}]}
        raise OSError("429")
    found = Lookup(web, raw).about("lion", "animal", news=False)
    assert found.title == "Lion" and found.facts["Family"] == "Felidae" and found.related == ["Tiger"] and "DuckDuckGo" in found.sources[0]


def test_a_map_is_tied_to_the_mail_about_that_part_of_the_world(tmp_path, monkeypatch):
    made, _, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch)
    made.braid.add("Safari mail", "We fly from Boston to Arusha, Tanzania on 5 January.")
    made.braid.add("Music", "A concert in Oslo, Norway.")
    made.on(Target("image", (0, 0, 900, 700), window="Google Earth - Edge", app="msedge"), address="https://earth.google.com/web/@-2.3333,34.8333,1500a,90000d")
    until(lambda: shown and made.standing)
    ties = made.standing.ties
    assert made.standing.name.endswith("Tanzania") and len([t for t in ties if "km" in t]) == 1
    assert ties[0].startswith("Safari mail: Arusha is ") and "south" in ties[0]
    made.close()


def test_a_photo_nobody_named_is_found_by_the_plain_ground_around_it():
    from aurelia.sense.shapes import photo_at
    dots = np.random.default_rng(3)
    page = np.full((700, 1100, 3), 18, np.uint8)
    page[100:460, 200:760] = np.clip(np.linspace(30, 220, 560)[None, :, None] + dots.normal(0, 24, (360, 560, 3)), 0, 255).astype(np.uint8)
    left, top, wide, tall = photo_at(page, (0, 0), 500, 300).rect
    assert abs(left - 200) < 14 and abs(top - 100) < 14 and abs(wide - 560) < 24 and abs(tall - 360) < 24
    assert photo_at(page, (0, 0), 900, 600) is None


def test_the_box_calls_a_seen_thing_by_its_name_only():
    from aurelia.hud.details import details
    rows = details(Target("shape", (0, 0, 200, 170), "dark grey shape", source="vision", window="Desktop"), (("This is", "Moon", "agree"), ("In short", "Natural satellite", "")))
    assert rows == (("This is", "Moon", "agree"), ("In short", "Natural satellite", ""), ("Window", "Desktop", ""))


def test_a_photo_that_is_a_link_is_looked_at(tmp_path, monkeypatch):
    from aurelia.mind import scholar as module
    from aurelia.mind.eyes import Guess, Sight
    dots = np.random.default_rng(5).integers(0, 255, (120, 200, 3), np.uint8)
    look = module.Look(Target("link", (10, 10, 200, 120), "Image result for sports car", window="sports car - Search", app="chrome"), ("k",), 0.0)
    monkeypatch.setattr(module, "ready", lambda: True)
    scholar = module.Scholar.__new__(module.Scholar)
    scholar.record = type("R", (), {"add": lambda self, *a, **k: "1"})()
    scholar.eyes = type("E", (), {"packs": {}, "see": lambda self, p: Sight((Guess("Ferrari 488", "car", 0.15),)), "traits": lambda self, s: ""})()
    scholar._see, scholar._state, scholar._app = lambda rect: (dots, b"jpeg"), lambda *a: None, lambda target: None
    assert scholar._name(look, "") and look.name == "Ferrari 488" and look.about == "picture"
    flat = np.full((120, 200, 3), 240, np.uint8)
    scholar._see = lambda rect: (flat, b"jpeg")
    look.target = Target("image", (10, 10, 200, 120), window="Untitled", app="chrome")
    assert not scholar._name(look, "")          # an empty page is no snowy mountain


def test_the_new_look_of_2048_is_read():
    import cv2
    from aurelia.mind import games
    board, empty = games._LOOKS[1]
    picture = np.full((620, 700, 3), 245, np.uint8)
    cv2.rectangle(picture, (100, 60), (592, 552), board[::-1], -1)
    for row in range(4):
        for column in range(4):
            tone = (237, 226, 216) if (row, column) in ((0, 1), (2, 2)) else empty
            cv2.rectangle(picture, (112 + column * 120, 72 + row * 120), (220 + column * 120, 180 + row * 120), tone[::-1], -1)
    assert games.read_2048(picture)[0] == ((0, 2, 0, 0), (0, 0, 0, 0), (0, 0, 2, 0), (0, 0, 0, 0))


def test_the_sign_of_a_picture_in_a_text_is_a_picture():
    from aurelia.sense.elements import in_text
    owner = Target("field", (0, 0, 900, 900), window="Photos", app="chrome")
    assert in_text((69, 87, 647, 369), owner, ())[0].kind == "image" and not in_text((5, 5, 12, 12), owner, ())


def test_an_animal_is_not_cut_to_pieces():
    """Scraps of a lion were called deer and weasel: a piece of fur looks like many animals."""
    from aurelia.mind.eyes import Eyes, Guess, Sight
    eyes = Eyes(1)
    asked = []
    eyes.numbers = lambda picture: asked.append(1)
    whole = Sight((Guess("lion", "animal", 0.14),), np.ones(768, np.float32))
    assert eyes.parts(np.random.default_rng(1).integers(0, 255, (400, 600, 3), np.uint8), whole) == [] and not asked


def test_the_maker_is_read_off_a_part_and_the_shop_link_names_it():
    from types import SimpleNamespace

    from aurelia.mind.eyes import Guess
    from aurelia.mind.scholar import Look, Scholar
    from aurelia.sense.snap import Target
    word = lambda label: SimpleNamespace(kind="word", label=label)
    helmet = Guess("Bicycle helmet", "thing", 0.12)
    reads = lambda *words: SimpleNamespace(reader=SimpleNamespace(kind="windows", read=lambda *_: [word(w) for w in words]))
    assert Scholar._made_by(reads("226", "GIRO"), STRIPES, helmet, (0, 0, 90, 90)).name == "Giro Bicycle helmet"
    assert Scholar._made_by(reads("bells", "226"), STRIPES, helmet, (0, 0, 90, 90)).name == "Bicycle helmet"
    look = Look(Target("image", (0, 0, 9, 9)), (), 0.0)
    look.name, look.sort, look.about = "cyclist", "scene", "picture"
    look.links = [(f"Link {n}", f"https://example.com/{n}") for n in range(9)]
    look.parts = [(Guess("Giro Bicycle helmet", "thing", 0.12), (0, 0, 9, 9)), (Guess("Bicycle wheel", "thing", 0.14), (0, 0, 9, 9))]
    labels = [label for label, _ in Scholar.actions(look).values()]
    assert len(labels) == 6 and "Where to buy: Giro Bicycle helmet" in labels and "Reviews: Giro Bicycle helmet" in labels
    look.parts, look.name, look.sort = [], "dome or cathedral", "thing"
    assert not [label for label, _ in Scholar.actions(look).values() if "buy" in label or "Reviews" in label]      # nobody shops for a cathedral
    look.name = "bicycle helmet"
    assert [label for label, _ in Scholar.actions(look).values() if "buy" in label]


def test_an_article_left_before_its_windows_came_brings_them_up_at_the_next_line(tmp_path, monkeypatch):
    lookup = Lookup(web, lambda url, *a, **k: PAGE if "herald" in url else RSS.replace(b"Lion cubs born in Gir", b"Storm at Osaka airport " + b"and rain " * 20))
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, lookup=lookup)
    made.dig_s = 60
    window = "Storm shuts Osaka airport - Chrome"
    made.on(Target("line", (0, 0, 300, 20), label="Osaka airport closed", window=window, app="chrome"), NEWS)
    until(lambda: made._read)
    made.dig_s = 0.1
    made.on(Target("line", (0, 40, 300, 20), label="Another line", window=window, app="chrome"), NEWS)
    until(lambda: shown)
    assert all(len(e["label"]) <= 160 for w in shown[0]["windows"] if w["id"] == "news" for e in w["payload"]["events"])      # a long headline is cut, and drops nothing
    made.close()


def test_the_next_picture_in_the_same_place_is_studied_anew(tmp_path, monkeypatch):
    from dataclasses import replace
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch)
    made.on(PICTURE)
    until(lambda: made.look and made.look.name == "lion")
    eyes.given = [("tiger", "animal", 0.15), ("lion", "animal", 0.11)]
    made.on(replace(PICTURE, extra={"turn": 1}))
    until(lambda: made.look and made.look.name == "tiger")
    made.close()


def test_one_name_within_the_other_is_said_once():
    see = lambda *names: Sight(tuple(Guess(n, "thing", 0.115 - i / 1000) for i, n in enumerate(names)), None)
    assert see("Bicycle helmet", "helmet").words() == "Bicycle helmet" and see("Dalmatian", "Dalmatian dog").words() == "Dalmatian"
    assert see("obelisk", "observatory").words() == "obelisk or observatory"


def test_the_taskbar_and_a_page_still_loading_tell_no_story():
    from aurelia.mind.understanding import Attention, tells_nothing
    braid = Braid()
    braid.look(Attention("Taskbar", "explorer", "Clock 7:13 PM 12/26/2026", "control", "", "Clock 7:13 PM 12/26/2026"), 1.0)
    assert not braid.threads
    assert tells_nothing("earth.google.com/static/versions/index.html?#@-2.3,34.8") and tells_nothing("https://a.example/b") and not tells_nothing("notes.txt") and not tells_nothing("Google Earth")


def test_two_dates_beside_one_name_are_compared_only_when_they_are_of_one_thing():
    braid = Braid()
    braid.add("Safari.txt", "Dinner with Priya in Arusha, 5 January 2027 at 19:00.")
    assert not [c for c in braid.add("Budget.txt", "Priya checks the numbers by 2 January 2027.") if c.kind == "conflict"]
    assert [c for c in braid.add("Mail", "The dinner with Priya is on 6 January 2027.") if c.kind == "conflict"]


def test_a_dalmatian_is_no_barcode_but_a_barcode_is(tmp_path):
    eyes = Eyes(where=tmp_path)
    eyes._load()
    names = [("barcode", "screen"), ("Dalmatian", "dog"), ("zebra", "animal")]
    for scores, first in (((0.15, 0.139, 0.088), "Dalmatian"), ((0.15, 0.03, 0.02), "barcode")):
        eyes._names, eyes._table = names, np.array(scores, np.float32)[:, None]
        assert eyes.judge(np.ones(1, np.float32)).best.name == first


def test_what_is_spoken_is_short():
    assert brief("BBC News - Breaking news, video and the latest top stories") == "BBC News"
    long = "A sports car is a type of automobile that is designed with an emphasis on dynamic performance, such as handling, acceleration, top speed, the thrill of driving, and racing capability on closed tracks."
    assert spoken(long) == "A sports car is a type of automobile that is designed with an emphasis on dynamic performance."
    assert "\u200d" not in sentences("The Moon passes.\u200d\u200d It is dark.")


def test_more_pictures_of_a_thing_with_a_full_name_need_no_hint_and_one_bad_one_costs_nothing():
    import cv2
    asked, good = [], cv2.imencode(".jpg", STRIPES)[1].tobytes()

    def commons(url, params=None, **more):
        asked.append(params["gsrsearch"])
        return {"query": {"pages": {str(n): {"index": n, "imageinfo": [{"thumburl": f"https://x/{n}.jpg"}]} for n in range(4)}}}

    def fetch(url, *a, **k):
        if url.endswith("/1.jpg"):
            raise OSError("429")
        return good
    look = Lookup(commons, fetch)
    assert len(look.pictures("Aston Martin DB5", "vehicle")) == 3 and len(look.pictures("jaguar", "car")) == 3
    assert asked == ['"Aston Martin DB5" filetype:bitmap', '"jaguar" car filetype:bitmap']


def test_a_picture_of_a_web_page_gets_no_name_and_nothing_indecent_is_ever_shown(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("website", "thing", 0.13)]), monkeypatch)
    made.on(PICTURE)
    until(lambda: ("state", "nothing") in told)
    assert not shown
    made.close()

    def shady(url, *a, **k):
        return {"type": "standard", "title": "Webpage", "description": "Defunct pornographic website", "extract": "It was a site.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/X"}}} if "wikipedia" in url else {}
    assert Lookup(shady, raw).about("webpage", "game", news=False).empty


def test_when_she_is_unsure_the_caption_may_settle_it(tmp_path, monkeypatch):
    from dataclasses import replace
    from aurelia.mind.scholar import Look
    eyes = FakeEyes(tmp_path, [("Box", "thing", 0.105), ("test tube", "thing", 0.104), ("stag beetle", "bug", 0.09)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch, online=False)
    look = Look(replace(PICTURE, label="Image result for stag beetle"), ("k",), time.monotonic())
    assert made._name(look, "") and look.name.startswith("stag beetle") and look.rows["The caption says"] == "stag beetle"
    made.eyes_only = True
    look = Look(replace(PICTURE, label="Image result for stag beetle"), ("k",), time.monotonic())
    assert made._name(look, "") and look.name.startswith("Box")
    made.close()


def test_dates_and_plain_things_are_spoken_as_one_says_them():
    from aurelia.mind.scholar import _an, _day
    assert _day("2026-12-14") == "14 December 2026" and _day("Google LLC") == "Google LLC"
    assert _an("Box", "thing") == "a box" and _an("Recycle Bin", "screen") == "the Recycle Bin" and _an("Aston Martin DB5", "car") == "an Aston Martin DB5"


@pytest.mark.parametrize("name, sort, said", [
    ("wool", "thing", "wool"), ("Giro bicycle helmet", "thing", "a Giro bicycle helmet"), ("Box", "thing", "a box"), ("Aston Martin DB5", "car", "an Aston Martin DB5"),
    # A make and a model is one of many, whatever kind of vehicle it is
    ("Mercedes Sprinter", "van", "a Mercedes Sprinter"), ("Boeing 747", "aircraft", "a Boeing 747"), ("Siemens Velaro", "train", "a Siemens Velaro"), ("BMW 3 Series", "car", "a BMW 3 Series"),
    ("Citroën DS", "car", "a Citroën DS"), ("Great Pyrenees", "dog", "a Great Pyrenees"), ("Alpine ibex", "animal", "an Alpine ibex"), ("Komodo dragon", "animal", "a Komodo dragon"),
    ("Egyptian Mau", "animal", "an Egyptian Mau"), ("Venus flytrap", "plant", "a Venus flytrap"), ("Mars rover", "sky", "a Mars rover"), ("SpaceX Falcon 9", "sky", "a SpaceX Falcon 9"),
    # "an" goes by the sound: letters that are spelt out, a silent h, a u that says "you"
    ("SUV", "vehicle", "an SUV"), ("F-22 Raptor", "vehicle", "an F-22 Raptor"), ("SR-71 Blackbird", "vehicle", "an SR-71 Blackbird"), ("TGV", "vehicle", "a TGV"), ("unicorn", "thing", "a unicorn"),
    ("umbrella", "thing", "an umbrella"), ("hourglass", "thing", "an hourglass"), ("LED lamp", "thing", "an LED lamp"), ("USB stick", "thing", "a USB stick"), ("SIM card", "thing", "a SIM card"),
    # There is one of it, or it is a planet with a name of its own
    ("Milky Way", "sky", "the Milky Way"), ("International Space Station", "sky", "the International Space Station"), ("aurora borealis", "sky", "the aurora borealis"), ("Jupiter", "sky", "Jupiter"),
    ("Mercury planet", "sky", "Mercury"), ("Lisbon", "place", "Lisbon"), ("Eiffel Tower", "place", "Eiffel Tower"), ("Santa Claus", "thing", "Santa Claus"),
    # Stuff, a herd and a pair have none; one of them has
    ("fog", "sky", "fog"), ("Popcorn", "thing", "popcorn"), ("Cattle", "thing", "cattle"), ("highland cattle", "animal", "highland cattle"), ("Bowling equipment", "thing", "bowling equipment"),
    ("fried chicken", "food", "fried chicken"), ("chicken", "animal", "a chicken"), ("salmon", "animal", "a salmon"), ("stained glass", "thing", "stained glass"), ("wine glass", "thing", "a wine glass"),
    ("ear of corn", "thing", "an ear of corn"), ("chest of drawers", "thing", "a chest of drawers"), ("bouquet of flowers", "plant", "a bouquet of flowers"), ("harbour with boats", "scene", "a harbour with boats"),
    ("white rhinoceros", "animal", "a white rhinoceros"), ("scissors", "thing", "scissors"), ("Maracas", "thing", "maracas")])
def test_a_thing_has_its_article_and_stuff_none(name, sort, said):
    from aurelia.mind.scholar import _an
    assert _an(name, sort) == said


def test_a_sure_closer_look_corrects_a_guess_about_the_whole(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from aurelia.mind.scholar import Look
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("Ford F-150", "car", 0.105)]), monkeypatch, online=False)
    look = Look(PICTURE, ("k",), time.monotonic(), about="picture", name="Ford F-150", sort="car", sure="likely", rows={"Made by": "Ford"})
    made._better_name(look, SimpleNamespace(name="Lamborghini Aventador", sort="car", chance=82))
    assert look.name == "Lamborghini Aventador" and look.chance == 82 and look.sure == "sure" and not look.rows
    made.close()


def test_the_same_thing_looked_at_again_keeps_its_windows_and_is_not_told_twice(tmp_path):
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.16), ("cat", "cat", 0.1)])
    scholar = Scholar.__new__(Scholar)
    scholar._last, scholar.is_up, scholar.eyes = None, lambda story: True, eyes
    first = Look(Target("image", (0, 0, 400, 300), window="Photos"), ("a",), 0.0, about="picture", name="lion", sort="animal", story="one", told=["This is a lion."])
    scholar._go_on(first)
    again = Look(Target("image", (0, 0, 402, 300), window="Photos"), ("b",), 0.0, about="picture", name="lion or tiger", sort="animal", story="two")
    scholar._go_on(again)
    assert again.same and again.story == "one" and again.told == ["This is a lion."]
    other = Look(Target("image", (0, 0, 402, 300), window="Photos"), ("c",), 0.0, about="picture", name="puffin", sort="bird", story="three")
    scholar._go_on(other)
    assert not other.same and other.story == "three"


def test_two_sorts_of_things_are_never_named_in_one_breath():
    dog = Sight((Guess("Bernese Mountain Dog", "dog", 0.113), Guess("Platt-LePage XR-1", "vehicle", 0.109)), None)
    assert dog.words() == "Bernese Mountain Dog"
    assert Sight((Guess("Viceroy", "bug", 0.15), Guess("monarch butterfly", "bug", 0.147)), None).words() == "Viceroy or monarch butterfly"


def test_a_town_with_a_name_of_its_own_is_known_though_it_is_small():
    from aurelia.mind.places import find
    assert [p.name for p in find("Cabin in Tromsø: $1,200")] == ["Tromsø"]


def test_a_photo_without_a_name_is_what_the_largest_thing_in_it_is(tmp_path, monkeypatch):
    """A car on a crossing between trees looks like nothing she has a name for. It is a car all the same."""
    from types import SimpleNamespace
    from aurelia.mind.dive import Diver
    from aurelia.mind.eyes import Guess, Sight
    from aurelia.mind.nets import Seen
    diver = Diver.__new__(Diver)
    diver.abilities = SimpleNamespace(has=lambda key: True)
    found = [Seen("Car", 0.77, (100, 200, 500, 200)), Seen("Traffic Light", 0.9, (500, 20, 30, 60)), Seen("Person", 0.95, (0, 0, 700, 400))]
    diver.nets = SimpleNamespace(things=lambda picture, least: found)
    guesses = (Guess("BMW M5", "car", 0.095), Guess("traffic light", "thing", 0.094), Guess("Audi A5", "car", 0.093))
    diver.scholar = SimpleNamespace(eyes=SimpleNamespace(numbers=lambda p: None, judge=lambda n, many: Sight(guesses)))
    name, sort, score, seen = diver.main_thing(np.zeros((480, 720, 3), np.uint8))
    assert (name, sort, score) == ("car", "car", 0.77) and seen.best.name == "BMW M5" and len(seen.guesses) == 2
    found[:] = found[1:]
    assert diver.main_thing(np.zeros((480, 720, 3), np.uint8)) is None        # only small things, and somebody


def test_a_bench_is_no_bench_press():
    from aurelia.mind.lookup import _more_than
    assert _more_than("bench", "Bench press") and not _more_than("bench", "Bench (furniture)") and not _more_than("puffin", "Puffin") and not _more_than("torii gate", "Torii gate tax")


def test_an_edited_photo_on_another_page_is_looked_at_anew(tmp_path):
    """Same window, same size, same place, and all but the same picture: only the address tells."""
    from types import SimpleNamespace
    scholar = Scholar.__new__(Scholar)
    import threading
    scholar._wake, scholar.look, scholar._next, scholar._count, scholar._dived, scholar._thread = threading.Condition(), None, None, 0, [], object()
    photo = Target("image", (40, 107, 1024, 680), window="Photo - Google Chrome", app="chrome")
    scholar.on(photo, "http://a.example/beetle.html")
    first = scholar.look
    first.about = "picture"
    scholar._dived = [first]
    scholar.on(photo, "http://a.example/beetle.html#zoom")
    assert scholar.look is first
    scholar.on(photo, "http://a.example/edited.html")
    assert scholar.look is not first and scholar.look.address.endswith("edited.html")


def test_more_than_one_are_these():
    from aurelia.mind.scholar import _PLURAL
    assert all(_PLURAL.search(w) for w in ("earrings", "trousers", "trousers or overskirt", "car keys")) and not any(_PLURAL.search(w) for w in ("camera lens", "bus", "glass", "cactus", "waffle iron", "tennis", "axis"))


def test_others_on_a_story_are_about_the_same_thing():
    from aurelia.mind.lookup import same_story
    dog = "Central Pa. firefighters rescue determined dog from third-story roof on Christmas"
    assert not same_story("Russian strikes kill at least 5, injure 20 in Ukraine after Christmas ceasefire expires", dog)
    assert same_story("Firefighter saves dog stuck on a roof", dog) and not same_story("New year, new roof: what it costs", dog)
    assert not same_story("", dog)


def test_another_photo_at_the_same_spot_starts_anew(tmp_path, monkeypatch):
    """The next photo in a viewer, of the same size: nothing of the one before is told of it."""
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)])
    made, _, shown = scholar(tmp_path, eyes, monkeypatch)
    made.on(PICTURE)
    until(lambda: made.look is not None and made.look.depth == 2 and [s["title"] for s in shown[-1:]] == ["lion"])
    time.sleep(0.2)                                         # what was found last is up by now
    lion, times = made.look, len(shown)
    made.on(None)
    made.on(PICTURE)                                        # back on it: it is the same one, and all is there still
    until(lambda: made.look.state == "ready")
    assert made.look is lion and len(shown) == times
    made.on(None)
    eyes.given = [("ladybird", "insect", 0.15), ("beetle", "insect", 0.11)]
    made._see = lambda rect: (255 - STRIPES, b"\xff\xd8jpeg")
    made.on(PICTURE)
    until(lambda: made.look is not lion and made.look.name == "ladybird")
    assert "Scientific name" in lion.rows and lion.name == "lion" and "Panthera leo" not in made.look.rows.values()
    made._see = lambda rect: (STRIPES, b"\xff\xd8jpeg")
    made.close()


def test_what_she_did_herself_is_no_news(tmp_path, monkeypatch):
    from aurelia.mind.scholar import Look
    made, _, _ = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch)
    made.braid.add("What I did", "Open https://www.bing.com/search?q=lion", kind="did")
    look = Look(PICTURE, ("a",), 0.0, name="lion")
    assert made._ties(look) == []
    made.braid.add("Mail from Sam", "The lion exhibit opens on Friday.")
    assert len(made._ties(look)) == 1


def test_her_eyes_take_the_quicker_form_once_it_is_there(tmp_path):
    """Both forms are the same model. The one a processor runs in half the time is used from the look after it has come."""
    from aurelia.mind import eyes as module
    read = []

    class Net:
        def run(self, names, given):
            return [np.ones((1, 768), np.float32)]

    eyes = Eyes(where=tmp_path)
    eyes._session = lambda name: read.append(name) or Net()
    picture = np.zeros((300, 300, 3), np.uint8)
    (tmp_path / "seeing.onnx").write_bytes(b"x")
    eyes.numbers(picture)
    eyes.numbers(picture)
    assert read == ["seeing.onnx"] and not eyes.quick and eyes.looks == 2
    name, (_, size, _) = next(iter(module.QUICK.items()))
    with open(tmp_path / name, "wb") as file:
        file.truncate(size - 1)                     # half fetched: not yet
    eyes.numbers(picture)
    assert read == ["seeing.onnx"]
    with open(tmp_path / name, "wb") as file:
        file.truncate(size)
    eyes.numbers(picture)
    assert eyes._took and len(eyes._took) == 1      # timed anew with the new form
    eyes.numbers(picture)
    assert read == ["seeing.onnx", name] and eyes.quick and not eyes.slow


def test_the_model_is_read_while_the_pointer_comes_to_rest(tmp_path, monkeypatch):
    from aurelia.mind import eyes as module
    read = []
    eyes = Eyes(where=tmp_path)
    eyes._session = lambda name: read.append(name) or object()
    monkeypatch.setattr(module, "ready", lambda: False)
    eyes.warm()
    time.sleep(0.2)
    assert read == []                               # nothing to read yet
    monkeypatch.setattr(module, "ready", lambda: True)
    eyes.warm()
    until(lambda: read == ["seeing.onnx"])
    eyes.warm()
    time.sleep(0.2)
    assert read == ["seeing.onnx"]                  # once


def test_after_some_pictures_she_gets_the_quicker_form(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from aurelia.mind import scholar as module
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.2)])
    mind, _, _ = scholar(tmp_path, eyes, monkeypatch)
    wanted = []
    mind.diver = SimpleNamespace(abilities=SimpleNamespace(want=lambda key, *more: wanted.append(key)))
    eyes._took = [450.0] * 6
    eyes.looks = module.QUICK_AFTER - 1
    mind._quicker()
    assert wanted == []                             # not for a picture now and then
    eyes.looks = module.QUICK_AFTER
    eyes._took = [205.0] * 6
    mind._quicker()
    assert wanted == []                             # and not where a look is quick as it is
    eyes._took = [450.0, 430.0, 205.0, 440.0, 460.0, 900.0]
    mind._quicker()
    assert wanted == ["quick_eyes"]
    name, (_, size, _) = next(iter(__import__("aurelia.mind.eyes", fromlist=["QUICK"]).QUICK.items()))
    with open(tmp_path / name, "wb") as file:
        file.truncate(size)
    mind._quicker()
    assert wanted == ["quick_eyes"]                 # she has it


def test_the_large_pieces_of_a_picture_come_first_and_she_stops_when_nobody_looks():
    """A look at a piece takes a quarter of a second and there are some twenty: what the large ones show is handed
    over at once, the small ones follow by promise, and none is looked at once the pointer has gone."""
    from aurelia.mind.eyes import Eyes, Guess, Sight
    picture = np.random.default_rng(3).integers(0, 120, (400, 600, 3), np.uint8)
    picture[:60, :60] = np.random.default_rng(4).integers(200, 255, (60, 60, 3), np.uint8)       # the helmet, top left

    def eyes_with(looked):
        eyes = Eyes(1)
        eyes._names, eyes._table = [("Bicycle helmet", "thing"), ("Bicycle wheel", "thing")], np.eye(2, 768, dtype=np.float32)
        start = picture.__array_interface__["data"][0]

        def numbers(piece):
            at = piece.__array_interface__["data"][0] - start
            looked.append((at % 1800 // 3, at // 1800, piece.shape[1]))
            return np.eye(1, 768, dtype=np.float32)[0] * ((0.25 if piece.shape[1] < 300 else 0.2) if piece[:60, :60].mean() > 180 else 0.0)
        eyes.numbers = numbers
        return eyes

    whole = Sight((Guess("cyclist", "thing", 0.14),), np.zeros(768, np.float32))
    looked, early = [], []
    found = eyes_with(looked).parts(picture, whole, first=lambda parts: early.append((len(looked), [g.name for g, _ in parts])))
    large = [piece for piece in looked if piece[2] == 300]
    assert looked[:len(large)] == large and len(large) == 6 and len(looked) == 18         # the large ones first, then all the small ones
    assert early == [(6, ["Bicycle helmet"])]                                                 # told before a small one was looked at
    assert looked[6][0] < 150 and looked[6][1] < 150                                          # and those begin where the helmet showed
    assert [g.name for g, _ in found] == ["Bicycle helmet"] and found[0][1][2] == 180         # the small piece shows it as well, and closer

    looked = []
    found = eyes_with(looked).parts(picture, whole, still=lambda: len(looked) < 8)
    assert len(looked) == 8 and [g.name for g, _ in found] == ["Bicycle helmet"]            # what was found so far is kept

    looked = []
    assert eyes_with(looked).parts(picture, whole, still=lambda: False) == [] and not looked


def test_a_look_gets_more_threads_than_what_never_stops_and_a_core_is_left():
    from aurelia.sense.profile import PROFILES, burst_threads
    balanced, lite = PROFILES["balanced"], PROFILES["lite"]
    assert [burst_threads(balanced, cores) for cores in (1, 2, 4, 6, 16)] == [2, 2, 3, 4, 4]
    assert [burst_threads(lite, cores) for cores in (2, 4)] == [1, 2]


def test_a_photo_in_black_and_white_is_a_photo_and_a_page_of_text_is_none():
    import cv2

    from aurelia.sense.shapes import _grey_photo, like_a_photo
    from aurelia.sense.watch import _photo_within
    from aurelia.sense.snap import Target
    grain = np.random.default_rng(7).integers(0, 256, (60, 105)).astype(np.float32)
    tone = cv2.GaussianBlur(cv2.resize(grain, (420, 240), interpolation=cv2.INTER_CUBIC), (0, 0), 2)
    tone = np.clip(tone + np.random.default_rng(8).normal(0, 6, tone.shape), 0, 255).astype(np.uint8)
    photo = np.dstack([tone] * 3)                           # a surface of the Moon, as good as: grey, grainy, no ground
    assert like_a_photo(photo)
    page = np.full((400, 600, 3), 255, np.uint8)
    for row in range(20, 390, 18):
        cv2.putText(page, "The quick brown fox jumps over the lazy dog 0123456789", (10, row), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    ramp = np.dstack([np.tile(np.linspace(0, 255, 400).astype(np.uint8), (300, 1))] * 3)
    assert not like_a_photo(page) and not like_a_photo(255 - page) and not _grey_photo(ramp)
    # Small, on black ground: the piece of screen around the pointer is half ground and looks like no photo; its outline does.
    screen = np.zeros((340, 560, 3), np.uint8)
    screen[60:270, 70:490] = photo[:210]
    assert not like_a_photo(screen)
    outline = Target("shape", (1070.0, 560.0, 420.0, 210.0), label="grey shape")
    assert _photo_within(screen, (1000, 500), 1250, 680, (None, outline))
    assert not _photo_within(screen, (1000, 500), 1010, 510, (outline,))        # the pointer is beside it
    button = Target("shape", (1070.0, 560.0, 420.0, 210.0), label="rectangle")
    flat = np.zeros((340, 560, 3), np.uint8)
    flat[60:270, 70:490] = 128
    assert not _photo_within(flat, (1000, 500), 1250, 680, (button,))


def _article(site, title, day, body):
    paragraphs = "".join(f"<p>{line}</p>" for line in body.split("\n"))
    return (f'<!doctype html><html><head><title>{title} | {site}</title><meta property="og:site_name" content="{site}"><meta property="og:type" content="article">'
            f'<meta property="article:published_time" content="{day}T08:00:00Z"></head><body><h1>{title}</h1>{paragraphs}</body></html>').encode()


def test_a_second_article_on_a_story_is_laid_beside_the_first(tmp_path, monkeypatch):
    from test_mind_articles import ONE, TWO as SECOND
    sites = {"herald": _article("The Herald", ONE.title, ONE.at, ONE.text), "courier": _article("The Courier", "Peru earthquake: death toll rises to 15 as rescuers reach villages", SECOND.at, SECOND.text)}
    lookup = Lookup(web, lambda url, *a, **k: next((body for name, body in sites.items() if name in url), RSS))
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch, lookup=lookup)
    made.braid.add("Peru notes", "Hostel in Cusco from 15 May. Train to Machu Picchu on 16 May.")
    made.on(Target("line", (0, 0, 300, 20), label="A powerful earthquake", window="Earthquake strikes southern Peru - Chrome", app="chrome"), "https://www.herald.example.com/world/peru-quake")
    until(lambda: shown)
    assert made.look.beside is None and "same story" not in " ".join(b["say"] for b in shown[0]["briefing"]["beats"])
    made.on(None)
    made.on(Target("line", (0, 0, 300, 20), label="The death toll", window="Peru earthquake: death toll rises - Chrome", app="chrome"), "https://www.courier.example.com/2026/dec/28/peru-earthquake")
    until(lambda: len(shown) > 1)
    look = made.look
    assert look.beside is not None and look.beside.two.site == "The Herald" and look.rows["Also read"] == "The Herald: differs on the death toll"
    said = " ".join(b["say"] for b in shown[-1]["briefing"]["beats"])
    assert "The Courier and The Herald write about the same story." in said and "They differ on the death toll: The Courier says 15, The Herald says 12." in said
    table = next(w for w in shown[-1]["windows"] if w["id"] == "beside")["payload"]
    assert table["columns"] == ["What", "The Courier", "The Herald"] and table["rows"][0] == ["Differs: the death toll", "15", "12"]
    assert any("Peru notes" in tie and "Cusco" in tie for tie in made.relations(look))
    assert [p.site for p in made.articles_read()] == ["The Herald", "The Courier"]
    made.on(None)                           # looked at again, from another line of it: it is still laid beside the first
    made.on(Target("line", (0, 60, 300, 20), label="Rescuers reached", window="Peru earthquake: death toll rises - Chrome", app="chrome"), "https://www.courier.example.com/2026/dec/28/peru-earthquake")
    until(lambda: made.look is not look and made.look.state == "ready")
    assert made.look.beside is not None and made.look.rows["Also read"] == "The Herald: differs on the death toll"
    made.close()


def test_a_second_look_at_the_same_thing_does_not_repeat_what_was_just_said(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.2), ("tiger", "animal", 0.1)]), monkeypatch)
    for number, rect in enumerate(((0, 0, 400, 300), (10, 10, 380, 280))):         # the same animal, in another window a moment later
        made.on(None)
        made.on(Target("image", rect, window=f"Photos {number} - Chrome", app="chrome"))
        until(lambda: made.look is not None and made.look.state == "ready" and made.standing is made.look, 8)
        time.sleep(0.4)
    beats = [b["say"] for scene in shown for b in (scene.get("briefing") or {}).get("beats", [])]
    assert beats.count("The lion is a large cat native to Africa and India.") == 1 and sum(say.startswith("This is a lion") for say in beats) == 2, beats
    made.close()


def test_bare_figures_read_off_a_picture_are_not_looked_up_as_a_year(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from aurelia.mind.dive import Detail
    from aurelia.mind.scholar import Look
    asked = []
    lookup = SimpleNamespace(about=lambda name, sort="", news=True: asked.append(name) or Found(name))
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("tram", "vehicle", 0.2)]), monkeypatch, lookup=lookup)
    made.rest_s = 0.0
    whole = Look(story="s", target=PICTURE, key=("k",), began=time.monotonic())
    whole.record = 1
    for name, looked in (("“769”", False), ("“Harbour Cafe”", True)):
        asked.clear()
        look = Look(story="s2", target=PICTURE, key=("k", name), began=time.monotonic())
        look.detail, look.whole = Detail(name, "words", 97, (0, 0, 10, 10), rows={"Read": name.strip("“”")}), whole
        made._now = look
        monkeypatch.setattr(made, "_wait", lambda *a: True)
        monkeypatch.setattr(made, "_still", lambda *a: True)
        try:
            made._of_detail(look)
        except Exception:
            assert looked                       # what comes after the look-up is not this test's business
        assert bool(asked) == looked


def test_an_app_is_named_with_its_maker_and_its_dates_are_shown_not_read_out(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, []), monkeypatch)
    monkeypatch.setattr("aurelia.mind.scholar.apps.about", lambda name: {"App": "Google Chrome", "Made by": "Google LLC", "Installed": "2026-12-14", "Updated": "2026-12-02", "Version": "143.0"})
    made.on(Target("control", (10, 10, 60, 60), label="Google Chrome", window="Desktop", app="explorer"))
    beats = lambda: [b["say"] for scene in shown for b in (scene.get("briefing") or {}).get("beats", [])]
    until(lambda: any("Made by" in say for say in beats()), 6)
    said = " ".join(beats())
    assert "Made by Google LLC." in said and "Installed" not in said and "updated" not in said.lower()
    assert any("2026" in json.dumps(w) or "14 December" in json.dumps(w) for w in shown)      # the dates are in its window all the same


def test_back_on_a_picture_she_goes_on_where_she_stopped(tmp_path, monkeypatch):
    eyes = FakeEyes(tmp_path, [("lion", "animal", 0.15)])
    made, told, shown = scholar(tmp_path, eyes, monkeypatch)
    seen, asked, about = [], [], made.lookup.about
    see = eyes.see
    eyes.see = lambda picture, most=5: seen.append(1) or see(picture, most)
    made.lookup.about = lambda name, *a, **k: asked.append(name) or about(name, *a, **k)
    made.on(PICTURE)
    until(lambda: made.look.state == "ready" and made.look.dug)
    first, times = made.look, (len(seen), len(asked))
    made.on(None)
    time.sleep(0.3)
    x, y, w, h = PICTURE.rect
    made.on(replace(PICTURE, rect=(x, y, w * 0.96, h)))         # its edge is found a little differently this time
    time.sleep(0.5)
    assert made.look is first
    assert (len(seen), len(asked)) == times and made.look.state == "ready"
    made.close()


def test_what_a_car_is_stands_in_its_window_and_is_not_read_out(tmp_path, monkeypatch):
    lookup = Lookup(web, raw)
    lookup.about = lambda name, sort="", news=True: Found(name, sort, name, text="A car is a motor vehicle with wheels. Most carry people.", sources=["Wikipedia"],
                                                           news=[{"title": "The car of tomorrow", "link": "https://example.com/c", "source": "The Post", "at": "25 Dec 2026"}])
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("car", "vehicle", 0.2)]), monkeypatch, lookup=lookup)
    made.on(PICTURE)
    until(lambda: shown and "news" in {w["id"] for w in shown[-1]["windows"]})
    time.sleep(0.3)
    said = " ".join([*(b["say"] for scene in shown for b in scene.get("briefing", {}).get("beats", ())), *(s for w, s in told if w == "speak")])
    assert "This is a car" in said and "motor vehicle" not in said and "The car of tomorrow" not in said
    assert "motor vehicle" in str(shown) and "The car of tomorrow" in str(shown)      # shown, all the same
    made.close()


def test_quiet_she_shows_what_she_finds_and_notes_its_name_in_one_line(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)]), monkeypatch, quiet=True)
    made.on(PICTURE)
    until(lambda: len(shown) >= 2 and {"news", "parts"} <= {w["id"] for w in shown[-1]["windows"]})
    assert not any(what == "speak" for what, _ in told)                 # nobody asked: not a word aloud
    assert [said for what, said in told if what == "note"] == ["This is a lion, perhaps a grown female."]
    assert all(not (scene.get("briefing") or {}).get("beats") for scene in shown)
    assert {"picture", "facts", "where"} <= {w["id"] for w in shown[-1]["windows"]}     # and everything stands in its window all the same
    made.close()


def test_quiet_she_speaks_of_what_she_was_asked_about(tmp_path, monkeypatch):
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)]), monkeypatch, quiet=True)
    made.rest_s = 0.4
    made.on(PICTURE)
    until(lambda: ("state", "named") in told)
    made.asked_about()                                                  # "tell me about this"
    until(lambda: len(shown) >= 1 and any((scene.get("briefing") or {}).get("beats") for scene in shown) or any(what == "speak" for what, _ in told))
    said = " ".join([*(b["say"] for scene in shown for b in (scene.get("briefing") or {}).get("beats", ())), *(s for what, s in told if what == "speak")])
    assert "lion" in said
    assert not made.aloud(None)                                         # and of nothing else
    made.close()


def test_a_guess_is_said_as_one_and_without_a_figure():
    look = SimpleNamespace(name="van", sort="vehicle", sure="likely", trait="", chance=56, detail=None)
    assert Scholar._called(look) == "This looks like a van."            # "looks like" says it: the figure stands in the box
    assert Scholar._called(SimpleNamespace(name="van", sort="vehicle", sure="sure", trait="", chance=97, detail=None)) == "This is a van."


def test_a_named_place_needs_to_stand_clear_and_spellings_are_one_name():
    from aurelia.mind.eyes import _no_thin_landmarks
    kept = lambda *guesses: {g[0].lower(): Guess(*g) for g in guesses}
    # A square with a cathedral looked a little more like the Kremlin than like St. Peter's: neither is said.
    left = _no_thin_landmarks(kept(("Moscow Kremlin", "place", 0.106), ("St. Peter's Basilica", "place", 0.099), ("cathedral", "place", 0.099), ("dome", "thing", 0.094)))
    assert list(left) == ["cathedral", "dome"]
    # The Eiffel Tower, far ahead of all else, is the Eiffel Tower.
    left = _no_thin_landmarks(kept(("Eiffel Tower", "place", 0.16), ("tower", "place", 0.11)))
    assert next(iter(left)) == "eiffel tower"
    # And a plain harbour in front is not touched by a named place further down.
    left = _no_thin_landmarks(kept(("harbor", "place", 0.121), ("Sydney Opera House", "place", 0.09)))
    assert list(left) == ["harbor", "sydney opera house"]
    assert Sight((Guess("harbor", "place", 0.121), Guess("harbour with boats", "scene", 0.118), Guess("dock", "thing", 0.1))).words() == "harbor"


def test_when_the_plain_name_finds_nothing_the_more_exact_one_she_all_but_saw_is_asked(tmp_path, monkeypatch):
    class Shelf(Lookup):
        def about(self, name, sort="", news=True, **more):
            self.asked = [*getattr(self, "asked", []), name]
            return Found(name=name, title="Red fox", text="The red fox is the largest of the true foxes.", sources=["an encyclopedia"]) if name == "red fox" else Found(name=name)
    shelf = Shelf(web, raw)
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("fox", "thing", 0.126), ("red fox", "animal", 0.119), ("kit fox", "animal", 0.09)]), monkeypatch, lookup=shelf)
    made.on(PICTURE)
    until(lambda: "ready" in [s for w, s in told if w == "state"])
    assert shelf.asked[:2] == ["fox", "red fox"]
    assert made.look.found.title == "Red fox" and dict((k, v) for k, v, _ in made.rows()).get("Asked as") == "red fox"
    made.close()


def test_a_photo_of_a_street_plaque_she_cannot_name_is_the_street_it_names(tmp_path, monkeypatch):
    from aurelia.mind.nets import Written
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("brass", "thing", 0.089), ("traffic sign", "thing", 0.088)]), monkeypatch, online=False)
    rows = [Written("8°Arrt", 0.85, (643, 240), (238, 98), 0.0), Written("AVENUE", 1.0, (643, 477), (419, 108), 0.0), Written("DES", 1.0, (641, 575), (123, 57), 0.0), Written("CHAMPS ELYSEES", 0.92, (636, 665), (880, 152), 0.0)]
    monkeypatch.setattr(Scholar, "nets", property(lambda self: SimpleNamespace(writing=lambda picture, least=0.6, longest=1280: rows)))
    look = Look(Target("image", (0, 0, 1280, 935), label="", window="Photo - Chrome", app="chrome"), "k", 0.0)
    look.picture, look.about = np.zeros((935, 1280, 3), np.uint8), "picture"
    assert made._lettered(look)
    assert look.name == "Avenue des Champs Elysees" and look.sort == "place" and look.sure == "sure"
    assert look.deeper["Street sign"] == look.name and photo_of_a_place(look)
    assert "AVENUE" in look.rows["It says"]
    # A photo with a few small words in a corner is not a sign.
    small = Look(Target("image", (0, 0, 1280, 935), label="", window="Photo - Chrome", app="chrome"), "k", 0.0)
    small.picture = np.zeros((935, 1280, 3), np.uint8)
    rows[:] = [Written("Photo by someone", 0.95, (1100, 900), (160, 22), 0.0)]
    assert not made._lettered(small)
    made.close()


def test_a_storm_over_a_cathedral_is_a_cathedral_and_a_tram_in_a_street_can_be_asked_where():
    from aurelia.mind.eyes import _weather_behind
    kept = lambda *guesses: {g[0].lower(): Guess(*g) for g in guesses}
    assert next(iter(_weather_behind(kept(("thunderstorm", "sky", 0.101), ("dome", "thing", 0.094), ("cathedral", "place", 0.093))))) == "dome"
    assert next(iter(_weather_behind(kept(("thunderstorm", "sky", 0.14), ("field", "place", 0.09))))) == "thunderstorm"       # nothing but the storm
    assert next(iter(_weather_behind(kept(("Moon", "sky", 0.12), ("night sky", "sky", 0.11))))) == "moon"
    look = SimpleNamespace(about="picture", whole=None, picture=np.zeros((300, 400, 3), np.uint8), deeper={}, sort="vehicle", sure="sure",
                           sight=Sight((Guess("tram", "vehicle", 0.126), Guess("cable car", "vehicle", 0.113), Guess("street", "place", 0.085))))
    assert photo_of_a_place(look)                                       # before she has studied the surroundings
    look.sight = Sight((Guess("cat", "cat", 0.13), Guess("kitchen", "scene", 0.1)))
    assert not photo_of_a_place(look)
    assert photo_of_a_place(SimpleNamespace(about="sign", whole=None, picture=None, deeper={}))       # the plaque of a street, locked by its lettering
    assert list(_weather_behind(kept(("dome", "thing", 0.097), ("thunderstorm", "sky", 0.096), ("cathedral", "place", 0.093))))[:2] == ["dome", "cathedral"]   # nor the "or"
    look.sight = Sight((Guess("tram", "vehicle", 0.126), Guess("street", "place", 0.085)))
    assert photo_of_a_place(SimpleNamespace(about="picture", whole=look, picture=np.zeros((40, 60, 3), np.uint8), deeper={}))       # a billboard in that photo


def test_a_car_in_a_video_is_not_met_with_the_news_of_cars_anywhere():
    """A plain name is in the news all over the world. Only what is about the place of the video belongs beside it."""
    from types import SimpleNamespace
    from aurelia.mind.scholar import Scholar
    asked = []
    rows = [{"title": "Tram derails in Gdansk", "link": "", "source": "", "at": ""}, {"title": "Lisbon tram line reopens", "link": "", "source": "", "at": ""}]
    lookup = SimpleNamespace(news=lambda words, only="": asked.append(words) or rows, news_of=lambda name, sort: asked.append(name) or rows)
    town = [""]
    scholar = SimpleNamespace(lookup=lookup, town=lambda: town[0], _still=lambda look: True)
    def news_for(name, sort):
        look = SimpleNamespace(sort=sort, found=SimpleNamespace(news=[]))
        Scholar._news_of(scholar, look, name)
        return [row["title"] for row in look.found.news]
    assert news_for("tram", "vehicle") == [] and asked == []
    town[0] = "Lisbon"
    assert news_for("tram", "vehicle") == ["Lisbon tram line reopens"]
    assert len(news_for("lion", "animal")) == 2 and len(news_for("Ford Fiesta", "vehicle")) == 2


def test_the_reticle_moves_on_while_she_gives_memory_back(tmp_path, monkeypatch):
    """The HUD stood still for 13 seconds: it waited for the lock she held while a network was put away."""
    import threading
    resting, go = threading.Event(), threading.Event()

    class Eyes:
        def rest(self):
            resting.set()
            go.wait(5)

        def __getattr__(self, name):
            return lambda *a, **k: None
    mine = scholar(tmp_path, Eyes(), monkeypatch)
    mine = mine[0] if isinstance(mine, tuple) else mine
    try:
        mine._thread = threading.Thread(target=mine._run, daemon=True)
        mine._thread.start()

        def nudged():
            with mine._wake:
                mine._wake.notify_all()
            return resting.wait(0.05)
        until(nudged)
        began = time.monotonic()
        mine.on(None)
        assert time.monotonic() - began < 0.5
    finally:
        go.set()
        mine.close()
