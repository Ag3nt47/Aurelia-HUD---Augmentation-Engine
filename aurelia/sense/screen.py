"""The picture of the screen, taken cheaply and with Aurelia itself left out of it.

``Eyes`` grabs only the piece asked for. Where one of Aurelia's own windows covers the picture,
the pixels last seen there are kept (or, where none were, the colour around them), so the reticle never snaps to its own brackets and a model
is never shown them. ``Glance`` watches one piece of it through a tiny copy to know that
something changed, and where, without keeping or sending anything.
"""

from __future__ import annotations

import io
import logging
import threading
import time
from typing import Any, Callable, Iterable, Optional

import numpy as np

from .beneath import rgb

log = logging.getLogger("aurelia.sense")

Box = tuple[int, int, int, int]  # left, top, width, height


def _groups(boxes: list[tuple[int, int, int, int]], gap: int) -> list[tuple[int, int, int, int]]:
    """Boxes (left, top, right, bottom) that touch, or nearly, joined into one."""
    out: list[tuple[int, int, int, int]] = []
    for box in boxes:
        joined = True
        while joined:
            joined = False
            for other in out:
                if box[0] <= other[2] + 2 * gap and other[0] <= box[2] + 2 * gap and box[1] <= other[3] + 2 * gap and other[1] <= box[3] + 2 * gap:
                    out.remove(other)
                    box, joined = (min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3])), True
                    break
        out.append(box)
    return out


#: So long a place where a window of hers was counts as hers still, and from this many pixels on it is a window and no reticle.
LATELY_S, WINDOW = 0.25, 20_000


class Eyes:
    """Use one from one thread. ``own`` gives the boxes Aurelia is drawing in right now, ``beneath`` can say what
    lies under them."""

    _beneath: Any = None
    unseen: Optional[np.ndarray] = None     # of the last careful picture: where not even a look beneath told what is there. None: no careful one
    _lately: tuple = ()         # her windows a moment ago, and when
    sure = False                # whether the next pictures are worth asking for all that is hidden

    def __init__(self, own: Callable[[], Iterable[Box]] = tuple, beneath: Any = None) -> None:
        import mss
        self._grabber = mss.mss()
        self._own, self._beneath = own, beneath
        whole = self._grabber.monitors[0]
        self.origin = (whole["left"], whole["top"])
        self.size = (whole["width"], whole["height"])
        self._clean: Optional[np.ndarray] = None
        self._known: Optional[np.ndarray] = None
        self._careful_at, self._careful_took = 0.0, 0.0

    def _drawn(self) -> list[Box]:
        """Where she draws: now, and for her windows also where they were just before. One that moved, grew or went while
        the picture was taken still stands in it at its old place, and its words would be read as something in the street."""
        now, boxes = time.monotonic(), [tuple(int(v) for v in box) for box in self._own()]
        kept = {box: at for at, box in self._lately if now - at < LATELY_S}
        kept.update((box, now) for box in boxes if box[2] * box[3] >= WINDOW)
        self._lately = tuple((at, box) for box, at in kept.items())
        return boxes + [box for box in kept if box not in boxes]

    def forget(self) -> None:
        """What was seen before is out of date: nothing was looked at for a while."""
        if self._known is not None:
            self._known[:] = False

    def desktop(self) -> Box:
        return (*self.origin, *self.size)

    def quick(self, box: Box, careful_s: float = 0.5) -> tuple[np.ndarray, tuple[int, int]]:
        """The same for a playing video, many times a second. What lies under her own windows is worked out only every so
        often, and never for more than a tenth of the time; in between it is shown as it was then."""
        import cv2
        now = time.monotonic()
        if self._clean is None or now - self._careful_at >= max(careful_s, 9 * self._careful_took):
            out = self.grab(box)
            self._careful_at = time.monotonic()
            self._careful_took = self._careful_at - now
            return out
        left, top = max(self.origin[0], int(box[0])), max(self.origin[1], int(box[1]))
        right, bottom = min(self.origin[0] + self.size[0], int(box[0] + box[2])), min(self.origin[1] + self.size[1], int(box[1] + box[3]))
        if right <= left or bottom <= top:
            return np.zeros((0, 0, 3), np.uint8), (left, top)
        self._drawn()                           # where they are before it, too
        self.unseen = None
        shot = self._grabber.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        fresh = cv2.cvtColor(np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4), cv2.COLOR_BGRA2RGB)
        x, y = left - self.origin[0], top - self.origin[1]
        height, width = fresh.shape[:2]
        for own in self._drawn():
            ox, oy = int(own[0]) - left, int(own[1]) - top
            a, b, c, d = max(0, ox), max(0, oy), min(width, ox + int(own[2])), min(height, oy + int(own[3]))
            if c > a and d > b:
                fresh[b:d, a:c] = self._clean[y + b:y + d, x + a:x + c]
        return fresh, (left, top)

    def grab(self, box: Box) -> tuple[np.ndarray, tuple[int, int]]:
        """An RGB picture of the box (cut to the desktop), and the corner it really starts at."""
        left = max(self.origin[0], int(box[0]))
        top = max(self.origin[1], int(box[1]))
        right = min(self.origin[0] + self.size[0], int(box[0] + box[2]))
        bottom = min(self.origin[1] + self.size[1], int(box[1] + box[3]))
        if right <= left or bottom <= top:
            return np.zeros((0, 0, 3), np.uint8), (left, top)
        self._drawn()                           # where they are before it, too
        shot = self._grabber.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        fresh = rgb(np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4))
        return self._without_self(fresh, left, top), (left, top)

    def _without_self(self, fresh: np.ndarray, left: int, top: int) -> np.ndarray:
        if self._clean is None:
            self._clean = np.zeros((self.size[1], self.size[0], 3), np.uint8)
            self._known = np.zeros((self.size[1], self.size[0]), bool)
        x, y = left - self.origin[0], top - self.origin[1]
        height, width = fresh.shape[:2]
        behind, known = self._clean[y:y + height, x:x + width], self._known[y:y + height, x:x + width]
        boxes = []
        for own in self._drawn():
            ox, oy = int(own[0]) - left, int(own[1]) - top
            a, b, c, d = max(0, ox), max(0, oy), min(width, ox + int(own[2])), min(height, oy + int(own[3]))
            if c > a and d > b:
                boxes.append((a, b, c, d))
        covered = np.zeros((height, width), np.uint8)
        for a, b, c, d in boxes:
            covered[b:d, a:c] = 1
        if boxes and self._beneath is not None:
            try:
                left_over = self._beneath.fill(fresh, left, top, covered.astype(bool), self.sure)
            except Exception as error:
                log.warning("What lies under my own windows could not be asked for: %s", error)
                self._beneath = None
            else:
                covered = left_over.astype(np.uint8)
                boxes = [box for box in boxes if covered[box[1]:box[3], box[0]:box[2]].any()]
        # Only the pieces around what is drawn are worked on: a screen is large and a reticle small.
        for a, b, c, d in _groups(boxes, 4):
            piece = (slice(max(0, b - 4), d + 4), slice(max(0, a - 4), c + 4))
            self._mend(fresh[piece], behind[piece], known[piece], covered[piece])
        covered = covered.astype(bool)
        self.unseen = covered
        known |= ~covered
        behind[:] = fresh
        return fresh

    @staticmethod
    def _mend(fresh: np.ndarray, behind: np.ndarray, known: np.ndarray, covered: np.ndarray) -> None:
        """Puts what is really there where Aurelia draws, as far as that is known."""
        import cv2
        # What was seen here before counts only while the edge around it looks as it did then: a
        # window may have opened, or a page moved on, since.
        inside = covered.astype(bool)
        edge = (cv2.dilate(covered, np.ones((7, 7), np.uint8)) > covered) & known
        then, now = behind[edge].astype(np.int16), fresh[edge]
        if len(now) and (np.abs(now - then).max(axis=1) > 14).mean() > 0.12:
            known &= ~inside
        fresh[inside] = behind[inside]
        holes = inside & ~known
        if holes.any() and not holes.all():
            # Each takes the colour of the nearest pixel that is known: no shape and no word comes of that.
            _, nearest = cv2.distanceTransformWithLabels(holes.astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
            colours = np.zeros((int(nearest.max()) + 1, 3), np.uint8)
            colours[nearest[~holes]] = fresh[~holes]
            fresh[holes] = colours[nearest[holes]]
        elif holes.any():
            fresh[:] = 128


def to_jpeg(picture: np.ndarray, longest: int, quality: int = 82) -> tuple[bytes, float]:
    """A picture small enough to send, and how many screen pixels each of its pixels stands for."""
    from PIL import Image
    height, width = picture.shape[:2]
    scale = max(1.0, max(height, width) / float(longest))
    image = Image.fromarray(picture)
    if scale > 1.0:
        image = image.resize((max(1, round(width / scale)), max(1, round(height / scale))), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue(), scale


def blank(picture: np.ndarray, corner: tuple[int, int], boxes: Iterable[Box]) -> np.ndarray:
    """The picture with these desktop boxes painted out: private windows and password fields."""
    picture = picture.copy()
    for left, top, width, height in boxes:
        x, y = max(0, int(left) - corner[0]), max(0, int(top) - corner[1])
        picture[y:max(0, int(top + height) - corner[1]), x:max(0, int(left + width) - corner[0])] = 24
    return picture


class Glance:
    """Tells what part of a picture changed since the last one, from a copy 96 cells wide.

    A blinking caret or a clock is below its notice; a new window, page or message is not."""

    WIDE, THRESHOLD = 96, 9.0

    def __init__(self) -> None:
        self._before: Optional[np.ndarray] = None
        self._lock = threading.Lock()

    def look(self, picture: np.ndarray) -> tuple[float, Optional[Box]]:
        """How much changed since the last look (0 to 1), and the box around it in picture pixels."""
        import cv2
        height, width = picture.shape[:2]
        if not picture.size:
            return 0.0, None        # that window lies outside the screen
        tall = max(1, round(self.WIDE * height / width))
        small = cv2.resize(picture, (self.WIDE, tall), interpolation=cv2.INTER_AREA).astype(np.int16)
        with self._lock:
            before, self._before = self._before, small
        if before is None or before.shape != small.shape:
            return 1.0, (0, 0, width, height)
        moved = np.abs(small - before).max(axis=2) > self.THRESHOLD
        share = float(moved.mean())
        if share < 0.0008:
            return 0.0, None
        rows, columns = np.where(moved.any(axis=1))[0], np.where(moved.any(axis=0))[0]
        sx, sy = width / self.WIDE, height / tall
        return share, (int(columns[0] * sx), int(rows[0] * sy), int((columns[-1] - columns[0] + 1) * sx), int((rows[-1] - rows[0] + 1) * sy))
