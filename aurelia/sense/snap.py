"""Which thing the pointer means.

Several finders each offer what they see near the pointer: the accessibility tree offers buttons,
fields and windows, text offers words and lines, and the picture offers shapes nothing else can
name. This merges them into a ladder, from the smallest thing under the pointer to the window
around it, picks the rung that is meant, and holds on to it so the reticle does not flicker.

Everything here is plain geometry on plain data: no screen, no drawing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

Rect = tuple[float, float, float, float]  # left, top, width, height, in desktop pixels

#: What kinds of thing there are, and the pull of each: how readily the reticle chooses it.
PULL = {"word": 1.0, "control": 1.15, "field": 1.05, "link": 1.2, "image": 0.9, "line": 0.55, "shape": 0.7,
        "text": 0.45, "panel": 0.3, "window": 0.15}
TAGS = {"word": "TXT", "line": "TXT", "text": "TXT", "link": "URL", "control": "BTN", "field": "FLD", "image": "IMG",
        "shape": "OBJ", "panel": "PNL", "window": "WIN"}
TRUST = {"access": 3, "ocr": 2, "vision": 1}


@dataclass(frozen=True)
class Target:
    kind: str
    rect: Rect
    label: str = ""
    role: str = ""
    source: str = "access"          # access (the app told us) | ocr (read) | vision (a shape in the picture)
    text: str = ""                  # the sentence or paragraph a word sits in, or a control's value
    app: str = ""
    window: str = ""
    path: tuple[str, ...] = ()      # what it is inside, outermost first
    pid: int = 0
    states: tuple[str, ...] = ()
    private: bool = False
    #: The rect is the element's own, not clipped or guessed. Only such a target is ever clicked by name.
    exact: bool = True
    extra: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def tag(self) -> str:
        return "PRIVATE" if self.private else TAGS.get(self.kind, "OBJ")

    @property
    def centre(self) -> tuple[float, float]:
        x, y, w, h = self.rect
        return x + w / 2, y + h / 2

    @property
    def area(self) -> float:
        return max(0.0, self.rect[2]) * max(0.0, self.rect[3])

    def key(self) -> tuple:
        """Two sightings of one thing share a key, though its box moved by a pixel or two."""
        x, y, w, h = self.rect
        return (self.kind, self.label[:80], self.pid, round(x / 4), round(y / 4), round(w / 6), round(h / 6))


def distance(rect: Rect, x: float, y: float) -> float:
    """How far a point is from a box: 0 inside it."""
    left, top, width, height = rect
    return math.hypot(max(left - x, 0, x - left - width), max(top - y, 0, y - top - height))


def overlap(a: Rect, b: Rect) -> float:
    """Shared area over total area, 0 to 1."""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / (a[2] * a[3] + b[2] * b[3] - shared)


#: A picture as large as the window it is in is still a picture.
PICTURE_IN = ({"image", "window"}, {"image", "panel"})


@dataclass(frozen=True)
class Tuning:
    reach: float = 26.0        # how near the pointer must come for a thing to be considered, in pixels
    release: float = 14.0      # how far past the edge the pointer goes before a held thing lets go
    margin: float = 1.25       # how much better another thing must be to take over from the held one
    dwell_ms: int = 90         # resting this long locks on
    smallest: float = 5.0


STILL = 5.0                    # a pointer that went no further than this, in pixels, is at rest


def merge(targets: Iterable[Target]) -> list[Target]:
    """One entry for each thing, when two finders saw the same one. The finder that knows most
    keeps the box; a name it lacks is taken from the other."""
    kept: list[Target] = []
    for target in sorted(targets, key=lambda t: -TRUST.get(t.source, 0)):
        for index, other in enumerate(kept):
            same = overlap(target.rect, other.rect) > 0.72 and not {target.kind, other.kind} in PICTURE_IN
            if same and (target.source != other.source or target.kind == other.kind):
                if not other.label and target.label and target.kind != "shape":      # "circle" is no name for a button
                    kept[index] = replace(other, label=target.label, text=other.text or target.text)
                break
        else:
            kept.append(target)
    return kept


def score(target: Target, x: float, y: float, tuning: Tuning = Tuning()) -> float:
    """How strongly a thing pulls the reticle: near beats far, and small and specific beats big."""
    gap = distance(target.rect, x, y)
    if gap > tuning.reach or min(target.rect[2], target.rect[3]) < tuning.smallest:
        return 0.0
    nearness = 1.0 - gap / (tuning.reach + 1)
    # A box the size of a button scores 1; one the size of the screen scores near 0.2.
    compact = 1.0 / (1.0 + math.log10(1.0 + target.area / 9000.0))
    inside = 1.0 if gap == 0 else 0.55
    # A document or a list as large as the window is a place where things are, not a thing.
    pull = PULL["panel"] if target.area > 400_000 and target.kind in ("field", "control", "text", "line") else PULL.get(target.kind, 0.4)
    if target.extra.get("boxed"):       # in a box of text: on a word it is the word, between the words it is the box
        pull *= 0.4 if target.kind == "line" else 1.0 if gap <= 3 else 0.3
    return pull * nearness * inside * compact * (0.75 + 0.08 * TRUST.get(target.source, 0))


def ladder(targets: Iterable[Target], x: float, y: float) -> list[Target]:
    """What is under the point, smallest first: word, line, control, panel, window."""
    under = [t for t in merge(targets) if distance(t.rect, x, y) == 0]
    rungs: list[Target] = []
    for target in sorted(under, key=lambda t: (t.area, -TRUST.get(t.source, 0))):
        if not rungs or overlap(target.rect, rungs[-1].rect) < 0.9:
            rungs.append(target)
        elif {target.kind, rungs[-1].kind} in PICTURE_IN:
            rungs.append(target)
        elif target.label and not rungs[-1].label and target.kind != "shape":
            rungs[-1] = target  # the same place, by a name
    return rungs


class Snapper:
    """Holds the reticle on one thing until another is clearly meant.

    ``see`` takes what the finders offer and says what is meant now. ``widen`` and ``narrow`` climb
    and descend the ladder, so a person can go from a word to its paragraph to its window."""

    def __init__(self, tuning: Tuning = Tuning()) -> None:
        self.tuning = tuning
        self.current: Optional[Target] = None
        self.locked = False          # rested on long enough to be read closely
        self.pinned = False          # held by hand: only a hand lets it go
        self.rungs: list[Target] = []
        self._since = 0.0
        self._climb = 0
        self._from = (0.0, 0.0)
        self._locked_at = (0.0, 0.0)                # where the pointer was when it locked on
        self.here_since: Optional[float] = None     # when the pointer came to where it is: it has been on what is there since then

    def see(self, targets: Iterable[Target], x: float, y: float, now_ms: float) -> Optional[Target]:
        if self.pinned:
            return self.current
        self._where(x, y)
        tuning = self.tuning
        found = merge(targets)
        self.rungs = ladder(found, x, y)
        if self._climb and self.rungs:
            if math.hypot(x - self._from[0], y - self._from[1]) <= tuning.reach:
                return self._take(self.rungs[min(self._climb, len(self.rungs) - 1)], now_ms)
            self._climb = 0
        best = max(found, key=lambda t: score(t, x, y, tuning), default=None)
        best_score = score(best, x, y, tuning) if best else 0.0
        held = self._still_there(found)
        if held is not None and distance(held.rect, x, y) <= tuning.release:
            # Judged as if the pointer were on it still, so drifting over the edge does not drop it.
            hx = min(max(x, held.rect[0]), held.rect[0] + held.rect[2])
            hy = min(max(y, held.rect[1]), held.rect[1] + held.rect[3])
            on_other = best is not None and best.key() != held.key() and distance(best.rect, x, y) == 0
            still_on = distance(held.rect, x, y) == 0
            if on_other and still_on and self.locked and held.kind == "image" and "detail" not in best.extra and math.dist(self._locked_at, (x, y)) <= STILL:
                on_other = False            # a pointer at rest on a picture means the picture, whatever outline turns up in it later
            if not (on_other and (not still_on or best_score > score(held, hx, hy, tuning) * tuning.margin)):
                return self._take(held, now_ms)
        return self._take(best if best_score > 0 else None, now_ms)

    def hold(self, target: Target, targets: Iterable[Target], x: float, y: float, now_ms: float) -> Optional[Target]:
        """Takes what the keyboard is on. It is meant already, so it need not be rested on."""
        if self.pinned:
            return self.current
        if self._climb and math.hypot(x - self._from[0], y - self._from[1]) <= self.tuning.reach:
            return self.see(targets, x, y, now_ms)
        self._climb = 0
        self.rungs = ladder([target, *targets], x, y)
        self._take(target, now_ms)
        self.locked = True
        return target

    def held_ms(self, now_ms: float) -> float:
        """How long ago the current thing was taken; endless when there is none."""
        return now_ms - self._since if self.current is not None else math.inf

    def _still_there(self, found: list[Target]) -> Optional[Target]:
        """The held thing as it is now. Gone from the screen means gone from the reticle."""
        if self.current is None:
            return None
        key = self.current.key()
        exact = next((t for t in found if t.key() == key), None)
        return exact or next((t for t in found if t.kind == self.current.kind and t.label == self.current.label
                              and overlap(t.rect, self.current.rect) > 0.5), None)

    def _take(self, target: Optional[Target], now_ms: float) -> Optional[Target]:
        same = target is not None and self.current is not None and (
            target.key() == self.current.key() or (target.label == self.current.label and overlap(target.rect, self.current.rect) > 0.5))
        if not same:
            # On it since the pointer stopped here, not only since it was first looked at: a slow look does not make the lock late.
            self._since = now_ms if self.here_since is None else min(now_ms, max(self.here_since, now_ms - self.tuning.dwell_ms + 30))
            self.locked = False
        self.current = target
        if target is not None and now_ms - self._since >= self.tuning.dwell_ms:
            self.locked = True
        return target

    def _where(self, x: float, y: float) -> None:
        if not self.locked:
            self._locked_at = (x, y)

    def climb(self, by: int, x: float, y: float, now_ms: float) -> Optional[Target]:
        """Up (1) to what the thing is inside, or down (-1) again."""
        if not self.rungs:
            return self.current
        if not self._climb and self.current is not None:
            keys = [rung.key() for rung in self.rungs]
            self._climb = keys.index(self.current.key()) if self.current.key() in keys else 0
        self._climb = max(0, min(len(self.rungs) - 1, self._climb + by))
        self._from = (x, y)
        return self._take(self.rungs[self._climb], now_ms)

    def pin(self, on: bool = True) -> None:
        self.pinned = on and self.current is not None
        self.locked = self.locked or self.pinned

    def clear(self) -> None:
        self.current, self.locked, self.pinned, self.rungs, self._climb = None, False, False, [], 0
