"""Whether she may interrupt: what is dropped, what waits, what is shown and what is said; and what she learns from the answers."""

import json
from datetime import date

from aurelia.mind.gate import ALOUD, APART_S, DROP, LINE, PER_HOUR, WAIT, Candidate, Gate, Moment

HERE = Moment("working")


def one(subject="error:TypeError", **more):
    return Candidate(subject, "The same TypeError has been up for a while. Shall I look into it?", "it had been there for five minutes", **{"relevance": 0.8, "urgency": 0.4, "confidence": 0.85, **more})


def test_a_finding_worth_a_line_comes_once_and_not_again_for_a_while():
    gate = Gate()
    assert gate.decide(one(), HERE, 0).what == LINE
    assert gate.decide(one(), HERE, 3).what == DROP and gate.decide(one(), HERE, 3500).what == DROP
    assert gate.decide(one(), HERE, 3601).what == LINE


def test_what_is_unsure_or_of_no_matter_is_dropped():
    gate = Gate()
    assert gate.decide(one(confidence=0.5, urgency=1.0), HERE, 0).what == DROP
    assert gate.decide(one(relevance=0.2, urgency=0.1), HERE, 0).what == DROP


def test_it_waits_while_they_type_talk_or_are_away_and_comes_after():
    gate = Gate()
    for moment, because in ((Moment("working", typing=True), "typing"), (Moment("in a call", call=True), "call"), (Moment("away"), "away"), (Moment("working", engaged=True), "talking"),
                            (Moment("watching"), "watching"), (Moment("working", quiet=True), "left alone")):
        verdict = gate.decide(one(), moment, 0)
        assert verdict.what == WAIT and because in verdict.because
    assert gate.decide(one(), HERE, 3).what == LINE


def test_only_what_is_urgent_is_said_aloud_and_never_into_a_call_or_the_quiet():
    urgent = one("meeting:1", urgency=0.95, confidence=0.95)
    assert Gate().decide(one(urgency=0.85), HERE, 0).what == LINE
    assert Gate().decide(urgent, Moment("working", typing=True), 0).what == ALOUD
    assert Gate().decide(urgent, Moment("in a call", call=True), 0).what == LINE
    assert Gate().decide(urgent, Moment(quiet=True), 0).what == WAIT
    assert Gate().decide(one(urgency=1.0, confidence=0.7), HERE, 0).what != ALOUD      # a guess is not shouted


def test_there_is_a_budget_for_the_hour_and_room_between_two():
    gate, at, told = Gate(), 0.0, 0
    assert gate.decide(one("a:1"), HERE, 0).what == LINE and gate.decide(one("a:2"), HERE, 10).what == WAIT
    for number in range(600):
        at = 10 + number * 5
        told += gate.decide(one(f"b:{number}"), HERE, at).what == LINE
    assert told == PER_HOUR - 1 and at < 3600
    assert "enough" in gate.decide(one("c:1"), HERE, at).because
    assert gate.decide(one("c:2", urgency=0.95), HERE, at).what == ALOUD       # what cannot wait passes
    assert gate.decide(one("c:3"), HERE, at + 3600 + APART_S).what == LINE


def test_not_now_holds_for_the_day_and_for_that_kind_only(tmp_path):
    day = [date(2026, 3, 2)]
    gate = Gate(tmp_path / "x.json", today=lambda: day[0])
    gate.waved_off("error")
    assert "waved" in gate.decide(one("error:other"), HERE, 0).because
    assert gate.decide(one("build:1", relevance=0.9), HERE, 0).what == LINE
    assert gate.decide(one("error:urgent", urgency=0.95), HERE, 0).what == ALOUD
    assert Gate(tmp_path / "x.json", today=lambda: day[0]).is_off("error")               # also after a restart
    day[0] = date(2026, 3, 3)
    assert not gate.is_off("error") and gate.decide(one("error:next"), HERE, 9999).what == LINE


def test_waved_off_time_and_again_it_has_to_be_worth_more_and_that_fades(tmp_path):
    day = [date(2026, 3, 2)]
    gate = Gate(tmp_path / "x.json", today=lambda: day[0])
    for number in range(4):
        gate.waved_off("error")
    day[0] = date(2026, 3, 3)
    assert "worth" in gate.decide(one(), HERE, 0).because
    day[0] = date(2026, 5, 3)
    assert gate.decide(one(), HERE, 0).what == LINE
    low = gate.weight("error")
    gate.taken_up("error")
    assert gate.weight("error") > low


def test_only_numbers_and_kinds_are_kept_on_the_disk(tmp_path):
    gate = Gate(tmp_path / "x.json")
    gate.decide(one("error:my secret file"), HERE, 0)
    gate.waved_off("error")
    text = (tmp_path / "x.json").read_text()
    assert "secret" not in text and set(json.loads(text)) == {"day", "weights", "off"}


def test_a_broken_file_is_no_harm(tmp_path):
    for bad in ("{", "[]", '{"weights": {"a": "x"}}', '{"weights": 3}', '{"day": "never", "weights": {"error": 0.5}}'):
        (tmp_path / "x.json").write_text(bad)
        assert Gate(tmp_path / "x.json").decide(one(relevance=1.0, urgency=0.8), HERE, 0).what in (LINE, DROP)


def test_why_comes_from_the_record_and_says_how_it_was_told():
    gate = Gate()
    assert gate.last(now=0) is None
    gate.decide(one(), Moment("working", typing=True), 0)
    assert gate.last(now=0) is None and [e.verdict.what for e in gate.held(now=0)] == [WAIT]
    gate.decide(one(), HERE, 3)
    said = gate.why(gate.last(now=5))
    assert said.startswith("Because it had been there for five minutes.") and "silent line" in said
    assert gate.held(now=5) == [] and gate.last(now=5000) is None


def test_waiting_for_long_is_one_entry_and_the_record_is_bounded():
    gate = Gate()
    for at in range(300):
        gate.decide(one(), Moment("away"), at)
    assert len(gate.record) == 1
    for number in range(500):
        gate.decide(one(f"x:{number}"), Moment("away"), number)
    assert len(gate.record) <= 80


def test_what_other_parts_said_counts_and_can_be_asked_about():
    gate = Gate()
    gate.was_said("Memory is almost full.", "my watch noticed it", now=0)
    assert gate.decide(one(), HERE, 5).what == WAIT and "my watch noticed it" in gate.why(gate.last(now=5))
