"""How large a storyline's windows want to be, from what they hold. Where they stand is worked out in ``rails``."""

from __future__ import annotations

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
            return 320, tall(108 + 16 * bool(data.subtitle) + 24 * len(values) + 22 * bool(data.tags))
        return 360, tall(108 + 16 * bool(data.subtitle) + 22 * bool(data.tags) + sum(24 if len(value) <= 22 else 24 + 16 * min(4, _lines(value, 40)) for value in values))
    if component == "timeline":             # a long line runs on, up to three
        return 360, tall(54 + sum(max(40, 10 + 16 * min(3, _lines(event.label, 26))) for event in data.events))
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
