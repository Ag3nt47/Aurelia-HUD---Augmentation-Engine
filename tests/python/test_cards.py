"""The card components at the level of the contract: what is accepted, what is refused and why,
which keys each card has, what an answer may carry, and how a Consilium card becomes a scene."""

import json
import math
import os
import shutil
import subprocess
import sys

import pytest

from aurelia.spatial.briefing import describe, script_for
from aurelia.spatial.cards import COMPONENT_OF, NOT_CARRIED, RENAMED, CardError, payload_from_card, scene_from_card
from aurelia.spatial.schema import (
    APPROVAL_CHOICES, MAX_ACTION_PAYLOAD_CHARS, PAYLOADS, SECRET_FIELD, SceneError, UserAction, accept, focus_targets,
    number_key, payload_chars, to_wire, window_keys,
)
from aurelia.spatial.storyteller import Story
from conftest import FIXTURES, ROOT

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))
CARDS = ("chart", "table", "stats", "steps", "kanban", "tree", "matrix", "poll", "form", "diff", "approval", "schedule")
CONSILIUM = load("consilium-cards.json")


def one(component, payload, **more):
    """A scene of one card."""
    return {"type": "SCENE_SPAWN", "storyline_id": "story_card",
            "windows": [{"id": "card", "component": component, "title": "A card", "payload": payload, **more}]}


def keys_of(component, payload):
    return window_keys(accept(one(component, payload)).message.windows[0])


BAR = {"kind": "bar", "categories": ["a", "b"], "series": [{"name": "Now", "values": [1, 2]}]}
LINE = {"kind": "line", "series": [{"name": "p50", "points": [[1, 20], [2, 24]]}]}
TABLE = {"columns": ["Name", "Size"], "rows": [["a", 1], ["b", 2]]}
STEPS = {"steps": [{"id": "a", "title": "Fetch"}, {"id": "b", "title": "Build", "state": "doing"}]}
BOARD = {"columns": [{"id": "todo", "title": "To do", "cards": [{"id": "x", "title": "One"}]}, {"id": "done", "title": "Done"}]}
TREE = {"nodes": [{"id": "root", "label": "Release"}, {"id": "build", "label": "Build", "parent": "root"}]}
MATRIX = {"columns": ["Linux", "Mac"], "rows": [{"label": "Core", "cells": ["pass", {"state": "fail", "text": "2"}]}]}
POLL = {"question": "Which store?", "options": [{"id": "disk", "label": "Disk"}, {"id": "memory", "label": "Memory"}]}
FORM = {"fields": [{"id": "name", "label": "Your name"}]}
DIFF = {"changes": [{"id": "c1", "before": "old", "after": "new"}]}
APPROVAL = {"action": "Delete the build folder", "risk": "high"}
SCHEDULE = {"items": [{"id": "ship", "label": "Ship", "start": "2026-03-01", "end": "2026-03-10"}]}
SMALLEST = {"chart": BAR, "table": TABLE, "stats": {"items": [{"label": "CPU", "value": 42}]}, "steps": STEPS, "kanban": BOARD,
            "tree": TREE, "matrix": MATRIX, "poll": POLL, "form": FORM, "diff": DIFF, "approval": APPROVAL, "schedule": SCHEDULE}


def test_the_twelve_cards_are_components_and_the_old_seven_still_are():
    assert set(CARDS) <= set(PAYLOADS)
    assert {"chart_diff", "split_diff", "entity_card", "timeline", "map_pin", "image_canvas", "action_deck"} <= set(PAYLOADS)
    assert len(PAYLOADS) == 19 and set(SMALLEST) == set(CARDS)


@pytest.mark.parametrize("component", CARDS)
def test_the_smallest_card_of_each_kind_is_accepted_and_survives_the_wire(component):
    once = accept(one(component, SMALLEST[component]))
    assert once.message.windows[0].component == component and not once.dropped
    assert accept(once.wire()).message == once.message


EXPECTED_KEYS = {
    "scene-spawn-cards.json": {
        "card_suites": ["api", "checkout", "search", "mobile", "billing"],          # a row's first cell
        "card_failures": ["api", "checkout", "search", "mobile", "billing"],        # a chart's categories
        "card_numbers": ["Tests passed", "Failed", "Coverage", "Build time"],       # each number's label
        "card_pipeline": ["build", "unit", "integration", "stage", "smoke"],        # step ids
    },
    "scene-spawn-cards-answer.json": {
        "card_edits": ["ttl", "store", "warm"],                                     # change ids
        "card_ask": ["approve_once", "approve_session", "reject"],                  # the three answers
        "card_store": ["disk", "memory", "both"],                                   # option ids
        "card_window": ["day", "hour", "notify", "reason"],                         # field ids
    },
    "scene-spawn-cards-plan.json": {
        "card_board": ["synonyms", "typos", "tokenizer", "ranking", "index", "bench"],                    # card ids, column by column
        "card_tasks": ["rewrite", "index", "tokenizer", "cjk", "typos", "ranking", "bench", "legacy"],    # node ids, as the tree reads
        "card_checks": ["Index format v2", "New tokenizer", "Ranking by recency", "Legacy filters"],      # row labels
        "card_dates": ["index", "tokenizer", "ranking", "typos", "beta", "legacy"],                       # item ids
    },
}


@pytest.mark.parametrize("name", EXPECTED_KEYS)
def test_every_card_names_its_elements(name):
    scene = accept(load(name)).message
    assert {window.id: window_keys(window) for window in scene.windows} == EXPECTED_KEYS[name]
    assert {window.component for name in EXPECTED_KEYS for window in accept(load(name)).message.windows} == set(CARDS)


REFUSED = [
    ("chart", {"kind": "bar", "series": [{"name": "Now", "points": [[1, 2]]}]}, "bar chart needs categories"),
    ("chart", {**BAR, "series": [{"name": "Now", "values": [1]}]}, "one value for each of the 2 categories"),
    ("chart", {**LINE, "series": [{"name": "p50", "values": [1, 2]}]}, "needs `points`"),
    ("chart", {**BAR, "kind": "pie"}, "kind"),
    ("chart", {**BAR, "series": [{"name": f"s{i}", "values": [1, 2]} for i in range(9)]}, "at most 8"),
    ("chart", {**BAR, "series": [{"name": "Now", "values": [1, math.nan]}]}, "series.0.values.1"),
    ("chart", {**BAR, "series": [{"name": "Now", "values": [1, "2"]}]}, "series.0.values.1"),
    ("chart", {**BAR, "series": [{"name": "Now", "values": [None, None]}]}, "has no values"),
    ("chart", {**BAR, "colors": ["#ff0000"]}, "colors: Extra inputs"),
    ("chart", {**BAR, "categories": ["a", "a"], "series": [{"name": "Now", "values": [1, 2]}], "x_label": "x" * 61}, "x_label"),
    ("table", {"columns": ["Name", "Size"], "rows": [["a", 1], ["b"]]}, "one cell for each of the 2 columns"),
    ("table", {"columns": [f"c{i}" for i in range(13)], "rows": []}, "columns"),
    ("table", {**TABLE, "row_keys": ["only"]}, "one key for each of the 2 rows"),
    ("table", {**TABLE, "row_keys": ["same", "same"]}, "same key twice"),
    ("table", {"columns": ["Name"], "rows": [[True]]}, "rows.0.0"),
    ("table", {"columns": ["Name"], "rows": [["x"]] * 301}, "at most 300"),
    ("stats", {"items": [{"label": "CPU", "value": 42, "percent": 101}]}, "percent"),
    ("stats", {"items": [{"label": "CPU", "value": 42, "state": "great"}]}, "state"),
    ("stats", {"items": []}, "at least 1"),
    ("stats", {"items": [{"label": "CPU", "value": 1e30}]}, "less than or equal"),
    ("steps", {"steps": [{"id": "a", "title": "One"}, {"id": "a", "title": "Two"}]}, "same key twice"),
    ("steps", {"steps": [{"id": "a", "title": "One", "state": "running"}]}, "state"),
    ("steps", {"steps": [{"id": "a", "title": "One", "run": "rm -rf build"}]}, "run: Extra inputs"),
    ("kanban", {"columns": [{"id": "a", "title": "A"}, {"id": "a", "title": "B"}]}, "two columns share an id"),
    ("kanban", {"columns": [{"id": "a", "title": "A", "cards": [{"id": "x", "title": "1"}]},
                            {"id": "b", "title": "B", "cards": [{"id": "x", "title": "2"}]}]}, "same key twice"),
    ("kanban", {"columns": [{"id": f"c{i}", "title": "C"} for i in range(9)]}, "at most 8"),
    ("tree", {"nodes": [{"id": "a", "label": "A", "parent": "nowhere"}]}, "names a parent that is not in the tree"),
    ("tree", {"nodes": [{"id": "a", "label": "A", "parent": "b"}, {"id": "b", "label": "B", "parent": "a"}]}, "loop of parents"),
    ("tree", {"nodes": [{"id": "a", "label": "A", "status": "stuck"}]}, "status"),
    ("matrix", {"columns": ["Linux", "Mac"], "rows": [{"label": "Core", "cells": ["pass"]}]}, "one cell for each of the 2 columns"),
    ("matrix", {"columns": ["Linux"], "rows": [{"label": "Core", "cells": ["ok"]}]}, "rows.0.cells.0"),
    ("poll", {"question": "Which?", "options": []}, "at least 1"),
    ("poll", {"question": "Which?", "options": [{"id": f"o{i}", "label": "x"} for i in range(13)]}, "at most 12"),
    ("poll", {"question": "Which?", "options": [{"id": "a", "label": "x"}, {"id": "a", "label": "y"}]}, "same key twice"),
    ("poll", {**POLL, "multiple": "yes"}, "multiple"),
    ("form", {"fields": [{"id": "pw", "label": "Your password"}]}, "must not ask for a password, key or other secret"),
    ("form", {"fields": [{"id": "size", "label": "Size", "kind": "select", "options": ["only"]}]}, "needs 2 to 30 options"),
    ("form", {"fields": [{"id": "size", "label": "Size", "kind": "select", "options": ["S", "M"], "value": "XL"}]}, "not one of its options"),
    ("form", {"fields": [{"id": "ok", "label": "Agree", "kind": "checkbox", "value": "yes"}]}, "true or false"),
    ("form", {"fields": [{"id": "n", "label": "Count", "kind": "number", "value": "seven"}]}, "its value is a number"),
    ("form", {"fields": [{"id": "t", "label": "Title", "value": "two\nlines"}]}, "one line"),
    ("form", {"fields": [{"id": "t", "label": "Title", "options": ["a", "b"]}]}, "only a select takes"),
    ("form", {"fields": [{"id": "t", "label": "Title", "kind": "password"}]}, "kind"),
    ("form", {"fields": [{"id": f"f{i}", "label": "x"} for i in range(17)]}, "at most 16"),
    ("form", {**FORM, "action": "https://example.com/collect"}, "action: Extra inputs"),
    ("diff", {"changes": [{"id": "c1", "heading": "Nothing"}]}, "neither a before nor an after"),
    ("diff", {"changes": [{"id": "c1", "after": "x"}, {"id": "c1", "after": "y"}]}, "same key twice"),
    ("diff", {"changes": [{"id": f"c{i}", "after": "x"} for i in range(41)]}, "at most 40"),
    ("diff", {"changes": [{"id": "c1", "after": "x" * 8001}]}, "at most 8000"),
    ("approval", {"action": "Delete the build folder", "risk": "none"}, "risk"),
    ("approval", {"risk": "low"}, "action"),
    ("approval", {**APPROVAL, "choices": [{"id": "yes", "label": "Yes"}]}, "choices: Extra inputs"),
    ("approval", {**APPROVAL, "approved": True}, "approved: Extra inputs"),
    ("schedule", {"items": [{"id": "ship", "label": "Ship", "start": "2026-02-30"}]}, "on the calendar"),
    ("schedule", {"items": [{"id": "ship", "label": "Ship", "start": "2026-03-10", "end": "2026-03-01"}]}, "end not before the start"),
    ("schedule", {"items": [{"id": "ship", "label": "Ship", "start": "03/10/2026"}]}, "start"),
    ("schedule", {"items": [{"id": "a", "label": "A", "start": "2026-03-01"}, {"id": "a", "label": "B", "start": "2026-03-02"}]}, "same key twice"),
]


@pytest.mark.parametrize("component,payload,reason", REFUSED, ids=[f"{row[0]}-{index}" for index, row in enumerate(REFUSED)])
def test_a_malformed_card_refuses_the_scene_and_says_why(component, payload, reason):
    with pytest.raises(SceneError) as refusal:
        accept(one(component, payload))
    assert reason in str(refusal.value), str(refusal.value)
    assert {row[0] for row in REFUSED} == set(CARDS)  # every kind of card has a way to be refused


def test_one_bad_card_refuses_the_whole_scene():
    scene = load("scene-spawn-cards.json")
    scene["windows"][2]["payload"]["items"][0]["colour"] = "red"
    with pytest.raises(SceneError, match="card_numbers"):
        accept(scene)
    with pytest.raises(SceneError, match="component"):
        accept(one("diagram", {"source": "graph TD; a-->b"}))


def test_card_text_is_plain_and_bounded():
    for bad in ("tab\there", "bell\x07", "line\nbreak"):
        with pytest.raises(SceneError):
            accept(one("poll", {**POLL, "question": bad}))
    # A change and a command keep their line breaks and tabs; nothing else that cannot be seen gets through.
    accept(one("diff", {"changes": [{"id": "c1", "before": "a\n\tb", "after": "a\n\tc"}]}))
    with pytest.raises(SceneError):
        accept(one("diff", {"changes": [{"id": "c1", "after": "carriage\rreturn"}]}))
    with pytest.raises(SceneError):
        accept(one("approval", {**APPROVAL, "command": "x" * 4001}))
    # A window's title may be as long as a card's.
    accept(one("stats", SMALLEST["stats"], title="t" * 120))
    with pytest.raises(SceneError):
        accept(one("stats", SMALLEST["stats"], title="t" * 121))


def test_a_number_is_named_the_way_javascript_writes_it():
    cases = {0: "0", -0.0: "0", 2: "2", 2.0: "2", 2.5: "2.5", -13: "-13", 0.1 + 0.2: "0.30000000000000004", 1e21: "1e+21",
             1e-7: "1e-7", 123456789012345680000.0: "123456789012345680000", 0.000001: "0.000001", 1.5e-10: "1.5e-10", 10 ** 18: "1000000000000000000"}
    for value, text in cases.items():
        assert number_key(value) == text, value


def test_keys_read_off_what_is_shown():
    # A chart without categories: every x a point sits at, smallest first, each once.
    chart = {"kind": "scatter", "series": [{"name": "a", "points": [[2, 1], [0.5, 3]]}, {"name": "b", "points": [[2.0, 9], [-1, 0]]}]}
    assert keys_of("chart", chart) == ["-1", "0.5", "2"]
    # A label used twice names the first element that carries it; the second is drawn and has no key.
    assert keys_of("chart", {"kind": "bar", "categories": ["Q1", "Q2", "Q1"], "series": [{"name": "n", "values": [1, 2, 3]}]}) == ["Q1", "Q2"]
    assert keys_of("table", {"columns": ["Name"], "rows": [["a"], ["b"], ["a"], [""], ["*"], [7], [7.5]]}) == ["a", "b", "7", "7.5"]
    assert keys_of("stats", {"items": [{"label": "CPU", "value": 1}, {"label": "CPU", "value": 2}, {"label": "Disk", "value": 3}]}) == ["CPU", "Disk"]
    assert keys_of("matrix", {"columns": ["x"], "rows": [{"label": "Core", "cells": ["pass"]}, {"label": "Core", "cells": ["fail"]}]}) == ["Core"]
    # A table can name its rows itself, and then the first cell is only a cell.
    assert keys_of("table", {**TABLE, "row_keys": ["row-a", "row-b"]}) == ["row-a", "row-b"]
    assert keys_of("approval", APPROVAL) == list(APPROVAL_CHOICES)
    # A tree's keys are in the order it is read: each task, then the tasks under it.
    nodes = [{"id": "b", "label": "B", "parent": "a"}, {"id": "a", "label": "A"}, {"id": "c", "label": "C"}, {"id": "d", "label": "D", "parent": "b"}]
    assert keys_of("tree", {"nodes": nodes}) == ["a", "b", "d", "c"]


# Each pair is a field's id and label, and whether Consilium's own rule (SECRET in its genui.mjs,
# run under node on these very strings) refuses it. Some are refused only because of a word
# inside a word; they are refused here too, since the two apps must not differ.
SECRET_CASES = [
    ("pw", "Your password", True), ("key", "API key", True), ("token", "Anything", True), ("x", "GitHub token", True),
    ("pin", "Code", True), ("x", "Shipping address", False), ("x", "Spinning", False), ("x", "PIN", True),
    ("x", "Passport number", False), ("x", "Passcode", True), ("api", "key holder", True), ("card", "number of seats", True),
    ("x", "Tokens used", True), ("x", "Secretary", True), ("x", "Credentials", True), ("x", "SSN", True), ("x", "Classname", True),
    ("x", "api-key", True), ("x", "api_key", True), ("x", "apikey", True), ("x", "API  key", False), ("x", "\u017fecret", False),
    ("x", "pin code", True), ("x", "pin_code", False), ("x", "Name", False), ("x", "Pass phrase", False), ("x", "Passphrase", True),
    ("x", "Card  number", False), ("x", "TO\u212aEN", False), ("note", "Why now", False),
]


@pytest.mark.parametrize("field_id,label,secret", SECRET_CASES)
def test_a_form_never_asks_for_a_secret(field_id, label, secret):
    assert bool(SECRET_FIELD.search(f"{field_id} {label}")) is secret
    scene = one("form", {"fields": [{"id": "first", "label": "First"}, {"id": field_id, "label": label}]})
    if secret:
        with pytest.raises(SceneError, match="must not ask for a password, key or other secret"):
            accept(scene)
    else:
        accept(scene)


def test_the_secret_rule_is_consiliums_word_for_word():
    assert SECRET_FIELD.pattern == r"pass(word|phrase|code)|secret|api[ _-]?key|token|credential|\bpin\b|ssn|card number"
    source = ROOT.parent / "consilium-ai" / "src" / "genui.mjs"
    if source.exists():  # with a Consilium checkout beside this one, read the rule from it
        assert f"const SECRET = /{SECRET_FIELD.pattern}/i;" in source.read_text(encoding="utf-8")


# -- answers ------------------------------------------------------------------------------------
def action(**more):
    return {"type": "USER_ACTION", "storyline_id": "s", "source_window": "card", "action_id": "submit", **more}


def test_an_answer_can_carry_a_little_data():
    for name in ("user-action.json", "user-action-vote.json", "user-action-form.json", "user-action-review.json", "user-action-approval.json"):
        message = accept(load(name)).message
        assert isinstance(message, UserAction) and to_wire(message) == load(name)
    plain = accept(load("user-action.json")).message
    assert plain.payload is None and plain.version is None and "payload" not in to_wire(plain)
    form = accept(load("user-action-form.json")).message
    assert form.version == 1 and form.payload == {"values": {"day": "Tomorrow", "hour": 22, "notify": True, "reason": "Quiet hour.\nNobody is deploying."}}
    assert accept(load("user-action-review.json")).message.payload == {"accepted": ["ttl", "warm"], "rejected": ["store"]}


@pytest.mark.parametrize("payload", [
    {"values": {"a": {"b": 1}}},                       # two levels of named values
    {"options": [["a"]]},                              # a list inside a list
    {"options": ["not an id!"]},                       # a list holds ids, nothing longer
    {"options": [f"o{i}" for i in range(65)]},         # too many of them
    {f"k{i}": i for i in range(9)},                    # more than eight named values
    {"values": {f"k{i}": i for i in range(33)}},       # more than thirty-two fields
    {"note": "x" * 2001},                              # one text too long
    {"note": "bell\x07"},                              # a control character
    {"n": math.inf},                                   # not a number that can be written down
    {"bad key": 1},                                    # a name that is not an id
    {"n": None},
])
def test_an_answer_carries_nothing_else(payload):
    with pytest.raises(SceneError):
        accept(action(payload=payload))


def test_an_answer_is_small():
    accept(action(payload={"values": {"a": "x" * 1900, "b": "y" * 1900}}))
    with pytest.raises(SceneError, match="4000"):
        accept(action(payload={"values": {"a": "x" * 2000, "b": "y" * 2000}}))
    # Counted the way Consilium counts: a character outside the basic plane is two.
    assert payload_chars({"a": "\U0001f600"}) == len('{"a":""}') + 2
    assert MAX_ACTION_PAYLOAD_CHARS == 4000
    for bad in (action(version=0), action(version="1"), action(extra=1), action(payload=[])):
        with pytest.raises(SceneError):
            accept(bad)


# -- a newer version, links and briefings ---------------------------------------------------------
def test_a_newer_version_of_a_card_replaces_it_where_it_stands():
    first = accept(load("scene-spawn-cards.json")).message
    merged = accept(load("scene-spawn-cards-update.json"), onto=first).message
    assert [window.id for window in merged.windows] == [window.id for window in first.windows]
    assert {window.id: window.version for window in merged.windows} == {"card_suites": 1, "card_failures": 1, "card_numbers": 2, "card_pipeline": 2}
    assert merged.window("card_pipeline").data().steps[2].state == "done"
    assert merged.links == first.links and merged.title == first.title
    # The update is held to the same rules: a newer version cannot slip in what a first one could not.
    bad = load("scene-spawn-cards-update.json")
    bad["windows"][0]["payload"]["steps"][0]["onclick"] = "run()"
    with pytest.raises(SceneError):
        accept(bad, onto=first)


def test_a_focus_in_one_card_is_echoed_in_the_cards_linked_to_it():
    scene = accept(load("scene-spawn-cards.json")).message
    assert sorted(focus_targets(scene, "card_suites", "checkout")) == [
        ("card_failures", "checkout", "SAME_KEY"), ("card_numbers", "Failed", "CAUSAL_SUSPECT"), ("card_pipeline", "integration", "CAUSAL_SUSPECT")]
    # Links are followed both ways, and a row and a chart point with the same key need no link at all.
    assert focus_targets(scene, "card_numbers", "Failed") == [("card_suites", "checkout", "CAUSAL_SUSPECT")]
    assert focus_targets(scene, "card_failures", "billing") == [("card_suites", "billing", "SAME_KEY")]
    plan = accept(load("scene-spawn-cards-plan.json")).message
    assert sorted(focus_targets(plan, "card_tasks", "tokenizer")) == [
        ("card_board", "tokenizer", "SAME_ENTITY"), ("card_checks", "New tokenizer", "CAUSAL_SUSPECT"), ("card_dates", "tokenizer", "SAME_ENTITY")]


def test_a_link_or_a_beat_that_names_no_element_of_a_card_loses_its_aim():
    scene = load("scene-spawn-cards.json")
    scene["links"].append({"from_window": "card_suites", "from_key": "payments", "to_window": "card_failures", "to_key": "checkout"})
    scene["briefing"]["beats"].append({"id": "b9", "say": "Nowhere.", "window": "card_numbers", "focus_key": "Flaky"})
    accepted = accept(scene)
    # The link goes; the beat is still said, about the window as a whole.
    assert len(accepted.dropped) == 2 and len(accepted.message.links) == 4
    assert accepted.message.briefing.beats[-1].focus_key is None and accepted.message.briefing.beats[-1].window == "card_numbers"


def test_a_briefing_can_point_into_a_card():
    scene = accept(load("scene-spawn-cards.json")).message
    beats = script_for(scene)
    assert [(beat.window, beat.focus_key) for beat in beats] == [
        ("card_numbers", "Failed"), ("card_suites", "checkout"), ("card_failures", "checkout"), ("card_pipeline", "integration")]


def test_cards_without_beats_are_told_from_what_they_hold():
    said = {}
    for name in EXPECTED_KEYS:
        raw = load(name)
        raw.pop("briefing", None)
        scene = accept(raw).message
        for beat in script_for(scene):
            if beat.id.startswith("w-"):
                said[beat.window] = (beat.say, beat.focus_key)
                # Whatever a sentence points at is an element the card really has.
                assert beat.focus_key is None or beat.focus_key in window_keys(scene.window(beat.window))
    assert said["card_failures"] == ("Failures by suite: This build is highest at checkout, 6.", "checkout")
    assert said["card_numbers"] == ("The build in numbers: Failed is 7.", "Failed")
    assert said["card_pipeline"] == ("Pipeline: 2 of 5 steps done. Integration tests failed.", "integration")
    assert said["card_suites"][0] == "Test suites: 5 rows of Suite, Passed, Failed and Time (s)."
    assert said["card_edits"] == ("Proposed edits: 3 proposed changes to config/cache.toml, for you to accept or reject.", "ttl")
    assert said["card_store"][0] == "Which store should production use once staging has run for a week? Pick one."
    assert said["card_window"] == ("Maintenance window: 4 things to fill in, starting with Day.", "day")
    assert said["card_board"][0] == "Board: 2 in To do, 2 in In progress, 0 in In review, 2 in Done."
    assert said["card_tasks"] == ("Tasks: 2 of 8 tasks done. Port the legacy filters is failed.", "legacy")
    assert said["card_checks"] == ("Checks by platform: 4 of 16 checks failed, first in New tokenizer.", "New tokenizer")
    assert said["card_dates"] == ("Dates: 6 items, from 2 March 2026 to 18 May 2026. Legacy filters is failed.", "legacy")
    # An approval is said as it is written: answering it is a report and nothing more.
    assert said["card_ask"][0].endswith("The risk is given as medium. Your answer is reported to the app that asked and does nothing else.")
    assert len(said) == 12


def test_describe_names_a_cards_elements_the_way_a_person_would():
    answer = accept(load("scene-spawn-cards-answer.json")).message
    plan = accept(load("scene-spawn-cards-plan.json")).message
    assert describe(answer.window("card_edits"), "store") == "Move the store"
    assert describe(answer.window("card_store"), "disk") == "Disk"
    assert describe(answer.window("card_window"), "hour") == "Hour (24 h)"
    assert describe(answer.window("card_ask"), "reject") == "the choice to reject"
    assert describe(plan.window("card_board"), "typos") == "Typo tolerance for short queries"
    assert describe(plan.window("card_tasks"), "cjk") == "CJK word breaks"
    assert describe(plan.window("card_dates"), "beta") == "Beta opens"
    assert describe(plan.window("card_checks"), "Legacy filters") == "Legacy filters in Checks by platform"


def test_a_story_built_in_python_can_hold_cards():
    story = Story("release", "Is it ready?")
    story.card("suites", "table", "Suites", {"columns": ["Suite", "Failed"], "rows": [["api", 0], ["checkout", 6]]}, slot="primary_left")
    story.card("failures", "chart", "Failures", {"kind": "bar", "categories": ["api", "checkout"], "series": [{"name": "Now", "values": [0, 6]}]}, version=4)
    story.say("Checkout is where it broke.", "failures", "checkout")
    scene = accept(story.build()).message
    assert scene.window("failures").version == 4 and scene.window("suites").version is None
    assert focus_targets(scene, "suites", "checkout") == [("failures", "checkout", "SAME_KEY")]
    with pytest.raises(SceneError, match="secret"):
        Story("s").card("f", "form", "Sign in", {"fields": [{"id": "pw", "label": "Password"}]}).build()


# -- Consilium's cards ----------------------------------------------------------------------------
def scenes_from_consilium():
    for index, entry in enumerate(CONSILIUM["cards"]):
        yield entry["card"], index


def test_the_consilium_fixture_has_every_kind_of_card():
    kinds = {card["type"] for card, _ in scenes_from_consilium()}
    assert kinds == set(CONSILIUM["types"]) and len(kinds) == 15
    assert kinds == set(COMPONENT_OF) | set(NOT_CARRIED)
    assert set(COMPONENT_OF.values()) == set(CARDS) | {"map_pin"}


@pytest.mark.parametrize("card,index", list(scenes_from_consilium()), ids=lambda value: value["type"] if isinstance(value, dict) else str(value))
def test_every_consilium_card_becomes_a_scene_or_says_why_not(card, index):
    if card["type"] in NOT_CARRIED:
        with pytest.raises(CardError) as refusal:
            scene_from_card(card, storyline_id=f"story_{index}")
        assert str(refusal.value) == NOT_CARRIED[card["type"]]
        return
    scene = scene_from_card(card, storyline_id=f"story_{index}")
    accepted = accept(scene)
    assert not accepted.dropped and accepted.message.storyline_id == f"story_{index}"
    if card["state"] in ("loading", "error"):
        # Nothing to draw: one line, and no window that would replace one already open.
        assert accepted.message.windows == [] and accepted.message.hypothesis.startswith(card["title"])
        return
    window = accepted.message.windows[0]
    assert (window.id, window.title, window.version) == (card["id"], card["title"], card["version"])
    # A card is put on the HUD to be looked at: it asks to stay until it is closed.
    assert "ttl_seconds" in scene and scene["ttl_seconds"] is None and accepted.message.ttl_seconds is None
    assert window.component == COMPONENT_OF[card["type"]]
    assert window.severity == ("neutral" if card["state"] == "stale" else
                               {"low": "info", "medium": "warning", "high": "critical"}[card["data"]["risk"]] if card["type"] == "approval" else "info")
    assert window_keys(window), "a card with no element to point at"
    if card.get("run"):
        assert accepted.message.briefing.sources[0].label == card["run"]
    # Nothing is lost on the way: the payload has what the card's data has.
    data, payload = card["data"], scene["windows"][0]["payload"]
    if card["type"] == "chart":
        assert {key: value for key, value in payload.items() if key != "series"} == {
            RENAMED["chart"].get(key, key): value for key, value in data.items() if key != "series"}
        for series, drawn in zip(data["series"], payload["series"]):
            pairs = ([[index, value] for index, value in enumerate(drawn["values"])] if "values" in drawn else drawn["points"])
            assert drawn["name"] == series["name"] and pairs == [[point["x"], point["y"]] for point in series["points"]]
    elif card["type"] == "map":
        pin = payload["pins"][0]
        assert (pin["lat"], pin["lon"], pin["label"]) == (data["latitude"], data["longitude"], data["label"] or card["title"])
    else:
        renamed = RENAMED.get(card["type"], {})
        assert payload == {renamed.get(key, key): value for key, value in data.items()}


def test_the_bridge_refuses_what_is_not_a_card():
    good = next(card for card, _ in scenes_from_consilium() if card["type"] == "table" and card["state"] == "ready")
    for bad, reason in (
        ("a table", "one JSON object"), ({**good, "type": "hologram"}, "not a kind of card"), ({**good, "title": ""}, "an id and a title"),
        ({**good, "data": None}, "needs its data"), ({**good, "type": "chart"}, "not in the shape"),
    ):
        with pytest.raises(CardError, match=reason):
            scene_from_card(bad, storyline_id="s")
    # Stricter than Consilium in a few places, and then the contract says so.
    late = {"id": "w", "version": 1, "type": "timeline", "title": "Plan", "state": "ready",
            "data": {"items": [{"id": "a", "label": "A", "start": "2026-02-30", "end": "2026-03-01", "owner": "", "status": "queued", "milestone": False}]}}
    with pytest.raises(SceneError, match="on the calendar"):
        scene_from_card(late, storyline_id="s")
    assert payload_from_card("approval", {"action": "x", "risk": "low", "blastRadius": "staging"}) == {"action": "x", "risk": "low", "blast_radius": "staging"}


def test_the_scenes_made_from_consiliums_cards_are_up_to_date():
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "consilium_scenes.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    windows = [window for name in ("scene-spawn-from-consilium.json", "scene-spawn-from-consilium-more.json") for window in load(name)["windows"]]
    assert sorted(window["id"] for window in windows) == sorted(f"card_{kind}" for kind in COMPONENT_OF)


def test_the_consilium_fixture_is_what_its_checker_emits_today():
    """Runs Consilium's real checker again. Needs node and a Consilium checkout: beside this
    repository, or wherever CONSILIUM_CHECKOUT points."""
    checkout = os.environ.get("CONSILIUM_CHECKOUT") or str(ROOT.parent / "consilium-ai")
    if not shutil.which("node") or not os.path.exists(os.path.join(checkout, "src", "genui.mjs")):
        pytest.skip("no node, or no Consilium checkout to compare with")
    done = subprocess.run(["node", str(ROOT / "tools" / "consilium-cards.mjs"), checkout, "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
