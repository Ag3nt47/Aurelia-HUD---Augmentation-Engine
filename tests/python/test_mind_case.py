"""A made-up case, laid out: who was where and when, and what does not fit. Nobody is named a culprit."""

from aurelia.mind.case import build, clock, minutes, ways_in
from aurelia.mind.commands import understand

REPORT = """Incident report (a made-up case)

Harbour Museum, Friday evening. The silver compass was taken from its case between 22:00 and 22:20.
The glass was not broken: the case was opened with a key.
The ferry terminal is 9 km from the museum."""
STATEMENTS = """Statement of Mara Lind, curator
I locked the gallery and left the museum at 21:40. I was at the ferry terminal by 22:05 and took the 22:15 ferry.

Statement of Jonas Reed, guard
I started my round at 21:50. I saw Ivo Brandt in the car park at 21:55. The alarm did not go off.

Statement of Ivo Brandt, restorer
I left at 21:30 and went home. I was at home all evening."""
LOG = """Door log of the museum, back door
21:31  Badge 0562 (Ivo Brandt)  OUT
21:58  Badge 0562 (Ivo Brandt)  IN
22:14  Badge 0417 (Mara Lind)  OUT
22:26  Badge 0562 (Ivo Brandt)  OUT"""
SOURCES = [("Incident report", REPORT), ("Statements", STATEMENTS), ("Door log", LOG)]


def test_times_are_read_in_both_ways_of_writing():
    assert [minutes(t) for t in ("at 21:40", "9.05 pm", "by 7 am", "12 am sharp", "no time here")] == [1300, 1265, 420, 0, None] and clock(1300) == "21:40"


def test_a_statement_is_checked_against_a_record_and_against_the_way():
    found = build(SOURCES)
    assert found.people == ["Ivo Brandt", "Mara Lind", "Jonas Reed"] and found.window == (1320, 1340)
    assert [clock(e.at) for e in found.events] == sorted(clock(e.at) for e in found.events) and len(found.events) == 9
    kinds = {(c.kind, c.who) for c in found.clashes}
    assert kinds == {("back", "Ivo Brandt"), ("times", "Mara Lind"), ("places", "Mara Lind")}
    texts = " ".join(c.text for c in found.clashes)
    assert "Ivo Brandt left at 21:30, by their own account. The door log has Ivo again at 21:58 and 22:26." in texts
    assert "Mara Lind left at 21:40, by their own account. The door log says 22:14." in texts and "That is 9 minutes for a way of about 14 minutes." in texts
    assert dict(found.during)["Jonas Reed"] == "nothing places them" and dict(found.during)["Mara Lind"] == "22:14 at the museum, by Door log"
    assert dict(found.during)["Ivo Brandt"] == "inside the museum from 21:58 to 22:26, by Door log" and found.there == ["Ivo Brandt", "Mara Lind"]
    said = found.words()
    assert said[0] == "I have 9 moments from 2 sources, in one timeline. 3 things do not fit." and said[-1] == "That is where I would look next."
    assert "Between 22:00 and 22:20, the records have Ivo Brandt and Mara Lind on the spot. That alone is no proof of anything." in said and "In that time, nothing I have read places Jonas Reed." in said
    assert not any(word in " ".join(said).lower() for word in ("guilty", "culprit", "did it", "lying", "thief"))
    assert all(len(e["label"]) <= 160 and len(e["ts"]) == 5 for e in found.timeline())


def test_what_agrees_is_left_alone():
    found = build([("Statement", "Statement of Ana Ruiz\nI left the office at 18:00 and was at the station at 18:40."), ("Gate log", "Gate log of the office\n18:02  Ana Ruiz  OUT")])
    assert not found.clashes and found.words()[0].endswith("Nothing in them contradicts anything else.")
    assert build([("Note", "Buy milk and bread.")]).words()[0].startswith("I have read nothing yet with a time in it")


def test_ways_are_taken_from_what_a_text_says():
    assert ways_in("It is a 25 minutes drive from the hotel to the airport. The harbour is 4 km from the station.") == {frozenset(("hotel", "airport")): 25.0, frozenset(("harbour", "station")): 6.0}


def test_the_orders_for_it_are_understood():
    for said in ("what does not add up", "what doesn't fit", "lay out the case", "build a timeline", "who was where", "cross-check the statements"):
        assert understand(said).name == "case"


def test_what_else_was_read_today_stays_out_of_the_case():
    news = ("bbc.com", "Election night. Radomir Saicic spoke at 21:00 in Belgrade. Ivica Dacic conceded at 22:10. Marko Petrovic and Ana Jovic and Petar Ilic and Jelena Kostic "
            "and Milan Savic and Vesna Pavlovic and Dragan Lukic and Sofija Ristic and Nikola Babic and Luka Tomic were there at 23:00.")
    found = build([news, *SOURCES])
    assert "Mara Lind" in found.people and "Radomir Saicic" not in found.people and not any(e.source == "bbc.com" for e in found.events)
    assert len(found.clashes) == 3


def test_papers_read_off_a_screen_come_as_one_line_each():
    flat = [("Incident report - Harbour Museum", " ".join(REPORT.split("\n"))),
            ("Witness statements - Harbour Museum", "Statement of Mara Lind, curator. I locked the gallery and left the museum at 21:40. I was at the ferry terminal by 22:05 and took the 22:15 ferry. "
             "Statement of Jonas Reed, guard. I started my round at 21:50. I saw Ivo Brandt in the car park at 21:55. The alarm did not go off. Statement of Ivo Brandt, restorer. I left at 21:30 and went home. I was at home all evening."),
            ("Door log - Harbour Museum", "Door log of the museum, back door. 21:31 badge 0562, Ivo Brandt, out. 21:58 badge 0562, Ivo Brandt, in. 22:14 badge 0417, Mara Lind, out. 22:26 badge 0562, Ivo Brandt, out.")]
    found = build(flat)
    assert len(found.clashes) == 3 and "The door log has Ivo again" in " ".join(found.words())
