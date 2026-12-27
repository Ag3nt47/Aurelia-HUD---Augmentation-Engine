"""Follows what flies: a ball, a frisbee, a bird. It is a few blurred pixels, too little for a finder to know in most
pictures, but nothing else moves as it does.

What the camera does is taken away first. Of what still moves, the small loose pieces are kept, and joined
from picture to picture where they lie on one smooth path. A hand swings back and a leaf trembles: neither gets
far. The few that might be it are put side by side, enlarged, for the finder to say which one is a ball: in the
whole picture it would not see it. Where the thing does not stand out for a moment, it is looked for by its looks where it should be by then.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from itertools import count
from typing import Optional, Sequence

import numpy as np

Place = tuple[float, float, float, float]
WIDE = 640
#: What it may be called by the finder, and by whoever asks for it.
FLIES = {"frisbee": {"frisbee", "disc", "disk"}, "sports ball": {"ball", "football", "soccer ball", "basketball", "tennis ball", "baseball", "volleyball", "golf ball", "puck", "shuttlecock"}}
#: How long it may be out of sight, in seconds.
GAP_S = 0.45
#: Where the finder is slow and somebody speaks of a ball: how well a thing must fly, and stand out, to be taken for it.
LEAST, CLEAR = 0.6, 0.25


@dataclass
class Path:
    number: int
    points: deque = field(default_factory=lambda: deque(maxlen=40))     # (when, x, y, side), all as seen in the newest picture
    where: deque = field(default_factory=lambda: deque(maxlen=5))       # (when, x, y) as it was on the screen, the camera's turning included
    colour: Optional[np.ndarray] = None
    patch: Optional[np.ndarray] = None
    seen: int = 0                       # how often it stood out by its motion
    known: float = 0.0                  # what the finder said for it
    name: str = ""
    size: float = 8.0
    at: float = 0.0
    clear: float = 0.0                  # how much it stands out from what is around it: a ball does, a tuft of grass does not
    held: int = 0                       # how many pictures running it was only found by its looks
    missed: int = 0                     # how many close looks running did not know it
    asked: int = 0                      # how often the finder had a close look at it
    then: Optional[tuple[np.ndarray, float]] = None     # its colour and size in the picture that the finder looks at now

    def ahead(self, at: float) -> tuple[float, float]:
        """Where it is by then, going on as it went."""
        late = [p for p in self.points][-6:]
        t, x, y = (np.array([p[n] for p in late]) for n in range(3))
        if len(late) < 2 or t[-1] - t[0] <= 0:
            return float(x[-1]), float(y[-1])
        bend = 2 if len(late) >= 5 else 1
        weight = np.linspace(0.5, 1.0, len(late))
        gone = at - t[-1]
        out = []
        for v in (x, y):
            fit = np.polyfit(t - t[-1], v, bend, w=weight)
            out.append(float(np.polyval(fit, gone)))
        return out[0], out[1]

    def on_screen(self, at: float) -> Optional[tuple[float, float]]:
        """The same, as the screen shows it: a camera that goes along keeps it in one place."""
        late = list(self.where)[-3:]
        if len(late) < 3 or late[-1][0] <= late[0][0]:
            return None
        gone = (at - late[-1][0]) / (late[-1][0] - late[0][0])
        return late[-1][1] + (late[-1][1] - late[0][1]) * gone, late[-1][2] + (late[-1][2] - late[0][2]) * gone

    @property
    def speed(self) -> float:
        late = list(self.points)[-4:]
        took = late[-1][0] - late[0][0]
        return 0.0 if took <= 0 else float(np.hypot(late[-1][1] - late[0][1], late[-1][2] - late[0][2]) / took)

    @property
    def flight(self) -> float:
        """From 0 to 1 and more, how much this is something that flies: far for its size, fast, and on a smooth path."""
        if len(self.points) < 5:
            return 0.0
        t, x, y = (np.array([p[n] for p in list(self.points)[-14:]]) for n in range(3))
        far = float(np.hypot(x.max() - x.min(), y.max() - y.min()))
        steps = np.hypot(np.diff(x), np.diff(y))
        went = float(steps.sum())
        off = 0.0
        for v in (x, y):
            off += float(np.mean((np.polyval(np.polyfit(t - t[0], v, 2), t - t[0]) - v) ** 2))
        rough = np.sqrt(off) / max(2.0, float(np.median(steps)))
        if far < max(14.0, 2.0 * self.size) or far < 0.55 * went or rough > 0.7:
            return 0.0
        return min(1.0, far / (min(8 * self.size, 100 + 2 * self.size) + 40)) * (1 - rough) * min(1.0, self.seen / 6)

    @property
    def sure(self) -> float:
        """That it is what was looked for: what the finder said, and how it flies."""
        return self.known + 0.4 * self.flight - 0.08 * max(0, self.asked - 3 if self.known < 0.3 else 0)


class Flights:
    """Give it every picture with ``next``. ``best`` is what flies there now, in the measure of the picture."""

    def __init__(self) -> None:
        self.paths: list[Path] = []
        self.kept: Optional[int] = None         # the one that is locked on to
        self.picture: Optional[np.ndarray] = None       # the newest, which ``closer`` cuts from
        self.looks: list[tuple[np.ndarray, float]] = []         # colour and size of what was surely the ball: the next throw is known by it
        self.seen_at = -1e9                     # when the finder last saw it for certain
        self.asked_for = False                  # somebody says that there is a ball
        self.patience = 6.0                     # so long after that a thing that flies and looks like it is taken for it
        self._gone: list[Path] = []             # what flew a moment ago: a slow finder speaks of it when it is over
        self._before: list[tuple[float, list]] = []             # the loose pieces of the two pictures before, as seen from here
        self._last: deque = deque(maxlen=2)     # (grey, colour), the pictures before
        self._numbers = count(1)
        self._scale = 1.0
        self.at = 0.0

    def clear(self) -> None:
        self.paths, self.kept, self._before, self._gone = [], None, [], []
        self._last.clear()

    # -- every picture
    def next(self, picture: np.ndarray, at: float, still: Sequence[Place] = ()) -> None:
        """``still`` are the boxes of people and other large things: an arm or a leg in one is no ball."""
        import cv2
        height, width = picture.shape[:2]
        self.picture = picture
        self._scale = min(1.0, WIDE / max(height, width))
        colour = cv2.resize(picture, None, fx=self._scale, fy=self._scale, interpolation=cv2.INTER_AREA) if self._scale < 1 else picture[..., :3].copy()
        grey = cv2.GaussianBlur(cv2.cvtColor(colour, cv2.COLOR_BGR2GRAY), (3, 3), 0)
        if self._last and self._last[-1][0].shape != grey.shape:
            self.clear()
        if not self._last:
            self._last.append((grey, np.eye(3)))
            self.at = at
            return
        if at - self.at < GAP_S and int((cv2.absdiff(grey, self._last[-1][0]) > 12).sum()) < 4:
            for path in self.paths:
                x, y = path.ahead(at)
                if not (0 <= x < grey.shape[1] and 0 <= y < grey.shape[0]):
                    path.held = 99              # it has flown out of it meanwhile
            return                              # the same picture again, of a video that stutters: between the two nothing moved, and that says nothing
        move = _camera(self._last[-1][0], grey)
        if move is None:                        # another scene
            self.clear()
            self._last.append((grey, np.eye(3)))
            self.at = at
            return
        for path in [*self.paths, *self._gone]: # the way behind it, as it is seen from here
            path.points = deque(((t, *(move @ (x, y, 1.0))[:2], side) for t, x, y, side in path.points), maxlen=40)
        self._before = [(t, [(*(move @ (q[0], q[1], 1.0))[:2], q[2], q[3]) for q in part]) for t, part in self._before]
        loose = self._loose(grey, colour, move)
        inside = [tuple(v * self._scale for v in box) for box in still]
        self._join(loose, colour, grey, at, inside)
        for path in self.paths:
            if path.at == at:
                path.where.append((at, path.points[-1][1], path.points[-1][2]))
        self._last.append((grey, move))
        self.at = at
        there = [p for p in self.paths if at - p.at <= GAP_S * (1.4 if p.number == self.kept else 1)]
        self._gone = [p for p in [*self._gone, *(q for q in self.paths if q not in there and q.flight > 0.3)] if at - p.at < 5.0][-12:]
        self.paths = there

    def _loose(self, grey: np.ndarray, colour: np.ndarray, move: np.ndarray) -> list[tuple[float, float, float, np.ndarray]]:
        """The small pieces that move by themselves: what differs from the picture before, and from the one before that."""
        import cv2
        height, width = grey.shape
        apart, whole = None, np.eye(3)
        for before, onward in ((self._last[-1][0], move), *(((self._last[0][0], move @ self._last[1][1]),) if len(self._last) == 2 else ())):
            whole = onward
            moved = cv2.warpPerspective(before, whole, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            there = cv2.warpPerspective(np.full_like(before, 255), whole, (width, height), flags=cv2.INTER_NEAREST) > 0
            off = cv2.absdiff(grey, moved)
            off[~there] = 0
            apart = off if apart is None else cv2.min(apart, off)
        assert apart is not None
        least = max(16.0, 3.5 * float(np.percentile(apart, 80)))
        mask = cv2.morphologyEx((apart > least).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        number, marks, boxes, middles = cv2.connectedComponentsWithStats(mask, connectivity=8)
        out = []
        order = np.argsort(-boxes[1:, 4])[:160] + 1 if number > 1 else []
        for n in order:
            x, y, w, h, area = (int(v) for v in boxes[n])
            if area < 4 or max(w, h) > 0.14 * width or max(w, h) > 6 * min(w, h) + 4 or area < 0.25 * w * h:
                continue
            piece = marks[y:y + h, x:x + w] == n
            out.append((float(middles[n][0]), float(middles[n][1]), float(np.sqrt(w * h)), colour[y:y + h, x:x + w][piece].mean(axis=0)))
        # A large ball with a pattern falls to pieces: what lies close together is tried as one thing as well.
        near = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        number, marks, boxes, _ = cv2.connectedComponentsWithStats(near, connectivity=8)
        for n in (np.argsort(-boxes[1:, 4])[:40] + 1 if number > 1 else []):
            x, y, w, h, area = (int(v) for v in boxes[n])
            if not 12 <= max(w, h) <= 0.14 * width or max(w, h) > 1.7 * min(w, h) or area < 0.5 * w * h:
                continue
            if any(abs(a - x - w / 2) < 0.12 * w and abs(b - y - h / 2) < 0.12 * h and side > 0.8 * np.sqrt(w * h) for a, b, side, _ in out):
                continue
            piece = marks[y:y + h, x:x + w] == n
            out.append((x + w / 2, y + h / 2, float(np.sqrt(w * h)), colour[y:y + h, x:x + w][piece].mean(axis=0)))
        return out

    def _join(self, loose: list, colour: np.ndarray, grey: np.ndarray, at: float, inside: Sequence[Place]) -> None:
        free = set(range(len(loose)))
        for path in sorted(self.paths, key=lambda p: (p.number != self.kept, -p.known, -p.flight, -len(p.points))):
            x, y = path.ahead(at)
            gone = at - path.at
            step = path.speed * gone
            reach = 4 + 0.5 * path.size + (0.35 if len(path.points) >= 5 else 0.5) * step
            plain = path.clear > 0.35                       # it stood out all the way: what does not is something else
            best, cost = None, 1.0
            shown = path.on_screen(at) if plain and len(path.points) >= 5 else None
            for n in free:
                a, b, side, tone = loose[n]
                off = np.hypot(a - x, b - y) / reach
                if shown:
                    off = min(off, 0.1 + np.hypot(a - shown[0], b - shown[1]) / (4 + 0.7 * path.size))
                if off > 1 or not 0.35 < side / path.size < 2.9:
                    continue
                other = float(np.abs(tone - path.colour).mean()) / 90 if path.colour is not None else 0.0
                if len(path.points) >= 6 and (other > 0.7 or off > 0.6 and any(p <= a <= p + r and q <= b <= q + s for p, q, r, s in inside)):
                    continue                                # it was caught: his shirt is not it
                much = 0.6 * off + 0.4 * min(1.0, other) + 0.15 * abs(np.log(side / path.size))
                if much < cost:
                    best, cost = n, much
            if best is not None:
                free.discard(best)
                a, b, side, tone = loose[best]
                if path.clear > 0.25 and (spot := self._by_colour(path, colour, a, b)):
                    a, b, side = spot                       # what moved is its front or its back: this is all of it
                path.points.append((at, a, b, side))
                path.seen, path.at, path.held = path.seen + 1, at, 0
                path.size = 0.75 * path.size + 0.25 * side
                path.colour = tone if path.colour is None else 0.8 * path.colour + 0.2 * tone
                path.clear = 0.7 * path.clear + 0.3 * _stands_out(colour, a, b, side)
                self._remember(path, grey, a, b)
            elif 0 < x < grey.shape[1] and 0 < y < grey.shape[0] and path.held < (8 if plain else 2) and (found := self._still_there(path, colour, grey, x, y, reach) or shown and self._still_there(path, colour, grey, *shown, 4 + path.size)):
                path.points.append((at, *found, path.size))
                path.at, path.held = at, path.held + 1      # not for long: what lies behind it looks the same for ever
        self._begin([loose[n] for n in free], colour, at, inside)
        self._before = [*self._before[-1:], (at, loose)]

    def _begin(self, loose: list, colour: np.ndarray, at: float, inside: Sequence[Place]) -> None:
        """A path starts from three pictures running, in which one thing of one colour went on at one speed."""
        if len(self._before) < 2 or not loose or not self._before[0][1] or not self._before[1][1]:
            return
        (t0, first), (t1, then) = self._before
        a, b, c = (np.array([[q[0], q[1], q[2], *q[3]] for q in part], np.float32) for part in (first, then, loose))
        way = c[:, None, :2] - b[None, :, :2]                               # from every one then to every one now
        far = np.hypot(way[..., 0], way[..., 1])
        tone = np.abs(c[:, None, 3:] - b[None, :, 3:]).mean(axis=2)
        size = np.maximum(c[:, None, 2], b[None, :, 2]) / np.minimum(c[:, None, 2], b[None, :, 2]).clip(1)
        width = colour.shape[1]
        likely = np.argwhere((far > 2.5) & (far < 0.14 * width) & (tone < 36) & (size < 2.4))
        ratio = (t1 - t0) / max(at - t1, 1e-3)
        found = []
        for n, m in likely[:4000]:
            was = b[m, :2] - way[n, m] * ratio
            off = np.hypot(a[:, 0] - was[0], a[:, 1] - was[1])
            k = int(np.argmin(off + 0.3 * np.abs(a[:, 3:] - b[m, 3:]).mean(axis=1)))
            loosely = 3.0 + 0.28 * far[n, m]
            if off[k] < loosely and np.abs(a[k, 3:] - b[m, 3:]).mean() < 36 and max(a[k, 2], b[m, 2]) < 2.6 * max(1.0, min(a[k, 2], b[m, 2])):
                found.append((off[k] / loosely + tone[n, m] / 36 + 0.4 * np.log(size[n, m]), n, m, k))
        used: set[tuple[int, int]] = set()
        for _, n, m, k in sorted(found):
            if (0, n) in used or (1, m) in used or len(self.paths) >= 60:
                continue
            x, y = c[n, :2]
            if any(p <= x <= p + r and q <= y <= q + s for p, q, r, s in inside):
                continue                        # a hand: only what gets out of there starts a path
            used |= {(0, n), (1, m)}
            points = deque(((t0, *map(float, a[k, :3])), (t1, *map(float, b[m, :3])), (at, *map(float, c[n, :3]))), maxlen=40)
            side = float(np.median([a[k, 2], b[m, 2], c[n, 2]]))
            self.paths.append(Path(next(self._numbers), points, deque(maxlen=5), c[n, 3:].astype(float), None, 3, 0.0, "", side, at, _stands_out(colour, float(x), float(y), side)))

    def _still_there(self, path: Path, colour: np.ndarray, grey: np.ndarray, x: float, y: float, reach: float) -> Optional[tuple[float, float]]:
        if path.clear > 0.35 and (spot := self._by_colour(path, colour, x, y)):
            return spot[:2]
        return self._by_looks(path, grey, x, y, reach)

    @staticmethod
    def _by_colour(path: Path, colour: np.ndarray, x: float, y: float, reach: float = 0.0) -> Optional[tuple[float, float, float]]:
        """The patch of its colour close by: its middle and size. None where much there has that colour."""
        import cv2
        wide = int(max(8, 1.6 * path.size, min(40, reach + path.size)))
        a, b = max(0, int(x) - wide), max(0, int(y) - wide)
        there = colour[b:int(y) + wide + 1, a:int(x) + wide + 1]
        if path.colour is None or min(there.shape[:2], default=0) < 6:
            return None
        like = (np.abs(there.astype(np.int16) - path.colour.astype(np.int16)).mean(axis=2) < 30).astype(np.uint8)
        if not 3 <= like.sum() < 0.35 * like.size:
            return None
        number, _, boxes, middles = cv2.connectedComponentsWithStats(like, connectivity=8)
        best, least = None, max(1.3 * path.size + 3, reach)
        for n in range(1, number):
            side = float(np.sqrt(boxes[n][2] * boxes[n][3]))
            off = float(np.hypot(a + middles[n][0] - x, b + middles[n][1] - y))
            if boxes[n][4] >= 3 and 0.35 < side / path.size < 2.2 and off < least:
                best, least = (float(a + middles[n][0]), float(b + middles[n][1]), side), off
        return best

    @staticmethod
    def _remember(path: Path, grey: np.ndarray, x: float, y: float) -> None:
        half = int(max(4, round(path.size * 0.8)))
        a, b = int(round(x)) - half, int(round(y)) - half
        piece = grey[max(0, b):b + 2 * half + 1, max(0, a):a + 2 * half + 1]
        if piece.shape == (2 * half + 1, 2 * half + 1):
            path.patch = piece.copy()

    @staticmethod
    def _by_looks(path: Path, grey: np.ndarray, x: float, y: float, reach: float) -> Optional[tuple[float, float]]:
        import cv2
        if path.patch is None or path.patch.std() < 6:
            return None
        half, wide = path.patch.shape[0] // 2, int(min(60, reach)) + path.patch.shape[0] // 2 + 1
        a, b = max(0, int(x) - wide), max(0, int(y) - wide)
        there = grey[b:int(y) + wide + 1, a:int(x) + wide + 1]
        if min(there.shape[:2], default=0) <= 2 * half + 1:
            return None
        like = cv2.matchTemplate(there, path.patch, cv2.TM_CCOEFF_NORMED)
        _, most, _, spot = cv2.minMaxLoc(like)
        return (a + spot[0] + half, b + spot[1] + half) if most > 0.72 else None

    # -- what the finder says
    def closer(self, most: int = 4) -> tuple[Optional[np.ndarray], list[tuple[Path, float, float, float]]]:
        """The likeliest few, enlarged, in one picture; and which is where in it."""
        import cv2
        now = [p for p in self.paths if p.at == self.at and len(p.points) >= 3]
        now.sort(key=lambda p: (p.number != self.kept, p.asked > 2 and p.known < 0.2, -(0.3 + p.flight) * p.clear * min(1.0, p.size / 5)))
        picture = self.picture
        if not now or picture is None:
            return None, []
        height, width = picture.shape[:2]
        half = 320
        sheet = np.zeros((2 * half, 2 * half, 3), np.uint8)
        where = []
        chosen: list[Path] = []
        for path in now:                        # what lies in the same close look is seen in it anyway
            if len(chosen) < most and not any(np.hypot(path.points[-1][1] - one.points[-1][1], path.points[-1][2] - one.points[-1][2]) < 2.5 * max(4.0, min(path.size, one.size)) for one in chosen):
                chosen.append(path)
        for n, path in enumerate(chosen):
            _, x, y, _ = path.points[-1]
            path.then = (path.colour.copy(), path.size) if path.colour is not None else None
            wide = int(min(height, width, max(80, 8 * path.size) / self._scale))
            left = int(min(max(0, x / self._scale - wide / 2), width - wide))
            top = int(min(max(0, y / self._scale - wide / 2), height - wide))
            piece = cv2.resize(picture[top:top + wide, left:left + wide, :3], (half, half), interpolation=cv2.INTER_CUBIC)
            a, b = n % 2 * half, n // 2 * half
            sheet[b:b + half, a:a + half] = piece
            where.append((path, a + (x / self._scale - left) * half / wide, b + (y / self._scale - top) * half / wide, half / wide / self._scale))
        return sheet, where

    def answered(self, where: Sequence[tuple[Path, float, float, float]], seen: Sequence[tuple[str, float, Place]]) -> None:
        """What the finder saw in the picture that ``closer`` made."""
        for path, x, y, much in where:
            path.asked += 1
            path.missed += 1
            path.known *= 0.85
            for name, score, (a, b, w, h) in seen:
                off = np.hypot(a + w / 2 - x, b + h / 2 - y)
                if name.lower() in FLIES and off < max(0.6 * max(w, h), 12) and max(w, h) < 5 * path.size * much and score >= 0.15:
                    path.known = min(2.0, path.known + score)
                    path.name, path.missed = name, 0
                    if score >= 0.3:
                        self.seen_at = self.at
                    if score >= 0.3 and path.then is not None:      # as it was in that picture: since then it may have been lost to something else
                        self.looks = [*self.looks[-5:], path.then]
                    break
            if path.missed >= 3:
                path.known *= 0.5

    def told(self, seen: Sequence[tuple[str, float, Place]], when: Optional[float] = None) -> None:
        """What the finder took for a ball or a frisbee, in the picture of that moment. On a slow computer the throw may be
        over by then: what it looked like is remembered all the same, and the next one is known by it."""
        for name, score, box in seen:
            if name.lower() not in FLIES:
                continue
            x, y, w, h = (v * self._scale for v in box)
            def off(path: Path) -> float:
                part = list(path.points)[-8:] if when is None else [q for q in path.points if abs(q[0] - when) < 0.25]
                return min((float(np.hypot(q[1] - x - w / 2, q[2] - y - h / 2)) for q in part), default=1e9)
            near = min([*self.paths, *(self._gone if when is not None else [])], key=off, default=None)
            if near is not None and off(near) < max(10.0, 1.2 * max(w, h)):
                near.known, near.name = min(2.0, near.known + score), name
                if score >= 0.3:
                    self.seen_at = self.at
                    if near.colour is not None and near.flight > 0.3:
                        self.looks = [*self.looks[-5:], (near.colour.copy(), near.size)]

    # -- what comes of it
    def seen(self, path: Path) -> bool:
        """Whether it was really seen just now, so that its brackets are right to be shown."""
        return self.at - path.at < 0.1 and path.held < 2

    @property
    def best(self) -> Optional[Path]:
        kept = next((p for p in self.paths if p.number == self.kept and p.known > 0.12), None)
        for path in self.paths:
            if path.known <= 0.3 and path.missed < 3 and path.at == self.at and self.at - self.seen_at < self.patience and self._like_before(path):      # long after it, whatever has its colour is not it
                path.known = 0.45
        if self.asked_for and self.patience > 6.0 and (only := self._only_one()) is not None:
            only.known = max(only.known, 0.35)
        most = max((p for p in self.paths if self.at - p.at < 0.2 and p.known > 0.3 and p.flight > 0), key=lambda p: p.sure, default=None)
        if most is not None and most.sure < 0.55:
            most = None
        if kept is not None and (most is None or kept.flight > 0 and kept.missed < 3 and self.seen(kept) or most.sure < kept.sure and self.seen(kept)):
            return kept
        return most

    def _only_one(self) -> Optional[Path]:
        """The one thing that clearly flies, where somebody speaks of a ball and the finder takes more than a second for a look: that is it, until it has looked and says no."""
        now = [(p, p.flight, *self.drift(p)) for p in self.paths if p.at == self.at and p.flight > 0.3 and p.seen >= 6]
        # Of what goes side by side the upper one is it, and the lower its shadow; and pieces of one thing are one thing.
        flying = [(p, much) for p, much, along, _ in now if not any(
            q is not p and abs(along - its) < 0.3 * abs(its) + 20 and
            (q.points[-1][2] < p.points[-1][2] - 0.7 * q.size and abs(q.points[-1][1] - p.points[-1][1]) < 60 or
             np.hypot(q.points[-1][1] - p.points[-1][1], q.points[-1][2] - p.points[-1][2]) < 0.8 * max(p.size, q.size) and (q.size, q.number) > (p.size, p.number)) for q, _, its, _ in now)]
        flying.sort(key=lambda one: -one[1])
        if not flying or len(flying) > 1 and flying[1][1] > 0.6 * flying[0][1]:
            return None
        path, much = flying[0]
        return path if much > LEAST and path.clear > CLEAR and path.missed < 2 else None

    def _like_before(self, path: Path) -> bool:
        """It flies, and looks as the ball did."""
        if path.colour is None or path.clear < 0.2 or path.flight < 0.4 or len(path.points) < 6:
            return False
        return any(np.abs(path.colour - colour).mean() < 24 and 0.5 < path.size / size < 2 for colour, size in self.looks)

    def box(self, path: Path) -> Place:
        _, x, y, side = path.points[-1]
        side = max(path.size, 6.0) * 1.25
        return tuple(float(v / self._scale) for v in (x - side / 2, y - side / 2, side, side))      # type: ignore[return-value]

    def drift(self, path: Path) -> tuple[float, float]:
        """How fast it goes over the screen, in points of the picture a second: to draw it where it is by now."""
        late = list(path.where)[-3:]
        took = late[-1][0] - late[0][0] if late else 0.0
        return (0.0, 0.0) if took <= 0 else ((late[-1][1] - late[0][1]) / took / self._scale, (late[-1][2] - late[0][2]) / took / self._scale)

    def way(self, path: Path, ahead_s: float = 0.4) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """The way it came, and where it goes next."""
        came = [(x / self._scale, y / self._scale) for _, x, y, _ in path.points]
        goes = [tuple(v / self._scale for v in path.ahead(path.at + ahead_s * n / 5)) for n in range(1, 6)] if len(path.points) >= 5 else []
        return came, goes       # type: ignore[return-value]


def _stands_out(colour: np.ndarray, x: float, y: float, side: float) -> float:
    """Its middle against a ring around it, where that ring is even. From 0 to about 1."""
    height, width = colour.shape[:2]
    out = max(5.0, side * 1.3)
    turn = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    across = np.clip(np.round(x + out * np.cos(turn)).astype(int), 0, width - 1)
    down = np.clip(np.round(y + out * np.sin(turn)).astype(int), 0, height - 1)
    ring = colour[down, across].astype(float)
    a, b, half = int(round(x)), int(round(y)), max(1, int(side / 4))
    middle = colour[max(0, b - half):b + half + 1, max(0, a - half):a + half + 1].reshape(-1, 3).mean(axis=0)
    off = np.abs(ring - middle).mean(axis=1)
    return float(min(1.0, max(0.0, np.percentile(off, 20) - 0.5 * ring.mean(axis=1).std()) / 60))


def _camera(before: np.ndarray, now: np.ndarray) -> Optional[np.ndarray]:
    """How the camera moved between two pictures, or None where they show different scenes."""
    import cv2
    bars = np.full_like(before, 255)            # black bars beside the picture never move, whatever the camera does
    dark = before < 14
    kernel = np.ones(13, np.uint8)
    bars[:, cv2.dilate((dark.mean(axis=0) > 0.985).astype(np.uint8), kernel).ravel() > 0] = 0
    bars[cv2.dilate((dark.mean(axis=1) > 0.985).astype(np.uint8), kernel).ravel() > 0] = 0
    points = cv2.goodFeaturesToTrack(before, 200, 0.004, 12, mask=bars)
    if points is None or len(points) < 10:
        return np.eye(3) if cv2.absdiff(before, now).mean() < 12 else None
    there, ok, _ = cv2.calcOpticalFlowPyrLK(before, now, points, None, winSize=(17, 17), maxLevel=3)
    good = ok.ravel() == 1
    if good.sum() < 8:
        return None
    move, held = cv2.estimateAffinePartial2D(points[good], there[good], method=cv2.RANSAC, ransacReprojThreshold=1.5, maxIters=300)
    if move is None or held.mean() < 0.3:
        return None if cv2.absdiff(before, now).mean() > 25 else np.eye(3)
    return np.vstack([move, (0, 0, 1)])


def flies(words: str) -> bool:
    """Whether somebody means a ball or a frisbee."""
    import re
    return bool(re.search(r"\b(?:" + "|".join(sorted({re.escape(name) for names in FLIES.values() for name in names})) + r")s?\b", words.lower()))
