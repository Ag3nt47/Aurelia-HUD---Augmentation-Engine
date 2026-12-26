"""Aurelia's own voice: a warm English woman's, made on this computer's processor.

The model is Kokoro (82 million parameters, Apache-2.0), 92 MB, fetched once from Hugging Face when
the person chooses this voice, from a fixed version and checked against a fixed digest. After that
nothing about it touches the internet. Two processor cores make speech more than twice as fast as it
is spoken, so a sentence starts while the next is still being made, and the graphics card is left to
the model that thinks. When anything about it fails, the computer's own voice says the sentence.
"""

from __future__ import annotations

import hashlib
import logging
import queue
import re
import threading
import urllib.request
from collections import deque
from importlib.util import find_spec
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, Signal

from ..spatial.paths import data_dir

log = logging.getLogger("aurelia.voice")
SOURCE = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231/"
#: What is fetched: where from, how large, and its SHA-256.
FILES = {
    "kokoro.onnx": ("onnx/model_quantized.onnx", 92361116, "fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478"),
    "emma.bin": ("voices/bf_emma.bin", 522240, "669fe0647f9dd04fcab92f1439a40eeb4c8b4ab1f82e4996fe3d918ce4a63b73"),
}
RATE, PACE, THREADS = 24000, 0.94, 2


def folder() -> Path:
    return data_dir() / "voice"


def installed() -> bool:
    return find_spec("kokoro_onnx") is not None


def ready() -> bool:
    return installed() and all((folder() / name).is_file() and (folder() / name).stat().st_size == size for name, (_, size, _) in FILES.items())


def fetch(told: Callable[[int], None] = lambda percent: None, source: str = SOURCE) -> None:
    """Gets what is missing. A file is only put in its place once it is whole and the right one."""
    folder().mkdir(parents=True, exist_ok=True)
    whole, had, last = sum(size for _, size, _ in FILES.values()), 0, -1
    for name, (path, size, digest) in FILES.items():
        target = folder() / name
        if target.is_file() and target.stat().st_size == size:
            had += size
            continue
        part, seen, got = target.with_suffix(".part"), hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(urllib.request.Request(source + path, headers={"User-Agent": "Aurelia"}), timeout=30) as reply, open(part, "wb") as out:
                while block := reply.read(1 << 18):
                    got += len(block)
                    if got > size:
                        break
                    seen.update(block)
                    out.write(block)
                    if (percent := 100 * (had + got) // whole) != last:
                        last = percent
                        told(percent)
            if got != size or seen.hexdigest() != digest:
                raise ValueError(f"{name} is not the file that was expected")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        had += size


# -- from what is written to what is said ------------------------------------------------------------------------
def _clock(m: re.Match) -> str:
    hour, minute = int(m[1]), int(m[2])
    if hour > 23 or minute > 59:
        return m[0]
    half = "a.m." if hour < 12 else "p.m."
    return f"{hour % 12 or 12} {half}" if not minute else f"{hour % 12 or 12} {'oh ' if minute < 10 else ''}{minute} {half}"


_MONEY = {"$": "dollars", "€": "euros", "£": "pounds"}
_ALOUD: tuple[tuple[re.Pattern, object], ...] = tuple((re.compile(pattern), say) for pattern, say in (
    (r"https?://(?:www\.)?([^/\s]+)\S*", r"\1"),
    (r"\b([\w-]+)\.(?:txt|md|docx?|pdf|xlsx?|csv|py|js|ts|html|json)\b", lambda m: f"the {re.sub('[_-]+', ' ', m[1])} file"),
    (r"([$€£])\s?(\d[\d,]*(?:\.\d+)?)(k|m|bn)?\b", lambda m: f"{m[2].replace(',', '')}{ {'k': ' thousand', 'm': ' million', 'bn': ' billion'}.get(m[3] or '', '')} {_MONEY[m[1]]}"),
    (r"(?<=\d) ?km\b", " kilometres"),
    (r"(?<![\d.])(-?)(\d{1,3})\.(\d{3,})\b", lambda m: f"{'minus ' if m[1] else ''}{m[2]} point {' '.join(m[3])}"),
    (r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", _clock),
    (r"\b([A-Z]{3})\b(?= to | and |,| is|\.|$)", lambda m: " ".join(m[1])),
    (r"(?<=\d),(?=\d{3}\b)", ""),
    (r"[“”\"*_`]", ""),
    (r"\s+·\s+", ", "),
))


def aloud(text: str) -> str:
    """The sentence as one would read it out: "08:49" is "8 49 a.m."."""
    for pattern, say in _ALOUD:
        text = pattern.sub(say, text)
    return " ".join(text.split())


def pieces(text: str, most: int = 160) -> list[str]:
    """Cut where one would breathe, so that the first can be heard while the rest is being made."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?;:])\s+(?=\S)", text):
        joined = f"{out[-1]} {sentence}" if out else sentence
        if out and (len(out[-1]) < 20 or re.search(r"\b[ap]\.m\.$", out[-1]) and not sentence[:1].isupper()):
            out[-1] = joined
        elif len(sentence) > most and (cut := sentence.rfind(", ", 30, most)) > 0:
            out += [sentence[:cut + 1], sentence[cut + 2:]]
        else:
            out.append(sentence)
    return [piece for piece in out if piece.strip()]


class Synth:
    """Makes the sound, on one thread for everyone. The model is read when the first word is wanted."""

    _one: Optional["Synth"] = None

    @classmethod
    def shared(cls) -> "Synth":
        if cls._one is None:
            cls._one = cls()
        return cls._one

    def __init__(self) -> None:
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._made: deque[tuple[str, bytes]] = deque(maxlen=24)      # short things are said again and again
        self._engine = None
        threading.Thread(target=self._run, name="aurelia-voice", daemon=True).start()

    def make(self, text: str, wanted: Callable[[], bool], got: Callable[[bytes, bool], None], failed: Callable[[], None]) -> None:
        """``got`` is called on the voice's thread for each piece, with whether it is the last."""
        self._jobs.put((text, wanted, got, failed))

    def _run(self) -> None:
        while True:
            text, wanted, got, failed = self._jobs.get()
            try:
                parts = pieces(aloud(text))
                for number, part in enumerate(parts, 1):
                    if not wanted():
                        break
                    got(self._sound(part), number == len(parts))
                if not parts:
                    failed()
            except Exception as error:
                log.warning("The natural voice could not say it: %s", error)
                failed()

    def _sound(self, text: str) -> bytes:
        known = next((sound for said, sound in self._made if said == text), None)
        if known is not None:
            return known
        import numpy as np
        if self._engine is None:
            self._engine = self._load()
        engine, voice = self._engine
        samples, _ = engine.create(text, voice, PACE, "en-gb")
        sound = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
        self._made.append((text, sound))
        return sound

    @staticmethod
    def _load():
        import numpy as np
        import onnxruntime
        from kokoro_onnx import Kokoro
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        style = np.fromfile(folder() / "emma.bin", np.float32).reshape(-1, 1, 256)
        shelf = folder() / "voices.npz"         # the library wants one, and gets the only voice there is
        np.savez(shelf, emma=style)
        return Kokoro.from_session(onnxruntime.InferenceSession(str(folder() / "kokoro.onnx"), options, providers=["CPUExecutionProvider"]), str(shelf)), style


class NaturalVoice(QObject):
    """A voice as ``spatial.narrator`` has them: ``speak`` and ``stop``."""

    spoken = True
    _made = Signal(int, bytes, bool)
    _failed = Signal(int)

    def __init__(self, instead=None) -> None:
        super().__init__()
        self._instead = instead             # says what this one cannot
        self._number, self._done = 0, None
        self._waiting: deque[bytes] = deque()
        self._whole = self._playing = False
        self._sink = self._buffer = None
        self._text, self._hold = "", None
        self._made.connect(self._got)
        self._failed.connect(self._give_up)
        self._late = QTimer(self, singleShot=True)
        self._late.timeout.connect(lambda: self._give_up(self._number))

    def speak(self, text: str, done: Callable[[], None], hold_ms: Optional[int] = None) -> None:
        self.stop()
        self._text, self._done, self._hold = text, done, hold_ms
        number = self._number
        self._late.start(25000)
        Synth.shared().make(text, lambda: number == self._number, lambda sound, last: self._made.emit(number, sound, last), lambda: self._failed.emit(number))

    def ahead(self, text: str) -> None:
        """This is said next: it is made now, so that it starts at once."""
        number = self._number
        Synth.shared().make(text, lambda: number == self._number, lambda sound, last: None, lambda: None)

    def stop(self) -> None:
        self._number += 1
        self._done = None
        self._waiting.clear()
        self._whole = self._playing = False
        self._late.stop()
        self.hush()
        if self._instead:
            self._instead.stop()

    def _got(self, number: int, sound: bytes, last: bool) -> None:
        if number != self._number:
            return
        self._late.stop()
        self._waiting.append(sound)
        self._whole = last
        if not self._playing:
            self._next()

    def _next(self) -> None:
        self._playing = bool(self._waiting)
        if self._waiting:
            self.play(self._waiting.popleft())
        elif self._whole and self._done:
            done, self._done = self._done, None
            done()
        elif not self._whole:
            self._late.start(25000)

    def _give_up(self, number: int) -> None:
        if number != self._number or not self._done:
            return
        done, text, hold = self._done, self._text, self._hold
        self.stop()
        if self._instead:
            self._instead.speak(text, done, hold)
        else:
            done()

    # -- the loudspeaker
    def play(self, sound: bytes) -> None:
        """Plays this and then calls ``_next``."""
        try:
            from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
        except ImportError as e:  # a Linux without libva, for one
            log.warning("No sound: %s", e)
            self._give_up(self._number)
            return
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self._give_up(self._number)
            return
        form = QAudioFormat()
        form.setSampleRate(RATE)
        form.setChannelCount(1)
        form.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._buffer = QBuffer(self)
        self._buffer.setData(QByteArray(sound))
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._sink = QAudioSink(device, form, self)
        number = self._number

        def changed(state) -> None:
            if number == self._number and state in (QAudio.State.IdleState, QAudio.State.StoppedState):
                self.hush()
                QTimer.singleShot(60, self, lambda: number == self._number and self._next())
        self._sink.stateChanged.connect(changed)
        self._sink.start(self._buffer)

    def hush(self) -> None:
        sink, self._sink = self._sink, None
        if sink is not None:
            sink.blockSignals(True)
            sink.stop()
            sink.deleteLater()
        if self._buffer is not None:
            self._buffer.deleteLater()
            self._buffer = None
