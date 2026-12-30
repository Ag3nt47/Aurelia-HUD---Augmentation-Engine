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
    assert until(app, lambda: mine.home is not None and any("connected" in s for s in lone.said)) and "until I quit" in lone.said[-1] and mine.card is None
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
    assert until(app, lambda: hud.said[-1].startswith("Which room")) and fake.calls == []
    hud.hear("the workshop", typed=False)
    assert until(app, lambda: fake.state("light.bench") == "on" and hud.said[-1] == "Bench light is on.") and len(fake.calls) == 1
    hud.hear("my desk is in the kitchen", typed=False)
    hud.hear("turn on the lights", typed=False)
    assert until(app, lambda: hud.said[-1] == "The kitchen lights are on.") and hud.asker.card is None
    hud.hear("which lights are on?", typed=False)
    assert until(app, lambda: "Bench light" in hud.said[-1] and "Desk lamp" in hud.said[-1])


def test_a_lock_is_asked_about_and_a_spoken_yes_is_not_enough(app, hud, fake):
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None) and fake.calls == []
    ask = hud.asker.card.ask
    assert ask.risk == "high" and "lock.unlock" in ask.command and "lock.front" in ask.command and not ask.allow_session
    hud.hear("yes", typed=False)
    assert hud.asker.card is not None and fake.calls == []
    hud.hear("no", typed=False)
    assert until(app, lambda: hud.said[-1] == "Then I leave it as it is.") and fake.calls == [] and fake.state("lock.front") == "locked"
    hud.hear("unlock the front door", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.hear("yes", typed=True)
    assert until(app, lambda: fake.state("lock.front") == "unlocked") and until(app, lambda: hud.said[-1] == "Front door is unlocked.")


def test_a_home_that_goes_away_is_said_once_and_hurts_nobody(app, hud, fake):
    fake.breaks = True
    hud.hear("turn on the desk lamp", typed=False)
    assert until(app, lambda: "error, 500" in hud.said[-1]) and fake.calls == []


def test_the_house_in_a_window(app, hud, fake):
    fake.things["lock.front"]["state"] = "unlocked"
    hud.hear("how is the house?", typed=False)
    assert until(app, lambda: "aurelia-home-house" in hud.manager.stories) and until(app, lambda: hud.said[-1] == "Unlocked: Front door.")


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
    assert until(app, lambda: hud.said[-1] == "Bench mode is on.", 6)
    assert fake.state("light.bench") == "on" and fake.things["light.desk"]["attributes"]["brightness"] == 76 and fake.state("media_player.kitchen") == "paused"
    assert modes.tag() == "BENCH" and hud.manager.policy.muted and not hud.sounds.on
    fake.things["media_player.kitchen"]["state"] = "off"                    # somebody turned it off meanwhile
    hud.hear("end bench mode", typed=False)
    assert until(app, lambda: hud.said[-1] == "Bench mode is off.", 6)
    assert fake.state("light.bench") == "off" and fake.things["light.desk"]["attributes"]["brightness"] == 200 and fake.state("media_player.kitchen") == "off"
    assert not hud.manager.policy.muted and hud.sounds.on and modes.tag() == ""


def test_a_lock_in_a_mode_is_asked_about_and_a_no_leaves_the_rest_standing(app, hud, fake):
    hud.hear("make a goodbye mode: lock the front door; turn off the desk lamp", typed=True)
    fake.things["lock.front"]["state"] = "unlocked"
    hud.hear("goodbye mode", typed=True)
    assert until(app, lambda: hud.asker.card is not None) and fake.calls == []
    hud.asker.dismiss()
    assert until(app, lambda: hud.said[-1] == "Goodbye mode is on, except “lock the front door”: you said no.", 6)
    assert fake.state("lock.front") == "unlocked" and fake.state("light.desk") == "off" and hud.features["modes"].tag() == "GOODBYE PARTLY"


def test_stop_ends_a_mode_in_the_middle(app, hud, fake):
    hud.hear("make a goodbye mode: lock the front door; turn off the desk lamp", typed=True)
    hud.hear("goodbye mode", typed=True)
    assert until(app, lambda: hud.asker.card is not None)
    hud.stop_everything()
    assert until(app, lambda: hud.said[-1].startswith("Stopped. Goodbye mode is on in part"), 5)
    assert [state for _, state, _ in hud.features["modes"].now.steps] == ["skipped", "skipped"]
    assert fake.state("light.desk") == "on"
