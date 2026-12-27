"""Whether a picture was changed, and what two pictures have in common.

Nothing here gives a proof. A piece that stands in a picture twice, down to its grain, was copied: that is a sign one can
look at, and it is shown where it is. How much a picture looks like those that programs make is a number, measured on
pictures she had never seen (tools/build_made.py), and it is told as one. Finding nothing means only that.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from importlib import resources
from typing import Any, Iterable, Optional, Sequence

import numpy as np

Box = tuple[int, int, int, int]                 # left, top, width, height, in the picture's own pixels
LONGEST = 1100


@dataclass(frozen=True)
class Copied:
    """A piece of a picture that is there twice."""

    first: Box
    second: Box
    alike: float                                # how alike the grain of the two is, 0 to 1


def _small(picture: np.ndarray, longest: int = LONGEST) -> tuple[np.ndarray, float]:
    import cv2
    scale = min(1.0, longest / max(picture.shape[:2]))
    return (picture if scale == 1.0 else cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)), scale


def _grain(grey: np.ndarray) -> np.ndarray:
    """What is left when all that has a shape is taken away."""
    import cv2
    plain = grey.astype(np.float32)
    return plain - cv2.GaussianBlur(plain, (0, 0), 1.2)


def _alike(a: np.ndarray, b: np.ndarray, where: np.ndarray) -> float:
    a, b = a[where], b[where]
    if len(a) < 60:
        return 0.0
    a, b = a - a.mean(), b - b.mean()
    size = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / size) if size > 1e-6 else 0.0


def copied(picture: np.ndarray, most: int = 3) -> list[Copied]:
    """Pieces that were put in a second time: a bird more, or a patch of lawn over something. Windows and tiles are alike
    too, but not down to their grain."""
    import cv2
    small, scale = _small(picture)
    grey = small if small.ndim == 2 else cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    points, signs = cv2.SIFT_create(4000, contrastThreshold=0.012, edgeThreshold=14).detectAndCompute(grey, None)
    if signs is None or len(points) < 24:
        return []
    signs = np.sqrt(signs / (signs.sum(axis=1, keepdims=True) + 1e-6))
    at = np.array([p.pt for p in points], np.float32)
    pairs = []
    for near in cv2.BFMatcher(cv2.NORM_L2).knnMatch(signs, signs, k=4):
        others = [m for m in near if m.trainIdx != m.queryIdx and np.hypot(*(at[m.trainIdx] - at[m.queryIdx])) > 24]
        if len(others) >= 2 and others[0].distance < 0.24 and others[0].distance < 0.62 * others[1].distance and others[0].queryIdx < others[0].trainIdx:
            pairs.append((others[0].queryIdx, others[0].trainIdx))
    if len(pairs) < 5:
        return []
    a, b = at[[p for p, _ in pairs]], at[[q for _, q in pairs]]
    turned = b[:, 0] < a[:, 0]                  # always from the left one to the right one, so that one offset is one offset
    a[turned], b[turned] = b[turned].copy(), a[turned].copy()
    out, left, grain = [], np.ones(len(a), bool), _grain(grey)
    height, width = grey.shape
    for _ in range(most * 2):
        if left.sum() < 5 or len(out) >= most:
            break
        way, on = cv2.estimateAffinePartial2D(a[left], b[left], method=cv2.RANSAC, ransacReprojThreshold=2.0, maxIters=3000, confidence=0.995)
        if way is None or on is None or on.sum() < 5:
            break
        rows = np.flatnonzero(left)[on.ravel() > 0]
        left[rows] = False
        big = float(np.hypot(way[0, 0], way[1, 0]))
        if not 0.5 < big < 2.0:
            continue
        hull = cv2.convexHull(a[rows]).astype(np.float32)
        x, y, w, h = cv2.boundingRect(hull)
        if w * h < 220 or min(w, h) < 9:
            continue
        mask = np.zeros_like(grey)
        cv2.fillConvexPoly(mask, hull.astype(np.int32), 255)
        back = cv2.warpAffine(grey, way, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        same = _alike(grain, _grain(back), mask > 0)
        if same < 0.6 or float(grain[mask > 0].std()) < 0.8:
            continue
        there = cv2.boundingRect(cv2.transform(hull, way).astype(np.float32))
        if w * h > 0.2 * width * height or max(x, there[0]) < min(x + w, there[0] + there[2]) and max(y, there[1]) < min(y + h, there[1] + there[3]):
            return []                           # a pattern that goes on and on, not a piece put in
        box = lambda b: tuple(int(round(v / scale)) for v in b)         # noqa: E731
        out.append(Copied(box((x, y, w, h)), box(there), round(same, 2)))
    return out


# -- two pictures
@dataclass
class Compared:
    """Two pictures side by side."""

    same: bool                                  # they show the same scene, so that what changed can be pointed at
    first: list[Box] = field(default_factory=list)      # where they differ, in the first
    second: list[Box] = field(default_factory=list)     # and in the second
    share: float = 0.0                          # how much of what both show is different
    turned: bool = False                        # the second is cut, turned or of another size


def _pairs(a: np.ndarray, b: np.ndarray) -> tuple[Any, int, int]:
    """How the second lies over the first: the way from b to a, how many points agree, and of how many."""
    import cv2
    finder = cv2.SIFT_create(2500, contrastThreshold=0.02)
    pa, da = finder.detectAndCompute(a, None)
    pb, db = finder.detectAndCompute(b, None)
    if da is None or db is None or len(pa) < 12 or len(pb) < 12:
        return None, 0, 0
    good = [m for m, n in (pair for pair in cv2.BFMatcher(cv2.NORM_L2).knnMatch(db, da, k=2) if len(pair) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 12:
        return None, 0, len(good)
    way, on = cv2.findHomography(np.float32([pb[m.queryIdx].pt for m in good]), np.float32([pa[m.trainIdx].pt for m in good]), cv2.RANSAC, 3.0)
    return way, int(on.sum()) if on is not None else 0, len(good)


def same_picture(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether these are copies of one photo, however large, cut or squeezed. Two photos of one thing are not."""
    import cv2
    grey = [cv2.cvtColor(_small(p, 640)[0], cv2.COLOR_BGR2GRAY) for p in (a, b)]
    way, on, of = _pairs(*grey)
    if way is None or on < 18 or on < 0.55 * of:
        return False
    over = cv2.warpPerspective(grey[1], way, grey[0].shape[::-1])
    where = cv2.erode(cv2.warpPerspective(np.full_like(grey[1], 255), way, grey[0].shape[::-1]), np.ones((9, 9), np.uint8)) > 0
    if where.mean() < 0.2:
        return False
    soft = [cv2.GaussianBlur(p, (0, 0), 1.6).astype(np.float32) for p in (grey[0], over)]
    return _alike(soft[0], soft[1], where) > 0.93


def differences(a: np.ndarray, b: np.ndarray, most: int = 8) -> Compared:
    """What is different between two looks at one scene, wherever the second was cut or however bright it is."""
    import cv2
    (sa, ka), (sb, kb) = _small(a, 900), _small(b, 900)
    ga, gb = (cv2.cvtColor(p, cv2.COLOR_BGR2GRAY) for p in (sa, sb))
    way, on, of = _pairs(ga, gb)
    if (way is None or on < 20 or on < 0.3 * of) and sa.shape == sb.shape:      # little to hold on to, but it may simply lie as it did
        still = np.abs(cv2.GaussianBlur(ga, (0, 0), 2).astype(np.int16) - cv2.GaussianBlur(gb, (0, 0), 2)) < 12
        if still.mean() > 0.6:
            way, on, of = np.eye(3), 99, 99
    if way is None or on < 20 or on < 0.3 * of or abs(np.linalg.det(way)) < 1e-3:
        return Compared(False)
    size = (sa.shape[1], sa.shape[0])
    over = cv2.warpPerspective(sb, way, size)
    both = cv2.erode(cv2.warpPerspective(np.full(gb.shape, 255, np.uint8), way, size), np.ones((11, 11), np.uint8), borderValue=0) > 0
    if both.mean() < 0.15:
        return Compared(False)
    one, two = (cv2.GaussianBlur(p, (0, 0), 1.4).astype(np.float32) for p in (sa, over))
    for c in range(3):                          # brighter or warmer all over is no difference
        x, y = two[:, :, c][both], one[:, :, c][both]
        gain = float(np.clip(y.std() / max(1e-3, x.std()), 0.6, 1.6))
        two[:, :, c] = (two[:, :, c] - np.median(x)) * gain + np.median(y)
    if way is not None and not _alike(cv2.GaussianBlur(cv2.cvtColor(np.clip(one, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY), (0, 0), 6).astype(np.float32),
                                      cv2.GaussianBlur(cv2.cvtColor(np.clip(two, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY), (0, 0), 6).astype(np.float32), both) > 0.6:
        return Compared(False)                  # laid over each other, light is not where light was
    edge = cv2.dilate(np.abs(cv2.Laplacian(cv2.GaussianBlur(ga, (0, 0), 1.4).astype(np.float32), cv2.CV_32F)), np.ones((3, 3), np.uint8))
    off = np.abs(one - two).max(axis=2) - 1.5 * edge            # an edge that lies half a dot further is no difference either
    usual = float(np.median(off[both]))
    mask = ((off > max(22.0, usual + 18.0)) & both).astype(np.uint8) * 255
    mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), cv2.MORPH_CLOSE, np.ones((17, 17), np.uint8))
    found = sorted((cv2.boundingRect(c) for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0] if cv2.contourArea(c) > max(60.0, 0.0004 * mask.size)), key=lambda r: -r[2] * r[3])[:most]
    back = np.linalg.inv(way)
    first, second = [], []
    for x, y, w, h in found:
        corners = cv2.perspectiveTransform(np.float32([[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]]), back)[0]
        bx, by, bw, bh = cv2.boundingRect(corners.astype(np.float32))
        first.append(tuple(round(v / ka) for v in (x, y, w, h)))
        second.append(tuple(round(v / kb) for v in (max(0, bx), max(0, by), bw, bh)))
    return Compared(True, first, second, float((mask[both] > 0).mean()), turned=float(np.abs(way / way[2, 2] - np.eye(3)).max()) > 6)


# -- two texts
def lines_of(text: str) -> list[str]:
    parts = [" ".join(p.split()) for p in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z“\"])", text)]
    return [p for p in parts if p]


def changes(a: str, b: str, most: int = 24) -> list[tuple[str, str]]:
    """What stands in one text and not in the other, as pairs: (as it was, as it is)."""
    one, two = lines_of(a), lines_of(b)
    out = []
    for what, i, j, m, n in difflib.SequenceMatcher(None, one, two, autojunk=False).get_opcodes():
        if what == "equal":
            continue
        left, right = one[i:j], two[m:n]
        while left and right:                   # the line it became, and not just the one that stands there
            best = max(range(len(right)), key=lambda k: difflib.SequenceMatcher(None, left[0], right[k]).ratio())
            if difflib.SequenceMatcher(None, left[0], right[best]).ratio() < 0.45:
                out.append((left.pop(0), ""))
                continue
            out += [("", gone) for gone in right[:best]]
            out.append((left.pop(0), right[best]))
            right = right[best + 1:]
        out += [(gone, "") for gone in left] + [("", new) for new in right]
    return out[:most]


# -- two things
def rows_apart(a: dict[str, str], b: dict[str, str], but: Iterable[str] = ()) -> list[list[str]]:
    """What is known of both, in rows: the fact, the one, the other. Where they differ comes first."""
    skip = set(but)
    keys = [k for k in dict.fromkeys([*a, *b]) if k not in skip]
    rows = [[k[:60], str(a.get(k, "–"))[:110], str(b.get(k, "–"))[:110]] for k in keys]
    rank = lambda r: 0 if "–" not in r[1:] and r[1].lower() != r[2].lower() else 1 if "–" not in r[1:] else 2      # noqa: E731
    return sorted(rows, key=rank)


def number_in(text: str) -> Optional[float]:
    """The first amount in a text, for telling how much more one is than the other."""
    found = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
    try:
        return float(found.group().replace(",", "")) if found else None
    except ValueError:
        return None


# -- a video
def jumps(chances: Sequence[int]) -> int:
    """How far the readings of one video's pictures lie apart: a real one looks real all along."""
    return max(chances) - min(chances) if len(chances) > 1 else 0


# -- made by a program
_held: list = []


def can_tell() -> bool:
    """Whether she has learned what pictures made by programs look like."""
    return resources.files("aurelia.data").joinpath("made.npz").is_file()


def made(numbers: np.ndarray) -> int:
    """In percent, how much a picture looks made by an AI. ``numbers``: how it reads to the recogniser."""
    if not _held:
        with resources.files("aurelia.data").joinpath("made.npz").open("rb") as file:
            held = np.load(file)
            _held.append((held["weights"].astype(np.float32), float(held["start"])))
    weights, start = _held[0]
    return round(100 * min(0.95, max(0.03, 1 / (1 + float(np.exp(-(np.asarray(numbers, np.float32) @ weights + start)))))))


def weight(chance: int) -> str:
    """How much such a percentage is worth, in words."""
    return "medium: worth another look" if chance >= 80 else "weak: it could be either" if chance > 35 else "weak: new programs get past this"
