"""A sound for each kind of thing Aurelia does. Made here, note by note: no recordings.

They tell apart by ear what happened: what is locked on to snaps shut, what she found rings like fine glass, a
window ticks open, a warning falls, a question rises. They are soft but sharp: a clean
edge and hardly any tail. Quieter still while she speaks, and off with one switch.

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
VERSION = "2"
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


def tick(pitch: float = 4200, seconds: float = 0.012) -> np.ndarray:
    """The edge of a sound: over at once, and what makes it sharp although it is quiet."""
    t = _t(seconds)
    return _fade(np.sin(2 * np.pi * pitch * t) * np.exp(-t * 520), 0.0003, 0.003)


def glass(pitch: float, seconds: float = 0.16, dies: float = 30.0) -> np.ndarray:
    """A fine glass touched once: a hard edge, a clean note, gone."""
    t = _t(seconds)
    note = np.sin(2 * np.pi * pitch * t) + 0.18 * np.sin(2 * np.pi * 2.76 * pitch * t) * np.exp(-t * 45)
    return _fade(note * np.exp(-t * dies), 0.0008, 0.012)


def make() -> dict[str, np.ndarray]:
    """Short, high and clean. Nothing hums on: each is over before one would notice it as a sound of its own."""
    c, e, g, b, high = 1046.5, 1318.5, 1568.0, 1975.5, 2093.0
    return {
        "lock": line((0, 0.5, tick(3600)), (0.038, 0.9, tick(5200)), (0.038, 0.55, glass(high, 0.12, 38))),                     # brackets snap shut
        "detail": line((0, 0.5, tick(5600)), (0.002, 0.2, glass(2637, 0.05, 80))),
        "scan": line((0, 0.16, air(0.42, 1800, 6500, 0.7)), *((0.055 * n, 0.3, tick(3800 + 260 * n, 0.008)) for n in range(7))),
        "found": line((0, 0.4, tick()), (0, 0.55, glass(g, 0.14, 26)), (0.06, 0.7, glass(high, 0.24, 18))),
        "deeper": line((0, 0.4, tick(3000)), (0.0, 0.6, glass(e, 0.14, 26)), (0.055, 0.5, glass(c, 0.2, 20))),
        "open": line((0, 0.22, air(0.12, 1800, 6000, 0.6)), (0.075, 0.6, tick(5000)), (0.075, 0.35, glass(e * 1.5, 0.09, 45))),
        "close": line((0, 0.5, tick(4200)), (0.004, 0.2, air(0.1, 5200, 1500, 0.2)), (0.0, 0.25, glass(e, 0.08, 50))),
        "notice": line((0, 0.35, tick()), (0, 0.7, glass(b, 0.26, 17))),
        "warning": line((0, 0.5, tick(3000)), (0, 0.8, glass(1480, 0.13, 22)), (0.115, 0.5, tick(2600)), (0.115, 0.85, glass(1109, 0.24, 15))),
        "ask": line((0, 0.5, glass(e, 0.11, 28)), (0.085, 0.3, tick()), (0.085, 0.7, glass(b, 0.22, 18))),
        "done": line((0, 0.4, glass(c, 0.14, 24)), (0.045, 0.4, glass(e, 0.16, 22)), (0.09, 0.35, tick()), (0.09, 0.65, glass(g, 0.28, 15))),
        "fail": line((0, 0.5, tick(2200)), (0, 0.7, glass(622, 0.1, 28)), (0.1, 0.8, glass(466, 0.18, 20))),
        "fallback": line((0, 0.45, glass(g, 0.16, 20)), (0.09, 0.4, glass(c, 0.18, 18)), (0.18, 0.35, glass(c * 0.75, 0.3, 12))),     # one power gives way to another: soft, and falling
        "click": tick(3000, 0.014),
        "type": line(*((at, loud, tick(pitch, 0.01)) for at, loud, pitch in ((0, 0.6, 2900), (0.055, 0.45, 3300), (0.1, 0.6, 2700), (0.17, 0.5, 3100)))),
        "fetch": line(*((0.05 * n, 0.5, glass(p, 0.09, 42)) for n, p in enumerate((high, g, e)))),
        "fetched": line(*((0.05 * n, 0.55, glass(p, 0.13, 30)) for n, p in enumerate((e, g, high)))),
        "clear": line((0, 0.14, air(0.26, 2500, 7500, 0.6)), (0.2, 0.5, tick(5600)), (0.2, 0.45, glass(b, 0.16, 28))),          # a lens coming into focus
        "start": line((0, 0.12, air(0.6, 900, 6000, 0.8)), *((0.13 * n, 0.45, glass(p, 0.3, 14)) for n, p in enumerate((c / 2, g / 2, c, g))), (0.55, 0.4, tick(5200)), (0.55, 0.6, glass(high, 0.5, 9))),
        "ignore": line((0, 0.4, tick(3600)), (0, 0.6, glass(g, 0.12, 28)), (0.07, 0.55, glass(c, 0.12, 28)), (0.14, 0.5, glass(c / 1.5, 0.2, 20))),
        "back": line((0, 0.5, glass(c / 1.5, 0.12, 28)), (0.06, 0.55, glass(c, 0.12, 28)), (0.12, 0.35, tick()), (0.12, 0.65, glass(g, 0.22, 18))),
        "finished": line((0, 0.4, glass(c / 2, 0.2, 14)), (0.08, 0.5, glass(g / 2, 0.22, 14)), (0.16, 0.3, tick(3400)), (0.16, 0.6, glass(e, 0.34, 11))),      # work she did out of sight is there: low and unhurried
        "snap": line((0, 0.35, tick(2400, 0.01)), (0.03, 0.8, tick(3900)), (0.03, 0.3, glass(c, 0.07, 55))),                                                    # a window finds its place
        "timer": line(*((at, loud, glass(p, 0.2, 18)) for at, loud, p in ((0, 0.5, e), (0.1, 0.5, e), (0.2, 0.65, b)))),                                        # the time is up: nothing is wrong
        "online": line((0, 0.35, glass(c * 0.75, 0.16, 20)), (0.09, 0.4, glass(c, 0.18, 18)), (0.18, 0.3, tick()), (0.18, 0.45, glass(g, 0.26, 14))),           # the way out is there again: "fallback" turned round
    }


#: What each one is for, for the settings and the guide.
NAMES = ("lock", "detail", "scan", "found", "deeper", "open", "close", "notice", "warning", "ask", "done", "fail", "click", "type", "fetch", "fetched", "clear", "start", "ignore", "back")
NAMES += ("fallback", "finished", "snap", "timer", "online")


def write(folder: Path) -> dict[str, Path]:
    """The sounds as small files, made once: about a second's work, and 600 kB."""
    out = {name: folder / f"{name}-{VERSION}.wav" for name in NAMES}
    if all(path.is_file() for path in out.values()):
        return out
    folder.mkdir(parents=True, exist_ok=True)
    for name, sound in make().items():
        sound = sound / (np.abs(sound).max() + 1e-9) * 0.8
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

    def __init__(self, folder: Path, on: bool = True, loud: float = 0.24, speaking: Callable[[], bool] = lambda: False, played: Callable[[str], None] = lambda name: None) -> None:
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
