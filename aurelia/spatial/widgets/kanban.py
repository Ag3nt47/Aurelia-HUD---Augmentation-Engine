"""A board: columns side by side, each a stack of cards."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .card import CardContent

HEAD = 24
GAP = 8
LINE = 16
SMALL = 14


class KanbanView(CardContent):
    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        title, small = paint.metrics(tokens, -1, bold=True), paint.metrics(tokens, -3)
        count = len(data.columns)
        self.wide = (area.width() - GAP * (count - 1)) / count
        inner = self.wide - 16
        self.cards = []
        spots, extent = {}, 0.0
        for index, column in enumerate(data.columns):
            x, y = index * (self.wide + GAP), 0.0
            for card in column.cards:
                titles = paint.wrap(title, card.title, inner, 3)
                notes = paint.wrap(small, card.note, inner, 2) if card.note else []
                foot = SMALL + 2 if card.owner or card.tag else 0
                rect = QRectF(x, y, self.wide, 8 + len(titles) * LINE + len(notes) * SMALL + foot + 6)
                self.cards.append((card, rect, titles, notes))
                spots[card.id] = rect
                y = rect.bottom() + 6
            extent = max(extent, y - 6)
        view = QRectF(area.left(), area.top() + HEAD, area.width(), max(0.0, area.height() - HEAD))
        self.finish(view, spots, max(extent, 0.0))

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        for index, column in enumerate(data.columns):
            left = area.left() + index * (self.wide + GAP)
            count = str(len(column.cards))
            painter.setFont(paint.font(tokens, -2, bold=True))
            width = painter.fontMetrics().horizontalAdvance(count) + 6
            painter.setPen(dim)
            paint.text(painter, QRectF(left + self.wide - width, area.top(), width, HEAD - 4), count, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            painter.setPen(bright)
            paint.text(painter, QRectF(left + 2, area.top(), self.wide - width - 6, HEAD - 4), column.title)
            painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
            painter.drawLine(left, area.top() + HEAD - 4.5, left + self.wide, area.top() + HEAD - 4.5)
            if not column.cards:
                painter.setFont(paint.font(tokens, -2))
                painter.setPen(paint.color(tokens["text_dim"], 0.7))
                paint.text(painter, QRectF(left + 2, area.top() + HEAD, self.wide - 4, 20), "Nothing here.")
        self.begin_view(painter)
        shown = int(len(self.cards) * self.populate + 0.999)
        for card, rect, titles, notes in self.cards[:shown]:
            if not self.visible(rect):
                continue
            painter.fillRect(rect, paint.inset(tokens))
            lit = self.highlight(painter, card.id, rect)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if not lit:
                painter.setPen(QPen(paint.color(tokens["grid"]), 1))
                painter.drawRect(rect)
            y = rect.top() + 6
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(bright)
            paint.lines(painter, rect.left() + 8, y, rect.width() - 16, titles, LINE)
            y += len(titles) * LINE
            if notes:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.lines(painter, rect.left() + 8, y, rect.width() - 16, notes, SMALL)
                y += len(notes) * SMALL
            if card.owner or card.tag:
                painter.setFont(paint.font(tokens, -3))
                right = rect.right() - 8
                if card.tag:
                    # A tag is boxed, so it is not read as part of the owner's name.
                    width = min(painter.fontMetrics().horizontalAdvance(card.tag) + 10, rect.width() * 0.5)
                    box = QRectF(right - width, y + 2, width, SMALL)
                    painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
                    painter.drawRect(box)
                    painter.setPen(dim)
                    paint.text(painter, box.adjusted(4, 0, -4, 0), card.tag, Qt.AlignmentFlag.AlignCenter)
                    right = box.left() - 6
                if card.owner:
                    painter.setPen(dim)
                    paint.text(painter, QRectF(rect.left() + 8, y + 2, right - rect.left() - 8, SMALL), card.owner)
        self.end_view(painter)
