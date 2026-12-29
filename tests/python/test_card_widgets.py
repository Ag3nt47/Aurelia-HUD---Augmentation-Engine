"""The cards on the HUD, drawn without a display: that each one draws, knows where its
elements are, follows a focus, takes a newer version where it stands, and reports an answer."""

import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QPlainTextEdit, QTextEdit

from aurelia.spatial import themes, widgets
from aurelia.spatial.__main__ import DEMOS
from aurelia.spatial.journal import Journal
from aurelia.spatial.layout import card_size
from aurelia.spatial.rails import Piece, arrange
from aurelia.spatial.link_overlay import _edge_point
from aurelia.spatial.narrator import SilentVoice
from aurelia.spatial.scene_manager import SceneManager
from aurelia.spatial.schema import accept, window_keys
from aurelia.spatial.widgets import paint
from aurelia.spatial.widgets.card import CardContent
from conftest import FIXTURES

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))
SCREEN = QRect(0, 0, 1600, 900)
CARD_SCENES = ("scene-spawn-cards.json", "scene-spawn-cards-answer.json", "scene-spawn-cards-plan.json")
CARDS = ("chart", "table", "stats", "steps", "kanban", "tree", "matrix", "poll", "form", "diff", "approval", "schedule")
RELEASE, ANSWER, PLAN = "story_release_24", "story_cache_change", "story_search_plan"


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def hud(app, tmp_path):
    """A HUD with no motion, so every reveal is finished the moment it starts."""
    sent = []
    manager = SceneManager("aurelia", journal=Journal(tmp_path / "storylines.jsonl"), voice=SilentVoice(), motion=False,
                           screen=SCREEN, pointer=lambda: QPoint(800, 430))
    manager.outbound.connect(sent.append)
    manager.sent = sent
    yield manager
    manager.shutdown()
    app.processEvents()


def settle(ms=80):
    QTest.qWait(ms)


def opened(hud, name, storyline_id):
    """A card scene, open, with its briefing stopped so every window is there."""
    assert hud.handle({**load(name), "provider": "consilium"})
    hud.director.stop()
    settle()
    return hud.stories[storyline_id]


def specs(*names):
    return [spec for name in names for spec in accept(load(name)).message.windows]


def built(spec, theme="aurelia", size=None):
    frame = widgets.build(spec, themes.resolve(theme), "consilium")
    frame.place(QRect(40, 40, *(size or card_size(spec.component, spec.data()))))
    return frame


def click(content, point):
    QTest.mouseClick(content, Qt.MouseButton.LeftButton, pos=QPointF(point).toPoint())


def scrolled(content, rect):
    """The middle of a rectangle of a card's scrolling part, where it is on the widget now."""
    return QPointF(rect.center().x() + content.view.left(), rect.center().y() + content.view.top() - content.scroll)


def answers(hud):
    return [message for message in hud.sent if message["type"] == "USER_ACTION"]


# -- drawing --------------------------------------------------------------------------------------
def test_every_card_has_a_widget(app):
    assert set(CARDS) <= set(widgets.VIEWS)
    assert all(issubclass(widgets.VIEWS[name], CardContent) for name in CARDS)
    assert {spec.component for spec in specs(*CARD_SCENES)} == set(CARDS)


@pytest.mark.parametrize("name", CARD_SCENES + ("scene-spawn-from-consilium.json", "scene-spawn-from-consilium-more.json"))
def test_every_card_builds_and_knows_where_its_keys_are(app, name):
    for spec in specs(name):
        frame = built(spec) if spec.component in CARDS else built(spec, size=(380, 300))
        assert frame.content.keys() == window_keys(spec), spec.component
        for key in window_keys(spec):
            rect = frame.key_rect_global(key)
            assert rect is not None and frame.geometry().intersects(rect), (spec.component, key)
            assert rect.width() > 0 and rect.height() > 0
        assert frame.key_rect_global("*") == frame.geometry()
        assert frame.key_rect_global("nope") is None
        frame.deleteLater()


def inked(frame):
    """How much of a window's content is something other than its emptiest colour, and how many colours it uses."""
    image = frame.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    area = frame.content.geometry()
    counts = {}
    for y in range(area.top(), area.bottom(), 2):
        for x in range(area.left(), area.right(), 2):
            pixel = image.pixel(x, y)
            counts[pixel] = counts.get(pixel, 0) + 1
    total = sum(counts.values())
    return 1 - max(counts.values()) / total, len(counts)


@pytest.mark.parametrize("theme", list(themes.THEMES))
def test_every_card_draws_in_every_theme_and_is_not_blank(app, theme):
    seen = set()
    for spec in specs(*CARD_SCENES):
        frame = built(spec, theme)
        share, colours = inked(frame)
        # A drawn card has text and marks all over it; an empty panel is two or three flat colours.
        assert share > 0.03 and colours > 8, (spec.component, theme, share, colours)
        seen.add(spec.component)
        frame.deleteLater()
    assert seen == set(CARDS)


def test_themes_draw_a_card_differently_and_a_chart_names_its_series_by_token(app):
    spec = specs("scene-spawn-cards.json")[1]
    drawn = set()
    for name in themes.THEMES:
        frame = built(spec, name)
        image = frame.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
        drawn.add(bytes(image.constBits())[:40000])
        frame.deleteLater()
    assert len(drawn) == len(themes.THEMES)
    for name in themes.THEMES:
        tokens = themes.resolve(name)
        assert len(tokens["series"]) == 8 and len(set(tokens["series"])) == 8
        # A series is never drawn in a colour that means a warning.
        assert not set(tokens["series"]) & set(tokens["severity"].values())
    # A token file can give a theme its own series colours, as it can any other token.
    assert themes.resolve({"name": "mine", "series": ["#111111", "#222222"]})["series"] == ["#111111", "#222222"]


def test_a_cards_words_are_painted_plainly_and_only_a_form_has_editors(app):
    for spec in specs(*CARD_SCENES):
        frame = built(spec)
        # No rich-text widget anywhere: a card's words are data, never markup.
        assert not frame.findChildren(QLabel) and not frame.findChildren(QTextEdit)
        editors = frame.findChildren(QLineEdit) + frame.findChildren(QPlainTextEdit) + frame.findChildren(QComboBox)
        assert bool(editors) == (spec.component == "form")
        # Only the form may take the keyboard, and then only once it is clicked.
        takes = not bool(frame.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
        assert takes == (spec.component == "form")
        assert frame.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        frame.deleteLater()


def test_long_text_wraps_or_is_cut_and_never_runs_past_its_box(app):
    measure = paint.metrics(themes.resolve("aurelia"))
    text = "A sentence with averylongwordthathasnospacesinitatallandgoesonandonandonandon and    spaces   kept\n    indented line"
    for width in (40.0, 120.0, 300.0):
        lines = paint.wrap(measure, text, width)
        assert all(measure.horizontalAdvance(line) <= width + 0.5 for line in lines)
        assert "".join(lines).replace(" ", "") == text.replace(" ", "").replace("\n", "")  # nothing is lost
    assert paint.wrap(measure, "a\n    b", 300.0) == ["a", "    b"]  # indentation means something in a change
    # A line is measured, never estimated: one that is a pixel too wide goes onto two lines.
    sentence = "Requests are served from the origin for about ten seconds."
    for width in range(60, 460, 7):
        assert all(measure.horizontalAdvance(line) <= width for line in paint.wrap(measure, sentence, float(width))), width
    assert len(paint.wrap(measure, sentence, measure.horizontalAdvance(sentence) - 0.5)) == 2
    assert paint.wrap(measure, sentence, measure.horizontalAdvance(sentence)) == [sentence]
    cut = paint.wrap(measure, "one two three four five six seven eight nine ten", 60.0, 2)
    assert len(cut) == 2 and cut[-1].endswith("…") and measure.horizontalAdvance(cut[-1]) <= 60.5
    # Every card takes the longest text the contract allows and still lays out inside its window.
    long = "W" * 60
    big = {
        "table": {"columns": [long] * 12, "rows": [["x" * 200] * 12] * 300, "caption": "c" * 240},
        "stats": {"items": [{"label": long, "value": "v" * 200, "unit": "u" * 12, "percent": 100, "state": "bad", "note": "n" * 120}] * 1},
        "steps": {"steps": [{"id": f"s{i}", "title": "t" * 160, "state": "failed", "command": "c" * 2000, "output": "o" * 4000, "seconds": 1e9} for i in range(60)]},
        "kanban": {"columns": [{"id": f"c{i}", "title": long, "cards": [{"id": f"k{i}-{j}", "title": "t" * 160, "owner": "o" * 60, "note": "n" * 200, "tag": "g" * 30}
                                                                      for j in range(15)]} for i in range(8)]},
        "matrix": {"columns": [long] * 16, "rows": [{"label": f"{i} " + "r" * 100, "cells": [{"state": "fail", "text": "x" * 80}] * 16} for i in range(100)]},
        "poll": {"question": "q" * 300, "multiple": True, "options": [{"id": f"o{i}", "label": "l" * 160, "note": "n" * 200} for i in range(12)]},
        "diff": {"subject": "s" * 160, "changes": [{"id": f"c{i}", "heading": "h" * 120, "before": "b" * 8000, "after": "a\n" * 4000, "note": "n" * 240} for i in range(40)]},
        "approval": {"action": "a" * 300, "risk": "high", "command": "c" * 4000, "details": ["d" * 240] * 8, "blast_radius": "b" * 400, "rollback": "r" * 400},
        "schedule": {"items": [{"id": f"i{i}", "label": "l" * 120, "start": "2020-01-01", "end": "2031-12-31", "owner": "o" * 60, "milestone": True} for i in range(60)]},
        "tree": {"nodes": [{"id": f"n{i}", "label": "l" * 160, "parent": f"n{i - 1}" if i else None, "owner": "o" * 60, "note": "n" * 240} for i in range(200)]},
        "form": {"intro": "i" * 300, "submit_label": "s" * 40, "fields": [{"id": f"f{i}", "label": "l" * 120, "kind": "textarea", "value": "v" * 2000} for i in range(16)]},
        "chart": {"kind": "line", "categories": [f"{i:03d}" + "c" * 37 for i in range(500)], "x_label": "x" * 60, "y_label": "y" * 60, "unit": "u" * 12,
                  "series": [{"name": f"{i}" + "s" * 39, "values": [i * 1e17] * 500} for i in range(8)]},
    }
    assert set(big) == set(CARDS)
    for component, payload in big.items():
        spec = accept({"type": "SCENE_SPAWN", "storyline_id": "s", "windows": [
            {"id": "card", "component": component, "title": "T" * 120, "payload": payload}]}).message.windows[0]
        frame = built(spec)
        assert frame.height() <= 520 and frame.width() <= 900
        inside = QRect(0, 0, frame.content.width(), frame.content.height()).adjusted(-3, -3, 3, 3)
        for key in window_keys(spec):
            rect = frame.content.anchor_rect(key)
            assert rect is not None and inside.contains(rect.toAlignedRect()), (component, key)
        assert not frame.grab().toImage().isNull()
        frame.deleteLater()


# -- what cannot fit scrolls ------------------------------------------------------------------------
def test_a_long_card_scrolls_and_brings_what_is_pointed_at_into_view(app):
    rows = [[f"row {index}", index] for index in range(300)]
    spec = accept({"type": "SCENE_SPAWN", "storyline_id": "s", "windows": [
        {"id": "card", "component": "table", "title": "Rows", "payload": {"columns": ["Name", "N"], "rows": rows}}]}).message.windows[0]
    frame = built(spec)
    table = frame.content
    moved = []
    frame.moved.connect(moved.append)
    assert table.reach() > 0 and table.scroll == 0
    # Out of sight, a row's place for a leader line is the edge it lies beyond.
    assert table.anchor_rect("row 299").top() >= table.view.bottom() - 3
    frame.set_marks({"row 299": "target"})
    assert table.scroll == table.reach() and moved == ["card"]
    assert table.view.contains(table.anchor_rect("row 299").center())
    assert table.anchor_rect("row 0").top() == table.view.top()
    # The pointer only finds what is on show.
    assert table._hit(table.anchor_rect("row 299").center()) == "row 299"
    assert table._hit(QPointF(table.view.center().x(), table.view.top() - 10)) is None
    table.scroll_to(0)
    assert table.scroll == 0 and table._hit(table.anchor_rect("row 0").center()) == "row 0"
    # The wheel scrolls it, a notch at a time, and stops at either end.
    spot = QPointF(table.view.center())
    turn = lambda notches: QApplication.sendEvent(table, QWheelEvent(
        spot, QPointF(table.mapToGlobal(spot.toPoint())), QPoint(0, 0), QPoint(0, 120 * notches), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    turn(-1)
    one = table.scroll
    assert 0 < one < table.reach() and table.anchor_rect("row 0").bottom() <= table.view.top() + 3
    turn(-2)
    assert table.scroll == pytest.approx(one * 3)
    turn(5)
    assert table.scroll == 0
    turn(-10000)
    assert table.scroll == table.reach()
    frame.deleteLater()


def test_a_card_that_fits_does_not_scroll(app):
    frame = built(specs("scene-spawn-cards.json")[2])
    stats = frame.content
    assert stats.reach() == 0
    event = QWheelEvent(QPointF(40, 40), QPointF(80, 80), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(stats, event)
    assert stats.scroll == 0
    frame.deleteLater()


def test_a_leader_leaves_a_row_by_its_nearer_end():
    row, tile = QRectF(100, 100, 500, 24), QRectF(100, 100, 170, 90)
    above_right, below_left = QPointF(700, -200), QPointF(0, 600)
    # Out of the top of a row the line would cross the rows above it; out of its end it crosses none.
    assert _edge_point(row, above_right, row=True) == QPointF(600, 112)
    assert _edge_point(row, below_left, row=True) == QPointF(100, 112)
    # Anything that is not a row is left by the middle of its nearest side, as before.
    assert _edge_point(tile, above_right, row=True) == QPointF(185, 100)
    assert _edge_point(row, above_right) == QPointF(350, 100)


def test_a_table_sorts_by_a_column_and_keeps_its_keys(app):
    spec = specs("scene-spawn-cards.json")[0]
    frame = built(spec)
    table = frame.content
    order = lambda: [key for key, _rect, _cells in table.rows]
    failed = QPointF(table.head.left() + (table.columns[2] + table.columns[3]) / 2, table.head.center().y())
    assert order() == ["api", "checkout", "search", "mobile", "billing"]
    click(table, failed)
    assert order() == ["api", "mobile", "billing", "search", "checkout"]      # smallest first, ties in their own order
    click(table, failed)
    assert order()[:2] == ["checkout", "search"]                              # largest first
    assert table.keys() == window_keys(spec)                                  # the keys are the contract's, in its order
    assert table.anchor_rect("checkout").top() < table.anchor_rect("api").top()
    click(table, failed)
    assert order() == ["api", "checkout", "search", "mobile", "billing"]      # and back to how it came
    frame.deleteLater()


# -- links, focus and narration ---------------------------------------------------------------------
def test_hovering_a_row_lights_the_chart_point_linked_to_it(hud):
    story = opened(hud, "scene-spawn-cards.json", RELEASE)
    table = story.frames["card_suites"].content
    QTest.mouseMove(table, table.anchor_rect("checkout").center().toPoint())
    settle()
    assert hud.current_focus() == ("hover", RELEASE, "card_suites", "checkout")
    assert table.marks == {"checkout": "source"}
    assert story.frames["card_failures"].content.marks == {"checkout": "target"}
    assert story.frames["card_numbers"].content.marks == {"Failed": "target"}
    assert story.frames["card_pipeline"].content.marks == {"integration": "target"}
    # A leader line runs to each, ending on the chart's point and not just somewhere on its window.
    assert sorted(leader.relation for leader in hud.overlay.leaders) == ["CAUSAL_SUSPECT", "CAUSAL_SUSPECT", "SAME_KEY"]
    chart = story.frames["card_failures"]
    assert chart.key_rect_global("checkout").width() <= 16 and chart.geometry().contains(chart.key_rect_global("checkout"))
    assert hud.sent[-1] == {"type": "SYNC_FOCUS", "storyline_id": RELEASE, "source_window": "card_suites",
                            "focus_key": "checkout", "active": True, "lock": False}
    # The other way round: from the chart back to the row.
    hud._local_hover(RELEASE, "card_suites", "checkout", False)
    hud._local_hover(RELEASE, "card_failures", "billing", True)
    assert table.marks == {"billing": "target"} and [leader.relation for leader in hud.overlay.leaders] == ["SAME_KEY"]


def test_a_click_locks_the_focus_on_a_cards_element(hud):
    story = opened(hud, "scene-spawn-cards-plan.json", PLAN)
    tree = story.frames["card_tasks"].content
    click(tree, tree.regions["tokenizer"].center())
    settle()
    assert hud.current_focus() == ("lock", PLAN, "card_tasks", "tokenizer") and hud.sent[-1]["lock"] is True
    assert story.frames["card_board"].content.marks == {"tokenizer": "target"}
    assert story.frames["card_dates"].content.marks == {"tokenizer": "target"}
    assert story.frames["card_checks"].content.marks == {"New tokenizer": "target"}
    assert len(hud.overlay.leaders) == 3


def test_a_providers_focus_reaches_into_a_card(hud):
    story = opened(hud, "scene-spawn-cards.json", RELEASE)
    assert hud.handle({"type": "SYNC_FOCUS", "storyline_id": RELEASE, "source_window": "card_failures", "focus_key": "search"})
    assert hud.current_focus() == ("remote", RELEASE, "card_failures", "search")
    assert story.frames["card_suites"].content.marks == {"search": "target"}
    # A key the card does not have is ignored rather than guessed at.
    hud.handle({"type": "SYNC_FOCUS", "storyline_id": RELEASE, "source_window": "card_failures", "focus_key": "payments"})
    assert hud.current_focus() == ("remote", RELEASE, "card_failures", "search")
    settle()
    assert hud.sent == []  # shown, never echoed back


def test_a_briefing_beat_points_at_an_element_inside_a_card(hud):
    assert hud.handle({**load("scene-spawn-cards.json"), "provider": "consilium"})
    settle()
    story = hud.stories[RELEASE]
    # The first beat is about one number, so that card is the only one open and that number is lit.
    assert story.revealed == {"card_numbers"} and hud.current_focus() == ("narration", RELEASE, "card_numbers", "Failed")
    assert story.frames["card_numbers"].content.marks == {"Failed": "source"}
    assert "Seven tests failed" in hud.caption.sentence
    hud.director.next(); settle()
    assert hud.current_focus() == ("narration", RELEASE, "card_suites", "checkout")
    assert story.frames["card_suites"].content.marks == {"checkout": "source"}
    assert story.frames["card_numbers"].content.marks == {"Failed": "target"}   # the link back to the number just told
    hud.director.next(); settle()
    assert hud.current_focus()[2:] == ("card_failures", "checkout") and story.revealed >= {"card_failures"}
    hud.director.next(); hud.director.next(); settle()
    assert not hud.director.active and story.revealed == set(story.frames) and hud.current_focus() is None
    assert hud.sent == []  # a briefing is Aurelia talking, not the person pointing


# -- a newer version ----------------------------------------------------------------------------------
def test_a_newer_version_of_a_card_is_drawn_in_the_same_window(hud):
    story = opened(hud, "scene-spawn-cards.json", RELEASE)
    before = dict(story.frames)
    places = {name: frame.geometry() for name, frame in before.items()}
    hud._local_lock(RELEASE, "card_pipeline", "integration")
    assert hud.handle({**load("scene-spawn-cards-update.json"), "provider": "consilium"})
    settle()
    # The very same windows, where they were, still open: nothing closed and opened again.
    assert all(story.frames[name] is frame and frame.isVisible() for name, frame in before.items())
    assert all((frame.x(), frame.width()) == (places[name].x(), places[name].width()) for name, frame in before.items())      # one that holds more now is taller
    pipeline, numbers = story.frames["card_pipeline"], story.frames["card_numbers"]
    assert [step.state for step in pipeline.content.data.steps] == ["done", "done", "done", "doing", "todo"]
    assert numbers.content.data.items[1].value == 0 and (pipeline.spec.version, numbers.spec.version) == (2, 2)
    assert pipeline.spec.severity == "info" and pipeline.content.severity == "info"
    # The focus that was locked is still shown, on the element as it is now.
    assert hud.current_focus() == ("lock", RELEASE, "card_pipeline", "integration")
    assert pipeline.content.marks == {"integration": "lock"} and story.frames["card_suites"].content.marks == {"checkout": "target"}
    # The cards that were not sent again are untouched.
    assert story.frames["card_suites"].spec.version == 1 and len(story.frames) == 4


def test_a_newer_version_starts_its_answer_again_and_is_what_an_answer_names(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    poll = story.frames["card_store"].content
    click(poll, poll.regions["memory"].center())
    assert poll.picked == ["memory"]
    update = load("scene-spawn-cards-answer.json")
    update["windows"] = [update["windows"][2]]
    update["windows"][0]["version"] = 2
    update["windows"][0]["payload"]["options"].append({"id": "none", "label": "No cache at all"})
    del update["links"], update["briefing"]
    assert hud.handle(update)
    settle()
    assert story.frames["card_store"].content is poll and poll.picked == [] and poll.done is None
    assert poll.keys() == ["disk", "memory", "both", "none"]
    poll.scroll_to(1e9)             # where letters are wide it is below the others
    click(poll, poll.regions["none"].center())
    click(poll, poll.send.center())
    assert answers(hud) == [{"type": "USER_ACTION", "storyline_id": ANSWER, "source_window": "card_store", "action_id": "vote",
                             "version": 2, "payload": {"options": ["none"]}}]


def test_the_older_components_are_still_rebuilt(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    before = hud.stories["story_9042"].frames["win_metric"]
    assert not before.content.in_place
    update = load("scene-spawn.json")
    update["windows"] = [update["windows"][0]]
    update["windows"][0]["payload"]["current"]["values"] = [13, 15, 48, 90]
    del update["briefing"], update["links"]
    hud.handle(update); settle()
    assert hud.stories["story_9042"].frames["win_metric"] is not before


# -- answers ------------------------------------------------------------------------------------------
def test_a_vote_is_reported_once_with_what_was_picked(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    poll = story.frames["card_store"].content
    click(poll, poll.send.center())
    assert answers(hud) == []                       # nothing picked, nothing to send
    click(poll, poll.regions["memory"].center())
    click(poll, poll.regions["disk"].center())      # one answer only: the second pick replaces the first
    assert poll.picked == ["disk"]
    click(poll, poll.send.center())
    click(poll, poll.send.center())
    click(poll, poll.regions["both"].center())
    assert answers(hud) == [load("user-action-vote.json")] and poll.done == "sent" and poll.picked == ["disk"]


def test_a_vote_for_several_lists_them_in_the_cards_order(app):
    spec = accept({"type": "SCENE_SPAWN", "storyline_id": "s", "windows": [{"id": "card", "component": "poll", "title": "Stores", "payload": {
        "question": "Which stores?", "multiple": True, "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}]}}]}).message.windows[0]
    frame = built(spec)
    said = []
    frame.answer.connect(lambda window, name, payload: said.append((window, name, payload)))
    poll = frame.content
    for option in ("c", "a", "b", "b"):             # picked out of order, one of them taken back
        click(poll, poll.regions[option].center())
    click(poll, poll.send.center())
    assert said == [("card", "vote", {"options": ["a", "c"]})]
    frame.deleteLater()


def test_a_form_reports_what_was_entered_and_only_when_asked(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    form = story.frames["card_window"].content
    assert form.values() == {"day": "Tomorrow", "hour": 22, "notify": True, "reason": ""}
    hour, reason = form.editors["hour"], form.editors["reason"]
    hour.clear()
    click(form, form.send.center())
    assert answers(hud) == [] and form.missing()     # a required field is empty: nothing is sent
    QTest.keyClicks(hour, "2x2")                     # only a number can be typed into a number
    assert hour.text() == "22"
    reason.setPlainText("Quiet hour.\nNobody is deploying.")
    assert reason.toPlainText().count("\n") == 1
    click(form, form.send.center())
    click(form, form.send.center())
    assert answers(hud) == [load("user-action-form.json")]
    assert form.done == "sent" and not hour.isEnabled()
    # Typing reported nothing by itself: the one message is the submit.
    assert [message["type"] for message in hud.sent].count("USER_ACTION") == 1


def test_a_form_ticks_selects_and_refuses_to_send_too_much(app):
    spec = accept({"type": "SCENE_SPAWN", "storyline_id": "s", "windows": [{"id": "card", "component": "form", "title": "Order", "payload": {"fields": [
        {"id": "size", "label": "Size", "kind": "select", "options": ["S", "M", "L"]},
        {"id": "gift", "label": "Gift wrap", "kind": "checkbox", "required": True},
        {"id": "count", "label": "How many", "kind": "number"},
        {"id": "a", "label": "Notes", "kind": "textarea"}, {"id": "b", "label": "More notes", "kind": "textarea"},
        {"id": "c", "label": "And more", "kind": "textarea"}]}}]}).message.windows[0]
    frame = built(spec)
    said = []
    frame.answer.connect(lambda window, name, payload: said.append(payload))
    form = frame.content
    assert form.values() == {"size": "S", "gift": False, "count": "", "a": "", "b": "", "c": ""}
    assert not form.submit()                          # a required tick is not ticked
    click(form, scrolled(form, form.spots["gift"]))
    form.editors["size"].setCurrentIndex(2)
    form.editors["count"].setText("2.5")
    form.editors["a"].setPlainText("x" * 5000)        # cut to what a text field may hold
    assert len(form.editors["a"].toPlainText()) == 2000
    form.editors["b"].setPlainText("y" * 2000)
    form.editors["c"].setPlainText("z" * 100)
    assert not form.submit() and "too long" in form.problem and said == []
    form.editors["b"].setPlainText("short")
    assert form.submit() and not form.submit()
    assert said == [{"values": {"size": "L", "gift": True, "count": 2.5, "a": "x" * 2000, "b": "short", "c": "z" * 100}}]
    accept({"type": "USER_ACTION", "storyline_id": "s", "source_window": "card", "action_id": "submit", "payload": said[0]})
    frame.deleteLater()


def test_a_review_is_sent_when_every_change_is_decided(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    diff = story.frames["card_edits"].content
    toggle = lambda change, choice: click(diff, scrolled(diff, diff.toggles[(change, choice)]))
    toggle("ttl", "accept")
    toggle("store", "accept")
    toggle("store", "reject")                         # changed their mind
    click(diff, diff.buttons["send"].center())
    assert answers(hud) == [] and not diff.decided()  # one change is still open
    toggle("warm", "accept")
    toggle("warm", "accept")                          # and took that one back
    assert not diff.decided()
    toggle("warm", "accept")
    click(diff, diff.buttons["send"].center())
    click(diff, diff.buttons["send"].center())
    toggle("ttl", "reject")                           # too late to change
    assert answers(hud) == [load("user-action-review.json")] and diff.done == "sent"
    assert diff.choices == {"ttl": "accept", "store": "reject", "warm": "accept"}


def test_accept_all_and_reject_all_decide_every_change(app):
    spec = specs("scene-spawn-cards-answer.json")[0]
    frame = built(spec)
    said = []
    frame.answer.connect(lambda window, name, payload: said.append((name, payload)))
    diff = frame.content
    click(diff, diff.buttons["accept_all"].center())
    click(diff, diff.buttons["reject_all"].center())
    click(diff, diff.buttons["send"].center())
    assert said == [("apply_changes", {"accepted": [], "rejected": ["ttl", "store", "warm"]})]
    frame.deleteLater()


def test_an_approval_reports_one_answer_and_does_nothing_else(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    approval = story.frames["card_ask"].content
    # The card says, in the action deck's words, what answering it does.
    assert "reported to the app that asked and does nothing else" in " ".join(approval.promise)
    assert "approves and runs nothing here" in " ".join(approval.promise)
    click(approval, approval.regions["approve_once"].center())
    click(approval, approval.regions["reject"].center())
    assert answers(hud) == [load("user-action-approval.json")] and approval.chosen == "approve_once"
    # That is all that happened: one report. No window closed, nothing resolved, nothing else was sent.
    assert story.state == "open" and len(story.frames) == 4
    assert [message["type"] for message in hud.sent] == ["USER_ACTION"]
    for message in hud.sent:
        accept(message)


def test_a_card_reopened_from_the_dock_is_for_reading_only(hud):
    opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    assert hud.handle({"type": "SCENE_RESOLVE", "storyline_id": ANSWER, "summary_badge": "Restarted at 22:00"})
    hud.open_pill(ANSWER); settle()
    again = hud.stories[ANSWER]
    assert again.local_only and len(again.frames) == 4
    poll, form = again.frames["card_store"].content, again.frames["card_window"].content
    diff, approval = again.frames["card_edits"].content, again.frames["card_ask"].content
    click(poll, poll.regions["disk"].center())
    click(poll, poll.send.center())
    click(form, form.send.center())
    click(diff, diff.buttons["accept_all"].center())
    click(diff, diff.buttons["send"].center())
    click(approval, approval.regions["approve_once"].center())
    assert hud.sent == []
    assert poll.picked == [] and form.done == "closed" and diff.choices == {} and approval.chosen == ""
    assert not form.editors["hour"].isEnabled()


# -- places, themes and the demo ----------------------------------------------------------------------
@pytest.mark.parametrize("screen", [(0, 0, 1536, 864), (0, 0, 1600, 900), (0, 0, 1920, 1080), (0, 0, 2560, 1440)])
def test_card_scenes_fit_a_screen_without_covering_each_other(screen):
    overlap = lambda a, b: a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
    for name in CARD_SCENES:
        wanted = [Piece(spec.id, card_size(spec.component, spec.data())[1]) for spec in specs(name)]
        rects = [spot.rect for spot in arrange(screen, wanted).values()]
        assert len(rects) == len(wanted)
        for index, rect in enumerate(rects):
            assert rect[0] >= 0 and rect[1] >= 0 and rect[0] + rect[2] <= screen[2] and rect[1] + rect[3] <= screen[3], (name, rect)
            assert not any(overlap(rect, other) for other in rects[index + 1:]), (name, screen)


def test_the_theme_can_change_while_cards_are_open(hud):
    story = opened(hud, "scene-spawn-cards-answer.json", ANSWER)
    form = story.frames["card_window"].content
    before = form.pane.styleSheet()
    hud.set_theme("glassos")
    assert form.tokens["name"] == "glassos" and form.pane.styleSheet() != before
    assert all(frame.content.keys() == window_keys(frame.spec) for frame in story.frames.values())
    assert not any(frame.grab().toImage().isNull() for frame in story.frames.values())


def test_every_demo_is_a_scene_the_contract_accepts():
    assert set(DEMOS) == {"story", "cards", "answers", "plan"}
    for first, later in DEMOS.values():
        scene = accept(load(first)).message
        if later:
            assert len(accept(load(later), onto=scene).message.windows) == len(scene.windows)
