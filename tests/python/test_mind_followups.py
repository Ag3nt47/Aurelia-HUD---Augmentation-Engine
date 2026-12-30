"""Short words after an answer stand for an order about what the talk is on."""

import pytest

from aurelia.mind.chat import Chat, Scene
from aurelia.mind.commands import understand
from aurelia.mind.followups import Around, first_sentence, meant

ON_A_PHOTO = Around(named=True, picture=True)
ON_A_LANDMARK = Around(named=True, picture=True, place=True, said=True)
IN_A_TEXT = Around(text=True)
NOTHING = Around()


def stands_for(text, around):
    found = meant(text, around)
    return None if found is None else (found.order.name if found.order else found.words)


@pytest.mark.parametrize("said", ["go deeper", "dig deeper", "Deeper.", "keep digging", "more detail", "give me more details", "the long version", "look it up",
                                  "find out more about it", "everything you have on it", "can you go deeper?", "okay, dig deeper please"])
def test_deeper_goes_into_what_she_found_and_reads_on_where_there_is_only_text(said):
    assert understand(said) is None                     # no other order takes these words
    assert stands_for(said, ON_A_PHOTO) == "story"      # which looks a thing up in full, and goes into an article
    assert stands_for(said, Around(article=True, text=True)) == "story"
    assert stands_for(said, IN_A_TEXT) == "tell me more" and stands_for(said, NOTHING) == "tell me more"


@pytest.mark.parametrize("said", ["map it", "map this", "show me where that is", "on the map", "show me the map", "where exactly"])
def test_a_map_of_it_is_of_the_place_she_knows_and_a_photo_is_worked_out_first(said):
    assert understand(said) is None
    assert stands_for(said, ON_A_LANDMARK) == "map" and meant(said, ON_A_LANDMARK).order.text == "there"
    assert stands_for(said, ON_A_PHOTO) == "where_taken"
    assert stands_for(said, NOTHING) == "map"           # the guide says that she knows of no place


@pytest.mark.parametrize("said, order, of", [
    ("how do I get there", "directions", "there"), ("how would we get there?", "directions", "there"), ("directions", "directions", "there"), ("directions to this", "directions", "there"),
    ("the way there", "directions", "there"), ("show me the route to it", "directions", "there"), ("what time is it there", "time_in", "there"), ("what's the time there?", "time_in", "there"),
    ("the time there", "time_in", "there"), ("what's the weather there", "weather", "there"), ("how's the weather like there", "weather", "there"), ("is it raining there", "weather", "there"),
    ("and the weather there?", "weather", "there"), ("what's the weather here", "weather", ""), ("back to the news", "news", None), ("go back to the news", "news", None), ("the news again", "news", None),
    ("read the article", "read_page", None), ("read me the story", "read_page", None), ("read this article to me", "read_page", None)])
def test_a_word_about_there_names_the_order_and_leaves_the_place_to_the_guide(said, order, of):
    assert understand(said) is None
    found = meant(said, NOTHING)
    assert found is not None and found.order is not None and found.order.name == order and (of is None or found.order.text == of)


def test_shorter_is_about_what_she_said_and_a_summary_about_what_is_there():
    for said in ("shorter", "too long", "the short version", "in one sentence", "say that shorter", "get to the point", "briefly"):
        assert understand(said) is None
        assert stands_for(said, Around(said=True)) == "shorter"
        assert stands_for(said, IN_A_TEXT) == "in short" and stands_for(said, ON_A_PHOTO) == "in short"     # she said nothing yet: the short of what is there
    for said in ("sum it up", "sum this up", "summarize", "recap", "the gist", "in a nutshell", "give me the main points"):
        assert understand(said) is None and stands_for(said, IN_A_TEXT) == "in short"


def test_close_it_closes_her_own_window_under_the_pointer_and_else_the_window_in_front():
    for said in ("close it", "close that", "shut it", "get rid of it", "put it away"):
        assert understand(said) is None
        assert stands_for(said, Around(own=True)) == "close_mine"
        mine = meant(said, NOTHING).order
        assert (mine.name, mine.text) == ("close_window", "window")


def test_words_her_other_orders_take_already_mean_the_same_there():
    assert understand("look into this").name == "story" and understand("put it on the map").name == "map" and understand("where is that").name == "map"


def test_go_on_reads_on_only_while_she_is_reading_something_out():
    assert stands_for("go on", Around(reading=True)) == "read_on" and stands_for("the rest", Around(reading=True)) == "read_on"
    assert stands_for("that is enough", Around(reading=True)) == "read_off"
    assert meant("go on", NOTHING) is None and meant("that is enough", NOTHING) is None       # her talk has its own "go on"


@pytest.mark.parametrize("said", ["what is this", "tell me more", "open it", "scroll down", "close this window", "where was this taken", "show me a map of Lisbon", "what's the weather in Oslo",
                                  "translate this", "next", "how are you", "what does this say", "who wrote this and why does it matter to the people of the town who read it every single morning"])
def test_what_her_other_patterns_know_and_what_is_no_such_word_is_left_alone(said):
    assert understand(said) is not None or meant(said, ON_A_LANDMARK) is None


def test_the_short_of_what_she_said_is_its_first_sentence():
    assert first_sentence(["In short: the tram runs through Alfama. It was built in 1930.", "More."]) == "The tram runs through Alfama."
    assert first_sentence(["Lisbon is 1,451 km south-west of Paris, 902 miles, in a straight line."]).startswith("Lisbon is 1,451 km")
    assert first_sentence([]) == "" and first_sentence(["  "]) == ""
    talk = Chat()
    talk.said("The red fox is the largest of the true foxes. It is present across the entire Northern Hemisphere.")
    assert talk.shorter() == "The red fox is the largest of the true foxes."
    talk = Chat()
    talk.said("Any time.")
    assert talk.shorter() is None                       # that was the short of it already


FOX = ("The red fox is the largest of the true foxes and one of the most widely distributed members of the order Carnivora. It is present across the entire Northern Hemisphere. "
       "Its range has increased alongside human expansion. It was introduced to Australia in the 19th century. It is listed as least concern.")


def test_on_a_picture_read_this_reads_what_she_found_and_sum_it_up_is_no_sum():
    photo = Scene(thing="Something in the picture", kind="shape", subject="Photo - Google Chrome", name="red fox", rows=(("Sort", "animal", ""),), text=FOX)
    read = Chat().reply("read this to me", photo)
    assert read is not None and read.say[0].startswith("The red fox is the largest") and len(read.say) == 4
    short = Chat().reply("sum it up", photo)
    assert short is not None and short.say[0].startswith("The red fox") and "amounts" not in " ".join(short.say)
    bare = Chat().reply("read this to me", Scene(thing="OK", kind="button", subject="Settings"))
    assert bare is not None and bare.say[0].startswith("That is only")                  # a button has nothing to read, as before
    bill = Scene(thing="12.50", kind="word", box="Coffee 4.50 EUR\nCake 8.00 EUR\nWater 2.00 EUR", sentence="Cake 8.00 EUR")
    total = Chat().reply("sum it up", bill)
    assert total is not None and "14.5" in " ".join(total.say).replace(",", ".")       # with amounts to add up it is still a sum
