"""The lock-on boxes: every piece of lettering in a playing video is boxed when it is seen, and its box shows how far she is with it.

One thread only looks where lettering stands, one reads what is boxed from close by, and one clears up what stays hazy. The boxes are
carried along with every picture by the follower. Drawing is done here too, and is small: only what changed is painted again.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen

from .. import quiet
from ..mind.clearing import cut
from ..mind.nets import Spot, level
from ..mind.targets import ONCE, CLEAR, DIM, LINKED, LOGGED, READ, SCAN, Board, Targets
from ..spatial.widgets import paint

NEARER_EVERY = {"lite": 1.2, "balanced": 0.5, "full": 0.3}       # and to look from close by at what most deserves it
EMBLEMS_EVERY = {"lite": 7.0, "balanced": 3.0, "full": 1.5}     # and for flags and round plates
#: So much of the time she may look for lettering, on any computer: it stands behind the video and takes turns with the rest of her slow
#: work, so that more of it is less of the others, and not more in all.
OFTEN = 0.85
SPOTS_EVERY = {"lite": 0.9, "balanced": 0.5, "full": 0.25}      # the least time between two looks for lettering
AGAIN_S = 2.0
ROOM = 2.4                  # around a piece of lettering, by how tall a line of it is
GATHERS_S = 1.6             # so long the other lines of a sign may still be read before it is handed on with those that are
MOST_WORDS = 26
EACH_ROUND = 8              # so many boxes are read one after the other, the largest first
SAYS = {SCAN: "SCAN", CLEAR: "CLEARING", LOGGED: "LOGGED", LINKED: "LINKED"}
GREEN = "#3dff9e"
SWEEP_S = 1.1
SNAPSHOT_TALL = 14          # pixels: smaller lettering is not read from one snapshot
NOWHERE = (-1e6, -1e6, 1.0, 1.0)            # the box of what is no longer in the picture
STEPS = 9                   # a scanline that moves in so many steps costs so many small repaints a second, and looks smooth enough
log, timing = logging.getLogger("aurelia.hud"), logging.getLogger("aurelia.follow")


class Targeting(QObject):
    """``spots(picture, taken, carriers)`` says where lettering is, ``read(strip, close)`` what a piece says and how well it was read,
    ``clear(strips, speed)`` makes a hazy one clear. All pictures are blue-green-red, all boxes of the video's own picture."""

    settled = Signal(object, object)        # a Board that was read, and the piece of the picture with all of it
    given_up = Signal(object, object)       # one that cannot be read from here

    def __init__(self, parent: QObject, *, spots: Callable[[Any, float, list], list], read: Callable[[Any, bool], tuple[str, float]],
                 clear: Optional[Callable[[list, tuple], Any]] = None, plate: Callable[[Board, Any], bool] = lambda board, carrier: False, profile: str = "balanced",
                 emblems: Optional[Callable[[Any, float, list], list[tuple]]] = None, nearer: Optional[Callable[[Any, float, list, list], list[tuple]]] = None,
                 street: Callable[[str], str] = str) -> None:
        super().__init__(parent)
        self._spots, self._read, self._clear, self._plate, self.every = spots, read, clear, plate, SPOTS_EVERY.get(profile, 0.5)
        self._street = street                   # of what was read, what is not one of her own labels
        self._emblems, self.emblems_every = emblems, EMBLEMS_EVERY.get(profile, 3.0)
        self._nearer, self.nearer_every = nearer, NEARER_EVERY.get(profile, 0.5)
        self.targets = Targets()
        self._slipped: deque[tuple[Any, bool]] = deque(maxlen=12)        # lettering that was gone before it had a box: the strip, and whether it may be a number plate
        self.words: dict[str, str] = {}         # by a board's key: what stands on its box instead of what it says, its English for instance
        self._told: dict[str, tuple[str, float, int]] = {}         # by box: what was told of it, when, and how often
        self._hazy: deque[str] = deque()
        self.looks = self.reads = self._count = 0

    def begin(self) -> None:
        self.targets, self.words, self._told = Targets(), {}, {}
        self._hazy.clear()
        self._slipped.clear()
        self.looks = self.reads = 0

    def threads(self, follower: Any, run: int) -> list[threading.Thread]:
        work = [(self._spot_on, "aurelia-spots"), (self._focus_on, "aurelia-focus")] + ([(self._clear_on, "aurelia-clear")] if self._clear is not None else [])
        work += [(self._emblems_on, "aurelia-emblems")] if self._emblems is not None else []
        work += [(self._nearer_on, "aurelia-nearer")] if self._nearer is not None else []
        return [threading.Thread(target=self._safely, args=(one, follower, run), name=name, daemon=True) for one, name in work]

    def _safely(self, work: Callable[[Any, int], None], follower: Any, run: int) -> None:
        try:
            work(follower, run)
        except Exception:
            log.exception("A part of the targeting stopped")

    @staticmethod
    def _rest(follower: Any, run: int, seconds: float) -> None:
        with follower._fresh:
            follower._fresh.wait_for(lambda: run != follower._run, timeout=seconds)

    @staticmethod
    def _newest(follower: Any, run: int, after: float) -> Optional[tuple[float, Any, Any]]:
        with follower._fresh:
            follower._fresh.wait_for(lambda: run != follower._run or follower._newest is not None and follower._newest[0] > after, timeout=1.0)
            newest = follower._newest
        return newest if run == follower._run and newest is not None and newest[0] > after else None

    def _spot_on(self, follower: Any, run: int) -> None:
        """Where lettering is, and nothing about what it says."""
        import cv2
        done, waited, boxes = 0.0, 0.0, []
        while run == follower._run:
            newest = self._newest(follower, run, done)
            if newest is None:
                continue
            done, picture, full = newest
            began = time.monotonic()
            if not follower._chasing:
                carriers = self._carriers(follower)
                with quiet.turns.ahead():
                    waited = time.monotonic() - began
                    boxes = [box for box in self._spots(full[..., ::-1].copy(), done, carriers) if not on_a_head(box, carriers)]
                self.looks += 1
                if run == follower._run:
                    self.targets.spotted(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), [box.scaled(follower._scale) if isinstance(box, Spot) else tuple(v * follower._scale for v in box) for box in boxes], done)
                    self._keep_slipped(follower, full, carriers)
            took = time.monotonic() - began
            if self.looks % 8 == 1 and not follower._chasing:
                timing.debug("look %d for lettering: %.1f s, %.1f of them waited, %d places", self.looks, took, waited, len(boxes))
            took -= waited                              # waiting for its turn cost the others nothing
            # A halted picture has been looked at all over after a few times.
            self._rest(follower, run, max(0.08, self.every - took, took * (1 / max(follower.share, OFTEN) - 1), 1.5 if follower.still and self.looks % 4 == 0 else 0.0))

    def _keep_slipped(self, follower: Any, full: Any, carriers: list) -> None:
        """A snapshot of each sign that was gone from view before it could be boxed: it is read all the same."""
        while self.targets.slipped:
            box, _ = self.targets.slipped.popleft()
            x, y, w, h = (v / follower._scale for v in box)
            strip = cut(full[..., ::-1], (x, y, w, h), 0.14)
            if h >= SNAPSHOT_TALL and strip.size:
                private = any(name.split()[-1:] not in (["tram"], ["train"], ["airplane"], ["boat"]) and left <= x + w / 2 <= left + wide and top <= y + h / 2 <= top + high
                              for _, name, (left, top, wide, high) in carriers)
                self._slipped.append((strip.copy(), private))

    def _read_slipped(self, run: int, follower: Any) -> None:
        """Without a box and by itself: what it stood on is no longer known."""
        for _ in range(min(3, len(self._slipped))):
            strip, private = self._slipped.popleft()
            text, score = self._read(strip, False)
            text = self._street(text)
            if run != follower._run or score < ONCE or len(re.sub(r"\W", "", text)) < 3 or private and (any(c.isdigit() for c in text) or not re.search(r"[^\W\d]{4}", text)):
                continue                            # what stands on a car may be its plate, and that goes no further
            self._count += 1
            self.settled.emit(Board(f"gone{self._count}", NOWHERE, (text,), READ, score, (0.0, 0.0), (f"gone{self._count}",), time.monotonic(), strip=strip), strip)

    def _emblems_on(self, follower: Any, run: int) -> None:
        """Flags and round plates: known by their looks, and not by a line of letters. Slow, and far less often."""
        import cv2
        done, still = 0.0, 0
        while run == follower._run:
            newest = self._newest(follower, run, done)
            if newest is None or follower._chasing:
                self._rest(follower, run, 0.5)
                continue
            done, picture, full = newest
            began, still = time.monotonic(), still + 1 if follower.still else 0
            if still <= 2:                          # a halted picture shows nothing new
                for box, kind, text, said in self._emblems(full[..., ::-1].copy(), done, self._carriers(follower)):
                    if run != follower._run:
                        return
                    key = self.targets.emblem(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), tuple(v * follower._scale for v in box), kind, text, done)
                    if key:
                        self.words.setdefault(key, said)
            took = time.monotonic() - began
            self._rest(follower, run, max(0.3, self.emblems_every - took, took * (1 / follower.share - 1)))

    def _nearer_on(self, follower: Any, run: int) -> None:
        """One or two looks from close by, at cars, people, and boxes nobody could read: a number on a door is lost in a whole street."""
        import cv2
        done, still = 0.0, 0
        while run == follower._run:
            newest = self._newest(follower, run, done)
            if newest is None or follower._chasing:
                self._rest(follower, run, 0.3)
                continue
            done, picture, full = newest
            began, still = time.monotonic(), still + 1 if follower.still else 0
            if still < 12:
                with self.targets.lock:
                    found = [(tuple(v / follower._scale for v in one.box), one.settled) for one in self.targets.all.values()]
                grey = None
                for box, text, score in self._nearer(full[..., ::-1].copy(), done, self._carriers(follower), found):
                    if run != follower._run:
                        return
                    grey = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY) if grey is None else grey
                    for key in self.targets.spotted(grey, [tuple(v * follower._scale for v in box)], done, lettering=False):
                        self.targets.tell(key, self._street(text), score)
            took = time.monotonic() - began
            self._rest(follower, run, max(0.1, self.nearer_every - took, took * (1 / follower.share - 1)))

    @staticmethod
    def _carriers(follower: Any) -> list[tuple]:
        return [(one.number, one.name.lower(), tuple(v / follower._scale for v in one.box)) for one in list(follower.tracker.shown) if not one.lost]

    def _focus_on(self, follower: Any, run: int) -> None:
        """Reads what is boxed, each from close by, the largest first."""
        with quiet.turns.first():
            self._focus(follower, run)

    def _focus(self, follower: Any, run: int) -> None:
        while run == follower._run:
            newest = self._newest(follower, run, 0.0)
            due = self.targets.due(time.monotonic(), EACH_ROUND) if newest is not None and not follower._chasing else []
            began, wide = time.monotonic(), 1
            for one in due:
                at, _, full = newest
                x, y, w, h = (v / follower._scale for v in one.was(at))
                leans = one.size is not None
                strip = level(full[..., ::-1], (x + w / 2, y + h / 2), (one.size[0] * w, one.size[1] * h), one.lean) if leans else cut(full[..., ::-1], (x, y, w, h), 0.14)
                if strip.size == 0 or min(strip.shape[:2]) < 5:
                    self.targets.looked(one.key, time.monotonic())
                    continue
                # The line as it is takes a hundredth of a second, a look at all that is around it thirty times that: one of those
                # a round, for what the quick one could not read.
                text, score = self._read(strip.copy(), False)
                text = self._street(text)
                if score < 0.82 and one.tries and wide:
                    wide, room = wide - 1, min(w, h)
                    other, good = self._read(cut(full[..., ::-1], (x - 0.5 * room, y - 0.35 * room, w + room, h + 0.7 * room), 0.0).copy(), True)
                    text, score = (self._street(other), good) if good > score else (text, score)
                elif score < 0.82 and one.tries:
                    self.targets.tell(one.key, text, score)
                    continue                        # its turn for the thorough look comes
                self.reads += 1
                self.targets.tell(one.key, text, score)
                if self.targets.looked(one.key, time.monotonic(), strip.copy(), score + strip.shape[0] / 400):
                    if self._clear is not None:
                        self._hazy.append(one.key)
                    else:
                        self.targets.cleared(one.key, "", 0.0)
            if not follower._chasing:
                self._read_slipped(run, follower)
            self._tell(follower, newest)
            took = time.monotonic() - began
            self._rest(follower, run, max(0.1 if due else 0.25, took * (1 / follower.share - 1)))

    def _clear_on(self, follower: Any, run: int) -> None:
        """What could not be read three times is made clear: its pictures together say more than each."""
        while run == follower._run:
            key = self._hazy.popleft() if self._hazy else None
            one = self.targets.all.get(key) if key is not None else None
            if one is None:
                self._rest(follower, run, 0.05 if key is not None else 0.3)
                continue
            began, text, chance = time.monotonic(), "", 0.0
            try:
                done = self._clear([strip for _, strip in one.strips], tuple(v / follower._scale for v in one.speed))
                text, chance = self._street(done.text), done.chance
                if text and done.picture is not None:
                    one.strips.insert(0, (9.0, done.picture))           # the clear one is what the person is shown
            except Exception:
                log.warning("A piece of lettering could not be cleared up", exc_info=True)
            self.targets.cleared(one.key, text, chance)
            self._rest(follower, run, max(0.1, (time.monotonic() - began) * (1 / follower.share - 1)))

    def _tell(self, follower: Any, newest: Any) -> None:
        """Each sign once, as soon as all of it was read, or what there is of it after a moment."""
        if newest is None:
            return
        now, (_, _, full) = time.monotonic(), newest
        for board in self.targets.boards():
            told = next((self._told[key] for key in (board.key, *board.members) if key in self._told), None)
            if told is not None and (told[0] == board.text or not board.settled or now - told[1] < AGAIN_S or told[2] >= 3):
                continue                            # told once, and again only when more of it was read since
            members = [one for key in board.members if (one := self.targets.all.get(key)) is not None]
            waits = any(not one.settled and one.state in (SCAN, CLEAR) for one in members)
            if board.state == DIM:
                signal = self.given_up
            elif board.settled and board.lines and not (waits and now - board.since < GATHERS_S):
                signal = self.settled
            else:
                continue
            carrier = self.carrier(follower, board)
            if signal is self.settled and self._plate(board, carrier):
                self.targets.plates.update(board.members)
            self._told.update(dict.fromkeys(board.members, (board.text if signal is self.settled else "", now, told[2] + 1 if told is not None else 1)))
            # With what is around it: an arrow beside a name, the red ring around a number.
            x, y, w, h = (v / follower._scale for v in board.box)
            tall = ROOM * h / max(1, len(board.lines))
            piece = cut(full[..., ::-1], (x - tall, y - tall, w + 2 * tall, h + 2 * tall), 0.0).copy()
            signal.emit(next((one for one in self.targets.boards() if one.key == board.key), board), piece)

    @staticmethod
    def carrier(follower: Any, board: Board) -> Any:
        """What followed thing it stands on: the smallest whose box holds its middle."""
        x, y = board.box[0] + board.box[2] / 2, board.box[1] + board.box[3] / 2
        return min((one for one in list(follower.tracker.shown) if not one.lost and one.box[0] <= x <= one.box[0] + one.box[2] and one.box[1] <= y <= one.box[1] + one.box[3]
                    and one.box[2] * one.box[3] > 1.5 * board.box[2] * board.box[3]), key=lambda one: one.box[2] * one.box[3], default=None)

    def heard(self, box: tuple, text: str, score: float, at: float) -> None:
        """Read by the one that reads whole pictures, in the scale the boxes are followed in."""
        self.targets.heard_at(box, text, score, at)

    def shown(self) -> list[tuple]:
        """What to draw: key, state, words, box, speed, whether it is a number plate."""
        out = []
        for board in self.targets.boards():
            said = self.words.get(board.key) or next((self.words[key] for key in board.members if key in self.words), "") or " ".join(board.lines)
            out.append((board.key, board.state, said if board.settled else "", board.box, board.speed, board.plate))
        return out

    def known(self, box: tuple) -> bool:
        """Whether what stands there is read already, and need not be read again."""
        with self.targets.lock:
            return any(one.settled and one.score >= 0.92 and one.box[0] <= box[0] + box[2] / 2 <= one.box[0] + one.box[2] and one.box[1] <= box[1] + box[3] / 2 <= one.box[1] + one.box[3]
                       and box[3] < 1.3 * one.box[3] for one in self.targets.all.values())


_LABELS = re.compile(r"\b(?:E ?)?(?:SCAN|CLEARING|LOGGED|LINKED|PLATE)\b")


def without_labels(text: str) -> str:
    """What is left of a line where her own labels could not be kept out of the picture: "SCAN 39" is a 39 beside a label of hers."""
    return " ".join(_LABELS.sub(" ", text).split())


def on_a_head(box: tuple, carriers: list[tuple]) -> bool:
    """Eyes, hair and a mask look like lettering from afar. Nobody is to have a box on the face, and least of all for that."""
    x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
    for _, name, (left, top, wide, high) in carriers:
        if name.split()[-1:] == ["person"] and box[2] < wide:
            head = top, top + (0.22 if high > 2 * wide else 0.42) * high            # of one cut off at the waist it is a larger part
            if head[0] - 0.02 * high <= y <= head[1] and left + 0.18 * wide <= x <= left + 0.82 * wide:
                return True
    return False


# -- drawn on the window's thread
def label(state: str, words: str, plate: bool) -> str:
    """What stands under a box."""
    words = words if len(words) <= MOST_WORDS else words[:MOST_WORDS - 1].rstrip() + "…"
    if plate:
        return words or "PLATE"
    if state in (READ, LOGGED, LINKED):
        return f"{words}  {SAYS[state]}" if state in SAYS else words
    return SAYS.get(state, "")


def step(state: str, now: float, motion: bool) -> int:
    """Where the scanline is, or -1 where there is none."""
    return int(now / SWEEP_S * STEPS) % STEPS if motion and state in (SCAN, CLEAR) else -1


def tone_of(tokens: dict[str, Any], state: str, plate: bool) -> tuple[str, float]:
    if plate or state == CLEAR:
        return tokens["severity"]["warning"], 1.0
    return {DIM: (tokens["severity"]["neutral"], 0.55), SCAN: (tokens["accent"], 0.9), READ: (tokens["accent"], 1.0), LOGGED: (GREEN, 0.95), LINKED: (GREEN, 1.0)}[state]


def places(tokens: dict[str, Any], size: tuple[int, int], boards: list[tuple], taken: list[QRectF]) -> list[tuple]:
    """Each with the room for its words: under its box, over it, or none where others' words stand. The box itself is always drawn."""
    small, out, taken = paint.metrics(tokens, -3, bold=True), [], list(taken)
    order = {LINKED: 0, LOGGED: 1, READ: 2, CLEAR: 3, SCAN: 4, DIM: 5}
    for key, state, words, rect, plate in sorted(boards, key=lambda one: (order[one[1]], -one[3].width() * one[3].height())):
        said, tag = label(state, words, plate), None
        if said and not (state in (SCAN, CLEAR) and rect.width() < 34):
            wide, high = small.horizontalAdvance(said) + 8, small.height() + 1
            left = max(0.0, min(rect.left() - 3, size[0] - wide))
            for top in (rect.bottom() + 5, rect.top() - high - 5):
                spot = QRectF(left, top, wide, high)
                if 0 <= top <= size[1] - high and not any(spot.intersects(other) for other in taken):
                    tag = spot
                    taken.append(spot)
                    break
        out.append((key, state, said if tag is not None else "", rect, tag, plate))
    return out


def draw(painter: QPainter, tokens: dict[str, Any], placed: list[tuple], now: float, motion: bool) -> None:
    painter.setFont(paint.font(tokens, -3, bold=True))
    for _, state, said, rect, tag, plate in placed:
        colour, strength = tone_of(tokens, state, plate)
        tone, room = paint.color(colour, strength), rect.adjusted(-4, -4, 4, 4)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(paint.color(tokens["backing"], 0.55), 2.6))
        painter.drawRect(room)
        painter.setPen(QPen(paint.color(colour, 0.5 * strength), 1.0))
        painter.drawRect(room)
        arm = max(5.0, min(14.0, room.height() / 2.6))
        paint.brackets(painter, room, QPen(paint.color(tokens["backing"], 0.8), 4.0), arm)
        paint.brackets(painter, room, QPen(tone, 1.4 if state == DIM else 2.2), arm)
        at = step(state, now, motion)
        if at >= 0:
            y = room.top() + room.height() * (at + 0.5) / STEPS
            painter.setPen(QPen(paint.color(colour, 0.85), 1.4))
            painter.drawLine(QPointF(room.left() + 2, y), QPointF(room.right() - 2, y))
        if tag is not None:
            painter.fillRect(tag, paint.color(tokens["backing"], 0.86))
            painter.setPen(tone)
            painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), said)
