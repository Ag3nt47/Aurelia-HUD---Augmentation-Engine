"""Her sounds: each its own, short, one at a time, and from the side where it happens."""

import time
import wave

import numpy as np
import pytest

from aurelia.hud import sounds as module
from aurelia.hud.sounds import KEPT, NAMES, RATE, Sounds, beside, make, placed, side_of, write
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


@pytest.fixture(scope="module")
def made():
    return make()


@pytest.fixture
def sounds(tmp_path):
    ours = Sounds(tmp_path)
    ours.heard = []
    ours.played = ours.heard.append
    ours._broken = True                         # no loudspeaker here
    return ours


def middle_pitch(part):
    """Where the weight of it lies: a growl has many tones, and the loudest of them alone says little."""
    power = np.square(np.abs(np.fft.rfft(part * np.hanning(len(part)))))
    return (np.fft.rfftfreq(len(part), 1 / RATE) * power).sum() / power.sum()


def test_every_name_has_a_sound_of_its_own_and_none_lasts(made):
    assert set(made) == set(NAMES)
    for name in ("finished", "snap", "lock", "warning", "timer", "fallback", "online"):
        assert len(made[name]) / RATE <= 0.6 and np.isfinite(made[name]).all(), name
    prints = {name: tuple(np.round(sound[:4000:50], 3)) for name, sound in made.items()}
    assert len(set(prints.values())) == len(NAMES)


def test_going_offline_falls_and_coming_back_rises(made):
    pitches = {name: (middle_pitch(made[name][:int(0.085 * RATE)]), middle_pitch(made[name][int(0.2 * RATE):])) for name in ("fallback", "online")}
    assert pitches["fallback"][0] > pitches["fallback"][1] * 1.3 and pitches["online"][1] > pitches["online"][0] * 1.3


def test_they_are_deep_and_none_is_much_louder_than_another(made):
    loudest = {}
    for name, sound in made.items():
        power = np.square(np.abs(np.fft.rfft(sound)))
        pitch = np.fft.rfftfreq(len(sound), 1 / RATE)
        assert power[pitch > 3000].sum() < 0.2 * power.sum(), name              # no glass, no bells
        assert np.abs(sound).max() <= 0.81 and abs(sound[-1]) < 0.01, name
        loudest[name] = max(np.sqrt(np.square(sound[at:at + 2205]).mean()) for at in range(0, max(1, len(sound) - 2204), 1100))
    assert max(loudest.values()) <= 0.27


def test_a_side_is_louder_there_and_the_whole_as_loud_as_ever():
    tone = np.sin(np.arange(4000) / 5) * 0.8
    whole = [np.square(placed(tone, side)).sum() for side in (-1, -0.5, 0, 0.5, 1)]
    left, right = np.abs(placed(tone, -1)).max(axis=0)
    assert max(whole) / min(whole) < 1.001 and left > 2 * right > 0 and np.abs(placed(tone, 1)).max() <= 1
    assert [side_of(x, 0, 1920) for x in (0, 500, 960, 1400, 1920, 9000)] == [-1, -0.5, 0, 0.5, 1, 1]
    assert side_of(-1000, -1920, 3840) == -0.5          # a screen to the left of the first


def test_the_files_have_two_ears(tmp_path):
    files = write(tmp_path)
    out = beside(files["snap"], -1)
    with wave.open(str(out)) as file:
        assert file.getnchannels() == 2
        both = np.frombuffer(file.readframes(file.getnframes()), "<i2").reshape(-1, 2).astype(float)
    assert np.square(both[:, 0]).sum() > 4 * np.square(both[:, 1]).sum()
    assert beside(files["snap"], 0) == files["snap"] and beside(files["snap"], -1) == out


def test_one_at_a_time_and_a_warning_goes_first(sounds):
    assert sounds.play("finished") and not sounds.play("open") and not sounds.play("timer")
    assert sounds.play("warning") and not sounds.play("online") and sounds.heard == ["finished", "warning"]
    time.sleep(0.5)
    assert sounds.play("open") and not sounds.play("open")


def test_off_is_off_for_the_new_ones_too(sounds):
    sounds.on = False
    assert not any(sounds.play(name, at=0) for name in NAMES) and sounds.heard == []
    sounds.on, sounds.quiet = True, True
    assert not sounds.play("warning")
    sounds.quiet, sounds.soft = False, 0.0              # on a call
    assert not sounds.play("finished") and sounds.play("warning")


def test_few_are_kept_ready_and_the_lighter_one_is_ended(sounds, monkeypatch):
    class Effect:
        def __init__(self): self.stopped = 0
        def setVolume(self, loud): self.loud = loud
        def play(self): pass
        def stop(self): self.stopped += 1

    monkeypatch.setattr(module, "GAPS", dict.fromkeys(NAMES, 0.0))
    monkeypatch.setattr(module, "BLINK", 0.0)
    monkeypatch.setattr(module, "ALONE", {"finished": 5.0})
    monkeypatch.setitem(__import__("sys").modules, "PySide6.QtMultimedia", type("M", (), {"QSoundEffect": type("E", (Effect,), {"setSource": lambda self, url: None}), "QMediaDevices": type("D", (), {"defaultAudioOutput": staticmethod(lambda: type("O", (), {"isNull": lambda self: False})())})}))
    sounds._broken = False
    sounds._side = lambda name, at: at or 0.0
    for name in ("lock", "open", "close", "click", "snap", "detail", "done"):
        for side in (-1, -0.5, 0, 0.5, 1):
            assert sounds.play(name, side)
    assert len(sounds._made) == KEPT and not sounds._broken
    sounds.play("finished")
    lighter = sounds._now
    sounds.play("warning")
    assert lighter.stopped == 1 and sounds._now.loud == pytest.approx(0.34)


def test_a_window_is_heard_from_its_side(app, helper):
    heard = []
    helper.sounds.played = lambda name: heard.append((name, helper.sounds.side))
    helper.sounds.on = True
    helper.sounds._broken = True
    wide = app.primaryScreen().virtualGeometry()
    helper.sounds.play("snap", wide.left() + 5)
    time.sleep(0.05)
    helper.sounds.play("open", wide.right() - 5)
    assert heard == [("snap", -1.0), ("open", 1.0)]


def test_the_line_out_of_the_house_is_heard_once_it_is_really_gone(app, helper):
    line, heard, told = helper.features["cues"], [], []
    helper.sounds.play = lambda name, at=None: heard.append(name) or True
    helper.manager.caption.say = lambda text, **more: told.append(text)
    line._settles.setInterval(60)
    gone, there = type("R", (), {"name": "Disconnected"}), type("R", (), {"name": "Online"})
    line._changed(gone)
    line._changed(there)                                # back at once: not worth a sound
    until(app, lambda: False, 0.15)
    assert heard == []
    line._changed(gone)
    assert until(app, lambda: heard == ["fallback"])
    line._changed(there)
    assert until(app, lambda: heard == ["fallback", "online"]) and told == ["The network is gone.", "The network is back."] and helper.said == []
