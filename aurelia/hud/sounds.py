"""A sound for each kind of thing Aurelia does. Made here, note by note: no recordings.

They tell apart by ear what happened: what is locked on to clicks shut, what she studies hums, what she found rings, a
window breathes open, a warning falls, a question rises. They are quiet, quieter still while she speaks, and off with
one switch.
"""

from __future__ import annotations

import logging
import time
import wave
from pathlib import Path
from typing import Callable, Optional

import numpy as np

log = logging.getLogger("aurelia.hud")
RATE = 44100
VERSION = "1"
#: The least time between two of the same kind, in seconds.
GAPS = {"lock": 0.35, "detail": 0.16, "scan": 1.5, "open": 0.25, "close": 0.25, "click": 0.05, "type": 0.3, "deeper": 2.0, "notice": 2.0, "warning": 3.0}
UNDER_SPEECH = 0.35


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(RATE * seconds)) / RATE


def _fade(sound: np.ndarray, rise: float = 0.004, fall: float = 0.02) -> np.ndarray:
    up, down = max(1, int(RATE * rise)), max(1, int(RATE * fall))
    sound = sound.copy()
    sound[:up] *= np.linspace(0, 1, up)
    sound[-down:] *= np.linspace(1, 0, down)
    return sound


def tone(pitch: float, seconds: float, *, to: Optional[float] = None, dies: float = 6.0, rich: float = 0.25) -> np.ndarray:
    """A bell-like note; ``to`` lets it glide."""
    t = _t(seconds)
    glide = pitch * ((to or pitch) / pitch) ** (t / seconds)
    phase = 2 * np.pi * np.cumsum(glide) / RATE
    return _fade((np.sin(phase) + rich * np.sin(2 * phase) * np.exp(-t * 9) + rich / 2 * np.sin(3.01 * phase) * np.exp(-t * 16)) * np.exp(-t * dies))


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


def click(pitch: float = 2400, seconds: float = 0.03) -> np.ndarray:
    t = _t(seconds)
    return _fade(np.sin(2 * np.pi * pitch * t) * np.exp(-t * 180) + 0.5 * np.random.default_rng(3).normal(size=len(t)) * np.exp(-t * 420), 0.0005, 0.005)


def line(*parts: tuple[float, float, np.ndarray]) -> np.ndarray:
    """Puts sounds on one line: (when, how loud, sound)."""
    whole = np.zeros(max(int(RATE * at) + len(sound) for at, _, sound in parts))
    for at, loud, sound in parts:
        start = int(RATE * at)
        whole[start:start + len(sound)] += loud * sound
    return whole


def make() -> dict[str, np.ndarray]:
    c, e, g, b, high = 523.25, 659.26, 783.99, 987.77, 1046.5
    return {
        "lock": line((0, 0.7, click(1900)), (0.055, 1.0, click(2900)), (0.055, 0.35, tone(1318, 0.16, dies=22))),               # brackets snap shut
        "detail": line((0, 0.6, click(3400, 0.02)), (0.004, 0.22, tone(1760, 0.09, dies=38))),
        "scan": line((0, 0.5, air(0.7, 500, 3200, 0.7)), (0.0, 0.22, tone(330, 0.7, to=660, dies=1.2)), *((0.09 * n, 0.12, click(2600 + 120 * n, 0.015)) for n in range(7))),
        "found": line((0, 0.6, tone(g, 0.35, dies=8)), (0.09, 0.8, tone(high, 0.55, dies=6))),
        "deeper": line((0, 0.7, tone(196, 0.45, to=147, dies=5, rich=0.5)), (0.03, 0.25, air(0.4, 300, 900, 0.3))),
        "open": line((0, 0.7, air(0.24, 400, 2600, 0.7)), (0.13, 0.3, tone(880, 0.14, dies=20))),
        "close": line((0, 0.7, air(0.2, 2400, 350, 0.25)), (0.0, 0.22, tone(660, 0.12, to=440, dies=18))),
        "notice": line((0, 0.7, tone(b, 0.5, dies=7, rich=0.4))),
        "warning": line((0, 0.8, tone(740, 0.18, dies=9, rich=0.6)), (0.17, 0.9, tone(554, 0.34, dies=7, rich=0.6))),
        "ask": line((0, 0.6, tone(e, 0.2, dies=9)), (0.14, 0.75, tone(880, 0.4, dies=6))),
        "done": line((0, 0.45, tone(c, 0.5, dies=6)), (0.06, 0.45, tone(e, 0.5, dies=6)), (0.12, 0.6, tone(g, 0.6, dies=5))),
        "fail": line((0, 0.8, tone(208, 0.16, dies=7, rich=0.9)), (0.18, 0.8, tone(156, 0.3, dies=7, rich=0.9))),
        "click": click(1700, 0.035),
        "type": line(*((at, loud, click(pitch, 0.02)) for at, loud, pitch in ((0, 0.6, 1500), (0.06, 0.5, 1750), (0.11, 0.6, 1400), (0.19, 0.5, 1650)))),
        "fetch": line(*((0.07 * n, 0.5, tone(p, 0.16, dies=16)) for n, p in enumerate((high, g, e)))),
        "fetched": line(*((0.07 * n, 0.55, tone(p, 0.22, dies=11)) for n, p in enumerate((e, g, high)))),
        "clear": line((0, 0.4, air(0.45, 900, 5200, 0.6)), (0.12, 0.35, tone(700, 0.4, to=1400, dies=4))),                 # a lens coming into focus
        "start": line((0, 0.5, tone(131, 1.3, to=262, dies=1.3, rich=0.6)), (0.1, 0.35, air(1.0, 200, 3000, 0.75)), (0.75, 0.4, tone(g, 0.6, dies=5)), (0.9, 0.5, tone(high, 0.7, dies=5))),
        "ignore": line((0, 0.7, tone(g, 0.5, to=196, dies=4, rich=0.4)), (0, 0.3, air(0.45, 2000, 200, 0.2))),
        "back": line((0, 0.7, tone(196, 0.4, to=g, dies=2.5, rich=0.4)), (0.3, 0.5, tone(high, 0.35, dies=8))),
    }


#: What each one is for, for the settings and the guide.
NAMES = ("lock", "detail", "scan", "found", "deeper", "open", "close", "notice", "warning", "ask", "done", "fail", "click", "type", "fetch", "fetched", "clear", "start", "ignore", "back")


def write(folder: Path) -> dict[str, Path]:
    """The sounds as small files, made once: about a second's work, and 600 kB."""
    out = {name: folder / f"{name}-{VERSION}.wav" for name in NAMES}
    if all(path.is_file() for path in out.values()):
        return out
    folder.mkdir(parents=True, exist_ok=True)
    for name, sound in make().items():
        sound = np.tanh(sound / (np.abs(sound).max() + 1e-9) * 1.1) * 0.8
        with wave.open(str(out[name]), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes((sound * 32767).astype("<i2").tobytes())
    return out


class Sounds:
    """``play`` on the Qt thread. ``speaking`` says whether she talks just now; ``played`` hears of each one."""

    def __init__(self, folder: Path, on: bool = True, loud: float = 0.4, speaking: Callable[[], bool] = lambda: False, played: Callable[[str], None] = lambda name: None) -> None:
        self.folder, self.on, self.loud, self._speaking, self.played = folder, on, loud, speaking, played
        self.quiet = False                      # for as long as the screen is ignored
        self._last: dict[str, float] = {}
        self._made: dict[str, object] = {}
        self._files: Optional[dict[str, Path]] = None
        self._broken = False

    def play(self, name: str) -> bool:
        now = time.monotonic()
        if not self.on or self.quiet or now - self._last.get(name, -99.0) < GAPS.get(name, 0.1):
            return False
        self._last[name] = now
        self.played(name)
        if self._broken:
            return True
        try:
            effect = self._made.get(name) or self._load(name)
            if effect is None:
                return True
            effect.setVolume(self.loud * (UNDER_SPEECH if self._speaking() else 1.0))
            effect.play()
        except Exception as error:              # no sound is no reason for anything else to stop
            log.info("No sound effects: %s", error)
            self._broken = True
        return True

    def _load(self, name: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
        if QMediaDevices.defaultAudioOutput().isNull():
            self._broken = True
            return None
        self._files = self._files or write(self.folder)
        effect = QSoundEffect()
        effect.setSource(QUrl.fromLocalFile(str(self._files[name])))
        self._made[name] = effect
        return effect

    def close(self) -> None:
        for effect in self._made.values():
            effect.stop()
        self._made.clear()
