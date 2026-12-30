"""Pointing with words: which thing is meant, and where a box is in words. The screen is made up of boxes."""

import re

import pytest

from aurelia.mind.pointing import Around, Found, count_words, in_words, parse, phrase, resolve, called
from aurelia.sense.snap import Target

LEFT, RIGHT = (0, 0, 1000, 800), (1000, 0, 1000, 800)
WINDOW = (0, 0, 1000, 800)
CODE = ["import os", "def first(a):", "    return a", "def second(b):", "    x = b", "    return x", "class Third:", "    def fourth(self):", "        return 4"]


def line(text, x, y, w=200, h=20):
    return Target("line", (x, y, w, h), label=text, source="ocr")


def code(at=(10, 10)):
    return [line(text.strip(), at[0] + 10 * (len(text) - len(text.lstrip())), at[1] + 24 * n) for n, text in enumerate(CODE)]


def button(name, x, y, colour="", role="push button", kind="control", w=80, h=30):
    return Target(kind, (x, y, w, h), label=name, role=role, source="access", extra={"colour_name": colour} if colour else {})


BUTTONS = [button("Open", 10, 10), button("Save", 100, 10, "vivid blue"), button("Delete", 190, 10, "dark red"), button("Help", 100, 300)]
LINKS = [button(name, 20, 100 + 40 * n, kind="link", role="link") for n, name in enumerate(("One", "Two", "Three"))]


def find(words, things, **around):
    around.setdefault("at", (500, 500))
    around.setdefault("screens", (LEFT,))
    around.setdefault("window", WINDOW)
    return resolve(parse(words), things, Around(**around))


@pytest.mark.parametrize("words, name", [
    ("the second link", "Two"), ("the last link", "Three"), ("the second to last link", "Two"), ("the first link from the bottom", "Three"),
    ("the red one", "Delete"), ("the blue button", "Save"), ("the button at the bottom", ""), ("the button next to save", None), ("the button to the right of save", "Delete"), ("the button left of save", "Open"),
    ("the button below save", "Help"), ("the link below the second link", "Three"),
])
def test_the_one_thing_that_is_meant(words, name):
    found = find(words, BUTTONS + LINKS)
    if name is None:                            # one on either side, as far away: a guess, and told as one
        assert found.target.label in ("Open", "Delete") and not found.sure and found.why
    elif name == "":
        assert found.target is None and "at the bottom" in found.why
    else:
        assert found.target is not None and found.target.label == name and found.sure, found


def test_from_the_side_is_along_one_row():
    on = find("the second button from the right", BUTTONS, at=(500, 25))
    assert on.target.label == "Save" and on.sure
    off = find("the third button from the right", BUTTONS)
    assert off.target.label == "Open" and not off.sure and off.why


def test_functions_are_found_in_what_is_written_there():
    found = find("the second function down", code())
    assert found.target.label == "def second(b):" and called(found.target) == "second"
    assert found.target.rect[1] == 10 + 24 * 3 and found.target.rect[3] == 24 * 2 + 20       # with its body, and not into the class
    assert find("the last function", code()).target.label.startswith("def fourth")
    assert find("the first class", code()).target.label == "class Third:"
    assert find("the fifth function", code()).why == "I see only 3 functions in this window."


def test_lines_are_counted_from_the_pointer_or_from_the_top():
    assert find("two lines down", code(), at=(60, 20)).target.label == "return a"
    assert find("the line above", code(), at=(60, 20), it=code()[1]).target.label == "import os"
    assert find("the third line down", code(), at=(60, 20)).target.label == "return a"
    assert find("three lines up", code(), at=(60, 20)).target is None
    assert find("the next line", code(), at=(60, 20)).target.label == "def first(a):"


def test_rows_and_columns_are_put_together_from_their_cells():
    cells = [Target("text", (100 * c, 30 * r, 90, 25), label=f"{r}{c}", role="table cell", source="access") for r in range(3) for c in range(2)]
    last, second = find("the last row", cells), find("the second column", cells)
    assert last.target.label == "20 · 21" and last.target.rect == (0, 60, 190, 25)
    assert second.target.label == "01 · 11 · 21" and second.target.rect == (100, 0, 90, 85)
    assert find("row 2", cells).target.label == "10 · 11"


def test_the_monitor_that_is_named():
    chart = lambda name, x: Target("image", (x, 100, 300, 200), label=name, role="image", source="access")
    things = [chart("Sales chart", 100), chart("Load graph", 1200)]
    both = {"screens": (LEFT, RIGHT)}
    assert find("the chart on my right monitor", things, **both).target.label == "Load graph"
    assert find("the chart on my other screen", things, **both).target.label == "Load graph"
    assert find("the chart on my right monitor", things).why == "You have one screen, so I do not know which other you mean."
    assert "side by side" in find("the chart on my top monitor", things, **both).why
    drawn = Target("shape", (100, 100, 400, 300), source="vision")
    assert not find("the chart on the left", [drawn]).sure          # nobody says that it is a chart


def test_a_private_thing_is_not_found():
    secret = Target("control", (10, 10, 80, 30), label="Vault", role="push button", private=True)
    assert find("the first button", [secret]).target is None


def test_next_to_it_needs_an_it():
    assert find("the button next to it", BUTTONS, it=BUTTONS[3]).target is not None
    assert "Next to what" in find("the button next to it", BUTTONS).why
    assert "do not see" in find("the button next to florp", BUTTONS).why


def test_what_is_no_pointing_stays_with_her_other_orders():
    order = re.compile(phrase())
    for words in ("the save button", "the second story", "the first article", "the last page", "this", "the weather on the right", "the news", "the second city", "the line manager"):
        assert not order.fullmatch(words), words
    bare = re.compile(phrase(bare=True))
    assert not bare.fullmatch("the next tab") and not bare.fullmatch("the last one") and bare.fullmatch("the third function down")


def test_a_box_in_words():
    around = Around((500, 500), (LEFT, RIGHT), WINDOW)
    assert in_words(LINKS[2].rect, around, LINKS, "link") == "the last link, at the top left"
    assert in_words(code()[2].rect, around, code(), "line").startswith("the third line down")
    assert in_words((1800, 700, 50, 20), around) == "at the bottom right, on your right screen"
    assert count_words(Found(LINKS[0], "link", 1, 1)) == "the only link"


def test_words_and_back_again():
    around = Around((500, 500), (LEFT,), WINDOW)
    for thing in LINKS:
        words = in_words(thing.rect, around, LINKS, "link").split(",")[0]
        assert resolve(parse(words), LINKS, around).target is thing
