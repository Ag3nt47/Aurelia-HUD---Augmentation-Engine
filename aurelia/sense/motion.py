"""Tells a playing video from a page that scrolled or a window that opened: it keeps moving inside a frame that stays.

It lives on the tiny copies of a window that the senses take anyway. Six of them, a fifth of a second apart, decide.
"""

from __future__ import annotations

from collections import deque
from typing import Iterable, Optional

import numpy as np

Box = tuple[int, int, int, int]
WIDE = 96
#: So many of the last looks must have changed a place for it to be on the move.
LOOKS, OFTEN, EACH_S = 6, 4, 0.2
THRESHOLD = 5.0
SMALLEST = (200, 110)
#: Without a change for so long it stands still. A paused film goes on being a film while the pointer is on it.
STILL_S = 8.0
#: Looks further apart than this say that something changed, but not that it keeps on changing.
APART_S = 1.5
SLACK = 12          # a window that goes to the whole screen and back is measured a few points differently


def same_place(one: Optional[Box], other: Optional[Box]) -> bool:
    return one is not None and other is not None and all(abs(a - b) <= SLACK for a, b in zip(one, other))


class Motion:
    def __init__(self) -> None:
        self._before: Optional[np.ndarray] = None
        self._maps: deque = deque(maxlen=LOOKS)
        self.where: Optional[Box] = None
        self.changed = 0.0                      # when something last moved here
        self.last = 0.0

    def forget(self) -> None:
        self._before, self.where = None, None
        self._maps.clear()

    def feed(self, picture: np.ndarray, where: Box, at: float) -> bool:
        """One more look at this window. True when it is worth looking again soon."""
        import cv2
        if not same_place(where, self.where):
            self.forget()
            self.where = where
        elif at - self.last > APART_S:
            self._maps.clear()
        height, width = self.where[3], self.where[2]
        small = cv2.resize(picture, (WIDE, max(1, round(WIDE * height / width))), interpolation=cv2.INTER_AREA).astype(np.int16)
        before, self._before, self.last = self._before, small, at
        if before is None or before.shape != small.shape:
            return False
        moved = np.abs(small - before).max(axis=2) > THRESHOLD
        self._maps.append(moved)
        if moved.mean() > 0.01:
            self.changed = at
            return True
        return at - self.changed < 2 * EACH_S

    @property
    def enough(self) -> bool:
        return len(self._maps) == LOOKS

    def changes(self, pictures: Iterable[Box]) -> Optional[Box]:
        """The smallest of these pictures that keeps changing in itself, if only here and there: a ball over a lawn."""
        if len(self._maps) < LOOKS or self.where is None:
            return None
        moved = np.stack(self._maps)
        tall, wide = moved.shape[1:]
        left, top, width, height = self.where
        for box in sorted(pictures, key=lambda one: one[2] * one[3]):
            if box[2] < SMALLEST[0] or box[3] < SMALLEST[1]:
                continue
            a, b = max(0, round((box[0] - left) * wide / width)), max(0, round((box[1] - top) * tall / height))
            c, d = min(wide, round((box[0] + box[2] - left) * wide / width)), min(tall, round((box[1] + box[3] - top) * tall / height))
            inside = moved[:, b:d, a:c]
            if inside.size and (inside.mean(axis=(1, 2)) > 0.004).sum() >= OFTEN and inside.any(axis=0).mean() > 0.04:
                return tuple(int(v) for v in box)
        return None

    def spread(self, x: int, y: int) -> Optional[Box]:
        """What moves in many places at once, look after look: the whole of a video in which much stands still. Two
        blinking advertisements move in two places, and leave most of what is between them as it was."""
        import cv2
        if len(self._maps) < LOOKS or self.where is None:
            return None
        moved = np.stack(self._maps)
        tall, wide = moved.shape[1:]
        joined = cv2.morphologyEx((moved.sum(axis=0) >= 2).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
        count, _, boxes, _ = cv2.connectedComponentsWithStats(joined)
        left, top, width, height = self.where
        best = None
        for number in range(1, count):
            a, b, w, h, _ = (int(v) for v in boxes[number])
            inside, looks = moved[:, b:b + h, a:a + w], 0
            for one in inside:
                rows, columns = np.where(one.any(axis=1))[0], np.where(one.any(axis=0))[0]
                looks += bool(rows.size) and (rows[-1] - rows[0] + 1) * (columns[-1] - columns[0] + 1) > 0.5 * w * h
            box = (round(left + a * width / wide), round(top + b * height / tall), round(w * width / wide), round(h * height / tall))
            if looks < OFTEN or inside.any(axis=0).mean() < 0.3 or box[2] < SMALLEST[0] or box[3] < SMALLEST[1]:
                continue
            if box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3] and (best is None or w * h > best[0]):
                best = (w * h, box)
        return best[1] if best else None

    def found(self, x: int, y: int) -> Optional[Box]:
        """What keeps moving around this point, on the screen."""
        import cv2
        if len(self._maps) < LOOKS or self.where is None:
            return None
        busy = (np.sum(self._maps, axis=0) >= OFTEN).astype(np.uint8)
        tall, wide = busy.shape
        joined = cv2.morphologyEx(busy, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        count, _, boxes, _ = cv2.connectedComponentsWithStats(joined)
        left, top, width, height = self.where
        across, down = width / wide, height / tall
        best = None
        for number in range(1, count):
            a, b, w, h, cells = (int(v) for v in boxes[number])
            box = (round(left + a * across), round(top + b * down), round(w * across), round(h * down))
            if box[2] < SMALLEST[0] or box[3] < SMALLEST[1] or cells < 0.3 * w * h:
                continue
            if best is None or box[2] * box[3] > best[2] * best[3]:
                best = box
        return best


def frame_of(moving: Box, frames: Iterable[Box], x: int, y: int) -> Optional[Box]:
    """The frame the moving part belongs to: the smallest that holds it, for a still sky moves nothing. Without
    one the moving part itself. None when the point is not in it."""
    a, b, w, h = moving
    fits = []
    for frame in frames:
        p, q, r, s = frame
        across = min(a + w, p + r) - max(a, p)
        down = min(b + h, q + s) - max(b, q)
        if across > 0 and down > 0 and across * down >= 0.9 * w * h and w * h >= 0.15 * r * s:
            fits.append(frame)
    chosen = min(fits, key=lambda frame: frame[2] * frame[3], default=moving)
    p, q, r, s = chosen
    return tuple(int(v) for v in chosen) if p <= x <= p + r and q <= y <= q + s else None
