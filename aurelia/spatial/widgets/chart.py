"""Up to eight series as lines, areas, bars or points, on one pair of axes."""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPolygonF

from ..schema import label_keys, number_key
from . import paint
from .card import CardContent
from .chart_diff import nice_ticks

LEGEND = 17
CAPTION = 15
AXIS = 17
READOUT = 18
MAX_BAR = 24
#: A series is told apart by its place in the legend and its shape as well as its colour.
SHAPES = ("circle", "square", "diamond", "up", "down", "cross", "plus", "bar")


def compact(value: float, short: bool) -> str:
    """A tick label: in full on an axis that stays under ten thousand, else 12K, 3.4M."""
    if not short:
        return paint.fmt(value)
    size = abs(value)
    for limit, suffix in ((1e15, None), (1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if size >= limit:
            return f"{value:.2g}" if suffix is None else paint.fmt(round(value / limit, 1)) + suffix
    return paint.fmt(value)


def marker(painter: QPainter, centre: QPointF, shape: str, size: float) -> None:
    x, y, s = centre.x(), centre.y(), size
    if shape == "square":
        painter.drawRect(QRectF(x - s * 0.85, y - s * 0.85, s * 1.7, s * 1.7))
    elif shape == "diamond":
        painter.drawPolygon(QPolygonF([QPointF(x, y - s * 1.15), QPointF(x + s * 1.15, y), QPointF(x, y + s * 1.15), QPointF(x - s * 1.15, y)]))
    elif shape == "up":
        painter.drawPolygon(QPolygonF([QPointF(x, y - s * 1.1), QPointF(x + s * 1.1, y + s * 0.9), QPointF(x - s * 1.1, y + s * 0.9)]))
    elif shape == "down":
        painter.drawPolygon(QPolygonF([QPointF(x, y + s * 1.1), QPointF(x + s * 1.1, y - s * 0.9), QPointF(x - s * 1.1, y - s * 0.9)]))
    elif shape in ("cross", "plus"):
        painter.save()
        painter.translate(centre)
        painter.rotate(45 if shape == "cross" else 0)
        painter.drawRect(QRectF(-s * 1.15, -s * 0.4, s * 2.3, s * 0.8))
        painter.drawRect(QRectF(-s * 0.4, -s * 1.15, s * 0.8, s * 2.3))
        painter.restore()
    elif shape == "bar":
        painter.drawRect(QRectF(x - s * 1.2, y - s * 0.55, s * 2.4, s * 1.1))
    else:
        painter.drawEllipse(centre, s, s)


class ChartView(CardContent):
    by_line = False

    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        small = paint.metrics(tokens, -2)
        self.by_category = data.categories is not None
        # Each series as (x position, value) pairs; a category chart's x is the category's index.
        if self.by_category:
            self.points = [[(float(index), value) for index, value in enumerate(series.values)] for series in data.series]
            self.keys_at = label_keys(list(data.categories))
            self.xs = [float(index) for index, key in enumerate(self.keys_at) if key is not None]
            names = [key for key in self.keys_at if key is not None]
        else:
            self.points = [[(float(x), y) for x, y in series.points] for series in data.series]
            self.xs = sorted({x for series in self.points for x, _ in series})
            names = [number_key(x) for x in self.xs]
        self.names = names
        self.index_of = {name: index for index, name in enumerate(names)}

        # The legend: every series by name, wrapped onto as many lines as it needs (three at most).
        self.legend: list[tuple[float, float, float, int]] = []
        x, row = 0.0, 0
        for index, series in enumerate(data.series):
            width = min(small.horizontalAdvance(series.name), 150.0) + 22
            if x and x + width > area.width():
                x, row = 0.0, row + 1
            if row >= 3:
                break
            self.legend.append((x, row * LEGEND, width, index))
            x += width + 10
        top = area.top() + (row + 1) * LEGEND + 2
        self.caption = " · ".join(part for part in (data.y_label, data.unit) if part)
        if self.caption:
            top += CAPTION
        foot = AXIS + (CAPTION if data.x_label else 0) + READOUT

        values = [value for series in self.points for _, value in series if value is not None]
        low, high = (min(values), max(values)) if values else (0.0, 1.0)
        if data.kind in ("bar", "area"):
            low, high = min(low, 0.0), max(high, 0.0)  # bars and areas grow from one baseline
        if high == low:
            high, low = high + 1, low - 1
        pad = (high - low) * 0.08
        self.low = low if low == 0 and data.kind in ("bar", "area") else low - pad
        self.high = high if high == 0 and data.kind in ("bar", "area") else high + pad
        self.short = max(abs(self.low), abs(self.high)) >= 10_000
        self.ticks = nice_ticks(self.low, self.high)
        gutter = min(72.0, max([small.horizontalAdvance(compact(tick, self.short)) for tick in self.ticks] + [18.0]) + 8)
        self.plot = QRectF(area.left() + gutter, top + 4, area.width() - gutter - 10, area.bottom() - foot - top - 8)

        if self.by_category:
            self.band = self.plot.width() / max(1, len(data.categories))
            self.x_low, self.x_high = 0.0, float(len(data.categories))
        else:
            first, last = (self.xs[0], self.xs[-1]) if self.xs else (0.0, 1.0)
            if first == last:
                first, last = first - 1, last + 1
            margin = (last - first) * 0.03
            self.x_low, self.x_high = first - margin, last + margin
            self.band = 0.0
        # Each key owns the strip of the plot nearest to it, so the pointer need not be exact.
        centres = [self._x(x) for x in self.xs]
        self.edges = [self.plot.left()] + [(a + b) / 2 for a, b in zip(centres, centres[1:])] + [self.plot.right()]
        if self.by_category:
            self.edges = []
        spots = {}
        for index, name in enumerate(names):
            if self.by_category:
                left, right = self.plot.left() + self.xs[index] * self.band, self.plot.left() + (self.xs[index] + 1) * self.band
            else:
                left, right = self.edges[index], self.edges[index + 1]
            spots[name] = QRectF(left - area.left(), self.plot.top() - area.top(), max(1.0, right - left), self.plot.height() + AXIS)
        # A chart does not scroll: the whole of it is the view.
        self.finish(QRectF(area), spots, area.height())

    # -- where things are --------------------------------------------------------------------
    def _x(self, x: float) -> float:
        if self.by_category:
            return self.plot.left() + (x + 0.5) * self.band
        return self.plot.left() + (x - self.x_low) / (self.x_high - self.x_low) * self.plot.width()

    def _y(self, value: float) -> float:
        return self.plot.bottom() - (value - self.low) / (self.high - self.low) * self.plot.height()

    def _hit(self, position: QPointF) -> Optional[str]:
        # Worked out, not searched: a scatter can have thousands of keys.
        if not self.names or not (self.plot.left() <= position.x() <= self.plot.right()
                                  and self.plot.top() - 2 <= position.y() <= self.plot.bottom() + AXIS):
            return None
        if self.by_category:
            index = min(len(self.keys_at) - 1, int((position.x() - self.plot.left()) / self.band))
            return self.keys_at[index]
        return self.names[min(len(self.names) - 1, max(0, bisect_right(self.edges, position.x()) - 1))]

    def _at(self, key: str) -> list[tuple[int, QPointF, float]]:
        """Every series' point at a key: ``(series, where it is drawn, its value)``."""
        x = self.xs[self.index_of[key]]
        found = []
        for index, series in enumerate(self.points):
            for at, value in series:
                if at == x and value is not None:
                    found.append((index, self._mark_point(index, at, value), value))
        return found

    def _bar(self, series: int, x: float, value: float) -> QRectF:
        count = len(self.points)
        group = self.band * 0.76
        width = max(1.0, min(MAX_BAR, (group - 2 * (count - 1)) / count))
        left = self._x(x) - (width * count + 2 * (count - 1)) / 2 + series * (width + 2)
        top, bottom = sorted((self._y(value), self._y(0.0)))
        return QRectF(left, top, width, max(1.0, bottom - top))

    def _mark_point(self, series: int, x: float, value: float) -> QPointF:
        if self.data.kind == "bar":
            bar = self._bar(series, x, value)
            return QPointF(bar.center().x(), bar.top() if value >= 0 else bar.bottom())
        return QPointF(self._x(x), self._y(value))

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        if key not in self.regions:
            return None
        found = self._at(key)
        if not found:
            return self.regions[key]
        point = found[0][1]
        return QRectF(point.x() - 7, point.y() - 7, 14, 14)

    def _tone(self, index: int):
        palette = self.tokens.get("series") or [self.tokens["accent"]]
        return paint.color(palette[index % len(palette)])

    # -- drawing -----------------------------------------------------------------------------
    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens, plot = self.data, self.tokens, self.plot
        dim, bright, surface = paint.color(tokens["text_dim"]), paint.color(tokens["text"]), paint.color(tokens["backing"])
        painter.setFont(paint.font(tokens, -2))
        # The legend names every series; the swatch shows its colour and, for points, its shape.
        for x, y, width, index in self.legend:
            tone = self._tone(index)
            centre = QPointF(area.left() + x + 8, area.top() + y + LEGEND / 2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tone)
            if data.kind == "scatter":
                marker(painter, centre, SHAPES[index % len(SHAPES)], 4.0)
            elif data.kind == "bar":
                painter.drawRect(QRectF(centre.x() - 5, centre.y() - 5, 10, 10))
            else:
                painter.setPen(QPen(tone, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(centre - QPointF(7, 0), centre + QPointF(7, 0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(bright)
            paint.text(painter, QRectF(area.left() + x + 20, area.top() + y, width - 20, LEGEND), data.series[index].name)
        if len(self.legend) < len(data.series):
            painter.setPen(dim)
            paint.text(painter, QRectF(area.right() - 70, area.top() + 2 * LEGEND, 70, LEGEND), f"+{len(data.series) - len(self.legend)} more",
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if self.caption:
            painter.setPen(dim)
            paint.text(painter, QRectF(area.left(), plot.top() - CAPTION - 4, area.width(), CAPTION), self.caption)
        # Grid and scale: hairlines that stay behind the data.
        for tick in self.ticks:
            y = self._y(tick)
            if not plot.top() - 1 <= y <= plot.bottom() + 1:
                continue
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(dim)
            paint.text(painter, QRectF(area.left(), y - 8, plot.left() - area.left() - 6, 16), compact(tick, self.short),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._draw_x_axis(painter, dim, bright)
        painter.save()
        painter.setClipRect(QRectF(plot.left() - 6, plot.top() - 8, (plot.width() + 12) * self.populate, plot.height() + 16))
        for index, series in enumerate(self.points):
            self._draw_series(painter, index, series, surface)
        painter.restore()
        # Focus: a rule at the key, and brackets on each series' point there.
        focused = [key for key in self.marks if key in self.index_of]
        if self._hover in self.index_of and self._hover not in focused:
            focused.append(self._hover)
        for key in focused:
            pen = self.mark_pen(key)
            x = self._x(self.xs[self.index_of[key]])
            painter.setPen(QPen(pen.color(), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            for _, point, _ in self._at(key):
                paint.brackets(painter, QRectF(point.x() - 7, point.y() - 7, 14, 14), pen, 5)
        self._draw_readout(painter, area, dim, bright)

    def _draw_x_axis(self, painter: QPainter, dim, bright) -> None:
        data, plot = self.data, self.plot
        measure = painter.fontMetrics()
        lit = set(self.marks) | ({self._hover} if self._hover else set())
        if self.by_category:
            widest = min(84.0, max((measure.horizontalAdvance(label) for label in data.categories), default=10.0)) + 10
            every = max(1, math.ceil(widest / max(1.0, self.band)))
            for index, label in enumerate(data.categories):
                named = self.keys_at[index] in lit and self.keys_at[index] is not None
                if index % every and not named:
                    continue
                painter.setPen(bright if named else dim)
                width = max(self.band * every, 40.0)
                paint.text(painter, QRectF(self._x(index) - width / 2, plot.bottom() + 2, width, AXIS), label, Qt.AlignmentFlag.AlignCenter)
        else:
            for tick in nice_ticks(self.x_low, self.x_high, 5):
                x = self._x(tick)
                if plot.left() - 1 <= x <= plot.right() + 1:
                    painter.setPen(dim)
                    paint.text(painter, QRectF(x - 34, plot.bottom() + 2, 68, AXIS), paint.fmt(tick), Qt.AlignmentFlag.AlignCenter)
        painter.setPen(QPen(paint.color(self.tokens["text_dim"], 0.6), 1))
        baseline = self._y(0.0) if self.low <= 0 <= self.high else plot.bottom()
        painter.drawLine(QPointF(plot.left(), baseline), QPointF(plot.right(), baseline))
        if data.x_label:
            # Set between two short rules, so it is not read as one more of the labels along the axis.
            width = min(painter.fontMetrics().horizontalAdvance(data.x_label) + 2, plot.width() - 60)
            line = QRectF(plot.center().x() - width / 2, plot.bottom() + AXIS, width, CAPTION)
            painter.setPen(dim)
            paint.text(painter, line, data.x_label, Qt.AlignmentFlag.AlignCenter)
            painter.setPen(QPen(paint.color(self.tokens["text_dim"], 0.5), 1))
            painter.drawLine(QPointF(line.left() - 24, line.center().y()), QPointF(line.left() - 6, line.center().y()))
            painter.drawLine(QPointF(line.right() + 6, line.center().y()), QPointF(line.right() + 24, line.center().y()))

    def _draw_series(self, painter: QPainter, index: int, series: list, surface) -> None:
        kind, tone = self.data.kind, self._tone(index)
        if kind == "bar":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tone)
            for x, value in series:
                if not value:
                    continue  # nothing, or a bar of no height: the baseline says zero
                bar = self._bar(index, x, value)
                # Rounded at the end that carries the value, square where it stands on the baseline.
                radius = min(4.0, bar.width() / 2, bar.height())
                path = QPainterPath()
                path.setFillRule(Qt.FillRule.WindingFill)
                path.addRoundedRect(bar, radius, radius)
                square = QRectF(bar.left(), bar.center().y(), bar.width(), bar.height() / 2) if value >= 0 else \
                    QRectF(bar.left(), bar.top(), bar.width(), bar.height() / 2)
                path.addRect(square)
                painter.drawPath(path.simplified())
            painter.setBrush(Qt.BrushStyle.NoBrush)
            return
        if kind == "scatter":
            painter.setPen(QPen(surface, 1.4))  # a ring of the panel's colour keeps overlapping points apart
            painter.setBrush(tone)
            for x, value in series:
                if value is not None:
                    marker(painter, QPointF(self._x(x), self._y(value)), SHAPES[index % len(SHAPES)], 4.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            return
        # A line, broken where a value is missing. An area is the same line with a wash under it.
        runs: list[list[QPointF]] = [[]]
        for x, value in sorted(series, key=lambda point: point[0]) if not self.by_category else series:
            if value is None:
                runs.append([])
            else:
                runs[-1].append(QPointF(self._x(x), self._y(value)))
        base = self._y(0.0) if self.low <= 0 <= self.high else self.plot.bottom()
        count = 0
        for run in [run for run in runs if run]:
            count += len(run)
            path = QPainterPath(run[0])
            for point in run[1:]:
                path.lineTo(point)
            if kind == "area":
                wash = QPainterPath(path)
                wash.lineTo(QPointF(run[-1].x(), base))
                wash.lineTo(QPointF(run[0].x(), base))
                wash.closeSubpath()
                painter.fillPath(wash, paint.color(tone.name(), 0.14))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(tone, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)
            if len(run) == 1:
                painter.drawPoint(run[0])
        if count <= 24:
            painter.setPen(QPen(surface, 1.4))
            painter.setBrush(tone)
            for run in runs:
                for point in run:
                    painter.drawEllipse(point, 3.4, 3.4)
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_readout(self, painter: QPainter, area: QRectF, dim, bright) -> None:
        data = self.data
        shown = self._hover or next((key for key, kind in self.marks.items() if kind in ("lock", "source")), None) or next(iter(self.marks), None)
        line = QRectF(area.left(), area.bottom() - READOUT + 2, area.width(), READOUT)
        if shown not in self.index_of:
            painter.setFont(paint.font(self.tokens, -2))
            painter.setPen(dim)
            count = len(self.names)
            what = ("category" if count == 1 else "categories") if self.by_category else ("point along x" if count == 1 else "points along x")
            series = "1 series" if len(data.series) == 1 else f"{len(data.series)} series"
            paint.text(painter, line, f"{series} · {count} {what}")
            return
        unit = f" {data.unit}" if data.unit and data.unit != "%" else data.unit
        parts = [shown] + [f"{data.series[index].name} {paint.fmt(value)}{unit}" for index, _, value in self._at(shown)]
        painter.setFont(paint.font(self.tokens, -2, bold=True))
        painter.setPen(bright)
        paint.text(painter, line, "  ·  ".join(parts))
