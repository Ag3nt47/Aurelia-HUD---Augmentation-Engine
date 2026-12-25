"""A grid of results: one row per thing checked, one column per place it was checked."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from ..schema import label_keys
from . import paint
from .card import CardContent

HEAD = 24
ROW = 24
FOOT = 18
ORDER = ("pass", "fail", "warn", "running", "skip", "none")


def cell_of(cell) -> tuple[str, str]:
    """A cell is a state word, or a state with a few words of its own."""
    return (cell, "") if isinstance(cell, str) else (cell.state, cell.text)


class MatrixView(CardContent):
    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        measure = paint.metrics(tokens, -1)
        self.keys_at = label_keys([row.label for row in data.rows])
        widest = max(measure.horizontalAdvance(row.label) for row in data.rows) + 16
        count = len(data.columns)
        # The row labels get what they need, up to the share that still leaves each column readable.
        self.label = min(widest, max(70.0, area.width() - count * 58.0), area.width() * 0.6)
        self.cell = (area.width() - self.label) / count
        self.totals = {state: 0 for state in ORDER}
        for row in data.rows:
            for cell in row.cells:
                self.totals[cell_of(cell)[0]] += 1
        view = QRectF(area.left(), area.top() + HEAD, area.width(), max(0.0, area.height() - HEAD - FOOT))
        spots = {key: QRectF(0, index * ROW, view.width(), ROW) for index, key in enumerate(self.keys_at) if key is not None}
        self.finish(view, spots, len(data.rows) * ROW)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        painter.setFont(paint.font(tokens, -2, bold=True))
        painter.setPen(dim)
        for index, name in enumerate(data.columns):
            paint.text(painter, QRectF(area.left() + self.label + index * self.cell + 2, area.top(), self.cell - 4, HEAD), name, Qt.AlignmentFlag.AlignCenter)
        painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
        painter.drawLine(area.left(), area.top() + HEAD - 0.5, area.right(), area.top() + HEAD - 0.5)
        self.begin_view(painter)
        shown = int(len(data.rows) * self.populate + 0.999)
        for index, row in enumerate(data.rows[:shown]):
            rect = QRectF(0, index * ROW, self.view.width(), ROW)
            if not self.visible(rect):
                continue
            key = self.keys_at[index]
            lit = key is not None and self.highlight(painter, key, rect)
            painter.setFont(paint.font(tokens, -1, bold=lit))
            painter.setPen(bright)
            paint.text(painter, QRectF(6, rect.top(), self.label - 12, ROW), row.label)
            for column, cell in enumerate(row.cells):
                state, words = cell_of(cell)
                box = QRectF(self.label + column * self.cell + 1, rect.top() + 2, self.cell - 2, ROW - 4)
                tone = paint.state_color(tokens, state)
                if state in ("fail", "warn", "pass", "running"):
                    painter.fillRect(box, paint.color(tone.name(), 0.13))
                # The mark says the state; the cell's own words, or the state's name, follow when there is room.
                label = words or (state if state != "none" else "")
                painter.setFont(paint.font(tokens, -2, bold=bool(words)))
                width = painter.fontMetrics().horizontalAdvance(label)
                room = box.width() - 22
                if not label or room < 22:
                    paint.state_mark(painter, box.center(), state, tone, 4)
                    continue
                width = min(width, room)
                left = box.center().x() - (width + 16) / 2
                paint.state_mark(painter, QPointF(left + 5, box.center().y()), state, tone, 4)
                painter.setPen(bright if state in ("fail", "warn") else paint.color(tokens["text"], 0.8))
                paint.text(painter, QRectF(left + 16, box.top(), width + 1, box.height()), label)
        self.end_view(painter)
        # What the grid adds up to, so a long one can be read without scrolling.
        painter.setFont(paint.font(tokens, -2))
        x = area.left()
        for state in ORDER:
            if not self.totals[state] or state == "none":
                continue
            label = f"{self.totals[state]} {state}"
            width = painter.fontMetrics().horizontalAdvance(label) + 26
            if x + width > area.right():
                break
            paint.state_mark(painter, QPointF(x + 6, area.bottom() - FOOT / 2 + 2), state, paint.state_color(tokens, state), 3.6)
            painter.setPen(dim)
            paint.text(painter, QRectF(x + 15, area.bottom() - FOOT + 2, width - 15, FOOT), label)
            x += width
