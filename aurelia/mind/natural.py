"""Aurelia's own voice: a bright young woman's who talks rather than reads, made on this computer's processor.

Her voice is **Angerona**: two voices of **Kokoro** (82 million parameters, Apache-2.0), "af_heart" and
"af_sarah", in equal parts, a good third faster than they come. The other voices are from **Pocket TTS** by Kyutai (MIT; its weights CC BY 4.0), about 100 million parameters, with
the voice "Jane" from the VCTK corpus (CC BY 4.0), a fifth faster than it comes, at the same pitch. It speaks as it goes along: the first sound comes after about a
third of a second. Where it is not installed, **Kokoro** (82 million parameters, Apache-2.0) speaks. Either is
fetched once from Hugging Face, from a fixed version; after that nothing about it touches the internet. The
graphics card is left to the model that thinks. When all of it fails, the computer's own voice says the sentence.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import threading
from collections import deque
from importlib.util import find_spec
from pathlib import Path
from typing import Callable, Iterator, Optional

from PySide6.QtCore import QIODevice, QObject, QTimer, Signal

from .. import quiet
from ..spatial.paths import store_dir
from . import fetch as web

log = logging.getLogger("aurelia.voice")
SOURCE = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231/"
#: What is fetched: where from, how large, and its SHA-256.
FILES = {
    "kokoro.onnx": ("onnx/model_quantized.onnx", 92361116, "fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478"),
    "heart.bin": ("voices/af_heart.bin", 522240, "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b"),
    "sarah.bin": ("voices/af_sarah.bin", 522240, "4409fbc125afabacc615d94db5398d847006a737b0247d6892b7a9a0007a2f0a"),
}
#: Angerona is made of these, in equal parts.
BLEND = ("heart.bin", "sarah.bin")
ANGERONA = "angerona"
RATE, THREADS = 24000, max(2, min(4, (os.cpu_count() or 4) // 2))
#: Her voices: how each sounds, and how freely it moves. The first is hers unless another is chosen.
VOICES = {ANGERONA: ("warm and bright, quick", 1.0), "jane": ("bright and lively", 1.0), "anna": ("warm and British", 0.85), "eve": ("low, then lively", 0.7), "vera": ("calm", 0.7)}
SLOWEST, FASTEST = 0.9, 1.6


class style:
    """How she speaks just now."""

    name, pace = ANGERONA, 1.35
    feeling = 1.0                      # slower over something grave, quicker over good news
    ease, loud = 1.0, 1.0              # slower and softer late at night, or to someone who speaks quietly


#: Hears what goes to the loudspeaker, as loud as it is played, so that she can be told from a person in the microphone.
tap: Optional[object] = None


def choose(name: str = "", pace: float = 0.0) -> None:
    """Another voice, or another speed. What is said next has it."""
    style.name = name if name in VOICES else style.name
    style.pace = min(FASTEST, max(SLOWEST, pace)) if pace else style.pace


def feel(factor: float = 1.0) -> None:
    """How what is said next is coloured: below one for something grave, above for something glad."""
    style.feeling = min(1.12, max(0.8, factor))


def _pace() -> float:
    return min(FASTEST, max(SLOWEST, style.pace * style.feeling * style.ease))


def folder() -> Path:
    return store_dir() / "voice"


def vera_installed() -> bool:
    return find_spec("pocket_tts") is not None and find_spec("torch") is not None


def vera_ready() -> bool:
    return vera_installed() and any((folder() / f"{name}.ready").is_file() for name in VOICES)


def kokoro_installed() -> bool:
    return find_spec("kokoro_onnx") is not None


def blended() -> bool:
    """Whether the voice that speaks now is Angerona, or Kokoro for want of the other: not one of Pocket TTS."""
    return kokoro_installed() and (style.name == ANGERONA or not vera_installed())


def installed() -> bool:
    return vera_installed() or kokoro_installed()


def ready() -> bool:
    return web.here(folder(), FILES) if blended() else vera_ready()


def megabytes() -> int:
    """How much is fetched for it, about."""
    return 94 if blended() else 240


def fetch(told: Callable[[int], None] = lambda percent: None, source: str = SOURCE) -> None:
    """Gets what is missing. A file is only put in its place once it is whole and the right one."""
    if vera_installed() and not blended() and source == SOURCE:
        load_vera()
        return
    web.fetch(folder(), FILES, source, told)


# -- from what is written to what is said ------------------------------------------------------------------------
def _clock(m: re.Match) -> str:
    hour, minute = int(m[1]), int(m[2])
    if hour > 23 or minute > 59:
        return m[0]
    half = "a.m." if hour < 12 else "p.m."
    return f"{hour % 12 or 12} {half}" if not minute else f"{hour % 12 or 12} {'oh ' if minute < 10 else ''}{minute} {half}"


def _file(m: re.Match) -> str:
    """"Trip to Peru.txt" is "the Trip to Peru file". Only words with a capital before it, or little ones between them, are of the name."""
    return f"the {re.sub('[_-]+', ' ', m[1])} file"


_MONEY = {"$": "dollars", "€": "euros", "£": "pounds"}
_ALOUD: tuple[tuple[re.Pattern, object], ...] = tuple((re.compile(pattern), say) for pattern, say in (
    (r"https?://(?:www\.)?([^/\s]+)\S*", r"\1"),
    (r"\b(?:[Tt]he )?((?!(?:In|On|At|This|That|It|Is|Open|Opened|And|From|I)\b)[A-Z][\w-]*(?: (?:(?:to|of|the|for|and|in|on|a|with) )*[A-Z\d][\w-]*)+)\.(?:txt|md|docx?|pdf|xlsx?|csv|py|js|ts|html|json)\b(?: file\b)?", _file),
    (r"\b(?:[Tt]he )?([\w-]+)\.(?:txt|md|docx?|pdf|xlsx?|csv|py|js|ts|html|json)\b(?: file\b)?", _file),
    (r"(?<=\d) ?km/h\b", " kilometres an hour"),
    (r"(?<=\d) ?mph\b", " miles an hour"),
    (r"(?<=\d) ?m/s\b", " metres a second"),
    (r"(?<![\w.])[-−](?=\d+(?:\.\d+)? ?°)", "minus "),
    (r"(?<=\d) ?°C\b", " degrees"),
    (r"(?<=\d) ?°F\b", " degrees Fahrenheit"),
    (r"(?<=\d) ?°", " degrees"),
    (r"(?<=\d) ?%", " percent"),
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


def sooner(parts: list[str]) -> list[str]:
    """The first piece made short, for a voice that makes a piece whole before it is heard: up to a comma, or a word
    where one may pause, so that she begins at once and the rest is made while that is said."""
    if not parts or len(parts[0]) < 48:
        return parts
    first = parts[0]
    cut = next((m.end() for m in re.finditer(r"[,;:](?=\s)", first) if 14 <= m.end() <= 60), 0)
    cut = cut or next((m.start() for m in re.finditer(r"\s(?=(?:and|but|because|which|while|where|so|from|with)\b)", first) if 22 <= m.start() <= 60), 0)
    return [first[:cut], first[cut:].lstrip(), *parts[1:]] if cut and len(first) - cut >= 14 else parts


class Synth:
    """Makes the sound, on one thread for everyone. The model is read when the first word is wanted."""

    THREADS = 2
    _one: Optional["Synth"] = None

    @classmethod
    def shared(cls) -> "Synth":
        if cls._one is None:
            cls._one = cls()
        return cls._one

    def __init__(self) -> None:
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._made: deque[tuple[str, bytes]] = deque(maxlen=24)      # short things are said again and again
        self._engine, self._name, self._kokoro = None, "", None
        quiet.start(threading.Thread(target=self._run, name="aurelia-voice", daemon=True))

    def make(self, text: str, wanted: Callable[[], bool], got: Callable[[bytes, bool], None], failed: Callable[[], None]) -> None:
        """``got`` is called on the voice's thread for each piece, with whether it is the last."""
        self._jobs.put((text, wanted, got, failed))

    def _run(self) -> None:
        while True:
            text, wanted, got, failed = self._jobs.get()
            try:
                parts = sooner(pieces(aloud(text), 90)) if blended() else pieces(aloud(text))      # Angerona makes a piece whole before it is heard: shorter ones start sooner
                for number, part in enumerate(parts, 1):
                    flows, held = vera_ready(), None    # what flows is passed on at once; else one piece behind, to know the last
                    for sound in self._stream(part):
                        if not wanted():
                            break
                        if held:
                            got(held, False)
                        held = sound
                        if flows:
                            got(sound, False)
                            held = b""
                    if not wanted():
                        break
                    if held or number == len(parts):
                        got(held or b"", number == len(parts))
                if not parts:
                    failed()
            except Exception as error:
                log.warning("The natural voice could not say it: %s", error)
                failed()

    def _stream(self, text: str) -> Iterator[bytes]:
        """The sound of this, in as many parts as it comes."""
        if blended() or not vera_ready():
            yield self._sound(text)
            return
        key = f"{style.name} {_pace():.2f} {text}"
        known = next((sound for said, sound in self._made if said == key), None)
        if known is not None:
            yield known
            return
        import numpy as np
        if self._engine is None or self._name != style.name:
            self._engine, self._name = load_vera(self.THREADS), style.name
        model, voice = self._engine
        whole, part, least, hurry = [], [], RATE // 4, Hurry(_pace())        # a quarter of a second first, then more at a time
        for chunk in (*model.generate_audio_stream(voice, text), None):
            sound = hurry.feed(np.zeros(0) if chunk is None else chunk.numpy(), chunk is None)
            part.append((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
            if sum(map(len, part)) >= 2 * least:
                whole.append(b"".join(part))
                part, least = [], RATE // 2
                yield whole[-1]
        if part:
            whole.append(b"".join(part))
            yield whole[-1]
        self._made.append((key, b"".join(whole)))

    def _sound(self, text: str) -> bytes:
        key = f"{_pace():.2f} {text}"
        known = next((sound for said, sound in self._made if said == key), None)
        if known is not None:
            return known
        import numpy as np
        if self._kokoro is None:
            self._kokoro = self._load()
        engine, voice = self._kokoro
        samples, _ = engine.create(text, voice, min(1.7, _pace()), "en-us")
        sound = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
        self._made.append((key, sound))
        return sound

    @staticmethod
    def _load():
        import numpy as np
        import onnxruntime
        from kokoro_onnx import Kokoro
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        style = sum(np.fromfile(folder() / name, np.float32).reshape(-1, 1, 256) for name in BLEND) / len(BLEND)
        shelf = folder() / "voices.npz"         # the library wants one, and gets the only voice there is
        np.savez(shelf, angerona=style)
        return Kokoro.from_session(quiet.workers(lambda: onnxruntime.InferenceSession(str(folder() / "kokoro.onnx"), options, providers=["CPUExecutionProvider"])), str(shelf)), style


def load_vera(threads: int = 2):
    """The model and the voice. What is not here yet is fetched, into the folder for large things. A voice that cannot
    be had just now is stood in for by one that is here."""
    where = folder() / "hub"
    where.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(where))
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")            # plain downloads, which more networks allow
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    wanted = style.name if style.name != ANGERONA else next(name for name in VOICES if name != ANGERONA)      # Angerona is not one of these: without its package, another speaks
    here = [name for name in (wanted, *VOICES) if name != ANGERONA and (folder() / f"{name}.ready").is_file()]
    import huggingface_hub.constants
    huggingface_hub.constants.HF_HUB_OFFLINE = web.held or here[:1] == [wanted]         # all of it is here: nobody is asked
    import torch
    from pocket_tts import TTSModel
    torch.set_num_threads(threads)
    model = TTSModel.load_model(temp=VOICES[wanted][1])
    try:
        voice = quiet.workers(lambda: model.get_state_for_audio_prompt(wanted))        # its helpers step back for good
        (folder() / f"{wanted}.ready").touch()
    except Exception as error:
        if not here:
            raise
        log.warning("The voice %s cannot be fetched now, so %s speaks: %s", wanted, here[0], error)
        voice = model.get_state_for_audio_prompt(here[0])
    return model, voice


class Hurry:
    """Faster at the same pitch: short pieces laid over each other where they fit best, as the sound comes in."""

    def __init__(self, speed: float, rate: int = RATE) -> None:
        import numpy as np
        self.speed, self.piece, self.over, self.seek = speed, int(rate * 0.030), int(rate * 0.010), int(rate * 0.010)
        self._held, self._tail, self._at = np.zeros(0, np.float32), None, 0.0
        self._up = 0.5 - 0.5 * np.cos(np.pi * (np.arange(self.over) + 0.5) / self.over)

    def feed(self, sound, last: bool = False):
        import numpy as np
        sound = np.asarray(sound, np.float32).ravel()
        if abs(self.speed - 1) < 0.02:
            return sound
        self._held, out = np.concatenate([self._held, sound]), []
        while int(self._at) + self.piece + self.over + 2 * self.seek <= len(self._held):
            k = int(self._at)
            if self._tail is not None:
                low = max(0, k - self.seek)
                part = self._held[low:k + self.seek + self.over]
                strong = np.sqrt(np.convolve(part ** 2, np.ones(self.over), "valid") + 1e-6)
                k = low + int(np.argmax(np.correlate(part, self._tail, "valid") / strong))
            now = self._held[k:k + self.piece + self.over].copy()
            if self._tail is not None:
                now[:self.over] = now[:self.over] * self._up + self._tail * (1 - self._up)
            out.append(now[:self.piece])
            self._tail = now[self.piece:]
            self._at += self.piece * self.speed
        done = max(0, int(self._at) - self.seek)
        self._held, self._at = self._held[done:], self._at - done
        if last:
            rest = self._held[int(self._at):].copy()
            if self._tail is not None and len(rest) > self.over:
                rest[:self.over] = rest[:self.over] * self._up + self._tail * (1 - self._up)
            elif self._tail is not None:
                rest = self._tail
            out.append(rest)
        return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


class _Stream(QIODevice):
    """Sound that is still being made while it is played. Silence stands in when the next part is late."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._held, self.whole, self._guard = bytearray(), False, threading.Lock()
        self._given = bytearray()               # the last of what was handed out, for how loud it is
        self.duck, self.paused, self._loud = 1.0, False, style.loud
        self.given = self.fed = 0                   # bytes that were played, and that there are so far
        self.open(QIODevice.OpenModeFlag.ReadOnly)

    def feed(self, sound: bytes, last: bool) -> None:
        with self._guard:
            self._held += sound
            self.fed += len(sound)
            self.whole = last

    def isSequential(self) -> bool:
        return True

    def bytesAvailable(self) -> int:
        with self._guard:
            return len(self._held) + super().bytesAvailable() if self.whole and not self.paused else max(len(self._held), RATE)

    def readData(self, most: int) -> bytes:
        with self._guard:
            most -= most % 2
            want = 0.0 if self.paused else style.loud * self.duck
            if self.paused and self._loud < 0.01:       # she holds her place, without a sound
                out = bytes(min(most, 960))
            else:
                out = bytes(self._held[:min(most, 960) if self.paused else most])
                del self._held[:len(out)]
                self.given += len(out)
                if want != 1.0 or self._loud != 1.0:
                    out = self._softly(out, want)
                out = out if self.whole and not self.paused or out else bytes(min(most, 960))
            self._given += out
            if len(self._given) > 4 * RATE:             # a second is enough: no loudspeaker holds back more
                del self._given[:-2 * RATE]
        if tap is not None and out:
            tap.add(self, out, RATE)
        return out

    def _softly(self, sound: bytes, want: float) -> bytes:
        """As loud as wanted, and there in 20 ms: a step would click."""
        import numpy as np
        samples = np.frombuffer(sound, "<i2").astype(np.float32)
        steps = np.minimum(np.arange(1, len(samples) + 1) / 480, 1.0)
        samples *= self._loud + (want - self._loud) * steps
        self._loud = self._loud + (want - self._loud) * float(steps[-1]) if len(steps) else self._loud
        self._loud = want if abs(self._loud - want) < 1e-3 else self._loud
        return samples.astype("<i2").tobytes()

    def loudness(self, behind: int = 0) -> float:
        """How loud it is, 0 to 1, so many bytes before the last that were handed out."""
        with self._guard:
            end = max(0, len(self._given) - max(0, behind - behind % 2))
            part = bytes(self._given[max(0, end - RATE // 10):end])     # 50 ms
        if len(part) < 2:
            return 0.0
        import numpy as np
        return min(1.0, float(np.sqrt(np.mean(np.frombuffer(part, "<i2").astype(np.float32) ** 2))) / 6000.0)

    def writeData(self, data) -> int:
        return -1


class NaturalVoice(QObject):
    """A voice as ``spatial.narrator`` has them: ``speak`` and ``stop``."""

    spoken = tapped = True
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
        self._duck, self._paused = 1.0, False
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
        self._duck, self._paused = 1.0, False
        self._waiting.clear()
        self._whole = self._playing = False
        self._late.stop()
        self.hush()
        if self._instead:
            self._instead.stop()

    def duck(self, loud: float) -> None:
        """Turns her down while somebody else says something, or up again."""
        self._duck = loud
        if self._buffer is not None:
            self._buffer.duck = loud

    def hold(self, on: bool) -> bool:
        """Silent, and later on from the same word. False when there is nothing to hold."""
        if on and self._done is None:
            return False
        self._paused = on
        if self._buffer is not None:
            self._buffer.paused = on
        return True

    def softly(self, loud: float, pace: float) -> None:
        """How what is said next sounds."""
        style.loud, style.ease = loud, pace

    def so_far(self) -> str:
        """The part of the sentence that was heard, about."""
        if self._buffer is None or not self._buffer.given:
            return ""
        seconds, words = self._buffer.given / (2 * RATE), self._text.split()
        share = self._buffer.given / max(1, self._buffer.fed) if self._buffer.whole else min(1.0, seconds * 17 / max(1, len(self._text)))
        return " ".join(words[:max(1, round(share * len(words)))])

    def _got(self, number: int, sound: bytes, last: bool) -> None:
        if number != self._number:
            return
        self._late.stop()
        self._whole = last
        if isinstance(self._buffer, _Stream):
            self._buffer.feed(sound, last)
            return
        self._waiting.append(sound)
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

    def loudness(self) -> Optional[float]:
        """How loud what is heard from her just now is, 0 to 1. None while this voice says nothing."""
        if self._sink is None or not isinstance(self._buffer, _Stream):
            return None
        return self._buffer.loudness(max(0, self._sink.bufferSize() - self._sink.bytesFree()))      # what waits in the loudspeaker was not heard yet

    # -- the loudspeaker
    def play(self, sound: bytes) -> None:
        """Plays this, and what is still being made as it comes, and then calls ``_next``."""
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
        self._buffer = _Stream(self)
        self._buffer.duck, self._buffer.paused = self._duck, self._paused
        self._buffer.feed(b"".join([sound, *self._waiting]), self._whole)
        self._waiting.clear()
        self._sink = QAudioSink(device, form, self)
        number = self._number

        def changed(state) -> None:
            if number == self._number and state in (QAudio.State.IdleState, QAudio.State.StoppedState) and self._whole and not self._paused:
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
            if tap is not None:
                tap.over(self._buffer)
            self._buffer.deleteLater()
            self._buffer = None
