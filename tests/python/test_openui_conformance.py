"""OpenUI's own conformance cases, all of them, run against the Python port.

The cases in ``tests/fixtures/openui/1.0`` are copied from OpenUI as they are. What each file
means is in the README beside them and in Appendix B of OpenUI's spec/language.md; this runner
compares the same things its own runners compare.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from aurelia.openui.catalog import Library
from aurelia.openui.merge import merge_statements
from aurelia.openui.nodes import Element
from aurelia.openui.parser import StreamParser, parse
from aurelia.openui.rules import check_field
from aurelia.openui.runtime import Session, summarize
from aurelia.openui.serialize import serialize

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "openui" / "1.0"
CASES = sorted(path for path in FIXTURES.glob("*/*") if path.is_dir())
LIBRARY = Library(json.loads((FIXTURES / "library.json").read_text("utf-8")), {"Upper": lambda text="": text.upper()})
OPTIONAL = ("state", "statements", "errorObjects")


def name_of(case: Path) -> str:
    return f"{case.parent.name}/{case.name}"


def having(file: str) -> list:
    return [pytest.param(case, id=name_of(case)) for case in CASES if (case / file).exists()]


def load(case: Path, file: str):
    return json.loads((case / file).read_text("utf-8"))


def test_every_case_is_run_by_something() -> None:
    assert len(CASES) == 59
    assert all((case / "expected.json").exists() or (case / "validation.json").exists() for case in CASES)


def outcome(result) -> dict:
    """What a program came to at the end of its stream, before any tool has answered."""
    session = Session(result)
    tree = session.tree()
    errors = [error.as_dict() for error in session.errors]
    return {"root": summarize(tree, session), "errors": errors, "errorObjects": errors, "unresolved": result.unresolved,
            "orphans": result.orphans, "incomplete": result.incomplete, "state": result.state}


def claimed(expected: list[dict], actual: list[dict]) -> bool:
    """Whether each expected entry finds an entry of its own that agrees on everything it says."""
    left = list(actual)
    for want in sorted(expected, key=len, reverse=True):
        found = next((got for got in left if all(got.get(key) == value for key, value in want.items())), None)
        if found is None:
            return False
        left.remove(found)
    return True


def agrees(key: str, want, got) -> bool:
    if key == "errors":
        return len(want) == len(got) and claimed(want, got)
    if key == "errorObjects":
        return claimed(want, got)
    if key in ("unresolved", "orphans"):
        return set(want) == set(got)
    return json.dumps(want, sort_keys=True) == json.dumps(got, sort_keys=True)


def check(case: Path, result, **more) -> None:
    expected = load(case, "expected.json")
    actual = {**outcome(result), **more}
    assert set(expected) <= set(actual), "the case expects something this runner does not look at"
    for key in ("root", "errors", "unresolved", "orphans", "incomplete", *OPTIONAL):
        if key in expected or key not in OPTIONAL:
            assert agrees(key, expected[key], actual[key]), f"{key}: expected {expected[key]}, got {actual[key]}"
    if "-roundtrip-" in case.name and result.root is not None:
        text = serialize(Session(result).tree(), LIBRARY)
        assert agrees("root", expected["root"], outcome(parse(text, LIBRARY))["root"]), text


@pytest.mark.parametrize("case", having("expected.json"))
def test_program(case: Path) -> None:
    if (case / "chunks.json").exists():
        chunks = load(case, "chunks.json")
        stream = StreamParser(LIBRARY)
        for index, chunk in enumerate(chunks):
            result = stream.push(chunk, complete=index == len(chunks) - 1)
        check(case, result)
        check(case, parse("".join(chunks), LIBRARY))
        return
    text = (case / "input.oui").read_text("utf-8")
    if not (case / "patch.oui").exists():
        check(case, parse(text, LIBRARY))
        return
    merged = merge_statements(text, (case / "patch.oui").read_text("utf-8"))
    names = [found[1] for line in merged.split("\n") if (found := re.match(r"(\$?\w+)\s*=(?!=)", line))]
    check(case, parse(merged, LIBRARY), statements=names)


@pytest.mark.parametrize("case", having("input.oui"))
def test_streaming_a_program_letter_by_letter_ends_as_reading_it_at_once(case: Path) -> None:
    text = (case / "input.oui").read_text("utf-8")
    stream = StreamParser(LIBRARY)
    for letter in text:
        stream.push(letter)
    assert outcome(stream.result(complete=True)) == outcome(parse(text, LIBRARY))


@pytest.mark.parametrize("case", having("validation.json"))
def test_field_rules(case: Path) -> None:
    for one in load(case, "validation.json")["cases"]:
        assert (check_field(one["value"], one["rules"]) is None) == one["valid"], one


def controls(value, form: str | None = None):
    """Every component by its name, with the name of the form around it."""
    if isinstance(value, list):
        for item in value:
            yield from controls(item, form)
    elif isinstance(value, Element):
        yield value.statement_id, value, form
        inside = value.props.get("name") if value.type == "Form" else form
        yield from controls(list(value.props.values()), inside)


@pytest.mark.parametrize("case", having("interactions.json"))
def test_interactions(case: Path) -> None:
    script = load(case, "interactions.json")
    steps, expected = script["interactions"], script["expected"]
    tools, calls, events = {}, [], []

    def answer(step: dict) -> None:
        def tool(args: dict):
            calls.append({"tool": step["tool"], "args": args})
            return step["result"]
        tools[step["tool"]] = tool

    while steps and "tool" in steps[0]:
        answer(steps.pop(0))
    session = Session(parse((case / "input.oui").read_text("utf-8"), LIBRARY), tools, on_event=events.append)
    session.start()
    for step in steps:
        if "tool" in step:
            answer(step)
            continue
        found = {name: (control, form) for name, control, form in controls(session.tree())}
        if "type" in step:
            control, form = found[step["type"][0]]
            session.enter(control.props["name"], step["type"][1], control.props.get("value"), form)
        else:
            control, form = found[step["click"]]
            session.trigger(control.props["label"], control.props.get("action"), form)

    assert set(expected) <= {"events", "state", "toolCalls"}, "the case expects something this runner does not look at"
    wanted = expected.get("events", [])
    assert len(events) == len(wanted), events
    for want, got in zip(wanted, events):
        assert {key: got.get(key) for key in want} == want
    for name, value in expected.get("state", {}).items():
        assert session.store.get(name) == value, name
    if "toolCalls" in expected:
        once = [call for index, call in enumerate(calls) if index == 0 or call != calls[index - 1]]
        assert once == expected["toolCalls"]
