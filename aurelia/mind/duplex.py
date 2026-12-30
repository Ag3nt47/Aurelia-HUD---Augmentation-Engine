"""Hearing a person while she speaks herself: her own voice, back from the loudspeakers, is taken out of the microphone.

``Played`` keeps the last seconds of what her voice gave to the loudspeaker. ``Duplex`` finds that sound again in the
microphone: how late it comes (by correlation) and how strong each pitch of it is (by level), and turns down what it
explains. What is left is the person, the room's own noise, and nothing of her. It works with levels and not with waves, so
it needs no clocks that agree and bears the bend of a small loudspeaker. With headphones nothing of her comes back and nothing
is taken away. While she is silent the sound goes through untouched and costs nothing.

numpy only; no Qt, no thread and no clock of its own. The sound is kept in memory for a few seconds and never written down.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Callable, Optional

import numpy as np

RATE = 16000
HOP, WINDOW = 256, 512                  # 16 ms steps
BINS = WINDOW // 2 + 1
KEPT_S = 6.0                            # so much of her own voice is remembered
LONGEST_S = 0.8                         # from the loudspeaker's buffer to the microphone's, at most
LOOK_S, WEIGH_S = 1.0, 3.0              # so much of the microphone is laid against her voice to find her in it, and to learn how strong she is
SEEK_EVERY_S = 0.25                     # how often it is looked for until it is found; found, it is checked every fourth time
SILENT = 30.0                           # her voice below this (of 32768) is a pause
_HANN = np.sqrt(np.hanning(WINDOW + 1)[:WINDOW]).astype(np.float32)
_EDGES = np.unique(np.round(np.geomspace(4, 240, 21)).astype(int))         # some twenty bands, 125 Hz to 7.5 kHz: one pitch alone jumps about in a room, a band does not
BANDS = len(_EDGES) - 1
_OF = np.clip(np.searchsorted(_EDGES, np.arange(BINS), "right") - 1, 0, BANDS - 1)          # the band of each pitch
RINGS = 0.72                            # what a room still holds of a sound one step later
MORE = 4.4                              # so many times what is expected of her is somebody else (6 to 7 dB)
ENOUGH = 0.22                           # in so many of the bands


def _bands(power: np.ndarray) -> np.ndarray:
    return np.add.reduceat(power[..., :_EDGES[-1]], _EDGES[:-1], axis=-1)


class Played:
    """What her voice gave to the loudspeaker, at 16 kHz, by when it was given. Any thread may write to it."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock, self._lock = clock, threading.Lock()
        self._ring = np.zeros(int(KEPT_S * RATE), np.float32)
        self._end = 0                   # the sample after the last one written; samples are counted from the clock's zero
        self._of: object = None         # the stream that plays now
        self._until = -1.0
        self._mend = 0.0
        self._tail: np.ndarray = np.zeros(0, np.float32)
        self._phase = 0
        taps = np.arange(-24, 25)
        self._low = (np.sinc(taps / 3.0) * np.hamming(len(taps)) * 2 / 3).astype(np.float32)        # 24 kHz to 16: twice as many, below 8 kHz, every third

    def add(self, stream: object, sound: bytes, rate: int = 24000) -> None:
        """The next part of this stream, as loud as it is played. A new stream begins now."""
        samples = np.frombuffer(sound, "<i2").astype(np.float32)
        with self._lock:
            if stream is not self._of:
                self._of, self._tail, self._phase = stream, np.zeros(len(self._low) - 1, np.float32), 0
                self._to(max(int(self._clock() * RATE), self._end))
            samples = self._slower(samples) if rate == 24000 else samples
            for start in range(0, len(samples), RATE):
                self._write(samples[start:start + RATE])
            self._until = self._end / RATE

    def over(self, stream: object) -> None:
        """This stream was stopped: what the loudspeaker has not played of it, it never will."""
        with self._lock:
            if stream is self._of:
                self._of = None
                now = int(self._clock() * RATE)
                if self._end > now:
                    gone = min(self._end - now, len(self._ring))
                    self._ring[np.arange(self._end - gone, self._end) % len(self._ring)] = 0
                    self._until = now / RATE

    def recent(self) -> bool:
        """Whether something of hers may still be in the air."""
        return self._until >= 0 and self._clock() < self._until + LONGEST_S + 0.3

    def between(self, start: int, count: int) -> np.ndarray:
        """These samples of it; silence where there is none."""
        out = np.zeros(count, np.float32)
        with self._lock:
            low, high = max(start, self._end - len(self._ring), 0), min(start + count, self._end)
            if high > low:
                out[low - start:high - start] = self._ring[np.arange(low, high) % len(self._ring)]
        return out

    def _slower(self, sound: np.ndarray) -> np.ndarray:
        twice = np.zeros(len(self._tail) + 2 * len(sound), np.float32)
        twice[:len(self._tail)] = self._tail
        twice[len(self._tail)::2] = sound
        if len(twice) < len(self._low):
            self._tail = twice
            return np.zeros(0, np.float32)
        low = np.convolve(twice, self._low, "valid")
        out = low[self._phase::3]
        self._phase = (self._phase - len(low)) % 3
        self._tail = twice[len(twice) - len(self._low) + 1:]
        return out

    def _to(self, sample: int) -> None:
        gap = min(max(0, sample - self._end), len(self._ring))
        self._ring[np.arange(sample - gap, sample) % len(self._ring)] = 0
        self._end = sample

    def _write(self, samples: np.ndarray) -> None:
        self._ring[np.arange(self._end, self._end + len(samples)) % len(self._ring)] = samples
        self._end += len(samples)


def lateness(near: np.ndarray, far: np.ndarray) -> tuple[int, float]:
    """How many samples later ``far`` is found in ``near``, and how clearly (1.0 is chance, about). ``far`` begins
    ``len(far) - len(near)`` samples earlier than ``near`` does, and that is the longest it can find."""
    size = 1 << (len(far) + len(near) - 1).bit_length()
    near, far = near - near.mean(), far - far.mean()
    cross = np.fft.rfft(near, size) * np.conj(np.fft.rfft(far, size))
    strength = np.abs(cross)
    if not strength.max():
        return 0, 0.0
    hertz = np.fft.rfftfreq(size, 1 / RATE)
    cross *= ((hertz > 150) & (hertz < 5000)) / np.maximum(strength, 1e-3 * strength.max()) ** 0.8       # every pitch counts, the loud ones a little more
    found = np.abs(np.fft.irfft(cross, size))
    most = len(far) - len(near)
    found = np.concatenate([found[size - most:], found[:1]])        # from not late at all to ``most`` samples late
    at = int(np.argmax(found))
    others = np.sort(np.concatenate([found[:max(0, at - 400)], found[at + 400:]]))
    return at, float(found[at] / (4.5 * np.sqrt(np.mean(others ** 2)) + 1e-12)) if len(others) else 0.0


class Duplex:
    """``feed`` takes the microphone's sound and gives it back without her voice, 16 ms later at most."""

    def __init__(self, played: Optional[Played] = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.played, self._clock = played or Played(clock), clock
        self.path = "unknown"           # how her voice comes back: "unknown", "apart" (it does not) or "echo"
        self.late = 0                   # so many samples later, when it does
        self._near = np.zeros(int(WEIGH_S * RATE), np.float32)      # the microphone's last seconds
        self._pos: Optional[int] = None                             # the sample after the last one heard, on the clock's count
        self._drift = 0.0
        self._on = self._under = False
        self._rest = np.zeros(0, np.float32)
        self._last = np.zeros(HOP, np.float32)
        self._laid = np.zeros(HOP, np.float32)
        self._gain = np.zeros(BANDS, np.float32)                    # how much of her comes back in each band, as a share of power
        self._from = 1.0                                            # and from how many steps of her that is known
        self._more = 0.0                                            # in how many bands there is more than her, just now
        self._smear = np.zeros(BANDS, np.float32)
        self._noise = np.zeros(BINS, np.float32)
        self._next_seek = 0
        self._quiet_s = self._loud_s = 0.0
        self._misses = 0
        self._sure_of: list[int] = []
        self._echo = self._heard = 0.0
        self.retracted = False                                      # what was let through a moment ago was she after all

    @property
    def share(self) -> float:
        """How much of what is heard just now is her own voice, from 0 to 1."""
        return min(1.0, self._echo / self._heard) if self._heard else 0.0

    def feed(self, sound: np.ndarray) -> np.ndarray:
        sound = np.asarray(sound)
        now = self._clock()
        self._place(len(sound), now)
        keep = sound[-len(self._near):].astype(np.float32)
        self.retracted = False
        if not self.played.recent():
            out = np.concatenate([self._flush(), sound]).astype(np.int16) if self._on else sound
            self._near = np.concatenate([self._near[len(keep):], keep])
            return out
        if not self._on:
            self._begin()
        self._near = np.concatenate([self._near[len(keep):], keep])
        self._seek()
        self._rest = np.concatenate([self._rest, sound.astype(np.float32)])
        out = []
        at = self._pos - len(self._rest)        # where the rest begins
        while len(self._rest) >= HOP:
            hop, self._rest = self._rest[:HOP], self._rest[HOP:]
            out.append(self._frame(hop, at - HOP))
            at += HOP
        return np.clip(np.rint(np.concatenate(out)), -32768, 32767).astype(np.int16) if out else np.zeros(0, np.int16)

    # -- when was that -----------------------------------------------------------------------------------------
    def _place(self, count: int, now: float) -> None:
        """Sound comes in lumps, and late when the window is busy, never early: the earliest lumps tell when it was."""
        here = int(now * RATE)
        if self._pos is None or abs(here - (self._pos + count)) > 0.4 * RATE:
            self._pos, self._drift = here, 0.0          # it was closed for a while: what was heard before is not what came just before this
            self._near[:] = 0
            return
        self._pos += count
        self._drift += (here - self._pos) * 0.002 if here > self._pos else here - self._pos      # clocks part by the hour
        if abs(self._drift) > 160:
            self._pos += int(self._drift)
            self._drift = 0.0

    # -- where she is in it ----------------------------------------------------------------------------------------
    def _begin(self) -> None:
        """She starts to speak: what the room sounds like without her is in the last second."""
        self._on, self._under = True, False
        frames = np.lib.stride_tricks.sliding_window_view(self._near[-int(LOOK_S * RATE):], WINDOW)[::WINDOW]
        frames = frames[frames.any(axis=1)] if frames.any() else frames         # nothing at all is no room, but a microphone just opened
        self._noise = np.quantile(np.abs(np.fft.rfft(frames * _HANN, axis=1)) ** 2, 0.25, axis=0).astype(np.float32) * 3.0      # a quiet quarter, back to the usual
        self._last, self._laid = self._near[-HOP:].copy(), self._near[-HOP:] * _HANN[HOP:] ** 2
        self._rest = np.zeros(0, np.float32)
        self._smear[:] = 0
        self._more = 0.0
        self._next_seek = self._pos + int(SEEK_EVERY_S * RATE)

    def _flush(self) -> np.ndarray:
        self._on = False
        self._echo = self._heard = 0.0
        return np.concatenate([self._last, self._rest])

    def _seek(self) -> None:
        """Lays the last second against what she said, to find how late it comes back; or to know that it does not."""
        if self._pos < self._next_seek:
            return
        most = int(LONGEST_S * RATE)
        far = self.played.between(self._pos - len(self._near) - most, len(self._near) + most)
        near, latest = self._near[-int(LOOK_S * RATE):], far[-int(LOOK_S * RATE) - most:]
        spoke = float(np.mean(np.abs(latest) > SILENT))
        loud = math.sqrt(float(np.mean(self._near[-RATE // 2:] ** 2))) > 1.6 * self._room() + 60
        self._next_seek = self._pos + int(SEEK_EVERY_S * RATE * (3 if self.path == "echo" and self._misses == 0 and self._more < ENOUGH else 1))
        if spoke < 0.15:
            return
        if not loud:                    # she spoke and nothing came: headphones, or a loudspeaker too soft to matter
            self._quiet_s += SEEK_EVERY_S * (3 if self.path == "echo" and self._misses == 0 else 1)
            if self._quiet_s >= (6.0 if self.path == "echo" else 1.0) and self.path != "apart":
                self._now("apart")
            return
        late, clear = lateness(near, latest)
        if clear >= 1.6:
            self._sure_of = [*self._sure_of, late][-3:]
            twice = len(self._sure_of) > 1 and abs(self._sure_of[-1] - self._sure_of[-2]) < 160
            self._loud_s, self._quiet_s, self._misses = 0.0, 0.0, 0
            if self.path == "echo" and abs(late - self.late) < 160 or clear >= 2.4 or twice:
                before = self.path == "apart" or self._more >= ENOUGH
                self.late = late
                known = self._fit(far, WEIGH_S) or self._fit(far, LOOK_S)
                if known and before:            # a loudspeaker was switched on, or turned up: what was let through was she
                    self.retracted, self._more = True, 0.0
                if self.path == "unknown" or known and self.path == "apart":
                    self._now("echo")
            return
        self._loud_s += SEEK_EVERY_S
        self._misses += 1
        if self.path == "unknown" and self._loud_s >= 0.9:      # loud, and nothing like her: that is somebody else
            self._now("apart")

    def _now(self, path: str) -> None:
        self.path, self._quiet_s, self._loud_s = path, 0.0, 0.0
        if path == "apart":
            self._sure_of.clear()

    def _fit(self, far: np.ndarray, seconds: float) -> bool:
        """How strong each band of her comes back, from the last seconds. Only where the sound goes up and down as she does:
        while somebody else talks too it does not, and what was known before stands."""
        frames, count = np.lib.stride_tricks.sliding_window_view, int(seconds * RATE)
        near = _bands(np.abs(np.fft.rfft(frames(self._near[-count:], WINDOW)[HOP::HOP] * _HANN, axis=1)) ** 2)
        first = len(far) - count - self.late
        if first < 0:
            return False
        hers = _bands(np.abs(np.fft.rfft(frames(far[first:first + count], WINDOW)[::HOP] * _HANN, axis=1)) ** 2)
        hers = np.maximum(hers[1:], hers[:-1])                                  # a little early and a little late
        for step in range(1, len(hers)):
            hers[step] = np.maximum(hers[step], RINGS * hers[step - 1])
        near = near[:len(hers)]
        noise = _bands(self._noise)
        plain = (hers > 0.01 * hers.max(axis=0)) & (hers > SILENT ** 2 * WINDOW / 8) & (near > 4 * noise)
        least = 12 if self._gain.any() else 24                                  # the first time it takes more to go by
        alike, gain = [], np.full(BANDS, np.nan)
        for band in range(BANDS):
            here = plain[:, band]
            if here.sum() >= least:
                a, b = np.log(near[here, band]), np.log(hers[here, band])
                gain[band] = np.exp(np.median(a - b))
                alike.append(float(np.corrcoef(a, b)[0, 1]) if a.std() > 0.1 and b.std() > 0.1 else 0.0)
        if len(alike) < BANDS // 3 or np.median(alike) < 0.6:
            return False
        self._from = max(self._from, float(np.median(plain.sum(axis=0))))
        middle = float(np.nanmedian(gain))
        new = np.where(np.isnan(gain), self._gain if self._gain.any() else middle, gain)
        self._gain = (new if not self._gain.any() or self._more >= ENOUGH else 0.5 * self._gain + 0.5 * new).astype(np.float32)
        return True

    def _room(self) -> float:
        return math.sqrt(float(self._noise.sum())) * 2 / WINDOW

    # -- taking her out ----------------------------------------------------------------------------------------------
    def _frame(self, hop: np.ndarray, start: int) -> np.ndarray:
        """The hop before this one, without her. ``start`` is where the two of them begin."""
        whole = np.fft.rfft(np.concatenate([self._last, hop]) * _HANN)
        power = np.abs(whole) ** 2
        if self.path == "apart":
            keep = None
        else:
            keep = self._keep(power, start)
        self._heard = 0.8 * self._heard + 0.2 * float(power.sum())
        if keep is not None:
            self._echo = 0.8 * self._echo + 0.2 * float((power * (1 - keep ** 2)).sum())
            whole = whole * keep
        else:
            self._echo *= 0.8
        back = np.fft.irfft(whole, WINDOW).astype(np.float32) * _HANN
        out = self._laid + back[:HOP] if self._under else back[:0]              # the first hop was given back before she began
        self._under = True
        self._laid, self._last = back[HOP:], hop
        return out

    def _keep(self, power: np.ndarray, start: int) -> Optional[np.ndarray]:
        """How much of each pitch stays, from what of her is expected in it. The room's own noise always stays."""
        if self.path == "unknown":
            hers = self.played.between(start - int(LONGEST_S * RATE), int(LONGEST_S * RATE) + WINDOW)
            if np.abs(hers).max() < SILENT:
                return None
            return np.minimum(1.0, np.sqrt(self._noise / (power + 1e-3)))       # she may be all of it: nothing is let through until that is known
        far = self.played.between(start - self.late, WINDOW + HOP)              # a little early and a little late
        both = _bands(np.abs(np.fft.rfft(np.stack([far[:WINDOW], far[HOP:]]) * _HANN, axis=1)) ** 2)
        self._smear = np.maximum(both.max(axis=0), RINGS * self._smear)         # the room rings on
        near, hers = _bands(power), self._gain * self._smear
        much = MORE * (1 + 30 / self._from)                                     # little is known of the room yet: it takes more to be somebody else
        self._more = 0.55 * self._more + 0.45 * float(np.mean(near > much * hers + 2 * _bands(self._noise)))
        room = np.minimum(1.0, np.sqrt(self._noise / (power + 1e-3)))
        if not self._gain.any() or self._more < ENOUGH:
            return room
        left = np.maximum(0.0, 1.0 - 1.5 * hers / (near + 1e-3)) * (near > 0.7 * much * hers)
        return np.maximum(np.sqrt(left)[_OF], room)
