"""When she falls over she comes back, and what happened is written down."""

import os
import sys

import pytest

from aurelia import keeper


class Runs:
    """Each run ends as the next of these says: how, what she wrote, and how long it took."""

    def __init__(self, *ends):
        self.ends, self.seen, self.time, self.told = list(ends), [], 0.0, []

    def start(self, argv, env, out):
        code, words, took = self.ends.pop(0)
        self.seen.append(dict(env))
        out.write(words.encode())
        self.time += took
        return code

    def keep(self, home):
        return keeper.keep(["--x"], home, start=self.start, now=lambda: self.time, tell=self.told.append)


CRASH = (0xC0000005 - (1 << 32), "Windows fatal exception: access violation\n  in follow.py\n", 40.0)       # as Python gives it


@pytest.fixture(autouse=True)
def plain(monkeypatch):
    monkeypatch.delenv(keeper.RECEIPT, raising=False)


def test_told_to_quit_she_stays_away(tmp_path):
    runs = Runs((0, "", 60))
    assert runs.keep(tmp_path) == 0
    assert len(runs.seen) == 1 and not (tmp_path / "crashes").exists()


def test_after_a_crash_she_is_back_and_knows(tmp_path):
    runs = Runs(CRASH, (0, "", 60))
    assert runs.keep(tmp_path) == 0
    assert keeper.FELL not in runs.seen[0]
    note = runs.seen[1][keeper.FELL]
    text = open(note, encoding="utf-8").read()
    assert "memory that was not its own" in text and "0xC0000005" in text and "in follow.py" in text
    assert "access violation" in (tmp_path / "run-before.log").read_text()


def test_three_times_in_a_short_while_is_enough(tmp_path):
    runs = Runs(CRASH, CRASH, CRASH)
    assert runs.keep(tmp_path) != 0
    assert len(runs.seen) == 3 and "crashes" in runs.told[0]


def test_now_and_then_is_not_too_often(tmp_path):
    runs = Runs(*[(CRASH[0], CRASH[1], 400.0)] * 5, (0, "", 1))
    assert runs.keep(tmp_path) == 0 and not runs.told


@pytest.mark.parametrize("code, words, fell", [
    (0, "", False), (2, "unknown option", False), (0xC000013A, "", False),              # quit, wrong words, its window was closed
    (1, "", False), (1, "Traceback (most recent call last):\n", True),                  # ended in the Task Manager, or an error
    (0xC0000409, "", True), (-1073741819, "", True)])
def test_what_counts_as_falling_over(code, words, fell):
    assert keeper.fell(code, words) is fell


def test_a_new_version_that_does_not_come_up_is_left_to_the_update(tmp_path, monkeypatch):
    monkeypatch.setenv(keeper.RECEIPT, str(tmp_path / "receipt"))
    runs = Runs((1, "Traceback: no such module", 2.0))
    assert runs.keep(tmp_path) == 1 and len(runs.seen) == 1
    # One that did come up and falls over later is started again, and is no update any more.
    (tmp_path / "receipt").write_text("running")
    runs = Runs(CRASH, (0, "", 60))
    assert runs.keep(tmp_path) == 0
    assert keeper.RECEIPT in runs.seen[0] and keeper.RECEIPT not in runs.seen[1]


def test_only_the_last_ten_are_kept(tmp_path):
    for number in range(14):
        (tmp_path / "crashes").mkdir(exist_ok=True)
        (tmp_path / "crashes" / f"2020-01-{number + 1:02}.txt").write_text("old")
    keeper.note(tmp_path, 1, 3, "x")
    assert len(list((tmp_path / "crashes").glob("*.txt"))) == keeper.KEEP


def test_an_update_starts_her_the_way_she_was_started(monkeypatch):
    from aurelia.hud.update import again
    monkeypatch.setattr(sys, "argv", ["x", "--assistant", "--profile", "lite"])
    module, words = ("aurelia.keeper", ["--profile", "lite"]) if sys.platform == "win32" else ("aurelia.spatial", ["--assistant", "--profile", "lite"])
    assert again() == [sys.executable, "-m", module, *words]
    assert os.path.exists(sys.executable)


def test_only_the_thread_it_happened_in_is_written_down():
    """Writing down every thread's stack at a Windows exception that is no fault was what made her fall over."""
    import subprocess
    import sys

    from aurelia import keeper
    seen = []

    class Ran:
        def wait(self):
            return 0
    real, keeper.subprocess.Popen = keeper.subprocess.Popen, lambda argv, **more: seen.append(argv) or Ran()
    try:
        keeper._start(["--mute"], {}, None)
    finally:
        keeper.subprocess.Popen = real
    assert "faulthandler" not in seen[0] and seen[0][1:4] == ["-m", "aurelia.spatial", "--assistant"]
    out = subprocess.run([sys.executable, "-c", "import faulthandler; from aurelia import faults; faults.watch(); print(faulthandler.is_enabled())"], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "True", out.stderr
