"""A box on every piece of lettering in a video, from the moment it is seen and not only once it was read.

Seeing that something is written takes a tenth of what reading it takes. So all lettering gets its box at once, and each box goes
through the same: it is locked on to, read from close by, cleared up when it is hazy, put down, and tied to what is known. ``state``
says how far it is, and the box over the video shows it. Lines that stand together on one sign are one ``Board``.

What a number plate says is shown on its box and kept nowhere else: ``plate`` is set for those, and nobody looks them up.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

import numpy as np

from .closer import joined
from .scripts import along
from .finds import Find, Finds, _cut, _shared

TEXT = "text"
SCAN, CLEAR, READ, LOGGED, LINKED, DIM = "scan", "clear", "read", "logged", "linked", "dim"
ORDER = (DIM, SCAN, CLEAR, READ, LOGGED, LINKED)
MOST = 32                   # boxes at a time: the largest, and those that are read
LEAST = (9, 7)              # in the picture that is followed: smaller lettering cannot be read by anybody
TRIES = 4                   # looked at from close by so often, and then it is cleared up
GROWN = 1.35                # so much larger than when it was given up, it is tried again
ONCE_SHORT = 0.97           # a number of two figures is easily another one: 33 and 38
ALONE = 0.95                # one letter or figure alone, and read so twice
WELL, ONCE = 0.82, 0.93     # read twice as well as this, or once as well as that, it is settled
FAIR = 0.6
STRIPS = 6
TRAIL_S = 4.0
HISTORY_S = 4.0             # pictures are kept this long: lettering is found in one that is a moment old, and its box is carried on through the rest
HIDDEN_S, LOST_S = 0.35, 1.0        # not followed for so long, a box is not shown; and for so long, it is gone
CORNERS = 10
MOST_LINES = 8
GAP_S = 0.6                 # across more than that nothing is followed
WINDOW, LEVELS = (17, 17), 3
UNSEEN, UNSEEN_READ = 6, 12         # looks for lettering that did not see it any more, before its box goes: one that was read is kept for longer
LOOKS_S, UNLIKE, TIMES_UNLIKE = 0.25, 0.25, 3       # so often a box is compared with what stood in it when it was last found; less alike than that three times running, and it has slid off
AGAIN, MOST_AGAIN = 0.8, 10           # a sign the camera swung away from is looked for in the newest picture: how alike, and how many of them
BARE_S = 20.0               # where nothing turned out to be written, no box is put again for so long


@dataclass
class Target(Find):
    number: int = 0
    state: str = SCAN
    tries: int = 0
    strips: list[tuple[float, Any]] = field(default_factory=list, repr=False)       # how good, and the lettering cut out, blue-green-red
    lean: float = 0.0                   # degrees: how its line rises (less than nothing) or falls
    size: Any = None                    # and how long and tall it is along that line, as shares of its box; None for one that stands level
    tall_then: float = 0.0              # how tall it was when it was last given up
    asked_at: float = 0.0
    look: int = 0                       # the look for lettering that saw it last
    points: Any = field(default=None, repr=False)       # corners of its letters in the last picture, by which it is followed
    tall_read: float = 0.0              # how tall it was when it was read
    emblem: str = ""                    # "flag", "round plate": found by its looks, and known from the start
    compared: float = 0.0               # when it was last compared with what it was put on
    unlike: int = 0
    any_read: bool = False              # whether the reader ever made letters of it
    trail: list[tuple[float, tuple]] = field(default_factory=list, repr=False)      # where it has been

    def was(self, at: float) -> tuple[float, float, float, float]:
        """Where it was then: a reading is of a picture that is a second old."""
        return min(self.trail, key=lambda one: abs(one[0] - at))[1] if self.trail else self.box

    @property
    def settled(self) -> bool:
        times = self.said.get(self.text, (0, 0.0))[0]
        if len(re.sub(r"\W", "", self.text)) == 1:
            return times >= 2 and self.score >= ALONE        # a post is an "l" and a wheel an "O", and once in a while the reader is sure of it
        return bool(self.text) and (self.score >= (ONCE_SHORT if re.fullmatch(r"\d{1,2}", self.text) else ONCE) or times >= 2 and self.score >= WELL)


@dataclass
class Board:
    """One sign, one number, one advertisement: a line or several that stand together."""

    key: str                            # stays the same as long as its first line is followed
    box: tuple[float, float, float, float]
    lines: tuple[str, ...]
    state: str
    score: float
    speed: tuple[float, float]
    members: tuple[str, ...]
    since: float
    held: bool = False
    plate: bool = False
    strip: Any = field(default=None, repr=False)        # its best view, blue-green-red
    kind: str = ""                      # "flag", or what else was known by its looks

    @property
    def text(self) -> str:
        said: list[str] = []
        for line in self.lines:                     # "PIAZZA" above the door and on the awning below it is one name
            if line.casefold() not in (one.casefold() for one in said) or len(re.sub(r"[\W\d]", "", line)) < 3:
                said.append(line)
        return " ".join(said)

    @property
    def settled(self) -> bool:
        return self.state in (READ, LOGGED, LINKED)


class Targets(Finds):
    """``spotted`` where lettering is; ``next`` with every picture; ``heard`` what was read. Safe to use from any thread."""

    def __init__(self) -> None:
        super().__init__()
        self.lock = threading.RLock()
        self._count = 0
        self.looks = 0
        self._past: deque[tuple[float, np.ndarray]] = deque()
        self._bare: list[tuple[float, tuple, np.ndarray]] = []      # what looked like lettering and was a wheel or a stripe: since when, where, and its picture
        self.slipped: deque[tuple[tuple, float]] = deque(maxlen=24)         # found, and gone from view before it had a box: where, and in the picture of when
        self.plates: set[str] = set()           # keys of those that are number plates

    # -- from the finder
    def emblem(self, grey: np.ndarray, box: tuple, kind: str, text: str, at: float) -> str:
        """No line of lettering, and told for what it is at once: a flag, a round plate. Gives back the key of its box, or ""."""
        with self.lock:
            keys = self.spotted(grey, [box], at, lettering=False)
            one = self.all.get(keys[0]) if keys else None
            if one is None:
                return ""
            one.emblem, one.text, one.score, one.said, one.any_read = kind, text, 0.97, {text: (2, 0.97)}, True
            if ORDER.index(one.state) < ORDER.index(READ):
                one.state = READ
            return one.key

    def spotted(self, grey: np.ndarray, boxes: Iterable[tuple], at: float, lettering: bool = True) -> list[str]:
        """Lettering stands at ``boxes`` in this picture, taken ``at``. What is new is followed from now on. Gives back the keys of what stands there."""
        keys: list[str] = []
        found = []
        for box in sorted(boxes, key=lambda b: -b[2] * b[3]):
            lean, size = getattr(box, "lean", 0.0), getattr(box, "size", (0.0, 0.0))
            box = tuple(float(v) for v in box)
            patch, _, _ = _cut(grey, box)
            if box[2] < LEAST[0] or box[3] < LEAST[1] or patch.size == 0 or float(patch.std()) < 4.0:
                continue
            found.append(Target("", TEXT, "", box, at, at, patch.copy(), trail=[(at, box)], points=corners(grey, box), lean=lean, size=(size[0] / box[2], size[1] / box[3]) if size[1] else None))
        with self.lock:
            since = [one for one in self._past if one[0] > at]
            if since and since[0][0] - at > GAP_S:      # the look took longer than is remembered: where these are by now, nobody knows
                last, done = since[-1][1], since[-1][0]
                since = []
            else:
                last, done = grey, at
        for when, picture in since[1::2] + ([since[-1]] if len(since) % 2 else []):      # every other one will do
            carry(last, picture, found, when)
            last, done = picture, when
        with self.lock:
            for when, picture in [one for one in self._past if one[0] > done]:          # and what was taken while that was done
                carry(last, picture, found, when)
                last, done = picture, when
        lost = [one for one in found if one.seen < done]
        began = time.monotonic()
        for n, one in enumerate(lost):
            if n < MOST_AGAIN and time.monotonic() - began < 0.15:          # on a busy computer there is no time for all of them
                found_again(one, last, done)
            if one.seen < done and lettering:
                self.slipped.append((one.trail[0][1], at))
        with self.lock:
            for when, picture in [one for one in self._past if one[0] > done]:          # from here on no picture comes in between
                carry(last, picture, found, when)
                last, done = picture, when
            self.looks += lettering
            self._bare = [one for one in self._bare if at - one[0] < BARE_S][-24:]
            for new in found:
                if new.seen < done:
                    continue                    # gone, or out of the picture by now
                same = self._same_one(new.box, done, new)
                if same is not None:
                    same.look = self.looks
                    self._renewed(same, new)
                    keys.append(same.key)
                    continue
                if self._was_bare(new.patch) or len(self.all) >= MOST and not self._make_room(new.box):
                    continue
                self._count += 1
                new.key, new.number, new.look = f"t{self._count}", self._count, self.looks
                self.all[new.key] = new
                keys.append(new.key)
            for one in list(self.all.values()):
                if self.looks - one.look > (UNSEEN_READ if one.settled else UNSEEN) and not one.held and not one.emblem:
                    self.gone.append(self.all.pop(one.key))
            return keys

    def _renewed(self, one: Target, new: Target) -> None:
        """Found again: its box is put right, unless only a part of it was found this time."""
        if new.box[2] * new.box[3] >= 0.75 * one.box[2] * one.box[3] or _shared(one.box, new.box) < 0.7:
            one.box, one.points, one.seen = new.box, new.points, new.seen
            one.patch, one.unlike, one.lean, one.size = new.patch, 0, new.lean, new.size

    def _was_bare(self, patch: np.ndarray) -> bool:
        """Whether this is what was looked at closely before, and nothing stood there."""
        import cv2
        for _, size, seen in self._bare:
            if 0.7 < patch.shape[0] / size[0] < 1.4 and 0.7 < patch.shape[1] / size[1] < 1.4:
                small = cv2.resize(patch, (seen.shape[1], seen.shape[0]), interpolation=cv2.INTER_AREA)
                if float(cv2.matchTemplate(small, seen, cv2.TM_CCOEFF_NORMED)[0, 0]) > 0.6:
                    return True
        return False

    def _same_one(self, box: tuple, at: float, new: Optional[Target] = None) -> Optional[Target]:
        """The one that is followed already, where it was then: the same box, or most of the smaller one within the larger."""
        best, much, its_box = None, 0.0, box
        for one in self.all.values():
            a, box = _level(one, new, one.was(at), its_box) if new is not None else (one.was(at), its_box)
            wide, tall = min(a[0] + a[2], box[0] + box[2]) - max(a[0], box[0]), min(a[1] + a[3], box[1] + box[3]) - max(a[1], box[1])
            common = max(0.0, wide) * max(0.0, tall) / max(1.0, min(a[2] * a[3], box[2] * box[3]))
            if common > 0.5 and 0.4 < box[3] / max(1.0, a[3]) < 2.5 and common > much:
                best, much = one, common
        return best

    def _make_room(self, box: tuple) -> bool:
        small = min((one for one in self.all.values() if not one.held and not one.settled), key=lambda one: one.box[2] * one.box[3], default=None)
        if small is None or small.box[2] * small.box[3] >= box[2] * box[3]:
            return False
        self.gone.append(self.all.pop(small.key))
        return True

    # -- with every picture
    def next(self, grey: np.ndarray, at: float) -> None:
        with self.lock:
            last = self._past[-1] if self._past else None
            self._past.append((at, grey))
            while self._past and at - self._past[0][0] > HISTORY_S:
                self._past.popleft()
            if last is None or last[1].shape != grey.shape:
                return
            if self.all:
                carry(last[1], grey, list(self.all.values()), at)
            height, width = grey.shape[:2]
            for one in list(self.all.values()):
                x, y = one.middle
                if at - one.seen > LOST_S or not (2 < x < width - 2 and 2 < y < height - 2):
                    self.gone.append(self.all.pop(one.key))
                elif one.seen == at and not one.emblem and at - one.compared >= LOOKS_S and self._slid_off(one, grey, at):
                    self.gone.append(self.all.pop(one.key))
                elif one.seen == at:
                    one.trail = [*(kept for kept in one.trail if at - kept[0] < TRAIL_S), (at, one.box)]

    def at_edge(self, box: tuple) -> bool:
        """Whether it reaches the side of the picture, where a word may go on. A video that stands upright has black beside it: that is no part of it."""
        with self.lock:
            grey = self._past[-1][1] if self._past else None
        if grey is None:
            return False
        lit = np.flatnonzero((grey[::4] > 24).mean(axis=0) > 0.05)
        return bool(lit.size) and (box[0] <= lit[0] + 4 or box[0] + box[2] >= lit[-1] - 4)

    def stands(self, box: tuple) -> Optional[tuple[float, float, float]]:
        """Where its middle is, across and down, and how tall it is: all as parts of the whole picture."""
        with self.lock:
            grey = self._past[-1][1] if self._past else None
        if grey is None:
            return None
        height, width = grey.shape[:2]
        return (box[0] + box[2] / 2) / width, (box[1] + box[3] / 2) / height, box[3] / height

    @staticmethod
    def _slid_off(one: Target, grey: np.ndarray, at: float) -> bool:
        """Whether something else stands in the box by now: the tram drove on, and the box stayed with the wires behind it."""
        import cv2
        one.compared = at
        if one.patch is None or min(one.patch.shape[:2]) < 6:
            return False
        here, _, _ = _cut(grey, one.box, room=max(2, int(0.2 * one.box[3])))
        if min(here.shape[:2]) < 6:
            return False
        larger = one.patch.shape[0] / max(1.0, one.box[3])
        here = cv2.resize(here, None, fx=larger, fy=larger, interpolation=cv2.INTER_AREA)
        height, width = one.patch.shape[:2]
        middle = one.patch[height // 8:height - height // 8, width // 8:width - width // 8]
        if here.shape[0] < middle.shape[0] or here.shape[1] < middle.shape[1]:
            return False                            # half out of the picture
        one.unlike = one.unlike + 1 if float(cv2.matchTemplate(here, middle, cv2.TM_CCOEFF_NORMED).max()) < UNLIKE else 0
        return one.unlike >= TIMES_UNLIKE

    # -- from the reader
    def due(self, now: float, most: int = 2) -> list[Target]:
        """Which are to be looked at from close by next: what was never looked at, and of those the largest."""
        with self.lock:
            open_ = [one for one in self.all.values() if not one.settled and one.state != CLEAR and now - one.asked_at > 0.35
                     and (one.tries < TRIES or one.state == DIM and one.box[3] > GROWN * one.tall_then)]
            # What was read from afar is read again once it has come much closer, when nothing new waits.
            nearer = [one for one in self.all.values() if one.settled and one.score < 0.97 and one.tall_read and one.box[3] > GROWN * one.tall_read and now - one.asked_at > 1.0]
            for one in nearer if not open_ else []:
                one.tall_read = one.box[3]
                open_.append(one)
            return sorted(open_, key=lambda one: (one.tries, not one.held, -one.box[3] * min(one.box[2], 6 * one.box[3])))[:most]

    @property
    def open(self) -> int:
        """How many are not read yet, and may still be."""
        with self.lock:
            return sum(not one.settled and one.state != DIM for one in self.all.values())

    @property
    def behind(self) -> bool:
        """Whether a box waits that nobody has looked at from close by."""
        with self.lock:
            return any(not one.settled and one.state == SCAN and not one.tries for one in self.all.values())

    def heard_at(self, box: tuple, text: str, score: float, at: float, plate: bool = False) -> Optional[str]:
        """This was read there, in a picture taken then. Gives back the key of its box."""
        with self.lock:
            one = self._same_one(box, at)
            if one is None:
                return None
            self.tell(one.key, text, score, plate=plate)
            return one.key

    def tell(self, key: str, text: str, score: float, plate: bool = False) -> None:
        with self.lock:
            one = self.all.get(key)
            text = " ".join(text.split())
            if one is None or not re.search(r"\w", text) or score < 0.45:
                return
            one.any_read = True
            one.reads += 1
            one.heard(text, score)
            if not one.settled and not plate and len(one.said) >= TRIES:
                # Every picture smears another letter: what several readings have in common is surer than the best of them.
                whole = joined([(said, times, good) for said, (times, good) in one.said.items()])
                if whole:
                    one.said[whole] = (2, max(one.score, WELL))
                    one.text, one.score = whole, max(one.score, WELL)
            if one.settled and not one.tall_read:
                one.tall_read = one.box[3]
            if plate:
                self.plates.add(key)
            if one.settled and ORDER.index(one.state) < ORDER.index(READ):
                one.state = READ

    def looked(self, key: str, now: float, strip: Any = None, good: float = 0.0) -> bool:
        """It was looked at from close by once more. True when that was the last try, and it has to be cleared up now."""
        with self.lock:
            one = self.all.get(key)
            if one is None:
                return False
            one.tries, one.asked_at = one.tries + 1, now
            if strip is not None and strip.size:
                one.strips = sorted([*one.strips, (good, strip)], key=lambda kept: -kept[0])[:STRIPS]
            if one.tries >= 2 and not one.any_read and not one.held:
                # Twice from close by, and not one letter: a wheel, a stripe, a fence. No box belongs there.
                import cv2
                self.all.pop(key)
                if one.patch is not None:
                    self._bare.append((now, one.patch.shape[:2], cv2.resize(one.patch, (24, 16), interpolation=cv2.INTER_AREA)))
                return False
            if not one.settled and one.tries >= TRIES:
                one.state = CLEAR
                return True
            return False

    def cleared(self, key: str, text: str, chance: float) -> None:
        """What came of clearing it up. Nothing readable: it stays boxed, as what cannot be read from here."""
        with self.lock:
            one = self.all.get(key)
            if one is None:
                return
            if len(re.sub(r"\W", "", text or one.text)) == 1 and max(chance, one.score) < ALONE:
                one.state, one.tall_then = DIM, one.box[3]
            elif text and "?" not in text and chance >= FAIR:
                one.said[text] = (2, max(chance, WELL))
                one.text, one.score, one.state = text, max(chance, WELL), READ
            elif one.text and one.score >= 0.75:
                one.said[one.text], one.state = (2, max(one.score, WELL)), READ
                one.score = max(one.score, WELL)
            else:
                one.state, one.tall_then = DIM, one.box[3]

    def mark(self, keys: Iterable[str], state: str) -> None:
        """Put down, or tied to something: never back to less."""
        with self.lock:
            for key in keys:
                one = self.all.get(key)
                if one is not None and ORDER.index(state) > ORDER.index(one.state):
                    one.state = state

    # -- what is shown
    def boards(self) -> list[Board]:
        """Lines of one sign together: as tall as each other, close above each other, and side by side on one line."""
        with self.lock:
            now = self._past[-1][0] if self._past else 0.0
            left = sorted((one for one in self.all.values() if now - one.seen < HIDDEN_S), key=lambda one: one.number)
            groups: list[list[Target]] = []
            for one in left:
                mine = [group for group in groups if len(group) < MOST_LINES and any(_together(one, other) for other in group)]
                for group in mine[1:]:
                    mine[0].extend(group)
                    groups.remove(group)
                mine[0].append(one) if mine else groups.append([one])
            return [self._board(group) for group in groups]

    def _board(self, group: list[Target]) -> Board:
        first = min(group, key=lambda one: one.number)
        x, y = min(o.box[0] for o in group), min(o.box[1] for o in group)
        right, bottom = max(o.box[0] + o.box[2] for o in group), max(o.box[1] + o.box[3] for o in group)
        rows: list[list[Target]] = []
        lean = _lean(group)
        # Two boxes on one and the same number say it once.
        said = [o for n, o in enumerate(group) if not any(o.text and o.text == other.text and _shared(o.box, other.box) > 0.3 for other in group[:n])]
        level = {o.key: o.middle[1] - lean * o.middle[0] for o in said}
        for one in sorted(said, key=lambda o: level[o.key]):
            row = next((row for row in rows if abs(level[row[0].key] - level[one.key]) < 0.5 * min(_tall(row[0]), _tall(one))), None)
            row.append(one) if row is not None else rows.append([one])
        lines = tuple(filter(None, (" ".join(o.text for o in along(row) if o.text and o.score >= FAIR) for row in rows)))
        # As far as the best of it: a board whose small print stays a smear is read all the same.
        state = max((o.state for o in group), key=ORDER.index)
        if state == DIM and any(o.state in (SCAN, CLEAR) for o in group):
            state = SCAN
        best = max((kept for o in group for kept in o.strips), key=lambda kept: kept[0], default=(0.0, None))[1]
        return Board(first.key, (x, y, right - x, bottom - y), lines, state, max(o.score for o in group), first.speed, tuple(o.key for o in group),
                     min(o.since for o in group), any(o.held for o in group), any(o.key in self.plates for o in group), best, first.emblem)


def corners(grey: np.ndarray, box: tuple) -> np.ndarray:
    """The corners of the letters in this box: what a piece of lettering is followed by."""
    import cv2
    piece, left, top = _cut(grey, box)
    none = np.zeros((0, 2), np.float32)
    if min(piece.shape[:2], default=0) < 5:
        return none
    found = cv2.goodFeaturesToTrack(piece, CORNERS, 0.03, max(2, int(min(piece.shape) / 6)), blockSize=3)
    return none if found is None else found.reshape(-1, 2) + np.float32([left, top])


def carry(last: np.ndarray, grey: np.ndarray, them: Iterable[Target], at: float) -> None:
    """Takes each on to where its letters are in the next picture, and makes its box as much larger or smaller as they have become."""
    import cv2
    them = [one for one in them if one.points is not None and len(one.points) >= 3]
    if not them:
        return
    points = np.concatenate([one.points for one in them]).astype(np.float32).reshape(-1, 1, 2)
    how = {"winSize": WINDOW, "maxLevel": LEVELS, "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 12, 0.05)}
    now, found, _ = cv2.calcOpticalFlowPyrLK(last, grey, points, None, **how)
    back, again, _ = cv2.calcOpticalFlowPyrLK(grey, last, now, None, **how)
    sure = (found.ravel() == 1) & (again.ravel() == 1) & (np.hypot(*(back - points).reshape(-1, 2).T) < 1.5)
    n = 0
    for one in them:
        part = slice(n, n + len(one.points))
        n += len(one.points)
        old, new = points[part].reshape(-1, 2)[sure[part]], now[part].reshape(-1, 2)[sure[part]]
        if len(old) < max(3, 0.35 * len(one.points)):
            continue
        went = np.median(new - old, axis=0)
        same = np.hypot(*(new - old - went).T) < max(2.0, 0.25 * one.box[3])            # letters go together: a hand that passes over them does not
        if same.sum() < 3:
            continue
        old, new = old[same], new[same]
        a, b = old.mean(axis=0), new.mean(axis=0)
        far = float(np.hypot(*(old - a).T).mean())
        larger = min(1.15, max(0.87, float(np.hypot(*(new - b).T).mean()) / far)) if far > 3 and len(old) >= 4 else 1.0
        x, y, w, h = one.box
        gap = max(0.02, at - one.seen)
        left, top = float(b[0] + larger * (x - a[0])), float(b[1] + larger * (y - a[1]))
        speed = (left + larger * w / 2 - x - w / 2) / gap, (top + larger * h / 2 - y - h / 2) / gap
        one.speed = (0.5 * one.speed[0] + 0.5 * speed[0], 0.5 * one.speed[1] + 0.5 * speed[1]) if one.carried else speed
        one.box, one.seen, one.carried, one.points = (left, top, larger * w, larger * h), at, True, new
        if len(new) < CORNERS / 2:
            fresh = corners(grey, one.box)
            one.points = fresh if len(fresh) >= len(new) else new


def found_again(one: Target, grey: np.ndarray, at: float) -> bool:
    """The camera swung round faster than its letters could be followed: the same lettering, looked for all over the newest picture."""
    import cv2
    patch = one.patch
    if patch is None or min(patch.shape[:2]) < LEAST[1] or patch.shape[0] >= grey.shape[0] or patch.shape[1] >= grey.shape[1] or float(patch.std()) < 10:
        return False
    alike = cv2.matchTemplate(grey, patch, cv2.TM_CCOEFF_NORMED)
    _, best, _, (x, y) = cv2.minMaxLoc(alike)
    if best < AGAIN:
        return False
    high, wide = patch.shape[:2]
    alike[max(0, y - high // 2):y + high // 2 + 1, max(0, x - wide // 2):x + wide // 2 + 1] = -1
    if float(alike.max()) > best - 0.05:
        return False                                # as good in another place: one window of a row is like the next
    box = one.trail[0][1]
    one.box = (x + (wide - box[2]) / 2, y + (high - box[3]) / 2, box[2], box[3])
    one.points, one.seen, one.speed, one.carried = corners(grey, one.box), at, (0.0, 0.0), False
    return True


def _lean(group: list[Target]) -> float:
    """How much the lines of a sign rise or fall, seen from the side: by the pieces that stand next to each other on one line."""
    steps = []
    for n, a in enumerate(group):
        for b in group[n + 1:]:
            one, two = sorted((a, b), key=lambda o: o.box[0])
            low = min(one.box[3], two.box[3])
            gap = two.box[0] - one.box[0] - one.box[2]
            if -0.3 * low < gap < 0.8 * low and abs(two.middle[1] - one.middle[1]) < 0.9 * low:
                steps.append((two.middle[1] - one.middle[1]) / max(1.0, two.middle[0] - one.middle[0]))
    told = [(one.lean, one.box[2]) for one in group if one.size is not None]
    if sum(wide for _, wide in told) > 0.5 * sum(one.box[2] for one in group):           # each line shows by itself how it leans
        return float(np.tan(np.radians(np.median([lean for lean, _ in told]))))
    lean = float(np.median(steps)) if steps else 0.0
    return lean if abs(lean) < 0.45 else 0.0


def _stands(box: tuple) -> bool:
    """Lettering from the top down, as on a banner."""
    return box[3] > 1.6 * box[2]


def _level(a: Target, b: Target, box_a: Optional[tuple] = None, box_b: Optional[tuple] = None) -> tuple[tuple, tuple]:
    """Their two boxes, and where both lean the same way, as they stand along that line: upright boxes around slanted lines lie over each other."""
    box_a, box_b = box_a or a.box, box_b or b.box
    if a.size is None or b.size is None or abs(a.lean - b.lean) > 8:
        return box_a, box_b
    turn = np.radians((a.lean + b.lean) / 2)
    out = []
    for one, (left, top, wide, high) in ((a, box_a), (b, box_b)):
        x, y = left + wide / 2, top + high / 2
        w, h = one.size[0] * wide, one.size[1] * high
        out.append((x * np.cos(turn) + y * np.sin(turn) - w / 2, y * np.cos(turn) - x * np.sin(turn) - h / 2, w, h))
    return out[0], out[1]


def _tall(one: Target) -> float:
    return one.box[3] * (one.size[1] if one.size is not None else 1.0)


def _together(a: Target, b: Target) -> bool:
    """Whether two lines are of one sign. Rather two boxes for one sign than one box around three shops."""
    if a.emblem or b.emblem:
        return False
    (ax, ay, aw, ah), (bx, by, bw, bh) = _level(a, b)
    gap_x, gap_y = max(ax, bx) - min(ax + aw, bx + bw), max(ay, by) - min(ay + ah, by + bh)
    if _stands(a.box) != _stands(b.box):
        return -gap_x * -gap_y > 0.7 * min(aw * ah, bw * bh) if gap_x < 0 and gap_y < 0 else False        # only what lies within the other
    if _stands(a.box):
        low, high = sorted((aw, bw))
        return high < 1.5 * low and gap_x < 0.5 * low and -gap_y > 0.7 * min(ah, bh) and max(ah, bh) < 1.5 * min(ah, bh)
    low, high = sorted((ah, bh))
    if high > 1.9 * low:
        return False                            # a race number, and the small print below it
    if -gap_y > 0.5 * low:                      # side by side on one line
        return gap_x < 0.6 * low and high < 1.5 * low
    return -gap_x > 0.5 * min(aw, bw) and gap_y < 0.55 * low


__all__ = ["Board", "Target", "Targets", "SCAN", "CLEAR", "READ", "LOGGED", "LINKED", "DIM", "TEXT"]
