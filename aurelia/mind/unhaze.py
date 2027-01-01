"""Lettering in a video that is too hazy to read: several strips of it, from pictures that follow each other, made into one reading.

A smear or a shadow spoils other letters in every picture, and the network that reads is wrong in another way when the same letters are
given to it wider or crisper. So it is not one picture that is believed, but what many readings of many pictures have in common:
each picture as it is, all of them laid over each other, and that made crisper, levelled, and with the smear of its movement undone.
Reading a strip takes a hundredth of a second, so there is time for it. It stops as soon as they agree.

How it was measured: 83 pieces that were followed through videos of trams, ferries, trucks and old cars, 57 things
that were followed and bear no lettering, and 460 words and numbers that were smeared on purpose (as tools/try_unhaze.py does). The large, slow reader was tried as one
more voice: it took longer than all the rest and changed next to nothing. It is asked only where that is wanted, to confirm a reading. Letter by letter, a line can be put together that
nobody read; that made more wrong lines than right ones, and is used only to tell which letters are open.
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from .clearing import LIKELY, SURE, Cleared, _contrast, _unblur
from .nets import _cut

MOST = 6                    # strips that are looked at
TALL, WIDE = 64, 1000       # how large they are laid over each other
FITS = 0.75                 # less like the first one than this, it shows something else by now
CRISP = 0.6                 # of the crispest: what is hazier is read by itself, and left out where they are laid over each other
STRETCHED = (1.0, 1.5)      # letters are read as they are, and wider: narrow ones come out far better
OPEN_S = (0.02, 0.03)       # how long a camera looks for one picture: so long is the smear of what moves
LEAST_READ = 0.45           # a reading below this is none
ENOUGH = 2.0                # so many good readings that say the same are believed
ONE_LOOK = 0.9              # of a single picture all readings may be wrong alike
WITHIN_S = 0.8              # no new way is begun after this

Reading = tuple[str, float]         # what was read, and how sure the reader was


def key(text: str) -> str:
    """What two readings are compared by: letters and figures of any script, without accents. "Café-Bar" and "CAFE BAR" are the same."""
    return re.sub(r"[\W_]", "", "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))).upper()


def _weight(score: float) -> float:
    return max(0.0, (score - LEAST_READ) / (1 - LEAST_READ)) ** 3


def agreed(readings: Iterable[Reading]) -> tuple[str, float]:
    """What they have in common, and how sure that is. Only what was read as a whole line is given back. Letters that are in doubt become a
    question mark, and "" is for nothing that can be read."""
    text, chance, told = _most(readings)
    return (text, chance) if chance >= LIKELY else (_open_letters(text, told), chance)


def _most(readings: Iterable[Reading]) -> tuple[str, float, list[tuple[str, str, float]]]:
    """The line that has most behind it, however little that is; how sure it is; and each reading with its weight."""
    told = [(text.strip(), key(text), _weight(score)) for text, score in readings]
    told = [one for one in told if one[1] and one[2] > 0]
    if not told:
        return "", 0.0, []
    behind: dict[str, float] = defaultdict(float)
    for _, line, weight in told:
        behind[line] += weight
    best = max(behind, key=lambda line: behind[line])
    # In some of the pictures an end of it is cut off. The longer one is right, where enough of them have it.
    best = next((line for line in sorted(behind, key=len, reverse=True) if line != best and best in line and behind[line] >= 0.35 * behind[best]), best)
    total = sum(weight if line == best else weight * (0.5 if line in best or best in line else 1.0) for line, weight in behind.items())
    chance = behind[best] / total * (1 - math.exp(-behind[best] / ENOUGH))
    if len(best) < 2:
        chance *= 0.7                   # a single stroke is an "I", an "L" or the edge of a window
    spelled: dict[str, float] = defaultdict(float)
    for text, line, weight in told:
        if line == best:
            spelled[text] += weight
    return max(spelled, key=lambda one: spelled[one]), chance, told


def _open_letters(text: str, told: Sequence[tuple[str, str, float]]) -> str:
    """The letters that the other readings do not have in that place are open. "" when that is half of them or more."""
    share, total = [0.0] * len(text), [0.0] * len(text)
    low = text.lower()
    for other, _, weight in told:
        cut_off = low.find(other.lower())           # an end that was cut off in that picture speaks for no other letter
        for n in range(len(text)) if cut_off < 0 else range(cut_off, cut_off + len(other)):
            total[n] += weight
        for block in SequenceMatcher(None, low, other.lower(), autojunk=False).get_matching_blocks():
            for n in range(block.a, block.a + block.size):
                share[n] += weight
    out = "".join(letter if not letter.isalnum() or has >= 0.6 * of else "?" for letter, has, of in zip(text, share, total))
    known = sum(letter.isalnum() for letter in out)
    return out if known >= 2 and known > out.count("?") else ""


def crispness(strip: np.ndarray) -> float:
    """How steep the edges of the letters are, for how tall they are and how much they stand out. Lettering that is smeared has less."""
    import cv2
    grey = cv2.cvtColor(strip[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    low, high = np.percentile(grey, (5, 95))
    steep = np.abs(cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3)) + np.abs(cv2.Sobel(grey, cv2.CV_32F, 0, 1, ksize=3))
    return float(np.percentile(steep, 90)) / 8 / max(12.0, float(high - low)) * grey.shape[0]


def _sized(strip: np.ndarray, wide: int, tall: int) -> np.ndarray:
    import cv2
    return cv2.resize(strip, (wide, tall), interpolation=cv2.INTER_CUBIC if tall > strip.shape[0] else cv2.INTER_AREA)


def _stretched(strip: np.ndarray, by: float) -> np.ndarray:
    return strip if by == 1.0 else _sized(strip, max(8, round(strip.shape[1] * by)), strip.shape[0])


def _crisper(strip: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.addWeighted(strip, 2.5, cv2.GaussianBlur(strip, (0, 0), 2.0), -1.5, 0)


def laid_over(first: np.ndarray, others: Sequence[np.ndarray]) -> list[tuple[float, np.ndarray]]:
    """Each of the others moved, turned and sized, by parts of a pixel, until it lies on the first; and how well it does, 1 at best."""
    import cv2
    tall, wide = first.shape[:2]
    small = min(1.0, 48 / tall, 320 / wide)

    def seen(strip: np.ndarray) -> np.ndarray:
        grey = cv2.cvtColor(cv2.resize(strip, None, fx=small, fy=small, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(grey, (0, 0), 1.0).astype(np.float32)

    grey, out = seen(first), []
    fade = cv2.createHanningWindow(grey.shape[::-1], cv2.CV_32F)
    for other in others:
        other = _sized(other, wide, tall)
        its = seen(other)
        (dx, dy), _ = cv2.phaseCorrelate(grey, its, fade)
        starts = [(0.0, 0.0)]
        if 1 < abs(dx) + abs(dy) and abs(dx) < 0.35 * grey.shape[1] and abs(dy) < 0.5 * grey.shape[0]:
            starts.insert(0, (dx, dy))
        best: Optional[tuple[float, np.ndarray]] = None
        for dx, dy in starts:
            try:
                fit, move = cv2.findTransformECC(grey, its, np.float32([[1, 0, dx], [0, 1, dy]]), cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 30, 1e-3), None, 3)
            except cv2.error:               # they have nothing in common
                continue
            if best is None or fit > best[0]:
                best = float(fit), move
            if fit > 0.9:
                break
        if best is None or not math.isfinite(best[0]):
            out.append((0.0, other))
            continue
        move = best[1].copy()
        move[:, 2] /= small
        out.append((best[0], cv2.warpAffine(other, move, (wide, tall), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)))
    return out


def together(strips: Sequence[np.ndarray], crisp: Optional[Sequence[float]] = None) -> tuple[np.ndarray, float]:
    """One larger picture of them all: the noise goes, and the letters stay. The crispest counts most, the smeared ones and those that show
    something else not at all. Also how many times larger than the crispest strip it is."""
    crisp = list(crisp if crisp is not None else map(crispness, strips))
    at = int(np.argmax(crisp))
    best = strips[at]
    larger = min(max(1.0, min(4.0, TALL / best.shape[0])), WIDE / best.shape[1])
    first = _sized(best, max(8, round(best.shape[1] * larger)), max(8, round(best.shape[0] * larger)))
    rest = [(strip, good) for n, (strip, good) in enumerate(zip(strips, crisp)) if n != at and good > CRISP * crisp[at]]
    total, weight = first.astype(np.float32) * crisp[at] ** 2, crisp[at] ** 2
    for (fit, laid), (_, good) in zip(laid_over(first, [strip for strip, _ in rest]), rest):
        if fit > FITS:
            total += laid.astype(np.float32) * good ** 2
            weight += good ** 2
    return (np.clip(total / weight, 0, 255).astype(np.uint8) if weight else first), larger


def _level(nets: Any, picture: np.ndarray) -> Optional[np.ndarray]:
    """The line of lettering itself, cut out at the angle it stands at."""
    import cv2
    room = round(0.3 * picture.shape[0])
    wider = cv2.copyMakeBorder(picture, room, room, room, room, cv2.BORDER_REPLICATE)
    line = max(nets.writing(wider, 0.2, longest=min(640, max(256, wider.shape[1]))), key=lambda one: one.size[0] * one.size[1], default=None)
    return _cut(wider, line.middle, line.size, line.tilt) if line is not None and min(line.size) >= 8 else None


def _different(strips: Iterable[np.ndarray]) -> list[np.ndarray]:
    """A video that was stopped gives the same picture six times: that is one look, and not six that agree."""
    out: list[np.ndarray] = []
    for strip in strips:
        if strip is None or strip.ndim != 3 or min(strip.shape[:2]) < 5:
            continue
        strip = np.ascontiguousarray(strip[..., :3])
        if not any(strip.shape == other.shape and float(np.abs(strip.astype(np.int16) - other).mean()) < 1.5 for other in out):
            out.append(strip)
    return out[:MOST]


def _readers(nets: Any, letters: str) -> list[str]:
    """The ordinary reader, and the one of the letters that are written there. Both are heard: they are wrong in different places."""
    has = getattr(getattr(nets, "abilities", None), "has", None)
    return ["reader", *(f"reader_{one}" for one in [letters or "latin"] if has is not None and has(f"reader_{one}"))]


def unhaze(nets: Any, strips: Sequence[np.ndarray], speed: tuple[float, float] = (0.0, 0.0), sharpener: bool = True, letters: str = "", within_s: float = WITHIN_S, slow: bool = False) -> Cleared:
    """``strips``: the same lettering cut out of several pictures, in any order. ``speed``: how it moves, in pixels a second of those pictures.
    ``letters``: the reader of the country, as for ``Nets.line``; that of the Latin letters is heard by itself where she has it.

    ``slow``: what stays open is given to the large reader as well, where nothing else waits: half a second to two more. Its word is not
    taken by itself. Only where it says letter for letter what had most behind it before, that is believed, and is likely and no more.

    What comes back with a chance below LIKELY, or with a question mark in it, was not made out."""
    began, strips = time.monotonic(), _different(strips)
    done = Cleared()
    if not strips:
        return done
    crisp = [crispness(strip) for strip in strips]
    strips = [strips[n] for n in np.argsort(-np.array(crisp), kind="stable")]
    crisp.sort(reverse=True)
    done.before = strips[0]
    readers, readings = _readers(nets, letters), []
    shown: list[tuple[str, np.ndarray, str]] = []

    def read(name: str, picture: np.ndarray, widths: Sequence[float] = STRETCHED, show: bool = False) -> None:
        for by in widths:
            given = _stretched(picture, by)
            said = [nets._line(reader, given, False, False) for reader in readers] if len(readers) > 1 and hasattr(nets, "_line") else [nets.line(given, turned=False, letters=letters)]
            readings.extend(said)
            text = max(said, key=lambda one: one[1])[0]
            done.ways.append((name if by == 1.0 else f"{name}, wider", text))
            if show:
                shown.extend((name, picture, one[0]) for one in said)

    def settled(enough: float = SURE) -> bool:
        done.text, chance = agreed(readings)
        done.chance = chance if len(strips) > 1 else ONE_LOOK * chance
        return done.chance >= enough or time.monotonic() - began >= within_s

    def frames(those: range) -> None:
        for n in those:
            read(f"Picture {n + 1}", strips[n])

    picture, larger = together(strips, crisp)
    clear_one = _crisper(picture)
    done.picture = clear_one

    def smear() -> None:
        long = math.hypot(*speed) * larger
        for open_s in OPEN_S:
            if 3 < long * open_s < 0.8 * picture.shape[0]:
                read("Smear undone", _unblur(picture, long * open_s / 6, math.atan2(speed[1], speed[0])), (1.0,), show=True)

    def levelled() -> None:
        if (level := _level(nets, clear_one)) is not None:
            read("Levelled", level, show=True)

    def others() -> None:
        read("More contrast", _contrast(picture), (1.0,))
        read("Blur undone, a little", _unblur(picture, 2.0), (1.0,), show=True)
        read("Blur undone, more", _unblur(picture, 3.2), (1.0,))

    # Two pictures and what is laid over each other come first: what a single picture gives says the same each time, right or wrong.
    steps = (lambda: (frames(range(min(2, len(strips)))), read("Laid over each other", picture, show=True)), lambda: frames(range(2, len(strips))), lambda: read("Made crisper", clear_one, show=True), levelled, smear, others)
    for n, step in enumerate(steps):
        try:
            step()
        except Exception:                   # one way that fails leaves the others
            continue
        if settled(0.92 if n < 2 else SURE) or n >= 3 and max((score for _, score in readings), default=0.0) < 0.6:
            break
    if sharpener and done.chance < LIKELY and time.monotonic() - began < 0.6 * within_s:
        try:
            read("Sharpened", nets.sharpen(picture, 240), (1.0,), show=True)
            settled()
        except Exception:
            pass
    if slow and done.chance < LIKELY:
        open_one, _, _ = _most(readings)
        text, score = nets.finer(strips[0], 0.0) if len(key(open_one)) >= 3 else ("", 0.0)
        done.ways.append(("The large reader", text))
        if score >= 0.8 and key(text) == key(open_one):
            done.text, done.chance = open_one, LIKELY + 0.05
    # The picture that is shown is one in which the reader read what is told. What only the sharpener drew is never preferred to it.
    same = {name: view for name, view, text in shown if key(text) == key(done.text)}
    done.picture = next((same[name] for name in ("Levelled", "Made crisper", "Smear undone", "Sharpened", "Blur undone, a little", "Laid over each other") if name in same), clear_one)
    return done


__all__ = ["agreed", "crispness", "key", "laid_over", "together", "unhaze"]
