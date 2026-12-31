"""A run of steps down one rail: what each one is, how it went, what it ran and printed."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .card import CardContent

RAIL = 12
LINE = 17
SMALL = 15
SIDE = 76
EDGES = (26, 46)            # what the frame takes of a window: beside the steps, and above and under them
STATE_WORD = {"done": "DONE", "doing": "DOING", "todo": "TO DO", "failed": "FAILED", "skipped": "SKIPPED"}


def duration(seconds: float) -> str:
    if seconds < 60:
        return f"{paint.fmt(round(seconds, 1))} s"
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes} min {rest:02d} s" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


class StepsView(CardContent):
    def wanted_height(self, wide: int) -> int:
        """In a column it is as tall as its steps are, wrapped as they are drawn there: no empty room under the last one."""
        tokens = self.tokens
        title, small = paint.metrics(tokens, -1, bold=True), paint.metrics(tokens, -2)
        side = SIDE + (78 if any(step.seconds is not None and step.seconds >= 0 for step in self.data.steps) else 0)
        width, y = wide - EDGES[0] - RAIL - 14 - side - 6, 0
        for step in self.data.steps:
            command = len(paint.wrap(small, "$ " + step.command, width + side - 4, 2)) if step.command else 0
            output = len(paint.wrap(small, step.output.rstrip("\n"), width + side - 14, 4)) if step.output.strip() else 0
            y += 11 + len(paint.wrap(title, step.title, width, 2)) * LINE + command * SMALL + (output * SMALL + 8 if output else 0)
        return min(460, y + EDGES[1])

    def layout(self, area: QRectF) -> None:
        tokens = self.tokens
        title, small = paint.metrics(tokens, -1, bold=True), paint.metrics(tokens, -2)
        # The state word has a column of its own, wider when any step also says how long it took.
        self.side = SIDE + (78 if any(step.seconds is not None and step.seconds >= 0 for step in self.data.steps) else 0)
        width = area.width() - RAIL - 14 - self.side - 6
        self.rows = []
        spots, y = {}, 0.0
        for step in self.data.steps:
            titles = paint.wrap(title, step.title, width, 2)
            command = paint.wrap(small, "$ " + step.command, width + self.side - 4, 2) if step.command else []
            output = paint.wrap(small, step.output.rstrip("\n"), width + self.side - 14, 4) if step.output.strip() else []
            height = 6 + len(titles) * LINE + len(command) * SMALL + (len(output) * SMALL + 8 if output else 0) + 5
            self.rows.append((step, QRectF(0, y, area.width(), height), titles, command, output))
            spots[step.id] = self.rows[-1][1]
            y += height
        self.finish(QRectF(area), spots, y)

    def anchor_rect(self, key: str):
        rect = super().anchor_rect(key)
        return QRectF(rect.left() + RAIL - 7, rect.top() + min(8.0, rect.height() / 2), 14, min(14.0, rect.height())) if rect else None

    def draw(self, painter: QPainter, area: QRectF) -> None:
        tokens = self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        self.begin_view(painter)
        rows = self.rows[:int(len(self.rows) * self.populate + 0.999)]
        if len(rows) > 1:
            painter.setPen(QPen(paint.color(tokens["grid"]), 1.4))
            painter.drawLine(QPointF(RAIL, rows[0][1].top() + 15), QPointF(RAIL, rows[-1][1].top() + 15))
        for step, rect, titles, command, output in rows:
            if not self.visible(rect):
                continue
            self.highlight(painter, step.id, rect)
            tone = paint.state_color(tokens, step.state)
            node = QPointF(RAIL, rect.top() + 15)
            painter.setPen(QPen(tone, 1.2))
            painter.setBrush(paint.color(tokens["backing"]))
            painter.drawEllipse(node, 8.5, 8.5)
            paint.state_mark(painter, node, step.state, tone, 4.2)
            left, y = RAIL + 16, rect.top() + 6
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(dim if step.state in ("todo", "skipped") else bright)
            paint.lines(painter, left, y, rect.width() - left - self.side - 6, titles, LINE)
            # How long it took, then how it stands, in a column of their own.
            painter.setFont(paint.font(tokens, -3, bold=True))
            painter.setPen(tone)
            side = QRectF(rect.right() - self.side - 6, y, self.side, LINE)
            paint.text(painter, side, STATE_WORD[step.state], Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if step.seconds is not None and step.seconds >= 0:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(side.left(), y, self.side - SIDE + 14, LINE), duration(float(step.seconds)),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            y += len(titles) * LINE
            painter.setFont(paint.font(tokens, -2))
            if command:
                painter.setPen(dim)
                paint.lines(painter, left, y, rect.width() - left - 10, command, SMALL)
                y += len(command) * SMALL
            if output:
                box = QRectF(left, y + 3, rect.width() - left - 8, len(output) * SMALL + 4)
                painter.fillRect(box, paint.color(tokens["backing"], 0.7))
                painter.fillRect(QRectF(box.left(), box.top(), 2, box.height()), tone)
                painter.setPen(paint.color(tokens["text"], 0.86))
                paint.lines(painter, box.left() + 8, box.top() + 2, box.width() - 12, output, SMALL)
        self.end_view(painter)
