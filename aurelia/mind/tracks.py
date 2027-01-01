"""Follows several things at once while a picture moves.

Finding things takes a good part of a second on a small computer, which is too slow to stay on a
car that drives past. So they are found a few times a second, and in between each one is carried
along by how the picture moves under it, which takes a few milliseconds. What the finder reports is
already old when it arrives: it is brought up to now through the pictures seen meanwhile, and only
then matched with what is being followed.

People are followed as "person" like everything else, and never told apart by who they are.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, Sequence

import numpy as np

from .flight import FLIES

from .nets import Seen

#: Left, top, width, height, in parts of a pixel: a slow thing moves less than one from picture to picture.
Place = tuple[float, float, float, float]

#: The longest side of the small grey copy that motion is read from.
SMALL = 480
#: So long a thing may be out of sight, behind a lorry say, and still be the same one.
KEEP_S = 2.5
#: One look is enough for a thing the finder is this sure of. Others must be seen twice, so that a flicker is not shown.
SURE = 0.6
#: Somebody who walks by or a car is shown a little sooner: they are what goes, and hardly anything else is taken for them.
PLAIN, PLAIN_SURE = {"person", "car"}, 0.5
#: Below this the finder's word is only good for staying on something that is followed already.
NEW = 0.4
WEAK = 0.18
#: What fills this much of the picture is taken up on a weaker word: the finder is least sure of what is close, large and
#: cut off by the edge, and that is what a person sees first. It is still shown only once it was seen twice.
LARGE, LARGE_NEW = 0.03, 0.2
#: What carries a thing between two looks stays on whatever is in that place, also when the thing has walked out of it. So one that this
#: many looks running did not see is let go, and one that has become this much larger or smaller than when it was last seen.
UNSEEN, GROWN = 2, 2.6


@dataclass
class Track:
    number: int
    box: Place
    at: float                                               # when the finder last saw it
    score: float = 0.0
    hits: int = 1
    speed: tuple[float, float] = (0.0, 0.0)                 # of its middle, in pixels a second
    lost: bool = False                                      # nothing carries it now
    full: float = 0.0                                       # how large it is when all of it shows
    since: float = 0.0                                      # when it was first seen
    missed: int = 0                                         # looks running that did not see it
    size: float = 0.0                                       # how large it was when a look last saw it
    looks: Optional[np.ndarray] = None                      # its colours, to tell it from the next one
    colours: Counter = field(default_factory=Counter)
    names: Counter = field(default_factory=Counter)
    trail: deque = field(default_factory=lambda: deque(maxlen=24))

    @property
    def name(self) -> str:
        """What it was called most, weighed by how sure that was: one odd picture does not rename it."""
        return self.names.most_common(1)[0][0] if self.names else ""

    @property
    def colour(self) -> str:
        return self.colours.most_common(1)[0][0] if self.colours else ""

    @property
    def shown(self) -> bool:
        return not self.lost and (self.hits > 1 or self.score >= (PLAIN_SURE if self.name.lower() in PLAIN else SURE))

    @property
    def stays(self) -> bool:
        """Seen often enough to be no glimpse. By looks where they come quickly, and by the clock where they do not: on a slow computer
        six looks take over four seconds, and by then a car has driven by."""
        return self.hits >= 6 or self.hits >= 3 and self.at - self.since >= 1.0

    @property
    def middle(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2


def looks_of(small: np.ndarray, box: Place, scale: float) -> Optional[np.ndarray]:
    """The colours of the inner part of a box, as shares of the whole."""
    import cv2
    x, y, w, h = (part * scale for part in box)
    piece = small[max(0, int(y + h * 0.15)):max(0, int(y + h * 0.85)), max(0, int(x + w * 0.15)):max(0, int(x + w * 0.85))]
    if piece.shape[0] < 3 or piece.shape[1] < 3:
        return None
    shares = cv2.calcHist([cv2.cvtColor(piece, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [9, 3, 5], [0, 180, 0, 256, 0, 256]).ravel()
    return shares / max(1.0, float(shares.sum()))


def alike(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> float:
    """How much two things look the same, from 0 to 1. Something in between when one was too small to tell."""
    return 0.7 if a is None or b is None else float(np.sqrt(a * b).sum())


def colour_of(small: np.ndarray, box: Place, scale: float) -> str:
    """What one would call its colour. The windows and the shade below a car are dark whatever its colour is, so
    black is only said when hardly anything else is there. A warm colour is paint, and is looked for below the windows; blue
    is as often the sky in the glass, so a good deal of it must be there."""
    import cv2
    x, y, w, h = (part * scale for part in box)
    left, right = max(0, int(x + w * 0.15)), max(0, int(x + w * 0.85))
    piece = small[max(0, int(y + h * 0.1)):max(0, int(y + h * 0.8)), left:right]
    if piece.shape[0] < 4 or piece.shape[1] < 4:
        return ""
    cast = small[::8, ::8].reshape(-1, 3).mean(axis=0)
    if cast[0] > 1.2 * cast[2] > 12:            # all the picture lies in blue shade: a white plane there is white, as it is to anybody who looks
        gain = np.clip(cast.mean() / np.maximum(cast, 1.0), 0.7, 1.4)
        small = np.clip(small * gain, 0, 255).astype(np.uint8)
        piece = small[max(0, int(y + h * 0.1)):max(0, int(y + h * 0.8)), left:right]
    lower = small[max(0, int(y + h * 0.4)):max(0, int(y + h * 0.8)), left:right]
    share, blue = 0.0, 0.0
    if lower.size:
        hue, strong, light = (part.ravel().astype(int) for part in cv2.split(cv2.cvtColor(lower, cv2.COLOR_BGR2HSV)))
        paint = (strong > 95) & (light > 48)
        warm = {"red": paint & ((hue < 7) | (hue >= 165)), "orange": paint & (hue >= 7) & (hue < 17), "yellow": paint & (hue >= 17) & (hue < 34)}
        share, blue = sum(float(part.mean()) for part in warm.values()), float((paint & (hue >= 85) & (hue < 130)).mean())
        name = max(warm, key=lambda one: int(warm[one].sum()))
        # A yellow taxi has a side in the shade and another car before it: what is lit of it tells. Brown is dark all over.
        painted = "brown" if share and name != "red" and np.percentile(light[warm[name]], 80 if name == "yellow" else 50) < 125 else name
        if share > 0.26:
            return painted
    hue, strong, light = (part.ravel().astype(int) for part in cv2.split(cv2.cvtColor(piece, cv2.COLOR_BGR2HSV)))
    bright = light > 70
    if bright.mean() < 0.3:
        return _trimmed(small, box, scale) or "black"
    hue, strong, light = hue[bright], strong[bright], light[bright]
    vivid = strong > 90
    if vivid.mean() > 0.35:
        hue, light = hue[vivid], light[vivid]
        counts = {"red": int(((hue < 8) | (hue >= 172)).sum()), "orange": int(((hue >= 8) & (hue < 20)).sum()), "yellow": int(((hue >= 20) & (hue < 34)).sum()),
                  "green": int(((hue >= 34) & (hue < 85)).sum()), "blue": int(((hue >= 85) & (hue < 130)).sum()), "purple": int(((hue >= 130) & (hue < 155)).sum()),
                  "pink": int(((hue >= 155) & (hue < 172)).sum())}
        name = max(counts, key=lambda one: counts[one])
        if name == "blue" and blue < 0.3 and share > 0.12:
            return painted                      # the sky in a tall windscreen
        return "brown" if name == "orange" and np.median(light) < 150 else "red" if name == "pink" and np.median(light) < 160 else name
    return _trimmed(small, box, scale) or ("white" if np.percentile(light, 65) > 185 else "grey")


def _trimmed(small: np.ndarray, box: Place, scale: float) -> str:
    """A tram that is mostly glass and black, and yellow around that, is called yellow: strong paint of one warm colour, and no other paint."""
    import cv2
    x, y, w, h = (part * scale for part in box)
    piece = small[max(0, int(y + h * 0.4)):max(0, int(y + h * 0.95)), max(0, int(x + w * 0.03)):max(0, int(x + w * 0.97))]
    if piece.shape[0] < 12 or piece.shape[1] < 12:
        return ""
    hue, strong, light = (part.ravel().astype(int) for part in cv2.split(cv2.cvtColor(piece, cv2.COLOR_BGR2HSV)))
    paint = (strong > 130) & (light > 100)
    warm = paint & (hue >= 10) & (hue < 34)
    if warm.mean() < 0.09 or warm.sum() < 0.85 * paint.sum():
        return ""
    return "yellow" if np.median(hue[warm]) >= 17 else "orange"


def shared(a: Place, b: Place) -> float:
    """How much two boxes have in common, from 0 to 1."""
    across = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    down = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if across <= 0 or down <= 0:
        return 0.0
    both = across * down
    return both / (a[2] * a[3] + b[2] * b[3] - both)


def _same(a: Place, b: Place, named: bool) -> bool:
    """Whether two boxes are on one thing: much in common, or one mostly within the other, if both have one name.
    A person in a car is not the car."""
    if shared(a, b) > 0.55:
        return True
    across = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    down = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    less = min(a[2] * a[3], b[2] * b[3])
    return across > 0 and down > 0 and across * down > 0.8 * less and less > (0.12 if named else 0.5) * max(a[2] * a[3], b[2] * b[3])


def grey(picture: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """The small copy, grey and in colour, and how many times smaller it is."""
    import cv2
    height, width = picture.shape[:2]
    scale = min(1.0, SMALL / max(height, width))
    small = picture
    if scale < 1:
        small = cv2.resize(small, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
    small = small[..., :3].copy()
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), small, scale


def carry(before: np.ndarray, after: np.ndarray, boxes: Sequence[Place], scale: float) -> list[Optional[Place]]:
    """Where each box is in the next picture, or None for one that cannot be made out there."""
    import cv2
    if not boxes:
        return []
    points: list[np.ndarray] = []
    for x, y, w, h in boxes:                                # a grid over its inner part: the edge is mostly what lies behind
        across = np.linspace(x + w * 0.2, x + w * 0.8, 5) * scale
        down = np.linspace(y + h * 0.2, y + h * 0.8, 5) * scale
        points.append(np.stack(np.meshgrid(across, down), -1).reshape(-1, 2))
    start = np.concatenate(points).astype(np.float32).reshape(-1, 1, 2)
    how = {"winSize": (15, 15), "maxLevel": 3, "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 12, 0.03)}
    there, ok, _ = cv2.calcOpticalFlowPyrLK(before, after, start, None, **how)
    back, ok_back, _ = cv2.calcOpticalFlowPyrLK(after, before, there, None, **how)
    good = (ok.ravel() == 1) & (ok_back.ravel() == 1) & (np.abs(back - start).reshape(-1, 2).max(1) < 1.0)
    start, there = start.reshape(-1, 2), there.reshape(-1, 2)
    out: list[Optional[Place]] = []
    for n, (x, y, w, h) in enumerate(boxes):
        part = slice(n * 25, n * 25 + 25)
        a, b = start[part][good[part]], there[part][good[part]]
        if len(a) < 6:
            out.append(None)
            continue
        dx, dy = np.median(b - a, axis=0) / scale
        apart = np.linalg.norm(a - np.median(a, axis=0), axis=1)
        far = apart > 1.0                                   # points that spread out mean it comes nearer
        grown = float(np.median(np.linalg.norm(b - np.median(b, axis=0), axis=1)[far] / apart[far])) if far.sum() >= 5 else 1.0
        grown = min(1.15, max(0.87, grown))
        out.append((x + dx - w * (grown - 1) / 2, y + dy - h * (grown - 1) / 2, w * grown, h * grown))
    return out


def carry_along(before: np.ndarray, after: np.ndarray, boxes: Sequence[Place], scale: float, keen: Sequence[bool]) -> list[Optional[Place]]:
    """As ``carry``. A small thing that is blurred, such as a frisbee in a hand, goes where what is around it goes, if it is a keen one."""
    out = carry(before, after, boxes, scale)
    gone = [n for n, box in enumerate(out) if box is None and keen[n]]
    around = [(x - w * 0.8, y - h * 0.8, w * 2.6, h * 2.6) for x, y, w, h in (boxes[n] for n in gone)]
    for n, was, now in zip(gone, around, carry(before, after, around, scale)):
        if now is not None:
            x, y, w, h = boxes[n]
            out[n] = (x + now[0] + now[2] / 2 - was[0] - was[2] / 2, y + now[1] + now[3] / 2 - was[1] - was[3] / 2, w, h)
    return out


class Tracker:
    """Give it every picture with ``next``, and what the finder saw, whenever it is done, with ``found``."""

    def __init__(self, most: int = 40) -> None:
        self.most = most
        self.tracks: list[Track] = []
        self.locked: Optional[int] = None                   # the one that was asked for, which is never dropped to make room
        self.doubts: Callable[[Track], bool] = lambda track: False      # whether it is kept back until a second look agreed
        self.keen: Callable[[str], bool] = lambda name: False           # whether something of this name is being looked for
        self._number = 0
        self._past: deque[tuple[float, np.ndarray, np.ndarray]] = deque(maxlen=60)     # when, grey, in colour
        self._scale, self._size = 1.0, (0, 0)

    @property
    def shown(self) -> list[Track]:
        return [track for track in self.tracks if track.shown and not self.doubts(track)]

    @property
    def doubted(self) -> list[Track]:
        """What is only not shown because nobody has looked at it a second time, or because that look did not agree."""
        return [track for track in self.tracks if track.shown and self.doubts(track)]

    def track(self, number: Optional[int]) -> Optional[Track]:
        return next((track for track in self.tracks if track.number == number), None)

    def clear(self) -> None:
        self.tracks, self.locked = [], None
        self._past.clear()

    def to_now(self, boxes: Sequence[Place], at: Optional[float] = None) -> list[Optional[Place]]:
        """Where boxes are in the newest picture: brought there from the picture of the time ``at`` through each one since, or from the one
        before the newest. None for a box that cannot be made out any more, and for all of them when that picture is of another scene.

        For what belongs to something that is followed and is not followed itself, such as the number plate on a car."""
        since = [small for when, small, _ in self._past if at is None or when >= at][-2 if at is None else 0:]
        if len(since) < (2 if at is None else 1) or at is not None and self._past[0][0] > at:
            return [None] * len(boxes)
        out: list[Optional[Place]] = list(boxes)
        for before, after in zip(since, since[1:]):
            still = [n for n, box in enumerate(out) if box is not None]
            for n, box in zip(still, carry(before, after, [out[n] for n in still], self._scale)):    # type: ignore[misc]
                out[n] = box
        return out

    def next(self, picture: np.ndarray, at: float) -> bool:
        """The next picture. False when it is another scene, and all that was followed is gone."""
        small, colours, self._scale = grey(picture)
        self._size = picture.shape[1], picture.shape[0]
        cut = False
        if self._past:
            when, last, _ = self._past[-1]
            if last.shape != small.shape or _another_scene(last, small):
                self.clear()
                cut = True
            else:
                live = [track for track in self.tracks if not track.lost]
                for track, box in zip(live, carry_along(last, small, [track.box for track in live], self._scale, [track.number == self.locked for track in live])):
                    self._move(track, box, at - when, colours)
        self._past.append((at, small, colours))
        self.tracks = [track for track in self.tracks if at - track.at <= KEEP_S * (3 if track.number == self.locked else 1)]
        return not cut

    def _move(self, track: Track, box: Optional[Place], took: float, colours: np.ndarray) -> None:
        grown = box[2] * box[3] / track.size if box is not None and track.size else 1.0
        if box is None or not 1 / GROWN < grown < GROWN or not self._in_sight(box) or alike(track.looks, looks_of(colours, box, self._scale)) < 0.55:
            track.lost = True                               # gone, or something else is in front of it: that is not to carry it off
            return
        was = track.middle
        track.box = box
        now = track.middle
        if took > 0:
            track.speed = tuple(0.7 * old + 0.3 * (b - a) / took for old, a, b in zip(track.speed, was, now))    # type: ignore[assignment]
        track.trail.append(now)

    def _in_sight(self, box: Place) -> bool:
        x, y, w, h = box
        across = min(x + w, self._size[0]) - max(x, 0)
        down = min(y + h, self._size[1]) - max(y, 0)
        return across > 0.3 * w and down > 0.3 * h

    def found(self, seen: Iterable[Seen], at: float) -> list[Track]:
        """What was in the picture of the time ``at``. Returns the tracks that are new."""
        found: list[Seen] = []
        for one in sorted(seen, key=lambda one: -one.score):
            if one.score < self._least(one) and not any(shared(one.box, track.box) > 0.05 or track.lost for track in self.tracks):
                continue
            if not any(_same(one.box, other.box, one.name == other.name) for other in found):
                found.append(one)
        since = [small for when, small, _ in self._past if when >= at]
        if not since or self._past[0][0] > at:              # that scene is over
            return []
        boxes: list[Optional[Place]] = [tuple(map(float, one.box)) for one in found]    # type: ignore[misc]
        then = next(colours for when, _, colours in self._past if when >= at)
        looks = [looks_of(then, box, self._scale) for box in boxes]     # type: ignore[arg-type]
        named = [colour_of(then, box, self._scale) for box in boxes]    # type: ignore[arg-type]
        for before, after in zip(since, since[1:]):         # bring them up to now
            still = [n for n, box in enumerate(boxes) if box is not None]
            for n, box in zip(still, carry_along(before, after, [boxes[n] for n in still], self._scale, [found[n].score >= SURE for n in still])):    # type: ignore[misc]
                boxes[n] = box
        now = self._past[-1][0]
        pairs = sorted(((self._alike(track, one, box, looks[n], now), t, n) for t, track in enumerate(self.tracks)
                        for n, (one, box) in enumerate(zip(found, boxes)) if box is not None), reverse=True)
        taken: set[int] = set()
        used: set[int] = set()
        for much, t, n in pairs:
            if much < 0.2:
                break
            if t in taken or n in used:
                continue
            taken.add(t), used.add(n)
            track, box = self.tracks[t], boxes[n]
            assert box is not None
            track.box = box                                 # the finder knows the edges, motion only how they went since
            track.at, track.score, track.lost, track.hits = now, found[n].score, False, track.hits + 1
            track.missed, track.size = 0, box[2] * box[3]
            track.names[found[n].name] += found[n].score    # type: ignore[assignment]
            track.colours[named[n]] += bool(named[n])
            if found[n].score >= NEW:
                track.full = 0.8 * track.full + 0.2 * box[2] * box[3]
            if looks[n] is not None and (track.looks is None or alike(track.looks, looks[n]) > 0.8 or track.hits < 5):    # not what half hides it
                track.looks = looks[n] if track.looks is None else 0.8 * track.looks + 0.2 * looks[n]
        for t, track in enumerate(self.tracks):
            if t not in taken and not track.lost:
                track.missed += 1
                track.lost = track.missed >= UNSEEN * (2 if track.number == self.locked else 1)
        new = []
        for n, one in enumerate(found):
            if n in used or one.score < self._least(one) or boxes[n] is None or len(self.tracks) >= self.most:
                continue
            if any(not track.lost and _same(track.box, boxes[n], track.name == one.name) and not (self.keen(one.name) and track.name != one.name) for track in self.tracks):    # type: ignore[arg-type]
                continue                                    # a second name for one that is followed already
            self._number += 1
            track = Track(self._number, boxes[n], now, one.score, names=Counter({one.name: one.score}),    # type: ignore[arg-type]
                          since=now, full=boxes[n][2] * boxes[n][3], size=boxes[n][2] * boxes[n][3], looks=looks[n], colours=Counter([named[n]] if named[n] else []))
            self.tracks.append(track)
            new.append(track)
        self._again(now)
        self._one_each()
        return [track for track in new if track in self.tracks]

    def _least(self, one: Seen) -> float:
        """How sure the finder must be of something that is not followed yet."""
        whole = self._size[0] * self._size[1]
        return LARGE_NEW if whole and one.box[2] * one.box[3] >= LARGE * whole else NEW

    def _again(self, now: float) -> None:
        """One that came out from behind another was taken for a new one, as little of it showed. Now that more does, it is known again."""
        for old in [track for track in self.tracks if track.lost]:
            best, most = None, 0.0
            for new in self.tracks:
                if new.lost or new.since <= old.at or now - new.since > 1.5 or new.name != old.name or new.number == self.locked:
                    continue
                same = alike(old.looks, new.looks)
                off = np.hypot(old.middle[0] - new.middle[0], old.middle[1] - new.middle[1]) / max(old.box[2], old.box[3], 1.0)
                size = new.box[2] * new.box[3] / max(old.full, 1.0)
                if 0.3 < size < 3.5 and same > (0.78 if off < 3 or old.number == self.locked else 0.92) and same > most:
                    best, most = new, same
            if best:
                old.box, old.at, old.score, old.speed, old.lost, old.trail = best.box, best.at, best.score, best.speed, False, best.trail
                old.missed, old.size = best.missed, best.size
                old.hits, old.full = old.hits + best.hits, best.full
                old.names.update(best.names)
                self.tracks.remove(best)

    def _one_each(self) -> None:
        """Two that have come to lie on one thing are one: the one asked for stays, else the one known longer."""
        kept: list[Track] = []
        for track in sorted(self.tracks, key=lambda track: (track.number != self.locked, track.lost, -track.at, track.number)):
            if track.lost or not any(not other.lost and _same(track.box, other.box, track.name == other.name)
                                     and not (track.name != other.name and (self.keen(track.name) or self.keen(other.name) or other.number == self.locked and "Person" in (track.name, other.name))) for other in kept):
                kept.append(track)
        self.tracks = sorted(kept, key=lambda track: track.number)

    def _alike(self, track: Track, one: Seen, box: Place, looks: Optional[np.ndarray], now: float) -> float:
        if one.name not in track.names and (track.number == self.locked and "Person" in (one.name, track.name) or self.keen(one.name)):
            return 0.0                                      # who sits on the horse is not the horse
        same = alike(track.looks, looks)
        where = track.box
        if track.lost:                                      # where it would be by now, had it gone on
            gone = min(now - track.at, KEEP_S)
            where = (where[0] + track.speed[0] * gone, where[1] + track.speed[1] * gone, where[2], where[3])
        much = shared(where, box)
        if same < (0.45 if much > 0.5 else 0.75):           # a black car that passes a white one is not it
            much = 0.0
        if track.lost and (one.score < NEW or not 0.3 < box[2] * box[3] / max(track.full, 1.0) < 3.5):
            return 0.0                                      # a scrap that happens to look like it
        if track.lost and one.name in track.names:          # it came back somewhere else: from behind a lorry, or after a turn
            off = np.hypot(where[0] + where[2] / 2 - box[0] - box[2] / 2, where[1] + where[3] / 2 - box[1] - box[3] / 2) / max(where[2], where[3], 1.0)
            size = min(where[2] * where[3], box[2] * box[3]) / max(where[2] * where[3], box[2] * box[3], 1.0)
            if size > 0.3 and (off < 3 and same > 0.72 or track.number == self.locked and same > 0.78):
                much = max(much, 0.3)
        return much * (0.4 + 0.6 * same) + (0.1 if much and one.name in track.names else 0.0)


class Rounds:
    """Tells when a clip has begun again, so that nobody in it is counted twice.

    A tiny copy of the picture is kept five times a second. When, over five seconds, longer than one of them takes to pass, the pictures are those of one earlier
    stretch, each as long after it as the last, it is that stretch again. An empty road looks like any other time it was
    empty: only pictures that come near one moment and no other speak for it."""

    EVERY, LONGEST, AT_LEAST, SURE_S, FITS, GONE_S = 0.2, 240.0, 3.5, 5.0, 14, 4.0

    def __init__(self) -> None:
        self._held: Optional[np.ndarray] = None             # one row for each picture, in turn; the oldest goes when it is full
        self._when = np.zeros(int(self.LONGEST / self.EVERY))
        self._count = 0
        self._last, self._lag, self._since, self._fits, self._many = 0.0, 0.0, 0.0, 0.0, 0
        self.again = False
        self.began = 0.0                                    # when this round began, about

    def next(self, tiny: np.ndarray, at: float) -> bool:
        """The picture made tiny. True when it has just been found to be going round again."""
        if at - self._last < self.EVERY * 0.9:
            return False
        self._last = at
        now = np.asarray(tiny, np.int16)
        now = (now.mean(2) if now.ndim == 3 else now).astype(np.int16).ravel()
        lag, alone = self._lag_of(now, at)
        if self.again:
            self._fits = at if lag else self._fits
            if at - self._fits > self.GONE_S:               # something new after all
                self.__init__()     # type: ignore[misc]
            return False
        if not lag or alone and abs(lag - self._lag) > 0.45:
            self._lag, self._since, self._many = lag, at, 1 if alone else 0
        elif alone:
            self._many += 1
            if at - self._since >= self.SURE_S and self._many >= self.FITS:
                self.again, self.began, self._fits = True, self._back_to(self._since, lag), at
                return True
        if self._held is None:
            self._held = np.zeros((len(self._when), len(now)), np.int16)
        self._held[self._count % len(self._when)], self._when[self._count % len(self._when)] = now, at
        self._count += 1
        return False

    def _back_to(self, since: float, lag: float) -> float:
        """From when on it was the same as so long before. The stretch may have begun with an empty road, which proved nothing."""
        held = min(self._count, len(self._when))
        assert self._held is not None
        when, rows, back = self._when[:held], self._held[:held], since
        for n in sorted(np.flatnonzero(when < since), key=lambda n: -when[n]):
            before = when[n] - lag
            if before < when.min() - 0.3 or back - when[n] > 1.0:
                break
            twin = int(np.abs(when - before).argmin())
            if (np.abs(rows[n] - rows[twin]) > 14).mean() < 0.02:
                back = float(when[n])
        return back

    def _lag_of(self, now: np.ndarray, at: float) -> tuple[float, bool]:
        """How long ago it looked just like this, or 0, and whether that is the one time it did."""
        held = min(self._count, len(self._when))
        when = self._when[:held]
        if self._held is None or at - when.min() < self.AT_LEAST:
            return 0.0, False
        off = np.abs(self._held[:held] - now)
        far = (off > 14).mean(1) + off.mean(1) / 255.0
        usual = float(np.median(far))
        far = np.where(at - when >= self.AT_LEAST, far, 9.0)
        best = int(far.argmin())
        if usual <= 0.004 or far[best] >= 0.45 * usual:
            return 0.0, False
        others = far[(np.abs(when - when[best]) > 1.0) & (far < 9.0)]
        return at - float(when[best]), not len(others) or float(far[best]) < 0.6 * float(others.min())


def _another_scene(before: np.ndarray, after: np.ndarray) -> bool:
    """A cut: the light and dark of the picture are spread quite differently, in every quarter of it."""
    import cv2
    height, width = after.shape
    same = []
    for top in (0, height // 2):
        for left in (0, width // 2):
            a, b = (cv2.calcHist([p[top:top + height // 2, left:left + width // 2]], [0], None, [32], [0, 256]) for p in (before, after))
            same.append(cv2.compareHist(a, b, cv2.HISTCMP_CORREL))
    return float(np.mean(same)) < 0.35


# -- which one is meant ------------------------------------------------------------------------------------------------
KINDS = {"car": {"car", "auto", "automobile", "vehicle", "sedan", "suv", "taxi", "cab", "coupe", "hatchback"}, "truck": {"truck", "lorry", "vehicle", "van", "pickup"},
         "bus": {"bus", "coach", "vehicle"}, "person": {"person", "man", "woman", "guy", "lady", "pedestrian", "runner", "player", "rider", "someone", "somebody", "kid", "child", "boy", "girl"},
         "motorcycle": {"motorcycle", "motorbike", "bike"}, "bicycle": {"bicycle", "bike", "cycle"}, "airplane": {"airplane", "aeroplane", "plane", "jet", "aircraft"},
         "television": {"television", "tv", "screen"}, "cell phone": {"phone", "cell phone", "mobile"}, "couch": {"couch", "sofa"},
         "sports ball": FLIES["sports ball"], "frisbee": FLIES["frisbee"],
         # Whatever kind of boat she takes it for, "the boat" means it.
         **{name: {name, "boat", "ship", "vessel", "watercraft"} for name in ("boat", "gondola", "canoe", "kayak", "ferry", "barge", "ship", "sailboat", "speedboat", "yacht", "watercraft", "rowboat", "motorboat", "houseboat")},
         "van": {"van", "vehicle", "minivan"}, "taxi": {"taxi", "cab", "car", "vehicle"}, "tram": {"tram", "streetcar", "trolley", "train"}}
COLOURS = {"white": "white", "black": "black", "dark": "black", "grey": "grey", "gray": "grey", "silver": "grey", "red": "red", "blue": "blue", "green": "green", "yellow": "yellow",
           "orange": "orange", "brown": "brown", "purple": "purple", "pink": "pink"}
NEAR = {"white": {"grey"}, "grey": {"white", "black"}, "black": {"grey", "blue"}, "orange": {"red", "yellow", "brown"}, "red": {"orange", "pink"}, "brown": {"orange", "red"}}


def own_label(text: str) -> bool:
    """One of the labels she draws beside what she follows: a number, perhaps a colour, and what she takes the thing for.
    Read back off the screen it is no lettering of the picture."""
    from .nets import _COMMON
    found = re.fullmatch(r"\W*(?:\[\s*\w{2,4}\s*\]\s*)?\d{1,3}\s+((?:[a-z]+\s?){1,3})\W*", text.lower().strip())
    if not found:
        return False
    names = {word for name in _COMMON for word in name.lower().split()} | set(KINDS) | set(COLOURS)
    return all(word in names or word.rstrip("s") in names for word in found[1].split())


def is_one(words: str) -> bool:
    """Whether the words can be about a thing in a video at all: "follow up on the mail" is not."""
    from .nets import _COMMON
    said = words.lower().replace("-", " ")
    names = {name.lower() for name in _COMMON}.union(*KINDS.values()) | set(COLOURS) | {"one", "it", "that", "this", "thing", "object"}
    return bool(re.search(r"\d", said)) or any(re.search(rf"\b{re.escape(name)}s?\b", said) for name in names)


def fits(words: str, name: str) -> bool:
    """Whether a thing of this name can be what was asked for: "a white horse" and Horse."""
    plain = " ".join(words.lower().replace("-", " ").split())
    singular = {word[:-1] if word.endswith("s") and not word.endswith("ss") else word for word in plain.split()} | set(plain.split())
    return any(one in singular or " " in one and one in plain for one in KINDS.get(name.lower(), {name.lower()}))


def meant(words: str, tracks: Sequence[Track], width: float, at: Optional[tuple[float, float]] = None) -> Optional[Track]:
    """Which of these "the white car on the left" is. ``at`` is where the pointer is, for "that one"."""
    said = words.lower().replace("-", " ").split()
    if (number := next((int(word.strip("#")) for word in said if word.strip("#").isdigit()), None)) is not None:
        return next((track for track in tracks if track.number == number), None)
    colour = next((COLOURS[word] for word in said if word in COLOURS), "")
    singular = {word[:-1] if word.endswith("s") and not word.endswith("ss") else word for word in said} | set(said)
    those = [track for track in tracks if fits(words, track.name)]
    if not those:
        if singular - {"that", "this", "it", "one", "thing", "the", "object", "left", "right", "on", "in", "middle", "nearest", "closest", "biggest", "largest", "front", "of", "us"} - set(COLOURS):
            return None                                     # something else was named, and it is not there
        those = list(tracks)
    if colour:
        those = [track for track in those if track.colour == colour] or [track for track in those if track.colour in NEAR.get(colour, set())]
    if not those:
        return None
    if at is not None and singular & {"that", "this", "it"} and not colour:
        under = [track for track in those if track.box[0] <= at[0] <= track.box[0] + track.box[2] and track.box[1] <= at[1] <= track.box[1] + track.box[3]]
        if under:
            return min(under, key=lambda track: track.box[2] * track.box[3])
    if "left" in singular:
        return min(those, key=lambda track: track.middle[0])
    if "right" in singular:
        return max(those, key=lambda track: track.middle[0])
    if "middle" in singular:
        return min(those, key=lambda track: abs(track.middle[0] - width / 2))
    return max(those, key=lambda track: track.box[2] * track.box[3])
