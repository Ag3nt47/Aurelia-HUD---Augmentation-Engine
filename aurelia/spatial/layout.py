"""Where a storyline's windows go: beside the thing they are about, never on top of it or each other.

Plain rectangles ``(x, y, w, h)`` in screen pixels, so it can be checked without a display.
"""

from __future__ import annotations

Rect = tuple[int, int, int, int]
GAP = 28
MARGIN = 16
ROOM = 200           # beside a picture, for what she enlarges out of it
#: Kept clear around the anchor so the windows frame what the person is looking at.
CLEAR = 90

SIZES = {
    "chart_diff": (440, 290),
    "split_diff": (440, 80),
    "entity_card": (320, 122),
    "timeline": (360, 54),
    "map_pin": (380, 300),
    "image_canvas": (400, 320),
    "action_deck": (560, 118),
}
ROW = {"split_diff": 26, "entity_card": 24, "timeline": 40}


def size_for(component: str, rows: int = 0) -> tuple[int, int]:
    """A window's natural size: its component's base plus a line for each row it lists."""
    width, height = SIZES.get(component, (360, 220))
    return width, min(520, height + ROW.get(component, 0) * max(0, rows))


def _lines(text: str, per_line: int) -> int:
    """About how many lines a text takes when wrapped. A guess: the window scrolls when it is short."""
    return sum(max(1, -(-len(part) // per_line)) for part in text.split("\n")) if text else 0


def card_size(component: str, data) -> tuple[int, int] | None:
    """The size a card opens at, from what it holds; None for a component that is not a card.

    A card that holds more than fits keeps this size and scrolls, so none is taller than 520.
    """
    tall = lambda height: min(520, int(height))
    if component == "entity_card":
        values = [str(item.value or "") for item in data.fields]
        if not any(len(value) > 18 for value in values):
            return None
        return 360, tall(108 + 16 * bool(data.subtitle) + sum(24 if len(value) <= 22 else 24 + 16 * min(4, _lines(value, 40)) for value in values))
    if component == "chart":
        return 470, 310
    if component == "table":
        width = max(340, min(760, 80 + 118 * len(data.columns)))
        # A cell too long for its column runs on to more lines (three at most), and its row grows with it.
        each = max(8, int((width - 30) / len(data.columns) / 7.5))
        rows = sum(8 + 16 * max(min(3, -(-len(str(cell)) // each)) for cell in row) for row in data.rows[:40])
        return width, tall(46 + 24 + max(24, rows) + 22)
    if component == "stats":
        across = 1 if len(data.items) == 1 else 2 if len(data.items) in (2, 4) else 3
        rows = -(-len(data.items) // across)
        each = 58 + (12 if any(item.percent is not None for item in data.items) else 0) + (16 if any(item.note for item in data.items) else 0)
        return (220, 380, 540)[across - 1], tall(46 + rows * (each + 8))
    if component == "steps":
        height = sum(28 + 17 * (len(step.title) > 44) + 15 * min(2, _lines(step.command, 60)) + (15 * min(4, _lines(step.output, 60)) + 8 if step.output.strip() else 0)
                     for step in data.steps)
        return 460, tall(48 + height)
    if component == "kanban":
        width = max(360, min(900, 30 + 172 * len(data.columns)))
        deepest = max((sum(50 + 16 * (len(card.title) > 22) + 14 * bool(card.note) for card in column.cards) for column in data.columns), default=0)
        return width, tall(46 + 24 + max(40, deepest) + 12)
    if component == "tree":
        return 440, tall(46 + sum(23 + (15 if node.note else 0) for node in data.nodes) + 8)
    if component == "matrix":
        width = max(340, min(760, 170 + 76 * len(data.columns)))
        return width, tall(46 + 24 + 24 * len(data.rows) + 22)
    if component == "poll":
        height = 24 * _lines(data.question, 52) + sum(30 + 14 * bool(option.note) + 17 * (len(option.label) > 50) for option in data.options)
        return 400, tall(46 + height + 46)
    if component == "form":
        height = (17 * _lines(data.intro, 54) + 6 if data.intro else 0) + sum(
            33 if item.kind == "checkbox" else 87 if item.kind == "textarea" else 51 for item in data.fields)
        return 400, tall(46 + height + 60)
    if component == "diff":
        height = sum(36 + (15 * _lines(change.before, 58) + 4 if change.before else 0) + (15 * _lines(change.after, 58) + 4 if change.after else 0)
                     for change in data.changes)
        return 480, tall(46 + (24 if data.subject else 0) + height + 44)
    if component == "approval":
        height = (18 * _lines(data.action, 50) + 6 + (15 * _lines(data.command, 60) + 14 if data.command else 0)
                  + sum(17 * _lines(detail, 56) + 2 for detail in data.details)
                  + sum(17 * _lines(value, 46) + 5 for value in (data.blast_radius, data.rollback) if value))
        return 460, tall(46 + 24 + height + 8 + 30 + 36)
    if component == "schedule":
        return 520, tall(46 + 20 + 34 * len(data.items) + 22)
    return None


def _overlaps(a: Rect, b: Rect, gap: int = 10) -> bool:
    return a[0] < b[0] + b[2] + gap and b[0] < a[0] + a[2] + gap and a[1] < b[1] + b[3] + gap and b[1] < a[1] + a[3] + gap


def _clamp(rect: Rect, screen: Rect) -> Rect:
    x = max(screen[0] + MARGIN, min(rect[0], screen[0] + screen[2] - rect[2] - MARGIN))
    y = max(screen[1] + MARGIN, min(rect[1], screen[1] + screen[3] - rect[3] - MARGIN))
    return (x, y, rect[2], rect[3])


def _candidates(slot: str, size: tuple[int, int], anchor: tuple[int, int], screen: Rect) -> list[Rect]:
    w, h = size
    ax, ay = anchor
    left = (ax - CLEAR - w, ay - h // 2, w, h)
    right = (ax + CLEAR, ay - h // 2, w, h)
    bottom = (screen[0] + (screen[2] - w) // 2, screen[1] + screen[3] - h - MARGIN - 56, w, h)
    above = (ax - w // 2, ay - CLEAR - h, w, h)
    below = (ax - w // 2, ay + CLEAR, w, h)
    first = {"primary_left": [left, right], "secondary_right": [right, left], "bottom_strip": [bottom, below],
             "float_anchor": [above, below, right, left]}.get(slot, [right, left])
    out = list(first)
    # Then the same places stepped away from the anchor, so a crowded side spills outward.
    for step in range(1, 9):
        for x, y, cw, ch in first:
            out.append((x, y + step * (h + GAP) // 2, cw, ch))
            out.append((x, y - step * (h + GAP) // 2, cw, ch))
    return out


def _free_spot(size: tuple[int, int], wanted: Rect, screen: Rect, used: list[Rect], step: int = 24) -> Rect | None:
    """A place on the screen that touches nothing already there, as near to ``wanted`` as there is."""
    best: tuple[int, Rect] | None = None
    for y in range(screen[1] + MARGIN, screen[1] + screen[3] - size[1] - MARGIN + 1, step):
        for x in range(screen[0] + MARGIN, screen[0] + screen[2] - size[0] - MARGIN + 1, step):
            rect = (x, y, size[0], size[1])
            distance = (x - wanted[0]) ** 2 + (y - wanted[1]) ** 2
            if (best is None or distance < best[0]) and not any(_overlaps(rect, other) for other in used):
                best = (distance, rect)
    return best[1] if best else None


def _least_bad(size: tuple[int, int], wanted: Rect, screen: Rect, used: list[Rect], soft: list[tuple[Rect, float]], step: int = 24) -> Rect | None:
    """A place that touches nothing in ``used`` and covers as little as can be of ``soft``: (box, how much it matters)."""
    best: tuple[float, Rect] | None = None
    for y in range(screen[1] + MARGIN, screen[1] + screen[3] - size[1] - MARGIN + 1, step):
        for x in range(screen[0] + MARGIN, screen[0] + screen[2] - size[0] - MARGIN + 1, step):
            rect = (x, y, size[0], size[1])
            cost = 0.05 * (abs(x - wanted[0]) + abs(y - wanted[1])) * 100
            for (a, b, c, d), matters in soft:
                cost += matters * max(0, min(x + size[0], a + c) - max(x, a)) * max(0, min(y + size[1], b + d) - max(y, b))
            if (best is None or cost < best[0]) and not any(_overlaps(rect, other) for other in used):
                best = (cost, rect)
    return best[1] if best else None


def _columns(screen: Rect, anchor: tuple[int, int], windows: list[tuple[str, str, tuple[int, int]]], taken: list[Rect]) -> dict[str, Rect] | None:
    """Every window in one of two columns, left and right of the anchor, each column stacked and
    centred on it. None when that does not fit the screen or would cover something already open.

    It is how a storyline of large windows (cards) is laid out when placing them one at a time
    has run out of room: one at a time leaves the middle of each side to the first window, and
    two columns use the whole height.
    """
    ax, ay = anchor
    sides: dict[str, list[tuple[str, tuple[int, int]]]] = {"left": [], "right": []}
    tall = {"left": 0, "right": 0}
    for window_id, slot, size in windows:
        # A window that asked for a side gets it; the rest go to whichever column is shorter.
        side = "left" if slot == "primary_left" else "right" if slot == "secondary_right" else min(tall, key=tall.get)
        sides[side].append((window_id, size))
        tall[side] += size[1] + GAP
    placed: dict[str, Rect] = {}
    for side, stack in sides.items():
        total = tall[side] - GAP
        if total > screen[3] - 2 * MARGIN:
            return None
        y = max(screen[1] + MARGIN, min(ay - total // 2, screen[1] + screen[3] - MARGIN - total))
        for window_id, (w, h) in stack:
            # A window too wide for its side is pushed in from the screen's edge, towards the anchor.
            x = max(screen[0] + MARGIN, ax - CLEAR - w) if side == "left" else min(ax + CLEAR, screen[0] + screen[2] - MARGIN - w)
            if x < screen[0] + MARGIN:
                return None
            placed[window_id] = (x, y, w, h)
            y += h + GAP
    rects = list(placed.values())
    if any(_overlaps(rect, other) for rect in rects for other in taken):
        return None
    if any(_overlaps(rect, other) for index, rect in enumerate(rects) for other in rects[index + 1:]):
        return None
    return placed


def place(screen: Rect, anchor: tuple[int, int], windows: list[tuple[str, str, tuple[int, int]]],
          taken: list[Rect] | None = None, soft: list[tuple[Rect, float]] | None = None) -> dict[str, Rect]:
    """Puts each ``(id, slot, size)`` on ``screen`` around ``anchor``, clear of ``taken``, and off ``soft`` as far as it goes.

    A window that cannot be kept clear of the others (a small screen, many windows) is still
    placed, cascaded, so nothing is ever left off the screen.
    """
    ax = max(screen[0] + MARGIN, min(int(anchor[0]), screen[0] + screen[2] - MARGIN))
    ay = max(screen[1] + MARGIN, min(int(anchor[1]), screen[1] + screen[3] - MARGIN))
    used = list(taken or [])
    placed: dict[str, Rect] = {}
    crowded = False
    for index, (window_id, slot, size) in enumerate(windows):
        size = (min(size[0], screen[2] - 2 * MARGIN), min(size[1], screen[3] - 2 * MARGIN))
        chosen = None
        for candidate in _candidates(slot, size, (ax, ay), screen) if not soft else ():
            rect = _clamp(candidate, screen)
            if not any(_overlaps(rect, other) for other in used):
                chosen = rect
                break
        if chosen is None:
            # None of the usual places is clear (cards are large): anywhere that is, nearest to where it was wanted.
            wanted = _clamp(_candidates(slot, size, (ax, ay), screen)[0], screen)
            if soft:            # one below the other, from the top of the broader side of what is to stay free
                x, y, w, h = soft[0][0]
                right = screen[0] + screen[2] - (x + w) >= x - screen[0]
                beside = x + w + ROOM if right else x - ROOM - size[0]
                wanted = _clamp((beside, screen[1], *size), screen)
                chosen = _least_bad(size, wanted, screen, used, soft) or _least_bad(size, wanted, screen, [], [*soft, *((box, 3.0) for box in used)])     # full: over what matters least
            else:
                chosen = _free_spot(size, wanted, screen, used)
        if chosen is None:
            crowded = True
            chosen = _clamp((screen[0] + MARGIN + 28 * index, screen[1] + MARGIN + 28 * index, *size), screen)
        placed[window_id] = chosen
        used.append(chosen)
    if crowded:
        # One at a time ran out of room. Two columns may still hold them all without an overlap.
        return _columns(screen, (ax, ay), windows, list(taken or [])) or placed
    return placed
