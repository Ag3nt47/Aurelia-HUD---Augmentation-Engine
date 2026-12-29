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
    if re.match(r"\s*mines\b", low):        # the puzzle is called so in more than one collection
        return "minesweeper"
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


# -- minesweeper ----------------------------------------------------------------------------------------------------
#: The colours the numbers are usually drawn in, in every version of the game since the first.
_DIGITS = {1: (0, 0, 255), 2: (0, 128, 0), 3: (255, 0, 0), 4: (0, 0, 128), 5: (128, 0, 0), 6: (0, 128, 128), 7: (0, 0, 0), 8: (128, 128, 128)}
CLOSED, FLAG = -1, -2
Field = tuple[tuple[int, ...], ...]


def _lines(dark: Any, least: int) -> list[int]:
    """Where the grid's lines run: the middle of each run of columns that is dark a good part of the way."""
    import numpy as np
    full = np.flatnonzero(dark.mean(axis=0) > 0.3)
    runs = np.split(full, np.flatnonzero(np.diff(full) > 3) + 1) if len(full) else []
    middles = [int(round(run.mean())) for run in runs if len(run)]
    return middles if len(middles) >= least else []


def read_mines(picture: Any) -> Optional[tuple[Field, tuple[int, int, int, int]]]:
    """The field in a picture (blue, green, red): each square closed, flagged, or open with its number.

    It looks for a grid of grey squares, wherever it is and whatever its size, and reads each square by its colours:
    an open square is flat, a closed one has a light edge on the upper left. With it comes the grid's place.
    """
    import numpy as np
    try:
        import cv2
    except ImportError:
        return None
    rgb = np.asarray(picture)[..., 2::-1].astype(np.int16)
    grey = (np.abs(rgb[..., 0] - rgb[..., 1]) < 12) & (np.abs(rgb[..., 1] - rgb[..., 2]) < 12)
    line = (grey & (rgb[..., 0] > 100) & (rgb[..., 0] < 190)).astype(np.uint8)          # the grid's own grey, darker than a square
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(line, np.ones((3, 3), np.uint8)), connectivity=8)
    grids = [stats[n] for n in range(1, count) if stats[n][2] > 100 and stats[n][3] > 100 and stats[n][4] < 0.6 * stats[n][2] * stats[n][3]]       # a lattice is mostly holes
    if not grids:
        return None
    left, top, wide, high, _ = (int(v) for v in max(grids, key=lambda s: s[4]))
    left, top = left + 1, top + 1
    part = line[top:top + high - 2, left:left + wide - 2].astype(bool)
    xs, ys = _lines(part, 4), _lines(part.T, 4)
    if len(xs) < 4 or len(ys) < 4:
        return None
    step = float(np.median(np.diff(xs)))
    slack = max(3.0, 0.09 * step)       # a page shown larger has thicker lines, and squares that differ by more
    if step < 10 or abs(float(np.median(np.diff(ys))) - step) > max(2.0, 0.05 * step) or np.abs(np.diff(xs) - step).max() > slack or np.abs(np.diff(ys) - step).max() > slack:
        return None
    rim, edge = max(5, round(step * 0.125)), max(9, round(step * 0.22))
    if xs[0] > step * 0.6:              # the first line is the field's own edge, or the first square has none on its left
        xs.insert(0, int(xs[0] - step))
    if ys[0] > step * 0.6:
        ys.insert(0, int(ys[0] - step))
    if part.shape[1] - xs[-1] > step * 0.6:
        xs.append(int(xs[-1] + step))
    if part.shape[0] - ys[-1] > step * 0.6:
        ys.append(int(ys[-1] + step))
    field = []
    for y0, y1 in zip(ys, ys[1:]):
        row = []
        for x0, x1 in zip(xs, xs[1:]):
            cell = rgb[top + y0 + rim:top + y1 - rim + 1, left + x0 + rim:left + x1 - rim + 1]
            if cell.size == 0:
                return None
            middle = cell[cell.shape[0] // 6:-(cell.shape[0] // 6) or None, cell.shape[1] // 6:-(cell.shape[1] // 6) or None].reshape(-1, 3)
            coloured = middle[(np.abs(middle[:, 0] - middle[:, 1]) > 60) | (np.abs(middle[:, 1] - middle[:, 2]) > 60)]
            strip = rgb[top + y0 + rim + 3:top + y1 - rim - 3, left + x0:left + x0 + edge].mean(axis=(0, 2))       # a closed square has a light edge on its left
            raised = strip.max() > 244 and float(np.median(middle)) < 242
            if raised:
                red = len(coloured) > 4 and coloured[:, 0].mean() > 170 and coloured[:, 2].mean() < 90
                row.append(FLAG if red else CLOSED)
            elif len(coloured) > 3:
                mean = coloured.mean(axis=0)
                row.append(min((n for n in _DIGITS if n not in (7, 8)), key=lambda n: sum((mean[c] - _DIGITS[n][c]) ** 2 for c in range(3))))
            else:
                dark = middle[middle.sum(axis=1) < 150]
                row.append(7 if len(dark) > max(4, len(middle) // 14) else 0)
        field.append(tuple(row))
    field = tuple(field)
    if not any(v == CLOSED for row in field for v in row) and not any(v > 0 for row in field for v in row):
        return None
    return field, (left + xs[0], top + ys[0], xs[-1] - xs[0], ys[-1] - ys[0])


def _around(field: Field, r: int, c: int) -> list[tuple[int, int]]:
    return [(y, x) for y in range(r - 1, r + 2) for x in range(c - 1, c + 2) if (y, x) != (r, c) and 0 <= y < len(field) and 0 <= x < len(field[0])]


def solve_mines(field: Field) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """The squares that are safe, and the squares that hold a mine, as far as the numbers prove it. Nothing is guessed."""
    mines: set[tuple[int, int]] = {(r, c) for r, row in enumerate(field) for c, v in enumerate(row) if v == FLAG}
    safe: set[tuple[int, int]] = set()
    rules: list[tuple[frozenset, int]] = []
    for r, row in enumerate(field):
        for c, v in enumerate(row):
            if v > 0:
                near = _around(field, r, c)
                closed = frozenset(p for p in near if field[p[0]][p[1]] == CLOSED)
                if closed:
                    rules.append((closed, v - sum(1 for p in near if field[p[0]][p[1]] == FLAG)))
    for _ in range(12):
        before = (len(safe), len(mines))
        now: list[tuple[frozenset, int]] = []
        for cells, count in rules:
            count -= len(cells & mines)
            cells = cells - mines - safe
            if not cells:
                continue
            if count <= 0:
                safe |= cells
            elif count == len(cells):
                mines |= cells
            else:
                now.append((cells, count))
        rules = list(dict.fromkeys(now))
        for a, na in list(rules):            # one rule within another: what is left over holds the rest of the mines
            for b, nb in list(rules):
                if a < b:
                    rest, left_over = b - a, nb - na
                    if left_over == 0:
                        safe |= rest
                    elif left_over == len(rest):
                        mines |= rest
                    elif (rest, left_over) not in rules:
                        rules.append((rest, left_over))
        if before == (len(safe), len(mines)) or len(rules) > 400:
            break
    return safe, {m for m in mines if field[m[0]][m[1]] == CLOSED}


def odds_mines(field: Field, mines_in_all: int = 0) -> Optional[tuple[tuple[int, int], float]]:
    """Where a guess is least bad when nothing is certain: the closed square with the lowest share of mines among its neighbours' counts."""
    worst: dict[tuple[int, int], float] = {}
    for r, row in enumerate(field):
        for c, v in enumerate(row):
            if v > 0:
                near = _around(field, r, c)
                closed = [p for p in near if field[p[0]][p[1]] == CLOSED]
                left = v - sum(1 for p in near if field[p[0]][p[1]] == FLAG)
                for p in closed:
                    worst[p] = max(worst.get(p, 0.0), left / len(closed))
    if not worst:
        return None
    best = min(worst, key=lambda p: (worst[p], p))
    return best, worst[best]


def square(place: tuple[int, int]) -> str:
    """Row and column as one would say them: counted from the top left, beginning at one."""
    return f"row {place[0] + 1}, column {place[1] + 1}"


def advise_mines(field: Field) -> dict[str, str]:
    safe, mines = solve_mines(field)
    closed = sum(v == CLOSED for row in field for v in row)
    rows: dict[str, str] = {}
    if not any(v >= 0 for row in field for v in row):
        return {"Next": "Open a square near the middle: it opens the most.", "Closed": str(closed)}
    if safe:
        first = sorted(safe)
        rows["Safe to open"] = "; ".join(square(p) for p in first[:4]) + (f" and {len(first) - 4} more" if len(first) > 4 else "")
    if mines:
        first = sorted(mines)
        rows["A mine for certain"] = "; ".join(square(p) for p in first[:4]) + (f" and {len(first) - 4} more" if len(first) > 4 else "")
    if not safe:
        guess = odds_mines(field)
        if guess and not mines:
            rows["Nothing is certain"] = f"The least bad guess is {square(guess[0])}: about {round(guess[1] * 100)} in 100 that it is a mine."
        elif guess:
            rows["Next"] = "Mark those, then look again."
    rows["Closed"] = str(closed)
    return rows


# -- by build, and not by name --------------------------------------------------------------------------------------
def plausible_mines(field: Field) -> bool:
    """A lattice of grey squares is a field of mines only if it could be one: closed squares, numbers, and no number
    larger than the closed squares around it."""
    if len(field) < 4 or len(field[0]) < 4 or not any(v == CLOSED for row in field for v in row) or not any(v > 0 for row in field for v in row):
        return False
    return all(v <= sum(1 for p in _around(field, r, c) if field[p[0]][p[1]] < 0) for r, row in enumerate(field) for c, v in enumerate(row) if v > 0)


def seen(picture: Any) -> str:
    """The game a picture shows, told by its build alone: whatever the page is called, and wherever it is played."""
    if picture is None:
        return ""
    if read_2048(picture) is not None:
        return "2048"
    got = read_mines(picture)
    return "minesweeper" if got is not None and plausible_mines(got[0]) else ""


_RULE = re.compile(r"\b(?:try to|the (?:aim|goal|object|objective) (?:is|of)|you (?:win|lose|must|can|have to|need to|score)|to win|click (?:on |in )?(?:a|an|the|any)|(?:left|right)[- ]click|use the (?:arrow|cursor) keys|arrow keys|"
                   r"press (?:the )?\w+ (?:key )?to|drag (?:a|the)|is marked with|(?:each|every) (?:cell|square|tile|row|column|piece)|game (?:is over|ends)|without (?:opening|touching|hitting))\b", re.IGNORECASE)


def rules_in(text: str, most: int = 4) -> list[str]:
    """What a page itself says about how its game is played: the sentences that tell what to do, in its own words."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if 30 <= len(sentence) <= 260 and _RULE.search(sentence) and sentence not in out:
            out.append(sentence)
            if len(out) == most:
                break
    return out
