"""Signs and vehicles of a playing video, looked into from their snapshots in the background."""

import time

import numpy as np

from aurelia.hud.ambient import SIGN_STORY, Where
from aurelia.hud.sightings import TAIL, TITLE
from aurelia.mind.nets import Written
from aurelia.mind.sightings import CALLSIGN, SIGN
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
    mine.read(written, {}, picture, time.monotonic() - 5)       # five seconds ago; nothing of it is in the picture now
    assert until(app, lambda: any(one.done for one in mine.album.known(SIGN)), 5)
    one = mine.album.known(SIGN)[0]
    assert one.found is not None and one.english.startswith("Café") and one.language == "Slovenian"
    research.ambient.tick()
    assert until(app, lambda: SIGN_STORY in open_stories(helper))
    windows = {w.id: w.payload for w in helper.manager.stories[SIGN_STORY].scene.windows}
    fields = {f["label"]: f["value"] for f in windows["sign"]["fields"]}
    assert fields["It says"] == "KAVARNA ZVEZDA" and fields["In English"].startswith("Café") and windows["seen"]["image"].startswith("data:image/jpeg")
    assert mine.panel.title == TITLE and mine.panel.rows[0].image is not None and "Café" in mine.panel.rows[0].line
    research.ambient._late_at -= 60                             # read by now: it comes down, and does not come again
    research.ambient.tick()
    app.processEvents()
    assert SIGN_STORY not in open_stories(helper) and one.shown
    mine.end()


def test_a_number_on_an_aircraft_is_one_and_the_same_on_a_wall_is_none(playing):
    from aurelia.mind.tracks import Track
    assert TAIL.search("SP-RSE") and TAIL.search("N628TS") and not TAIL.search("NOTE") and not TAIL.search("EXIT-12")
    mine, tracker = playing.sightings, playing.follower.tracker
    picture, written = street(("D-ABYT", 0.8))
    mine.read(written, {}, picture, 1.0)
    assert not mine.album.known(CALLSIGN)
    plane = Track(3, (100, 20, 400, 200), time.monotonic(), score=0.9, hits=5, since=0.0)
    plane.names["airplane"] = 3
    tracker.tracks, playing.follower._scale = [plane], 1.0
    try:
        mine.read(written, {}, picture, 2.0)
    finally:
        tracker.tracks = []
    assert [one.text for one in mine.album.known(CALLSIGN)] == ["D-ABYT"]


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
