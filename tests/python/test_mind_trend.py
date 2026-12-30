"""A warning before it is too late: where memory and the battery are going, and when they get there."""

import pytest

from aurelia.mind.trend import Trend, about


def test_a_steady_climb_has_a_rate_and_an_end_and_noise_has_none():
    climb = Trend(180, 75)
    for n in range(40):
        climb.add(3.0 * n, 60 + 0.25 * n + (0.2 if n % 2 else 0))
    assert climb.per_minute() == pytest.approx(5.0, abs=0.1)
    assert climb.minutes_to(97) == pytest.approx((97 - 69.95) / 5, abs=0.3)
    assert climb.minutes_to(20) is None                     # it goes the other way
    noise = Trend(180, 75)
    for n in range(40):
        noise.add(3.0 * n, 60 + (5 if n % 4 < 2 else 0))
    assert noise.per_minute() is None and noise.minutes_to(97) is None


def test_nothing_is_said_about_what_was_watched_too_shortly_or_with_a_gap():
    short = Trend(180, 75)
    for n in range(20):
        short.add(3.0 * n, 60 + n)
    assert short.per_minute() is None
    slept = Trend(180, 75)
    for n in range(20):
        slept.add(3.0 * n, 60 + n)
    slept.add(3000, 90)
    assert slept.per_minute() is None


def test_time_is_said_as_a_person_would():
    assert [about(m) for m in (0.4, 1.2, 6.4, 13, 28)] == ["in about 1 minute", "in about 1 minute", "in about 6 minutes", "in about 15 minutes", "in about 30 minutes"]


def test_she_warns_before_memory_is_full_and_names_the_program_and_only_once():
    pytest.importorskip("PySide6")
    from aurelia.hud.startup import Watchman
    man = Watchman(lambda: 100.0, most=lambda what: "blender holds the most, 9.2 gigabytes" if what == "memory" else "")
    said, now, held = [], 0.0, 62.0
    while held < 90:
        said += [(held, line) for line in man.look({"memory": held}, now)]
        now, held = now + 3, held + 0.25
    assert len(said) == 1 and said[0][0] < 80
    assert said[0][1].startswith("Memory is filling up. At this rate it is full in about") and said[0][1].endswith("Blender holds the most, 9.2 gigabytes.")
    for _ in range(200):                                    # steady at a high level is no climb
        now += 3
        assert man.look({"memory": 80 + (_ % 2) * 0.3}, now) == []


def test_the_battery_going_fast_is_said_and_a_slow_one_or_a_charging_one_is_not():
    pytest.importorskip("PySide6")
    from aurelia.hud.startup import Watchman

    def over(minutes, a_minute, start=70.0, charging=0.0):
        man, said = Watchman(lambda: 100.0, most=lambda what: ""), []
        for n in range(int(minutes * 20)):
            level = float(int(start - a_minute * n / 20))
            if level < 20:
                break
            said += man.look({"battery": level, "charging": charging}, 3.0 * n)
        return said
    assert len(fast := over(30, 1.5)) == 1 and fast[0].startswith("The battery is going fast. At this rate it is empty in about")
    assert over(30, 0.3) == [] and over(30, 1.5, charging=1.0) == []
