import json

import pytest

from aurelia.spatial.schema import (
    SceneError, SceneSpawn, SyncFocus, accept, focus_targets, to_wire, window_keys,
)
from conftest import FIXTURES

MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
SCENE = [entry for entry in MANIFEST if entry["schema"] == "scene.schema.json"]
load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("entry", SCENE, ids=lambda entry: entry["file"])
def test_fixture_outcome_matches_the_contract(entry):
    raw = load(entry["file"])
    refused = not entry["valid"] or ("accepted" in entry and entry["accepted"] is None)
    if refused:
        with pytest.raises(SceneError):
            accept(raw)
        return
    accepted = accept(raw)
    expected = entry.get("accepted")
    if expected:
        scene = accepted.message
        assert isinstance(scene, SceneSpawn)
        assert len(scene.windows) == expected["windows"]
        assert len(scene.links) == expected["links"]
        assert len(scene.briefing.beats if scene.briefing else []) == expected["beats"]
        assert len(accepted.dropped) == expected.get("dropped", 0)


def test_what_is_sent_on_is_still_a_valid_message():
    for entry in SCENE:
        if not entry["valid"] or entry.get("accepted", {}) is None:
            continue
        once = accept(load(entry["file"]))
        again = accept(once.wire())
        assert again.message == once.message and not again.dropped


def test_defaults_are_the_documented_ones():
    scene = accept(load("scene-spawn-minimal.json")).message
    assert (scene.phase, scene.ttl_seconds) == ("CHAIN", 300)
    assert (scene.windows[0].slot, scene.windows[0].severity) == ("float_anchor", "info")
    focus = accept({"type": "SYNC_FOCUS", "storyline_id": "s", "source_window": "w", "focus_key": "k"}).message
    assert isinstance(focus, SyncFocus) and focus.active and not focus.lock


def test_text_and_oversize_input():
    assert accept(json.dumps(load("sync-focus.json"))).message.focus_key == "09:10"
    for bad in ("not json", "[]", "7"):
        with pytest.raises(SceneError):
            accept(bad)
    with pytest.raises(SceneError, match="4 MiB"):
        accept(" " * (4 * 1024 * 1024 + 1))


def test_numbers_are_not_coerced_from_text_or_booleans():
    raw = load("scene-spawn.json")
    raw["windows"][0]["payload"]["current"]["values"] = [13, "15", 48, 52]
    with pytest.raises(SceneError):
        accept(raw)
    raw["windows"][0]["payload"]["current"]["values"] = [13, True, 48, 52]
    with pytest.raises(SceneError):
        accept(raw)


def test_keys_and_focus_targets():
    scene = accept(load("scene-spawn.json")).message
    assert window_keys(scene.window("win_metric")) == ["09:00", "09:05", "09:10", "09:15"]
    assert window_keys(scene.window("win_actions")) == ["rollback", "hold"]
    assert focus_targets(scene, "win_metric", "09:10") == [("win_events", "ev_1", "CAUSAL_SUSPECT")]
    # A link is followed from either end.
    assert set(focus_targets(scene, "win_events", "ev_1")) == {
        ("win_metric", "09:10", "CAUSAL_SUSPECT"), ("win_commit", "*", "SAME_ENTITY"),
    }
    assert focus_targets(scene, "win_metric", "09:00") == []


def test_the_same_key_in_a_sibling_window_is_a_target():
    scene = accept(load("scene-spawn-map.json")).message
    assert focus_targets(scene, "sites", "den") == [("shot", "den", "SAME_KEY")]


def test_wire_form_leaves_out_what_was_not_given():
    wire = to_wire(accept(load("scene-resolve.json")).message)
    assert "resolved_by" not in wire and wire["collapse_mode"] == "retract_to_pill"


def test_a_follow_up_is_held_to_the_same_rules_as_a_first_message():
    """Replacing windows by id must not hide two windows that share one."""
    open_scene = accept(load("scene-spawn.json")).message
    with pytest.raises(SceneError, match="both called"):
        accept(load("invalid/duplicate-window.json"), onto=open_scene)
    for name in ("trace-length", "duplicate-key"):
        with pytest.raises(SceneError):
            accept(load(f"invalid/{name}.json"), onto=open_scene)
