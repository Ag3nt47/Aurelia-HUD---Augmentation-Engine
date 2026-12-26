"""A chronology strip: what happened, in order, down one rail."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

ROW = 40
RAIL = 14


class TimelineView(SceneContent):
    def layout(self, area: QRectF) -> None:
        self.regions = {event.id: QRectF(area.left(), area.top() + index * ROW, area.width(), ROW)
                        for index, event in enumerate(self.data.events)}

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
        # As wide as the longest time, so that none is cut; the words get the rest.
        ts = min(max(78.0, *(painter.fontMetrics().horizontalAdvance(event.ts) + 2.0 for event in data.events)), area.width() * 0.45)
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
            paint.text(painter, QRectF(left + ts + 6, rect.top() + 3, area.right() - left - ts - 6, 17), event.label)
            if event.entity_ref:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(left + ts + 6, rect.top() + 19, area.right() - left - ts - 6, 15), event.entity_ref)
