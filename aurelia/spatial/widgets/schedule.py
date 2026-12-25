"""Work laid out over days: a bar from the day each item starts to the day it ends."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from ..schema import day
from . import paint
from .card import CardContent

AXIS = 20
ROW = 34
FOOT = 18
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def short(when: date, year: bool = False) -> str:
    return f"{when.day} {MONTHS[when.month - 1]}" + (f" {when.year}" if year else "")


def ticks(first: date, last: date) -> list[tuple[date, str]]:
    """Marks along the days shown: every day for a fortnight, Mondays for a season, then months, then years."""
    days = (last - first).days + 1
    out: list[tuple[date, str]] = []
    if days <= 14:
        step = 1 if days <= 7 else 2
        return [(first + timedelta(days=offset), short(first + timedelta(days=offset))) for offset in range(0, days, step)]
    if days <= 100:
        at = first + timedelta(days=(7 - first.weekday()) % 7)
        step = 7 if days <= 56 else 14
        while at <= last:
            out.append((at, short(at)))
            at += timedelta(days=step)
        return out
    at = date(first.year, first.month, 1)
    every = 1 if days <= 400 else 3 if days <= 1500 else 12
    while at <= last:
        if at >= first and (at.month - 1) % every == 0:
            out.append((at, str(at.year) if every == 12 or at.month == 1 else MONTHS[at.month - 1]))
        at = date(at.year + (at.month == 12), at.month % 12 + 1, 1)
    return out


class ScheduleView(CardContent):
    def layout(self, area: QRectF) -> None:
        items, tokens = self.data.items, self.tokens
        measure = paint.metrics(tokens, -1)
        self.spans = [(day(item.start), day(item.end or item.start)) for item in items]
        self.first = min(start for start, _ in self.spans)
        self.last = max(end for _, end in self.spans)
        self.days = (self.last - self.first).days + 1
        self.label = min(max(measure.horizontalAdvance(item.label) for item in items) + 34, area.width() * 0.42, 220.0)
        self.track = QRectF(self.label + 6, 0, area.width() - self.label - 14, 0)
        view = QRectF(area.left(), area.top() + AXIS, area.width(), max(0.0, area.height() - AXIS - FOOT))
        spots = {item.id: QRectF(0, index * ROW, view.width(), ROW) for index, item in enumerate(items)}
        self.finish(view, spots, len(items) * ROW)

    def _x(self, when: date) -> float:
        return self.track.left() + (when - self.first).days / self.days * self.track.width()

    def _bar(self, index: int) -> QRectF:
        start, end = self.spans[index]
        left, right = self._x(start), self._x(end + timedelta(days=1))
        if self.data.items[index].milestone and start == end:
            middle = (left + right) / 2
            return QRectF(middle - 7, index * ROW + ROW / 2 - 7, 14, 14)
        return QRectF(left, index * ROW + 9, max(5.0, right - left), ROW - 18)

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        row = self.regions.get(key)
        if row is None:
            return None
        index = next(index for index, item in enumerate(self.data.items) if item.id == key)
        bar = self._bar(index).translated(self.view.left(), self.view.top() - self.scroll).intersected(self.view)
        return bar if bar.height() >= 4 else super().anchor_rect(key)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        items, tokens = self.data.items, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        # The days along the top, with a hairline down through the rows at each mark.
        painter.setFont(paint.font(tokens, -3))
        last_right = -1e9
        for when, label in ticks(self.first, self.last):
            x = area.left() + self._x(when)
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.drawLine(QPointF(x, area.top() + AXIS - 4), QPointF(x, self.view.bottom()))
            width = painter.fontMetrics().horizontalAdvance(label)
            if x < last_right + 8 or x + width > area.right():
                continue  # a label that would run into the one before it is left out; its line stays
            painter.setPen(dim)
            paint.text(painter, QRectF(x + 3, area.top(), width + 2, AXIS - 4), label)
            last_right = x + 3 + width
        painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
        painter.drawLine(area.left(), area.top() + AXIS - 0.5, area.right(), area.top() + AXIS - 0.5)
        self.begin_view(painter)
        shown = int(len(items) * self.populate + 0.999)
        for index, item in enumerate(items[:shown]):
            rect = QRectF(0, index * ROW, self.view.width(), ROW)
            if not self.visible(rect):
                continue
            lit = self.highlight(painter, item.id, rect)
            tone = paint.state_color(tokens, item.status)
            paint.state_mark(painter, QPointF(10, rect.center().y() - (7 if item.owner else 0)), item.status, tone, 4)
            painter.setFont(paint.font(tokens, -1, bold=lit))
            painter.setPen(bright)
            paint.text(painter, QRectF(22, rect.top() + (2 if item.owner else 0), self.label - 24, 18 if item.owner else ROW), item.label)
            if item.owner:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(22, rect.top() + 18, self.label - 24, 14), item.owner)
            bar = self._bar(index)
            painter.setPen(QPen(tone, 1.3))
            painter.setBrush(paint.color(tone.name(), 0.32))
            if item.milestone and self.spans[index][0] == self.spans[index][1]:
                centre = bar.center()
                painter.setBrush(tone)
                painter.drawPolygon([centre + QPointF(0, -7), centre + QPointF(7, 0), centre + QPointF(0, 7), centre + QPointF(-7, 0)])
            else:
                painter.drawRect(bar)
                if item.milestone:
                    # A milestone that spans days is marked at the day it lands.
                    centre = QPointF(bar.right(), bar.center().y())
                    painter.setBrush(tone)
                    painter.drawPolygon([centre + QPointF(0, -6), centre + QPointF(6, 0), centre + QPointF(0, 6), centre + QPointF(-6, 0)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
        self.end_view(painter)
        focus = next((item for item in items if item.id == self._hover or item.id in self.marks), None)
        painter.setFont(paint.font(tokens, -2, bold=focus is not None))
        painter.setPen(bright if focus else dim)
        if focus:
            start, end = day(focus.start), day(focus.end or focus.start)
            when = short(start, True) if start == end else f"{short(start, start.year != end.year)} to {short(end, True)}"
            parts = [focus.label, when, focus.status] + (["milestone"] if focus.milestone else []) + ([focus.owner] if focus.owner else [])
            foot = "  ·  ".join(parts)
        else:
            count = "1 item" if len(items) == 1 else f"{len(items)} items"
            foot = f"{count}  ·  {short(self.first, True)} to {short(self.last, True)}"
        paint.text(painter, QRectF(area.left(), area.bottom() - FOOT + 2, area.width(), FOOT), foot)
