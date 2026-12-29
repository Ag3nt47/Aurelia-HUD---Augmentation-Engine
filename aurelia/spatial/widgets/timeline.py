"""A chronology strip: what happened, in order, down one rail."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

ROW = 40
RAIL = 14
LINE, MOST = 16, 3              # what happened is told in up to three lines, where there is room for them


class TimelineView(SceneContent):
    def _times(self, area: QRectF) -> float:
        """As wide as the longest time, so that none is cut; the words get the rest."""
        measure = paint.metrics(self.tokens, -2)
        return min(max(44.0, *(measure.horizontalAdvance(event.ts) * 1.08 + 8.0 for event in self.data.events)), area.width() * 0.45) if self.data.events else 78.0

    def layout(self, area: QRectF) -> None:
        events, self.lines = self.data.events, {}
        wide, measure = area.width() - RAIL - 26 - self._times(area), paint.metrics(self.tokens, -1)
        for most in range(MOST, 0, -1):         # as many lines each as the window has room for
            self.lines = {event.id: paint.wrap(measure, event.label, wide * 0.94, most) or [""] for event in events}
            tall = {event.id: max(ROW, 10 + LINE * len(self.lines[event.id]) + (15 if event.entity_ref else 0)) if len(self.lines[event.id]) > 1 else ROW for event in events}
            if sum(tall.values()) <= area.height() + 1:
                break
        self.regions, top = {}, area.top()
        for event in events:
            self.regions[event.id] = QRectF(area.left(), top, area.width(), tall[event.id])
            top += tall[event.id]

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        rect = self.regions.get(key)
        return QRectF(rect.left() + RAIL - 7, rect.center().y() - 7, 14, 14) if rect else None

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        events = data.events[:int(len(data.events) * self.populate + 0.999)]
        if not events:
            return
        last = min(area.bottom(), self.regions[events[-1].id].center().y())
        painter.setPen(QPen(paint.color(tokens["grid"]), 1.4))
        painter.setFont(paint.font(tokens, -2, bold=True))
        ts = self._times(area)
        painter.drawLine(QPointF(area.left() + RAIL, self.regions[events[0].id].center().y()), QPointF(area.left() + RAIL, last))
        for event in events:
            rect = self.regions[event.id]
            if rect.bottom() > area.bottom() + 1:
                break
            node = QPointF(area.left() + RAIL, rect.center().y())
            tone = self.severity_color(event.severity)
            pen = self.mark_pen(event.id)
            if pen:
                painter.fillRect(rect.adjusted(RAIL + 12, 3, 0, -3), paint.color(tokens["accent"], 0.14))
                paint.brackets(painter, QRectF(node.x() - 8, node.y() - 8, 16, 16), pen, 5)
            painter.setPen(QPen(tone, 1.4))
            painter.setBrush(paint.color(tokens["panel_header"]))
            # A diamond, not a dot: it stays readable at any theme's contrast.
            painter.drawPolygon([node + QPointF(0, -5), node + QPointF(5, 0), node + QPointF(0, 5), node + QPointF(-5, 0)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            left = area.left() + RAIL + 18
            painter.setFont(paint.font(tokens, -2, bold=True))
            painter.setPen(tone)
            paint.text(painter, QRectF(left, rect.top() + 3, ts, 17), event.ts)
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(bright)
            lines = self.lines.get(event.id) or [event.label]
            for n, line in enumerate(lines):
                paint.text(painter, QRectF(left + ts + 6, rect.top() + 3 + n * LINE, area.right() - left - ts - 6, 17), line)
            if event.entity_ref:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(left + ts + 6, rect.top() + 3 + LINE * len(lines), area.right() - left - ts - 6, 15), event.entity_ref)
