"""She hears a person while she speaks: her own voice is taken out of the microphone, and what is said into her sentence is
understood. All sound here is made (made_voices.py): no microphone, no recording."""

import threading
import time

import numpy as np
import pytest

from aurelia.mind import manner, natural
from aurelia.mind.duplex import Duplex, Played, lateness
from aurelia.mind.turns import finished, meant
from aurelia.mind.voice import SURE_MS, Detector, Hearing
from made_voices import RATE, Clock, noise, room, talk

CHUNK = 1600                            # a tenth of a second, as a microphone gives it


def slower(sound):
    return np.interp(np.arange(int(len(sound) / 1.5)) * 1.5, np.arange(len(sound)), sound)


class Scene:
    """She speaks from second one; the microphone hears her by way of the room, and whoever is added."""

    def __init__(self, seconds=9, strength=0.3, late=0.18, rings=0.35, seed=5):
        self.count, self.hers = seconds * RATE, talk(seconds - 1.5, pitch=210, seed=seed, rate=24000)
        said = np.zeros(self.count)
        low = slower(self.hers)
        said[RATE:RATE + len(low)] = low[:self.count - RATE]
        self.mic = room(said, late, strength, rings) + noise(seconds)

    def add(self, sound, at):
        self.mic[int(at * RATE):int(at * RATE) + len(sound)] += sound
        return self

    def play(self, duplex, clock, take, stop_at=99.0):
        given = 0
        for k in range(self.count // CHUNK):
            clock.now += CHUNK / RATE
            t = (k + 1) * CHUNK / RATE
            want = int((t - 0.9) * 24000)               # the loudspeaker takes its sound a tenth of a second ahead
            if t >= 1.0 and given < want and t < stop_at:
                duplex.played.add("sentence", self.hers[given:want].astype("<i2").tobytes())
                given = want
            take(t, np.clip(self.mic[k * CHUNK:(k + 1) * CHUNK], -32767, 32767).astype(np.int16))


def onsets(scene):
    """When somebody is taken to begin to speak, and the sound that is left."""
    clock, detector, found, left = Clock(), Detector(), [], []
    duplex = Duplex(Played(clock), clock)

    def take(t, sound):
        clean = duplex.feed(sound)
        left.append(clean)
        if detector.feed(clean)[1]:
            found.append(t)
    scene.play(duplex, clock, take)
    return found, np.concatenate(left).astype(float), duplex


@pytest.mark.parametrize("strength, late, rings", [(0.0, 0.1, 0.2), (0.1, 0.05, 0.2), (0.3, 0.18, 0.35), (0.6, 0.4, 0.6), (1.0, 0.18, 0.35)])
def test_her_own_voice_from_the_loudspeaker_does_not_interrupt_her(strength, late, rings):
    found, left, duplex = onsets(Scene(strength=strength, late=late, rings=rings))
    assert found == []
    assert duplex.path == ("echo" if strength else "apart")
    if strength:
        assert abs(duplex.late - (late + 0.0) * RATE) < 200            # and she knows how late she comes back


def test_without_it_she_would():
    """What this is for: the same sound, by loudness alone."""
    detector = Detector()
    assert detector.feed(np.clip(Scene(strength=0.3).mic, -32767, 32767).astype(np.int16))[1]


@pytest.mark.parametrize("strength", [0.0, 0.1, 0.3, 0.6])
def test_a_person_is_heard_over_her_within_half_a_second(strength):
    found, left, _ = onsets(Scene(strength=strength).add(talk(1.4, seed=8, loud=2000), 5.0))
    assert len(found) == 1 and 5.0 < found[0] <= 5.5
    during, before = left[int(5.1 * RATE):int(6.3 * RATE)], left[int(4.0 * RATE):int(4.9 * RATE)]
    assert np.sqrt(np.mean(during ** 2)) > 800 > 5 * np.sqrt(np.mean(before ** 2)) or strength == 0.6


def test_a_loudspeaker_that_is_switched_on_later_is_noticed_and_taken_back():
    scene = Scene(strength=0.0, seconds=10)
    loud = Scene(strength=0.5, seconds=10)
    scene.mic[5 * RATE:] = loud.mic[5 * RATE:]
    clock, back = Clock(), []
    duplex = Duplex(Played(clock), clock)
    scene.play(duplex, clock, lambda t, sound: (duplex.feed(sound), duplex.retracted and back.append(t)))
    assert duplex.path == "echo" and back and 5.0 < back[0] < 6.3


def test_sound_goes_through_untouched_while_she_is_silent():
    clock = Clock()
    duplex, sound = Duplex(Played(clock), clock), noise(1, loud=900).astype(np.int16)
    assert duplex.feed(sound) is sound


def test_nothing_is_lost_where_it_begins_and_ends():
    """With headphones, what comes out is what went in, sample for sample, one step later while she speaks."""
    scene = Scene(strength=0.0, seconds=8)
    clock, out, put = Clock(), [], []
    duplex = Duplex(Played(clock), clock)
    duplex.path = "apart"
    scene.play(duplex, clock, lambda t, sound: (put.append(sound), out.append(duplex.feed(sound))), stop_at=3.0)
    put, out = np.concatenate(put), np.concatenate(out)
    assert len(put) == len(out) and np.abs(put.astype(int) - out).max() <= 2


def test_the_lateness_of_a_sound_is_found():
    far = talk(1.8, seed=2)
    near = far[len(far) - RATE - 3000:len(far) - 3000] * 0.2 + noise(1, 100)[:RATE]
    late, clear = lateness(near, far)
    assert late == 3000 and clear > 2.4
    assert lateness(talk(1.0, seed=77)[:RATE], far)[1] < 2.4


def test_what_the_loudspeaker_never_played_is_forgotten():
    clock = Clock()
    played = Played(clock)
    played.add("a", (np.ones(24000) * 1000).astype("<i2").tobytes())
    clock.now += 0.25
    played.over("a")
    start = int(1000 * RATE)
    assert played.between(start + 2000, 1000).min() > 900 and not played.between(start + 5000, 5000).any()
    assert played.recent()
    clock.now += 3
    assert not played.recent()


# -- the whole ear ---------------------------------------------------------------------------------------------------------
class Reader:
    """Stands for the recogniser: says what it was told to, and how often it was asked."""

    def __init__(self, *texts):
        self.texts, self.read_so_far = list(texts), 0

    def read(self, sound):
        self.read_so_far += 1
        return self.texts.pop(0) if self.texts else ""


def ear(*texts):
    log, reader = [], Reader(*texts)
    hearing = Hearing(lambda: reader, heard=lambda text, addressed: log.append(("heard", text, addressed)), began=lambda: log.append("began"))
    hearing.sure, hearing.nothing = lambda: log.append("sure"), lambda: log.append("nothing")
    hearing.mode = "open"
    hearing.start()
    return hearing, log, reader


def say(hearing, *sounds, wait=0.03):
    for sound in sounds:
        for k in range(0, len(sound), CHUNK):
            hearing.feed(np.clip(sound[k:k + CHUNK], -32767, 32767).astype(np.int16).tobytes())
        time.sleep(wait)


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_a_long_sound_wants_the_floor_and_a_hum_does_not():
    hearing, log, _ = ear("Mm-hm.", "Tell me about the other one.")
    say(hearing, noise(1), talk(0.36, seed=2, hum=True, rests=False) + noise(0.36)[:int(0.36 * RATE)], noise(1.2))
    assert wait_for(lambda: len(log) >= 2)
    assert "began" in log and "sure" not in log
    say(hearing, talk(1.2, seed=8, rests=False), noise(1.2))
    assert wait_for(lambda: len(log) >= 5) and log[2:4] == ["began", "sure"]
    hearing.stop()
    assert SURE_MS >= 450


def test_a_complete_sentence_is_taken_after_a_short_rest():
    hearing, log, reader = ear("Aurelia, show me the graph.")
    say(hearing, noise(0.5), talk(1.0, seed=8, rests=False), noise(0.4))       # less than the long rest that ends any speech
    assert wait_for(lambda: ("heard", "Aurelia, show me the graph.", True) in log)
    say(hearing, noise(1.0))
    time.sleep(0.1)
    assert reader.read_so_far == 1 and sum(isinstance(x, tuple) for x in log) == 1
    hearing.stop()


def test_who_rests_in_the_middle_is_let_finish_and_read_once_more_only_when_more_came():
    hearing, log, reader = ear("Aurelia, open the", "Aurelia, open the big report.")
    say(hearing, noise(0.5), talk(0.8, seed=8, rests=False), noise(0.45))
    assert wait_for(lambda: reader.read_so_far == 1)
    say(hearing, talk(0.8, seed=9, rests=False), noise(0.45), wait=0.1)
    assert wait_for(lambda: ("heard", "Aurelia, open the big report.", True) in log)
    assert ("heard", "Aurelia, open the", True) not in log
    hearing.stop()


def test_an_open_sentence_that_goes_no_further_is_not_read_twice():
    hearing, log, reader = ear("Aurelia, look at the")
    say(hearing, noise(0.5), talk(0.8, seed=8, rests=False), noise(0.45), noise(0.8))
    assert wait_for(lambda: any(isinstance(x, tuple) for x in log)) and reader.read_so_far == 1
    hearing.stop()


def test_noise_that_was_no_speech_is_told():
    hearing, log, _ = ear("")
    say(hearing, noise(0.5), talk(0.6, seed=8), noise(1.2))
    assert wait_for(lambda: "nothing" in log)
    hearing.stop()


def test_with_a_voice_that_cannot_be_taken_out_only_words_interrupt_until_headphones_are_likely():
    hearing, log, _ = ear("What is this?", "And that?")
    hearing.hers(True, tapped=False)
    assert hearing.unsure and hearing.detector.guard > 2
    say(hearing, noise(0.5), talk(1.0, seed=8, loud=6000, rests=False), noise(1.0))
    assert wait_for(lambda: log) and "began" not in log
    say(hearing, noise(14))
    assert not hearing.unsure
    say(hearing, talk(1.0, seed=8, loud=6000, rests=False), noise(1.0))
    assert wait_for(lambda: "began" in log)
    hearing.hers(False)
    assert hearing.detector.guard == 1.0 and not hearing.unsure
    hearing.stop()


def test_closing_waits_for_nobody():
    hearing = Hearing(lambda: None, heard=lambda *a: None)
    hearing.start()
    hearing.mode = "open"
    for _ in range(12):
        hearing._put(np.zeros(RATE, np.int16), True)
    done = threading.Thread(target=hearing.stop, daemon=True)
    done.start()
    done.join(2)
    assert not done.is_alive()


# -- what is meant ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, kind, rest", [
    ("Mm-hm.", "agree", ""), ("mhm", "agree", ""), ("Uh-huh.", "agree", ""), ("Right.", "agree", ""), ("Yeah, okay.", "agree", ""), ("Oh, I see.", "agree", ""), ("...", "agree", ""),
    ("Yeah, skip that, just show the graph.", "stop", "show the graph."), ("skip that show me the graph", "stop", "show me the graph"), ("Never mind. What time is it?", "stop", "What time is it?"),
    ("I don't need that, compare these instead.", "stop", "compare these."), ("Stop.", "stop", ""), ("Okay, stop it, please.", "stop", ""), ("That's enough, thanks.", "stop", ""), ("Stop talking. Open Word.", "stop", "Open Word."),
    ("Hold on.", "wait", ""), ("Wait, wait a second.", "wait", ""), ("Wait, what was that number?", "words", "what was that number?"),
    ("Stop the server from crashing.", "words", "Stop the server from crashing."), ("Skip this song", "words", "Skip this song"), ("Right, and the third one?", "words", "Right, and the third one?"),
    ("yeah but what about the second one", "words", "yeah but what about the second one"), ("Good morning", "words", "Good morning"),
])
def test_what_somebody_means_who_speaks_while_she_does(text, kind, rest):
    turn = meant(text)
    assert (turn.kind, turn.rest) == (kind, rest)


@pytest.mark.parametrize("text, understood, over", [("Show me the graph.", False, True), ("open word", True, True), ("open the", False, False), ("open the.", False, False), ("I was thinking...", False, False),
                                                    ("what about", False, False), ("so it is", False, False), ("stop", False, True), ("the blue one", False, False), ("", False, False)])
def test_when_a_sentence_sounds_complete(text, understood, over):
    assert finished(text, understood) is over


# -- how she speaks -------------------------------------------------------------------------------------------------------------
def test_a_whisper_is_told_from_a_voice_and_from_a_hum():
    for seed in range(4):
        assert manner.listen(talk(1.2, seed=seed, whispered=True) + noise(1.2)).whispered
        for pitch in (100, 150, 220):
            assert not manner.listen(talk(1.2, pitch=pitch, seed=seed) + noise(1.2)).whispered
    assert not manner.listen(talk(0.5, hum=True)).whispered
    assert not manner.listen(np.zeros(100, np.int16)).whispered and not manner.listen(np.zeros(RATE, np.int16)).whispered


def test_quietly_is_quieter_than_this_person_usually_is():
    usual = manner.Usual()
    soft, plain = manner.Heard(500.0, 0.8, 1.0), manner.Heard(2000.0, 0.8, 1.0)
    assert not usual.quiet(soft)                    # nothing is known of them yet
    usual = manner.Usual()
    assert [usual.quiet(plain) for _ in range(3)] == [False] * 3
    assert usual.quiet(soft) and not usual.quiet(plain)
    for _ in range(40):
        usual.quiet(soft)
    assert not usual.quiet(soft)                    # that is how they speak now


def test_softer_at_night_and_to_a_soft_voice_and_silent_on_a_call():
    day, night = manner.manner(14), manner.manner(23)
    assert day == manner.Manner() and night.loud < 1 and night.pace < 1 and night.effects < 1 and not night.captions
    assert [manner.late(hour) for hour in (21, 22, 0, 6, 7)] == [False, True, True, True, False]
    assert manner.manner(23, quietly=True).loud == manner.QUIETLY.loud < night.loud         # the softer of both, not both
    assert manner.manner(14, soft=True).loud < manner.QUIETLY.loud and not manner.manner(14, soft=True).captions
    assert manner.manner(14, whispered=True).captions
    call = manner.manner(14, on_call=True)
    assert call.captions and call.effects == 0
    assert manner.for_a_model(day) == "" == manner.for_a_model(call) and "softly" in manner.for_a_model(night)


# -- her voice --------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def stream(monkeypatch):
    from PySide6.QtWidgets import QApplication
    keep = QApplication.instance() or QApplication([])
    monkeypatch.setattr(natural.style, "loud", 1.0)
    made = natural._Stream(None)
    made.keep = keep
    return made


def loudness(sound):
    return float(np.abs(np.frombuffer(sound, "<i2").astype(int)).max()) if sound else 0.0


def test_she_turns_down_without_a_click_holds_her_place_and_goes_on_from_there(stream):
    ramp = np.repeat(np.arange(1, 201), 240).astype("<i2") * 100          # every 10 ms one louder: one sees where she is
    stream.feed(ramp.tobytes(), True)
    assert loudness(stream.readData(4800)) == 1000
    stream.duck = 0.25
    first = np.frombuffer(stream.readData(960), "<i2")
    assert first[0] > 1000 and abs(first[-1] - 1200 * 0.25) < 10 and np.abs(np.diff(first)).max() < 110
    stream.paused = True
    stream.readData(960)
    assert all(not any(stream.readData(960)) for _ in range(20)) and not stream.atEnd() and stream.bytesAvailable() > 0
    stream.duck, stream.paused = 1.0, False
    back = np.frombuffer(stream.readData(2880), "<i2")
    assert back[-1] == 2000                                             # the 20th step: nothing of it was skipped but the fading
    assert stream.given == 4800 + 960 + 960 + 2880


def test_what_is_played_is_listened_to_as_loud_as_it_is(stream, monkeypatch):
    class Tap:
        got = b""

        def add(self, of, sound, rate):
            Tap.got += sound
            assert of is stream and rate == 24000
    monkeypatch.setattr(natural, "tap", Tap())
    monkeypatch.setattr(natural.style, "loud", 0.5)
    stream._loud = 0.5
    stream.feed((np.ones(2400) * 8000).astype("<i2").tobytes(), True)
    out = stream.readData(9600)
    assert Tap.got == out and loudness(out) == 4000


def test_her_voice_is_held_and_tells_how_far_it_got(stream):
    voice, done = natural.NaturalVoice(), []
    assert voice.hold(True) is False and voice.so_far() == ""           # nothing is being said
    voice._text, voice._done, voice._buffer = "One two three four.", lambda: done.append(1), stream
    stream.feed(bytes(2 * 9600), True)
    stream.readData(2 * 4800)
    assert voice.so_far() == "One two"
    voice.duck(0.25)
    assert voice.hold(True) and stream.paused and stream.duck == 0.25
    assert voice.hold(False) and not stream.paused
    voice.stop()
    assert voice._duck == 1.0 and voice.so_far() == "" and done == []


@pytest.mark.parametrize("text, kind, rest", [("leave it open", "words", "leave it open"), ("Forget it is raining.", "words", "Forget it is raining."), ("ignore that is what he said", "words", "ignore that is what he said"), ("Leave it, open the map", "stop", "open the map"),
                                              ("forget about it and open the map", "stop", "open the map"), ("leave it now", "stop", ""), ("drop it.", "stop", ""), ("skip that show me the graph", "stop", "show me the graph"), ("stop everything", "stop", ""),
                                              ("Stop everything now.", "stop", ""), ("stop everything in the kitchen", "words", "stop everything in the kitchen")])
def test_a_whole_sentence_is_not_cut_into_a_stop_and_a_rest(text, kind, rest):
    assert (meant(text).kind, meant(text).rest) == (kind, rest)
