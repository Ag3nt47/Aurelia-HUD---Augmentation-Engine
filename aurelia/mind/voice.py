"""Hearing and speaking, on this computer only. No sound leaves it.

Speech is told from noise by how loud it is against the room, then written down by faster-whisper
(good, on the processor, so the video card stays free) or PocketSphinx (small and quick, less
exact). A person can hold the talk key, or leave the microphone open and call Aurelia by name.
"""

from __future__ import annotations

import difflib
import logging
import queue
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import fetch
from .duplex import Duplex
from .manner import Heard, listen
from .turns import finished

log = logging.getLogger("aurelia.voice")
RATE = 16000
FRAME = RATE * 30 // 1000            # 30 ms
TALKING_ON_S = 14.0                  # after an exchange, no name is needed for this long
REST_MS = 360                        # after so short a rest what was said is read already, and taken if it sounds complete
SURE_MS = 480                        # longer than a "mm-hm": somebody wants the floor
EARLY_S = 10.0                       # a longer speech is read once, when it is over


class Detector:
    """Cuts a stream of sound into what someone said. Feed it 16 kHz, 16-bit, one channel."""

    def __init__(self, *, start_ms: int = 150, end_ms: int = 750, longest_s: float = 28.0) -> None:
        self._start, self._end, self._longest = start_ms // 30, end_ms // 30, int(longest_s * 1000 // 30)
        self._rest = np.zeros(0, np.int16)
        self._before: deque = deque(maxlen=12)       # what came just before, so that no first sound is lost
        self._speech: list[np.ndarray] = []
        self._floor = 120.0
        self._loud = self._still = 0
        self.speaking = False
        self.level = 0.0
        #: Raised while Aurelia speaks, so that its own voice from the speakers is not taken for a person.
        self.guard = 1.0
        #: Below one for whisper mode: softer sounds are taken for speech too.
        self.keen = 1.0
        self.rested: Optional[np.ndarray] = None     # what was said until the short rest that is just now, for whoever takes it
        self._number = self._last_loud = self._long = 0
        self.marks: deque = deque(maxlen=8)          # for each finished piece, what tells whether anything came after a rest

    @property
    def mark(self) -> tuple[int, int]:
        """This piece of speech and how far it goes: the same after a rest as long as nothing more was said."""
        return self._number, self._last_loud

    @property
    def lasted_ms(self) -> int:
        """How long someone has been speaking, rests at the end not counted."""
        return self._last_loud * 30 if self.speaking else 0

    def feed(self, sound: np.ndarray, whole: bool = False) -> tuple[list[np.ndarray], bool]:
        """The finished pieces of speech in this sound, and whether someone just began to speak.
        ``whole`` ends the current piece now, as when the talk key is let go."""
        self._rest = np.concatenate([self._rest, sound])
        done, began = [], False
        while len(self._rest) >= FRAME:
            frame, self._rest = self._rest[:FRAME], self._rest[FRAME:]
            power = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            loud = power > max(260.0 * self.keen, self._floor * 3.2) * self.guard
            self.level = min(1.0, power / 6000.0)
            if not loud:
                # The room's own noise, followed down fast and up slowly.
                self._floor += (power - self._floor) * (0.2 if power < self._floor else 0.02)
            if not self.speaking:
                self._before.append(frame)
                self._loud = self._loud + 1 if loud else max(0, self._loud - 1)
                if self._loud >= self._start:
                    self.speaking, began, self._still = True, True, 0
                    self._speech = list(self._before)
                    self._number, self._last_loud, self._long = self._number + 1, self._start, self._start
                    self._before.clear()
            else:
                self._speech.append(frame)
                self._still = 0 if loud else self._still + 1
                self._long += 1
                if loud:
                    self._last_loud, self.rested = self._long, None
                elif self._still == REST_MS // 30:
                    self.rested = np.concatenate(self._speech)
                if self._still >= self._end or len(self._speech) >= self._longest:
                    done.append(self._take())
        if whole and self._speech:
            done.append(self._take())
        return done, began

    def _take(self) -> np.ndarray:
        said = np.concatenate(self._speech)
        self.marks.append(self.mark)
        self.rested = None
        self._speech, self.speaking, self._loud, self._still = [], False, 0, 0
        return said

    def drop(self) -> None:
        self.rested = None
        self._speech, self.speaking, self._loud, self._still, self._rest = [], False, 0, 0, np.zeros(0, np.int16)


#: Without it her own name comes out as "or a liar".
PRIMER = "Aurelia is the assistant. Hey Aurelia. Aurelia, open the news. Aurelia, scan the screen. Aurelia, what is this? Thank you, Aurelia."


class WhisperEar:
    name = "faster-whisper"

    def __init__(self, model: str, threads: int = 2) -> None:
        from faster_whisper import WhisperModel
        how = {"device": "cpu", "compute_type": "int8", "cpu_threads": threads}
        try:                            # what is here already needs nobody's leave: the package would ask the internet about it first
            self._model = WhisperModel(model, local_files_only=True, **how)
        except Exception as error:
            if fetch.held:
                raise fetch.Offline("the hearing model is not here, and she works offline") from error
            log.info("The hearing model is fetched, once: %s", type(error).__name__)
            self._model = WhisperModel(model, **how)
        self._english = model.endswith(".en")

    def read(self, sound: np.ndarray, names: str = "") -> str:
        """``names``: what may well be spoken of just now, such as the places on the screen. They are then heard as they are written."""
        parts, _ = self._model.transcribe(sound.astype(np.float32) / 32768.0, beam_size=1, language="en" if self._english else None, vad_filter=False,
                                          condition_on_previous_text=False, initial_prompt=PRIMER, hotwords=names or None)
        return " ".join(part.text.strip() for part in parts if part.no_speech_prob < 0.7).strip()


class SphinxEar:
    """Writes down free speech roughly, and the HUD's own orders better: a short utterance is also
    heard against the list of orders, and only a whole order counts."""

    name = "PocketSphinx"
    ORDERS = ("brief me", "catch me up", "status report", "stop", "stop everything", "never mind", "what is this", "what am i looking at", "compare these", "what changed",
              "lock on", "lock on to this", "let go", "wider", "narrower", "look away", "look again", "open the storyboard", "hide the storyboard", "clear the marks",
              "mute", "voice on", "yes", "go ahead", "no", "go to observer mode", "go to advisor mode")

    def __init__(self) -> None:
        from pocketsphinx import Decoder
        self._free, self._orders = Decoder(samprate=RATE, loglevel="FATAL"), Decoder(samprate=RATE, loglevel="FATAL", lm=None)
        for decoder in (self._free, self._orders):
            for word, sound in (("aurelia", "AO R IY L Y AH"), ("aurelia(2)", "AO R EH L IY AH"), ("consilium", "K AH N S IH L IY AH M"), ("storyboard", "S T AO R IY B AO R D"),
                                ("narrower", "N EH R OW ER"), ("wider", "W AY D ER")):
                if decoder.lookup_word(word) is None:
                    decoder.add_word(word, sound, True)
        self._orders.add_jsgf_string("orders", "#JSGF V1.0; grammar orders; public <order> = [aurelia] ( " + " | ".join(self.ORDERS) + " );")
        self._orders.activate_search("orders")

    @staticmethod
    def _hear(decoder, sound: np.ndarray) -> str:
        decoder.start_utt()
        decoder.process_raw(sound.tobytes(), full_utt=True)
        decoder.end_utt()
        found = decoder.hyp()
        return found.hypstr if found else ""

    def read(self, sound: np.ndarray) -> str:
        free = self._hear(self._free, sound)
        if len(sound) > RATE * 4:
            return free
        order = self._hear(self._orders, sound)
        plain = order.removeprefix("aurelia").strip()
        if order.startswith("aurelia ") and plain not in self.ORDERS:
            begun = [whole for whole in self.ORDERS if plain and whole.startswith(plain)]
            plain = begun[0] if len(begun) == 1 else plain
            order = f"aurelia {plain}"
        if plain not in self.ORDERS:
            return free
        alike = difflib.SequenceMatcher(None, free.replace(" ", ""), order.replace(" ", "")).ratio()
        # Several words in a row are hardly heard by chance; a single one needs the other hearing too.
        return order if " " in order or alike >= 0.5 else free


def ears_here(model: str = "base.en") -> str:
    """How she would hear with no internet: ``good`` (the model is on this computer), ``rough`` (only the small spare), ``fetch``
    (the package is here, its model is not), or nothing."""
    from importlib.util import find_spec
    rough = "rough" if find_spec("pocketsphinx") else ""
    if not find_spec("faster_whisper"):
        return rough
    try:
        from huggingface_hub import try_to_load_from_cache
        there = Path(model).is_dir() or isinstance(try_to_load_from_cache(f"Systran/faster-whisper-{model}", "model.bin"), str)
    except Exception:
        there = False
    return "good" if there else rough or "fetch"


def open_ear(model: str = "base.en", threads: int = 2):
    """The best listener installed, or None. Loading takes a moment, so do it off the drawing thread."""
    for make in (lambda: WhisperEar(model, threads), SphinxEar):
        try:
            return make()
        except ImportError:
            continue
        except Exception as error:  # a model that is not downloaded yet, with no way to fetch it
            log.warning("A listener could not start: %s", error)
    return None


def is_echo(heard: str, spoken: list[str]) -> bool:
    """Whether this is Aurelia's own voice, back through the microphone."""
    def plain(text: str) -> str:
        return " ".join(re.findall(r"[a-z0-9']+", text.lower()))
    said = plain(heard)
    if len(said) < 4:
        return False
    for line in spoken:
        line = plain(line)
        if said in line or difflib.SequenceMatcher(None, said, line).ratio() > 0.72:
            return True
    return False


class Hearing:
    """``feed`` takes sound from any source. ``heard(text, addressed)`` comes from a thread of its
    own with what was said; ``began()`` at once when someone starts to speak, ``sure()`` when it is more than a word of
    agreement, ``nothing()`` when it was no speech, or she herself; ``ready(problem)`` once the ear is loaded, with nothing,
    or with why there is none."""

    def __init__(self, ear: Callable[[], object], *, heard: Callable[[str, bool], None], began: Callable[[], None] = lambda: None, level: Callable[[float], None] = lambda v: None,
                 ready: Callable[[str], None] = lambda problem: None) -> None:
        self._make, self._heard, self._began, self._level, self._ready = ear, heard, began, level, ready
        self.sure: Callable[[], None] = lambda: None
        self.nothing: Callable[[], None] = lambda: None
        self.mode = "off"            # off, hold (while the key is down), open (call it by name)
        self.holding = False
        self.detector = Detector()
        self.duplex: Optional[Duplex] = None         # takes her own voice out of the microphone, when there is one
        self.last = Heard(0.0, 0.0, 0.0)             # how the last thing heard was said
        self.over_her = False                        # and whether she was speaking meanwhile
        self.spoken: deque[str] = deque(maxlen=8)
        self.talking_until = 0.0
        self._speech: queue.Queue = queue.Queue(maxsize=8)
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._told = -1                              # the piece of speech that ``sure`` was called for
        self._blind = False                          # she speaks with a voice nobody can listen in on
        self._blind_loud = self._blind_quiet = 0
        self._read: tuple = (None, "")               # what was read at a short rest, and of which piece
        self.ear = None
        self.problem = ""            # why the last try to get an ear failed; stands until one succeeds
        self.names: Callable[[], str] = lambda: ""      # what may be spoken of just now

    def start(self) -> None:
        if self._thread is None:
            while not self._speech.empty():     # what was said to deaf ears is not answered minutes later
                self._speech.get_nowait()
            self._thread = threading.Thread(target=self._run, name="aurelia-ear", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self.mode = "off"
        while True:                 # nobody waits for what is still unread, nor for a listener that never came
            try:
                self._speech.put_nowait(None)
                return
            except queue.Full:
                try:
                    self._speech.get_nowait()
                except queue.Empty:
                    pass

    def hold(self, down: bool) -> None:
        """The talk key."""
        with self._lock:
            if down:
                self.detector.drop()
                self.holding = True
            elif self.holding:
                self.holding = False
                for said in self.detector.feed(np.zeros(0, np.int16), whole=True)[0]:
                    self._put(said, True, self.detector.marks[-1])

    def exchange(self) -> None:
        """Aurelia just answered: what comes next is taken as an answer to it."""
        self.talking_until = time.monotonic() + TALKING_ON_S

    def hers(self, sounding: bool, tapped: bool = False) -> None:
        """She speaks aloud, or no more. ``tapped``: with a voice whose sound can be taken out of the microphone's."""
        known = tapped and self.duplex is not None
        self._blind = sounding and not known
        self.detector.guard = 2.6 if self._blind else 1.0

    @property
    def unsure(self) -> bool:
        """Whether a sound just now may be she herself: with a voice that cannot be taken out, until headphones are likely."""
        return self._blind and not (self._blind_quiet >= 60 and self._blind_loud * 12 < self._blind_quiet)

    def feed(self, sound: bytes) -> None:
        if self.mode == "off" and not self.holding:
            return
        early = taken_back = sure = False
        with self._lock:
            samples, detector = np.frombuffer(sound, np.int16), self.detector
            if self._blind and len(samples):        # does anything of her come back?
                loud = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) > max(200.0, detector._floor * 2.5)
                self._blind_loud, self._blind_quiet = self._blind_loud * 0.995 + loud * len(samples) / FRAME, self._blind_quiet * 0.995 + (not loud) * len(samples) / FRAME
            if self.duplex is not None:
                samples = self.duplex.feed(samples)
                if self.duplex.retracted and detector.speaking:
                    detector.drop()
                    taken_back = True
            pieces, began = detector.feed(samples)
            marks = list(detector.marks)[len(detector.marks) - len(pieces):]
            holding = self.holding
            if detector.lasted_ms >= SURE_MS and detector.mark[0] != self._told:
                self._told, sure = detector.mark[0], True
            if detector.rested is not None:
                early, detector.rested = (detector.rested, detector.mark), None
        self._level(self.detector.level)
        if taken_back:
            self.nothing()
        if not self.unsure:
            if began:
                self._began()
            if sure:
                self.sure()
        if early and self._speech.empty() and len(early[0]) < EARLY_S * RATE:
            self._put(early[0], holding, early[1], True)
        for piece, mark in zip(pieces, marks):
            self._put(piece, holding, mark)

    def _put(self, sound: np.ndarray, addressed: bool, mark: tuple = (), early: bool = False) -> None:
        if len(sound) >= RATE // 4:
            try:
                self._speech.put_nowait((sound, addressed, mark, early))
            except queue.Full:
                log.info("Too much is being said at once; one piece was left out.")
                self.nothing()

    def _words(self, sound: np.ndarray, mark: tuple) -> str:
        """What was said. What was read at a short rest is not read again when nothing came after it."""
        if mark and self._read[0] == mark:
            return self._read[1]
        text = (self.ear.read(sound, self.names()) if isinstance(self.ear, WhisperEar) else self.ear.read(sound)).strip()
        self._read = (mark, text)
        return text

    def _over(self, mark: tuple) -> bool:
        """Ends the piece now, if nobody has gone on speaking since."""
        with self._lock:
            if not self.detector.speaking or self.detector.mark != mark:
                return False
            self.detector.drop()
            return True

    def _tell_ready(self) -> None:
        try:
            self._ready(self.problem)
        except RuntimeError:                    # she was closed while it was loading
            pass

    def _run(self) -> None:
        self.ear = self._make()
        if self.ear is None:
            self.problem = "Nothing here can turn speech into words. Install Aurelia with the assistant extra, or, if it is there, let me fetch my hearing once while the line is up."
            self._thread = None                 # tried again the next time she is to listen: the line may be back by then
            self._tell_ready()
            return
        self.problem = ""
        self._tell_ready()
        from .commands import called, understand
        while (item := self._speech.get()) is not None:
            sound, addressed, mark, early = item
            try:
                text = self._words(sound, mark)
            except Exception:
                log.exception("Speech could not be read")
                self.nothing()
                continue
            if early and not (text and finished(called(text)[1], understand(text) is not None) and self._over(mark)):
                continue                    # a rest in the middle: the whole of it comes later
            if not text or is_echo(text, list(self.spoken)):
                if text and self._blind:
                    self._blind_quiet = 0
                self.nothing()
                continue
            named, _ = called(text)
            self.last, self.over_her = listen(sound), self._blind or bool(self.duplex and self.duplex.share > 0.05)
            self._heard(text, addressed or named or time.monotonic() < self.talking_until)


class Microphone:
    """The default microphone, through Qt. Open only while it is needed."""

    def __init__(self, take: Callable[[bytes], None]) -> None:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            raise RuntimeError("no microphone was found")
        form = QAudioFormat()
        form.setSampleRate(RATE)
        form.setChannelCount(1)
        form.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(form):
            log.info("The microphone converts to 16 kHz itself.")
        self._source, self._take, self._stream = QAudioSource(device, form), take, None

    def open(self) -> None:
        if self._stream is None:
            self._stream = self._source.start()
            self._stream.readyRead.connect(self._read)

    def _read(self) -> None:
        sound = bytes(self._stream.readAll().data())
        if sound:
            self._take(sound[:len(sound) // 2 * 2])

    def close(self) -> None:
        if self._stream is not None:
            self._source.stop()
            self._stream = None


class Speaker:
    """Says sentences one after the other through a voice from ``spatial.narrator``."""

    def __init__(self, voice, *, started: Callable[[str], None] = lambda s: None, quiet: Callable[[], None] = lambda: None) -> None:
        self._voice, self._started, self._quiet = voice, started, quiet
        self._waiting: deque[str] = deque()
        self.current: Optional[str] = None
        self.last = ""

    def say(self, sentence: str) -> None:
        self._waiting.append(sentence)
        if self.current is None:
            self._next()

    def _next(self) -> None:
        self.current = self._waiting.popleft() if self._waiting else None
        if self.current is None:
            self._quiet()
            return
        self.last = self.current
        self._started(self.current)
        self._voice.speak(self.current, self._next)

    def skip(self, start: str) -> None:
        """Drops every sentence that begins like this: there is no more need to say it."""
        self._waiting = deque(old for old in self._waiting if not old.startswith(start))
        if self.current is not None and self.current.startswith(start):
            self._voice.stop()
            self._next()

    def stop(self) -> Optional[str]:
        """Silent at once. Gives the sentence that was being said, or None if none was."""
        cut, self.current = self.current, None
        self._waiting.clear()
        self._voice.stop()
        return cut
