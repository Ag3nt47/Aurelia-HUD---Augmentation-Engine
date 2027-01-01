"""Everything by talking: what is said to a computer, several orders in one breath, dictation, and that each step waits for the last."""

import threading
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from aurelia.control import desktop
from aurelia.mind import spoken
from aurelia.mind.commands import called, orders, straight, understand
from aurelia.sense.snap import Target
from aurelia.sense.watch import Focus

from test_hud_assistant import begun, app, helper, until  # noqa: F401 - the fixtures


@pytest.mark.parametrize("said,name,text", [
    ("go back", "keys", "alt+left the page before"), ("could you open a new tab please", "keys", "ctrl+t a new tab"), ("go to bbc dot com slash news", "visit", "https://bbc.com/news"), ("open YouTube", "visit", "https://www.youtube.com/"),
    ("maximize this window", "keys", "win+up the window made as large as it goes"), ("open Word", "start", "winword Word"), ("open my downloads", "folder", "download"), ("search YouTube for calm music", "visit", "https://www.youtube.com/results?search_query=calm+music"),
    ("google tigers", "visit", "https://www.google.com/search?q=tigers"), ("click on Sign in", "click_on", "\tSign in\t"), ("double click the budget icon", "click_on", "double\tbudget\ticon"), ("replace Monday with Tuesday", "by_words", "replace\tMonday\tTuesday"),
    ("make Monday bold", "by_words", "style\tMonday\tbold"), ("find Ukraine on this page", "find_text", "Ukraine"), ("number twenty three", "go", "23"), ("lock on to three", "go", "3"), ("turn it up a lot", "sound", "up much"), ("close Notepad", "quit", "Notepad"),
    ("start dictation", "dictate", "on"), ("what windows are open", "windows", ""), ("open this link", "open_it", "open this link"), ("open this in a new tab", "click", "middle click this")])
def test_what_people_say_to_a_computer(said, name, text):
    order = understand(said)
    assert order is not None and (order.name, order.text) == (name, text), order


@pytest.mark.parametrize("said,name", [("close everything", "clear_windows"), ("replace this with Tuesday", "replace"), ("search here for Paris", "search_here"), ("find the save button", "find"), ("open the news", "news"), ("look up tigers", "look_up"),
                                       ("come back", "unignore"), ("make this bold", "edit"), ("scroll down", "scroll"), ("open the storyboard", "board"), ("click this", "click"), ("start research", "research_on"), ("show me a map of Tokyo", "map")])
def test_her_older_orders_keep_their_meaning(said, name):
    assert understand(said).name == name


def test_several_orders_in_one_breath():
    names = lambda text: [(o.name, o.text) for o in orders(text)]     # noqa: E731
    assert names("open Word and type Dear Sam, thank you and goodbye, then press enter") == [("start", "winword Word"), ("type", "Dear Sam, thank you and goodbye"), ("press", "enter")]
    assert names("open YouTube and search for tigers") == [("visit", "https://www.youtube.com/"), ("visit", "https://www.youtube.com/results?search_query=tigers")]
    assert names("scroll down and read this to me") == [("scroll", "scroll down"), ("hear", "read this to me")]
    assert [o.name for o in orders("open the news and research the second story further")] == ["news", "headline"]
    for one in ("type bread and make tea", "remind me to open the window and close the door", "why do cats open and close their eyes", "note: call Sam and open the shop"):
        assert orders(one) == [], one


def test_spoken_words_are_written_as_a_person_writes_them():
    assert spoken.written("dear sam comma new line thank you for the letter full stop i will write soon exclamation mark") == "Dear sam,\nThank you for the letter. I will write soon!"
    assert spoken.written("it was a period of rest", start=False) == "it was a period of rest"
    assert spoken.written("is that right question mark") == "Is that right?"


def test_an_app_is_found_by_nearly_its_name():
    apps = {"Notepad": "n", "Notepad++ (64-bit)": "pp", "Microsoft Edge": "edge", "PowerPoint": "ppt"}
    assert desktop.nearest("notepad", apps) == "n" and desktop.nearest("edge", apps) == "edge" and desktop.nearest("power point", apps) == "ppt" and desktop.nearest("Blender", apps) == ""


@pytest.fixture
def hands(helper):  # noqa: F811
    done = []
    view = SimpleNamespace(id="v1", corner=(0, 0), scale=1.0, elements={}, window="trip.txt - Notepad", app="notepad")
    fine = SimpleNamespace(ok=True, text="")

    class Hand:
        autonomy, fails = "assistant", ""

        def begin(self): pass
        def windows(self): return [{"title": f"window {len(done)}", "app": "notepad", "private": False}]
        def see(self, window, picture=True): return SimpleNamespace(ok=True, view=view, text="")
        def _did(self, *what):
            done.append(what)
            return SimpleNamespace(ok=False, text="That did not go.") if self.fails == what[0] else fine
        def click(self, view, **how): return self._did("click", round(how["x"]), round(how["y"]), how["count"])
        def scroll(self, view, way, amount, **where): return self._did("scroll", way)
        def type_text(self, view, text, ref="", replace_all=False, intent=""): return self._did("type", text)
        def press(self, view, keys, intent=""): return self._did("press", "+".join(keys))
        def open(self, what): return self._did("open", what)
        def focus(self, window): return self._did("focus", window)
        def close(self): pass

        @contextmanager
        def at_a_word(self):
            yield

    helper.operator, helper.talk.brain = Hand(), None
    helper._on = Focus(None, point=(640, 360))
    helper.done = done
    return helper


def through(app, helper):  # noqa: F811
    assert until(app, lambda: not helper.steps._clock.isActive() and not helper.steps.busy(), 20)
    return helper.done


def test_the_steps_are_done_in_turn(app, hands):  # noqa: F811
    hands.hear("open Notepad and type hello, then press enter", typed=True)
    assert through(app, hands) == [("open", "Notepad"), ("type", "hello"), ("press", "enter")]


def test_what_builds_on_a_failed_step_is_not_done(app, hands):  # noqa: F811
    hands.operator.fails = "open"
    hands.hear("open Notepad and type hello, then press enter", typed=True)
    assert [d[0] for d in through(app, hands)].count("type") == 0
    assert until(app, lambda: any("2 steps left" in said for said in hands.said))


def test_words_are_changed_by_name(app, hands):  # noqa: F811
    hands.hear("replace Monday with Tuesday", typed=True)
    until(app, lambda: len(hands.done) >= 5)                                        # she looks for the word first: idle is not done yet
    assert through(app, hands) == [("press", "ctrl+f"), ("type", "Monday"), ("press", "enter"), ("press", "escape"), ("type", "Tuesday")]


def test_a_thing_is_clicked_by_its_name(app, hands, monkeypatch):  # noqa: F811
    there = Target("control", (100, 200, 80, 30), label="Sign in")
    monkeypatch.setattr(hands.senses, "everything", lambda: [there], raising=False)
    monkeypatch.setattr(hands, "_covered", lambda spot: False)
    went = []
    hands._warp.connect(lambda x, y: went.append((x, y)))
    hands.hear("click on Sign in", typed=True)
    assert until(app, lambda: any(d[0] == "click" for d in hands.done), 10)
    assert went == [(140, 215)]
    hands.hear("click on Nothing here", typed=True)
    assert until(app, lambda: any("I do not see" in said for said in hands.said))


def test_dictation_writes_until_it_is_told_to_stop(app, hands):  # noqa: F811
    hands.hear("start dictation", typed=False)
    for said in ("dear sam comma", "we meet on friday full stop", "bring the maps", "new line", "delete the last word", "stop dictation", "this is not written"):
        hands._on_heard(said, False)
    until(app, lambda: len(hands.done) >= 5)
    assert through(app, hands) == [("type", "Dear sam, "), ("type", "we meet on friday. "), ("type", "Bring the maps "), ("press", "enter"), ("press", "ctrl+backspace")]
    assert not hands.steps.dictating


def test_stop_ends_what_was_still_to_come(app, hands):  # noqa: F811
    hands.steps.take(orders("open Notepad and type hello, then press enter"), True)
    hands.hear("stop", typed=True)
    begun()
    for thread in [t for t in threading.enumerate() if t.name == "aurelia-hand"]:
        thread.join(10)
    app.processEvents()
    assert not any(d[0] == "type" for d in hands.done)


def test_what_people_say_without_thinking_is_understood_too():
    said = {"save this": ("keys", "ctrl+s"), "copy": ("keys", "ctrl+c"), "next page": ("keys", "pagedown"), "hide the windows": ("clear_windows", ""), "headlines": ("news", ""),
            "take me to Tokyo": ("take_me", "Tokyo"), "go to the Eiffel Tower": ("take_me", "the Eiffel Tower"), "go to youtube": ("visit", "https://www.youtube.com")}
    for text, (name, begins) in said.items():
        order = understand(text)
        assert order is not None and order.name == name and order.text.startswith(begins) or name in ("clear_windows", "news") and order.name == name, (text, order)
    assert [(o.name, o.text.split()[0]) for o in orders("select all and copy")] == [("edit", "select"), ("keys", "ctrl+c")]
    for text in ("take me to the cleaners", "go to sleep", "go to work", "save me some time", "copy the style of this writer"):
        assert (understand(text) or type("", (), {"name": ""})).name not in ("take_me", "keys"), text


@pytest.mark.parametrize("name", ["Aurelia,", "Or Elia,", "Or a liar,", "or rely on", "Or rely a", "Or Elias", "Orlia,", "Orylia,", "Oralaya,", "Or, Leah,", "Orliah,", "Hey Aurelia,", "Or Aurelia,"])
def test_her_name_is_known_however_the_listener_writes_it(name):
    assert called(f"{name} open the news.") == (True, "open the news.")


@pytest.mark.parametrize("text", ["Or we could leave earlier.", "Oral exams are on Monday.", "Or else it fails.", "Open the news.", "Orlando is in Florida.", "Order the tickets.", "Or rather Paris."])
def test_other_words_are_not_her_name(text):
    assert not called(text)[0]


@pytest.mark.parametrize("said, order", [("Aurelia scanned the screen.", "scan"), ("Or Elias can the screen.", "scan"), ("Aurelia, scroll down.", "scroll"), ("Clear the windows.", "clear_windows"),
                                         ("Or Elia researched this story further.", "story"), ("Or Elias finds Stavanger on this page.", "find_text"), ("Aurelia, take me to Zaporizhzhia.", "take_me")])
def test_spoken_orders_with_a_full_stop_or_a_bent_word(said, order):
    assert understand(straight(called(said)[1])).name == order


def test_told_in_the_past_it_is_no_order():
    assert understand("Opened the news yesterday") is None and straight("made it home yesterday") == "made it home yesterday"


def test_the_listener_is_told_which_names_are_at_hand(app, helper):  # noqa: F811
    helper.braid.add("Norway trip", "Hotel in Stavanger from 4 January, with Ragnhild Aasen.")
    assert "Stavanger" in helper.hearing.names() and "Ragnhild Aasen" in helper.hearing.names()
    helper.hear("Aurelia scanned the screen.", typed=False)
    assert helper.research.record is not None


def test_and_this_one_asks_the_same_again(app, helper, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(helper, "_obey", lambda order, typed: asked.append(order.name) or True)
    helper.hear("And this one?", typed=False)
    assert asked == []
    helper.hear("Where was this taken?", typed=False)
    helper.hear("Aurelia, and this one?", typed=False)
    helper.hear("What about this picture?", typed=False)
    assert asked == ["where_taken"] * 3


def test_the_weather_in_a_town(app, helper, monkeypatch):  # noqa: F811
    assert understand("What's the weather in Kyiv?").text == "Kyiv" and understand("how is the weather like in Lviv today").name == "weather"
    helper.research.scholar.online = True
    monkeypatch.setattr(helper.research.scholar.lookup, "weather_now", lambda lat, lon: {"Now": "snow, -4 °C", "Feels like": "-9 °C", "Wind": "20 km/h", "Tomorrow": "clear, -8 to -2 °C"})
    helper.hear("What's the weather in Kyiv?", typed=False)
    assert until(app, lambda: any("In Kyiv it is snow and -4 °C. Tomorrow: clear" in said for said in helper.said)), helper.said
    assert until(app, lambda: "aurelia-weather" in helper.manager.stories)


def test_the_name_may_come_later_in_the_sentence():
    assert called("Thank you, Aurelia.") == (True, "Thank you.") or called("Thank you, Aurelia.") == (True, "Thank you")
    assert called("Good morning, Aurelia. Brief me.") == (True, "Good morning. Brief me.")
    assert called("I told Sam about it.")[0] is False and called("We met Aurelia Jones in town")[0] is False
    assert understand("And what's the weather in Kyiv?").name == "weather" and understand("Now, scan the screen.").name == "scan"


def test_how_do_you_know_tells_the_steps(app, helper):  # noqa: F811
    import time

    from aurelia.mind.deduce import Deduction, Step
    where = helper.research.proof.whereabouts
    found = Deduction()
    found.steps = [Step("Half of the world", "Northern hemisphere", 98, ("spruce forest",)), Step("Country", "Norway", 91, ("the words, which are Norwegian",)), Step("Spot", "60.1, 5.2", 90, ("x",))]
    where.last = (time.monotonic(), found)
    helper.hear("How do you know?", typed=False)
    assert "Northern hemisphere: spruce forest. Norway: the words, which are Norwegian." in " ".join(helper.said)
    where.last = (time.monotonic() - 999, found)
    count = len(helper.said)
    helper.hear("How do you know?", typed=False)
    until(app, lambda: len(helper.said) > count)
    assert not any("Norway" in said for said in helper.said[count:])
