"""A number that is hazy: several ways to clear it up, each read, and what they agree on.

One way alone proves nothing. A sharpener draws what a letter usually looks like, and may draw the wrong one. So the
picture is cleared in ways that go wrong differently, every result is read, and the letters are put to a vote. A
letter they do not agree on stays a question mark. How sure she is comes from the vote and not from the sharpest picture.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

import numpy as np

from .nets import Nets, _cut

#: From 240 numbers that were blurred, shrunk and made noisy on purpose (tools/try_clearing.py): with a vote of 0.86 and
#: more, 99 in 100 were right, from 0.6 on 91 in 100, below 0.3 hardly any. Clearing up one picture reads no more of them
#: than looking at it as it is (62 and 63 in 100); it is the vote that tells which are right. Six frames read 69.
SURE, LIKELY = 0.86, 0.6
BLURRED = 14.0           # photos have 24 and more, one enlarged to seven times its size has 8


@dataclass
class Cleared:
    text: str = ""                              # what was read; a ? for a letter that stays open
    chance: float = 0.0                         # 0 to 1
    picture: Optional[np.ndarray] = None        # the clearest one
    before: Optional[np.ndarray] = None
    ways: list[tuple[str, str]] = field(default_factory=list)       # each way, and what was read in it

    @property
    def sure(self) -> str:
        return "sure" if self.chance >= SURE and "?" not in self.text else "likely" if self.chance >= LIKELY else "no"

    @property
    def agree(self) -> str:
        same = sum(1 for _, text in self.ways if plain(text) == plain(self.text))
        return f"{same} of {len(self.ways)} ways agree"


def plain(text: str) -> str:
    """Letters and figures alone. An accent is left off, and its letter stays: "Öl" is OL, and was L once."""
    return re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKD", text).upper())


def haze(picture: np.ndarray) -> float:
    """0 is sharp, 1 is a blur. By the size of lettering: a small picture is hazy by itself."""
    import cv2
    grey = cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY)
    spread = float(grey.std()) or 1.0
    edges = float(np.abs(cv2.Laplacian(cv2.resize(grey, None, fx=48 / max(8, grey.shape[0]), fy=48 / max(8, grey.shape[0]), interpolation=cv2.INTER_AREA), cv2.CV_32F)).mean()) / spread
    return min(1.0, max(0.0, 1.25 - edges * 1.6))


def blurred(picture: np.ndarray) -> bool:
    """A whole photo without one sharp edge in it."""
    import cv2
    grey = cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY)
    grey = cv2.resize(grey, None, fx=min(1.0, 900 / max(grey.shape)), fy=min(1.0, 900 / max(grey.shape)), interpolation=cv2.INTER_AREA)
    return float(np.percentile(np.abs(cv2.Laplacian(grey, cv2.CV_32F)), 99.5)) < BLURRED


def _large(strip: np.ndarray, tall: int = 96) -> np.ndarray:
    import cv2
    scale = max(1.0, tall / strip.shape[0])
    return cv2.resize(strip, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def _contrast(strip: np.ndarray) -> np.ndarray:
    import cv2
    grey = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    low, high = np.percentile(grey, (2, 98))
    grey = np.clip((grey.astype(np.float32) - low) * 255 / max(8.0, high - low), 0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.createCLAHE(2.0, (4, 4)).apply(grey), cv2.COLOR_GRAY2BGR)


def _unblur(strip: np.ndarray, spread: float, along: Optional[float] = None, rounds: int = 14) -> np.ndarray:
    """Richardson and Lucy's way back from a known blur: a round one, or a smear in one direction."""
    import cv2
    size = max(3, int(spread * 6) | 1)
    if along is None:
        line = cv2.getGaussianKernel(size, spread)
        blur = line @ line.T
    else:
        blur = np.zeros((size, size), np.float32)
        dx, dy = math.cos(along) * size / 2, math.sin(along) * size / 2
        cv2.line(blur, (round(size / 2 - dx), round(size / 2 - dy)), (round(size / 2 + dx), round(size / 2 + dy)), 1.0)
        blur /= blur.sum()
    seen = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 + 1e-3
    guess = seen.copy()
    for _ in range(rounds):
        guess *= cv2.filter2D(seen / (cv2.filter2D(guess, -1, blur, borderType=cv2.BORDER_REPLICATE) + 1e-3), -1, blur[::-1, ::-1], borderType=cv2.BORDER_REPLICATE)
    return cv2.cvtColor((np.clip(guess, 0, 1) * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def stack(frames: list[np.ndarray]) -> np.ndarray:
    """Several looks at the same thing in a video, laid over each other: the noise goes and the letters stay."""
    import cv2
    first = frames[0]
    grey, total, count = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY), first.astype(np.float32), 1
    for frame in frames[1:]:
        if frame.shape != first.shape:
            frame = cv2.resize(frame, (first.shape[1], first.shape[0]))
        try:
            fit, move = cv2.findTransformECC(grey, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), np.eye(2, 3, dtype=np.float32), cv2.MOTION_EUCLIDEAN, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 40, 1e-3), None, 5)
        except cv2.error:
            continue
        if fit > 0.8:
            total += cv2.warpAffine(frame, move, (first.shape[1], first.shape[0]), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
            count += 1
    return np.clip(total / count, 0, 255).astype(np.uint8)


def ways_for(nets: Optional[Nets], sharpener: bool) -> list[tuple[str, Callable[[np.ndarray], np.ndarray]]]:
    import cv2
    ways: list[tuple[str, Callable]] = [
        ("Enlarged", _large),
        ("More contrast", lambda s: _contrast(_large(s))),
        ("Noise taken out", lambda s: cv2.fastNlMeansDenoisingColored(_large(s), None, 7, 7, 5, 15)),
        ("Blur undone, a little", lambda s: _unblur(_large(s), 2.0)),
        ("Blur undone, more", lambda s: _unblur(_large(s), 3.6)),
        ("Smear undone", lambda s: _unblur(_large(s), 2.6, 0.0)),
    ]
    if sharpener and nets is not None:
        ways += [("Sharpened", nets.sharpen), ("Blur undone, then sharpened", lambda s: nets.sharpen(cv2.resize(_unblur(_large(s), 2.6), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)))]
    return ways


def vote(readings: Iterable[tuple[str, float]]) -> tuple[str, float]:
    """Letter by letter. ``readings`` are (text, how sure the reader was)."""
    given = [(plain(text), weight) for text, weight in readings]
    tried = len(given)
    given = [(text, weight) for text, weight in given if len(text) >= 2]
    if not given:
        return "", 0.0
    longest: Counter = Counter()
    for text, weight in given:
        longest[len(text)] += weight ** 2
    size = longest.most_common(1)[0][0]
    fit = [(text, weight) for text, weight in given if len(text) == size]
    out, share = "", 1.0
    for place in range(size):
        votes: Counter = Counter()
        for text, weight in fit:
            votes[text[place]] += weight ** 2
        letter, count = votes.most_common(1)[0]
        part = count / sum(votes.values())
        share *= part
        out += letter if part >= 0.5 else "?"
    known = sum(weight for _, weight in fit) / tried
    return out, share * math.sqrt(known)


def clear(nets: Nets, strip: np.ndarray, sharpener: bool = True, told: Callable[[str, np.ndarray, str], None] = lambda way, picture, text: None, more: Iterable[np.ndarray] = ()) -> Cleared:
    """``strip`` is one line of lettering, cut out level; ``more`` are later frames of it. ``told`` hears of every way as it is done."""
    done, best = Cleared(before=strip), 0.0
    readings = []
    if more := list(more)[:8]:
        for n, frame in enumerate([strip, *more]):
            text, score = nets.line(_large(frame), turned=False)
            readings.append((text, score))
            done.ways.append((f"Frame {n + 1}", text))
        strip = stack([strip, *more])
    for name, way in ways_for(nets, sharpener):
        try:
            picture = way(strip)
            text, score = nets.line(picture, turned=False)
        except Exception:           # one way that fails leaves the others
            continue
        readings.append((text, score))
        done.ways.append((name, text))
        told(name, picture, text)
        if score >= best or done.picture is None:
            best, done.picture = score, picture
    text, done.chance = vote(readings)
    exact = Counter(t.strip() for t, _ in readings if plain(t) == text)
    done.text = exact.most_common(1)[0][0] if exact else text           # as it is written, with its hyphen
    if text and plain(dict(done.ways).get("Sharpened", "")) == text:      # the nicest to look at, when it says the same
        done.picture = nets.sharpen(strip)
    return done


def cut(picture: np.ndarray, box: tuple[float, float, float, float], room: float = 0.12) -> np.ndarray:
    """A level piece with a little room around it."""
    x, y, w, h = box
    return _cut(picture, (x + w / 2, y + h / 2), (w * (1 + room), h * (1 + 2 * room)), 0.0)
