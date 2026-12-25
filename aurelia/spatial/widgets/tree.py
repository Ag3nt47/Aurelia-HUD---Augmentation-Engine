"""Work as a tree: each task under the one it belongs to, with who has it and how it stands."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .card import CardContent

ROW = 23
NOTE = 15
INDENT = 16
STATUS = 66


class TreeView(CardContent):
    def layout(self, area: QRectF) -> None:
        self.rows = []
        spots, y = {}, 0.0
        deepest = max(0, int((area.width() - 200) // INDENT))
        for node, depth in self.data.ordered():
            height = ROW + (NOTE if node.note else 0)
            # Deep trees are drawn as if they stopped at a depth that still leaves room for the words.
            self.rows.append((node, min(depth, deepest), QRectF(0, y, area.width(), height)))
            spots[node.id] = self.rows[-1][2]
            y += height
        # For each row, which of the levels above it still have a child to come further down:
        # those are the columns a line runs on through. Worked out from the last row up.
        self.runs: list[set[int]] = []
        open_levels: set[int] = set()
        for _node, depth, _rect in reversed(self.rows):
            open_levels = {level for level in open_levels if level <= depth}
            self.runs.append(set(open_levels))
            open_levels.add(depth)
        self.runs.reverse()
        self.finish(QRectF(area), spots, y)

    def anchor_rect(self, key: str):
        rect = super().anchor_rect(key)
        if rect is None:
            return None
        depth = next((depth for node, depth, _ in self.rows if node.id == key), 0)
        return QRectF(rect.left() + 3 + depth * INDENT, rect.top() + max(0.0, min(ROW, rect.height()) / 2 - 7), 14, min(14.0, rect.height()))

    def draw(self, painter: QPainter, area: QRectF) -> None:
        tokens = self.tokens
        dim, bright, grid = paint.color(tokens["text_dim"]), paint.color(tokens["text"]), QPen(paint.color(tokens["text_dim"], 0.45), 1)
        self.begin_view(painter)
        rows = self.rows[:int(len(self.rows) * self.populate + 0.999)]
        for index, (node, depth, rect) in enumerate(rows):
            if not self.visible(rect):
                continue
            self.highlight(painter, node.id, rect)
            x, middle = 10 + depth * INDENT, rect.top() + ROW / 2
            painter.setPen(grid)
            for level in range(1, depth + 1):
                column = 10 + (level - 1) * INDENT
                more = level in self.runs[index]
                if level == depth:
                    # An elbow from the parent's column to this node; the line carries on down
                    # when the parent has another child further on.
                    painter.drawLine(QPointF(column, rect.top()), QPointF(column, rect.bottom() if more else middle))
                    painter.drawLine(QPointF(column, middle), QPointF(x - 7, middle))
                elif more:
                    painter.drawLine(QPointF(column, rect.top()), QPointF(column, rect.bottom()))
            tone = paint.state_color(tokens, node.status)
            paint.state_mark(painter, QPointF(x, middle), node.status, tone, 4)
            painter.setFont(paint.font(tokens, -3, bold=True))
            painter.setPen(tone)
            paint.text(painter, QRectF(rect.right() - STATUS - 6, rect.top(), STATUS, ROW), node.status.upper(),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            right = rect.right() - STATUS - 12
            if node.owner:
                painter.setFont(paint.font(tokens, -2))
                painter.setPen(dim)
                width = min(painter.fontMetrics().horizontalAdvance(node.owner) + 4, (right - x) * 0.4)
                paint.text(painter, QRectF(right - width, rect.top(), width, ROW), node.owner, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                right -= width + 8
            painter.setFont(paint.font(tokens, -1, bold=depth == 0))
            painter.setPen(bright)
            paint.text(painter, QRectF(x + 11, rect.top(), right - x - 11, ROW), node.label)
            if node.note:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(x + 11, rect.top() + ROW - 4, rect.right() - x - 20, NOTE), node.note)
        self.end_view(painter)
