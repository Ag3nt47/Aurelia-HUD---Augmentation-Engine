"""Two traces on one axis: the ghosted baseline behind, the live trace in front."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen

from . import paint
from .base_frame import SceneContent

LEGEND = 18
AXIS = 18
READOUT = 18
GUTTER = 40


def nice_ticks(low: float, high: float, about: int = 4) -> list[float]:
    """Round numbers across a range: steps of 1, 2 or 5 times a power of ten."""
    span = max(high - low, 1e-9)
    rough = span / about
    power = 10 ** math.floor(math.log10(rough))
    step = next(mult * power for mult in (1, 2, 5, 10) if mult * power >= rough)
    first = math.ceil(low / step) * step
    return [round(first + index * step, 10) for index in range(int((high - first) / step) + 1)]


class ChartDiffView(SceneContent):
    by_line = False

    def layout(self, area: QRectF) -> None:
        data = self.data
        self.plot = QRectF(area.left() + GUTTER, area.top() + LEGEND + 4, area.width() - GUTTER - 22, area.height() - LEGEND - AXIS - READOUT - 8)
        values = [v for trace in (data.baseline, data.current) for v in trace.values if v is not None]
        if data.threshold is not None:
            values.append(data.threshold)
        low, high = (min(values), max(values)) if values else (0.0, 1.0)
        if high == low:
            high, low = high + 1, low - 1
        pad = (high - low) * 0.12
        self.low, self.high = low - pad, high + pad
        count = len(data.x_axis)
        self.step = self.plot.width() / max(1, count - 1)
        self.regions = {
            key: QRectF(self.plot.left() + index * self.step - self.step / 2, self.plot.top(), self.step, self.plot.height() + AXIS)
            for index, key in enumerate(data.x_axis)
        }

    def _x(self, index: int) -> float:
        return self.plot.left() + index * self.step

    def _y(self, value: float) -> float:
        return self.plot.bottom() - (value - self.low) / (self.high - self.low) * self.plot.height()

    def _point(self, index: int) -> Optional[QPointF]:
        value = self.data.current.values[index]
        if value is None:
            value = self.data.baseline.values[index]
        return None if value is None else QPointF(self._x(index), self._y(value))

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        if key not in self.regions:
            return None
        point = self._point(self.data.x_axis.index(key))
        return QRectF(point.x() - 7, point.y() - 7, 14, 14) if point else self.regions[key]

    def _trace(self, values) -> QPainterPath:
        path, drawing = QPainterPath(), False
        for index, value in enumerate(values):
            if value is None:
                drawing = False
                continue
            point = QPointF(self._x(index), self._y(value))
            path.lineTo(point) if drawing else path.moveTo(point)
            drawing = True
        return path

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens, plot = self.data, self.tokens, self.plot
        dim, ghost, live = paint.color(tokens["text_dim"]), paint.color(tokens["ghost"]), self.severity_color()
        painter.setFont(paint.font(tokens, -2))
        # Legend: what each line is, in words, since a colour alone says nothing.
        x = area.left()
        for label, pen in ((data.current.label, QPen(live, 2)), (data.baseline.label, QPen(ghost, 1.4, Qt.PenStyle.DashLine))):
            painter.setPen(pen)
            painter.drawLine(QPointF(x, area.top() + LEGEND / 2), QPointF(x + 16, area.top() + LEGEND / 2))
            painter.setPen(paint.color(tokens["text"]))
            width = painter.fontMetrics().horizontalAdvance(label) + 12
            paint.text(painter, QRectF(x + 20, area.top(), width, LEGEND), label)
            x += 20 + width + 6
        # Grid and scale.
        painter.setPen(QPen(paint.color(tokens["grid"]), 1))
        for value in nice_ticks(self.low, self.high):
            y = self._y(value)
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(dim)
            paint.text(painter, QRectF(area.left(), y - 8, GUTTER - 6, 16), paint.fmt(value), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        every = max(1, round(len(data.x_axis) * 46 / max(1.0, plot.width())))
        for index, key in enumerate(data.x_axis):
            if index % every == 0 or key in self.marks:
                painter.setPen(paint.color(tokens["text"]) if key in self.marks else dim)
                paint.text(painter, QRectF(self._x(index) - 30, plot.bottom() + 2, 60, AXIS), key, Qt.AlignmentFlag.AlignCenter)
        if data.threshold is not None:
            painter.setPen(QPen(paint.color(tokens["severity"]["warning"], 0.8), 1, Qt.PenStyle.DotLine))
            y = self._y(data.threshold)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        # The baseline is a ghost: faint, dashed, with a wash under it.
        base = self._trace(data.baseline.values)
        style = data.baseline.style or "ghost"
        painter.setPen(QPen(paint.color(tokens["ghost"], 0.75 if style == "ghost" else 1.0), 1.4,
                            Qt.PenStyle.SolidLine if style == "solid" else Qt.PenStyle.DashLine))
        painter.drawPath(base)
        # The live trace draws itself in as the window fills.
        painter.save()
        painter.setClipRect(QRectF(plot.left() - 4, plot.top() - 8, (plot.width() + 8) * self.populate, plot.height() + 16))
        current = self._trace(data.current.values)
        if tokens.get("glow"):
            painter.setPen(QPen(paint.color(live.name(), 0.25), 6))
            painter.drawPath(current)
        painter.setPen(QPen(live, 2, Qt.PenStyle.DashLine if data.current.style == "dashed" else Qt.PenStyle.SolidLine))
        painter.drawPath(current)
        painter.setBrush(live)
        painter.setPen(Qt.PenStyle.NoPen)
        for index, value in enumerate(data.current.values):
            if value is not None:
                painter.drawEllipse(QPointF(self._x(index), self._y(value)), 2.4, 2.4)
        painter.restore()
        # Focus: a crosshair at the point, and the two values side by side.
        for key in [k for k in data.x_axis if k in self.marks or k == self._hover]:
            index = data.x_axis.index(key)
            pen = self.mark_pen(key)
            point = self._point(index)
            painter.setPen(QPen(pen.color(), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(self._x(index), plot.top()), QPointF(self._x(index), plot.bottom()))
            if point:
                paint.brackets(painter, QRectF(point.x() - 7, point.y() - 7, 14, 14), pen, 5)
        shown = self._hover or next((k for k, kind in self.marks.items() if kind in ("lock", "source")), None) or next(iter(self.marks), None)
        if shown in self.regions:
            index = data.x_axis.index(shown)
            now, before = data.current.values[index], data.baseline.values[index]
            unit = f" {data.unit}" if data.unit and data.unit != "%" else data.unit
            parts = [shown, f"{data.current.label} {paint.fmt(now)}{unit if now is not None else ''}",
                     f"{data.baseline.label} {paint.fmt(before)}{unit if before is not None else ''}"]
            if now is not None and before is not None:
                parts.append(f"Δ {'+' if now - before >= 0 else '−'}{paint.fmt(abs(now - before))}")
            painter.setFont(paint.font(tokens, -2, bold=True))
            painter.setPen(paint.color(tokens["text"]))
            paint.text(painter, QRectF(area.left(), area.bottom() - READOUT + 2, area.width(), READOUT), "  ·  ".join(parts))
