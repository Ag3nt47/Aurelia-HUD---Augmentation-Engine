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


def test_only_a_doubtful_sign_is_given_to_the_large_reader():
    from aurelia.mind.nets import Nets
    asked = []

    class Two(Nets):
        def __init__(self):
            self.abilities = type("Has", (), {"has": staticmethod(lambda key: key == "reader_fine")})()

        def _line(self, reader, strip, turned, soon):
            asked.append(reader)
            return {"reader": self.quick, "reader_fine": ("Velhinho", 0.8)}[reader]
    nets = Two()
    nets.quick = ("Delhinho", 0.85)
    assert nets.line(None, fine=True) == ("Velhinho", 0.8) and nets.line(None) == ("Delhinho", 0.85)
    nets.quick, asked[:] = ("Bank Sepah", 0.99), []
    assert nets.line(None, fine=True) == ("Bank Sepah", 0.99) and asked == ["reader"]
