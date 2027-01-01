"""Signs and vehicles of a playing video, looked into from their snapshots in the background."""

import time

import numpy as np

from aurelia.hud.ambient import SIGN_STORY, Where
from aurelia.hud.sightings import TITLE
from aurelia.mind.nets import Written
from aurelia.mind.sightings import SIGN
from test_hud_ambient import app, helper, open_stories, playing  # noqa: F401 - fixtures
from test_hud_assistant import until


def street(*lines, tall=30):
    """A picture and the lettering in it, one line below the other."""
    picture = np.full((360, 640, 3), 90, np.uint8)
    return picture, [Written(text, score, (200, 60 + 34 * n), (16 * len(text), tall), 0.0) for n, (text, score) in enumerate(lines)]


def test_a_sign_that_went_by_is_translated_looked_up_and_shown_from_its_snapshot(app, helper, playing, monkeypatch):
    research, mine = playing, playing.sightings
    monkeypatch.setattr(research.nets, "writing", lambda picture, least, **more: [])
    research.ambient.where = Where("Ljubljana", 46.05, 14.5, "SI")
    research.abilities.by_herself = False                       # nothing is fetched in a test
    mine.begin("Walk", False)
    picture, written = street(("KAVARNA ZVEZDA", 0.9))
    picture[..., 0] = 200                                       # blue, as the follower hands it over
    mine.read(written, {}, picture, time.monotonic() - 5)       # five seconds ago; nothing of it is in the picture now
    assert until(app, lambda: any(one.done for one in mine.album.known(SIGN)), 5)
    one = mine.album.known(SIGN)[0]
    assert one.found is not None and one.english.startswith("Café") and one.language == "Slovenian"
    research.ambient.tick()
    assert until(app, lambda: SIGN_STORY in open_stories(helper))
    windows = {w.id: w.payload for w in helper.manager.stories[SIGN_STORY].scene.windows}
    fields = {f["label"]: f["value"] for f in windows["sign"]["fields"]}
    assert fields["It says"] == "KAVARNA ZVEZDA" and fields["In English"].startswith("Café") and windows["seen"]["image"].startswith("data:image/jpeg")
    small = mine.panel.rows[0].image.pixelColor(2, 2)
    assert small.blue() > 180 > small.red()                     # and blue it stays in the list
    assert mine.panel.title == TITLE and mine.panel.rows[0].image is not None and "Café" in mine.panel.rows[0].line
    research.ambient._late_at -= 60                             # read by now: it comes down, and does not come again
    research.ambient.tick()
    app.processEvents()
    assert SIGN_STORY not in open_stories(helper) and one.shown
    mine.end()


def test_the_large_reader_has_the_last_word_only_where_it_is_about_as_sure():
    from aurelia.mind.nets import Nets

    class Large(Nets):
        def __init__(self, has):
            self.abilities = type("Has", (), {"has": staticmethod(lambda key: has)})()

        def _line(self, reader, strip, turned, soon):
            assert reader == "reader_fine" and not turned
            return self.says
    nets = Large(True)
    nets.says = ("Velhinho", 0.8)
    assert nets.finer(None, 0.93) == ("Velhinho", 0.8) and nets.finer(None, 0.99) == ("", 0.0)
    nets.says = ("Vslh", 0.5)
    assert nets.finer(None, 0.4) == ("", 0.0)
    assert Large(False).finer(None, 0.7) == ("", 0.0)


def test_a_part_of_the_street_is_looked_at_from_nearer_and_its_seam_is_no_word():
    from aurelia.mind.nets import Nets
    seen = []

    class Look(Nets):
        def __init__(self):
            pass

        def writing(self, picture, least, longest=0, known=None, **more):
            seen.append(picture.shape[:2])
            return [Written("CORK", 0.9, (100, 50), (60, 20), 0.0), Written("RESTAU", 0.9, (picture.shape[1] - 30, 90), (60, 20), 0.0)]
    look, picture = Look(), np.full((720, 1280, 3), 160, np.uint8)
    slow = [look.street(picture, turn, both=False) for turn in range(4)]
    assert seen[0] == seen[2] == (720, 1280) and seen[1][1] == seen[3][1] < 0.6 * 1280
    assert [one.text for one in slow[1]] == ["CORK"] and slow[3][0].middle[0] > 0.44 * 1280 + 90 and len(slow[0]) == 2
    del seen[:]
    assert sorted(one.text for one in look.street(picture, 0)) == ["CORK", "RESTAU"] and len(seen) == 2      # the same sign in both looks is one


def test_the_mark_of_who_made_the_video_is_no_sign_of_the_street():
    from aurelia.hud.sightings import makers_mark
    assert makers_mark("Some Body some.body.com", 0.88, 0.83, 0.03) and makers_mark("@somebody", 0.1, 0.9, 0.02)
    assert not makers_mark("Pizzeria Roma www.roma.it", 0.5, 0.4, 0.03)         # on a wall
    assert not makers_mark("Cafe Central", 0.9, 0.9, 0.03) and not makers_mark("St. Mary", 0.9, 0.9, 0.03)


def test_her_own_lists_are_never_read_as_signs(app, helper, playing):
    mine = playing.sightings
    mine.begin("Walk", False)
    picture, written = street(("GRAND HOTEL", 0.97))
    mine.read(written, {}, picture, time.monotonic())
    assert until(app, lambda: mine.panel.isVisible(), 6)
    helper._measure()
    assert mine.panel.geometry().getRect() in [tuple(box) for box in helper._boxes]
    mine.end()


def test_the_number_on_the_tail_stands_in_the_window_of_the_plane(helper):  # noqa: F811
    import numpy as np
    sightings = helper.research.sightings
    view = np.full((60, 120, 3), 120, np.uint8)
    plane = sightings.album.vehicle(7, "white airplane", "white", view, 1.0, 7200.0)
    assert sightings.painted_on(7) == {}
    plane.tail, plane.airline = "9N-AIY", "Tara Air"
    sightings.album.callsign("9N-AIY", "tail9N-AIY", view, 1.0, 1.0).rows = {"Registered in": "Nepal"}
    assert sightings.painted_on(7) == {"Number": "9N-AIY", "Airline": "Tara Air", "Registered in": "Nepal"}


def test_the_shops_tell_which_street_it_is(app, helper, playing):
    from test_mind_together import chain, shop

    from aurelia.hud.ambient import TITLE_SAYS, Where
    ambient, sightings = helper.research.ambient, helper.research.sightings
    ambient._place_known(Where("Vancouver", 49.28, -123.12, "CA", TITLE_SAYS))
    found = (chain(shop("Roots", 5, 4, "West 4th Avenue 2000"), shop("Roots", 0, 0, "Robson Street 1001")), shop("Bell", 0.1, 0, "Robson Street 1040"), shop("Ecco", 0.15, 0, "Robson Street 1080"))
    for n, one in enumerate(found):
        sign = sightings.album.sign([one.name], [f"s{n}"], None, 1.0 + n, 0.99, 40.0)
        sign.found, ambient.behind[f"s{n}"] = one, one
        sightings._which_branch(sign)
    assert until(app, lambda: ambient.where.name == "Robson Street, Vancouver")
    assert ambient.where.exact and "close together" in ambient.where.how and ambient.behind["s0"].address.startswith("Robson")


def test_a_halted_video_leaves_the_time_to_what_is_still_to_be_read(app, helper, playing, monkeypatch):
    import time

    from aurelia.hud import sightings as module
    follower, sightings = helper.research.follower, helper.research.sightings
    monkeypatch.setattr(module.quiet, "busy", lambda: 0.99)
    monkeypatch.setattr(type(sightings), "unseen", property(lambda self: 3))
    follower._moved = time.monotonic() - 10
    assert follower.still and sightings._room() and helper.research._reads_first()
    follower._moved = time.monotonic()
    assert not follower.still and not helper.research._reads_first()


def test_a_page_about_trams_has_trams_and_no_trains(app, helper, playing):
    from aurelia.hud.research import _OWN_TAG
    from aurelia.mind.nets import Seen
    follower = helper.research.follower
    follower.titled = "tram"
    seen = follower._worth([Seen("Train", 0.8, (0, 0, 90, 40)), Seen("Bus", 0.6, (200, 0, 90, 40)), Seen("Car", 0.8, (400, 0, 90, 40))])
    assert [one.name for one in seen] == ["Tram", "Tram", "Car"]
    follower.titled = ""
    assert [one.name for one in follower._worth(seen)] == ["Tram", "Tram", "Car"]
    assert _OWN_TAG.search("[INFO] AIRPLA") and _OWN_TAG.search("My eyes, now") and not _OWN_TAG.search("Tourist info")


def test_what_stands_on_a_tram_goes_into_its_line_and_the_rest_is_kept_too(app, helper, playing, monkeypatch):
    research, mine = playing, playing.sightings
    monkeypatch.setattr(research.nets, "writing", lambda picture, least, **more: [])
    mine.begin("Trams", False)
    picture = np.random.default_rng(1).integers(0, 255, (360, 640, 3), np.uint8)
    mine.album.vehicle(4, "yellow tram", "yellow", picture[:200, :400], time.monotonic() - 3, 80000.0)
    tram = ("train", (0, 0, 400, 200), 4)

    def one(text, x, y, score=0.97):
        return Written(text, score, (x, y), (18 * len(text), 30), 0.0)
    for n in range(2):
        mine.read([one("M10", 60, 40), one("9068", 100, 150), one("36", 600, 300)], {}, picture, time.monotonic() - 3 + n, [tram])
    seen = mine.album.of("v4")
    assert seen.written == {"Line": "M10", "Vehicle number": "9068"}
    assert mine.lettering.by_themselves() == ["36"] and not mine.album.known(SIGN)
    assert mine.painted_on(4)["Vehicle number"] == "9068"
    assert "number 9068" in mine._row(seen).line
    says = []
    monkeypatch.setattr(helper, "say", lambda text, *a, **k: says.append(text))
    mine.tell()
    assert says and "written on one vehicle" in says[0]
    mine.end()


def test_a_sign_that_runs_beneath_her_own_window_is_only_a_part_of_it(playing):
    picture = np.full((100, 300, 3), 120, np.uint8)
    picture[:, :100] = 0
    cut = playing.sightings._under_a_window
    assert cut(picture, 102, 40, 200, 60) and not cut(picture, 150, 40, 250, 60)


def test_the_number_on_her_own_box_is_not_taken_for_a_trams(playing):
    from types import SimpleNamespace
    playing.follower.tracker.tracks = [SimpleNamespace(number=298)]
    picture = np.zeros((1080, 1920, 3), np.uint8)
    tag = playing.sightings._a_tag
    assert tag(Written("298", 1.0, (10, 10), (30, 15), 0.0), picture)
    assert not tag(Written("298", 1.0, (10, 10), (80, 40), 0.0), picture) and not tag(Written("299", 1.0, (10, 10), (30, 15), 0.0), picture)
    playing.follower.tracker.tracks = []


def test_one_sign_of_the_states_mark_misread_does_not_make_a_second_aircraft(playing, monkeypatch):
    from aurelia.mind.places import Place
    mine = playing.sightings
    mine.begin("Lukla", False)
    monkeypatch.setattr(playing.ambient, "where", Place("Lukla", "NP", lat=27.7, lon=86.7))
    picture = np.full((200, 400, 3), 90, np.uint8)
    for number, tail in ((1, "5N-AIY"), (2, "9N-AIY"), (3, "5N-AIY"), (4, "9N-AFX")):
        plane = mine.album.vehicle(number, "white airplane", "white", picture, time.monotonic(), 80000.0) or mine.album.of(f"v{number}")
        plane.tail = tail
        mine._number(plane, picture)
    assert sorted(one.text for one in mine.album.all if one.kind == "aircraft number") == ["9N-AFX", "9N-AIY"]
    assert [mine.album.of(f"v{n}").tail for n in (1, 2, 3, 4)] == ["9N-AIY", "9N-AIY", "9N-AIY", "9N-AFX"]
    mine.end()


def test_her_own_tags_are_no_signs():
    from aurelia.hud.sightings import _LABEL
    assert all(_LABEL.search(text) for text in ("[VID] gre", "[IMG#", '[vpl ere"', "and 2 more", "[IMG] Lukla"))
    assert not any(_LABEL.search(text) for text in ("Bed and Breakfast", "[A] Exit", "9N-AIY", "Rooms and more"))


def test_a_number_beside_the_planes_box_is_the_planes_and_no_sign(playing):
    from aurelia.mind.nets import Written
    mine = playing.sightings
    mine.begin("Lukla", False)
    picture, now = np.full((1080, 1920, 3), 90, np.uint8), time.monotonic()
    mine.album.vehicle(1, "white airplane", "white", picture[:300, :600], now, 180000.0)
    for n, said in enumerate(("9N-AIY", "GN-AIV", "9N-AIY", "9N-AIY")):
        mine.read([Written(said, 0.95, (900, 500), (200, 40), 0.0)], {}, picture, now + n, [("airplane", (300, 300, 550, 300), 1)] if n % 2 == 0 else [])
    assert mine.album.of("v1").tail == "9N-AIY"
    assert not [one.text for one in mine.album.all if one.kind == "sign"]
    mine.end()


def test_a_number_with_a_door_behind_it_or_read_only_at_the_second_look_is_no_sign(playing, monkeypatch):
    from aurelia.mind.nets import Written
    mine = playing.sightings
    mine.begin("Lukla", False)
    picture, now = np.full((1080, 1920, 3), 90, np.uint8), time.monotonic()
    mine.album.vehicle(1, "white airplane", "white", picture[:300, :600], now, 180000.0)
    mine.read([Written("9N-AIY", 0.95, (900, 500), (200, 40), 0.0), Written("L", 0.95, (1020, 500), (20, 40), 0.0)], {}, picture, now + 1, [])
    assert not [one.text for one in mine.album.all if one.kind == "sign"]
    from aurelia.hud import sightings as module
    monkeypatch.setattr(module, "closely", lambda *a, **k: (("9N-AFX",), 0.97))
    one = mine.album.sign(["SN AEX"], ["s1"], picture[:60, :300], now + 1, 0.8, 30.0)
    mine._sign(one)
    assert one.nothing and not mine.album.known("sign")
    mine.end()


def test_the_name_of_the_page_is_not_written_on_a_tram(playing):
    mine = playing.sightings
    playing.ambient.title = "Trams in Berlin, Germany - video - Google Chrome"
    assert mine._of_the_page("in Berlin, Germany - video") and mine._of_the_page("Trams in Berlin, Germany - video")
    assert not any(mine._of_the_page(text) for text in ("Berlin", "Berlin, Germany", "Warschauer Str.", "video store Berlin"))


def test_a_button_in_a_window_of_hers_is_not_written_on_a_tram(app, helper):  # noqa: F811
    """She was behind, and the picture held her card before she had noted where it stood."""
    import time
    from types import SimpleNamespace
    research = helper.research
    card = {"title": "Yellow tram", "payload": {"text": "A tram, also called a streetcar or trolley, runs on rails.", "actions": [{"label": "Encyclopedia"}, {"label": "Pictures"}]}}
    spec, now = SimpleNamespace(model_dump=lambda: card), time.monotonic()
    research.windows_stand([((1500, 20, 380, 300), spec)])
    hers = lambda text, x=1600, y=200, at=now: research._from_her_window(text, x, y, at)
    assert hers("Encyclopedia") and hers("Pictures") and hers("Encyclopedla") and hers("A tram, alsc or trolley,", at=now - 1)
    assert not hers("Encyclopedia", x=700) and not hers("Encyclopedia", at=now - 30)        # somewhere else, or long before
    assert not hers("S+U Hauptbahnhof") and not hers("9068") and not hers("M1")
    for n in range(900):
        research.windows_stand([((n, 0, 10, 10), spec)])
    assert len(research._stood) <= 400 and hers("Pictures", x=890, y=5, at=time.monotonic())


def test_her_own_tags_are_taken_out_of_a_vehicles_picture(helper):  # noqa: F811
    """"17 red tram" stood on the tram in the picture, and the card said line 17."""
    sightings, follower = helper.research.sightings, helper.research.follower
    kept = follower.area, follower.unseen
    follower.area, follower.unseen, follower.tags_lately = (100, 50, 800, 600), None, lambda taken=None: [(140, 80, 60, 20), (5000, 80, 60, 20)]
    try:
        view = np.full((200, 300, 3), 200, np.uint8)
        view[10:30, 20:80] = 0
        sightings._without_tags(view, 20, 20)           # the tag stands at (40, 30) in the video, and at (20, 10) in this view
        assert (view == 200).all()
        follower.unseen = np.zeros((2, 2), bool)        # they were kept out of the picture already
        view[10:30, 20:80] = 0
        sightings._without_tags(view, 20, 20)
        assert (view[10:30, 20:80] == 0).all()
    finally:
        follower.area, follower.unseen = kept
        del follower.tags_lately


def test_the_registers_airline_counts_more_than_a_name_read_beside_the_aircraft():
    from types import SimpleNamespace

    from aurelia.hud.sightings import Sightings
    of = lambda owner: Sightings._airline_by_register(SimpleNamespace(rows={"Owner": owner} if owner else {}))
    assert of("China Cargo Airlines") == "China Cargo Airlines"
    assert of("") == "" and of("Wells Fargo Trust Company") == ""          # a bank that holds it is no airline


def test_what_the_browser_says_over_a_full_screen_is_no_sign():
    from aurelia.hud.research import _OWN_LINE
    for text in ("To exit full screen, press and", "To exit full screen, press and hold Esc", "Press [Esc] to exit full screen", "youtube.com is now full screen", "Pour quitter le mode plein écran", "IN THIS VIDEO"):
        assert _OWN_LINE.match(text), text
    for text in ("EXIT", "To exit Station", "Press Club", "ESCAPE ROOM", "Full Screen Cinema", "Um die Ecke", "Zum Bahnhof"):
        assert not _OWN_LINE.match(text), text
