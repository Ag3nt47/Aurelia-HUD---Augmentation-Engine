"""Programs into scenes: everything sent is accepted, and streaming ends where reading at once does."""

from __future__ import annotations

import json
import random
from typing import Any, Iterable, Optional

import pytest

from aurelia.openui import LIBRARY, SceneStream, merge_statements, parse, to_scene
from aurelia.openui.library import EXAMPLE
from aurelia.spatial.schema import SceneError, SceneSpawn, accept

ALL_KINDS = """\
root = Scene("Everything at once", [a, b, c, d, e, f, g, h, i, j, k, l], [l1, l2, l3], [say])
a = Window("a", "Chart", Chart("bar", [ChartSeries("Visits", [3, 4.5, null])], ["Mon", "Tue", "Wed"], "Day", "Visits"))
b = Window("b", "Table", Table(["Host", "Load"], hosts, "Hosts"), "bottom_strip")
hosts = [["web-1", 0.7], ["web-2", 0.4]]
c = Window("c", "Stats", Stats([Stat("Up", 99.98, "%", 100, "ok"), Stat("Failed", 2, "", null, "bad", "both retried")]))
d = Window("d", "Steps", Steps([Step("one", "Build", "done", "make all\\n\\techo done", "ok"), Step("two", "Test", "doing")]))
e = Window("e", "Board", Kanban([BoardColumn("todo", "To do", [BoardCard("k1", "Write")]), BoardColumn("done", "Done")]))
f = Window("f", "Tree", Tree([TreeNode("lead", "Lead"), TreeNode("dev", "Developer", "lead", "Ana", "running")]))
g = Window("g", "Matrix", Matrix(["3.11", "3.12"], [MatrixRow("linux", ["pass", MatrixCell("fail", "2 tests")])]))
h = Window("h", "Poll", Poll("Which one?", [PollOption("x", "The first"), PollOption("y", "The second")], true))
i = Window("i", "Form", Form([FormField("name", "Name"), FormField("size", "Size", "select", ["S", "M"], "M")], "Tell me", "Go"))
j = Window("j", "Diff", Diff([Change("c1", "Title", "old", "new")], "README"))
k = Window("k", "Approval", Approval("Restart web-1", "medium", "systemctl restart web", ["Takes 5 seconds"]), "primary_left", "warning")
l = Window("l", "Plan", Schedule([ScheduleItem("m1", "Launch", "2026-03-01", null, "Ana", "queued", true)]))
l1 = Link("b", "web-1", "k", "*", "NEEDS")
l2 = Link("a", "Tue", "b", "web-2")
l3 = Link("e", "k1", "f", "dev")
say = Beat("Here is everything.")"""

OTHER_KINDS = """\
root = Scene("The rest", [a, b, c, d, e])
a = Window("a", "Two versions", SplitDiff("Before", "After", [SplitRow("cpu", "CPU", 2, 4, "changed"), SplitRow("os", "OS", "12", null)]))
b = Window("b", "Who", EntityCard("host", "web-1", "Frankfurt", [EntityField("ip", "Address", "10.0.0.1"), EntityField("n", "Note", null)], ["prod"]))
c = Window("c", "Where", MapPin([Pin("fra", "Frankfurt", 50.1, 8.7, 20, "critical")], "Europe"))
d = Window("d", "Picture", ImageCanvas("A rack", "data:image/png;base64,iVBORw0KGgo=", "Rack 4", [Region("r", "Disk", 0.1, 0.2, 0.3, 0.4)]))
e = Window("e", "Computed", Stats([Stat("Total", @Sum([1, 2, 3])), Stat("Share", @Round(100 / 3, 1), "%")]))"""

FENCED = f"Sure, it's the deploy. Here's the picture:\n\n```openui-lang\n{EXAMPLE}\n```\n\nLet me know what you'd like next."

BROKEN = """\
root = Scene("Some of it is wrong", [good, bars, nobody, odd, twice, late], [far, fine], [b1])
good = Window("good one!", "Fine", Stats([Stat("A", 1)]))
bars = Window("bars", "Bars", Chart("bar", [ChartSeries("x", [1, 2, 3])], ["a", "b"]))
odd = Window("odd", "Odd", Hologram("x"))
twice = Window("good one!", "Again", Stats([Stat("B", 2)]))
late = Window("late", "Late", Table(["A"], [["x"]]))
far = Link("late", "nowhere", "good one!", "A")
fine = Link("late", "x", "good one!", "A", "SAME")
b1 = Beat("Look.", "good one!", "A")"""

PROGRAMS = {"example": EXAMPLE, "all kinds": ALL_KINDS, "other kinds": OTHER_KINDS, "fenced": FENCED, "broken": BROKEN}


def play(chunks: Iterable[str], stream: Optional[SceneStream] = None) -> tuple[SceneStream, list[dict[str, Any]]]:
    """Streams an answer and checks every message the way the HUD does."""
    stream = stream or SceneStream("story")
    scene: Optional[SceneSpawn] = None
    sent: list[dict[str, Any]] = []

    def take(messages: list[dict[str, Any]], last: bool) -> None:
        nonlocal scene
        for message in messages:
            taken = accept(json.dumps(message), onto=scene)
            assert not taken.dropped
            if scene is None:
                assert accept(message)
            assert last or "briefing" not in message
            known = {window.id: window for window in scene.windows} if scene else {}
            scene = taken.message
            for window in message.get("windows", ()):
                assert scene.window(window["id"]) != known.get(window["id"]), "sent again without a change"
            sent.append(message)

    for chunk in chunks:
        take(stream.push(chunk), False)
    take(stream.finish(), True)
    assert scene == stream.scene
    return stream, sent


def once(text: str, **options: Any) -> tuple[Optional[SceneSpawn], list[str]]:
    problems: list[str] = []
    message = to_scene(parse(text, LIBRARY, rescue=True, gaps=True), "story", problems=problems, **options)
    return accept(message).message if message else None, problems


def pieces(text: str, seed: int) -> list[str]:
    chance, out = random.Random(seed), []
    while text:
        size = chance.choice((1, 3, 10, 40, 200))
        out.append(text[:size])
        text = text[size:]
    return out


@pytest.mark.parametrize("name", PROGRAMS)
def test_letter_by_letter_ends_as_reading_it_at_once(name: str) -> None:
    text = PROGRAMS[name]
    stream, sent = play(text)
    scene, problems = once(text)
    assert stream.scene == scene
    assert stream.problems == problems
    assert len(sent) > 1, "nothing showed before the end"


@pytest.mark.parametrize("name", PROGRAMS)
def test_any_split_ends_as_reading_it_at_once(name: str) -> None:
    text = PROGRAMS[name]
    expected = once(text)
    for seed in range(25):
        stream, _ = play(pieces(text, seed))
        assert (stream.scene, stream.problems) == expected, f"seed {seed}"


@pytest.mark.parametrize("name", ["example", "all kinds", "other kinds", "fenced"])
def test_a_good_program_has_no_problems(name: str) -> None:
    scene, problems = once(PROGRAMS[name])
    assert problems == []
    assert parse(PROGRAMS[name], LIBRARY).errors == []


def test_every_component_kind_reaches_the_screen() -> None:
    first, second = once(ALL_KINDS)[0], once(OTHER_KINDS)[0]
    third = once(EXAMPLE)[0]
    from aurelia.spatial.schema import PAYLOADS
    assert {window.component for scene in (first, second, third) for window in scene.windows} == set(PAYLOADS)
    assert len(first.links) == 3 and first.links[0].relation == "NEEDS"


def test_computed_values_become_plain_numbers() -> None:
    items = once(OTHER_KINDS)[0].window("e").payload["items"]
    assert [item["value"] for item in items] == [6, 33.3]


def test_one_bad_window_does_not_stop_the_rest() -> None:
    scene, problems = once(BROKEN)
    assert [window.id for window in scene.windows] == ["good-one", "late"]
    assert [(link.from_key, link.to_window) for link in scene.links] == [("x", "good-one")]
    assert scene.briefing.beats[0].window == "good-one"
    said = "\n".join(problems)
    for part in ('Window "bars": series "x" needs one value', "Hologram", '"nobody" is used but never defined',
                 'both called "good-one"', '"nowhere"'):
        assert part in said, part


def test_the_window_after_a_bad_one_does_not_wait_for_the_end() -> None:
    stream = SceneStream("story")
    sent = stream.push('root = Scene("T", [bad, odd, good])\nbad = Window("bad", "B", Poll("", []))\nodd = Window("odd", "O", Nothing(1))\n'
                       'good = Window("good", "G", Stats([Stat("A", 1)]))\n')
    assert [window["id"] for message in sent for window in message["windows"]] == ["good"]
    assert stream.problems == []
    stream.finish()
    assert any('Window "bad"' in problem for problem in stream.problems)


def test_a_growing_window_is_sent_again_only_when_it_changed() -> None:
    stream = SceneStream("story")
    text = 'root = Scene("T", [w])\nw = Window("w", "Hosts", Table(["Host"], [["a"], ["b"], ["c"]]))\n'
    _, sent = play(text, stream)
    rows = [message["windows"][0]["payload"]["rows"] for message in sent if message.get("windows")]
    assert rows[-1] == [["a"], ["b"], ["c"]]
    assert len(rows) >= 3 and all(before != after for before, after in zip(rows, rows[1:]))
    assert stream.push("more") == [] and stream.finish() == []


def test_windows_come_in_the_order_of_the_program() -> None:
    text = ('root = Scene("T", [first, second])\nsecond = Window("second", "S", Stats([Stat("A", 1)]))\n'
            'first = Window("first", "F", Stats([Stat("A", 1)]))\n')
    stream, sent = play(text)
    assert [window.id for window in stream.scene.windows] == ["first", "second"]


def test_title_until_the_program_brings_one_and_hypothesis_before_any_window() -> None:
    stream = SceneStream("story", title="Working on it")
    sent = stream.push('root = Scene(title, [w], [], [], "It may be the cache.")\n')
    assert sent == [{"type": "SCENE_SPAWN", "storyline_id": "story", "title": "Working on it", "hypothesis": "It may be the cache."}]
    sent = stream.push('title = "Found it"\nw = Window("w", "W", Stats([Stat("A", 1)]))\n') + stream.finish()
    assert sent[-1]["title"] == "Found it" and stream.scene.windows


def test_at_most_twelve_windows() -> None:
    names = [f"w{n}" for n in range(15)]
    text = f'root = Scene("T", [{", ".join(names)}])\n' + "\n".join(f'{n} = Window("{n}", "{n}", Stats([Stat("A", 1)]))' for n in names)
    stream, _ = play(pieces(text, 1))
    assert [window.id for window in stream.scene.windows] == names[:12]
    assert sum("at most 12 windows" in problem for problem in stream.problems) == 3


def test_ids_are_made_to_fit_and_stay_apart() -> None:
    text = """root = Scene("T", [a, b, c], [k, m])
a = Window("Größe & Gewicht", "A", Steps([Step("schritt 1", "One"), Step("schritt/1", "Two")]))
b = Window("日本", "B", Tree([TreeNode("the boss", "Boss"), TreeNode("dev", "Dev", "the boss")]))
c = Window("日本語", "C", Stats([Stat("A", 1)]))
k = Link("Größe & Gewicht", "schritt/1", "日本", "the boss")
m = Link("a", "schritt 1", "c", "A")"""
    scene, problems = once(text)
    assert problems == []
    assert [window.id for window in scene.windows] == ["Gr-e-Gewicht", "id", "id-2"]
    assert [step["id"] for step in scene.windows[0].payload["steps"]] == ["schritt-1", "schritt-1-2"]
    assert scene.windows[1].payload["nodes"][1]["parent"] == "the-boss"
    assert [(link.from_key, link.to_window, link.to_key) for link in scene.links] == [
        ("schritt-1-2", "id", "the-boss"), ("schritt-1", "id-2", "A")]


def test_queries_run_once_at_the_end_with_the_hosts_tools() -> None:
    asked: list[Any] = []

    def load(args: dict[str, Any]) -> Any:
        asked.append(args)
        return {"rows": [{"host": "web-1", "cpu": 91}, {"host": "web-2", "cpu": 12}]}

    text = """root = Scene("Load", [w])
load = Query("load", {since: "1h"}, {rows: []})
w = Window("w", "Hosts", Table(["Host", "CPU"], @Each(load.rows, "r", [r.host, r.cpu]), "Busy: " + @Count(@Filter(load.rows, "cpu", ">", 50))))
"""
    stream = SceneStream("story", provider={"load": load})
    for letter in text:
        stream.push(letter)
        assert not asked
    stream.finish()
    assert asked == [{"since": "1h"}]
    assert stream.scene.windows[0].payload == {"columns": ["Host", "CPU"], "rows": [["web-1", 91], ["web-2", 12]], "caption": "Busy: 1"}
    assert stream.problems == []


def test_a_tool_that_fails_or_is_not_there_is_a_problem() -> None:
    def broken(args: dict[str, Any]) -> Any:
        raise RuntimeError("no route to host")

    text = ('root = Scene("T", [w])\nq = Query("broken", {}, {n: 7})\np = Query("__class__", {}, {n: 8})\n'
            'w = Window("w", "W", Stats([Stat("A", q.n), Stat("B", p.n)]))')
    scene, problems = once(text, provider={"broken": broken})
    assert [item["value"] for item in scene.windows[0].payload["items"]] == [7, 8]
    assert any("no route to host" in problem for problem in problems)
    assert any("__class__" in problem and "not found" in problem for problem in problems)


def test_an_edit_goes_on_from_the_first_program() -> None:
    edited = merge_statements(EXAMPLE, '```\nnext = Window("next", "Decide", Poll("Roll back?", [PollOption("y", "Yes"), PollOption("n", "No")]))\n```')
    before, after = once(EXAMPLE)[0], once(edited)[0]
    assert [window.component for window in after.windows] == ["chart_diff", "timeline", "poll"]
    assert before.windows[:2] == after.windows[:2]


def test_a_single_window_is_a_scene_and_anything_else_is_not() -> None:
    scene, problems = once('root = Window("w", "Only one", Stats([Stat("A", 1)]))')
    assert scene.title == "Only one" and problems == []
    scene, problems = once('root = Stats([Stat("A", 1)])')
    assert scene is None and problems == ["root has to be a Scene, not a Stats."]
    scene, problems = once("I would rather not.")
    assert scene is None and problems


def test_extra_fields_and_a_bad_storyline() -> None:
    message = to_scene(parse(EXAMPLE, LIBRARY), "story", phase="COMPARE", ttl_seconds=None)
    assert message["phase"] == "COMPARE" and message["ttl_seconds"] is None and accept(message)
    with pytest.raises(SceneError):
        SceneStream("not an id")
    with pytest.raises(SceneError):
        SceneStream("story", phase="LATER")
    with pytest.raises(SceneError):
        SceneStream("story", windows=[])


def test_a_scene_too_large_for_one_message_is_streamed_in_several() -> None:
    text = """root = Scene("T", [a, b])
q = Query("photo", {}, null)
a = Window("a", "A", ImageCanvas("One", q))
b = Window("b", "B", ImageCanvas("Two", q))"""
    provider = {"photo": lambda args: "data:image/png;base64," + "A" * 2_700_000}
    stream, _ = play([text], SceneStream("story", provider=provider))
    assert all(window.payload["image"] for window in stream.scene.windows)
    scene, problems = once(text, provider=provider)
    assert scene is None and problems == ["The scene is too large for one message."]


def test_a_forgotten_bracket_costs_one_window() -> None:
    text = ('root = Scene("T", [a, b])\na = Window("a", "A", Stats([Stat("A", 1)\n'
            'b = Window("b", "B", Stats([Stat("B", 2)]))\n')
    stream, _ = play(text)
    assert [window.id for window in stream.scene.windows] == ["a", "b"]
    assert any("never closed" in problem for problem in stream.problems)


def test_text_that_breaks_the_contract_is_refused_in_words() -> None:
    long = "x" * 200
    scene, problems = once(f'root = Scene("{long}", [a, b, c])\na = Window("a", "{long}", Stats([Stat("A", 1)]))\n'
                           'b = Window("b", "B", Form([FormField("password", "Password")]))\n'
                           'c = Window("c", "C", ImageCanvas("x", "https://example.com/a.png"))')
    assert scene is None
    said = "\n".join(problems)
    assert "title is longer than 160" in said and 'Window "a": title' in said
    assert "must not ask for a password" in said and 'Window "c": ' in said
