"""What of a model's words is spoken, and what goes to a card."""

import time

import pytest

from aurelia.mind.brain import Reply, ScriptedBrain
from aurelia.mind.brevity import Spoken, allowance
from aurelia.mind.conversation import Conversation, Sentences, speakable


def told(text, asked="is the server up?", **how):
    out = []
    spoken = Spoken(out.append, speakable, allowance(asked), asked=asked, **how)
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


@pytest.mark.parametrize("asked, text, said", [
    ("Can I delete this folder?", "Feel free to delete it.", ["Feel free to delete it."]),
    ("Can I delete this folder?", "Feel free to delete it, nothing uses it any more.", ["Feel free to delete it, nothing uses it any more."]),
    ("Is the leak on the left or right?", "Right. The left valve is dry.", ["Right.", "The left valve is dry."]),
    ("Which button, OK or cancel?", "OK. Cancel throws your work away.", ["OK.", "Cancel throws your work away."]),
    ("Is that a problem?", "No problem. It heals by itself. Nothing is lost.", ["No problem.", "It heals by itself.", "Nothing is lost."]),
    ("What is wrong with the plan?", "Let's start with the budget, which is 4,000 euros short. The dates are fine too.", ["Let's start with the budget, which is 4,000 euros short.", "The dates are fine too."]),
    ("Can I run it?", "Yes. Don't hesitate to pull the plug if it smokes.", ["Yes.", "Don't hesitate to pull the plug if it smokes."]),
    ("What now?", "Let me know if the pump stops; then close valve 3 at once.", ["Let me know if the pump stops; then close valve 3 at once."]),
    ("Are there others?", "Anything else you need is in the red folder.", ["Anything else you need is in the red folder."]),
    ("What did she write?", "I hope this helps you get the 500 euros back by Friday.", ["I hope this helps you get the 500 euros back by Friday."]),
    ("What happens next?", "I will see that the build restarts at nine. Then the tests run.", ["I will see that the build restarts at nine.", "Then the tests run."]),
    ("Can you open it?", "As an AI, I can't open the door but the key is under the mat. Look there.", ["As an AI, I can't open the door but the key is under the mat.", "Look there."]),
    ("Go on with it?", "Do you want me to continue with the deletion?", ["Do you want me to continue with the deletion?"])])
def test_what_only_looks_like_politeness_is_said(asked, text, said):
    assert told(text, asked)[0] == said


@pytest.mark.parametrize("polite", ["Sure!", "Let me check.", "Let me take a quick look at that for you.", "Certainly.", "I'd be happy to help with that.", "Here is a short summary of the page."])
def test_a_politeness_in_front_is_left_out(polite):
    assert told(f"{polite} It rains at six.", "how do I get home?") == (["It rains at six."], [])


@pytest.mark.parametrize("polite", ["Let me know if you have any other questions!", "Feel free to ask if you need anything else.", "Feel free to reach out.", "I hope this helps!", "Is there anything else I can help you with?", "Would you like me to explain any of this?",
                                    "Don't hesitate to ask me anything.", "If you need more details, just let me know.", "Happy to help with anything else.", "Anything else?"])
def test_a_politeness_at_the_end_is_left_out_and_said_when_it_is_all_there_is(polite):
    assert told(f"It rains at six. {polite}", "how do I get home?") == (["It rains at six."], [])
    assert len(told(polite, "how do I get home?")[0]) == 1
    assert told(polite, "how do I get home?", already=True)[0] == []


def test_a_whole_answer_of_that_kind_is_not_silence():
    said, cards, _ = talk_through([Reply("Feel free to delete it, nothing uses it any more.")], "Can the old folder go?")
    assert said == ["Feel free to delete it, nothing uses it any more."] and not cards
