"""Small apps on the HUD: by word and by tool, following the slider, and out of the way once the person moves on."""

import time

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from aurelia.hud.app_view import AppView
from aurelia.hud.features.apps import AWAY_S
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

TRIP = "aurelia-apps-trip-cost"
PAINT = {"title": "Paint", "inputs": [{"id": "area", "label": "Wall", "kind": "slider", "min": 0, "max": 100, "value": 40}, {"id": "coats", "label": "Coats", "kind": "slider", "min": 1, "max": 3, "value": 2}],
         "outputs": [{"kind": "figure", "label": "Paint", "formula": "area / 10 * coats", "unit": "l"}, {"kind": "chart", "label": "By area", "x": {"name": "a", "from": 0, "to": 100}, "series": [{"label": "Litres", "formula": "a / 10 * coats"}]}]}


@pytest.fixture
def hud(helper):  # noqa: F811 - the assistant of the other tests, with what plugs in switched on as when the program starts
    helper.guide.keep = lambda *_: None
    helper.features.start()
    return helper


def is_open(helper, story):
    there = helper.manager.stories.get(story)
    return there is not None and there.state == "open"


def view(helper, story):
    return helper.manager.stories[story].frames["app"].content


def test_a_trip_calculator_by_word(app, hud):
    hud.hear("make me a trip calculator from Lisbon to Porto", typed=True)
    assert until(app, lambda: is_open(hud, TRIP) and hud.said)
    shown = view(hud, TRIP)
    assert isinstance(shown, AppView) and "Trip cost" in hud.said[-1] and "€" in hud.said[-1]
    assert hud.manager.stories[TRIP].scene.windows[0].slot == "secondary_right" and hud.manager.stories[TRIP].scene.ttl_seconds is None
    before = hud.said[-1]
    hud.hear("set people to three", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1] != before) and hud.features.all["apps"].up[TRIP].live.at["people"] == 3
    assert not hud.brain.heard              # no model was asked for any of it


def test_the_figures_follow_the_slider(app, hud):
    good, told = hud.features.all["apps"].make(PAINT)
    assert good and "8 l" in told
    story = "aurelia-apps-paint"
    assert until(app, lambda: is_open(hud, story))
    live, shown = hud.features.all["apps"].up[story].live, view(hud, story)
    window = hud.manager.stories[story].frames["app"]
    window.show()
    shown.grab()
    area = shown._track("area").translated(shown.view.topLeft())

    def mouse(kind, x, buttons):
        where = QPointF(x, area.center().y())
        QApplication.sendEvent(shown, QMouseEvent(kind, where, shown.mapToGlobal(where), Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier))
    mouse(QEvent.Type.MouseButtonPress, area.left() + 1, Qt.MouseButton.LeftButton)
    assert live.at["area"] < 10
    for step in range(10):
        mouse(QEvent.Type.MouseMove, area.left() + area.width() * step / 9, Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseButtonRelease, area.right(), Qt.MouseButton.NoButton)
    assert live.at["area"] == 100 and until(app, lambda: "20" in str(shown.figures.data.items))


def test_what_a_model_describes_wrongly_is_told_and_not_shown(app, hud):
    apps = hud.features.all["apps"]
    for wrong, says in (({}, "title"), ({**PAINT, "outputs": [{"kind": "figure", "formula": "__import__('os')"}]}, "No app was made"), ({"ready": "game"}, "no ready app"), ({"title": "Paint", "set": {"area": 3}}, "no app"),
                        ({**PAINT, "outputs": [{"kind": "figure", "label": "x", "formula": "1/(area-area)"}]}, "nothing in it")):
        good, told = apps.make(wrong)
        assert not good and says in told, told
    assert not apps.up
    assert apps.make(PAINT)[0] and until(app, lambda: is_open(hud, "aurelia-apps-paint"))
    assert apps.make({"title": "paint", "set": {"coats": 1}}) == (True, apps._told(apps.up["aurelia-apps-paint"].live, "has changed")) and "4 l" in apps._told(apps.up["aurelia-apps-paint"].live, "")
    assert not apps.make({"title": "Paint", "set": {"coats": 3, "colour": "red"}})[0] and apps.up["aurelia-apps-paint"].live.at["coats"] == 1       # all or none


def test_it_folds_away_with_its_task_and_comes_back_as_it_was(app, hud):
    apps, story = hud.features.all["apps"], "aurelia-apps-paint"
    hud.manager._pointer_on = lambda *_: None                # wherever the pointer of this computer is
    apps._at = "budget.xlsx"
    apps.make({**PAINT, "set": {"area": 70}})
    assert until(app, lambda: is_open(hud, story))
    now = time.monotonic()
    apps.up[story].home, apps.up[story].touched = "budget.xlsx", now - 1000
    apps.tick(now)
    apps._at = "holiday.docx"
    apps.tick(now)
    apps.tick(now + AWAY_S - 5)
    app.processEvents()
    assert is_open(hud, story)                       # a look at something else is no farewell
    apps._at = "budget.xlsx"
    apps.tick(now + AWAY_S - 2)
    apps._at = "holiday.docx"
    apps.tick(now + AWAY_S)
    assert is_open(hud, story)                       # back in between: it counts from anew
    apps.tick(now + 2 * AWAY_S + 1)
    assert until(app, lambda: not is_open(hud, story))
    hud.hear("bring it back", typed=True)
    assert until(app, lambda: is_open(hud, story)) and isinstance(view(hud, story), AppView) and apps.up[story].live.at["area"] == 70


def test_a_pinned_one_stays(app, hud):
    apps, story = hud.features.all["apps"], "aurelia-apps-paint"
    apps.make(PAINT)
    assert until(app, lambda: is_open(hud, story))
    hud.hear("pin that", typed=True)
    assert apps.up[story].pinned and not hud.brain.heard
    now = time.monotonic()
    apps.up[story].home, apps.up[story].touched, apps._at = "a", now - 1000, "b"
    apps.tick(now)
    apps.tick(now + AWAY_S * 3)
    app.processEvents()
    assert is_open(hud, story)


def test_no_more_than_a_few_and_none_when_switched_off(app, hud):
    apps = hud.features.all["apps"]
    for n in range(6):
        assert apps.make({**PAINT, "title": f"Paint {n}"})[0]
    app.processEvents()
    assert len(apps.up) == 4 and len(hud.manager.makers) == 4
    hud.hear("turn off small apps", typed=True)
    assert until(app, lambda: not any(is_open(hud, story) for story in list(hud.manager.stories))) and not apps.up and not hud.manager.makers


@pytest.mark.parametrize("words", ["set the volume to 30", "make me a sandwich", "turn on dark mode"])
def test_other_words_are_not_taken(app, hud, words):
    hud.features.all["apps"].make(PAINT)
    app.processEvents()
    claimed = hud.features.understand(words)
    assert claimed is None or not claimed.name.startswith("apps")
