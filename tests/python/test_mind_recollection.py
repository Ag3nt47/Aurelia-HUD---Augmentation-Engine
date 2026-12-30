"""What was on the screen, kept and found again: what gets in, what never does, and what is gone when it is forgotten."""

from datetime import datetime, timedelta

import pytest

from aurelia.mind import recollection
from aurelia.mind.moments import read
from aurelia.mind.recollection import Recollection, Rules, address_of, likeness, names_of

NOW = datetime(2026, 12, 30, 15, 20)            # a Wednesday
ERROR = "alex@box:~/falcon$ python run.py\nTraceback (most recent call last):\n  File \"run.py\", line 4, in <module>\nModuleNotFoundError: No module named 'pandas'\nalex@box:~/falcon$"
TIDES = "The tides of the North Sea. Spring tides come twice a month, when the Sun and the Moon pull along one line. In Bergen the range is small, and in Bristol it is among the largest there are."
BUDGET = "Falcon budget\nRent\t1,200\nFood\t300\nTravel\t80\nThe budget was checked by Maria Lopez in Bergen."


def at(days: int = 0, hour: float = 10.0) -> float:
    return (datetime(2026, 12, 30) - timedelta(days=days) + timedelta(hours=hour)).timestamp()


@pytest.fixture(params=[True, False], ids=["fts", "plain"])
def seen(tmp_path, request):
    made = Recollection(tmp_path, fts=request.param).open()
    assert made.fts == request.param
    yield made
    made.close()


def keep(seen, app, title, text, when, minutes=5.0, **more):
    return seen.add(app, title, text, when, when + minutes * 60, **more)


def filled(seen):
    keep(seen, "gnome-terminal", "alex@box: ~/falcon", ERROR, at(1, 14.2))
    keep(seen, "gnome-terminal", "alex@box: ~", "alex@box:~$ ls\nnotes.txt  photos  report.pdf\nalex@box:~$ df -h\nFilesystem  Size  Used", at(0, 9))
    keep(seen, "Firefox", "Tides - Wikipedia - Mozilla Firefox", TIDES, at(3, 20), address="https://en.wikipedia.org/wiki/Tide")
    keep(seen, "Evince", "falcon-budget.pdf", BUDGET, at(0, 9.5))
    return seen


def stretch(words):
    return read(words, NOW)[0].spans()


def test_the_terminal_error_of_tuesday_is_found_and_its_line_shown(seen):
    filled(seen)
    found = seen.find("that terminal error I had", *stretch("on Tuesday"))
    assert [page.app for page in found] == ["gnome-terminal"] and found[0].line == "ModuleNotFoundError: No module named 'pandas'"
    assert seen.find("that terminal error I had", *stretch("this morning")) == []          # there was a terminal, and no error in it


def test_what_was_read_about_a_thing_is_found_by_its_words(seen):
    filled(seen)
    page = seen.find("what was I reading about spring tides")[0]
    assert page.subject == "Tides - Wikipedia" and page.address == "https://en.wikipedia.org/wiki/Tide" and "Spring tides" in page.line
    assert seen.find("the PDF I had open", *stretch("this morning"))[0].title == "falcon-budget.pdf"


def test_a_slip_of_the_keyboard_still_finds_it_and_nonsense_finds_nothing(seen):
    filled(seen)
    assert seen.find("wikpedia")[0].app == "Firefox"
    assert seen.find("quantum chromodynamics lecture") == [] and seen.find("") == [] and seen.find("the") == []
    assert seen.find('"tides" OR * ( NEAR')[0].app == "Firefox"             # what is said is never a language of its own


def test_the_same_window_is_kept_once_and_seen_twice(seen):
    first = keep(seen, "Firefox", "Tides - Mozilla Firefox", TIDES, at(2, 10))
    assert first is not None
    assert keep(seen, "Firefox", "Tides - Mozilla Firefox", TIDES + " Next", at(2, 10.2)) is None
    assert keep(seen, "Firefox", "Tides - Mozilla Firefox", TIDES, at(0, 10)) is None
    assert seen.size()[0] == 1
    assert len(seen.find("tides", at(2, 9), at(2, 12))) == 1 and len(seen.find("tides", at(0, 9), at(0, 12))) == 1 and seen.find("tides", at(1, 0), at(1, 24)) == []


def test_a_window_that_grew_is_kept_as_it_is_now(seen):
    keep(seen, "Terminal", "build", "make all\ncompiling the first part of the program now", at(0, 10))
    keep(seen, "Terminal", "build", "make all\ncompiling the first part of the program now\nlinking everything together\nerror: undefined reference to main", at(0, 10.1))
    pages = seen.between(at(0, 9), at(0, 12))
    assert len(pages) == 1 and "undefined reference" in pages[0].text and pages[0].at == at(0, 10)
    assert keep(seen, "Terminal", "build", "a wholly other thing is going on in this window by now, see for yourself", at(0, 10.2)) is not None
    assert seen.size()[0] == 2
    assert likeness("a b c d", "e f g h") == "other"


def test_secrets_never_get_in(seen, tmp_path):
    keep(seen, "Notes", "notes", "The door code is with Sam.\npassword: hunter2horse\nkey sk-abcdefghijklmnop1234\ncard 4111 1111 1111 1111", at(0, 10), address="https://alex:pw@example.com/doc?token=s3cr3t&q=tides#part")
    page = seen.between(at(0, 9), at(0, 12))[0]
    for secret in ("hunter2horse", "abcdefghijklmnop", "4111", "s3cr3t", "alex:pw"):
        assert secret not in page.text + page.address
    assert page.address == "https://example.com/doc?q=tides"
    assert address_of("file:///home/alex/x") == "" and address_of("https://h.io/share/9f3Ab7Zk2Lm4Qx8Rt6Wv1Yn5") == "https://h.io/"
    seen.close()
    raw = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    assert b"hunter2horse" not in raw and b"s3cr3t" not in raw


def test_what_is_forgotten_is_out_of_the_file_too(seen, tmp_path):
    filled(seen)
    keep(seen, "Notes", "plan", "The zeppelin lands on the meadow behind the house at noon.", at(0, 14.5), minutes=20)
    assert seen.forget(*stretch("the last hour")) == 1
    assert seen.find("zeppelin") == [] and seen.size()[0] == 4 and seen.belongs("Falcon").pages
    assert not any(b"zeppelin" in path.read_bytes().lower() for path in tmp_path.iterdir())


def test_a_window_seen_before_and_again_keeps_the_time_before(seen):
    keep(seen, "Firefox", "Tides", TIDES, at(2, 10))
    keep(seen, "Firefox", "Tides", TIDES, at(0, 15))
    assert seen.forget(at(0, 14), at(0, 16)) == 0
    assert seen.find("tides")[0].at == at(2, 10)


def test_all_is_gone_with_the_file_and_nothing_gets_in_afterwards(seen, tmp_path):
    filled(seen)
    seen.erase()
    assert not list(tmp_path.iterdir()) and keep(seen, "Notes", "late", TIDES, at()) is None and seen.find("tides") == [] and not list(tmp_path.iterdir())


def test_it_is_bounded_by_days_and_by_size(tmp_path, monkeypatch):
    seen = Recollection(tmp_path, days=7, megabytes=1).open()
    keep(seen, "Notes", "old", TIDES, at(9))
    for n in range(260):
        keep(seen, "Notes", f"page {n}", " ".join(f"word{n}x{i}" for i in range(900)), at(1, n / 20))
    seen.tidy(at(0, 12))
    pages = seen.between(at(1, 0), at(0, 24), 1000)
    assert seen.bytes() <= 1_000_000 and seen.find("tides") == [] and 10 < len(pages) < 260
    assert any(page.title == "page 259" for page in pages) and not any(page.title == "page 0" for page in pages)       # the oldest went
    assert seen.path.stat().st_size < 1_600_000
    seen.close()


def test_a_file_that_is_broken_is_begun_anew(tmp_path):
    (tmp_path / Recollection.FILE).write_bytes(b"this is no database at all" * 200)
    seen = Recollection(tmp_path).open()
    assert seen.anew and keep(seen, "Firefox", "Tides", TIDES, at()) is not None
    seen.close()


def test_it_is_there_the_next_day(tmp_path):
    first = filled(Recollection(tmp_path).open())
    first.close()
    again = Recollection(tmp_path).open()
    assert again.find("terminal error")[0].kinds == ("terminal", "error") and again.size()[0] == 4
    assert (tmp_path / Recollection.FILE).stat().st_mode & 0o077 == 0 or not hasattr(__import__("os"), "geteuid")
    again.close()


def test_what_belongs_to_a_project(seen):
    filled(seen)
    keep(seen, "Code", "loader.py - falcon - Visual Studio Code", "import pandas\ndef load(path):\n    return pandas.read_csv(path)\n# reads prices.csv", at(1, 14.3))
    keep(seen, "Firefox", "pandas documentation", "The pandas library. Installing pandas with pip works on every system there is.", at(1, 14.35), address="https://pandas.pydata.org/docs/")
    seen.tell("Maria Lopez", "Falcon", at=at(0, 9.6))
    seen.tell("Maria Lopez", kind="person", at=at(0, 9.6))
    seen.tell("Falcon", kind="project", at=at(0, 9.6))
    found = seen.belongs("falcon?")
    assert found.kind == "project" and found.name == "Falcon" and found.told == [("Maria Lopez", "person")]
    assert {"loader.py", "falcon-budget.pdf"} <= {name for name, _ in found.ties["file"]} and ("Bergen", 1) in found.ties["place"]
    assert any(name.startswith("pandas.pydata") for name, _ in found.ties.get("site", []))      # looked at in between, though it names no Falcon
    assert "person" not in found.ties and {page.app for page in found.pages} >= {"Evince", "Code"}
    assert not seen.belongs("the zeppelin works")


def test_nobody_is_made_a_person_by_guessing(seen):
    kinds = {kind for kind, _ in names_of("Firefox", "Team", "", "", "Maria Lopez wrote to John Carter that the plan holds. John Carter agreed with Maria Lopez.")}
    assert "person" not in kinds and "name" in kinds


def test_the_rules_outlive_what_is_forgotten(tmp_path):
    rules = Rules(tmp_path / "rules.json")
    rules.days, rules.never = 7, ["thunderbird", "example.com"]
    rules.save()
    again = Rules(tmp_path / "rules.json")
    assert again.days == 7 and again.spares("Thunderbird", "Inbox", "") and again.spares("Firefox", "x", "https://mail.example.com/a") and not again.spares("Firefox", "x", "https://notexample.com/")
    (tmp_path / "rules.json").write_text("[1, 2")
    assert Rules(tmp_path / "rules.json").days == recollection.DAYS


def test_a_question_is_quick_with_a_month_in_it(tmp_path):
    import time
    seen = Recollection(tmp_path).open()
    text = TIDES * 8
    for n in range(300):
        keep(seen, "Firefox", f"Page {n}", f"{text} number{n} " + " ".join(f"w{n}q{i}" for i in range(400)), at(1, n / 20))
    began = time.perf_counter()
    assert seen.find("number277 tides")[0].title == "Page 277"
    assert time.perf_counter() - began < 1.5
    seen.close()
