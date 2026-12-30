"""What is usual on this computer, and what is out of the ordinary: learned first, told only when it lasts, and once."""

import json
from datetime import datetime, timedelta

from aurelia.mind.habits import DAYS_KEPT, NAMES_KEPT, Habits, Lasting
from aurelia.mind.unusual import Unusual
from aurelia.sense.programs import Program

DAY = datetime(2026, 3, 2, 14, 0)
GB = 1e9


def taught(path=None, days=5, **values):
    """Habits after so many days at this hour; a little different each day."""
    habits = Habits(path)
    for day in range(days):
        for n in range(30):
            at = DAY - timedelta(days=days - day) + timedelta(seconds=60 * n)
            for name, value in values.items():
                parts = 4 if "_of_" in name else 24
                habits.add(name.replace("_of_", " of "), value * (1 + 0.02 * (day % 3 - 1)), at, parts)
    habits.save()
    return habits


class Walk:
    """Programs as a table that is new at every look."""
    def __init__(self, **table):
        self.table = {name: Program(name, held * GB, cores, [n + 100]) for n, (name, (held, cores)) in enumerate(table.items())}
        self.system = type("S", (), {"virtual_memory": staticmethod(lambda: type("M", (), {"total": 16 * GB})())})

    def step(self):
        return True

    def busiest_disk(self):
        return "backup", 90e6


def run(unusual, seconds, vitals, start=0.0, disk=None, elsewhere=(), every=6.0):
    told, now = [], start
    while now < start + seconds:
        told += [(now, one) for one in unusual.look(now, (DAY + timedelta(seconds=now)).timestamp(), dict(vitals), disk * now if disk is not None else None, elsewhere)]
        now += every
    return told


def test_nothing_is_usual_before_three_days_and_one_odd_day_does_not_change_it():
    assert taught(days=2, memory=40).usual("memory", DAY) is None
    habits = taught(days=7, memory=40)
    for n in range(30):
        habits.add("memory", 95, DAY + timedelta(seconds=n))
    habits.save()
    usual = habits.usual("memory", DAY)
    assert 39 <= usual.middle <= 41 and usual.spread < 3 and usual.days == 8


def test_an_hour_without_days_of_its_own_goes_by_the_day():
    habits = taught(memory=40)
    assert habits.usual("memory", DAY.replace(hour=15)).middle == habits.usual("memory", DAY.replace(hour=3)).middle
    assert habits.usual("never seen", DAY) is None


def test_the_file_comes_back_stays_small_and_a_broken_one_is_learned_anew(tmp_path):
    path = tmp_path / "usual.json"
    habits = Habits(path)
    for day in range(40):
        for n in range(20):
            habits.add("memory", 40, DAY + timedelta(days=day, seconds=n))
        for name in range(NAMES_KEPT + 20):
            for n in range(20):
                habits.add(f"memory of p{name}", 1.234567, DAY + timedelta(days=day, seconds=n), 4)
    habits.save()
    again = Habits(path)
    assert len(again._kept) == NAMES_KEPT and all(len(days) <= DAYS_KEPT for parts in again._kept.values() for days in parts.values())
    assert path.stat().st_size < 60_000 and again.usual("memory", DAY + timedelta(days=39)).middle == 40
    known = [name for name in range(NAMES_KEPT + 20) if again.usual(f"memory of p{name}", DAY + timedelta(days=39), 4)]
    assert len(known) > NAMES_KEPT // 2                         # too many programs at once do not push each other out for good
    path.write_text('{"usual": {"memory": [1, 2]}}')
    assert Habits(path).usual("memory", DAY) is None
    again.forget()
    assert not path.exists() and again.days() == 0


def test_saving_in_the_middle_of_an_hour_loses_nothing_and_counts_it_as_one_day(tmp_path):
    habits = Habits(tmp_path / "usual.json")
    for piece in range(3):
        for n in range(12):                                     # too few for a word of their own, together enough
            habits.add("memory", 40, DAY + timedelta(minutes=piece * 10, seconds=n))
        habits.save()
    habits.save()
    kept = json.loads((tmp_path / "usual.json").read_text())["usual"]["memory"]["14"]
    assert len(kept) == 1 and kept[0][1] == 40


def test_lasting_tells_once_and_again_only_after_it_was_well():
    lasting = Lasting(60)
    assert [t for t in range(0, 300, 10) if lasting.look("x", True, t)] == [60]
    assert not any(lasting.look("x", t % 20 == 0, t) for t in range(300, 340, 10))  # a short dip is not well again
    assert not any(lasting.look("x", False, t) for t in range(340, 420, 10)) and not lasting.told
    assert [t for t in range(420, 600, 10) if lasting.look("x", True, t)] == [480]
    gap = Lasting(60)
    gap.look("y", True, 0)
    assert not gap.look("y", True, 5000)                        # she did not watch in between, so it is not known to have lasted


def test_memory_fuller_than_usual_names_the_program_that_grew_and_offers_a_closer_look():
    habits = taught(memory=40, memory_of_chrome=2.0, memory_of_blender=5.0)
    unusual = Unusual(habits, Walk(chrome=(9.0, 0), blender=(5.2, 0)))
    told = run(unusual, 900, {"memory": 82})
    assert len(told) == 1 and told[0][0] >= 300
    finding = told[0][1]
    assert finding.what == "Memory is much fuller than usual at this hour: Chrome holds most of it, 9.0 gigabytes, usually 2.0 gigabytes."
    assert finding.step == ("details", "chrome") and finding.ask.endswith("processes?") and finding.raised and "%" not in finding.what
    assert unusual.active >= {"memory"}
    run(unusual, 900, {"memory": 41}, 906)
    assert "memory" not in unusual.active


def test_docker_gets_its_containers_offered_only_where_docker_can_be_asked():
    walk = Walk(vmmemWSL=(12.0, 0))
    for there, step in ((True, ("containers", "")), (False, ("details", "vmmemWSL"))):
        told = run(Unusual(taught(memory=40), walk, containers=lambda there=there: there), 400, {"memory": 85})
        assert told[0][1].step == step and "The Linux machine inside Windows holds most of it" in told[0][1].what


def test_a_burst_the_first_days_and_what_the_watchman_said_are_not_told():
    assert run(Unusual(taught(memory=40), Walk()), 200, {"memory": 90}) == []
    assert run(Unusual(taught(days=2, memory=40), Walk()), 900, {"memory": 90}) == []
    assert run(Unusual(taught(memory=40), Walk()), 900, {"memory": 90}, elsewhere=("memory",)) == []
    assert run(Unusual(taught(memory=20), Walk()), 900, {"memory": 45}) == []       # more than usual, but there is room


def test_a_busy_disk_names_who_and_a_normal_one_is_silent():
    told = run(Unusual(taught(disk=2.0), Walk()), 400, {}, disk=120e6)
    assert len(told) == 1 and "Backup reads and writes the most" in told[0][1].what and ("Read and written", "120 MB a second") in told[0][1].evidence
    assert run(Unusual(taught(disk=100.0), Walk()), 400, {}, disk=120e6) == []


def test_a_battery_that_goes_faster_than_it_does():
    unusual, told = Unusual(taught(drain=10.0), Walk(game=(1.0, 3.5))), []
    for n in range(400):
        now = 6.0 * n
        told += unusual.look(now, (DAY + timedelta(seconds=now)).timestamp(), {"battery": float(int(90 - now / 3600 * 40)), "charging": 0.0})
    assert len(told) == 1 and "faster than it usually does. Game works the hardest" in told[0].what
    unusual.look(now + 6, DAY.timestamp(), {"battery": 80.0, "charging": 1.0})
    assert "drain" not in unusual.now and not unusual.active         # it charges: over at once


def test_what_can_no_longer_be_read_is_over_after_a_while():
    unusual = Unusual(taught(vram=20), Walk(trainer=(1, 0)), lambda: [(100, int(5 * GB))])
    assert run(unusual, 400, {"vram": 90}) and unusual.active == {"vram"}
    run(unusual, 60, {}, 400)
    assert unusual.active == {"vram"}                               # one reading missed says nothing
    run(unusual, 400, {}, 460)
    assert not unusual.active


def test_the_graphics_card_says_who_only_where_the_driver_does():
    habits = taught(vram=20)
    assert "Trainer holds 5.0 gigabytes" in run(Unusual(habits, Walk(trainer=(1, 0)), lambda: [(100, int(5 * GB)), (4, 7)]), 400, {"vram": 90})[0][1].what
    blind = run(Unusual(habits, Walk(trainer=(1, 0)), lambda: [(100, None)]), 400, {"vram": 90})[0][1]
    assert blind.what.endswith("than usual at this hour.") and ("On the card", "trainer") in blind.evidence and "driver does not say" in blind.unknown


def test_a_program_that_works_or_grows_as_it_never_does():
    habits = taught(work_of_indexer=0.02, memory_of_indexer=0.4, memory_of_leaky=1.0, work_of_leaky=0.1)
    unusual = Unusual(habits, Walk(indexer=(0.4, 3.0), leaky=(6.0, 0.1), stranger=(0.2, 4.0)))
    told = [one for _, one in run(unusual, 1500, {"memory": 70}, every=30)]
    assert sorted(one.key for one in told) == ["memory of leaky", "work of indexer"]     # a program she does not know has no habit to be held against
    assert "Leaky holds 6.0 gigabytes of memory, usually 1.0 gigabytes" in " ".join(one.what for one in told)
    unusual.programs.table = {}
    run(unusual, 60, {"memory": 70}, 1530)
    assert not unusual.active                                   # closed: it is over
