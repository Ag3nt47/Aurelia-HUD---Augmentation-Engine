"""The same error for minutes, a run that failed twice, a computer flat out for long. Told from made-up terminals."""

import time

import pytest

from aurelia.mind.troubles import _commands, FlatOut, Troubles, outcomes, signature

TRACE = 'Traceback (most recent call last):\n  File "a.py", line 3, in go\n    x = 1 + ""\nTypeError: unsupported operand type(s) for +: 1 and 2\n$ '
FAIL = "$ pytest\n===== test session starts =====\nFAILED t.py::a\n===== 1 failed, 3 passed in 0.{}2s =====\n"
PASS = "$ pytest\n===== test session starts =====\n===== 4 passed in 0.{}1s =====\n"


def kinds(troubles, now):
    return [one.kind for one in troubles.now(now)]


def watch(troubles, text, start, end, where=1):
    for at in range(start, end + 1, 20):
        troubles.see(where, text, at)


def test_errors_as_programs_print_them():
    assert signature(TRACE)[0] == "TypeError"
    assert signature("src/a.ts(3,4): error TS2322: Type 'a' is not assignable")[0] == "error TS2322"
    assert signature("main.c:12:5: error: 'x' undeclared")[0] == "error" and signature("error[E0382]: borrow of moved value: `a`")[0].startswith("error")
    assert signature("java.lang.NullPointerException: x is null")[0] == "NullPointerException"


def test_code_that_only_mentions_errors_is_no_trouble():
    code = 'try:\n    go()\nexcept ValueError:\n    raise TypeError("no such thing")\nprint("BUILD FAILED")\n# error: could not compile\nclass MyError(Exception):\n    pass\n'
    assert signature(code) is None and outcomes(code) == []


def test_the_same_error_for_five_minutes():
    troubles = Troubles()
    watch(troubles, TRACE, 0, 280)
    assert kinds(troubles, 280) == []
    watch(troubles, TRACE.replace("1 and 2", "7 and 9"), 300, 320)        # only the numbers differ
    found = troubles.now(320)
    assert [one.kind for one in found] == ["error"] and found[0].name == "TypeError" and found[0].lasts >= 300


def test_another_error_starts_anew_and_a_mended_one_is_silent():
    troubles = Troubles()
    watch(troubles, TRACE, 0, 200)
    watch(troubles, TRACE.replace("TypeError", "KeyError"), 220, 320)
    assert kinds(troubles, 320) == []
    troubles = Troubles()
    watch(troubles, TRACE, 0, 300)
    troubles.see(1, "$ python a.py\nfine\n$ ", 320)
    assert kinds(troubles, 320) == []


def test_an_error_that_is_back_after_another_try_is_the_same_one():
    troubles = Troubles()
    watch(troubles, TRACE, 0, 160)
    troubles.see(1, "$ python a.py\n", 180)
    watch(troubles, TRACE, 200, 320)
    assert kinds(troubles, 320) == ["error"]


def test_what_was_not_seen_for_long_is_not_claimed():
    troubles = Troubles()
    watch(troubles, TRACE, 0, 300)
    assert kinds(troubles, 500) == []
    troubles.see(1, TRACE, 700)
    assert kinds(troubles, 700) == []


def test_two_failures_in_a_row_and_a_success_between():
    troubles = Troubles()
    troubles.see(1, FAIL.format(1), 0)
    assert kinds(troubles, 0) == []
    troubles.see(1, FAIL.format(1), 20)                                      # the same result, looked at again
    assert kinds(troubles, 20) == []
    troubles.see(1, FAIL.format(1) + FAIL.format(2), 40)
    assert kinds(troubles, 40) == ["build"]
    troubles.see(1, FAIL.format(1) + FAIL.format(2) + PASS.format(3), 60)
    assert kinds(troubles, 60) == []


def test_scrolling_back_to_a_result_is_no_new_run():
    troubles, long = Troubles(), "line of output\n" * 40
    troubles.see(1, long + FAIL.format(1), 0)
    troubles.see(1, long + "older things\n", 20)
    troubles.see(1, long + FAIL.format(1), 40)
    assert kinds(troubles, 40) == []


def test_a_screen_that_was_cleared_holds_a_new_run():
    troubles, long = Troubles(), "compiling\n" * 40
    for at, text in enumerate((long + "BUILD FAILED\n", "$ ", long + "BUILD FAILED\n")):
        troubles.see(1, text, at * 20)
    assert kinds(troubles, 40) == ["build"]


def test_one_run_that_says_it_twice_failed_once():
    text = "error: could not compile `x` due to 2 previous errors\nmake: *** [Makefile:3: all] Error 101\n$ "
    assert len(outcomes(text)) == 1
    assert [good for good, _ in outcomes("ok  \ta/b\t0.1s\nFAIL\ta/c\t0.2s\n")] == [False]


def test_many_windows_and_long_texts_stay_small_and_quick():
    troubles = Troubles()
    for where in range(50):
        troubles.see(where, TRACE + FAIL.format(where), where)
    assert len(troubles._errors) <= 6 and len(troubles._runs) <= 6
    began = time.perf_counter()
    troubles.see(1, ("=== " * 30 + "\n") * 40 + "x" * 8000 + "\n" + "a:1 " * 1000, 60)
    assert time.perf_counter() - began < 0.3


def test_secrets_are_not_held():
    assert "hunter" not in str(signature("ValueError: password=hunter22 was refused"))


def test_flat_out_for_long_and_not_for_a_spike():
    hot = FlatOut(lasts=300)
    assert not any(hot.add(99, at) for at in range(0, 298, 3)) and hot.add(99, 300)
    assert hot.add(90, 303) and not hot.add(20, 306) and not hot.add(99, 309)
    hot = FlatOut(lasts=300)
    assert not any(hot.add(99 if at % 2 else 85, at) for at in range(0, 900, 3))         # up and down is not flat out
    hot.add(99, 1000)
    assert not hot.add(99, 2000)                                                # asleep in between
    assert not FlatOut().add(None, 0)


NOTES = "\n".join(f"/src/lib/file{i}.hpp:{i}:3: note: template<class T> struct x ignored here" for i in range(6))
MAKE = ("$ make -j8\na.cpp:1:2: error: no x\nmake[2]: *** [CMakeFiles/a.dir/build.make:76: a.o] Error 1\n" + NOTES + "\n", "b.cpp:4:1: error: no y\nmake[2]: *** [CMakeFiles/b.dir/build.make:76: b.o] Error 1\n" + NOTES + "\n", "make: *** [Makefile:91: all] Error 2\n$ ")
SAYS = "\n".join(f"    thing_test.go:{i}: got 1, want 2 in the case number {i}" for i in range(6))
GO = "$ go test ./...\n--- FAIL: TestA\n" + SAYS + "\nFAIL\nFAIL\tex.com/a\t0.012s\n--- FAIL: TestB\n" + SAYS + "\nFAIL\nFAIL\tex.com/b\t0.022s\n$ "


def test_one_run_that_fails_in_many_places_failed_once():
    for text in ("".join(MAKE), GO):
        troubles = Troubles()
        troubles.see(1, "$ ", 0)
        troubles.see(1, text, 20)
        assert kinds(troubles, 20) == [] and len(outcomes(text)) == 1


def test_a_run_seen_while_it_goes_on_is_one_run():
    troubles = Troubles()
    for at, text in enumerate((MAKE[0], MAKE[0] + MAKE[1], MAKE[1], MAKE[1] + MAKE[2], MAKE[2])):      # its beginning scrolls away, too
        troubles.see(1, text, at * 20)
        assert kinds(troubles, at * 20) == []
    troubles.see(1, MAKE[2] + "make -j8\nmake: *** [Makefile:91: all] Error 2\n$ ", 120)
    assert kinds(troubles, 120) == ["build"] and troubles.now(120)[0].times == 2


def test_a_run_that_began_well_and_then_failed_counts_as_failed():
    troubles, good, bad = Troubles(), "ok  \ta/b\t0.1s\n", "FAIL\ta/c\t0.2s\n"
    troubles.see(1, "$ go test ./...\n" + good, 0)
    troubles.see(1, "$ go test ./...\n" + good + bad + "$ ", 20)
    assert kinds(troubles, 20) == []
    troubles.see(1, "$ go test ./...\n" + good + bad + "$ go test ./...\n" + bad.replace("0.2", "0.3") + "$ ", 40)
    assert kinds(troubles, 40) == ["build"]


def test_a_failed_run_of_which_only_the_good_part_is_in_sight_has_still_failed():
    troubles, fine = Troubles(), "ok  \ta/d\t0.4s\n"
    troubles.see(1, "$ go test ./...\nFAIL\ta/c\t0.2s\n" + fine + "$ ", 0)
    troubles.see(1, fine + "$ ", 20)
    troubles.see(1, fine + "$ go test ./...\nFAIL\ta/c\t0.3s\n$ ", 40)
    assert kinds(troubles, 40) == ["build"]


def test_an_error_that_later_work_left_behind_is_none():
    fixed = '$ python a.py\nTraceback (most recent call last):\n  File "a.py", line 3, in go\nTypeError: bad operand\n$ python a.py\nall fine, 12 rows written\n$ pytest\n===== 3 passed in 0.10s =====\n$ '
    troubles = Troubles()
    watch(troubles, fixed, 0, 320)
    assert kinds(troubles, 320) == [] and signature(fixed) is None
    assert signature(TRACE + "vim a.py\n$ ") is not None                    # a command that said nothing mended nothing one could see
    assert signature("panic: no such row\nFAIL\ta/b\t0.1s\nok  \ta/c\t0.1s\n") is not None       # another package of the same run


@pytest.mark.parametrize("line", ["$ make", "sam@box:~/x$ make", "(venv) sam@box:~/x (main)$ make", "[sam@box x]$ make", "PS C:\\a b> make", "C:\\x>make", "❯ make", "➜  x git:(main) ✗ make", "root@a1b2:/# make", "~/x $ make"])
def test_a_command_is_told_from_a_prompt_that_waits(line):
    assert _commands("text\n" + line) and not _commands("text\n" + line.removesuffix("make"))


@pytest.mark.parametrize("line", ["note: template<class T> struct x", "90% complete", "[ 50%] Building CXX object", "> proj@1.0 test", "# heading", "/usr/bin/ld: 50% done", "it costs $ 5 more", "==> Build"])
def test_output_is_no_command(line):
    assert not _commands(line)
