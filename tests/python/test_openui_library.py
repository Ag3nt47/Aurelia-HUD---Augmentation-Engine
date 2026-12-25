"""Aurelia's library is the scene contract: the same components, fields, limits and words."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel

from aurelia.openui import LIBRARY, parse, scene_prompt, serialize
from aurelia.openui.library import BODIES, DESCRIPTIONS, EXAMPLE, FRAME, MODELS
from aurelia.openui.runtime import Session, summarize
from aurelia.spatial import schema

DEFS = LIBRARY.spec["schema"]["$defs"]


def test_every_payload_can_be_the_body_of_a_window() -> None:
    assert {kind: MODELS[name] for name, kind in BODIES.items()} == schema.PAYLOADS
    assert [option["$ref"].rsplit("/", 1)[-1] for option in DEFS["Body"]["anyOf"]] == list(BODIES)
    assert {"ChartDiff", "EntityCard", "ActionDeck", "Table", "Schedule"} <= set(BODIES)


def test_every_model_inside_a_payload_is_a_component() -> None:
    reached: set[type] = set()

    def walk(body: Any, name: str) -> None:
        if isinstance(body, dict):
            if "$ref" in body:
                reached.add(body["$ref"].rsplit("/", 1)[-1])
            for item in body.values():
                walk(item, name)
        elif isinstance(body, list):
            for item in body:
                walk(item, name)

    for name, model in MODELS.items():
        walk({"properties": model.model_json_schema()["properties"]}, name)
    assert {{"Action": "DeckAction"}.get(name, name) for name in reached} | set(BODIES) == set(MODELS)


@pytest.mark.parametrize("name", MODELS)
def test_arguments_are_the_fields_of_the_model(name: str) -> None:
    model: type[BaseModel] = MODELS[name]
    params = LIBRARY.components[name]
    fields = model.model_fields
    required = [field for field, info in fields.items() if info.is_required()]
    assert [param.name for param in params] == required + [field for field in fields if field not in required]
    assert [param.required for param in params] == [param.name in required for param in params]


@pytest.mark.parametrize("name", LIBRARY.components)
def test_signature_shown_to_the_model_has_the_same_order(name: str) -> None:
    shown = LIBRARY.spec["components"][name]["signature"]
    at = shown.index("(")
    for param in LIBRARY.components[name]:
        at = shown.index(f"{param.name}{'' if param.required else '?'}: ", at)


def test_frame_components_have_the_agreed_arguments() -> None:
    assert {name: [param.name + ("" if param.required else "?") for param in LIBRARY.components[name]] for name in FRAME} == {
        "Scene": ["title", "windows", "links?", "beats?", "hypothesis?"],
        "Window": ["id", "title", "body", "slot?", "severity?"],
        "Link": ["from_window", "from_key", "to_window", "to_key", "relation?"],
        "Beat": ["say", "window?", "focus_key?"],
    }
    for name, fields in FRAME.items():
        for model, field in fields.values():
            assert field in model.model_fields


def test_limits_and_words_come_from_the_contract() -> None:
    assert DEFS["Window"]["properties"]["slot"]["enum"] == list(schema.Slot.__args__)
    assert DEFS["Scene"]["properties"]["windows"]["maxItems"] == 12
    assert DEFS["TreeNode"]["properties"]["parent"]["pattern"] == DEFS["TreeNode"]["properties"]["id"]["pattern"]
    assert 'state?: "done" | "doing"' in scene_prompt()


def test_every_component_says_what_it_is_for() -> None:
    assert set(DESCRIPTIONS) == set(LIBRARY.components)


def test_the_example_in_the_prompt_is_right() -> None:
    result = parse(EXAMPLE, LIBRARY)
    assert (result.errors, result.unresolved, result.orphans) == ([], [], [])
    assert EXAMPLE in scene_prompt()


def test_prompt_teaches_queries_only_with_tools_and_never_what_a_scene_cannot_do() -> None:
    plain, with_tools = scene_prompt(), scene_prompt([{"name": "load", "inputSchema": {"type": "object", "properties": {"host": {"type": "string"}}}}])
    assert "Query(" not in plain and "Query(" in with_tools and "load(host?: string)" in with_tools
    for prompt in (plain, with_tools):
        assert "Mutation" not in prompt and "@Run" not in prompt and "$binding" not in prompt
    assert "Edit Mode" in scene_prompt(edit=True) and "Edit Mode" not in plain
    assert scene_prompt(instructions="Answer in German.").endswith("Answer in German.")
    assert scene_prompt() == plain


def test_a_scene_written_out_reads_back_the_same() -> None:
    result = parse(EXAMPLE, LIBRARY)
    again = parse(serialize(result.root, LIBRARY), LIBRARY)
    assert again.errors == []
    shown = [summarize(session.tree(), session) for session in (Session(result), Session(again))]
    assert shown[0] == shown[1]
