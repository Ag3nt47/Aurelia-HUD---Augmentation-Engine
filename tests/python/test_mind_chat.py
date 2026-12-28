"""Talking without a model: from what she has, and no further."""
from datetime import datetime

from aurelia.mind.chat import Chat, Scene
from aurelia.mind.commands import Command

MAIL = ("Hi Luke, the Kyoto trip is nearly set. We fly from Tokyo to Kyoto on 3 January and stay four nights at the Hotel Granvia. "
        "The hotel budget is $1,200 for the stay. Please confirm the dinner on Friday at 7pm by tomorrow. "
        "Sam thinks the train from Tokyo Station is faster than flying. Kyoto in January is cold, so bring a coat.")
NOW = datetime(2026, 12, 28, 9, 0)
IN_MAIL = Scene(thing="Kyoto", kind="word", sentence="Kyoto in January is cold, so bring a coat.", box=MAIL, subject="Trip - Mail", now=NOW)
LION = Scene(name="lion", kind="image", rows=(("This is", "lion", "agree"), ("Lives", "sub-Saharan Africa and Gir, India", ""), ("Weight", "150 to 250 kg", ""), ("Status", "Vulnerable", "")),
             text="The lion is a large cat of the genus Panthera. It has a muscular, broad-chested body. Lions live in groups called prides.", now=NOW)


def talk(chat, text, scene):
    reply = chat.reply(text, scene)
    for sentence in reply.say if reply else ():
        chat.said(sentence)
    return reply


def test_the_box_is_summed_up_read_out_and_asked_about():
    chat = Chat()
    gist = talk(chat, "what does this say", IN_MAIL).say
    assert gist[0].startswith("In short: We fly from Tokyo to Kyoto") and "confirm the dinner" in gist[1] and "$1,200" in gist[2]
    assert talk(chat, "what does it ask of me", IN_MAIL).say == ["Please confirm the dinner on Friday at 7pm by tomorrow."]
    assert "3 January" in talk(chat, "when do we fly", IN_MAIL).say[0]
    assert "$1,200" in talk(chat, "how much is the hotel?", IN_MAIL).say[0]
    assert len(talk(chat, "read this to me", IN_MAIL).say) == 6
    assert talk(chat, "what does this word mean", IN_MAIL).say[0] == "“Kyoto” is a place: Kyoto, Japan."


def test_a_follow_up_is_taken_up():
    chat = Chat()
    assert talk(chat, "what is it", LION).say == ["This is a lion."]
    assert talk(chat, "where does it live?", LION).say == ["Lives: sub-Saharan Africa and Gir, India."]
    first = talk(chat, "tell me more", LION).say
    assert first == ["It has a muscular, broad-chested body.", "Lions live in groups called prides."]
    assert talk(chat, "say that again", LION).say == first
    assert talk(chat, "and?", LION).say[0].startswith("Lives")                         # the write-up is told: now the facts
    talk(chat, "more", LION)
    last = talk(chat, "more", LION)
    assert "all I have" in last.say[0] or "told you what I have" in last.say[0]
    assert last.offer == Command("look_up", "lion") and chat.taken() == Command("look_up", "lion") and chat.taken() is None


def test_what_she_cannot_answer_she_says_and_offers_what_she_can_do():
    chat = Chat()
    fast = talk(chat, "how fast is it", LION)
    assert "look up lion" in fast.say[0] and fast.offer == Command("look_up", "lion")
    assert talk(chat, "what is the capital of Peru?", Scene(now=NOW)).offer == Command("look_up", "the capital of Peru")
    assert "no model" in talk(chat, "why should I do that", Scene(now=NOW)).say[0]
    assert "Rest the reticle" in talk(chat, "summarise this", Scene(now=NOW)).say[0] or "reticle" in talk(chat, "summarise this", Scene(now=NOW)).say[0]
    assert "not looking" in talk(chat, "what does this say", Scene(box=MAIL, looking=False, now=NOW)).say[0]
    assert talk(chat, "the weather is nice today", Scene(now=NOW)) is None            # not a question, and nothing to do: left alone


def test_small_talk_is_short_and_not_always_the_same():
    chat = Chat()
    assert talk(chat, "good morning", Scene(next_plan="Dinner, today at 19:00", now=NOW)).say[-1] == "Next for you: Dinner, today at 19:00."
    thanks = {talk(chat, "thanks", Scene(now=NOW)).say[0] for _ in range(4)}
    assert len(thanks) > 1
    assert talk(chat, "how are you", Scene(now=NOW)).do == Command("vitals", "how are you")
    assert talk(chat, "who are you?", Scene(now=NOW)).say[0].startswith("I am Aurelia")


def test_with_a_model_only_what_needs_no_thought_is_answered_here():
    chat = Chat()
    with_model = Scene(box=MAIL, model=True, now=NOW)
    assert talk(chat, "what does this say", with_model) is None and talk(chat, "hello", with_model) is None
    chat.said("The budget is 1,200 dollars.")
    assert talk(chat, "say that again", with_model).say == ["The budget is 1,200 dollars."]
    assert talk(chat, "thanks", with_model) is not None
