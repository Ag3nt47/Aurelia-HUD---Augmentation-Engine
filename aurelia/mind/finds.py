"""What stands still in a street while the camera walks by: a sign, a shop's name, the number plate on a car.

Reading a picture takes a second or more, so lettering is read now and then, and between two readings each piece is carried
along from picture to picture by how it looks. When it cannot be found any more, or has gone out of the picture, it is gone,
and whoever showed something about it takes that down.

What a number plate says is not kept here, and nothing looks up whose car it is."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

import numpy as np

SIGN, PLATE = "sign", "plate"
GONE_S = 1.4            # not found for so long: it is gone
CAMERA_S = 0.4                # the camera's movement is measured this often, over this long
STILL = 1.5                   # points: what moved less in that time stood still
LAID_OVER_S = 4.0             # still for this long while the street went by: it is on the video, not in the street
KEPT, FRESH = 0.5, 0.8  # how alike it must look to be the same; and to be taken as its new look
REACH = 30              # pixels it may move from one picture to the next
MOST = 14


@dataclass
class Find:
    key: str
    kind: str
    text: str
    box: tuple[float, float, float, float]
    since: float
    seen: float
    patch: Optional[np.ndarray] = field(default=None, repr=False)
    alike: float = 1.0
    reads: int = 1                                  # how often the reader saw it
    score: float = 0.0                              # how well its text was read, the best time
    note: str = ""                                  # what is written beside it: "restaurant", "analysing"
    beside: str = ""                                # what was written beside it until a moment ago
    held: bool = False                              # she is on this one now
    speed: tuple[float, float] = (0.0, 0.0)         # pixels a second, as the camera goes by it
    carried: bool = False                           # found again at least once since it was read
    said: dict = field(default_factory=dict, repr=False)      # each reading of it: how often, and how well at best
    base: Optional[tuple[float, float]] = None      # where it was when the camera was last looked at
    stuck: float = 0.0                              # for how long it has stood still while the camera moved

    @property
    def middle(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2

    def heard(self, text: str, score: float) -> None:
        """One more reading. It is called what it was read as most often, and of those as what was read best."""
        times, best = self.said.get(text, (0, 0.0))
        self.said[text] = (times + 1, max(best, score))
        # The reader often drops the gap between two words, and never puts one between two whole words where there is none.
        for apart in [one for one in self.said if re.fullmatch(r"[^\W\d_]{3,}( [^\W\d_]{3,})+", one)]:
            if (together := self.said.pop(apart.replace(" ", ""), None)) is not None:
                some, well = self.said[apart]
                self.said[apart] = (some + together[0], max(well, together[1]))
        self.text, (_, self.score) = max(self.said.items(), key=lambda item: item[1])

    @property
    def settled(self) -> bool:
        """Read the same way twice, or once and well: sure enough to ask about."""
        return self.score >= 0.95 or self.said.get(self.text, (0, 0.0))[0] >= 2


def key_of(text: str) -> str:
    return re.sub(r"\W", "", text.lower())


def _cut(grey: np.ndarray, box: tuple[float, float, float, float], room: int = 0) -> tuple[np.ndarray, int, int]:
    height, width = grey.shape[:2]
    x, y, w, h = box
    left, top = max(0, int(x) - room), max(0, int(y) - room)
    right, bottom = min(width, int(x + w) + room), min(height, int(y + h) + room)
    return grey[top:bottom, left:right], left, top


class Finds:
    """``add`` what the reader found, in the picture it read. ``next`` with every picture after that."""

    def __init__(self) -> None:
        self.all: dict[str, Find] = {}
        self.gone: list[Find] = []                  # left since anyone last asked
        self.laid_over: list[Find] = []             # a channel's mark, a clock, a caption: on the video, and not in the street
        self._small: Optional[np.ndarray] = None    # the picture the camera's movement is measured from
        self._at = 0.0

    def clear(self) -> None:
        self.gone += list(self.all.values())
        self.all = {}
        self.laid_over, self._small = [], None

    def add(self, grey: np.ndarray, kind: str, text: str, box: tuple[float, float, float, float], at: float, key: str = "", score: float = 0.0) -> Optional[Find]:
        key = key or key_of(text)
        x, y, w, h = box
        if not key or w < 6 or h < 5:
            return None
        patch, _, _ = _cut(grey, box)
        if patch.size == 0 or float(patch.std()) < 4.0:
            return None                             # nothing to know it by
        if any(_shared(one.box, box) > 0.3 or key == one.key for one in self.laid_over):
            return None                             # the channel's mark again: it is no sign
        same = self.all.get(key) or next((one for one in self.all.values() if one.kind == kind and (_shared(one.box, box) > 0.3 or _near(one.box, box) and reads_alike(one.text, text))), None)
        if same is not None:
            # Read again. Where it is now is known better from carrying it than from a picture that is a second old.
            same.reads += 1
            same.heard(text, score)
            if not same.carried or same.seen < at - 0.2:
                same.box, same.patch, same.seen, same.carried = box, patch.copy(), at, False       # lost on the way: taken up again from where it was read
            return same
        if len(self.all) >= MOST:
            oldest = min((one for one in self.all.values() if not one.held), key=lambda one: one.seen, default=None)
            if oldest is None:
                return None
            self.gone.append(self.all.pop(oldest.key))
        made = Find(key, kind, text, box, at, at, patch.copy(), score=score)
        made.heard(text, score)
        self.all[key] = made
        return made

    def next(self, grey: np.ndarray, at: float) -> None:
        """Carries each one on to where it is in this picture."""
        import cv2
        height, width = grey.shape[:2]
        for one in list(self.all.values()):
            if one.patch is None or at <= one.seen:
                continue
            gap = at - one.seen
            # Reading took a moment, and the camera went on meanwhile: the first time it is looked for further afield, after that where it was heading.
            reach = REACH if one.carried else int(min(260, REACH + 200 * gap))
            expected = (one.box[0] + one.speed[0] * gap, one.box[1] + one.speed[1] * gap, one.box[2], one.box[3]) if one.carried else one.box
            around, left, top = _cut(grey, expected, reach)
            patch = one.patch
            shrink = max(1.0, max(patch.shape) / 96.0)
            if not around.size or not patch.size:       # it went out of the picture altogether
                around, patch = np.zeros((0, 0), np.uint8), np.zeros((1, 1), np.uint8)
            elif shrink > 1:
                size = lambda picture: cv2.resize(picture, (max(4, round(picture.shape[1] / shrink)), max(4, round(picture.shape[0] / shrink))), interpolation=cv2.INTER_AREA)
                around, patch = size(around), size(patch)
            alike = 0.0
            if around.shape[0] >= patch.shape[0] and around.shape[1] >= patch.shape[1]:
                fit = cv2.matchTemplate(around, patch, cv2.TM_CCOEFF_NORMED)
                _, alike, _, (fx, fy) = cv2.minMaxLoc(fit)
                if alike >= KEPT:
                    x, y = left + fx * shrink, top + fy * shrink
                    if gap > 0.02:
                        now = ((x - one.box[0]) / gap, (y - one.box[1]) / gap)
                        one.speed = now if not one.carried else (0.6 * one.speed[0] + 0.4 * now[0], 0.6 * one.speed[1] + 0.4 * now[1])
                    one.carried = True
                    one.box = (x, y, one.box[2], one.box[3])
                    one.alike, one.seen = float(alike), at
                    if alike >= FRESH:              # as it looks now: it grows as the camera comes closer
                        fresh, _, _ = _cut(grey, one.box)
                        if fresh.shape == one.patch.shape:
                            one.patch = cv2.addWeighted(one.patch, 0.7, fresh, 0.3, 0)
            x, y, w, h = one.box
            out = x + w / 2 < 2 or y + h / 2 < 2 or x + w / 2 > width - 2 or y + h / 2 > height - 2
            if out or at - one.seen > GONE_S:
                self.gone.append(self.all.pop(one.key))
        if at - self._at >= CAMERA_S:
            self._laid_over(grey, at)

    def _laid_over(self, grey: np.ndarray, at: float) -> None:
        """What stands still on the screen while the street goes by is laid over the video: a channel's mark in a corner, a clock,
        a caption. A sign in the street moves when the camera does."""
        moves, long = self._camera_moves(grey), at - self._at
        self._at = at
        for one in list(self.all.values()):
            if one.base is not None and one.seen == at and long < 2.0:
                shift = float(np.hypot(one.box[0] - one.base[0], one.box[1] - one.base[1]))
                if moves and shift < STILL:
                    one.stuck += long
                elif shift >= 2 * STILL:
                    one.stuck = 0.0
                elif not moves:
                    one.stuck = max(0.0, one.stuck - long)      # a tram that fills the picture is no moving camera for long
                if one.stuck >= LAID_OVER_S:
                    self.laid_over = [*self.laid_over, self.all.pop(one.key)][-12:]
                    self.gone.append(one)
                    continue
            one.base = (one.box[0], one.box[1]) if one.seen == at else None

    def _camera_moves(self, grey: np.ndarray) -> bool:
        """Whether most of what can be followed in the picture went somewhere since it was last asked: the camera moved, or all of the street did."""
        import cv2
        height, width = grey.shape[:2]
        small = cv2.resize(grey, (320, max(8, round(320 * height / max(1, width)))), interpolation=cv2.INTER_AREA)
        last, self._small = self._small, small
        if last is None or last.shape != small.shape:
            return False
        # What she holds is left out: a mark's own crisp letters would be the best points in the picture, and they are the question.
        apart, scale = np.full(last.shape, 255, np.uint8), 320 / max(1, width)
        for one in [*self.all.values(), *self.laid_over]:
            x, y, w, h = (v * scale for v in one.box)
            apart[max(0, int(y) - 3):int(y + h) + 4, max(0, int(x) - 3):int(x + w) + 4] = 0
        # Each part of the picture is asked by itself: one car that crosses a bare road has all the best points, and is no camera.
        tall, went, asked = last.shape[0], 0, 0
        for row in range(3):
            for column in range(4):
                top, left = row * tall // 3, column * 80
                piece = (slice(top, top + tall // 3), slice(left, left + 80))
                points = cv2.goodFeaturesToTrack(last[piece], 8, 0.05, 7, mask=apart[piece])
                if points is None or len(points) < 3:
                    continue
                points = (points + np.float32([left, top])).astype(np.float32)
                now, found, _ = cv2.calcOpticalFlowPyrLK(last, small, points, None, winSize=(15, 15), maxLevel=2)
                back, again, _ = cv2.calcOpticalFlowPyrLK(small, last, now, None, winSize=(15, 15), maxLevel=2)
                sure = (found.ravel() == 1) & (again.ravel() == 1) & (np.hypot(*(back - points).reshape(-1, 2).T) < 1.0)
                if sure.sum() < 3:
                    continue
                asked += 1
                went += float(np.median(np.hypot(*(now - points).reshape(-1, 2)[sure].T))) > 0.7
        return asked >= 5 and went >= 0.7 * asked

    def left(self) -> list[Find]:
        gone, self.gone = self.gone, []
        return gone

    @property
    def shown(self) -> list[Find]:
        return list(self.all.values())


def _shared(a: tuple, b: tuple) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / max(1.0, min(a[2] * a[3], b[2] * b[3]))


# -- the number plate on a car ---------------------------------------------------------------------------------------
#: How sure the plate finder must be of a plate it finds by itself. Measured on 253 cars in photos in which people had drawn the plates:
#: from here on none of 45 cars without a plate was marked and 89 of 113 plates were found. At 0.4 one car without a plate was marked.
PLATE_SURE = 0.5
#: And how sure at the second look, of a plate at the very place where the first look found one.
PLATE_AGAIN = 0.3


def plate_view(car: tuple[float, float, float, float], width: int, height: int, room: float = 1.3, middle: Optional[tuple[float, float]] = None) -> tuple[int, int, int, int]:
    """The piece of a picture in which the plate finder looks for one car's plate: a square around the car, with some room, kept inside the picture.

    The finder squashes what it is given to a square. A car is wider than it is tall, so its own box squashed makes the plate
    narrow: of 113 plates in photos, 82 were found in the car's own box and 88 in a square around it, with fewer wrong ones.
    ``middle``: where the square is to have its middle instead, for a second look at the place where the first one found a plate."""
    x, y, w, h = car
    side = room * max(w, h)
    wide, tall = min(side, width), min(side, height)
    across, down = middle or (x + w / 2, y + h / 2)
    return int(min(max(0.0, across - wide / 2), width - wide)), int(min(max(0.0, down - tall / 2), height - tall)), int(wide), int(tall)


def plate_among(found: Sequence[tuple[float, float, float, float, float]], car: tuple[float, float, float, float], least: float = PLATE_SURE) -> Optional[tuple[float, float, float, float]]:
    """Which of the boxes the plate finder gives is this car's plate: its left, top, width and height, in the pixels they came in. Or nothing.

    ``found``: left, top, width, height and how sure, in the same pixels as ``car``. The finder also answers, less surely, to a tail
    light, a wheel, a firm's name on a van and the corner of a bracket drawn over the picture. So a plate has its middle on the car
    and not high on it, is wider than it is tall, and is neither tiny nor wider than half the car. The box round a car that is followed
    is often a little off, mostly too short: a plate may lie just below or beside it. Of two, the surer one is taken."""
    x, y, w, h = car
    for px, py, pw, ph, sure in sorted(found, key=lambda one: -one[4]):
        if sure < least:
            break
        across, down = (px + pw / 2 - x) / max(1.0, w), (py + ph / 2 - y) / max(1.0, h)
        if -0.1 <= across <= 1.1 and 0.28 <= down <= 1.15 and 0.06 * w <= pw <= 0.5 * w and 1.2 <= pw / max(1.0, ph) <= 6.5:
            return float(px), float(py), float(pw), float(ph)
    return None


def plate_again(found: Sequence[tuple[float, float, float, float, float]], before: tuple[float, float, float, float], least: float = PLATE_AGAIN) -> Optional[tuple[float, float, float, float]]:
    """Which of the boxes of a second look lies on the plate that the first look found, where that is by now: the surest such. Or nothing.

    This is what it means that two looks agree. The first look had to be sure of the plate and of where on the car it is. The second
    is asked about that one place only, so it need not be as sure."""
    return next(((float(px), float(py), float(pw), float(ph)) for px, py, pw, ph, sure in sorted(found, key=lambda one: -one[4]) if sure >= least and same_plate((px, py, pw, ph), before)), None)


def same_plate(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    """Whether two boxes are on one plate: half of the smaller one lies within the other, and neither is over four times the other's size."""
    small, large = sorted((a[2] * a[3], b[2] * b[3]))
    return _shared(a, b) >= 0.5 and large <= 4.0 * max(1.0, small)


def plate_on(car: np.ndarray, written: Optional[list] = None) -> Optional[tuple[float, float, float, float]]:
    """Where on a picture of one car its number plate is, as shares of the picture's width and height. Or nothing.

    ``written``: where lettering was found on it, by the reader's eye for that. Without it she looks for the strip herself, which
    finds far fewer. A plate is two to six times as wide as it is tall, low on the car, light with dark strokes or the other
    way round, and no wider than half the car: the name of a firm along the side of a van is not one."""
    import cv2
    height, width = car.shape[:2]
    if width < 70 or height < 45:
        return None
    grey = cv2.cvtColor(car, cv2.COLOR_BGR2GRAY)
    if written is None:
        return _plate_by_eye(car)
    best, best_score = None, 0.0
    for x, y, w, h in written:
        x, y = max(0, x), max(0, y)
        w, h = min(w, width - x), min(h, height - y)
        if w < 14 or h < 6 or not (0.06 * width <= w <= 0.5 * width and 1.7 <= w / h <= 6.5):
            continue
        if y + h / 2 < 0.28 * height:               # a plate is not on the roof, and not in the windscreen
            continue
        piece = grey[y:y + h, x:x + w]
        spread = float(piece.std())
        if spread < 22:
            continue
        marks = _letters(piece)
        if not 3 <= marks <= 11:                    # a row of strokes of one height: lettering on a plate, and not a badge or a slogan
            continue
        middle = 1.0 - abs(x + w / 2 - width / 2) / (width / 2)         # most are seen from the front or the back
        low = min(1.0, (y + h / 2) / (0.55 * height))
        score = min(1.0, spread / 55) * (0.55 + 0.45 * middle) * (0.6 + 0.4 * low) * (1.0 if 2.3 <= w / h <= 5.5 else 0.8)
        if score > best_score:
            best, best_score = (x / width, y / height, w / width, h / height), score
    return best if best_score >= 0.42 else None


def _plate_by_eye(car: np.ndarray) -> Optional[tuple[float, float, float, float]]:
    """Without the reader: a light strip with a row of dark strokes. It finds one plate in four, and next to never a wrong one."""
    import cv2
    height, width = car.shape[:2]
    wide = 360
    scale = wide / width
    small = cv2.resize(car, (wide, max(8, round(height * scale))), interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    tall = grey.shape[0]
    box = lambda w, h: cv2.getStructuringElement(cv2.MORPH_RECT, (w, h))
    otsu = lambda picture: cv2.threshold(picture, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    masks = []
    strokes = cv2.GaussianBlur(cv2.convertScaleAbs(cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3)), (5, 5), 0)
    for reach in (19, 11):                          # letters side by side, joined into one strip
        masks.append(cv2.morphologyEx(cv2.morphologyEx(otsu(strokes), cv2.MORPH_CLOSE, box(reach, 3)), cv2.MORPH_OPEN, box(5, 3)))
    for size in ((61, 19), (37, 13)):               # a light strip on something darker
        light = cv2.morphologyEx(grey, cv2.MORPH_TOPHAT, box(*size))
        masks.append(cv2.morphologyEx(cv2.morphologyEx(otsu(light), cv2.MORPH_CLOSE, box(7, 3)), cv2.MORPH_OPEN, box(5, 3)))
    best, best_score = None, 0.0
    for mask in masks:
        for outline in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(outline)
            if not (0.07 * wide <= w <= 0.5 * wide and h >= 7 and 1.8 <= w / h <= 6.5) or y + h / 2 < 0.3 * tall:
                continue
            filled = cv2.contourArea(outline) / (w * h)
            piece = grey[y:y + h, x:x + w]
            light_there = float(np.percentile(piece, 85))
            if filled < 0.45 or light_there < 95 or float(piece.std()) < 26 or not 4 <= _letters(piece) <= 11:
                continue
            score = filled * min(1.0, piece.std() / 60) * (1.0 - 0.5 * abs(x + w / 2 - wide / 2) / (wide / 2)) * (0.7 + 0.3 * min(1.0, light_there / 200))
            if score > best_score:
                best, best_score = (x / wide, y / tall, w / wide, h / tall), score
    return best if best_score >= 0.3 else None


def _letters(piece: np.ndarray) -> int:
    """How many strokes of a letter's height stand side by side on a strip, dark on light or light on dark."""
    import cv2
    grow = max(2, round(44 / max(1, piece.shape[0])))
    piece = cv2.resize(piece, (piece.shape[1] * grow, piece.shape[0] * grow), interpolation=cv2.INTER_CUBIC)
    tall, most = piece.shape[0], 0
    for how in (cv2.THRESH_BINARY_INV, cv2.THRESH_BINARY):
        _, marks = cv2.threshold(piece, 0, 255, how + cv2.THRESH_OTSU)
        count, _, stats, _ = cv2.connectedComponentsWithStats(marks, 8)
        found = [(left, h) for left, top, w, h, area in stats[1:count] if 0.35 * tall <= h <= 0.98 * tall and w <= 0.3 * piece.shape[1] and w < 1.3 * h and area > 0.12 * w * h]
        if found:
            middle = sorted(h for _, h in found)[len(found) // 2]
            most = max(most, sum(1 for _, h in found if 0.7 * middle <= h <= 1.4 * middle))      # of one height, as letters in a row are
    return most


_VEHICLES = re.compile(r"\b(?:car|truck|bus|van|taxi|cab|motorcycle|moped|scooter|pickup|minivan|minibus|suv|sedan|hatchback|coupe|convertible|jeep|limousine|wagon|"
                       r"lorry|ambulance|sport utility vehicle|camper|trailer)\b", re.IGNORECASE)


def is_vehicle(name: str) -> bool:
    """Whether what is followed there bears a number plate: "White car", "Police car", "SUV"."""
    return bool(_VEHICLES.search(name)) and not re.search(r"\b(?:toy|cable car|tram|street ?car|train|car (?:seat|door|wheel|mirror))\b", name, re.IGNORECASE)


def _near(a: tuple, b: tuple) -> bool:
    """Within a sign's own width and height of each other: the same one, carried a little off."""
    return abs((a[0] + a[2] / 2) - (b[0] + b[2] / 2)) < 1.2 * max(a[2], b[2]) and abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) < 1.5 * max(a[3], b[3])


def reads_alike(a: str, b: str) -> bool:
    """"Mobll" and "Mobil": one sign, read twice."""
    from difflib import SequenceMatcher
    a, b = key_of(a), key_of(b)
    return bool(a and b) and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.7)


def one_board(a: tuple, b: tuple) -> bool:
    """Two lines of one board: one under the other, close, and over the same stretch."""
    over = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    gap = max(a[1], b[1]) - min(a[1] + a[3], b[1] + b[3])
    return over > 0.4 * min(a[2], b[2]) and gap < 1.2 * max(a[3], b[3])


def describe(one: Any) -> str:
    """What is written beside a find over the video."""
    if one.kind == PLATE:
        return "PLATE"
    text = one.text if len(one.text) <= 26 else one.text[:25] + "…"
    return f"{text}  ·  {one.note}" if one.note else text
