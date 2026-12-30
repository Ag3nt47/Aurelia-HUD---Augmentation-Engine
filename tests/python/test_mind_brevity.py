"""What of a model's words is spoken, and what goes to a card."""

import time

from aurelia.mind.brain import Reply, ScriptedBrain
from aurelia.mind.brevity import Spoken, allowance
from aurelia.mind.conversation import Conversation, Sentences, speakable


def told(text, asked="is the server up?", **how):
    out = []
    spoken = Spoken(out.append, speakable, allowance(asked), **how)
    sentences = Sentences(spoken.add, raw=True)
    for word in text.split(" "):
        sentences.add(word + " ")
    sentences.end()
    spoken.end()
    return out, spoken.more


def test_two_sentences_and_the_rest_on_a_card():
    said, more = told("The server is down. Its disk is full. The log grew to 40 GB. It began at noon.")
    assert said == ["The server is down.", "Its disk is full."] and more == ["The log grew to 40 GB.", "It began at noon."]


def test_the_conclusion_comes_first_and_calmly():
    said, more = told("Great question! Let me take a look. The server is down! Let me know if you need anything else.")
    assert said == ["The server is down."] and not more


def test_a_list_is_never_read_aloud():
    said, more = told("Here are the steps:\n1. Stop the service.\n2. Clear the log.\n- Start it again.\n")
    assert said == ["It is on the card."] and more == ["Stop the service.", "Clear the log.", "Start it again."]
    said, more = told("Three files changed.\n\n| File | Lines |\n|---|---|\n| a.py | 4 |\n")
    assert said == ["Three files changed."] and "a.py, 4" in more


def test_what_limits_the_answer_and_a_question_to_them_are_not_lost():
    said, _ = told("You can delete it. It frees 40 GB. But the backup goes with it. It is old.")
    assert said[-1] == "But the backup goes with it."
    said, _ = told("There are two of them. Both are open. One is from May. Which one do you mean?")
    assert said[-1] == "Which one do you mean?"


def test_a_number_is_an_answer_and_no_list():
    assert told("14.")[0] == ["14."] and told("1.")[0] == ["1."]


def test_nothing_but_politeness_is_still_said():
    assert told("Sure.")[0] == ["Sure."]


def test_more_when_they_ask_for_more():
    text = "One is here. Two is here. Three is here. Four is here."
    assert len(told(text, "tell me more about it")[0]) == 4 and len(told(text, "read it to me")[0]) == 4
    assert allowance("explain it.\n[It reads: tell me everything]") == allowance("explain it")       # material is nobody's wish


def talk_through(replies, asked, rest=True):
    said, cards = [], []

    class Hands:
        view = done = None
        operator = type("Op", (), {"begin": lambda self: None, "stop": lambda self: None, "stopped": False})()

        def run(self, call):
            from aurelia.mind.brain import Result
            return Result(call.id, "done", True)

        def __getattr__(self, name):
            return lambda *a, **k: None

    talk = Conversation(ScriptedBrain(replies), Hands(), context=lambda text: ("", None), tell=lambda what, data: said.append((what, data)))
    if rest:
        talk.rest = lambda question, more: cards.append((question, more))
    talk.start()
    talk.hear(asked)
    end = time.monotonic() + 5
    while time.monotonic() < end and ("over", "done") not in said and not any(w == "trouble" for w, _ in said):
        time.sleep(0.01)
    talk.close()
    return [d for w, d in said if w == "say"], cards, said


def test_a_whole_answer_goes_through_it():
    said, cards, _ = talk_through([Reply("Certainly! It rains at six. Take the car. The bus is late. The tram too.")], "how do I get home?")
    assert said == ["It rains at six.", "Take the car."] and cards == [("how do I get home?", ["The bus is late.", "The tram too."])]


def test_switched_off_all_of_it_is_said():
    said, cards, _ = talk_through([Reply("It rains. Take the car. The bus is late.")], "how do I get home?", rest=False)
    assert len(said) == 3 and not cards
