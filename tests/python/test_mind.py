"""Understanding, the braid, orders, and a conversation that can be interrupted."""

import threading
import time

import pytest

from aurelia.mind.brain import Call, Reply, ScriptedBrain
from aurelia.mind.braid import Braid
from aurelia.mind.commands import called, understand
from aurelia.mind.tools import ESSENTIAL, Hands, Memory, definitions
from aurelia.mind.understanding import facts, names, subject_of


def told(text):
    return {(f.about, f.key): f.value for f in facts(text)}


def test_facts():
    assert told("Owner: Priya, Reviewer: Sam") == {("", "owner"): "Priya", ("", "reviewer"): "Sam"}
    assert told("The Falcon release moves to Friday.") == {("Falcon", "release"): "Friday"}
    assert told("Sam: the Falcon release is set for Monday.") == {("Falcon", "release"): "Monday"}
    assert told("Budget: $4,200 of $6,000 spent.")[("", "budget")] == "$4,200"


def test_names_are_not_every_capital():
    assert "Falcon" in names("The team met. The Falcon release is late.") and "The" not in names("The team met.")


@pytest.mark.parametrize("title,app,subject", [("*notes.txt (/home/x) - gedit", "gedit", "notes.txt"), ("Inbox (3) - Mozilla Firefox", "Firefox", "Inbox"), ("Plan - Q3 draft", "Writer", "Plan - Q3 draft")])
def test_subjects(title, app, subject):
    assert subject_of(title, app) == subject


def test_two_sources_that_disagree_cross():
    braid = Braid()
    braid.add("notes.txt", "The Falcon release moves to Friday.")
    made = braid.add("Inbox", "Sam: the Falcon release is set for Monday.")
    conflict = next(c for c in made if c.kind == "conflict")
    assert {conflict.left, conflict.right} == {"Friday", "Monday"}
    assert "Friday" in " ".join(braid.brief()) and "Monday" in " ".join(braid.brief())


def test_a_fact_that_changes_in_one_place_is_a_change():
    braid = Braid()
    braid.add("plan", "Budget: $4,200")
    assert [c.kind for c in braid.add("plan", "Budget: $5,000")] == ["change"]


def test_agreeing_is_not_a_conflict():
    braid = Braid()
    braid.add("a", "The Falcon release moves to Friday.")
    assert not [c for c in braid.add("b", "The Falcon release is on Friday.") if c.kind == "conflict"]


def test_what_aurelia_does_does_not_move_the_focus():
    braid = Braid()
    braid.add("notes", "Status: open")
    braid.add("What I did", "Clicked Save", kind="did")
    assert braid.threads[braid.focus].name == "notes"


def test_the_braid_is_kept_without_secrets(tmp_path):
    path = tmp_path / "b.json"
    braid = Braid(path)
    braid.add("notes", "Falcon uses sk-abc123def456ghi789jkl012mno345")
    braid.save()
    assert "sk-abc123" not in path.read_text() and [t.name for t in Braid(path).threads.values()] == ["notes"]


@pytest.mark.parametrize("text,name", [("stop", "stop"), ("Aurelia, stop!", "stop"), ("brief me", "brief"), ("look away", "away"), ("widen", "widen"), ("remember that Priya owns Falcon", "remember"), ("observer mode", "autonomy")])
def test_orders(text, name):
    assert understand(called(text)[1]).name == name


@pytest.mark.parametrize("text", ["stop the server on port 80", "what is the capital of France", "don't stop now, compare the notes with the plan"])
def test_sentences_are_not_orders(text):
    assert understand(text) is None


def test_every_tool_has_a_closed_schema():
    for tool in definitions():
        assert tool.schema["type"] == "object" and tool.schema["additionalProperties"] is False and tool.description
    assert {tool.name for tool in definitions(ESSENTIAL)} == set(ESSENTIAL)


class Nobody:
    """An operator that must not be reached."""

    def __getattr__(self, name):
        raise AssertionError(f"{name} was called")


def test_bad_tool_input_reaches_nothing(tmp_path):
    hands = Hands(Nobody(), Braid(), Memory(tmp_path / "m.md"), mark=lambda *a: None, show=lambda *a: (True, ""), consult=lambda *a: (True, ""), sees=lambda: False)
    for call in (Call("1", "click", {"view": "v1"}), Call("2", "click", {"view": "v1", "ref": "e1", "intent": "x", "approved": True}), Call("3", "no_such_tool", {})):
        assert hands.run(call).failed


def test_talking_over_it_stops_it_and_what_was_heard_is_kept(tmp_path):
    from aurelia.mind.conversation import Conversation
    started, said = threading.Event(), []

    class Slow(ScriptedBrain):
        def think(self, on_text, stop):
            if not started.is_set():
                on_text("The first sentence. ", "say")
                started.set()
                assert stop.wait(5), "nobody stopped it"
                return Reply("The first sentence. ", [], "stopped")
            on_text("As you wish.", "say")
            on_text("", "end")
            return Reply("As you wish.", [], "end")

    class Quiet:
        stopped = False
        def begin(self): pass
        def stop(self): pass
        def __getattr__(self, name): raise AssertionError(name)

    brain = Slow([])
    hands = Hands(Quiet(), Braid(), Memory(tmp_path / "m.md"), mark=lambda *a: None, show=lambda *a: (True, ""), consult=lambda *a: (True, ""), sees=lambda: False)
    talk = Conversation(brain, hands, context=lambda text: ("", None), tell=lambda what, data: said.append((what, data)))
    talk.start()
    talk.hear("tell me about Falcon")
    assert started.wait(5)
    talk.hear("no, about Kestrel")
    end = time.monotonic() + 5
    while time.monotonic() < end and ("say", "As you wish.") not in said:
        time.sleep(0.01)
    talk.close()
    assert ("say", "As you wish.") in said and "Kestrel" in str(brain.heard)


def test_what_goes_to_consilium_is_what_was_approved(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    import json
    from pathlib import Path
    from aurelia.mind.consilium import Consilium
    seen = []
    room = Consilium(tmp_path, ask_person=lambda question, whole: seen.append(whole) or True)
    assert room.consult("Which date is right?", "Notes say Friday. Mail says Monday. key sk-abc123def456ghi789jkl012mno345", "Gedit")[0]
    (file,) = (tmp_path / "outbox").glob("*.json")
    envelope = json.loads(file.read_text())
    schema = json.loads((Path(__file__).parents[2] / "wire/v1/envelope.schema.json").read_text()) if (Path(__file__).parents[2] / "wire/v1/envelope.schema.json").exists() else None
    if schema and "$ref" not in json.dumps(schema).replace('"$ref": "#', ""):
        jsonschema.Draft202012Validator(schema).validate(envelope)
    assert "Monday" in seen[0] and "sk-abc123" not in seen[0] + file.read_text()


def test_nothing_goes_to_consilium_after_a_no(tmp_path):
    from aurelia.mind.consilium import Consilium
    assert not Consilium(tmp_path, ask_person=lambda *a: False).consult("Why?", "text", "App")[0]
    assert not list(tmp_path.rglob("*.json"))


def test_the_canonical_form_matches_the_contract():
    rfc8785 = pytest.importorskip("rfc8785")
    from aurelia.mind.consilium import canonical
    value = {"b": [1, True, None, "é€😀\n\u0001"], "a": {"\ue000": 1, "😀": 2}}
    assert canonical(value) == rfc8785.dumps(value)


def test_what_stands_beside_an_address_is_still_read():
    from aurelia.mind.understanding import facts
    fact, = facts("Hotel budget: $1,200. https://example.com/budget-900")
    assert (fact.key, fact.value) == ("hotel budget", "$1,200")
    assert facts("https://example.com/budget-900") == [] and facts("Tickets: https://example.com/kyoto") == []


def test_a_name_that_only_starts_a_sentence_still_ties_two_notes_together():
    braid = Braid()
    note = "Japan notes\n\nHotel budget: $900.\nAiko books the rooms."
    braid.add("notes.txt", " ".join(note.split()), more=note)
    assert "japan notes hotel budget" not in str(braid.threads), "two lines were run into one"
    made = braid.add("trip.txt", "Hotel budget: $1,200.", more="Dinner with Aiko is in Kyoto.\nHotel budget: $1,200.")
    assert [(c.about, c.left, c.right) for c in made if c.kind == "conflict"] == [("", "$900", "$1,200")]
    # Without anything in common, two hotels are two hotels.
    assert not [c for c in braid.add("other.txt", "Hotel budget: $300.", more="Hotel budget: $300.") if c.kind == "conflict"]


def test_what_a_file_said_itself_is_not_corrected_by_a_glance_at_the_screen():
    from aurelia.mind.braid import Braid
    braid = Braid()
    braid.add("Peru notes.docx", "", more="Budget for the hostel: $350\nTrain: $62", exact=True)
    assert braid.add("Peru notes.docx", "Budget for the hostel: $35", more="Budget for the hostel: $35") == []      # a misread off the screen
    assert not [c for c in braid.notable() if c.kind in ("change", "conflict")]


def test_two_papers_that_give_different_hours_are_told_apart():
    from aurelia.mind.braid import Braid
    braid = Braid()
    braid.add("Relief convoy 14", "Departure from Krakow on 2 January at 06:00. We reach Lviv the same evening.")
    made = braid.add("Driver sheet", "The convoy leaves Krakow on 2 January at 7:30 am, with a full tank.")
    assert "Relief convoy 14 says the departure is 06:00, but Driver sheet says 07:30." in [braid.say(c) for c in made]
    assert not [c for c in braid.add("Third paper", "The convoy leaves Krakow at 07:30.") if c.kind == "conflict" and "Driver sheet" in braid.say(c)]
