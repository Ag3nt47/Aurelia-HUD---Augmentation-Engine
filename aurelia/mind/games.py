"""Helps with a game: what is known about it, where its guides are, and for 2048 the next move, seen from the picture.

For play on one's own. In a match against other people a helper is unfair and most games forbid it, so there is none.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import quote_plus

#: What good players do, in a sentence or two.
TIPS = {
    "2048": ("Keep your largest tile in one corner and never move it out.", "Fill the row beside it in falling order: 256, 128, 64, 32.", "Use three directions only. The fourth is for when nothing else moves."),
    "tetris": ("Keep the stack flat and leave one column free for the long piece.", "Clear four rows at once: it scores far more than four times one.", "Place by the next piece, not only the one that falls."),
    "minesweeper": ("Begin in the middle: it opens more.", "A 1-2-1 along a wall has its mines under the two ones.", "Count what is left when you must guess, and guess where the odds are best."),
    "sudoku": ("Look first at the row, column or box with the most numbers in it.", "Write down candidates. Two cells with the same two candidates rule them out for the rest of the row.",),
    "snake": ("Go back and forth in long rows, so that your tail never closes you in.", "Leave one column free as the way back."),
    "pac-man": ("Each ghost has its own way of chasing. The orange one turns away when it is close.", "Ghosts slow down in the side tunnel. You do not."),
    "solitaire": ("Turn over the hidden cards of the longest column first.", "Do not empty a column unless a king is ready for it."),
    "chess": ("Before each move look at every check, capture and threat, yours and theirs.", "Get your king to safety and your rooks connected before you attack."),
    "wordle": ("Open with a word that has common vowels and an R, S, T, L or N.", "Use the second word to test five new letters."),
    "super mario bros": ("Hold run before a long jump.", "In World 1-2 run over the ceiling at the end to reach the warp pipes."),
}


def known(title: str) -> str:
    """The game a window's title is about, as far as there are tips for it."""
    low = title.lower()
    return next((name for name in TIPS if re.search(rf"\b{re.escape(name)}\b", low)), "")


def guides(name: str) -> list[tuple[str, str]]:
    q = quote_plus(name)
    return [("Walkthrough", f"https://strategywiki.org/w/index.php?search={q}"), ("Cheats and secrets", f"https://gamefaqs.gamespot.com/search?game={q}"),
            ("Watch it being solved", f"https://www.youtube.com/results?search_query={q}+walkthrough")]


# -- 2048 -----------------------------------------------------------------------------------------------------------
#: Red, green, blue of each tile, as the game draws it.
_TILES = {0: (205, 193, 180), 2: (238, 228, 218), 4: (237, 224, 200), 8: (242, 177, 121), 16: (245, 149, 99), 32: (246, 124, 95), 64: (246, 94, 59), 128: (237, 207, 114),
          256: (237, 204, 97), 512: (237, 200, 80), 1024: (237, 197, 63), 2048: (237, 194, 46)}
#: The board and the empty places of the game's looks: the first one, and that of the site since.
_LOOKS = (((187, 173, 160), (205, 193, 180)), ((154, 136, 117), (188, 170, 149)))
Board = tuple[tuple[int, ...], ...]
MOVES = ("left", "up", "right", "down")


def read_2048(picture: Any) -> Optional[tuple[Board, tuple[int, int, int, int]]]:
    """The numbers on the board and where it is in this picture (blue, green, red), or None."""
    return next((found for board, empty in _LOOKS if (found := _read_2048(picture, board, {**_TILES, 0: empty}))), None)


def _read_2048(picture: Any, board: tuple, tiles: dict) -> Optional[tuple[Board, tuple[int, int, int, int]]]:
    import cv2
    import numpy as np
    near = (np.abs(picture.astype(np.int16) - np.array(board[::-1], np.int16)).max(axis=2) <= 9).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(near, connectivity=8)
    best = None
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        if min(w, h) >= 120 and abs(w - h) < 0.06 * max(w, h) and 0.15 * w * h < area < 0.6 * w * h and (best is None or w > best[2]):
            best = x, y, w, h
    if best is None:
        return None
    x, y, side, _ = best
    gap, cell, rows = side * 0.03, side * 0.2125, []
    for row in range(4):
        line = []
        for column in range(4):
            left, top = x + gap + column * (cell + gap), y + gap + row * (cell + gap)
            # The corner of the tile, where no number is.
            patch = picture[round(top + cell * 0.10):round(top + cell * 0.20), round(left + cell * 0.25):round(left + cell * 0.75)].reshape(-1, 3)
            if not len(patch):
                return None
            colour = np.median(patch, axis=0)[::-1]
            far = {value: float(np.abs(colour - np.array(tone)).sum()) for value, tone in tiles.items()}
            value = min(far, key=far.get)
            if far[value] > (40 if tiles[0] == _TILES[0] else 64):
                value = 4096 if colour.max() < 90 else -1
            if value < 0:
                return None                 # it is moving, or it is not this game
            line.append(value)
        rows.append(tuple(line))
    return (tuple(rows), best) if any(map(any, rows)) else None


def _slide(row: tuple[int, ...]) -> tuple[tuple[int, ...], int]:
    out, won, tiles = [], 0, [v for v in row if v]
    while tiles:
        first = tiles.pop(0)
        if tiles and tiles[0] == first:
            tiles.pop(0)
            first *= 2
            won += first
        out.append(first)
    return tuple(out + [0] * (4 - len(out))), won


def move(board: Board, way: str) -> tuple[Board, int]:
    rows = board if way in ("left", "right") else tuple(zip(*board))
    back = way in ("right", "down")
    slid = [_slide(row[::-1] if back else row) for row in rows]
    rows = tuple(row[::-1] if back else row for row, _ in slid)
    return (rows if way in ("left", "right") else tuple(zip(*rows))), sum(won for _, won in slid)


_SNAKE = ((2 ** 15, 2 ** 14, 2 ** 13, 2 ** 12), (2 ** 8, 2 ** 9, 2 ** 10, 2 ** 11), (2 ** 7, 2 ** 6, 2 ** 5, 2 ** 4), (1, 2, 4, 8))
_WAYS = []
for _turned in (_SNAKE, tuple(zip(*_SNAKE))):
    for _flipped in (_turned, _turned[::-1]):
        _WAYS += [tuple(v for row in _flipped for v in row), tuple(v for row in _flipped for v in row[::-1])]


def _worth(board: Board) -> float:
    flat = [v for row in board for v in row]
    return max(sum(a * b for a, b in zip(flat, way)) for way in _WAYS) / 2 ** 12 + 24 * flat.count(0)


def _after(board: Board, depth: int) -> float:
    """What this is worth once the game has added a tile, on average over the likeliest places."""
    free = [(r, c) for r in range(4) for c in range(4) if not board[r][c]]
    if not depth or not free:
        return _worth(board)
    total = 0.0
    for r, c in free[:: max(1, len(free) // 4)][:4]:
        placed = tuple(tuple(2 if (r, c) == (i, j) else v for j, v in enumerate(row)) for i, row in enumerate(board))
        options = [won + _after(after, depth - 1) for after, won in (move(placed, way) for way in MOVES) if after != placed]
        total += max(options, default=-1e6)
    return total / min(4, len(free[:: max(1, len(free) // 4)]))


def best_move(board: Board, depth: int = 2) -> str:
    """left, up, right or down; empty when the game is over."""
    options = {way: won + _after(after, depth) for way in MOVES for after, won in (move(board, way),) if after != board}
    return max(options, key=options.get) if options else ""


def why(board: Board, way: str) -> str:
    after, won = move(board, way)
    most = max(v for row in board for v in row)
    corner = lambda b: most in (b[0][0], b[0][3], b[3][0], b[3][3])
    return f"it joins tiles worth {won}" if won else f"it brings the {most} into the corner" if corner(after) and not corner(board) else f"it keeps the {most} in its corner" if corner(after) else "it leaves the most room"
