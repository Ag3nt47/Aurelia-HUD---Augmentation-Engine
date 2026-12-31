"""Modes: what a step is and what it may not be, the file, and a mode going on and off with no home at all."""

import json

import pytest

from aurelia.control.operator import Outcome
from aurelia.mind import commands
from aurelia.mind.brain import Call
from aurelia.mind.modes import BUILT_IN, Modes, Refused, named, outcome, read_step, serving, split_steps
from aurelia.spatial import themes
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

T = tuple(themes.THEMES)


@pytest.mark.parametrize("line, kind, what", [("do not disturb", "quiet", ""), ("hide the instruments", "visor", ""), ("theme netrunner", "theme", "netrunner"), ("your glass colours", "theme", "glass"), ("turn on the workshop lights", "home", ""),
                                              ("open Spotify", "open", "Spotify"), ("open Research and Development", "open", "Research and Development"), ("open http://localhost:8123", "open", "http://localhost:8123"), ("open my coding workspace", "workspace", "coding"),
                                              ("open the garage door", "home", ""), ("run git status in ~/work", "run", "git status"), ("serve python -m http.server", "serve", "python -m http.server")])
def test_a_step(line, kind, what):
    step = read_step(line, T)
    assert (step.kind, step.what) == (kind, what)


@pytest.mark.parametrize("line", ["start listening", "turn on the camera", "operator mode", "switch your autonomy to operator", "turn on hand gestures", "forget my privacy list", "sing a song", "", "is the front door locked", "x" * 500])
def test_no_step(line):
    with pytest.raises(Refused):
        read_step(line, T)


def test_a_sentence_falls_into_its_steps():
    assert split_steps("turn on the workshop lights, do not disturb, theme netrunner and open Spotify", T) == ["turn on the workshop lights", "do not disturb", "theme netrunner", "open Spotify"]
    assert split_steps("turn on the lamp and the fan; open notepad then hide the instruments", T) == ["turn on the lamp and the fan", "open notepad", "hide the instruments"]


def test_the_file_can_be_written_by_hand_and_a_wrong_line_is_named(tmp_path):
    book = Modes(tmp_path / "modes.json", T)
    assert book.names() == sorted(BUILT_IN)
    book.path.write_text(json.dumps({"Workshop": ["do not disturb", "listening: open", "open Spotify"], "whisper": ["do not disturb"]}))
    assert [why for _, _, why in book.steps("workshop")] == ["", "a mode cannot change what I may do, see or hear", ""] and "whisper" not in book.names() and "whisper" in book.wrong
    book.path.write_text('{"film": ["dim the lights",]}')
    assert "workshop" in book.names() and "comma" in book.wrong              # what was read before still holds
    with pytest.raises(Refused):
        book.save("film", ["do not disturb"])                                # and the person's file is not written over
    assert "dim the lights" in book.path.read_text()
    with pytest.raises(Refused):
        named("whisper mode")


def test_the_words_at_the_end():
    assert outcome("focus", []) == "Focus mode is on."
    assert outcome("focus", [("open X", "No app is called X."), ("b", "c")]) == "Focus mode is on, except “open X”: No app is called X, and 1 more."
    assert serving("a 'b'", False) == "nohup sh -c 'a '\\''b'\\''' >/dev/null 2>&1 &" and "Minimized" in serving("npm start", True)


def test_no_built_in_mode_reaches_beyond_her_own_display():
    assert {read_step(line, T).kind for lines in BUILT_IN.values() for line in lines} <= {"quiet", "visor", "theme"}


@pytest.fixture
def hud(helper, monkeypatch):
    monkeypatch.setattr(commands, "also", helper.features.understand)
    helper.features.start()
    helper.opened, helper.ran = [], []
    helper.operator.open = lambda what: (helper.opened.append(what), Outcome(what != "nothing", "Opened." if what != "nothing" else "It failed: No app is called nothing.", result="done" if what != "nothing" else "failed"))[1]
    return helper


def test_workshop_mode_without_a_home_goes_on_and_off_and_leaves_no_trace(app, hud):
    kept = []
    hud.guide.keep = lambda name, value: kept.append(name)
    was = (hud.manager.tokens["name"], hud.visor.on, hud.sounds.on, hud.quiet, hud.guide.level, hud.manager.policy.muted)
    hud.hear("workshop mode", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Workshop mode is on.")
    assert hud.manager.tokens["name"] == "netrunner" and hud.reticle.tokens["name"] == "netrunner" and hud.visor.on and not hud.sounds.on and hud.manager.policy.muted
    assert hud._readings().tag == "WORKSHOP" and "aurelia-modes" in hud.manager.stories
    hud.hear("workshop mode", typed=False)
    assert hud.said[-1] == "Workshop mode is on already."
    hud.hear("back to normal", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Workshop mode is off.")
    assert (hud.manager.tokens["name"], hud.visor.on, hud.sounds.on, hud.quiet, hud.guide.level, hud.manager.policy.muted) == was and hud.features.tag() == "" and kept == []


def test_what_the_person_changed_meanwhile_stays(app, hud):
    hud.hear("workshop mode", typed=False)
    hud.sounds.on = True
    hud.manager.set_theme("glass")
    hud.hear("end workshop mode", typed=False)
    assert hud.sounds.on and hud.manager.tokens["name"] == themes.resolve("glass")["name"]


def test_one_mode_at_a_time(app, hud):
    before = hud.manager.tokens["name"]
    hud.hear("workshop mode", typed=False)
    hud.hear("calm mode", typed=False)
    assert until(app, lambda: (hud.said or [""])[-1] == "Calm mode is on.") and hud.manager.tokens["name"] == before and hud.features.tag() == "CALM"
    hud.hear("leave calm mode", typed=False)
    assert hud.sounds.on and not hud.manager.policy.muted


def test_what_failed_is_said_once_and_the_rest_is_done(app, hud):
    hud.hear("make a drawing mode: open Paint, open nothing, turn on the lamp and hide the instruments", typed=True)
    assert "4 steps" in hud.said[-1] and hud.opened == []                    # made, and not done
    said = len(hud.said)
    hud.hear("start drawing mode", typed=False)
    assert until(app, lambda: len(hud.said) > said)
    assert hud.opened == ["mspaint", "nothing"] and hud.said[said:] == ["Drawing mode is on, except “open nothing”: It failed: No app is called nothing, and 1 more."]
    assert hud.features.tag() == "DRAWING PARTLY"
    hud.hear("end drawing mode", typed=False)
    assert hud.said[-1] == "Drawing mode is off. What it opened stays open."


def test_a_mode_is_changed_told_and_deleted_by_word(app, hud, tmp_path):
    hud.hear("make a evening mode: hide the instruments", typed=False)
    hud.hear("add do not disturb and open Spotify to evening mode", typed=False)
    assert hud.said[-1] == "Evening mode has 3 steps. Say “evening mode” to start it."
    assert json.loads((tmp_path / "modes.json").read_text()) == {"evening": ["hide the instruments", "do not disturb", "open Spotify"]}
    hud.hear("what's in evening mode?", typed=False)
    assert until(app, lambda: "aurelia-modes-list" in hud.manager.stories)
    hud.hear("which modes do you have", typed=False)
    assert "evening" in hud.said[-1]
    hud.hear("delete evening mode", typed=False)
    assert json.loads((tmp_path / "modes.json").read_text()) == {}


@pytest.mark.parametrize("said, why", [("make a whisper mode: do not disturb", "no name"), ("make a night mode: turn on hand gestures", "see or hear"), ("make a film mode: do not disturb", "something else to me"), ("make a night mode: turn off natural conversation", "switch of mine")])
def test_what_no_mode_may_hold(hud, said, why, tmp_path):
    hud.hear(said, typed=True)
    assert why in hud.said[-1] and not (tmp_path / "modes.json").exists()


def test_a_command_in_a_mode_is_typed_and_asked_about(app, hud):
    hud.hear("make a server mode: serve npm start in ~/site", typed=False)
    assert "has to be typed" in hud.said[-1]
    hud.hear("make a server mode: serve npm start in ~/site", typed=True)
    hud.operator._run = lambda action: (hud.ran.append(action.args), Outcome(True, "Exit code 0"))[1]
    hud.hear("server mode", typed=False)
    assert until(app, lambda: hud.asker.card is not None) and "npm start" in hud.asker.card.ask.command and "~/site" in hud.asker.card.ask.command and hud.ran == []
    hud.hear("yes", typed=True)
    assert until(app, lambda: (hud.said or [""])[-1] == "Server mode is on.") and hud.ran[0]["folder"] == "~/site"


def test_other_modes_stay_what_they_were(hud):
    assert commands.understand("observer mode").name == "autonomy" and commands.understand("whisper mode").name == "duplex.whisper" and commands.understand("back to normal") is None
    assert commands.understand("some mode") is None


def test_a_model_may_start_one_only_when_asked(app, hud):
    assert hud.hands.run(Call("1", "mode", {"name": "nonsense"})).failed and hud.hands.run(Call("2", "mode", {"name": "calm"}), asked=False).failed
    assert not hud.hands.run(Call("3", "mode", {"name": "Calm mode"})).failed
    assert until(app, lambda: hud.features.tag() == "CALM")


def test_closing_her_gives_her_display_back(hud):
    hud.hear("calm mode", typed=False)
    hud.features.close()
    assert hud.sounds.on and not hud.manager.policy.muted


def test_words_that_mean_look_away_stay_that_and_name_no_mode(hud, monkeypatch, tmp_path):
    for name in ("focus", "quiet", "movie", "film", "game", "homework"):
        assert commands.understand(f"{name} mode").name == "ignore" and commands.understand(f"{name} mode off").name == "unignore"
        (tmp_path / "modes.json").write_text(json.dumps({name: ["do not disturb"]}))
        assert name not in hud.features["modes"].book.names() and commands.understand(f"{name} mode").name == "ignore"      # by hand in the file it is none either
    (tmp_path / "modes.json").unlink()
    hud.hear("focus mode", typed=False)
    assert hud.ignoring and hud.features["modes"].now is None
    monkeypatch.setattr(commands, "also", None)
    assert all(commands.understand(f"{name} mode") is None for name in BUILT_IN)
