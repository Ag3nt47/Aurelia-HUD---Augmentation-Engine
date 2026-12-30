"""Which stretch of the past a sentence means."""

from datetime import datetime

import pytest

from aurelia.mind.moments import WORDS, read, said

NOW = datetime(2026, 12, 30, 15, 20)            # a Wednesday


@pytest.mark.parametrize("text, since, until", [
    ("that terminal error I had on Tuesday", "2026-12-29 00:00", "2026-12-30 00:00"),
    ("what was I reading on Wednesday", "2026-12-23 00:00", "2026-12-24 00:00"),           # never today
    ("last Friday afternoon", "2026-12-25 12:00", "2026-12-25 18:00"),
    ("the PDF I had open this morning", "2026-12-30 05:00", "2026-12-30 12:00"),
    ("this afternoon", "2026-12-30 12:00", "2026-12-30 15:20"),                             # not beyond now
    ("yesterday afternoon", "2026-12-29 12:00", "2026-12-29 18:00"),
    ("yesterday before lunch", "2026-12-29 05:00", "2026-12-29 12:45"),
    ("before lunch", "2026-12-30 05:00", "2026-12-30 12:45"),
    ("last night", "2026-12-29 18:00", "2026-12-30 04:00"),
    ("last week", "2026-12-21 00:00", "2026-12-28 00:00"),
    ("this week", "2026-12-28 00:00", "2026-12-30 15:20"),
    ("last month", "2026-11-01 00:00", "2026-12-01 00:00"),
    ("the last hour", "2026-12-30 14:20", "2026-12-30 15:20"),
    ("the last two hours", "2026-12-30 13:20", "2026-12-30 15:20"),
    ("the past 3 days", "2026-12-27 15:20", "2026-12-30 15:20"),
    ("two days ago", "2026-12-28 00:00", "2026-12-29 00:00"),
    ("the day before yesterday", "2026-12-28 00:00", "2026-12-29 00:00"),
    ("over the weekend", "2026-12-26 00:00", "2026-12-28 00:00"),
    ("on the 14th", "2026-12-14 00:00", "2026-12-15 00:00"),
    ("on the 31st", None, None),                                                            # November has none
    ("on December 3rd", "2026-12-03 00:00", "2026-12-04 00:00"),
    ("at 3pm on Monday", "2026-12-28 14:15", "2026-12-28 15:45"),
    ("around 10", "2026-12-30 09:15", "2026-12-30 10:45"),
    ("between 9 and 11", "2026-12-30 09:00", "2026-12-30 11:00"),
    ("since Monday", "2026-12-28 00:00", "2026-12-30 15:20"),
    ("this evening", None, None),                                                           # it is ahead
    ("the Tuesday market in Leeds", "2026-12-29 00:00", "2026-12-30 00:00"),
    ("version 2.4 of the manual", None, None),
    ("the lunch menu", None, None),
])
def test_the_stretch_that_is_meant(text, since, until):
    found, _ = read(text, NOW)
    if since is None:
        assert found is None
    else:
        assert found is not None and (f"{found.since:%Y-%m-%d %H:%M}", f"{found.until:%Y-%m-%d %H:%M}") == (since, until)


def test_the_time_words_are_taken_out_and_the_rest_stays():
    assert read("that terminal error I had on Tuesday?", NOW)[1] == "that terminal error I had?"
    assert read("the budget sheet from yesterday afternoon", NOW)[1] == "the budget sheet"
    assert read("tax rules", NOW) == (None, "tax rules")
    assert read("on Tuesday", NOW)[0].words == "on Tuesday" and read("before lunch", NOW)[0].words == "before lunch"


def test_the_small_hours_belong_to_the_evening_before():
    found, _ = read("tonight", datetime(2026, 12, 30, 1, 0))
    assert found.since == datetime(2026, 12, 29, 17) and found.until == datetime(2026, 12, 30, 1)


def test_how_a_moment_is_said():
    at = lambda *day: datetime(*day).timestamp()
    assert said(at(2026, 12, 30, 9, 5), NOW) == "today at 9:05" and said(at(2026, 12, 29, 14, 12), NOW) == "yesterday at 14:12"
    assert said(at(2026, 12, 25, 14, 12), NOW) == "on Friday at 14:12" and said(at(2026, 12, 3, 10, 0), NOW) == "on 3 December at 10:00"


def test_a_sentence_with_a_time_is_known_for_an_order():
    import re
    has = lambda text: re.search(WORDS, text, re.IGNORECASE) is not None
    assert has("the pdf from this morning") and has("two hours ago") and has("on tuesday") and not has("the morning star") and not has("the last article")
