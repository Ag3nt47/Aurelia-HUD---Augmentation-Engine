"""A and B side by side: one row per thing compared, the difference in its own column."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

ROW = 26
HEAD = 22
CHANGE_WORD = {"added": "added", "removed": "removed", "changed": "changed", "same": "same"}


def change_of(row) -> str:
    if row.change:
        return row.change
    if row.left is None and row.right is not None:
        return "added"
    if row.right is None and row.left is not None:
        return "removed"
    return "same" if row.left == row.right else "changed"


def delta_of(row) -> str:
    """The difference as a signed number when both sides are numbers, else the kind of change."""
    numeric = lambda value: isinstance(value, (int, float)) and not isinstance(value, bool)
    if numeric(row.left) and numeric(row.right):
        gap = row.right - row.left
        return "=" if gap == 0 else f"{'+' if gap > 0 else '−'}{paint.fmt(abs(gap))}"
    word = change_of(row)
    return "=" if word == "same" else CHANGE_WORD[word]


class SplitDiffView(SceneContent):
    def layout(self, area: QRectF) -> None:
        self.columns = [area.left(), area.left() + area.width() * 0.38, area.left() + area.width() * 0.60,
                        area.left() + area.width() * 0.82, area.right()]
        self.regions = {row.key: QRectF(area.left(), area.top() + HEAD + index * ROW, area.width(), ROW)
                        for index, row in enumerate(self.data.rows)}

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens, columns = self.data, self.tokens, self.columns
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        unit = f" ({data.unit})" if data.unit else ""
        painter.setFont(paint.font(tokens, -2, bold=True))
        painter.setPen(dim)
        for index, label in enumerate(("", data.left_label + unit, data.right_label + unit, "Δ")):
            paint.text(painter, QRectF(columns[index] + 6, area.top(), columns[index + 1] - columns[index] - 8, HEAD), label)
        painter.setPen(QPen(paint.color(tokens["grid"]), 1))
        painter.drawLine(area.left(), area.top() + HEAD, area.right(), area.top() + HEAD)
        # The shared axis: a rule between the two sides, the same for every row.
        painter.drawLine(columns[2], area.top() + 4, columns[2], min(area.bottom(), area.top() + HEAD + ROW * len(data.rows)))
        shown = int(len(data.rows) * self.populate + 0.999)
        for index, row in enumerate(data.rows[:shown]):
            rect = self.regions[row.key]
            if rect.bottom() > area.bottom() + 1:
                break
            change = change_of(row)
            tint = {"added": tokens["link"]["same"], "removed": tokens["severity"]["critical"],
                    "changed": tokens["severity"]["warning"]}.get(change)
            if tint:
                painter.fillRect(QRectF(rect.left(), rect.top() + 2, 3, rect.height() - 4), paint.color(tint))
                painter.fillRect(rect.adjusted(3, 2, 0, -2), paint.color(tint, 0.08))
            pen = self.mark_pen(row.key)
            if pen:
                painter.fillRect(rect.adjusted(0, 1, 0, -1), paint.color(tokens["accent"], 0.14))
                paint.brackets(painter, rect.adjusted(1, 2, -1, -2), pen)
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(bright)
            paint.text(painter, QRectF(columns[0] + 8, rect.top(), columns[1] - columns[0] - 10, ROW), row.label)
            painter.setPen(dim if change == "same" else bright)
            paint.text(painter, QRectF(columns[1] + 6, rect.top(), columns[2] - columns[1] - 12, ROW), paint.fmt(row.left))
            painter.setFont(paint.font(tokens, -1, bold=change != "same"))
            paint.text(painter, QRectF(columns[2] + 8, rect.top(), columns[3] - columns[2] - 12, ROW), paint.fmt(row.right))
            painter.setFont(paint.font(tokens, -2, bold=True))
            painter.setPen(paint.color(tint) if tint else dim)
            paint.text(painter, QRectF(columns[3] + 4, rect.top(), columns[4] - columns[3] - 6, ROW), delta_of(row))
