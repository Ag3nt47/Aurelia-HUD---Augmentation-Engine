"""Lettering on round plates, and on plates seen from the side: a builder's plate, the number on the front of a locomotive.

Words that run round a ring stand on their heads at the bottom, and a reader of lines finds nothing there. So the ring is found,
cut open and laid out flat as if the plate were unrolled, once from outside and once from inside, for the words that run along the top with
their feet to the middle and those along the bottom with their heads to it. What stands in the middle is read as it is, only set upright and round
again. A plate that is not round but seen at a slant gets its lines levelled.

Nothing here looks at whole pictures: it wants the piece with the plate in it. The reading is done by what it is given, as
``nets.writing`` and ``nets.line`` do.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

import numpy as np

FLAT = 96                   # how tall the unrolled ring is made
LEAST_LETTER = 7.0          # pixels: letters on the ring that are lower than this on the picture are a smear
MOST_SLANT = 3.2            # an oval this much longer than wide is seen too much from the side
ROUND = 0.62                # how much of the outline has to be there
FAIR = 0.6                  # a word read less well than this is left out


@dataclass(frozen=True)
class Ring:
    """A round plate as it is seen: an oval. All in the picture's own pixels; ``tilt`` in degrees, of the longer half."""

    middle: tuple[float, float]
    half: tuple[float, float]                   # the longer half and the shorter
    tilt: float
    inner: float = 0.0                          # where the band with the words ends towards the middle, as a share of the whole; 0 when there is none to be seen
    found: float = 0.0                          # how much of its outline is there

    @property
    def box(self) -> tuple[int, int, int, int]:
        a, b, t = *self.half, math.radians(self.tilt)
        w, h = math.hypot(a * math.cos(t), b * math.sin(t)), math.hypot(a * math.sin(t), b * math.cos(t))
        return round(self.middle[0] - w), round(self.middle[1] - h), round(2 * w), round(2 * h)

    @property
    def letters(self) -> float:
        """About how tall the letters of its band are, in pixels, where it is seen narrowest."""
        return 0.6 * (1 - (self.inner or 0.7)) * self.half[1]


@dataclass(frozen=True)
class Read:
    """What a plate says. ``top`` and ``bottom`` run round the ring, ``middle`` stands within it."""

    top: str = ""
    bottom: str = ""
    middle: str = ""
    score: float = 0.0                          # of the worst part that is told
    ring: Optional[Ring] = None

    @property
    def lines(self) -> tuple[str, ...]:
        return tuple(filter(None, (self.top, self.middle, self.bottom)))

    @property
    def text(self) -> str:
        return " ".join(self.lines)


# -- finding it
def _slope(picture: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The strongest change of any colour at each point, across and down: a red ring on a black boiler is hardly lighter than it."""
    import cv2
    soft = cv2.GaussianBlur(picture[..., :3], (0, 0), 1.0).astype(np.float32)
    across, down = cv2.Sobel(soft, cv2.CV_32F, 1, 0), cv2.Sobel(soft, cv2.CV_32F, 0, 1)
    most = (across ** 2 + down ** 2).argmax(2)[..., None]
    return np.take_along_axis(across, most, 2)[..., 0], np.take_along_axis(down, most, 2)[..., 0]


def _on(ring: tuple, share: float, across: np.ndarray, down: np.ndarray, edge: float) -> float:
    """How much of an oval this size lies on edges that run the way it does."""
    (cx, cy), (a, b), tilt = ring
    turn, t = math.radians(tilt), np.linspace(0, 2 * np.pi, 120, endpoint=False)
    x, y = a * share * np.cos(t), b * share * np.sin(t)
    nx, ny = np.cos(t) / max(a, 1e-3), np.sin(t) / max(b, 1e-3)
    px, py = cx + x * math.cos(turn) - y * math.sin(turn), cy + x * math.sin(turn) + y * math.cos(turn)
    ox, oy = nx * math.cos(turn) - ny * math.sin(turn), nx * math.sin(turn) + ny * math.cos(turn)
    long = np.hypot(ox, oy)
    height, width = across.shape
    hit = np.zeros(len(t), bool)
    for off in (-1.5, 0.0, 1.5):                # the outline is seldom more exact than this
        ix, iy = np.round(px + off * ox / long).astype(int), np.round(py + off * oy / long).astype(int)
        there = (ix >= 0) & (ix < width) & (iy >= 0) & (iy < height)
        gx, gy = across[iy.clip(0, height - 1), ix.clip(0, width - 1)], down[iy.clip(0, height - 1), ix.clip(0, width - 1)]
        size = np.hypot(gx, gy)
        hit |= there & (size > edge) & (abs(gx * ox + gy * oy) > 0.85 * size * long)
    return float(hit.mean())


def rings(picture: np.ndarray, most: int = 2) -> list[Ring]:
    """Round plates in this piece of a picture, the clearest first. Some hundredths of a second."""
    import cv2
    height, width = picture.shape[:2]
    if min(height, width) < 24:
        return []
    scale = min(1.0, 360 / max(height, width))
    small = cv2.resize(picture[..., :3], None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else picture[..., :3]
    across, down = _slope(small)
    strong = np.hypot(across, down)
    edge = max(24.0, float(np.percentile(strong, 80)) * 0.6)
    ways: list[tuple] = []
    planes = [small[..., n] for n in range(3)] + [cv2.cvtColor(np.ascontiguousarray(small), cv2.COLOR_BGR2HSV)[..., 1]]
    for plane in planes:
        level, _ = cv2.threshold(cv2.GaussianBlur(plane, (3, 3), 0), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        for at in (0.7 * level, level, 1.3 * level):
            for outline in cv2.findContours((plane > at).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
                if len(outline) < 40:
                    continue
                hull = cv2.convexHull(outline)  # a rope or a letter that touches the rim eats into it
                if len(hull) < 8:
                    continue
                (cx, cy), (one, other), tilt = cv2.fitEllipse(hull)
                a, b, tilt = (one / 2, other / 2, tilt) if one >= other else (other / 2, one / 2, tilt + 90)
                if b < 10 or a > MOST_SLANT * b or a > 0.75 * max(small.shape[:2]) or not (0 <= cx < small.shape[1] and 0 <= cy < small.shape[0]):
                    continue
                if abs(cv2.contourArea(hull) / (math.pi * a * b) - 1) < 0.12:
                    ways.append(((cx, cy), (a, b), tilt))
    kept: list[tuple[float, tuple]] = []
    for way in ways:
        good = _on(way, 1.0, across, down, edge)
        if good >= ROUND:
            kept.append((good, way))
    # The largest that is about as clear as the clearest about one middle: the rim, and not the field within it.
    kept.sort(key=lambda one: -one[1][1][0] * min(1.0, one[0] + 0.15))
    out: list[Ring] = []
    for good, ((cx, cy), (a, b), tilt) in kept:
        if any(math.hypot(cx / scale - r.middle[0], cy / scale - r.middle[1]) < 0.5 * r.half[0] for r in out):
            continue
        inner = [(_on(((cx, cy), (a, b), tilt), share, across, down, edge), share) for share in np.arange(0.45, 0.9, 0.025)]
        best = max(inner)
        out.append(Ring((cx / scale, cy / scale), (a / scale, b / scale), (tilt + 90) % 180 - 90, round(float(best[1]), 3) if best[0] > 0.55 else 0.0, round(good, 2)))
        if len(out) == most:
            break
    return out


# -- laying it flat
def upright(picture: np.ndarray, ring: Ring, side: int = 320) -> np.ndarray:
    """The plate seen from straight ahead. What was up stays up."""
    import cv2
    t = math.radians(ring.tilt)
    turn = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    back = turn @ np.diag(ring.half) @ turn.T / (side / 2)
    move = np.array([ring.middle[0] - back[0, 0] * side / 2 - back[0, 1] * side / 2, ring.middle[1] - back[1, 0] * side / 2 - back[1, 1] * side / 2])
    return cv2.warpAffine(picture[..., :3], np.hstack([back, move[:, None]]), (side, side), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def unroll(picture: np.ndarray, ring: Ring, bottom: bool = False, tall: int = FLAT) -> np.ndarray:
    """The band with the words as one straight strip. ``bottom``: for words that run along the bottom with their heads to the middle; the strip then
    begins at the top and goes round the other way. Either is one and a quarter times round, so that no word is cut where the strip begins."""
    import cv2
    inner = (ring.inner or 0.62) - 0.03
    a, b = ring.half
    wide = round(1.25 * 2 * math.pi * (1 + inner) / 2 / (1.03 - inner) * tall)
    # Straight ahead first: round the oval itself the letters at its narrow ends would be squeezed.
    share = np.linspace(1.03, inner, tall)[:, None] if not bottom else np.linspace(inner, 1.03, tall)[:, None]
    round_ = np.linspace(0, 2.5 * np.pi, wide)[None, :]
    # The top strip starts at the bottom of the plate and runs with the clock; the bottom strip starts at the top and runs against it.
    angle = np.pi * 0.75 + round_ if not bottom else -np.pi * 0.25 - round_
    x, y = share * np.cos(angle), share * np.sin(angle)
    t = math.radians(ring.tilt)
    along, aside = x * math.cos(t) + y * math.sin(t), -x * math.sin(t) + y * math.cos(t)
    px, py = ring.middle[0] + a * along * math.cos(t) - b * aside * math.sin(t), ring.middle[1] + a * along * math.sin(t) + b * aside * math.cos(t)
    return cv2.remap(picture[..., :3], px.astype(np.float32), py.astype(np.float32), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _gaps(strip: np.ndarray) -> list[tuple[int, int]]:
    """Where words stand on the strip, going by the bare cloth between them: from and to."""
    tall = strip.shape[0]
    band = strip[round(0.22 * tall):round(0.78 * tall), :, :3].astype(np.float32)
    off = np.linalg.norm(band - np.median(band.reshape(-1, 3), axis=0), axis=2)
    low, high = np.percentile(off, (30, 95))
    ink = (off > low + 0.4 * (high - low)).mean(0) > 0.07
    out: list[list[int]] = []
    for column in np.flatnonzero(ink):
        if out and column - out[-1][1] <= 0.2 * tall:
            out[-1][1] = int(column)
        else:
            out.append([int(column), int(column)])
    return [(left, right) for left, right in out if right - left > 0.12 * tall]


def _around(picture: np.ndarray, ring: Ring, line: Callable[..., tuple[str, float]], least: float) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """The words along the top and those along the bottom. Each word is read on both strips: on one of them it stands on its head, and reads
    badly if at all. Words that go on from one another are then read once more as one line."""
    strip = unroll(picture, ring)
    lap = round(strip.shape[1] / 1.25)
    tall = strip.shape[0]
    words = _gaps(strip)
    if not words or len(words) > 24:
        return [], []
    # Once round is enough: from the widest bare place on.
    words = [one for one in words if one[0] > 0.02 * lap]
    if not words:
        return [], []
    breaks = [(words[n + 1][0] - words[n][1], n + 1) for n in range(len(words) - 1) if words[n + 1][0] < lap] or [(0, 0)]
    first = max(breaks)[1] if words[0][0] < 0.25 * lap else 0
    begin = words[first][0] if first < len(words) else 0
    words = [one for one in words[first:] if one[1] < begin + lap] + [(left + lap, right + lap) for left, right in words[:first] if left + lap > begin and right + lap < begin + lap]
    long = np.hstack([strip[:, :lap], strip[:, :lap], strip[:, :lap]])
    margin = round(0.12 * tall)

    def says(left: int, right: int, turned: bool) -> tuple[str, float]:
        piece = long[:, max(0, left - margin):right + margin]
        text, score = line(piece[::-1, ::-1] if turned else piece, turned=False)
        return " ".join(text.split()), score
    runs: list[tuple[bool, int, int]] = []
    for left, right in sorted(set(words)):
        (one, good), (other, well) = says(left, right, False), says(left, right, True)
        if max(good, well) < 0.5 or not re.search(r"\w", one if good >= well else other):
            runs.append((False, 0, 0))          # a star or a rivet between them
            continue
        turned = well > good
        if runs and runs[-1][2] and runs[-1][0] == turned:
            runs[-1] = (turned, runs[-1][1], right)
        else:
            runs.append((turned, left, right))
    top, bottom = [], []
    for turned, left, right in runs:
        if not right:
            continue
        text, score = says(left, right, turned)
        if score >= least and len(re.findall(r"\w", text)) > 1:
            (bottom if turned else top).append((text, score))
    return top, bottom[::-1]


def read(picture: np.ndarray, nets: Any, ring: Optional[Ring] = None, least: float = FAIR) -> Optional[Read]:
    """What a round plate in this piece of a picture says, or None when there is none, or nothing on it can be read. ``nets``: with ``writing`` and
    ``line``. The ring is read only where its letters are tall enough to be letters."""
    ring = ring or next(iter(rings(picture, 1)), None)
    if ring is None:
        return None
    face = upright(picture, ring)
    side = face.shape[0]
    cut = round(side * (1 - (ring.inner or 0.7)) / 2)
    middle = [(one.text, one.score) for one in nets.writing(face[cut:side - cut, cut:side - cut], max(least, 0.65), longest=640) if re.search(r"\w", one.text)]
    top, bottom = _around(picture, ring, nets.line, max(least, 0.7)) if ring.inner and ring.letters >= LEAST_LETTER else ([], [])
    told = [*top, *middle, *bottom]
    if not told:
        return None
    say = lambda words: " ".join(text for text, _ in words)
    return Read(say(top), say(bottom), say(middle), min(score for _, score in told), ring)


# -- plates that are not round
def read_slanted(picture: np.ndarray, writing: Callable[..., list], least: float = FAIR, tall: int = 300) -> list[tuple[str, float]]:
    """A plate on the side of a boiler, seen from ahead: its lines climb while its letters still stand, and they are squeezed. Each of the likely
    slants is straightened and read, and the one where the most can be read is told, line by line. Three readings at the most."""
    import cv2
    scale = tall / picture.shape[0]
    big = cv2.resize(picture[..., :3], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    best: list[tuple[str, float]] = []
    weight = lambda words: sum(len(re.findall(r"\w", text)) * score ** 3 for text, score in words)
    for slope in slants(big):
        words = [(one.text, one.score) for one in writing(sheared(big, slope, 1.3)) if one.score >= least and re.search(r"\w", one.text)]
        if weight(words) > weight(best):
            best = words
    return best


def sheared(picture: np.ndarray, slope: float, wider: float = 1.0) -> np.ndarray:
    """Pushed up or down the more the further right, as far as ``slope`` says, and pulled ``wider``."""
    import cv2
    height, width = picture.shape[:2]
    drop = abs(slope) * width
    move = np.array([[wider, 0, 0], [-slope, 1, drop if slope > 0 else 0]], np.float32)
    return cv2.warpAffine(picture, move, (round(width * wider), round(height + drop)), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def slants(picture: np.ndarray, most: int = 3) -> list[float]:
    """How the lines on a plate climb or fall: the slopes at which its rows are the most unlike each other, the best first, and level at the end."""
    import cv2
    grey = cv2.cvtColor(np.ascontiguousarray(picture[..., :3]), cv2.COLOR_BGR2GRAY)
    small = cv2.resize(grey, (160, max(24, round(160 * grey.shape[0] / grey.shape[1]))), interpolation=cv2.INTER_AREA).astype(np.float32)
    fine = abs(cv2.Sobel(small, cv2.CV_32F, 0, 1)) - 0.5 * abs(cv2.Sobel(small, cv2.CV_32F, 1, 0))
    height, width = small.shape
    rows, columns = np.mgrid[0:height, 0:width]
    tried = []
    for slope in np.arange(-0.7, 0.701, 0.05):
        at = np.round(rows - slope * (columns - width / 2)).astype(int) + height
        total, count = np.bincount(at.ravel(), fine.ravel(), 3 * height), np.bincount(at.ravel(), minlength=3 * height)
        held = count > 0.4 * width
        tried.append((float((total[held] / count[held]).var()) if held.sum() > 4 else 0.0, round(float(slope), 2)))
    out: list[float] = []
    for _, slope in sorted(tried, reverse=True):
        if all(abs(slope - one) > 0.12 for one in out):
            out.append(slope)
        if len(out) == most:
            break
    return out if any(abs(one) < 0.03 for one in out) else [*out, 0.0]


__all__ = ["Read", "Ring", "read", "read_slanted", "rings", "sheared", "slants", "unroll", "upright"]
