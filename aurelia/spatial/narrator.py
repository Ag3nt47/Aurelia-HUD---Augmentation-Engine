"""Speaks a briefing and keeps its place: which beat, paused or not, what comes next.

The director narrates one storyline at a time and queues the rest, so two briefings never talk
over each other. With no speech engine installed the beats are still timed and captioned.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .briefing import GAP_MS, reading_ms
from .schema import Beat


class SilentVoice:
    """No sound: each sentence simply stays up for as long as it takes to read."""

    spoken = False

    def __init__(self) -> None:
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._done: Optional[Callable[[], None]] = None
        self._timer.timeout.connect(self._finish)

    def _finish(self) -> None:
        done, self._done = self._done, None
        if done:
            done()

    def speak(self, text: str, done: Callable[[], None], hold_ms: Optional[int] = None) -> None:
        self._done = done
        self._timer.start(hold_ms or reading_ms(text))

    def stop(self) -> None:
        self._done = None
        self._timer.stop()


class QtVoice:
    """The computer's own speech engine through Qt, when the QtTextToSpeech add-on is installed."""

    spoken = True

    def __init__(self) -> None:
        from PySide6.QtTextToSpeech import QTextToSpeech  # raises ImportError without the add-on
        self._engine = QTextToSpeech()
        states = QTextToSpeech.State
        if self._engine.state() == states.Error or not self._engine.availableLocales():
            raise RuntimeError("The computer's speech engine did not start.")
        self._over = (states.Ready, states.Error)
        self._done: Optional[Callable[[], None]] = None
        self._engine.stateChanged.connect(self._changed)
        # An engine that never says it is done must not hold up what comes after.
        self._late = QTimer()
        self._late.setSingleShot(True)
        self._late.timeout.connect(self._finish)

    def _changed(self, state) -> None:
        if state in self._over:
            self._finish()

    def _finish(self) -> None:
        self._late.stop()
        done, self._done = self._done, None
        if done:
            done()

    def speak(self, text: str, done: Callable[[], None], hold_ms: Optional[int] = None) -> None:
        self._done = done
        self._late.start(3 * reading_ms(text) + 5000)
        self._engine.say(text)

    def stop(self) -> None:
        self._done = None
        self._late.stop()
        self._engine.stop()

    def hold(self, on: bool) -> bool:
        """Silent, and later on from about the same word."""
        if self._done is None:
            return False
        self._engine.pause() if on else self._engine.resume()
        self._late.start(60000)
        return True

    def softly(self, loud: float, pace: float) -> None:
        """How what is said next sounds."""
        self._engine.setVolume(loud)
        self._engine.setRate(max(-1.0, min(1.0, pace - 1.0)))


def default_voice(natural: bool = False):
    """The computer's own voice or, when it is wanted and here, Aurelia's."""
    try:
        voice = QtVoice()
    except Exception:  # no add-on, or no speech engine on this computer
        voice = SilentVoice()
    if natural:
        from ..mind.natural import NaturalVoice, ready
        if ready():
            return NaturalVoice(voice)
    return voice


class BriefingDirector(QObject):
    """Walks a storyline's beats. ``beat`` fires as each one starts; ``finished`` after the last."""

    beat = Signal(str, int, int, object)  # storyline id, index, total, Beat
    finished = Signal(str)
    changed = Signal()

    def __init__(self, voice=None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._voice = voice or default_voice()
        self._silent = SilentVoice()
        self._queue: list[tuple[str, list[Beat], bool]] = []
        self.storyline: Optional[str] = None
        self.beats: list[Beat] = []
        self.index = -1
        self.paused = False
        self._speak = False
        self._gap = QTimer(self)
        self._gap.setSingleShot(True)
        self._gap.timeout.connect(self._advance)

    @property
    def active(self) -> bool:
        return self.storyline is not None

    @property
    def speaks(self) -> bool:
        return bool(getattr(self._voice, "spoken", False))

    def brief(self, storyline: str, beats: list[Beat], speak: bool) -> None:
        """Narrates this storyline now, or after the one being narrated. A newer script for a
        storyline that is waiting replaces the older one."""
        if not beats:
            self.finished.emit(storyline)
            return
        self._queue = [item for item in self._queue if item[0] != storyline]
        if self.storyline == storyline:
            self._stop_speaking()
            self.storyline = None
        self._queue.append((storyline, beats, speak))
        if not self.active:
            self._start_next()

    def _start_next(self) -> None:
        if not self._queue:
            self.storyline, self.beats, self.index = None, [], -1
            self.changed.emit()
            return
        self.storyline, self.beats, self._speak = self._queue.pop(0)
        self.index, self.paused = -1, False
        self._advance()

    def _stop_speaking(self) -> None:
        self._gap.stop()
        self._voice.stop()
        self._silent.stop()

    def _play(self) -> None:
        current = self.beats[self.index]
        self.beat.emit(self.storyline, self.index, len(self.beats), current)
        self.changed.emit()
        voice = self._voice if self._speak else self._silent
        voice.speak(current.say, lambda: self._gap.start(GAP_MS), current.hold_ms)
        if self._speak and self.index + 1 < len(self.beats) and hasattr(voice, "ahead"):
            voice.ahead(self.beats[self.index + 1].say)     # made while this one is heard

    def _advance(self) -> None:
        if not self.active or self.paused:
            return
        if self.index + 1 >= len(self.beats):
            done = self.storyline
            self.storyline = None
            self.finished.emit(done)
            self._start_next()
            return
        self.index += 1
        self._play()

    def next(self) -> None:
        if self.active:
            self._stop_speaking()
            self.paused = False
            self._advance()

    def back(self) -> None:
        if self.active:
            self._stop_speaking()
            self.paused = False
            self.index = max(0, self.index - 1)
            self._play()

    def toggle_pause(self) -> None:
        if not self.active:
            return
        self.paused = not self.paused
        if self.paused:
            self._stop_speaking()
            self.changed.emit()
        else:
            self._play()

    def use_voice(self, voice) -> None:
        self._stop_speaking()
        self._voice = voice
        if self.active and not self.paused:
            self._play()

    def silence(self) -> None:
        """Goes on without the voice: the beat being spoken is finished in captions."""
        self._queue = [(storyline, beats, False) for storyline, beats, _ in self._queue]
        if self._speak:
            self._speak = False
            if self.active and not self.paused:
                self._stop_speaking()
                self._play()

    def stop(self, storyline: Optional[str] = None) -> None:
        """Ends the briefing for one storyline, or every briefing."""
        if storyline is None:
            self._queue = []
        else:
            self._queue = [item for item in self._queue if item[0] != storyline]
            if self.storyline != storyline:
                return
        self._stop_speaking()
        done, self.storyline = self.storyline, None
        if done:
            self.finished.emit(done)
        self._start_next()
