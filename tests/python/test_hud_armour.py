"""What is seen and heard when the line drops, in the HUD itself, against servers on this computer that die and refuse."""

import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("httpx")

from aurelia.hud.features import Features
from aurelia.hud.features.armour import OfflineArmour
from aurelia.mind import commands, fetch
from aurelia.mind.armour import Spare
from aurelia.mind.brain import OpenBrain
from aurelia.mind.commands import understand
from aurelia.mind.lookup import Found, Lookup
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures
from test_mind_armour import far, server  # noqa: F401 - fixtures


@pytest.fixture
def hud(app, helper, monkeypatch):
    """With the armour, a chosen model elsewhere, and whatever ``hud.here`` is as the one on this computer."""
    monkeypatch.setattr(fetch, "_lost", {"hosts": set(), "at": -1e9, "answered": -1e9, "refused": -1e9})
    monkeypatch.setattr(fetch, "_ask", lambda *a: (_ for _ in ()).throw(OSError("no network in tests")))
    kept = {}
    helper.guide.keep = kept.__setitem__
    helper.kept, helper.here, helper.there = kept, None, True
    helper.played = []
    helper.sounds.played = helper.played.append
    helper.features.close()
    helper.features = Features(helper, lambda name, default: kept.get(name, default), classes=[OfflineArmour])
    helper.hands.more, commands.also = helper.features.offers, helper.features.understand
    helper.armour = armour = helper.features["armour"]
    armour.find = lambda profile, besides="": helper.here
    armour.reach = lambda address: helper.there
    helper.brain_choice = "claude"

    def think_with(brain):
        helper._make_brain = lambda system, tools: brain
        helper.features.start()
        helper.set_brain("claude")
        helper.talk.start()
    helper.think_with = think_with
    helper.manager.policy.muted = True
    yield helper
    fetch.held = False


def shown(hud):
    hud.lines = []
    say = hud.manager.caption.say
    hud.manager.caption.say = lambda text, **how: (hud.lines.append(text), say(text, **how))
    return hud.lines


def count(hud, name):
    return hud.played.count(name)


def test_the_line_drops_and_she_goes_on_with_one_chime_and_one_line(app, hud, server):
    main, near = server("It is on Friday."), server("Friday, still.")
    hud.here = Spare("near:4b", near.url)
    hud.think_with(far(main.url))
    hud.hear("When is the launch, roughly speaking?", typed=True)
    assert until(app, lambda: "It is on Friday." in hud.said)
    main.close()
    hud.there = False
    hud.hear("Would you repeat the launch day once more?", typed=True)
    assert until(app, lambda: "Friday, still." in hud.said, 8)
    assert hud.said[-2:] == ["The line is down. I carry on from here.", "Friday, still."]
    assert count(hud, "fallback") == 1 and hud.features.tag() == "LINE DOWN" and hud._readings().tag == "LINE DOWN"
    assert "It is on Friday." in near.heard() and "nothing can be looked up" in near.heard() or "out of reach" in hud.features.context()[0]
    hud.hear("Who wrote the launch plan, would you say?", typed=True)
    assert until(app, lambda: hud.said.count("Friday, still.") == 2, 8)
    assert count(hud, "fallback") == 1 and hud.said.count("The line is down. I carry on from here.") == 1


def test_it_comes_back_as_one_silent_line_when_nobody_is_talking(app, hud, server):
    main, near = server(how="busy", wait="30"), server("Here.")
    hud.here = Spare("near:4b", near.url)
    hud.think_with(far(main.url))
    hud.hear("What do you make of the plan so far?", typed=True)
    assert until(app, lambda: "Here." in hud.said, 8)
    assert hud.said[-2] == "far at example has no room for me just now. I carry on from here." and hud.features.tag() == "SPARE MODEL"
    guard = hud.armour.armour
    guard.why, guard._asked, guard._falls = "line", -1e9, [time.monotonic()]
    for _ in range(3):
        guard._asked = -1e9
        hud.features.tick(False)
        assert until(app, lambda: not hud.armour._looking)
    assert hud.features.tag() == "" and not guard.away
    hud.heard = tuple((text, at - 100) for text, at in hud.heard)      # it is a while since anybody spoke
    assert until(app, lambda: hud.speaker.current is None, 8)
    lines, before, notices = shown(hud), len(hud.said), count(hud, "notice")
    hud.features.tick(True)
    assert not lines                                                    # not in the quiet states
    hud.features.tick(False)
    hud.features.tick(False)
    assert lines == ["The line is steady again. I am back with far at example."] and len(hud.said) == before and count(hud, "notice") <= notices + 1


def test_without_a_model_here_her_own_orders_go_on(app, hud, server):
    main = server()
    hud.think_with(far(main.url))
    main.close()
    hud.there = False
    hud.hear("What do you make of the plan so far?", typed=True)
    assert until(app, lambda: hud.said and "no model on this computer can take over" in (hud.said or [""])[-1], 8)
    assert until(app, lambda: hud.talk.brain is None) and hud.features.tag() == "NO MODEL" and count(hud, "fallback") == 1
    hud.hear("what time is it", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("It is") or ":" in (hud.said or [""])[-1])
    hud.hear("compare these", typed=True)                               # with a model this is the model's; now it is hers
    assert "nothing yet that belongs together" in hud.said[-1]
    hud.hear("What do you make of the plan so far, then?", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1] == "The line is down, and that needs a model. Ask me again when it is back.")
    hud.there = True
    hud.armour.heard("hm")                                              # somebody talks to her: she looks at once
    assert until(app, lambda: hud.talk.brain is hud.armour.armour) and hud.features.tag() == ""


def test_work_offline_and_back(app, hud, server):
    main, near = server("From afar."), server("From here.")
    hud.here = Spare("near:4b", near.url)
    hud.think_with(far(main.url))
    hud.hear("Work offline.", typed=False)
    assert fetch.held                                                   # at once, before any word
    assert until(app, lambda: hud.said and (hud.said or [""])[-1] == "I work offline now. I think with near:4b on this computer, and look nothing up.")
    assert hud.kept["offline"] is True and hud.features.tag() == "WORKING OFFLINE"
    hud.hear("What do you make of my secret plan?", typed=True)
    assert until(app, lambda: "From here." in hud.said, 8) and main.seen == []
    hud.hear("are you online?", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("No. I am working offline, as you asked. I think with near:4b"))
    hud.hear("go back online", typed=True)
    assert not fetch.held and hud.kept["offline"] is False and "stays on this computer" in hud.said[-1]
    hud.hear("What do you make of the weather plan?", typed=True)
    assert until(app, lambda: "From afar." in hud.said, 8) and "secret" not in main.heard()


def test_offline_without_a_model_here(app, hud, server):
    main = server()
    hud.think_with(far(main.url))
    hud.hear("go offline", typed=True)
    assert until(app, lambda: hud.said and "There is no model on this computer" in (hud.said or [""])[-1]) and hud.talk.brain is None
    hud.hear("What do you make of the plan so far?", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("I am working offline, and that needs a model")) and main.seen == []


def test_working_offline_outlives_a_restart(app, hud, server):
    main, near = server(), server("From here.")
    hud.here, hud.kept["offline"] = Spare("near:4b", near.url), True
    hud.think_with(far(main.url))
    assert fetch.held and hud.talk.brain is None                        # nothing goes out while she looks for one here
    assert until(app, lambda: hud.talk.brain is not None)
    hud.hear("What do you make of the plan so far?", typed=True)
    assert until(app, lambda: "From here." in hud.said, 8) and main.seen == []


@pytest.mark.parametrize("there, why, said", [
    (True, "", "Yes, the line is up. I think with far at example."), (False, "", "No, the line is down."),
    (True, "busy", "The line is up, but far at example has no room for me just now."), (False, "line", "No, the line is down. I think with")])
def test_are_you_online_is_looked_up_now(app, hud, server, there, why, said):
    hud.think_with(far(server().url))
    hud.armour.armour.why, hud.there = why, there
    hud.hear("Are you online?", typed=True)
    assert until(app, lambda: hud.said and (hud.said or [""])[-1].startswith(said)), hud.said


def test_switched_off_the_chosen_model_is_as_it_was_and_the_talk_goes_on(app, hud, server):
    main = server("Yes.")
    chosen = far(main.url)
    hud.think_with(chosen)
    hud.hear("What do you make of the plan so far?", typed=True)
    assert until(app, lambda: "Yes." in hud.said, 8)
    hud.features.switch("armour", False)
    assert isinstance(hud.talk.brain, OpenBrain) and len(hud.talk.brain.messages) == 2 and hud.features.tag() == ""
    hud.features.switch("armour", True)
    assert hud.talk.brain is hud.armour.armour and hud.armour.armour.main is chosen


def test_auto_finds_a_model_that_ollama_does_not_have(app, hud, server):
    near = server("From here.")
    hud._make_brain = lambda system, tools: None
    hud.features.start()
    hud.set_brain("auto")
    assert hud.talk.brain is None
    hud.here = Spare("near-4b", near.url)
    hud.features.tick(False)
    assert until(app, lambda: hud.talk.brain is not None and hud.talk.brain.name.startswith("near-4b"))


def test_what_works_offline_is_looked_up_and_shown(app, hud, server):
    hud.think_with(far(server().url))
    scenes = []
    hud.armour.show = lambda story: scenes.append(str(story.build()))
    hud.hear("What works offline?", typed=True)
    assert until(app, lambda: hud.said and (hud.said or [""])[-1].startswith("Offline I can"), 15) and "thinking needs a model here" in (hud.said or [""])[-1]
    assert "ollama pull" in scenes[0] and "not without the line" in scenes[0]


def test_looking_up_says_that_it_is_offline_and_gives_what_was_kept(app, hud, tmp_path):
    hud.features.start()
    scholar = hud.research.scholar
    scholar.lookup = Lookup(folder=tmp_path)
    old = Found("lion", "animal", "Lion", text="The lion is a large cat.", at=time.time() - 100 * 86400)
    scholar.lookup.keep("about|animal|lion", old)
    hud.research.knowledge.met("lion", "animal", "The lion is a large cat.")
    up = []
    hud.research._show = lambda scene: up.append(str(scene))
    hud.hear("look up lion", typed=True)
    assert until(app, lambda: hud.said and (hud.said or [""])[-1].startswith("The internet is out of reach just now, so I cannot look up lion. This is what I kept from ")) and until(app, lambda: up)
    fetch.held = True
    hud.hear("look up sea lion", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1] == "I am working offline, so I cannot look up sea lion. I have kept something on lion. Shall I show it?")
    up.clear()
    hud.hear("yes", typed=True)
    assert until(app, lambda: up)
    hud.hear("look up quasar", typed=True)
    assert until(app, lambda: "I have nothing kept on it" in (hud.said or [""])[-1])
    good, words = hud.research.tell_model("quasar")
    assert not good and "working offline" in words
    good, words = hud.research.tell_model("lion")
    assert good and "large cat" in words and "kept earlier" in words


def test_the_news_says_why_there_is_none(app, hud):
    hud.features.start()
    fetch.held = True
    hud.research.proof.desk.headlines("cargo ships")
    assert until(app, lambda: hud.said and (hud.said or [""])[-1] == "I am working offline, so I cannot fetch the news.")


@pytest.mark.parametrize("said, order", [
    ("Are you online?", "online"), ("are you still offline", "online"), ("is the line up", "online"), ("do you have internet", "online"), ("what are you thinking with?", "online"),
    ("work offline", "hold"), ("Aurelia, go offline.", "hold"), ("offline mode", "hold"), ("stay offline for now", "hold"), ("go back online", "free"), ("come back online", "free"),
    ("stop working offline", "free"), ("what works offline?", "works"), ("what can you do without the internet", "works"), ("what can you still do offline", "works")])
def test_how_it_is_said(hud, said, order):
    hud.features.start()
    assert understand(said).name == f"armour.{order}"


@pytest.mark.parametrize("said", ["is the report online", "work on the offline version", "put it online", "find it online", "what is a line down", "are you there"])
def test_what_only_sounds_like_it(hud, said):
    hud.features.start()
    found = understand(said)
    assert found is None or not found.name.startswith("armour.")


def test_switched_off_during_a_look_it_looks_again_when_it_is_back(app, hud, server):
    main, near, gate = server("Main."), server("Near."), threading.Event()
    hud.here = Spare("near:4b", near.url)
    hud.think_with(far(main.url))
    guard = hud.armour.armour
    guard.why, guard._asked, guard._falls = "line", -1e9, [time.monotonic()]
    hud.armour.reach = lambda address: gate.wait(5)
    hud.features.tick(False)
    assert hud.armour._looking
    hud.features.switch("armour", False)
    gate.set()
    until(app, lambda: False, 0.3)                      # what it found comes back to a feature that is off
    hud.features.switch("armour", True)
    hud.armour.reach = lambda address: True
    guard = hud.armour.armour
    guard.why, guard._falls = "line", [time.monotonic()]
    for _ in range(4):
        guard._asked = -1e9
        hud.features.tick(False)
        assert until(app, lambda: not hud.armour._looking)
    assert not guard.why


def test_switched_off_working_offline_is_over_for_good_but_closing_keeps_it(app, hud, server):
    hud.think_with(far(server("Main.").url))
    hud.hear("work offline", typed=True)
    assert until(app, lambda: hud.said) and hud.kept["offline"]
    hud.features.close()
    assert hud.kept["offline"] is True and not fetch.held
    hud.features.start()
    assert fetch.held
    hud.hear("turn off the offline armour", typed=True)
    assert hud.kept["offline"] is False and not fetch.held
    hud.hear("turn on the offline armour", typed=True)
    assert not fetch.held and hud.features.tag() == ""


def test_one_silent_weather_service_is_not_told_as_the_line(app, hud, monkeypatch):
    hud.features.start()

    def ask(url, *_):
        if "meteo" in url:
            raise OSError("no route")
        return b"{}"
    monkeypatch.setattr(fetch, "_ask", ask)
    hud.guide._weather(SimpleNamespace(name="Paris", lat=48.9, lon=2.4))
    assert until(app, lambda: hud.said) and (hud.said or [""])[-1] == "I cannot get the weather for Paris just now."


def test_ears_that_do_not_load_close_the_microphone_and_say_so_once(app, helper):
    there, noted = [None], []
    helper.hearing._make = lambda: (time.sleep(0.1), there[0])[1]
    helper.microphone = SimpleNamespace(on=False, open=lambda: setattr(helper.microphone, "on", True), close=lambda: setattr(helper.microphone, "on", False))
    helper.remark = lambda sentence, tag="": noted.append(sentence)
    helper.listen = "hold"
    helper.bar.open("", helper._listening(True))
    assert helper.bar.listening and helper.microphone.on                    # still loading: it may well hear
    assert until(app, lambda: helper.hearing.mode == "off")
    assert not helper.microphone.on and not helper.bar.listening and len(noted) == 1 and "hearing" in noted[0]
    assert helper._listening(True) is False and not helper.microphone.on    # known by now, and tried again behind it
    assert until(app, lambda: helper.hearing._thread is None)
    app.processEvents()
    assert len(noted) == 1
    there[0] = object()
    assert helper._listening(True) is False
    assert until(app, lambda: helper.hearing.mode == "open")                # it came while the bar was still open
    assert helper.microphone.on and helper.bar.listening and helper.hearing.problem == ""
    helper.bar.dismiss()
    assert not helper.microphone.on and helper._listening(True)


def test_no_street_map_and_no_update_is_asked_for_offline(app, tmp_path):
    from aurelia.spatial.streets import Streets
    streets, asked, found = Streets(tmp_path), [], []
    streets.on, streets._get = True, lambda url: asked.append(url)
    fetch.held = True
    try:
        assert streets.tile(3, 1, 1, "#000000", "#ffffff") is None and not streets._wanted
        streets._ask("Main Street 1", found.append)
    finally:
        fetch.held = False
    assert asked == [] and found == [None]
