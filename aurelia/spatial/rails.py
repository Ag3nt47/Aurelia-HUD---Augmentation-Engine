"""Where Aurelia's windows stand: in a tidy column down the left edge of the screen and one down the right.

The middle belongs to what the person looks at, and nothing is ever put there. All windows of a column have one
width and stand one below the other. When a column is full, the least important are rolled up to their title, and
only when even the titles find no room is one left out. A window keeps its side for as long as it is there.

Plain rectangles ``(x, y, w, h)`` in screen pixels, so it can be checked without a display.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Hashable, Iterable, Optional

Rect = tuple[int, int, int, int]
EDGE, GAP = 14, 10
TITLE = 30                      # how tall a window is that is rolled up
NARROW, WIDE, SHARE = 280, 470, 0.25        # a column is a quarter of the screen, within these
SLIM = 340                      # as narrow as it gets to leave free what is looked at, on a screen that is wide enough


@dataclass(frozen=True)
class Piece:
    key: Hashable
    height: int
    side: str = ""              # "left" or "right" when it stands there already
    wish: str = ""              # the side it asks for
    rank: tuple = ()            # what is rolled up first: the lowest
    held: bool = False          # the person opened it or is reading it: the last to be rolled up


@dataclass(frozen=True)
class Spot:
    rect: Rect
    side: str
    rolled: bool = False


def width(screen: Rect) -> int:
    return max(min(NARROW, screen[2] // 2 - 2 * EDGE), min(WIDE, round(screen[2] * SHARE)))


def fitting(screen: Rect, subject: Iterable[tuple[Rect, float]]) -> int:
    """How wide a column may be beside what is looked at: narrower where that keeps it off the picture."""
    wide = width(screen)
    if wide <= SLIM:
        return wide
    boxes = [box for box, matters in subject if matters <= 1 and box[2] > 0]
    if not boxes:
        return wide
    x, _, w, _ = max(boxes, key=lambda box: box[2] * box[3])
    beside = [room - EDGE - GAP for room in (x - screen[0], screen[0] + screen[2] - x - w)]
    return min([wide, *(room for room in beside if room >= SLIM)]) if any(room >= SLIM for room in beside) else SLIM


def strip(screen: Rect, side: str, wide: int = 0) -> Rect:
    x, y, w, h = screen
    wide = wide or width(screen)
    return (x + EDGE if side == "left" else x + w - EDGE - wide, y + EDGE, wide, h - 2 * EDGE)


def shared(a: Rect, b: Rect) -> int:
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _free(column: Rect, keep: Iterable[Rect]) -> list[tuple[int, int]]:
    """The stretches of a column that nothing stands in, from the top down."""
    left, top, wide, tall = column
    free = [(top, top + tall)]
    for x, y, w, h in keep:
        if w <= 0 or h <= 0 or x >= left + wide or x + w <= left:
            continue
        free = [(a, b) for one in free for a, b in ((one[0], min(one[1], y - GAP)), (max(one[0], y + h + GAP), one[1])) if b - a >= TITLE]
    return free


def _stack(heights: list[int], free: list[tuple[int, int]]) -> Optional[list[int]]:
    """The top of each, one below the other in their order; None when they do not all fit."""
    if not heights:
        return []
    if not free:
        return None
    tops, at, y = [], 0, free[0][0]
    for tall in heights:
        while y + tall > free[at][1]:
            at += 1
            if at == len(free):
                return None
            y = free[at][0]
        tops.append(y)
        y += tall + GAP
    return tops


def arrange(screen: Rect, pieces: list[Piece], keep: Iterable[Rect] = (), subject: Iterable[tuple[Rect, float]] = (), wide: int = 0) -> dict[Hashable, Spot]:
    """A place for each of ``pieces``, which come in the order they stand in. ``keep`` stays free; ``subject`` is what is
    looked at, each with how much it matters: the side that hides less of it is filled first. One that finds no room is missing."""
    keep, subject = list(keep), list(subject)
    columns = {side: strip(screen, side, wide) for side in ("left", "right")}
    free = {side: _free(column, keep) for side, column in columns.items()}
    room = {side: sum(b - a for a, b in stretches) for side, stretches in free.items()}
    hides = {side: sum(matters * shared(column, box) for box, matters in subject) / (column[2] * column[3]) for side, column in columns.items()}
    most = max((b - a for stretches in free.values() for a, b in stretches), default=0)
    pieces = [piece if piece.height <= most else replace(piece, height=max(TITLE, most)) for piece in pieces]
    sides: dict[str, list[Piece]] = {side: [p for p in pieces if p.side == side] for side in columns}
    for piece in pieces:
        if piece.side:
            continue

        def cost(side: str) -> float:
            fits = _stack([p.height for p in sides[side]] + [piece.height], free[side]) is not None
            load = sum(p.height + GAP for p in sides[side]) / max(1, room[side])
            return (0 if fits else 1.5) + 2.0 * hides[side] + 0.6 * load + (0.15 if piece.wish not in ("", side) else 0) + (0 if room[side] else 9)

        sides[min(("right", "left"), key=cost)].append(piece)
    placed: dict[Hashable, Spot] = {}
    order = {piece.key: n for n, piece in enumerate(pieces)}
    matters = lambda piece: (piece.held, piece.rank)        # noqa: E731
    for side, stack in sides.items():
        stack.sort(key=lambda p: order[p.key])
        rolled: set[Hashable] = set()

        def tall() -> list[int]:
            return [TITLE if p.key in rolled else p.height for p in stack]

        tops = _stack(tall(), free[side])
        for piece in sorted(stack, key=matters):
            if tops is not None:
                break
            rolled.add(piece.key)
            tops = _stack(tall(), free[side])
        while tops is None and stack:
            stack.remove(min(stack, key=matters))
            tops = _stack(tall(), free[side])
        # The last one rolled up may have made more room than was needed: who matters most gets it back.
        for piece in sorted((p for p in stack if p.key in rolled), key=matters, reverse=True):
            rolled.discard(piece.key)
            again = _stack(tall(), free[side])
            if again is None:
                rolled.add(piece.key)
            else:
                tops = again
        x, _, wide, _ = columns[side]
        for piece, top, height in zip(stack, tops or [], tall()):
            placed[piece.key] = Spot((x, top, wide, height), side, piece.key in rolled)
    return placed
