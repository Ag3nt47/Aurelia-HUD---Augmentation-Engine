"""The parts of the language that OpenUI's shared cases do not reach."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from aurelia.openui import Library, Session, StreamParser, check_field, merge_statements, parse, serialize
from aurelia.openui.patterns import BadPattern, found_in
from aurelia.openui.runtime import summarize

SPEC = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "openui" / "1.0" / "library.json").read_text("utf-8"))
LIBRARY = Library(SPEC, {"Upper": lambda text="": text.upper()})


def shown(text: str, tools: Any = None) -> Any:
    session = Session(parse(text, LIBRARY), tools)
    session.start()
    return summarize(session.tree(), session)


def value_of(expression: str, more: str = "") -> Any:
    """What an expression comes to, as the content of a text."""
    tree = shown(f'root = Stack([Text("" + ({expression}))])\n{more}')
    return tree["props"]["children"][0]["props"].get("text")


@pytest.mark.parametrize("expression, wanted", [
    ("1 / 3", "0.3333333333333333"), ("0.1 + 0.2", "0.30000000000000004"), ("1e21", "1e+21"), ("5 / 0", "0"), ("5 % 0", "0"),
    ("-7 % 3", "-1"), ('"3" * "4"', "12"), ('1 + "2"', "12"), ("@Round(2.5)", "3"), ("@Round(-2.5)", "-2"), ("@Round(1.005, 2)", "1"),
    ("@Count([1, 2, 3])", "3"), ("@Sum([])", "0"), ("@Avg([])", "0"), ('null || "x"', "x"), ("0 && 1", "0"),
    ('"" || "y"', "y"), ("1 < 2 == true", "true"), ("2 + 3 * 4 - 1", "13"), ("!1 ? 2 : 3 ? 4 : 5", "4"),
    ('@First(@Sort(["b", "a", "C"], ""))', "a"), ('@Upper("ab" + 1)', "AB1"), ('[{a: 1}, {a: 2}].a[1]', "2"),
])
def test_expressions(expression: str, wanted: str) -> None:
    assert value_of(expression) == wanted


@pytest.mark.parametrize("name", ["__class__", "constructor", "__proto__", "__dict__", "append", "items"])
def test_a_field_name_only_ever_reads_data(name: str) -> None:
    assert value_of(f'$d.{name} || "nothing"', "$d = {a: 1}") == "nothing"
    assert value_of(f'"text".{name} || "nothing"') == "nothing"
    assert value_of(f"@Count([1, 2].{name})") == "2", "a list gives the field of each item"


def test_merge_replaces_adds_and_drops_what_nothing_uses() -> None:
    program = 'root = Stack([a, b])\na = Text("A")\nb = Card([c])\nc = Text("C")\n$n = 1\n'
    patch = '```openui\nroot = Stack([a, d])\nd = Text("D")\na = Text("A2")\n```'
    merged = merge_statements(program, patch)
    assert [line.split(" ")[0] for line in merged.splitlines()] == ["root", "a", "$n", "d"]
    assert 'Text("A2")' in merged
    assert merge_statements(program, "Nothing to change.") == program
    assert merge_statements("", program).startswith("root = ")


def test_merge_keeps_the_text_of_statements_as_it_was() -> None:
    program = 'root = Stack([a])\na = Text(\n  "keeps   its   spaces", "x = 1"\n)'
    assert merge_statements(program, 'b = 1\nroot = Stack([a, a])').split("\n", 1)[1] == program.split("\n", 1)[1]


def test_serialize_reads_back_the_same() -> None:
    text = 'root = Stack([Text("line\\none \\"quoted\\" \\\\ 日本"), Text("" + $n), Card([Text("in")])])\n$n = 1.5'
    result = parse(text, LIBRARY)
    again = parse(serialize(result.root, LIBRARY, result.state), LIBRARY)
    assert again.errors == [] and again.state == {"$n": 1.5}
    trees = [summarize(session.tree(), session) for session in (Session(result), Session(again))]
    assert trees[0] == trees[1]


def test_careful_holds_back_what_can_still_grow() -> None:
    text = 'root = Stack([Text("Hel'
    assert parse(text, LIBRARY).root.props["children"][0].props["text"] == "Hel"
    stream = StreamParser(LIBRARY, careful=True)
    assert stream.push(text).root.props["children"] == []
    assert stream.push('lo")').root.props["children"][0].props["text"] == "Hello"


def test_rescue_ends_a_statement_at_the_next_one() -> None:
    text = 'root = Stack([a, b])\na = Text("A"\nb = Text("B")'
    assert len(parse(text, LIBRARY).root.props["children"]) == 1
    rescued = parse(text, LIBRARY, rescue=True)
    assert len(rescued.root.props["children"]) == 2
    assert [error.code for error in rescued.errors] == ["unclosed"]


def test_host_marker_lines_do_not_show() -> None:
    text = ']]>openui:content?library=x%401.0\nroot = Stack([Text("A")])\n]]>openui:context\n{"formState":{"a":"b = c"}}\n]]>openui:end'
    result = parse(text, LIBRARY)
    assert result.errors == [] and list(result.statements) == ["root"]


def test_a_mutation_stops_the_steps_after_it_when_it_fails() -> None:
    calls: list[Any] = []

    def save(args: dict[str, Any]) -> Any:
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("no disk")
        return {"ok": True}

    program = ('root = Stack([b])\n$n = 1\nsave = Mutation("save", {n: $n})\n'
               'b = Button("Save", Action([@Run(save), @Set($n, $n + 1)]))')
    session = Session(parse(program, LIBRARY), {"save": save})
    session.start()
    button = session.tree().props["children"][0]
    session.trigger("Save", button.props["action"])
    assert session.store.get("$n") == 1 and any("no disk" in error.message for error in session.errors)
    session.trigger("Save", button.props["action"])
    assert session.store.get("$n") == 2 and calls == [{"n": 1}, {"n": 1}] and session.errors == []


def test_a_query_runs_again_when_the_state_it_reads_changes() -> None:
    calls: list[Any] = []
    session = Session(parse('root = Stack([Text("" + q)])\n$n = 1\nq = Query("load", {n: $n}, 0, 30)', LIBRARY),
                      {"load": lambda args: calls.append(args) or args["n"] * 10})
    assert summarize(session.tree(), session)["props"]["children"][0]["props"]["text"] == "0"
    session.start()
    session.start()
    assert calls == [{"n": 1}] and session.refresh_seconds() == {"q": 30.0}
    session.refresh("q")
    assert len(calls) == 2
    assert summarize(session.tree(), session)["props"]["children"][0]["props"]["text"] == "10"


def test_an_asynchronous_tool_is_refused_in_words() -> None:
    async def load(args: dict[str, Any]) -> int:
        return 1

    session = Session(parse('root = Stack([Text("" + q)])\nq = Query("load", {}, 0)', LIBRARY), {"load": load})
    session.start()
    assert any("asynchronous" in error.message for error in session.errors)


@pytest.mark.parametrize("value, rules, valid", [
    ("", {"required": True}, False), ("  ", {"required": True}, True), (0, {"required": True}, True), ("", {"email": True}, True),
    ("a@b.co", {"email": True}, True), ("a@b", {"email": True}, False), ("https://a.b", {"url": True}, True), ("nope", {"url": True}, False),
    ("12", {"min": 10, "max": 20}, True), ("9", {"min": 10}, False), ("abc", {"minLength": 4}, False), ("ab12", {"pattern": "^[a-z]+[0-9]{2}$"}, True),
    ("ab1", {"pattern": "^[a-z]+[0-9]{2}$"}, False), ("abc", {"pattern": "("}, True),
])
def test_field_rules(value: Any, rules: dict[str, Any], valid: bool) -> None:
    assert (check_field(value, rules) is None) == valid


def test_patterns_find_what_a_real_engine_finds() -> None:
    chance = random.Random(3)
    atoms = ["a", "b", ".", "[ab]", "[^a]", "[a-c]", "\\d", "\\w", "\\s", "1", "(a|b)", "(?:ab)", "(b|)", "^", "$", "\\b", " "]
    counts = ["", "", "", "*", "+", "?", "{2}", "{1,2}", "{2,}", "*?", "+?"]
    checked = 0
    for _ in range(6000):
        parts = [(atom := chance.choice(atoms)) + ("" if atom in ("^", "$", "\\b") else chance.choice(counts)) for _ in range(chance.randrange(1, 6))]
        pattern = "".join(parts) if chance.random() < 0.8 else "|".join(parts)
        text = "".join(chance.choice("aabbc1 ") for _ in range(chance.randrange(8)))
        try:
            found = found_in(pattern, text)
        except BadPattern:
            continue
        checked += 1
        assert found == (re.search(pattern, text, re.ASCII) is not None), (pattern, text)
    assert checked > 5500


def test_a_library_may_not_take_the_languages_own_names() -> None:
    for name in ("Query", "Action", "Count"):
        with pytest.raises(ValueError):
            Library({"root": name, "components": {name: {"signature": f"{name}()"}},
                     "schema": {"$defs": {name: {"type": "object", "properties": {}}}, "properties": {name: {}}}})
