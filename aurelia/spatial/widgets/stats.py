"""Headline numbers, each on its own tile: the figure, what it is, and how it stands."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from ..schema import label_keys, number_key
from . import paint
from .card import CardContent

GAP = 8
STATE_WORD = {"ok": "OK", "warn": "WARN", "bad": "BAD"}


class StatsView(CardContent):
    def layout(self, area: QRectF) -> None:
        items = self.data.items
        self.keys_at = label_keys([item.label for item in items])
        count = len(items)
        self.across = 1 if area.width() < 250 or count == 1 else 2 if area.width() < 500 or count in (2, 4) else 3
        # Every tile is as tall as the fullest one, so the grid reads as a grid.
        self.tall = 22 + 30 + (12 if any(item.percent is not None for item in items) else 0) + (16 if any(item.note for item in items) else 0) + 6
        self.wide = (area.width() - GAP * (self.across - 1)) / self.across
        self.tiles = [QRectF((index % self.across) * (self.wide + GAP), (index // self.across) * (self.tall + GAP), self.wide, self.tall)
                      for index in range(count)]
        spots = {key: self.tiles[index] for index, key in enumerate(self.keys_at) if key is not None}
        rows = (count + self.across - 1) // self.across
        self.finish(QRectF(area), spots, rows * (self.tall + GAP) - GAP)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        tokens = self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        self.begin_view(painter)
        shown = int(len(self.data.items) * self.populate + 0.999)
        for index, item in enumerate(self.data.items[:shown]):
            tile = self.tiles[index]
            if not self.visible(tile):
                continue
            key = self.keys_at[index]
            painter.fillRect(tile, paint.inset(tokens))
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(tile)
            if key is not None:
                self.highlight(painter, key, tile)
            inner = tile.adjusted(9, 4, -9, -4)
            tone = paint.state_color(tokens, item.state)
            right = inner.right()
            if item.state != "none":
                # The state is a shape and a word; the colour only repeats them.
                word = STATE_WORD[item.state]
                painter.setFont(paint.font(tokens, -3, bold=True))
                width = painter.fontMetrics().horizontalAdvance(word) + 3
                painter.setPen(tone)
                paint.text(painter, QRectF(right - width, inner.top(), width, 18), word)
                paint.state_mark(painter, QPointF(right - width - 9, inner.top() + 9), item.state, tone, 4)
                right -= width + 20
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(dim)
            paint.text(painter, QRectF(inner.left(), inner.top(), right - inner.left(), 18), item.label)
            # The figure is as large as fits; a long one steps down before it is cut.
            value = number_key(item.value) if isinstance(item.value, (int, float)) else item.value
            unit_width = 0.0
            if item.unit:
                painter.setFont(paint.font(tokens, -1))
                unit_width = painter.fontMetrics().horizontalAdvance(item.unit) + 5
            for delta in (6, 4, 2, 0):
                painter.setFont(paint.font(tokens, delta, bold=True))
                if painter.fontMetrics().horizontalAdvance(value) <= inner.width() - unit_width:
                    break
            painter.setPen(bright)
            width = min(painter.fontMetrics().horizontalAdvance(value), inner.width() - unit_width)
            line = QRectF(inner.left(), inner.top() + 19, inner.width(), 30)
            paint.text(painter, QRectF(line.left(), line.top(), width + 1, line.height()), value)
            if item.unit:
                painter.setFont(paint.font(tokens, -1))
                painter.setPen(dim)
                paint.text(painter, QRectF(line.left() + width + 5, line.top() + 4, unit_width, line.height() - 4), item.unit)
            y = line.bottom() + 1
            if item.percent is not None:
                label = f"{number_key(item.percent)}%"
                painter.setFont(paint.font(tokens, -3))
                label_width = painter.fontMetrics().horizontalAdvance(label) + 6
                track = QRectF(inner.left(), y + 3, inner.width() - label_width, 5)
                painter.fillRect(track, paint.color(tokens["text_dim"], 0.22))
                fill = tone if item.state != "none" else paint.color(tokens["accent"])
                painter.fillRect(QRectF(track.left(), track.top(), track.width() * float(item.percent) / 100.0 * min(1.0, self.populate * 1.2), 5), fill)
                painter.setPen(dim)
                paint.text(painter, QRectF(track.right(), y - 2, label_width, 14), label, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if item.note:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(inner.left(), inner.bottom() - 15, inner.width(), 15), item.note)
        self.end_view(painter)
