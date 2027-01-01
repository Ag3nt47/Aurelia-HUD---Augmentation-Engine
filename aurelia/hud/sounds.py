"""A sound for each kind of thing Aurelia does. Made here, note by note: no recordings.

They tell apart by ear what happened, and all come from one large machine with a voice of its own: it growls while it scans, mutters
when it has found something, comes down hard on what it locks on to, and barks twice for a warning. Deep and rich, with no
tune and a short hall around it. Quieter still while she speaks, and off with one switch.

Each comes from where it happens: from the left for a window at the left edge, from the right for one at the right. And there
is one at a time: what weighs more ends what weighs less, and what comes in the same moment and weighs less is left out.
"""

from __future__ import annotations

import logging
import time
import wave
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Optional

import numpy as np

log = logging.getLogger("aurelia.hud")
RATE = 44100
VERSION = "3"
#: The least time between two of the same kind, in seconds.
GAPS = {"lock": 0.35, "detail": 0.16, "scan": 1.5, "open": 0.25, "close": 0.25, "click": 0.05, "type": 0.3, "deeper": 2.0, "notice": 2.0, "warning": 3.0,
        "finished": 1.0, "snap": 0.2, "timer": 3.0, "fallback": 8.0, "online": 8.0}
UNDER_SPEECH = 0.35
#: What weighs more than the rest, and how long each has the ear for itself, in seconds. All others: 0, and a blink.
WEIGHT = {"warning": 3, "ask": 3, "timer": 2, "fallback": 2, "online": 2, "finished": 2, "ignore": 2, "back": 2, "notice": 1}
ALONE = {"warning": 0.45, "ask": 0.3, "timer": 0.45, "fallback": 0.45, "online": 0.3, "finished": 0.35, "notice": 0.2}
BLINK = 0.03
SIDE = 0.6                      # a window at the very edge is heard this far to the side, never in one ear alone
KEPT = 24                       # so many are held ready to play, the last used ones


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(RATE * seconds)) / RATE


def _fade(sound: np.ndarray, rise: float = 0.004, fall: float = 0.02) -> np.ndarray:
    up, down = max(1, int(RATE * rise)), max(1, int(RATE * fall))
    sound = sound.copy()
    sound[:up] *= np.linspace(0, 1, up)
    sound[-down:] *= np.linspace(1, 0, down)
    return sound


def air(seconds: float, low: float, high: float, swell: float = 0.5, seed: int = 7) -> np.ndarray:
    """Breath: noise whose colour moves from ``low`` to ``high``."""
    n = int(RATE * seconds)
    noise = np.random.default_rng(seed).normal(size=n)
    out, a, b = np.zeros(n), 0.0, 0.0
    cut = np.exp(np.linspace(np.log(low), np.log(high), n))
    f = 2 * np.sin(np.pi * cut / RATE)
    for i in range(n):                  # a small resonant filter
        a += f[i] * b
        b += f[i] * (noise[i] - a - 0.7 * b)
        out[i] = b
    t = np.linspace(0, 1, n)
    return out / (np.abs(out).max() + 1e-9) * np.where(t < swell, t / swell, (1 - t) / (1 - swell)) ** 1.5


def line(*parts: tuple[float, float, np.ndarray]) -> np.ndarray:
    """Puts sounds on one line: (when, how loud, sound)."""
    whole = np.zeros(max(int(RATE * at) + len(sound) for at, _, sound in parts))
    for at, loud, sound in parts:
        start = int(RATE * at)
        whole[start:start + len(sound)] += loud * sound
    return whole


def hard(sound: np.ndarray, drive: float = 2.0) -> np.ndarray:
    """Driven against its limit: the grit of a machine, and what lets a low note be heard on small loudspeakers."""
    return np.tanh(drive * sound) / np.tanh(drive)


def tick(pitch: float = 1900, seconds: float = 0.012) -> np.ndarray:
    """A relay falling shut: a dry knock with no note in it."""
    t = _t(seconds)
    noise = np.random.default_rng(int(pitch)).normal(size=len(t))
    noise = np.convolve(noise, np.ones(5) / 5, "same")
    return _fade(hard((noise + 0.8 * np.sin(2 * np.pi * pitch * t)) * np.exp(-t * 420)), 0.0003, 0.003)


def steel(pitch: float, seconds: float = 0.16, dies: float = 26.0, seed: int = 3) -> np.ndarray:
    """A heavy plate that is struck: its tones stand in no simple relation, so that it is metal and no bell."""
    t = _t(seconds)
    sound = sum(loud * np.sin(2 * np.pi * pitch * ratio * t + phase) * np.exp(-t * dies * speed)
                for ratio, loud, speed, phase in ((1, 1.0, 1.0, 0), (1.47, 0.7, 1.3, 1), (2.09, 0.55, 1.7, 2), (2.56, 0.4, 2.2, 0.5), (3.43, 0.3, 3.0, 1.5), (4.91, 0.18, 4.5, 2.5)))
    strike = np.random.default_rng(seed).normal(size=len(t)) * np.exp(-t * 300)
    return _fade(hard(0.6 * sound + 0.35 * strike, 1.8), 0.0006, 0.02)


def thud(pitch: float = 68, seconds: float = 0.18, dies: float = 20.0) -> np.ndarray:
    """Weight that comes down: falls from three times as high within a few hundredths of a second."""
    t = _t(seconds)
    turn = 2 * np.pi * np.cumsum(pitch * (1 + 2.2 * np.exp(-t * 55))) / RATE
    return _fade(hard(np.sin(turn) * np.exp(-t * dies), 3.0), 0.001, 0.03)


def voice(start: float, end: float, seconds: float, mouth: tuple[float, float] = (420, 900), rough: float = 31.0, grit: float = 2.2, rise: float = 0.006) -> np.ndarray:
    """The machine's own voice: a deep growl with a throat to it. ``mouth``: where its throat stands at the beginning and at the end, in
    hertz; that it moves is what makes it speak. ``rough``: how fast it flutters. Two of them a little apart, and one an octave below."""
    n = int(RATE * seconds)
    x = np.linspace(0, 1, n)
    pitch = start * (end / start) ** x
    throat = mouth[0] * (mouth[1] / mouth[0]) ** x
    flutter = 1 + 0.012 * np.sin(2 * np.pi * rough * _t(seconds)[:n])
    out = np.zeros(n)
    for apart, loud in ((0.994, 0.6), (1.006, 0.6), (0.5, 0.5)):
        own = pitch * apart
        turn = 2 * np.pi * np.cumsum(own * flutter) / RATE
        for k in range(1, min(48, int(5200 / own.min())) + 1):
            at = k * own
            open_ = np.exp(-((at - throat) / (0.28 * throat)) ** 2) + 0.55 * np.exp(-((at - 2.7 * throat) / (0.5 * throat)) ** 2) + 0.16 / k ** 0.5
            out += loud * open_ * np.sin(k * turn + 0.7 * k * k)
    out *= 0.72 + 0.28 * np.sin(2 * np.pi * rough * _t(seconds)[:n])
    return _fade(hard(out / (np.abs(out).max() + 1e-9), grit), rise, min(0.05, seconds / 3))


def speech(*said: tuple[float, float, float], rough: float = 47.0) -> np.ndarray:
    """It says something, in no language: short syllables that are cut off hard. Each: (pitch, throat, seconds)."""
    parts, at = [], 0.0
    for n, (pitch, throat, long) in enumerate(said):
        parts.append((at, 0.9, voice(pitch, pitch * (1.06 if n % 2 else 0.95), long, (throat, throat * (0.7 if n % 2 else 1.45)), rough, 2.6, 0.003)))
        at += long + 0.007
    return line(*parts)


def room(sound: np.ndarray, tail: float = 0.16, wet: float = 0.3) -> np.ndarray:
    """A steel hall around it: what makes a short sound large. The same hall every time."""
    n = int(RATE * tail)
    t = np.arange(n) / RATE
    hall = np.random.default_rng(11).normal(size=n) * np.exp(-t * 7 / tail)
    hall = np.convolve(hall, np.ones(14) / 14, "same")          # dark, as a large one is
    hall[:int(0.008 * RATE)] = 0
    whole = len(sound) + n
    size = 1 << int(np.ceil(np.log2(whole)))
    back = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(hall, size), size)[:whole]
    out = np.zeros(whole)
    out[:len(sound)] = sound / (np.abs(sound).max() + 1e-9)
    return _fade(out + wet * back / (np.abs(back).max() + 1e-9), 0.0005, 0.03)


def make() -> dict[str, np.ndarray]:
    """One large machine that growls, mutters and strikes. Deep and rich, with no tune in any of them; what comes often is shortest."""
    made = {
        "lock": room(line((0, 0.5, speech((150, 700, 0.028), (190, 1000, 0.028), (240, 1500, 0.03))), (0.1, 1.0, thud(60, 0.17, 20)), (0.1, 0.75, voice(92, 74, 0.17, (900, 330), 38)), (0.1, 0.35, steel(310, 0.15, 30)))),
        "detail": line((0, 0.5, tick(1250)), (0.004, 0.55, voice(210, 190, 0.034, (1300, 800), 70))),
        "scan": room(line((0, 0.75, voice(58, 76, 0.4, (260, 1500), 17, 1.8, 0.05)), *((0.05 * n + 0.03, 0.22, voice(300 + 60 * (n * 5 % 7), 290 + 60 * (n * 3 % 7), 0.022, (1500, 900), 80)) for n in range(7))), 0.12),
        "found": room(line((0, 0.75, speech((130, 620, 0.045), (130, 1100, 0.035), (196, 1350, 0.075))), (0.1, 0.7, thud(70, 0.14, 24)))),
        "deeper": room(line((0, 0.85, voice(110, 52, 0.26, (1100, 210), 24)), (0.1, 0.7, thud(48, 0.2, 15)))),
        "open": line((0, 0.6, voice(88, 150, 0.1, (380, 1300), 55)), (0.09, 0.6, tick(1200)), (0.09, 0.6, thud(84, 0.09, 34))),
        "close": line((0, 0.6, voice(150, 84, 0.1, (1300, 340), 55)), (0.085, 0.45, tick(900)), (0.085, 0.6, thud(70, 0.09, 34))),
        "notice": room(line((0, 0.8, speech((116, 800, 0.05), (116, 1300, 0.03), (155, 900, 0.1))))),
        "warning": room(line((0, 1.0, voice(98, 92, 0.14, (1500, 700), 62, 3.6)), (0.175, 1.0, voice(82, 69, 0.24, (1400, 420), 62, 3.6)), (0, 0.6, thud(58, 0.16, 18)), (0.175, 0.7, thud(50, 0.24, 13))), 0.15, 0.26),
        "ask": room(speech((120, 600, 0.05), (150, 900, 0.05), (205, 1300, 0.11)), 0.12),
        "done": room(line((0, 0.6, speech((130, 900, 0.045), (98, 620, 0.06))), (0.11, 1.0, thud(56, 0.24, 14)), (0.11, 0.7, voice(65, 62, 0.24, (700, 240), 19, 1.8)), (0.11, 0.3, steel(233, 0.2, 20)))),
        "fail": room(line((0, 0.85, voice(86, 78, 0.1, (800, 480), 44, 3.0)), (0.12, 0.95, voice(69, 46, 0.24, (620, 180), 33, 3.0))), 0.12),
        "fallback": room(line((0, 0.85, voice(124, 118, 0.1, (1500, 1300), 40)), (0.09, 0.95, voice(118, 41, 0.34, (1100, 150), 21))), 0.1, 0.22),       # the main power runs down, and the other one takes over
        "click": line((0, 0.9, tick(1100, 0.014)), (0.002, 0.4, thud(120, 0.035, 80))),
        "type": line(*((at, loud, tick(pitch, 0.01)) for at, loud, pitch in ((0, 0.6, 900), (0.055, 0.45, 1150), (0.1, 0.6, 820), (0.17, 0.5, 1040))), (0, 0.16, voice(96, 96, 0.18, (900, 500), 60))),
        "fetch": room(speech((240, 1500, 0.035), (170, 900, 0.04), (210, 1200, 0.03), (118, 520, 0.075)), 0.1),
        "fetched": room(line((0, 0.7, speech((118, 560, 0.04), (170, 950, 0.035), (230, 1500, 0.05))), (0.13, 0.9, thud(66, 0.16, 20)), (0.13, 0.35, steel(300, 0.16, 28)))),
        "clear": room(line((0, 0.7, voice(170, 96, 0.13, (2000, 420), 50)), (0.13, 0.7, voice(96, 128, 0.09, (420, 1500), 34)), (0.215, 0.6, tick(1500)))),       # a lens driven into focus, past it, and back
        "start": room(line((0, 0.8, voice(33, 82, 0.8, (130, 1500), 13, 2.0, 0.15)), *((at, 0.35, speech((150 + 40 * n, 800 + 200 * n, 0.035), (190 + 40 * n, 1200, 0.03))) for n, at in enumerate((0.22, 0.42, 0.58))),
                           (0.78, 1.0, thud(44, 0.5, 7)), (0.78, 0.85, voice(55, 52, 0.5, (1300, 190), 22, 2.6)), (0.78, 0.4, steel(185, 0.4, 10))), 0.3),
        "ignore": room(line((0, 0.85, voice(120, 40, 0.3, (1300, 140), 26)), (0.28, 0.8, thud(50, 0.16, 22)))),
        "back": room(line((0, 0.85, voice(44, 110, 0.24, (150, 1400), 26)), (0.23, 0.8, thud(66, 0.15, 22)), (0.23, 0.4, speech((196, 1400, 0.05))))),
        "finished": room(line((0, 0.5, speech((98, 500, 0.05), (131, 800, 0.05))), (0.11, 0.8, voice(65, 73, 0.28, (240, 800), 15, 1.7, 0.03)), (0.11, 0.8, thud(54, 0.26, 12))), 0.14),       # work she did out of sight is there: low
        "snap": line((0, 0.35, tick(900, 0.01)), (0.02, 0.8, tick(1400)), (0.02, 0.8, thud(90, 0.08, 36)), (0.02, 0.35, voice(110, 90, 0.06, (900, 400), 50))),       # a window finds its place
        "timer": room(line(*((at, 0.85, voice(131, 131, 0.085, (900, 1200), 40)) for at in (0, 0.145, 0.29)), *((at, 0.5, thud(74, 0.1, 28)) for at in (0, 0.145, 0.29))), 0.12),            # the time is up: three even strokes, nothing is wrong
        "online": room(line((0, 0.95, voice(41, 118, 0.34, (150, 1100), 21)), (0.33, 0.85, voice(118, 124, 0.12, (1300, 1500), 40)), (0.33, 0.5, thud(70, 0.12, 26))), 0.1, 0.22),           # the way out is there again: "fallback"
    }
    return {name: level(sound) for name, sound in made.items()}


def level(sound: np.ndarray, top: float = 0.8, loud: float = 0.26) -> np.ndarray:
    """All of them about equally loud to the ear: a growl that goes on weighs more than a knock that reaches as high."""
    sound = sound / (np.abs(sound).max() + 1e-9)
    size = int(RATE * 0.05)
    most = max(float(np.sqrt(np.square(sound[at:at + size]).mean())) for at in range(0, max(1, len(sound) - size + 1), size // 2))
    return sound * min(top, loud / (most + 1e-9))


#: What each one is for, for the settings and the guide.
NAMES = ("lock", "detail", "scan", "found", "deeper", "open", "close", "notice", "warning", "ask", "done", "fail", "click", "type", "fetch", "fetched", "clear", "start", "ignore", "back")
NAMES += ("fallback", "finished", "snap", "timer", "online")


def write(folder: Path) -> dict[str, Path]:
    """The sounds as small files, made once: about a second's work, and 600 kB."""
    out = {name: folder / f"{name}-{VERSION}.wav" for name in NAMES}
    if all(path.is_file() for path in out.values()):
        return out
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.wav"):            # those of an earlier version: nobody asks for them again
        if old.stem.partition("-")[0] in NAMES and old.stem.partition("-")[2][:1] != VERSION:
            old.unlink(missing_ok=True)
    for name, sound in make().items():
        with wave.open(str(out[name]), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes((sound * 32767).astype("<i2").tobytes())
    return out


def placed(sound: np.ndarray, side: float) -> np.ndarray:
    """Left and right, for a sound at ``side`` (-1 to 1): together as loud as in the middle, wherever it stands."""
    turn = (side * SIDE + 1) * np.pi / 4
    return np.stack([sound * np.cos(turn), sound * np.sin(turn)], axis=1) * np.sqrt(2) * 0.9      # 0.9: the louder ear stays under the top


def beside(path: Path, side: float) -> Path:
    """The file of this sound at one of the five places. Made from the one for the middle, the first time it is wanted."""
    if not side:
        return path
    out = path.with_name(f"{path.stem}{'r' if side > 0 else 'l'}{round(abs(side) * 2)}.wav")
    if not out.is_file():
        with wave.open(str(path), "rb") as file:
            sound = np.frombuffer(file.readframes(file.getnframes()), "<i2").astype(float)
        part = out.with_suffix(".part")
        with wave.open(str(part), "wb") as file:
            file.setnchannels(2)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(placed(sound, side).round().astype("<i2").tobytes())
        part.replace(out)
    return out


def side_of(x: float, left: float, wide: float) -> float:
    """Which of the five places a spot is heard from: -1, -0.5, 0, 0.5 or 1, over all screens together."""
    return round(min(1.0, max(-1.0, 2 * (x - left) / wide - 1)) * 2) / 2 if wide > 0 else 0.0


class Sounds:
    """``play`` on the Qt thread. ``speaking`` says whether she talks just now; ``played`` hears of each one. ``where`` tells
    for a sound's name how far to the right on the screens it happens, in the units windows are placed in, or None."""

    def __init__(self, folder: Path, on: bool = True, loud: float = 0.34, speaking: Callable[[], bool] = lambda: False, played: Callable[[str], None] = lambda name: None) -> None:
        self.folder, self.on, self.loud, self._speaking, self.played = folder, on, loud, speaking, played
        self.quiet = False                      # for as long as the screen is ignored
        self.soft = 1.0                         # less late at night; nothing on a call, where the other end would hear it, save a warning and a timer the person set
        self._last: dict[str, float] = {}
        self._made: OrderedDict[tuple[str, float], object] = OrderedDict()
        self._files: Optional[dict[str, Path]] = None
        self._broken = False
        self.where: Callable[[str], Optional[float]] = lambda name: None
        self.side = 0.0                         # where the last one came from
        self._sounding: tuple[str, float] = ("", 0.0)       # the last one, and until when it is alone
        self._now: Optional[object] = None

    def play(self, name: str, at: Optional[float] = None) -> bool:
        """``at``: how far to the right it happens, when that is known better than ``where`` would say."""
        now = time.monotonic()
        if not self.on or self.quiet or self.soft <= 0 and name not in ("warning", "timer") or now - self._last.get(name, -99.0) < GAPS.get(name, 0.1):
            return False
        before, alone = self._sounding
        if now < alone and WEIGHT.get(name, 0) <= WEIGHT.get(before, 0):
            return False
        self._sounding = name, now + ALONE.get(name, BLINK)
        self._last[name] = now
        self.side = self._side(name, at)
        self.played(name)
        if self._broken:
            return True
        try:
            effect = self._made.get((name, self.side)) or self._load(name, self.side)
            if effect is None:
                return True
            self._made.move_to_end((name, self.side))
            if self._now is not None and self._now is not effect and now < alone:
                self._now.stop()                # what weighs less makes way, and is not heard under it
            self._now = effect
            effect.setVolume(self.loud * (self.soft or UNDER_SPEECH) * (UNDER_SPEECH if self._speaking() else 1.0))
            effect.play()
        except Exception as error:              # no sound is no reason for anything else to stop
            log.info("No sound effects: %s", error)
            self._broken = True
        return True

    def _side(self, name: str, at: Optional[float]) -> float:
        """From where it is heard. What cannot be placed is in the middle."""
        try:
            at = self.where(name) if at is None else at
            if at is None:
                return 0.0
            from PySide6.QtGui import QGuiApplication
            whole = QGuiApplication.primaryScreen().virtualGeometry()
            return side_of(at, whole.left(), whole.width())
        except Exception:
            log.debug("A sound could not be placed", exc_info=True)
            return 0.0

    def _load(self, name: str, side: float = 0.0):
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
        if QMediaDevices.defaultAudioOutput().isNull():
            self._broken = True
            return None
        self._files = self._files or write(self.folder)
        effect = QSoundEffect()
        effect.setSource(QUrl.fromLocalFile(str(beside(self._files[name], side))))
        self._made[name, side] = effect
        while len(self._made) > KEPT:
            self._made.popitem(last=False)
        return effect

    def close(self) -> None:
        for effect in self._made.values():
            effect.stop()
        self._made.clear()
        self._now = None
