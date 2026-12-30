"""Headline numbers, each on its own tile: the figure, what it is, and how it stands."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QPainter, QPen

from ..schema import label_keys, number_key
from ..micro import COUNT_MS, figure, small
from . import paint
from .card import CardContent

GAP = 8
STATE_WORD = {"ok": "OK", "warn": "WARN", "bad": "BAD"}


def _value(item: Any) -> str:
    return number_key(item.value) if isinstance(item.value, (int, float)) else item.value


class StatsView(CardContent):
    counts_on = True            # a newer figure is counted to from the last one

    def __init__(self, data: Any, tokens: dict[str, Any], severity: str = "info") -> None:
        super().__init__(data, tokens, severity)
        self.grown = 1.0                        # how far the figures are on their way
        self._came = False
        self._from: Optional[dict[str, tuple[float, float]]] = None     # each figure and its bar, where they started; None: from nothing
        self._growing: Optional[QVariantAnimation] = None

    # -- counting --------------------------------------------------------------------------------
    def _so_far(self, item: Any) -> tuple[str, float]:
        """The figure and the length of its bar as they read just now."""
        value, percent = _value(item), float(item.percent or 0)
        if self.grown >= 1.0:
            return value, percent
        start = (0.0, 0.0) if self._from is None else self._from.get(item.label)
        if start is None:
            return value, percent
        made = figure(value, item.unit or "")
        return made.at(self.grown, start[0]) if made else value, start[1] + (percent - start[1]) * self.grown

    def _stands_at(self) -> dict[str, tuple[float, float]]:
        out = {}
        for item in self.data.items:
            made = figure(_value(item), item.unit or "")
            start = 0.0 if self._from is None else self._from.get(item.label, (made.value if made else 0.0,))[0]
            out[item.label] = (start + (made.value - start) * self.grown if made else 0.0, self._so_far(item)[1])
        return out

    def _grow(self) -> None:
        if self._growing is None:
            self._growing = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=COUNT_MS)
            self._growing.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._growing.valueChanged.connect(self._grew)
        self._growing.stop()
        self.grown = 0.0
        self._growing.start()

    def _grew(self, amount: float) -> None:
        self.grown = float(amount)
        self.update()

    def _settle(self) -> None:
        if self._growing is not None:
            self._growing.stop()
        self.grown = 1.0

    def set_populate(self, amount: float) -> None:
        super().set_populate(amount)
        if small.on and not self._came and 0.0 < self.populate < 1.0:
            self._came = True
            self._grow()

    def set_data(self, data: Any, severity: str) -> None:
        before, was = self._stands_at(), [(item.label, _value(item), item.percent) for item in self.data.items]
        super().set_data(data, severity)
        if small.on and self.counts_on and self.isVisible():
            if was != [(item.label, _value(item), item.percent) for item in data.items]:
                self._from = before
                self._grow()
        else:
            self._settle()

    def hideEvent(self, event) -> None:
        self._settle()                          # nobody sees it count
        super().hideEvent(event)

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
            value = _value(item)
            far, percent = self._so_far(item)
            unit_width = 0.0
            if item.unit:
                painter.setFont(paint.font(tokens, -1))
                unit_width = painter.fontMetrics().horizontalAdvance(item.unit) + 5
            for delta in (6, 4, 2, 0):
                painter.setFont(paint.font(tokens, delta, bold=True))
                if painter.fontMetrics().horizontalAdvance(value) <= inner.width() - unit_width:
                    break
            painter.setPen(bright)
            width = min(max(painter.fontMetrics().horizontalAdvance(word) for word in (value, far)), inner.width() - unit_width)     # its unit stays put while it counts up
            line = QRectF(inner.left(), inner.top() + 19, inner.width(), 30)
            paint.text(painter, QRectF(line.left(), line.top(), width + 1, line.height()), far,
                       Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if item.unit and far != value else Qt.AlignmentFlag.AlignLeft))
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
                painter.fillRect(QRectF(track.left(), track.top(), track.width() * percent / 100.0 * min(1.0, self.populate * 1.2), 5), fill)
                painter.setPen(dim)
                paint.text(painter, QRectF(track.right(), y - 2, label_width, 14), label, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if item.note:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(inner.left(), inner.bottom() - 15, inner.width(), 15), item.note)
        self.end_view(painter)
