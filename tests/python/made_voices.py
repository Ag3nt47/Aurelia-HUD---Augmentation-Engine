"""Voices, rooms and a clock made from nothing, for the tests of hearing: no microphone, no recording, no person."""

import numpy as np

RATE = 16000
VOWELS = ((730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240), (530, 1840, 2480), (570, 840, 2410), (440, 1020, 2240), (660, 1720, 2410))


def _ring(sound, hertz, wide, rate):
    """One resonance of a mouth."""
    from numpy.fft import irfft, rfft
    size = 1 << (len(sound) + 2048).bit_length()
    r = np.exp(-np.pi * wide / rate)
    n = np.arange(2048)
    ring = r ** n * np.sin(2 * np.pi * hertz * (n + 1) / rate)
    return irfft(rfft(sound, size) * rfft(ring, size), size)[:len(sound)]


def talk(seconds, pitch=120.0, seed=1, rate=RATE, loud=3000.0, whispered=False, hum=False, rests=True):
    """Something like speech: syllables of changing vowels, hisses and short rests. ``hum`` is a closed mouth: "mm-hm"."""
    draw = np.random.default_rng(seed)
    count = int(seconds * rate)
    out, at = np.zeros(count), 0
    while at < count:
        long = int(rate * draw.uniform(0.09, 0.22))
        n = np.arange(long)
        shape = np.sin(np.pi * (n + 0.5) / long) ** 0.6
        hertz = pitch * (1 + 0.18 * np.sin(2 * np.pi * (draw.uniform() + n / long * 0.7))) * draw.uniform(0.9, 1.15)
        beats = np.diff(np.floor(np.cumsum(hertz) / rate), prepend=0)
        source = draw.normal(0, 0.12, long) if whispered else beats + draw.normal(0, 0.01, long)
        if hum:
            piece = _ring(source, 250, 60, rate) + 0.05 * _ring(source, 1100, 200, rate)
        else:
            piece = sum(_ring(source, f * draw.uniform(0.95, 1.05), 70 + 40 * k, rate) * 0.7 ** k for k, f in enumerate(VOWELS[draw.integers(len(VOWELS))]))
        piece = piece * shape / (np.sqrt(np.mean(piece ** 2)) + 1e-9)
        if not hum and draw.uniform() < 0.35:                   # an s, or something like it
            hiss = np.diff(draw.normal(0, 1, int(rate * 0.07)), prepend=0)
            piece = np.concatenate([hiss * 0.5 * np.hanning(len(hiss)), piece])
        if rests and draw.uniform() < 0.2:
            piece = np.concatenate([piece, np.zeros(int(rate * draw.uniform(0.05, 0.18)))])
        part = piece[:count - at]
        out[at:at + len(part)] = part * draw.uniform(0.6, 1.1)
        at += len(piece)
    return out / np.sqrt(np.mean(out ** 2)) * loud


def room(sound, late_s=0.18, strength=0.3, rings_s=0.35, seed=3, rate=RATE, bent=True):
    """Her voice by way of a small loudspeaker and a room, as the microphone gets it."""
    draw = np.random.default_rng(seed)
    if bent:
        sound = np.tanh(sound / 20000.0) * 20000.0
    n = int(rate * rings_s)
    path = draw.normal(0, 1, n) * 10 ** (-3 * np.arange(n) / n) * 0.09
    path[0] = 1.0
    path = np.convolve(path, [0.2, 0.6, 0.2])
    size = 1 << (len(sound) + len(path)).bit_length()
    back = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(path, size), size)[:len(sound)]
    late = int(late_s * rate)
    return np.concatenate([np.zeros(late), back])[:len(sound)] * strength


def noise(seconds, loud=60.0, seed=9, rate=RATE):
    draw = np.random.default_rng(seed).normal(0, 1, int(seconds * rate) + 8)
    out = np.convolve(draw, np.ones(5) / 5, "valid")[:int(seconds * rate)]
    return out / out.std() * loud


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now
