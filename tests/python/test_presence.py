"""Back at the computer in the morning: greeted once, quietly, and not at all when typing begins."""

from datetime import datetime, timedelta, timezone

import pytest

from aurelia.mind.presence import GONE_S, Presence, greeting
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

EIGHT = datetime(2026, 3, 4, 8, 0, tzinfo=timezone.utc)


def run(who, looks, start=EIGHT, begin=1000.0):
    """``looks``: (seconds on, idle, pointer). Gives what each gave."""
    out, at = [], 0.0
    for on, idle, pointer in looks:
        at += on
        out.append(who.look(begin + at, idle, start + timedelta(seconds=at), pointer))
    return out


BACK = [(3, GONE_S + 1, True), (3, 0.5, True)]
SETTLED = [(1, 0.3, True)] * 8


def test_greeted_once_after_a_quiet_while():
    who = Presence()
    given = run(who, BACK + SETTLED)
    assert given[1] == "settling" and given.count("greet") == 1 and who.greeted == EIGHT.date()
    assert "greet" not in run(who, BACK + SETTLED, EIGHT + timedelta(hours=2), 9000)
    assert "greet" in run(who, BACK + SETTLED, EIGHT + timedelta(days=1), 90000)


def test_who_types_at_once_is_left_alone_for_the_day():
    who = Presence()
    assert "greet" not in run(who, BACK + [(0.5, 0.1, False)] * 20) and who.greeted == EIGHT.date()
    assert "greet" not in run(who, BACK + SETTLED, EIGHT + timedelta(hours=2), 9000)


def test_one_key_to_wake_the_screen_is_no_typing():
    assert "greet" in run(Presence(), [(3, GONE_S + 1, True), (3, 0.5, False), (0.5, 0.2, False)] + SETTLED)


@pytest.mark.parametrize("hour", [3, 13, 22])
def test_only_in_the_morning(hour):
    assert not any(run(Presence(), BACK + SETTLED, EIGHT.replace(hour=hour)))


def test_a_short_break_is_nothing_and_sleep_is_being_away():
    assert not any(run(Presence(), [(3, 600, True), (3, 0.5, True)] + SETTLED))
    assert "greet" in run(Presence(), [(3, 5, True), (8 * 3600, 0.5, True)] + SETTLED, EIGHT - timedelta(hours=8))


def test_the_words():
    assert greeting("", 0) == "Good morning." and greeting("Dentist at 10:00", 1) == "Good morning. One thing today: Dentist at 10:00."
    assert len(greeting("Call with the bank at 9:30", 3).split()) <= 14


class Person:
    resting = 5.0

    def idle(self):
        return self.resting


@pytest.fixture
def morning(app, helper, monkeypatch):
    mine = helper.features["presence"]
    mine.person = Person()
    mine.now = lambda: EIGHT
    at = [1000.0]
    mine.clock = lambda: at[0]
    helper.features.start()
    helper._spoken_at = -999.0
    noted = []
    monkeypatch.setattr(mine, "note", lambda sentence, tag="", offer=None: noted.append(sentence))

    def back(idle=0.4, pointer=True):
        import time
        mine.person.resting = GONE_S + 5
        helper.features.tick(bool(helper.ignoring or helper._away))
        mine.person.resting = idle
        for _ in range(12):
            helper._stirred = time.monotonic() if pointer else -999.0
            at[0] += 1
            mine._look() if mine._soon.isActive() else helper.features.tick(bool(helper.ignoring or helper._away))
    mine.back, mine.noted = back, noted
    return mine


def test_a_line_and_a_window_and_not_a_word(helper, morning, tmp_path):
    said = len(helper.said)
    helper._missed.append("The build went through")
    morning.back()
    assert morning.noted == ["Good morning."] and "aurelia-presence" in helper.manager.stories and len(helper.said) == said
    assert (tmp_path / "greeted").read_text() == "2026-03-04" and not morning._soon.isActive()
    morning.back()
    assert len(morning.noted) == 1


def test_typing_or_an_unknown_desktop_or_switched_off_gives_nothing(helper, morning):
    morning.back(idle=float("inf"))
    assert morning.noted == [] and not morning._soon.isActive()
    morning.back(idle=0.1, pointer=False)
    assert morning.noted == [] and "aurelia-presence" not in helper.manager.stories


def test_quiet_states_hold(helper, morning):
    helper.ignore_screen(True)
    morning.back()
    helper.ignore_screen(False)
    morning.person.resting, at = 0.4, morning.clock() + 3 * 3600
    morning.clock = lambda: at                  # a long film, watched from the chair, is not being away
    helper.features.tick(False)
    assert morning.noted == [] and not morning._soon.isActive()


def test_when_asked_the_window_comes_at_any_time(helper, morning):
    assert morning.obey(type("O", (), {"name": "brief", "text": ""})(), True) and "aurelia-presence" in helper.manager.stories


def test_with_nothing_to_tell_the_line_is_enough(helper, morning):
    morning.back()
    assert morning.noted == ["Good morning."] and "aurelia-presence" not in helper.manager.stories
    morning._window()                           # asked for, it says so
    assert "Nothing on your schedule" in str([f.spec for f in helper.manager.stories["aurelia-presence"].frames.values()])
