"""How she speaks just now: softer and slower late at night or when she was spoken to quietly, without a sound when somebody
whispers or is on a call. Plain rules on what was measured; no Qt, no clock of its own, and nothing is written down.
"""

from __future__ import annotations

import statistics
from collections import deque
from dataclasses import dataclass

import numpy as np

RATE = 16000
LATE_FROM, LATE_UNTIL = 22, 7           # the hours in which one does not speak up
HOLDS_S = 600.0                         # how long the way somebody spoke says how to answer
_FRAME = 640                            # 40 ms


@dataclass(frozen=True)
class Heard:
    """How something was said."""
    level: float                        # its loudness, of 32768
    voiced: float                       # how much of it has a tone, from 0 to 1: a whisper has none
    seconds: float

    @property
    def whispered(self) -> bool:
        return self.voiced < 0.2 and self.seconds >= 0.35


def listen(sound: np.ndarray) -> Heard:
    """From the sound of one utterance, 16 kHz. A tone is what comes again after 2.5 to 14 ms."""
    count = len(sound) // _FRAME
    if not count:
        return Heard(0.0, 0.0, 0.0)
    frames = np.asarray(sound[:count * _FRAME], np.float32).reshape(count, _FRAME)
    frames = frames - frames.mean(axis=1, keepdims=True)
    power = np.sqrt(np.mean(frames ** 2, axis=1))
    loud = frames[power > max(0.3 * float(np.quantile(power, 0.95)), 1.0)]
    if not len(loud):
        return Heard(0.0, 0.0, 0.0)
    spectrum = np.fft.rfft(loud, 2 * _FRAME, axis=1)
    hertz = np.fft.rfftfreq(2 * _FRAME, 1 / RATE)
    again = np.fft.irfft(np.abs(spectrum) ** 2 * ((hertz > 60) & (hertz < 1200)), axis=1)[:, :_FRAME]
    again = again / (again[:, :1] + 1e-6) * (_FRAME / (_FRAME - np.arange(_FRAME)))
    # A hiss through a mouth rings for a few milliseconds at its lowest tone; a voice still comes again after twice its beat.
    first = again[:, RATE // 400:RATE // 70]
    at = np.argmax(first, axis=1) + RATE // 400
    twice = np.array([row[min(2 * k - 8, _FRAME - 1):min(2 * k + 9, _FRAME)].max(initial=0.0) if 2 * k + 9 < 0.75 * _FRAME else 1.0 for row, k in zip(again, at)])
    toned = (first.max(axis=1) > 0.62) & (twice > 0.45)
    return Heard(float(np.sqrt(np.mean(loud ** 2))), float(np.mean(toned)), len(loud) * _FRAME / RATE)


class Usual:
    """How loud this person usually is, in this room and at this microphone. In memory only."""

    def __init__(self) -> None:
        self._levels: deque[float] = deque(maxlen=30)

    def quiet(self, heard: Heard) -> bool:
        """Whether this was said clearly more quietly than usual. It takes a few to know what is usual."""
        quiet = len(self._levels) >= 3 and heard.level < 0.5 * statistics.median(self._levels)
        self._levels.append(heard.level)
        return quiet


@dataclass(frozen=True)
class Manner:
    loud: float = 1.0                   # her voice, as a share of its usual loudness
    pace: float = 1.0
    effects: float = 1.0                # her small sounds
    captions: bool = False              # no voice at all: it stands on the screen
    why: str = ""

    def and_(self, other: "Manner") -> "Manner":
        """The softer of both, not one on top of the other."""
        return Manner(min(self.loud, other.loud), min(self.pace, other.pace), min(self.effects, other.effects), self.captions or other.captions, ", ".join(filter(None, (self.why, other.why))))


LATE = Manner(0.75, 0.94, 0.6, why="it is late")
QUIETLY = Manner(0.55, 0.94, 0.5, why="they spoke quietly")
SOFT = Manner(0.32, 0.9, 0.25, why="whisper mode")
WHISPERED = Manner(0.32, 0.9, 0.25, True, "they whispered")
CALL = Manner(1.0, 1.0, 0.0, True, "a call")


def late(hour: int) -> bool:
    return hour >= LATE_FROM or hour < LATE_UNTIL


def manner(hour: int, *, quietly: bool = False, whispered: bool = False, soft: bool = False, on_call: bool = False) -> Manner:
    """``soft`` is whisper mode, asked for by word."""
    out = Manner()
    for true, way in ((late(hour), LATE), (quietly, QUIETLY), (soft, SOFT), (whispered, WHISPERED), (on_call, CALL)):
        if true:
            out = out.and_(way)
    return out


def for_a_model(how: Manner) -> str:
    """A line for a model that speaks for her: a soft answer is a short one."""
    if not how.why or how.why == "a call":
        return ""
    return f"Answer softly and briefly, {'it is read and not heard' if how.captions else 'one or two short sentences'}: {how.why}"
