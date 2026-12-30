"""Cutting in on her in the HUD: what stops her, what lets her go on, what is done with the rest, and how softly she answers."""

import time

import numpy as np
import pytest

from aurelia.mind import natural
from aurelia.mind.commands import Command, understand
from aurelia.mind.manner import Heard
from aurelia.mind.duplex import Duplex, Played
from aurelia.spatial.scene_manager import RECAP
from aurelia.spatial.schema import Beat
from made_voices import Clock, talk
from test_duplex import Reader, Scene
from test_hud_assistant import app, helper, question, until  # noqa: F401 - fixtures


class Loud:
    """Stands for her voice: speaks until it is told that it is done."""

    spoken = tapped = True

    def __init__(self):
        self.said, self.now, self.ducked, self.held, self.manner = [], None, 1.0, False, None

    def speak(self, text, done, hold_ms=None):
        self.now, self._done = text, done
        self.said.append(text)

    def stop(self):
        self.now, self.ducked, self.held = None, 1.0, False

    def duck(self, loud):
        self.ducked = loud

    def hold(self, on):
        if self.now is None:
            return False
        self.held = on
        return True

    def softly(self, loud, pace):
        self.manner = (loud, pace)

    def so_far(self):
        return "The report"

    def over(self):
        self.now = None
        self._done()


@pytest.fixture
def talking(helper):
    helper._real_voice = helper.voice = Loud()
    helper.features.start()
    talk = helper.features["duplex"]
    talk.hour = lambda: 14
    helper.hearing.last = Heard(2000.0, 0.8, 1.0)
    helper.cuts = []
    helper.talk.cut_off = helper.cuts.append
    helper.turn = talk
    helper.say("The report has three parts, and the first is long.")
    helper.say("The second is short.")
    assert helper.voice.now.startswith("The report")
    return helper


def test_a_sound_of_agreement_does_not_stop_her(app, talking):
    talking._on_began()
    assert talking.voice.now and 0 < talking.voice.ducked < 0.5 and not talking.voice.held      # turned down, and still speaking
    talking._on_heard("Mm-hm.", False)
    assert talking.voice.now and talking.voice.ducked == 1.0 and talking.cuts == []
    talking.voice.over()
    assert talking.voice.now == "The second is short."


def test_skip_that_and_show_the_graph_stops_her_and_does_the_rest(app, talking):
    did = []
    talking.hear, plain = lambda text, typed: did.append((text, typed)), talking.hear
    talking._on_began()
    talking.features["duplex"]._sure.emit()
    assert talking.voice.held and talking.voice.now                 # silent, and her place is kept
    talking._on_heard("Yeah, skip that, just show the graph.", False)
    assert talking.voice.now is None and not talking.speaker._waiting and did == [("show the graph.", False)]
    assert talking.cuts == ["The report …"]                         # the model hears how far she got
    assert talking.hearing.talking_until > time.monotonic()         # what follows needs no name
    talking.hear = plain


def test_an_order_without_her_name_is_heard_when_cutting_in(app, talking):
    talking._on_began()
    talking._on_heard("What time is it?", False)
    assert talking.voice.said[-1] != "The second is short." and "The report" in talking.cuts[0]
    assert len(talking.voice.said) == 2


def test_stop_alone_stops_her_and_the_model(app, talking):
    stopped = []
    talking.talk.stop = lambda: stopped.append(True)
    talking.talk.busy = True
    talking._on_began()
    talking._on_heard("Stop.", False)
    talking.talk.busy = False
    assert talking.voice.now is None and stopped and len(talking.voice.said) == 1 and talking.manager.caption.sentence == "Stopped."


def test_noise_or_her_own_echo_lets_her_go_on_from_the_same_word(app, talking):
    talking._on_began()
    talking.turn._sure.emit()
    assert talking.voice.held
    talking.hearing.nothing()
    assert not talking.voice.held and talking.voice.ducked == 1.0 and talking.voice.now and talking.cuts == []
    talking._on_began()
    talking.turn._no_word()                                         # the recogniser never answered
    assert talking.voice.ducked == 1.0 and talking.voice.now


def test_hold_on_keeps_her_place_until_go_on(app, talking):
    talking._on_began()
    talking._on_heard("Hold on.", False)
    assert talking.voice.held and talking.voice.now
    talking._on_began()
    talking.hearing.nothing()                                       # a cough meanwhile
    assert talking.voice.held
    talking._on_heard("Okay, go on.", False)
    assert not talking.voice.held and talking.voice.now and len(talking.voice.said) == 1
    talking._on_began()
    talking._on_heard("Wait.", False)
    talking.speaker.stop()                                          # a question was typed meanwhile, and is answered
    talking.say("Something new.")
    assert not talking.voice.held and not talking.turn._lost.isActive()
    assert understand("go ahead").name == "yes"                     # elsewhere these words mean what they did


def test_a_yes_that_answers_her_question_is_no_mere_agreement(app, talking):
    talking.chat.offer = Command("time")
    talking._on_began()
    talking._on_heard("Yeah.", False)
    assert talking.voice.said[-1] != "The report has three parts, and the first is long."
    given = []
    talking._on_question(question("high", False), given.append)
    talking.speaker.stop()
    talking.say("May I? It writes a file.")
    talking._on_began()
    talking._on_heard("Yes.", False)
    assert given == []                                              # and still no spoken yes to a high risk


def test_what_is_said_to_someone_else_when_she_is_silent_stays_unheard(app, talking):
    talking.speaker.stop()
    did = []
    talking.hear = lambda text, typed: did.append(text)
    talking.hearing.talking_until = 0
    talking._on_heard("Pass me the salt.", False)
    assert did == []


def test_on_a_call_the_other_end_is_meant_unless_she_is_named(app, talking):
    did = []
    talking.hear = lambda text, typed: did.append(text)
    talking.speaker.stop()
    talking.on_call = ["Teams"]
    talking._on_heard("Can you send it on Friday?", True)
    talking._on_heard("Aurelia, show the graph.", True)
    assert did == ["Aurelia, show the graph."]
    talking.say("It is up.")
    assert "It is up." not in talking.voice.said                    # it stands on the screen only
    played = []
    talking.sounds.on, talking.sounds.played, talking.sounds._broken = True, played.append, True
    talking.turn.tick(0)
    talking.sounds.play("lock")
    talking.sounds.play("warning")
    assert played == ["warning"]


def test_late_at_night_she_is_softer_and_slower(app, talking):
    talking.speaker.stop()
    talking.say("Now.")
    assert talking.voice.manner is None or talking.voice.manner == (1.0, 1.0)
    talking.voice.over()
    talking.turn.hour = lambda: 23
    talking.say("Good night.")
    assert talking.voice.manner[0] < 1 and talking.voice.manner[1] < 1 and talking.sounds.soft < 1
    assert "late" in talking.turn.context()


def test_who_whispers_is_answered_in_captions_and_who_types_afterwards_is_not(app, talking):
    talking.speaker.stop()
    talking.hearing.last = Heard(300.0, 0.02, 1.2)
    talking._on_heard("Aurelia, what time is it?", True)
    assert len(talking.voice.said) == 1 and talking.speaker.current      # nothing aloud: it stands on the screen
    talking.speaker.stop()
    talking.hear("what time is it", typed=True)
    assert len(talking.voice.said) == 2


def test_who_speaks_quietly_is_answered_quietly(app, talking):
    talking.speaker.stop()
    for level in (2000.0, 2100.0, 1900.0, 700.0):
        talking.hearing.last = Heard(level, 0.8, 1.0)
        talking._on_heard("Aurelia, what time is it?", True)
    assert talking.voice.manner[0] < 0.7 and talking.voice.now
    talking.hearing.last = Heard(2000.0, 0.8, 1.0)
    talking._on_heard("Aurelia, what time is it?", True)
    assert talking.voice.manner == (1.0, 1.0)


def test_whisper_mode_by_word(app, talking):
    talking.hear("whisper mode", typed=False)
    assert talking.turn.whispering and talking.hearing.detector.keen < 1 and natural.style.loud < 0.5
    talking.speaker.stop()
    talking.say("Like this.")
    assert talking.voice.now == "Like this." and talking.voice.manner[0] < 0.5          # soft, and not silent
    talking.hear("speak normally", typed=False)
    assert not talking.turn.whispering and talking.hearing.detector.keen == 1 and natural.style.loud == 1.0
    for words in ("quieter", "quiet", "mute", "speak slower", "speak up", "go on"):
        assert (order := understand(words)) is None or not order.name.startswith("duplex")


def test_switched_off_she_stops_at_any_sound_as_before_and_nothing_of_it_stays(app, talking):
    talking.turn.hour = lambda: 23
    talking.turn.tick(0)
    talking.features.switch("duplex", False)
    assert talking.turns is None and talking.hearing.duplex is None and natural.tap is None and natural.style.loud == 1.0 and talking.sounds.soft == 1.0
    assert talking.hearing.detector.guard > 1                       # she tells herself from others by loudness again
    talking._on_began()
    assert talking.voice.now is None and talking.cuts and talking.hearing.detector.guard == 1.0 and talking.hearing.talking_until > time.monotonic()
    talking._on_heard("Mm-hm.", False)                              # no fault without it


def test_it_opens_no_microphone(app, talking):
    assert talking.microphone is None and talking.hearing.mode == "off" and talking.listen == "off"
    talking.hear("whisper mode", typed=True)
    assert talking.microphone is None and talking.hearing.mode == "off"
    natural.tap.add("a", np.ones(480, "<i2").tobytes(), 24000)
    assert not talking.hearing.duplex.played.recent()               # and without one nothing of hers is kept either


def test_a_storyline_she_reads_is_cut_too(app, talking):
    talking.speaker.stop()
    director, voice = talking.manager.director, Loud()
    director._voice = voice
    director.brief(RECAP, [Beat(id="a", say="A long story begins here."), Beat(id="b", say="And ends.")], True)
    assert voice.now
    talking._on_began()
    assert voice.ducked < 1
    talking._on_heard("Right.", False)
    assert voice.now and voice.ducked == 1
    talking._on_began()
    talking._on_heard("Skip that.", False)
    assert voice.now is None and not director.active


@pytest.mark.parametrize("said, sound, stops", [("Yeah, skip that, just show the graph.", talk(1.4, seed=8, loud=2500, rests=False), True), ("Mm-hm.", talk(0.36, seed=2, loud=2500, hum=True, rests=False), False)])
def test_all_of_it_from_the_sound_in_the_room_to_what_she_does(app, talking, said, sound, stops):
    """Her voice comes back from the loudspeaker all the while; somebody speaks at second five."""
    clock, hearing, did, seen = Clock(), talking.hearing, [], []
    hearing.duplex = Duplex(Played(clock), clock)
    natural.tap._played = hearing.duplex.played
    reader = Reader(said)
    hearing._make = lambda: reader
    talking.hear = lambda text, typed: did.append(text)
    hearing.mode = "open"
    hearing.start()
    talking.voice.stop = lambda stop=talking.voice.stop: (stop(), seen.append((round(clock.now - 1000, 1), "stop")))

    def take(t, heard):
        hearing.feed(heard.tobytes())
        app.processEvents()
        state = "held" if talking.voice.held else "ducked" if talking.voice.ducked < 1 else "speaks" if talking.voice.now else "silent"
        if not seen or seen[-1][1] != state:
            seen.append((round(t, 1), state))
        time.sleep(0.004)
    Scene(seconds=8, strength=0.3).add(sound, 5.0).play(hearing.duplex, clock, take)
    assert until(app, lambda: did or not stops)
    states = [state for _, state in seen]
    assert seen[0][1] == "speaks" and seen[1][1] == "ducked" and 5.0 < seen[1][0] <= 5.4       # not a moment before anybody spoke
    if stops:
        assert did == ["show the graph."] and states[2] == "held" and seen[2][0] <= 5.8 and talking.voice.now is None
    else:
        assert did == [] and states == ["speaks", "ducked", "speaks"] and reader.read_so_far == 1


@pytest.mark.parametrize("typed", ["what time is it", "whisper mode off"])
def test_what_is_typed_after_hold_on_is_answered_at_once(app, talking, typed):
    talking._on_began()
    talking._on_heard("Hold on.", False)
    assert talking.voice.held
    until = talking.hearing.talking_until
    talking.hear(typed, typed=True)
    assert not talking.voice.held and len(talking.voice.said) == 2 and talking.voice.now == talking.voice.said[-1] and "The second" not in talking.voice.now
    assert talking.cuts == ["The report …"] and not talking.turn._lost.isActive() and talking.hearing.talking_until == until      # and typing opens no ear


def test_leave_it_open_is_not_open(app, talking):
    did = []
    talking.hear = lambda text, typed: did.append(text)
    talking._on_began()
    talking._on_heard("Leave it open.", False)
    assert did == ["Leave it open."]
