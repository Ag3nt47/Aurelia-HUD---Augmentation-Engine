"""The field report in the HUD: asked for by word or by the button under the map, kept up to date, and saved to a file."""

import time

import numpy as np
import pytest

from aurelia.hud.ambient import PLACE_STORY, Where
from aurelia.hud.features import Features
from aurelia.hud.features.fieldwork import FieldReport
from aurelia.mind import commands
from aurelia.mind.premises import Premises
from aurelia.spatial.scene_manager import side_of
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

VIEW = np.full((40, 200, 3), 120, np.uint8)


@pytest.fixture
def work(app, helper):  # noqa: F811
    helper.guide.keep = lambda name, value: None
    helper.features.close()
    helper.features = Features(helper, classes=[FieldReport])
    commands.also = helper.features.understand
    helper.features.start()
    helper.research.scholar.online = False
    helper.research.ambient.title = "A walk in Lisbon - Video"
    return helper.features["report"]


def signs(helper):  # noqa: F811
    album, now = helper.research.sightings.album, time.monotonic()
    one = album.sign(["Café Rio"], [], VIEW, now - 60, 0.97, 20.0)
    one.found, one.done = Premises("Café Rio", "café", address="Rua Augusta 10", lat=38.71, lon=-9.137, country="PT"), True
    out = album.sign(["Não fumar"], [], VIEW, now - 30, 0.97, 20.0)
    out.english, out.language, out.done = "No smoking", "Portuguese", True
    helper.research.ambient.where = Where("Lisbon", 38.7167, -9.1333, "PT", "the page's title says so")


def up(app, helper, work):  # noqa: F811
    assert until(app, lambda: work.story_id() in helper.manager.stories and helper.manager.stories[work.story_id()].state == "open")
    return {window.id: window for window in helper.manager.stories[work.story_id()].scene.windows}


def test_nothing_gathered_is_said(helper, work):  # noqa: F811
    helper.hear("field report", typed=True)
    assert "nothing yet" in helper.said[-1]


@pytest.mark.parametrize("words", ["Field report", "what have you gathered?", "give me the intelligence report", "what ties this together?"])
def test_it_is_asked_for_in_many_ways(app, helper, work, words):  # noqa: F811
    signs(helper)
    helper.hear(words, typed=True)
    windows = up(app, helper, work)
    assert {"known", "when", "do"} <= set(windows)
    assert work.board.isVisible() and any("Portuguese" in tie.what for tie in work.board.ties)
    assert "Portuguese" in helper.said[-1]
    assert side_of(work.story_id(), "entity_card") == "right"


def test_the_button_under_the_map_opens_it_without_a_word(app, helper, work):  # noqa: F811
    signs(helper)
    before = list(helper.said)
    helper.research.outbound({"type": "USER_ACTION", "storyline_id": PLACE_STORY, "window_id": "go", "action_id": "report"})
    up(app, helper, work)
    assert helper.said == before


def test_what_is_found_later_comes_into_it(app, helper, work):  # noqa: F811
    signs(helper)
    helper.hear("field report", typed=True)
    up(app, helper, work)
    late = helper.research.sightings.album.sign(["Saída"], [], VIEW, time.monotonic(), 0.97, 20.0)
    late.english, late.done = "Exit", True
    work.tick(time.monotonic() + 10)
    assert until(app, lambda: "3 read" in str(up(app, helper, work)["known"]))


def test_it_is_saved_to_a_file(app, helper, work, tmp_path, monkeypatch):  # noqa: F811
    from aurelia.hud.features import fieldwork
    monkeypatch.setattr(fieldwork, "data_dir", lambda: tmp_path)
    signs(helper)
    helper.hear("field report", typed=True)
    helper.hear("save the report", typed=True)
    file, = (tmp_path / "reports").iterdir()
    assert "Café Rio" in file.read_text(encoding="utf-8") and str(file) in helper.said[-1]


def test_saving_a_report_of_the_persons_own_is_not_hers_to_answer(helper, work):  # noqa: F811
    assert helper.features.understand("save the report") is None


def test_closing_it_takes_the_board_along(app, helper, work):  # noqa: F811
    signs(helper)
    helper.hear("field report", typed=True)
    up(app, helper, work)
    helper.hear("close the report", typed=True)
    assert not work.board.isVisible() and not work.board.wanted()


def test_every_tie_has_its_line_on_the_board(app, helper, work):  # noqa: F811
    from PySide6.QtCore import QRectF
    signs(helper)
    helper.hear("field report", typed=True)
    up(app, helper, work)
    area = QRectF(0, 0, 400, 250)
    spots = work.board.spots(area)
    assert all(source in spots for tie in work.board.ties for source in tie.from_)
    assert all(area.contains(spot) for spot in spots.values())
    assert not work.board.grab().toImage().isNull()
    # In a short column it says less, and never lies over what stands under it.
    least = [work.board.wanted(), *work.board.shorter()]
    assert len(least) == len(work.board.ties) + 1 and least == sorted(least, reverse=True)
    # And the box about what the pointer is on stays off it.
    assert helper.visor.card.told()
    assert work.board.geometry() in helper._columns()          # nor do the instruments at the edges lie on it


def test_both_buttons_under_the_map_can_be_pressed(app, helper, work):  # noqa: F811
    from aurelia.spatial.storyteller import Story
    story = Story(PLACE_STORY, "Lisbon")
    story.actions("go", "GO THERE", {"globe": "Globe", "report": "Field report"})
    helper._on_scene(story.build())
    helper.manager.open_all(PLACE_STORY)
    deck = helper.manager.stories[PLACE_STORY].frames["go"].content
    deck.chosen = "report"
    helper.manager.again(PLACE_STORY, "go")
    assert deck.chosen is None


def test_it_goes_with_the_video(app, helper, work, monkeypatch):  # noqa: F811
    signs(helper)
    monkeypatch.setattr(type(helper.research.follower), "on", property(lambda self: playing[0]), raising=False)
    playing = [True]
    helper.hear("field report", typed=True)
    up(app, helper, work)
    playing[0] = False
    now = time.monotonic()
    work.tick(now + 10)
    assert work._up
    work.tick(now + 15)
    assert not work._up and not work.board.isVisible()
    helper.hear("field report", typed=True)            # asked for afterwards: it stays
    work.tick(now + 60)
    work.tick(now + 90)
    assert work._up


def test_another_video_gets_no_old_report(app, helper, work, monkeypatch):  # noqa: F811
    signs(helper)
    monkeypatch.setattr(type(helper.research.follower), "on", property(lambda self: True), raising=False)
    helper.research.ambient.title = "Lyon, France - Video"
    helper.hear("field report", typed=True)
    up(app, helper, work)
    helper.research.ambient.title = "Hanoi, Vietnam - Video"
    work.tick(time.monotonic() + 10)
    assert not work._up
