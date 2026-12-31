"""Her orders for the home, end to end against a made-up one: the key, what is asked, what a model may do, and modes with a home in them."""

import json

import pytest

from aurelia.hud.features import home as feature_home
from aurelia.mind import commands
from aurelia.mind.brain import Call
from fake_home import TOKEN, FakeHome
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


@pytest.fixture
def fake():
    made = FakeHome()
    yield made
    made.close()


@pytest.fixture
def lone(helper, monkeypatch):
    """Her, with the features on and no keyring."""
    monkeypatch.setattr(feature_home, "keep_key", lambda where, key: False)
    monkeypatch.setattr(feature_home, "kept_key", lambda where: "")
    monkeypatch.setattr(commands, "also", helper.features.understand)
    helper.features.start()
    return helper


@pytest.fixture
def hud(app, lone, fake):
    mine = lone.features["home"]
    lone.hear(f"connect my home at {fake.where}", typed=True)
    mine.card.key.setText(TOKEN)
    mine.card.give()
    assert until(app, lambda: mine.home is not None)
    return lone


def test_without_a_home_nothing_is_asked_and_the_way_is_told(lone):
    assert lone.features["home"].tools() == [] and lone.features["home"].context() == ""
    lone.hear("turn on the kitchen lights", typed=True)
    assert "connect my home" in lone.said[-1]
    before = lone.sounds.on
    lone.hear("turn off the sound effects", typed=True)                     # still hers
    assert before and not lone.sounds.on


def test_the_key_is_typed_into_a_covered_line_and_kept_nowhere(app, lone, fake, tmp_path):
    mine = lone.features["home"]
    lone.hear("connect my home", typed=False)
    card = mine.card
    assert card.isVisible() and card.key.echoMode() == card.key.EchoMode.Password and card in lone.features.pieces()
    card.where.setText("http://home.example.org")
    card.key.setText(TOKEN)
    card.give()
    assert card.isVisible() and "https" in card.wrong.text() and fake.asked == []       # that would show the key on the way
    card.where.setText(fake.where)
    card.give()
    assert until(app, lambda: mine.home is not None and any("connected" in s for s in lone.said)) and "until I quit" in (lone.said or [""])[-1] and mine.card is None
    assert json.loads((tmp_path / "home.json").read_text())["address"] == fake.where
    for path in tmp_path.rglob("*"):
        assert not path.is_file() or TOKEN.encode() not in path.read_bytes(), path
    lone.hear("forget my home", typed=True)
    assert mine.home is None and not (tmp_path / "home.json").exists() and mine.tools() == []


def test_a_wrong_key_is_said_and_nothing_is_kept(app, lone, fake, tmp_path):
    mine = lone.features["home"]
    lone.hear(f"connect my home at {fake.where}", typed=True)
    mine.card.key.setText("wrong")
    mine.card.give()
    assert until(app, lambda: any("does not take the key" in s for s in lone.said))
    assert mine.home is None and not (tmp_path / "home.json").exists()


def test_who_has_no_keyring_is_asked_for_the_key_when_it_is_needed(app, lone, fake, tmp_path):
    (tmp_path / "home.json").write_text(json.dumps({"address": fake.where, "room": "Workshop"}))
    mine = lone.features["home"]
    mine.stop()
    mine.start()
    until(app, lambda: False, 0.2)
    assert mine.card is None and mine.home is None                          # not by itself
    lone.hear("turn on the lights", typed=False)
    assert mine.card is not None
    mine.card.key.setText(TOKEN)
    mine.card.give()
    assert until(app, lambda: fake.state("light.bench") == "on")            # and then does what was asked


def test_lights_by_word_with_the_room_once_asked(app, hud, fake):
    hud.hear("turn on the lights", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("Which room")) and fake.calls == []
    hud.hear("the workshop", typed=False)
    assert until(app, lambda: fake.state("light.bench") == "on" and (hud.said or [""])[-1] == "Bench light is on.") and len(fake.calls) == 1
    hud.hear("my desk is in the kitchen", typed=False)
    hud.hear("turn on the lights", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "The kitchen lights are on.") and hud.asker.card is None
    hud.hear("which lights are on?", typed=False)
    assert until(app, lambda: "Bench light" in (hud.said or [""])[-1] and "Desk lamp" in (hud.said or [""])[-1])


def test_a_lock_is_asked_about_and_a_spoken_yes_is_not_enough(app, hud, fake):
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None) and fake.calls == []
    ask = hud.asker.card.ask
    assert ask.risk == "high" and "lock.unlock" in ask.command and "lock.front" in ask.command and not ask.allow_session
    hud.hear("yes", typed=False)
    assert hud.asker.card is not None and fake.calls == []
    hud.hear("no", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Then I leave it as it is.") and fake.calls == [] and fake.state("lock.front") == "locked"
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.hear("yes", typed=True)
    assert until(app, lambda: fake.state("lock.front") == "unlocked") and until(app, lambda: (hud.said or [""])[-1] == "Front door is unlocked.")


def test_a_home_that_goes_away_is_said_once_and_hurts_nobody(app, hud, fake):
    fake.breaks = True
    hud.hear("turn on the desk lamp", typed=False)
    assert until(app, lambda: "error, 500" in (hud.said or [""])[-1]) and fake.calls == []


def test_the_house_in_a_window(app, hud, fake):
    fake.things["lock.front"]["state"] = "unlocked"
    hud.hear("how is the house?", typed=False)
    assert until(app, lambda: "aurelia-home-house" in hud.manager.stories) and until(app, lambda: (hud.said or [""])[-1] == "Unlocked: Front door.")


def test_a_model_sees_states_as_data_and_does_not_get_past_the_question(app, hud, fake):
    import threading
    run = hud.hands.run
    look = run(Call("1", "home_look", {"about": "door"}))
    assert not look.failed and "as data" in look.text and "asks the person each time" in look.text
    assert run(Call("2", "home_do", {"order": "turn on the kitchen lights"})).text == "The kitchen lights are on."
    assert run(Call("3", "home_do", {"order": "make me rich"})).failed and run(Call("4", "home_do", {"order": "turn off the desk lamp"}), asked=False).failed
    got = []
    hud.operator.begin()
    threading.Thread(target=lambda: got.append(run(Call("5", "home_do", {"order": "turn on the coffee machine"}))), daemon=True).start()
    assert until(app, lambda: hud.asker.card is not None) and fake.state("switch.coffee") == "off"      # what hangs on a switch is not known
    hud.asker.dismiss()
    assert until(app, lambda: got) and got[0].failed and fake.state("switch.coffee") == "off"


def test_the_home_is_never_asked_by_itself(app, hud, fake):
    until(app, lambda: False, 0.2)
    before = len(fake.asked)
    for _ in range(10):
        hud.features.tick(False)
        hud.features.context()
        commands.understand("turn on the desk lamp")
    until(app, lambda: False, 0.2)
    assert len(fake.asked) == before


def test_switched_off_it_knows_nothing(app, hud, fake):
    hud.features.switch("home", False)
    assert hud.features["home"].home is None and hud.hands.run(Call("1", "home_look", {})).failed


# -- modes with a home in them
def test_a_mode_changes_the_home_and_ending_it_puts_back_what_nobody_touched_since(app, hud, fake):
    modes = hud.features["modes"]
    hud.hear("make a bench mode: turn on the workshop lights, set the desk lamp to 30 percent, pause the music and do not disturb", typed=False)
    assert "4 steps" in hud.said[-1]
    hud.hear("bench mode", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Bench mode is on.", 6)
    assert fake.state("light.bench") == "on" and fake.things["light.desk"]["attributes"]["brightness"] == 76 and fake.state("media_player.kitchen") == "paused"
    assert modes.tag() == "BENCH" and hud.manager.policy.muted and not hud.sounds.on
    fake.things["media_player.kitchen"]["state"] = "off"                    # somebody turned it off meanwhile
    hud.hear("end bench mode", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Bench mode is off.", 6)
    assert fake.state("light.bench") == "off" and fake.things["light.desk"]["attributes"]["brightness"] == 200 and fake.state("media_player.kitchen") == "off"
    assert not hud.manager.policy.muted and hud.sounds.on and modes.tag() == ""


def test_a_lock_in_a_mode_is_asked_about_and_a_no_leaves_the_rest_standing(app, hud, fake):
    hud.hear("make a goodbye mode: lock the front door; turn off the desk lamp", typed=True)
    fake.things["lock.front"]["state"] = "unlocked"
    hud.hear("goodbye mode", typed=True)
    assert until(app, lambda: hud.asker.card is not None) and fake.calls == []
    hud.asker.dismiss()
    assert until(app, lambda: (hud.said or [""])[-1] == "Goodbye mode is on, except “lock the front door”: you said no.", 6)
    assert fake.state("lock.front") == "unlocked" and fake.state("light.desk") == "off" and hud.features["modes"].tag() == "GOODBYE PARTLY"


def test_stop_ends_a_mode_in_the_middle(app, hud, fake):
    hud.hear("make a goodbye mode: lock the front door; turn off the desk lamp", typed=True)
    hud.hear("goodbye mode", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.stop_everything()
    assert until(app, lambda: (hud.said or [""])[-1].startswith("Stopped. Goodbye mode is on in part"), 5)
    assert [state for _, state, _ in hud.features["modes"].now.steps] == ["skipped", "skipped"]
    assert fake.state("light.desk") == "on"


# -- what a review found
@pytest.mark.parametrize("said", ["stop everything", "stop everything now", "Aurelia, stop everything.", "please stop everything", "stop", "stop it", "stop now", "enough", "be quiet"])
def test_her_stop_is_hers_whatever_plays_at_home(app, hud, fake, said):
    stopped, hud.stop_everything = [], lambda quiet=False: stopped.append(said)
    assert commands.understand(said).name == "stop"
    hud.hear(said, typed=True)
    until(app, lambda: False, 0.1)
    assert stopped == [said] and fake.calls == []
    assert commands.understand("stop everything in the kitchen").name == commands.understand("stop the music").name == "home.do"


def test_a_switch_nobody_knows_is_asked_about_once_and_never_again(app, hud, fake, tmp_path):
    hud.hear("turn on the coffee machine", typed=False)
    assert until(app, lambda: hud.asker.card is not None) and fake.calls == [] and hud.asker.card.ask.risk == "medium" and "Coffee machine" in str(hud.asker.card.ask)
    hud.hear("no", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Then I leave it as it is.") and hud.features["home"].known == {}
    hud.hear("turn on the coffee machine", typed=False)
    assert until(app, lambda: hud.asker.card is not None)
    hud.hear("yes", typed=False)
    assert until(app, lambda: fake.state("switch.coffee") == "on") and until(app, lambda: (hud.said or [""])[-1] == "Coffee machine is on.")
    assert json.loads((tmp_path / "home.json").read_text())["known"] == {"switch.coffee": "Coffee machine"}
    hud.hear("turn off the coffee machine", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Coffee machine is off.") and hud.asker.card is None
    fake.things["switch.coffee"]["attributes"]["friendly_name"] = "Relay"            # it hangs on something else now
    hud.features["home"]._fresh()
    hud.hear("turn on the relay", typed=False)
    assert until(app, lambda: hud.asker.card is not None) and fake.state("switch.coffee") == "off"
    hud.asker.dismiss()


@pytest.mark.parametrize("off", [False, True])
def test_forgotten_or_switched_off_while_it_connects_nothing_is_kept(app, lone, fake, tmp_path, monkeypatch, off):
    kept, mine = [], lone.features["home"]
    monkeypatch.setattr(feature_home, "keep_key", lambda where, key: bool(kept.append(where)) or True)
    fake.goes.clear()
    lone.hear(f"connect my home at {fake.where}", typed=True)
    mine.card.key.setText(TOKEN)
    mine.card.give()
    assert until(app, lambda: fake.asked)
    if off:
        lone.features.switch("home", False)
        lone.features.switch("home", True)
    else:
        lone.hear("forget my home", typed=True)
        assert lone.said[-1] == "All right, I leave it. Nothing of it is kept."
    said = len(lone.said)
    fake.goes.set()
    until(app, lambda: False, 0.6)
    assert kept == [] and mine.home is None and mine.where == "" and not (tmp_path / "home.json").exists() and lone.said[said:] == []


def test_forgotten_while_the_keyring_takes_the_key_it_is_taken_out_again(app, lone, fake, tmp_path, monkeypatch):
    import threading
    ring, inside, goes, mine = set(), threading.Event(), threading.Event(), lone.features["home"]
    monkeypatch.setattr(feature_home, "keep_key", lambda where, key: (inside.set(), goes.wait(5), ring.add(where)) and True)
    monkeypatch.setattr(feature_home, "drop_key", ring.discard)
    lone.hear(f"connect my home at {fake.where}", typed=True)
    mine.card.key.setText(TOKEN)
    mine.card.give()
    assert until(app, inside.is_set)
    lone.hear("forget my home", typed=True)
    goes.set()
    until(app, lambda: False, 0.4)
    assert ring == set() and mine.home is None and not (tmp_path / "home.json").exists() and not any("connected" in s for s in lone.said)


def evening(app, hud, steps="turn on the bench light"):
    hud.hear(f"make an evening mode: {steps}", typed=True)
    hud.hear("evening mode", typed=False)


@pytest.mark.parametrize("then", ["back to normal", "party mode"])
def test_a_mode_that_is_ended_in_the_middle_of_a_step_puts_that_step_back(app, hud, fake, then):
    hud.hear("make a party mode: hide the instruments", typed=True)
    fake.goes.clear()
    evening(app, hud)
    assert until(app, lambda: hud.features["modes"].now.steps[0][1] == "doing")
    said = len(hud.said)
    hud.hear(then, typed=False)
    until(app, lambda: False, 0.3)
    assert hud.said[said:] == []                                             # not said before it is so
    fake.goes.set()
    assert until(app, lambda: len(hud.said) > said, 6)
    assert hud.said[-1] == ("Evening mode is off." if then == "back to normal" else "Party mode is on.") and fake.state("light.bench") == "off"


def test_a_step_that_was_made_when_the_mode_ends_is_put_back(app, hud, fake):
    """The call itself is on its way, and cannot be called back."""
    act = fake.act

    def slow(service, given):
        fake.goes.clear()
        return act(service, given)
    fake.act = slow
    evening(app, hud)
    assert until(app, lambda: fake.state("light.bench") == "on")
    fake.act = act
    hud.hear("back to normal", typed=False)
    until(app, lambda: False, 0.2)
    assert fake.state("light.bench") == "on"
    fake.goes.set()
    assert until(app, lambda: (hud.said or [""])[-1] == "Evening mode is off.", 6) and fake.state("light.bench") == "off"


@pytest.mark.parametrize("then", ["back to normal", "party mode"])
def test_the_question_of_a_mode_goes_with_it(app, hud, fake, then):
    hud.hear("make a party mode: hide the instruments", typed=True)
    evening(app, hud, "set the living room to 25 degrees")
    assert until(app, lambda: hud.asker.card is not None)
    card = hud.asker.card
    hud.hear(then, typed=False)
    assert hud.asker.card is None
    card.answer("once")                                                      # a click that was on its way
    assert until(app, lambda: (hud.said or [""])[-1] in ("Evening mode is off.", "Party mode is on."), 6) and fake.calls == []
    hud.hear("yes", typed=True)
    assert "asked you nothing" in hud.said[-1] or hud.talk.brain is not None
    until(app, lambda: False, 0.2)
    assert fake.calls == []


def test_the_question_of_a_mode_that_is_switched_off_goes_too_and_no_other(app, hud, fake):
    evening(app, hud, "set the living room to 25 degrees")
    assert until(app, lambda: hud.asker.card is not None)
    hud.features.switch("modes", False)
    assert hud.asker.card is None
    hud.features.switch("modes", True)
    hud.hear("workshop mode", typed=False)
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.hear("back to normal", typed=False)
    until(app, lambda: False, 0.4)
    assert hud.asker.card is not None                                        # this one the person asked for by itself
    hud.asker.dismiss()


def test_a_home_that_does_not_answer_at_the_end_is_named_and_can_be_tried_again(app, hud, fake):
    evening(app, hud)
    assert until(app, lambda: (hud.said or [""])[-1] == "Evening mode is on.", 6)
    fake.breaks = True
    hud.hear("back to normal", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("Evening mode is off. Not as before: your home answered with an error, 500."), 6) and "try again" in (hud.said or [""])[-1]
    hud.hear("back to normal", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1].startswith("Not as before"), 6)
    fake.breaks = False
    hud.hear("back to normal", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "All is as before.", 6) and fake.state("light.bench") == "off"
    assert not hud.features["modes"].minds(commands.Command("back"))         # and that is that


def test_a_thing_that_is_silent_at_the_end_is_named_and_not_taken_for_changed(app, hud, fake):
    evening(app, hud)
    assert until(app, lambda: (hud.said or [""])[-1] == "Evening mode is on.", 6)
    fake.things["light.bench"]["state"] = "unavailable"
    hud.hear("back to normal", typed=False)
    assert until(app, lambda: "Bench light does not answer" in (hud.said or [""])[-1], 6)
    fake.things["light.bench"]["state"] = "on"
    hud.hear("end evening mode", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "All is as before.", 6) and fake.state("light.bench") == "off"


def test_stop_takes_the_question_away_even_while_she_asks_it(app, hud, fake):
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.speaker.current = hud.speaker.current or "May I? Unlock Front door."
    hud.hear("stop", typed=True)
    assert until(app, lambda: hud.asker.card is None and not hud._answers) and hud.operator.stopped
    until(app, lambda: False, 0.2)
    assert fake.calls == [] and fake.state("lock.front") == "locked"
