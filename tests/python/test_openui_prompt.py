"""The generated prompt against prompts OpenUI's own generator wrote, byte for byte.

``tests/fixtures/openui/prompt`` holds the cases OpenUI keeps for its own Python server.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aurelia.openui.catalog import Library
from aurelia.openui.prompt import system_prompt

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "openui" / "prompt"
CASES = json.loads((GOLDEN / "prompt_parity.json").read_text("utf-8"))["cases"]
OPTIONS = {"preamble": "preamble", "tools": "tools", "examples": "examples", "toolExamples": "tool_examples",
           "editMode": "edit", "inlineMode": "inline", "additionalRules": "rules",
           "toolCalls": "tool_calls", "bindings": "bindings", "builtinFunctions": "functions"}


def library_of(spec: dict) -> Library:
    return Library(spec, {name: lambda **args: None for name in (spec.get("schema") or {}).get("functions") or {}})


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_prompt_is_the_one_openui_generates(case: dict) -> None:
    spec = case.get("library") or json.loads((GOLDEN / "cloud-template.json").read_text("utf-8"))
    options = {OPTIONS[name]: value for name, value in {**(spec.get("promptOptions") or {}), **case.get("promptOptions", {})}.items()}
    assert system_prompt(library_of(spec), **options, instructions=case.get("instructions", "")) == case["expected"]

