"""Programs written to break the reader. Each must end quickly, with a scene or a problem and
never an exception, whether it is read at once or as it arrives."""

from __future__ import annotations

import json
import random
import time
from typing import Any

import pytest

from aurelia.openui import LIBRARY, Session, SceneStream, StreamParser, check_field, merge_statements, parse, serialize, to_scene
from aurelia.openui.limits import MAX_ERRORS, MAX_PROGRAM_CHARS, MAX_TOOL_CALLS
from aurelia.openui.runtime import summarize
from aurelia.spatial.schema import MAX_MESSAGE_BYTES, accept

#: Far more than any of these takes here, and far less than one that grows out of hand would.
SECONDS = 20.0
GOOD = '\ngood = Window("good", "Good", Stats([Stat("A", 1)]))\n'


def scene(body: str) -> str:
    return f'root = Scene("T", [good, bad])\nbad = Window("bad", "Bad", {body}){GOOD}'


def stats(value: str) -> str:
    return scene(f'Stats([Stat("A", {value})])')


def doubling(call: str, count: int) -> str:
    return "\n".join([f"v{n} = {call.format(f'v{n + 1}')}" for n in range(count)]) + f'\nv{count} = "x"'


LOOPS = "@Each(" * 6 + "big, \"x\", 1" + ', "x", 1)' * 6
NESTED = 'big, "a", @Each(big, "b", @Each(big, "c", @Each(big, "d", @Each(big, "e", 1)))))'
BIG = "big = [" + ", ".join("1" for _ in range(200)) + "]"
STATEMENTS = "\n".join(f"s{n} = {n}" for n in range(30_000))

HOSTILE = {
    "deep lists": stats("[" * 50_000),
    "deep closed lists": stats("[" * 5_000 + "]" * 5_000),
    "deep objects": stats('{"a":' * 20_000),
    "deep brackets": stats("(" * 50_000 + "1" + ")" * 50_000),
    "deep calls": stats("Stat(" * 20_000),
    "deep functions": stats("@Count(" * 20_000),
    "many minus signs": stats("-" * 100_000 + "1"),
    "many not signs": stats("!" * 100_000 + "1"),
    "many ternaries": stats("true ? " * 20_000),
    "many ternaries closed": stats("true ? 1 : " * 20_000 + "2"),
    "long sum": stats("1" + " + 1" * 40_000),
    "long member chain": stats("$a" + ".b" * 50_000),
    "long index chain": stats("$a" + "[0]" * 50_000),
    "deep assignment": stats("$a = " * 20_000 + "1"),
    "huge string": stats('"' + "x" * 190_000 + '"'),
    "huge string that never ends": stats('"' + "x" * 190_000),
    "huge id": scene("Stats([])").replace('"bad"', '"' + "ä" * 150_000 + '"'),
    "backslashes": stats('"' + "\\" * 150_000),
    "quotes": stats('"' * 150_000),
    "escapes": stats('"' + "\\u00" * 40_000 + '"'),
    "surrogates": stats('"\\ud800\\udc00\\ud800"'),
    "zero bytes": stats('"\x00\x1b[31m"') + "\x00" * 1000,
    "huge number": stats("9" * 100_000),
    "huge exponent": stats("1e999999999"),
    "too large to show": stats("1e300 * 1e300"),
    "blank lines": "\n" * 180_000 + stats("1"),
    "spaces": " " * 180_000 + stats("1"),
    "spaces inside": stats(" " * 180_000 + "1"),
    "comments": "# x\n" * 45_000 + stats("1"),
    "comment signs": "/" * 180_000 + "\n" + stats("1"),
    "fences": "```\n" * 45_000 + stats("1"),
    "fence signs": "`" * 180_000 + "\n" + stats("1"),
    "open fences on a line": "``` " * 40_000 + "\n" + stats("1"),
    "almost statements": "a " * 90_000 + "\n" + stats("1"),
    "names": "a" * 180_000 + "\n" + stats("1"),
    "question marks": stats("1") + "\n?" * 60_000,
    "commas": stats("[" + "," * 150_000 + "]"),
    "too long": stats("1") + "x = 1\n" * 100_000,
    "too many statements": stats("1") + "\n" + STATEMENTS,
    "one name again and again": stats("a") + "\n" + "a = 1\n" * 30_000,
    "calls itself": scene("bad"),
    "cycle": scene("a") + "a = b\nb = c\nc = a\n",
    "cycle in lists": scene("Stats([a])") + "a = [b, b, b]\nb = [c, c, c]\nc = [a, a, a]\n",
    "cycle of root": "root = Scene(\"T\", [root, root])",
    "windows inside themselves": 'root = Scene("T", [a])\na = Window("a", "A", a)',
    "doubling lists": scene("Table([\"a\"], v0)") + doubling("[{0}, {0}]", 60),
    "doubling components": scene("v0") + doubling("Stats([{0}, {0}])", 60),
    "doubling objects": stats("v0") + doubling('{{"a": {0}, "b": {0}}}', 60),
    "doubling text": stats("v0") + doubling("{0} + {0}", 60),
    "doubling text times": stats("v0") + doubling("[{0} + {0}, {0}]", 60),
    "all name all": scene("Stats([" + ", ".join(f"n{n}" for n in range(1500)) + "])") + "\n" + "\n".join(
        f"n{n} = [n{(n + 1) % 1500}, n{(n + 7) % 1500}]" for n in range(1500)),
    "loops in loops": stats("@Count(" + "@Each(" + NESTED + ")") + "\n" + BIG,
    "loops in the source": stats(f"@Count({LOOPS})") + "\n" + BIG,
    "loops that make text": stats(f'@Each(big, "a", "{"y" * 5000}" + a)') + "\n" + BIG,
    "sorting in a loop": stats('@Each(big, "a", @Sort(big, ""))') + "\n" + BIG,
    "sorting long text": stats("@Sort([" + ", ".join('{"a": "' + "é" * 1000 + f'{n}"}}' for n in range(150)) + '], "a")'),
    "many states": stats("$s1") + "\n" + "\n".join(f"$s{n} = $s{n - 1} + $s{n - 1}" for n in range(1, 1500)) + '\n$s0 = "abcdefgh"',
    "states with loops": stats("$s1") + "\n" + BIG + "\n" + "\n".join(
        f'$s{n} = @Count(@Each(big, "a", @Each(big, "b", 1)))' for n in range(1, 1000)),
    "unknown components": "root = Scene(\"T\", [good, " + ", ".join(f"Evil{n}(1)" for n in range(10_000)) + "])" + GOOD,
    "names of Python": stats("__class__.__bases__[0]") + '\nx = __import__("os").system("true")\n$y = $y.__class__.__globals__\n',
    "wrong everywhere": 'root = Scene(1, {"a": 1}, "links", 7, [1])',
    "windows that are not": 'root = Scene("T", [1, "two", null, [3], {"id": "x"}, Stat("A", 1), good])' + GOOD,
    "bodies that are not": 'root = Scene("T", [good, a, b])\na = Window("a", "A", "text")\nb = Window("b", "B", Scene("X", []))' + GOOD,
    "endless links": 'root = Scene("T", [good, two], [' + ", ".join(f'Link("good", "A", "two", "A", "R{n}")' for n in range(3000)) + '])\n'
                     'two = Window("two", "T", Stats([Stat("A", 1)]))' + GOOD,
    "endless beats": 'root = Scene("T", [good], [], [' + ", ".join(f'Beat("Say {n}", "good", "A")' for n in range(3000)) + "])" + GOOD,
    "endless windows": 'root = Scene("T", [' + ", ".join(f'Window("w{n}", "W", Stats([Stat("A", {n})]))' for n in range(3000)) + "])",
    "endless rows": scene('Table(["a"], @Each(big, "a", [a]))') + "big = [" + ", ".join("1" for _ in range(60_000)) + "]",
    "many queries": stats("q1") + "\n" + "\n".join(f'q{n} = Query("load", {{a: q{n + 1}, b: @Count(@Each(big, "x", @Each(big, "y", x)))}}, 1)'
                                                   for n in range(1, 1500)) + "\n" + BIG,
}


#: Everywhere else the good window has to show, whatever stands beside it. These have none, or it
#: comes after the end of what is read, or inside the string or expression that never ends.
NO_GOOD_WINDOW = {"cycle of root", "windows inside themselves", "wrong everywhere", "endless windows", "many ternaries closed",
                  "huge string that never ends", "backslashes", "question marks"}


def finish(text: str, step: int) -> SceneStream:
    """Streams a program and checks what comes out the way the HUD does."""
    stream = SceneStream("story", provider={"load": lambda args: 1})
    shown = None
    messages: list[dict[str, Any]] = []
    for at in range(0, len(text), step):
        messages += stream.push(text[at:at + step])
    for message in messages + stream.finish():
        assert len(json.dumps(message)) <= MAX_MESSAGE_BYTES
        shown = accept(message, onto=shown).message
    assert shown == stream.scene
    return stream


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_program_ends_quickly(name: str) -> None:
    text = HOSTILE[name]
    began = time.monotonic()
    result = parse(text, LIBRARY)
    message = to_scene(result, "story", provider={"load": lambda args: 1})
    assert message is None or accept(message)
    assert len(result.errors) <= MAX_ERRORS
    at_once = time.monotonic() - began
    stream = finish(text, 1000)
    streamed = time.monotonic() - began - at_once
    assert at_once < SECONDS and streamed < SECONDS, f"{at_once:.1f} s at once, {streamed:.1f} s streamed"
    if name in NO_GOOD_WINDOW:
        assert stream.scene is not None or stream.problems
    else:
        assert stream.scene.window("good") is not None
    assert len(stream.problems) <= 51 and all(len(problem) <= 400 for problem in stream.problems)


@pytest.mark.parametrize("name", ["huge string", "deep lists", "doubling lists", "all name all", "many states", "endless rows", "fences"])
def test_hostile_program_letter_by_letter(name: str) -> None:
    text = HOSTILE[name][:60_000]
    began = time.monotonic()
    finish(text, 1)
    assert time.monotonic() - began < SECONDS


def test_noise_never_raises() -> None:
    chance = random.Random(7)
    parts = ["root = ", "Scene(", "Window(", '"a"', '"', "'", "[", "]", "(", ")", "{", "}", ",", ":", "?", "\n", "$a", "@Each(", "@Set($a, 1)",
             "Query(", "Mutation(", "Action([", "a", "b", " = ", "1", "-", "!", "&&", "??", ".", "...", "null", "true", "//", "#", "```", "```js\n",
             "\\", "\ud800", "é", "=", "==", "Stats([Stat(", " ", "\r\n", "\t", "$value", "root", "1e", "0x", "@", "$", "@Reset($a)", "]]>openui:"]
    began = time.monotonic()
    for _ in range(1500):
        text = "".join(chance.choice(parts) for _ in range(chance.randrange(60)))
        result = parse(text, LIBRARY, rescue=chance.random() < 0.5, gaps=chance.random() < 0.5)
        session = Session(result, {})
        session.start()
        summarize(session.tree(), session)
        if result.root is not None:
            serialize(result.root, LIBRARY, result.state)
        merge_statements(text, "".join(chance.choice(parts) for _ in range(20)))
        finish(text, 7)
        letters = StreamParser(LIBRARY)
        for letter in text:
            letters.push(letter)
        letters.push("", complete=True)
    assert time.monotonic() - began < 30


def test_a_long_program_does_not_get_slower_as_it_grows() -> None:
    rows = ",\n  ".join(f'["host-{n}", {n}, "{"text " * 8}"]' for n in range(290))
    text = f'root = Scene("T", [w])\nw = Window("w", "Hosts", Table(["Host", "Load", "Note"], [\n  {rows}\n]))'
    began = time.monotonic()
    stream = finish(text, 1)
    assert time.monotonic() - began < SECONDS
    assert len(stream.scene.windows[0].payload["rows"]) == 290


def test_the_program_is_cut_at_its_limit() -> None:
    result = parse(HOSTILE["too long"], LIBRARY)
    assert len(HOSTILE["too long"]) > MAX_PROGRAM_CHARS
    assert any(error.code == "limit" for error in result.errors)


def test_a_program_cannot_call_a_tool_without_end() -> None:
    calls: list[Any] = []
    text = "\n".join(f'q{n} = Query("load", {{n: {n}}}, 0)' for n in range(500)) + "\n" + stats("q0")
    problems: list[str] = []
    to_scene(parse(text, LIBRARY), "story", provider={"load": lambda args: calls.append(args)}, problems=problems)
    assert len(calls) == MAX_TOOL_CALLS
    assert any("more than" in problem for problem in problems)


@pytest.mark.parametrize("answer", [b"bytes", {1: 2}, object(), {"a": {1, 2}}, "x" * 4_000_000, [[]] * 60_000, float("nan")])
def test_a_tool_that_answers_nonsense_is_only_a_problem(answer: Any) -> None:
    text = 'root = Scene("T", [good])\nq = Query("load", {}, 1)\ngood = Window("good", "G", Stats([Stat("A", 1, "", null, "ok", "" + q)]))'
    message = to_scene(parse(text, LIBRARY), "story", provider={"load": lambda args: answer})
    assert message is None or accept(message)


def test_a_tool_answer_that_holds_itself() -> None:
    loop: list[Any] = []
    loop.append(loop)
    text = 'root = Scene("T", [good])\nq = Query("load", {}, 1)\ngood = Window("good", "G", Stats([Stat("A", q)]))'
    problems: list[str] = []
    message = to_scene(parse(text, LIBRARY), "story", provider={"load": lambda args: loop}, problems=problems)
    assert message["windows"][0]["payload"]["items"][0]["value"] == 1
    assert any('"load" failed' in problem for problem in problems)


@pytest.mark.parametrize("pattern", ["(a+)+$", "(a|a)*$", "(a|aa)+$", "(.*)*x", "a{1000}{1000}", "(" * 5000, "[a-" * 5000,
                                     "(a?){500}a{500}", "((a*)*)*b", r"(\w+\s?)*$"])
def test_an_evil_pattern_does_not_hang(pattern: str) -> None:
    began = time.monotonic()
    check_field("a" * 5000 + "!", {"pattern": pattern})
    assert time.monotonic() - began < SECONDS
