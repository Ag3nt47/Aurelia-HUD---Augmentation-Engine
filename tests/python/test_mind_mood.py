"""How she feels about what is in front of her, and what that does to her words and her voice."""

from aurelia.mind import mood, natural
from aurelia.mind.chat import Chat, Scene

ATTACK = "At least 14 people were killed and dozens wounded when a bomb went off at a market on Friday. Families of the victims gathered at the hospital."
RESCUE = "All twelve miners were rescued on Sunday after nine days underground. Crowds celebrated as the last of them was brought up, and doctors said all would recover."
PLAIN = "The council will meet on Tuesday to discuss the new parking rules for the town centre."


def test_a_page_is_grave_glad_or_neither():
    assert mood.of(ATTACK) == mood.GRAVE and mood.of(RESCUE) == mood.GLAD and mood.of(PLAIN) == mood.CALM
    assert mood.of("Rescuers saved two children after the earthquake killed 40 people and left thousands homeless.") == mood.GRAVE      # good within bad is still told quietly
    assert mood.of("A puppy party game for the weekend") == mood.PLAYFUL
    assert mood.pace(mood.GRAVE) < 1 < mood.pace(mood.GLAD) and mood.lead(mood.GRAVE) and not mood.lead(mood.CALM)


def test_she_jokes_but_never_over_something_grave():
    chat = Chat()
    first = chat.reply("tell me a joke", Scene(box=PLAIN)).say[0]
    second = chat.reply("another one", Scene(box=PLAIN)).say[0]
    assert first in mood.JOKES and second in mood.JOKES and first != second
    assert chat.reply("tell me a joke", Scene(box=ATTACK)).say[0] in mood.NOT_NOW
    assert chat.reply("tell me a joke", Scene(box=PLAIN, model=True)).say[0] in mood.JOKES          # hers, with a model too


def test_what_she_says_of_herself_follows_what_is_in_front_of_her():
    chat = Chat()
    assert chat.reply("how do you feel?", Scene(box=ATTACK)).say == [mood.FEELS[mood.GRAVE]]
    assert chat.reply("how do you feel about this", Scene(box=RESCUE)).say == [mood.FEELS[mood.GLAD]]
    assert chat.reply("what do you think of this?", Scene(box=ATTACK)).say == [mood.THINKS[mood.GRAVE]]
    assert chat.reply("do you have feelings?", Scene()).say[0].startswith("In my way.")
    reply = chat.reply("how are you", Scene(box=RESCUE))
    assert reply.say == ["Very well, with good news in front of me."] and reply.do.name == "vitals"
    bored = chat.reply("I'm bored", Scene())
    assert bored.say[0] in mood.QUIPS["bored"] and bored.offer.name == "joke"
    assert chat.reply("i am sad", Scene()).say[0] in mood.QUIPS["sad"] and chat.reply("you're wrong", Scene()).say[0] in mood.QUIPS["rude"]


def test_her_voice_slows_over_something_grave_and_stays_within_bounds():
    try:
        natural.feel(mood.pace(mood.GRAVE))
        slow = natural._pace()
        natural.feel(mood.pace(mood.GLAD))
        assert slow < natural.style.pace < natural._pace() <= natural.FASTEST
        natural.feel(0.1)
        assert natural.style.feeling == 0.8
    finally:
        natural.feel(1.0)


def test_a_model_is_told_the_tone():
    assert "No jokes" in mood.for_a_model(mood.GRAVE) and "pleased" in mood.for_a_model(mood.GLAD) and "never over anyone's suffering" in mood.for_a_model(mood.CALM)


def test_an_election_is_no_glad_story_and_background_deaths_make_no_sad_one():
    long = ("Serbia's student-led movement declares victory in presidential election. " + "The candidate thanked voters and promised reform. " * 30
            + "The protests began after a station canopy collapsed and killed 16 people. Critics said the deaths were avoidable. Families of the victims mourn.")
    assert mood.of(long) == mood.CALM and mood.of("The mayor won the election on Sunday.") == mood.CALM
    assert mood.of("Bombing kills at least 20 in the capital. " + "Officials said the rescue continues. " * 40) == mood.GRAVE


def test_she_takes_a_score_as_it_is():
    from aurelia.mind.chat import _SCORE, _scored
    assert _scored(8, 8) == "Eight of eight. A clean sheet. I will take it."
    assert _scored(6, 8).startswith("Six of eight. I am pleased")
    assert _scored(4, 8).startswith("Four of eight. About what I expect")
    assert "That is poor, and I will not dress it up" in _scored(2, 8)
    assert _SCORE.fullmatch("That was 5 of 8.") and _SCORE.fullmatch("you got 3 out of 8 right") and not _SCORE.fullmatch("page 3 of the report")
    chat = Chat()
    assert chat.reply("That was five of eight.", Scene()).say[0].startswith("Five of eight. About what I expect")
    assert chat.reply("you got none of 8", Scene()).say[0].startswith("None of eight. That is poor")


def test_a_greeting_with_a_question_gets_both_answered():
    from datetime import datetime
    chat, noon = Chat(), datetime(2026, 5, 4, 9, 30)
    assert chat.reply("Hello. Are you with me?", Scene(now=noon)).say == ["Good morning. I am here, and I hear you."]
    assert chat.reply("can you hear me?", Scene(now=noon)).say[0] in ("I am here, and I hear you.", "Here, and listening.", "With you. Go ahead.")
    both = chat.reply("Good morning. How are you?", Scene(now=noon)).say
    assert len(both) == 2 and both[0].startswith(("Good morning", "Hello")) and both[1] in ("Well, thank you.", "All good here.")


def test_a_town_heard_a_little_wrong_is_still_found():
    from aurelia.mind.places import heard_as
    assert heard_as("Kiv").name == "Kyiv" and heard_as("Lisbun").name == "Lisbon"
    assert heard_as("Bern") is None and heard_as("Xyzzy") is None and heard_as("Ky") is None     # a real name is left alone, and so is nonsense


def test_what_everybody_knows_is_not_explained_and_orders_are_taken_as_heard():
    from aurelia.mind.commands import understand
    from aurelia.mind.places import ends_of
    from aurelia.mind.scholar import EVERYDAY
    assert {"car", "street", "highway", "street light"} <= EVERYDAY and "lion" not in EVERYDAY and "moon" not in EVERYDAY
    assert understand("Add the globe to concillium.").name == "globe_consilium" and understand("Where was this one taken?").name == "where_taken"
    assert [p.name for p in ends_of("Krakow to Zapporizia")] == ["Kraków", "Zaporizhzhya"]


def test_with_only_the_desktop_in_front_nothing_is_edited():
    from types import SimpleNamespace as View
    from aurelia.hud.steps import no_document
    assert no_document(View(app="explorer.exe", window="Program Manager")).result == "refused"
    assert no_document(View(app="soffice.bin", window="Convoy report.docx — LibreOffice Writer")) is None and no_document(None) is None
