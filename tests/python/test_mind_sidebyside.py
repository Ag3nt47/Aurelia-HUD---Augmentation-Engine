"""The rows two texts have in common, and where their numbers differ."""

import pytest

from aurelia.mind.sidebyside import compare, number_of, rows_of, table_text


@pytest.mark.parametrize("text, value", [("1,200", 1200), ("1.200,50", 1200.5), ("1,200.50", 1200.5), ("3,5", 3.5), ("0,125", 0.125), ("12 400", 12400), ("1.234.567", 1234567), ("7", 7)])
def test_a_number_is_read_in_either_way_of_writing(text, value):
    assert number_of(text) == value


def test_rows_are_a_name_with_numbers_and_sentences_are_none():
    rows = rows_of("Budget 2026\nRent\t$1,200\nFood: 340.50\n- Travel ... (85)\nWe met 14 people who said that the rent of 1,200 was far too much for them.\n2026-12-30 12:04 started")
    assert [(r.name, r.numbers) for r in rows] == [("Rent", (1200.0,)), ("Food", (340.5,)), ("Travel", (-85.0,))]


def test_a_table_that_came_one_cell_to_a_line_is_put_together():
    rows = rows_of("Item\nPrice\nBolts\n12\nNuts\n9\nWashers\n4")
    assert [(r.name, r.numbers) for r in rows] == [("Bolts", (12.0,)), ("Nuts", (9.0,)), ("Washers", (4.0,))]


def test_what_differs_is_marked_and_comes_first():
    found = compare("Rent\t1,200\nFood\t300\nPhone\t25\nTravel\t80", "Rent    1,250\nFood    300\nTravel  80.00\nInsurance  60")
    assert found.matched == 3
    assert [(p.name, p.left, p.right, p.change) for p in found.pairs] == [
        ("Rent", "1,200", "1,250", "changed"), ("Phone", "25", None, "removed"), ("Insurance", None, "60", "added"), ("Food", "300", "300", "same"), ("Travel", "80", "80.00", "same")]
    assert found.pairs[0].by == 50


def test_only_the_columns_that_differ_are_named():
    found = compare("Region\t2024\t2025\nNorth\t10\t12\nSouth\t7\t8", "Region\t2024\t2025\nNorth\t10\t14\nSouth\t7\t8")
    assert [(p.name, p.left, p.right) for p in found.of("changed")] == [("North · 2025", "12", "14")] and len(found.of("same")) == 1


def test_names_written_a_little_differently_meet_but_numbered_ones_do_not():
    found = compare("Office supplies\t40\nRoom 1\t5", "Office supply\t45\nRoom 2\t5")
    assert [(p.name, p.change) for p in found.pairs][0] == ("Office supplies", "changed")
    assert {p.change for p in found.pairs if p.name.startswith("Room")} == {"removed", "added"}


def test_two_texts_without_rows_have_nothing_in_common():
    assert compare("A walk in the woods.", "Another walk.").pairs == []


def test_words_on_the_screen_become_lines_and_cells_again():
    text = table_text([((300, 10, 40, 16), "1,200"), ((10, 10, 40, 16), "Rent"), ((10, 40, 40, 16), "Food"), ((55, 40, 50, 16), "and drink"), ((300, 41, 40, 16), "300")])
    assert text == "Rent\t1,200\nFood and drink\t300"
    assert [r.numbers for r in rows_of(text)] == [(1200.0,), (300.0,)]
