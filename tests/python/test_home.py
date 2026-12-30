"""The person's home, against a made-up one: the words, the things they mean, the calls, and what is always asked about."""

import logging
import sys
import types

import pytest

from aurelia.control import home as control
from aurelia.control.home import Home, HomeError, House, address, back_to, careful
from aurelia.control.ledger import Ledger
from aurelia.control.operator import Operator
from aurelia.mind import home as words
from aurelia.mind.home import Unclear, answer, meant, names_it, overview, plan, read
from fake_home import AREAS, TOKEN, FakeHome


@pytest.fixture
def fake():
    made = FakeHome()
    yield made
    made.close()


@pytest.fixture
def house(fake):
    return Home(fake.where, TOKEN).look()


def names(text, house, here=""):
    return sorted(thing.name for thing in meant(read(text), house, here))


def test_the_rooms_come_with_the_things_and_what_is_a_setting_is_left_out(fake, house):
    assert house.rooms == sorted(AREAS.values()) and house.things["light.desk"].room == "Office"
    assert house.things["climate.living"].room == "Living Room"             # by its device
    assert "switch.child_lock" not in house.things
    assert fake.agents == {control.AGENT} and "Aurelia" in control.AGENT


def test_a_name_from_the_home_is_one_plain_line(house):
    name = house.things["light.note"].name
    assert "\n" not in name and "\x1b" not in name and "asks the person" not in words.listing(house, "desk")


@pytest.mark.parametrize("said, given", [("homeassistant.local:8123", "http://homeassistant.local:8123"), ("http://192.168.1.5:8123/", "http://192.168.1.5:8123"), ("my-home.example.org", "https://my-home.example.org"),
                                         ("https://my-home.example.org/ha/", "https://my-home.example.org/ha"), ("http://100.70.1.2:8123", "http://100.70.1.2:8123")])
def test_an_address(said, given):
    assert address(said) == given


@pytest.mark.parametrize("said", ["http://my-home.example.org", "http://8.8.8.8", "ftp://192.168.1.5", "http://me:pw@192.168.1.5", "", "javascript:alert(1)", "http://homeassistant.local:x"])
def test_an_address_that_would_give_the_key_away_or_is_none(said):
    with pytest.raises(HomeError):
        address(said)


def test_what_goes_wrong_is_said_without_the_key(fake, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(HomeError, match="does not take the key"):
        Home(fake.where, "another-key").look()
    fake.breaks = True
    with pytest.raises(HomeError, match="error, 500"):
        Home(fake.where, TOKEN).look()
    fake.breaks, fake.redirects = False, True
    with pytest.raises(HomeError, match="302"):                             # not followed: the key would go along
        Home(fake.where, TOKEN).look()
    with pytest.raises(HomeError, match="does not answer"):
        Home("http://127.0.0.1:9", TOKEN, timeout=0.5).look()
    assert TOKEN not in caplog.text and "another-key" not in caplog.text and TOKEN not in repr(Home(fake.where, TOKEN))


@pytest.mark.parametrize("said, things", [
    ("turn on the kitchen lights", ["Counter strip", "Kitchen ceiling"]), ("kitchen lights off", ["Counter strip", "Kitchen ceiling"]), ("turn off the kitchen", ["Counter strip", "Kitchen ceiling"]),
    ("dim the kitchen to 30 percent", ["Counter strip", "Kitchen ceiling"]), ("turn the desk lamp off", ["Desk lamp"]), ("turn on the coffee machine", ["Coffee machine"]),
    ("turn off everything in the kitchen", ["Counter strip", "Kitchen ceiling", "Kitchen speaker"]), ("turn on the desk lamp and the coffee machine", ["Coffee machine", "Desk lamp"]),
    ("open the garage", ["Garage door"]), ("close the blinds", ["Office blind"]), ("film evening scene", ["Film evening"]), ("turn on film evening", ["Film evening"]),
    ("pause the music", ["Kitchen speaker"]), ("next song", ["Kitchen speaker"]), ("play jazz fm in the kitchen", ["Kitchen speaker"]), ("make the living room warmer", ["Living room thermostat"]),
    ("lock the front door", ["Front door"]), ("turn up the heating", ["Living room thermostat"])])
def test_what_is_meant(house, said, things):
    assert names(said, house) == things and names_it(read(said), house)


@pytest.mark.parametrize("said", ["lock the computer", "open notepad", "close this window", "turn off the sound effects", "turn on hand gestures", "turn off everything", "how warm is it in Paris", "turn this up",
                                  "pause the video", "what is the temperature in Tokyo", "set a timer for 10 minutes", "change this to red", "turn up the volume", "make the text bold", "open the window", "stop"])
def test_what_is_not_about_the_home_stays_hers(house, said):
    wish = read(said)
    assert wish is None or not names_it(wish, house)


def test_the_lights_are_those_of_this_room_or_she_asks_which(house):
    with pytest.raises(Unclear, match="Which room") as asked:
        meant(read("turn on the lights"), house)
    assert "Kitchen" in asked.value.rooms
    assert names("turn on the lights", house, here="Workshop") == ["Bench light"]
    assert "Bench light" in names("turn off all the lights", house, here="Office") and "Desk lamp" in names("turn off all the lights", house)


def why(said, house):
    return [bool(call.why) for call in plan(read(said), meant(read(said), house))]


def test_what_is_always_asked_about_goes_by_what_it_is(house):
    for said in ("lock the front door", "unlock the front door", "open the garage door", "close the garage door", "turn on the fan heater", "turn off the fan heater", "set the living room to 21 degrees",
                 "make the living room cooler", "leaving scene", "mystery scene"):
        assert why(said, house) == [True], said
    for said in ("turn on the kitchen lights", "film evening scene", "close the blinds", "pause the music", "dim the desk lamp to 20 percent"):
        assert why(said, house) == [False], said
    assert careful(house.things["alarm_control_panel.house"]) and careful(control.Thing("cover.x", "Something")) and careful(control.Thing("vacuum.x", "Robot"))
    assert careful(control.Thing("switch.x", "Oven")) and careful(control.Thing("switch.y", "Side gate")) and not careful(control.Thing("switch.z", "Front door light"))
    assert not careful(control.Thing("climate.ac", "Bedroom", more={"hvac_modes": ["off", "cool"]}))


def test_what_cannot_be_is_said_and_not_tried(house):
    for said, reason in (("set the living room to 45 degrees", "from 7 to 30"), ("disarm the alarm", "code"), ("arm the alarm", "code"), ("play polka in the kitchen", "knows no “polka”"), ("turn on the attic light", "does not answer")):
        with pytest.raises(Unclear, match=reason):
            plan(read(said), meant(read(said), house))


def test_questions(house):
    say = lambda text: answer(read(text), house)        # noqa: E731
    assert say("is the front door locked?") == "Yes, Front door is locked." and say("is the front door open") == "No, Front door contact is closed."
    assert say("which lights are on") == "Desk lamp." and say("what's the temperature in the bedroom?") == "18.2 °C in the Bedroom."
    assert say("is the attic light on") == "Attic light does not answer, so I cannot say."
    rows = overview(house)
    assert rows["Lights on"] == "Desk lamp" and rows["Playing"] == "Kitchen speaker: A song" and "Attic light" in rows["Not answering"] and "Unlocked" not in rows


def test_a_call_is_made_and_looked_after(fake, house):
    home = Home(fake.where, TOKEN)
    (call,) = plan(read("dim the kitchen to 30 percent"), meant(read("dim the kitchen to 30 percent"), house))
    assert home.do(call) == (True, "It is done.")
    assert fake.calls == [("light.turn_on", {"entity_id": ["light.kitchen_ceiling", "light.counter"], "brightness_pct": 30})]
    fake.stuck.add("light.bench")
    (call,) = plan(read("turn on the bench light"), meant(read("turn on the bench light"), house))
    good, said = home.do(call)
    assert not good and "Bench light does not say so yet" in said           # it was told, and it does not say it is on


def test_back_to_how_it_was(house):
    (call,) = back_to(house.things["light.desk"])
    assert call.data == {"brightness": 200, "color_temp_kelvin": 3000}
    assert [c.service for c in back_to(house.things["light.bench"])] == ["light.turn_off"]
    assert [c.service for c in back_to(house.things["media_player.kitchen"])] == ["media_player.volume_set", "media_player.media_play"]
    assert back_to(house.things["cover.blind"])[0].data == {"position": 80}
    for name in ("lock.front", "cover.garage", "alarm_control_panel.house", "light.gone"):
        assert back_to(house.things[name]) == []


def test_the_operator_asks_about_the_exact_call_and_writes_it_down(tmp_path):
    asked, did = [], []
    answers = iter(["no", "once", "session"])
    operator = Operator(ledger=Ledger(tmp_path / "l.jsonl"), ask=lambda ask: (asked.append(ask), next(answers))[1])
    go = lambda title, risk: operator.elsewhere("home", title, f"lock.unlock\n{title}", lambda: (did.append(title), (True, "Done."))[1], risk=risk, reason="it is a lock", args={"things": [title]})        # noqa: E731
    with operator.at_a_word():
        assert go("A", "high").result == "refused" and did == []            # said in so many words, and asked about all the same
        assert go("A", "high").ok and did == ["A"]
        assert go("B", "medium").ok and len(asked) == 2                      # a routine thing is not
    assert not asked[0].allow_session and asked[0].command == "lock.unlock\nA"
    assert go("B", "medium").ok and go("B", "medium").ok and len(asked) == 3
    kinds = [(e["kind"], e["approved"]) for e in operator.ledger.entries() if e["is"] == "begin"]
    assert kinds[:3] == [("home", "declined"), ("home", "by the person"), ("home", "said by the person")]
    answers = iter(["no"])
    assert go("C", "medium").result == "refused"                             # a yes for one thing until she quits is none for another
    operator.autonomy = "observer"
    assert go("A", "low").result == "refused" and did == ["A", "B", "B", "B"]
    operator.close()


def test_the_key_goes_into_a_real_keyring_only(monkeypatch):
    kept = {}
    ring = types.SimpleNamespace(priority=5, get_keyring=lambda: ring, set_password=lambda s, w, k: kept.__setitem__((s, w), k), get_password=lambda s, w: kept.get((s, w)), delete_password=lambda s, w: kept.pop((s, w)))
    monkeypatch.setitem(sys.modules, "keyring", ring)
    assert control.keep_key("http://h", "k") and control.kept_key("http://h") == "k" and control.kept_key("http://other") == ""
    control.drop_key("http://h")
    assert kept == {}
    ring.priority = 0.5                                                      # one that writes a plain file
    assert not control.keep_key("http://h", "k") and kept == {}
    monkeypatch.setitem(sys.modules, "keyring", None)                        # not installed
    assert not control.keep_key("http://h", "k") and control.kept_key("http://h") == ""


def test_rubbish_from_the_home_makes_no_house_fall():
    house = House([None, {"entity_id": "../x"}, {"entity_id": "light.a"}, {"entity_id": "light.b", "attributes": [], "state": None}, {"entity_id": "scene.c", "state": "x", "attributes": {"entity_id": ["scene.c", "light.zz"]}}])
    assert set(house.things) == {"light.a", "light.b", "scene.c"} and words.listing(house) and overview(house)
