"""What the person is doing, from a few facts; what sort of thing was copied; and the one line for a prompt."""

import time

import pytest

from aurelia.mind import situation
from aurelia.mind.situation import Facts, Machine, header, kind_of_copy, looks_secret, plain_address, shape_of_copy, state_of


@pytest.mark.parametrize("facts, state", [
    (Facts("Code", "main.py - Visual Studio Code"), "working"), (Facts("WindowsTerminal", "bash"), "working"), (Facts("XTerm", "sh"), "working"), (Facts("WINWORD", "Letter - Word"), "working"),
    (Facts("chrome", "A long article - Google Chrome"), "reading"), (Facts("Acrobat", "paper.pdf"), "reading"), (Facts("chrome", "Untitled.ipynb - JupyterLab"), "working"),
    (Facts("chrome", "Lakes - YouTube - Google Chrome"), "watching"), (Facts("firefox", "x", "https://www.youtube.com/watch?v=1"), "watching"), (Facts("vlc", "film.mkv"), "watching"),
    (Facts("firefox", "Something about youtube videos - Mozilla Firefox"), "reading"), (Facts("Hades", "Hades", full=True), "playing"), (Facts("chrome", "x", full=True), "reading"), (Facts("POWERPNT", "Show", full=True), "working"),
    (Facts("Zoom", "Zoom Meeting"), "in a call"), (Facts("Code", "a.py", call=("Teams",)), "in a call"), (Facts("chrome", "Meet - abc-defg-hij - Google Chrome"), "in a call"), (Facts("chrome", "Meet the team - Example"), "reading"),
    (Facts("Code", "a.py", idle=400), "away"), (Facts("vlc", "film", idle=400), "watching"), (Facts("vlc", "film", idle=5 * 3600), "away"), (Facts("Code", "a.py", idle=float("inf")), "working"),
    (Facts("Frobnicator", "x"), ""), (Facts("", "", private=True, full=True), ""), (Facts(), "")])
def test_states(facts, state):
    assert state_of(facts, False) == state


def test_a_page_typed_into_is_written_and_not_read():
    assert state_of(Facts("chrome", "Compose - Mail"), True) == "working"


def test_a_glance_elsewhere_changes_nothing_and_a_stay_does():
    machine = Machine()
    machine.feed(Facts("Code", "a.py", idle=1), 100)
    assert (machine.now.state, machine.now.since) == ("working", 100)
    machine.feed(Facts("chrome", "News", idle=1), 103)
    assert machine.now.state == "working" and machine.now.app == "chrome"
    machine.feed(Facts("Code", "a.py", idle=1), 106)
    machine.feed(Facts("chrome", "News", idle=1), 109)
    machine.feed(Facts("chrome", "News", idle=1), 112)
    assert machine.now.state == "working"
    machine.feed(Facts("chrome", "News", idle=1), 115)
    assert (machine.now.state, machine.now.since) == ("reading", 109)


def test_a_call_and_coming_back_count_at_once():
    machine = Machine()
    machine.feed(Facts("Code", "a", idle=1), 0)
    assert machine.feed(Facts("Code", "a", idle=1, call=("Teams",)), 3).state == "in a call"
    machine.feed(Facts("Code", "a", idle=1), 6)
    machine.feed(Facts("Code", "a", idle=200), 12)
    assert machine.now.state == "away" and machine.feed(Facts("Code", "a", idle=0), 15).state == "working"


@pytest.mark.parametrize("text, kind", [
    ("https://example.org/a?b=1", "a link"), ("sam@example.org", "a mail address"), ("1,204.50 €", "a number"), ("42", "a number"),
    ('Traceback (most recent call last):\n  File "a.py", line 3, in <module>\nTypeError: bad', "a stack trace"), ("Error: x\n    at run (/a/b.js:3:4)\n    at main (/a/c.js:9:1)\n", "a stack trace"),
    ("def go(x):\n    return x", "code"), ("const a = 3;", "code"), ("TypeError: unsupported operand type(s)", "an error message"),
    ("1 Macquarie Street, Sydney", "an address"), ("We should meet and talk about the garden.", "a text"), ("", ""),
    ("password: hunter22", ""), ("ghp_abcdefghijklmnop1234", ""), ("4111 1111 1111 1111", "")])
def test_what_was_copied(text, kind):
    assert kind_of_copy(text) == kind


def test_a_bare_password_is_seen_as_a_secret_and_a_link_is_not():
    assert looks_secret("hU7!kk29x") and not looks_secret("https://example.org/A1!b") and not looks_secret("two words")


def test_the_shape_of_a_copy_needs_no_look_inside_and_a_password_manager_is_left_alone():
    assert shape_of_copy(["text/plain", "text/html"]) == "a text" and shape_of_copy(["image/png"]) == "a picture" and shape_of_copy(["text/uri-list", "text/plain"]) == "a file"
    assert shape_of_copy(["text/plain", 'application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"']) == "" == shape_of_copy(["text/plain", "x-kde-passwordManagerHint"])


def test_an_address_is_kept_without_what_can_hold_a_key():
    assert plain_address("https://me:pw@example.org/docs/a?token=abc#x") == "example.org/docs/a"
    assert "1AbC" not in plain_address("https://docs.example.org/d/1AbCdEfGhIjKlMnOpQrStUv/edit") and plain_address("file:///home/a") == "" == plain_address("https://[bad")


def test_the_header_is_one_line_of_what_there_is():
    machine = Machine()
    assert header(machine.now, 0) == ""
    machine.feed(Facts("Code", "main.py - Visual Studio Code", idle=1), 0)
    line = header(machine.now, 720, copied=("a stack trace", 700), vitals={"cpu": 99, "memory": 50}, latency=400, coming="“Standup” starts in 8 minutes", hour=2)
    assert line == "They are working with “main.py” in front (VS Code), for 12 minutes, at night; they copied a stack trace just now; the processor flat out; the network is slow; “Standup” starts in 8 minutes"
    assert "%" not in line and "\n" not in header(Machine().feed(Facts("x", "a\nb" * 200), 0), 1) and len(header(Machine().feed(Facts("x", "ab " * 200), 0), 1)) < 200


def test_a_private_window_is_only_that():
    now = Machine().feed(Facts("", "", private=True), 0)
    assert "private window" in header(now, 1) and situation.without_place(now).app == ""


@pytest.mark.parametrize("text", ["x" + "\n" * 19000 + "y z", "name\r\n" + "\r\n" * 9000 + "end x", "at a(" * 4000, "at a()\n" * 2800 + "x", "TypeError" + " " * 19000 + "x", "<a " * 6000, "1 " * 9999, "password" + "\n" * 19000 + "x"])
def test_no_copy_takes_long_to_look_at(text):
    began = time.perf_counter()
    kind_of_copy(text)
    assert time.perf_counter() - began < 0.25


def test_blank_lines_and_length_do_not_hide_what_it_is():
    assert kind_of_copy("Error: x\r\n\r\n    at run (/a/b.js:3:4)\r\n\r\n    at main (/a/c.js:9:1)\r\n") == "a stack trace"
    assert kind_of_copy("a line of a log\n" * 1100 + 'Traceback (most recent call last):\n  File "a.py", line 3\nTypeError: bad') == "a stack trace"
    assert kind_of_copy("a word or two\n" * 1000 + "password: hunter22\n" + "more of it\n" * 100) == ""
