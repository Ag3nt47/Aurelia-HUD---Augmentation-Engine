"""Where a storyline's windows go: beside the thing they are about, never on top of it or each other.

Plain rectangles ``(x, y, w, h)`` in screen pixels, so it can be checked without a display.
"""

from __future__ import annotations

Rect = tuple[int, int, int, int]
GAP = 28
MARGIN = 16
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


def place(screen: Rect, anchor: tuple[int, int], windows: list[tuple[str, str, tuple[int, int]]],
          taken: list[Rect] | None = None) -> dict[str, Rect]:
    """Puts each ``(id, slot, size)`` on ``screen`` around ``anchor``, clear of ``taken``.

    A window that cannot be kept clear of the others (a small screen, many windows) is still
    placed, cascaded, so nothing is ever left off the screen.
    """
    ax = max(screen[0] + MARGIN, min(int(anchor[0]), screen[0] + screen[2] - MARGIN))
    ay = max(screen[1] + MARGIN, min(int(anchor[1]), screen[1] + screen[3] - MARGIN))
    used = list(taken or [])
    placed: dict[str, Rect] = {}
    for index, (window_id, slot, size) in enumerate(windows):
        size = (min(size[0], screen[2] - 2 * MARGIN), min(size[1], screen[3] - 2 * MARGIN))
        chosen = None
        for candidate in _candidates(slot, size, (ax, ay), screen):
            rect = _clamp(candidate, screen)
            if not any(_overlaps(rect, other) for other in used):
                chosen = rect
                break
        if chosen is None:
            chosen = _clamp((screen[0] + MARGIN + 28 * index, screen[1] + MARGIN + 28 * index, *size), screen)
        placed[window_id] = chosen
        used.append(chosen)
    return placed
