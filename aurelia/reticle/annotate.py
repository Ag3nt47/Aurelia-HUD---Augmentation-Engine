"""Marks drawn over other apps to point something out: a ring, a box, a line under, an arrow, a note.

Each mark is a window no bigger than itself. It fades by itself and never catches a click.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..spatial.widgets import paint
from . import space
from .window import glass, keep_out_of_captures

KINDS = ("circle", "box", "underline", "highlight", "arrow", "note")
MOST = 12
PAD = 14


class Mark(QWidget):
    """One mark. ``rect`` is what it is about; for an arrow, ``start`` is where it comes from."""

    def __init__(self, kind: str, rect: QRectF, tokens: dict[str, Any], *, text: str = "", severity: str = "info", start: Optional[QPointF] = None) -> None:
        super().__init__()
        glass(self)
        self.kind, self.about, self.tokens, self.text, self.severity, self.start = kind, QRectF(rect), tokens, text[:160], severity, start
        measure = paint.metrics(tokens, -1, bold=True)
        self.lines = paint.wrap(measure, self.text, 260, 4) if self.text else []
        self.line_height = measure.height()
        note = QRectF()
        if self.lines:
            wide = max(measure.horizontalAdvance(line) for line in self.lines) + 20
            tall = self.line_height * len(self.lines) + 10
            screen = QRectF(space._screen_of(rect.center().x(), rect.center().y()).geometry())
            y = rect.bottom() + 12 if rect.bottom() + 12 + tall < screen.bottom() else rect.top() - tall - 12
            note = QRectF(max(screen.left() + 4, min(rect.left(), screen.right() - wide - 4)), max(screen.top() + 4, y), wide, tall)
        self.note = note
        whole = QRectF(rect)
        if start is not None:
            whole = whole.united(QRectF(start, start + QPointF(1, 1)))
        if not note.isNull():
            whole = whole.united(note)
        whole.adjust(-PAD, -PAD, PAD, PAD)
        self.setGeometry(whole.toAlignedRect())

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        corner = QPointF(self.geometry().topLeft())
        box = self.about.translated(-corner)
        tone = paint.color(self.tokens["link"]["same"] if self.severity == "success" else self.tokens["severity"].get(self.severity, self.tokens["accent"]))
        dark = paint.color(self.tokens["backing"], 0.65)
        for pen in (QPen(dark, 5), QPen(tone, 2.2)):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if self.kind == "circle":
                painter.drawEllipse(box.adjusted(-8, -8, 8, 8))
            elif self.kind == "box":
                painter.drawRect(box.adjusted(-4, -4, 4, 4))
            elif self.kind == "underline":
                painter.drawLine(box.bottomLeft() + QPointF(0, 3), box.bottomRight() + QPointF(0, 3))
            elif self.kind == "arrow" and self.start is not None:
                self._arrow(painter, self.start - corner, box)
        if self.kind == "highlight":
            painter.fillRect(box.adjusted(-2, -2, 2, 2), paint.color(tone.name(), 0.22))
        if self.lines:
            note = self.note.translated(-corner)
            painter.fillRect(note, paint.color(self.tokens["backing"], 0.93))
            painter.fillRect(QRectF(note.left(), note.top(), 3, note.height()), tone)
            painter.setFont(paint.font(self.tokens, -1, bold=True))
            painter.setPen(paint.color(self.tokens["text"]))
            paint.lines(painter, note.left() + 11, note.top() + 5, note.width() - 14, self.lines, self.line_height)
        painter.end()

    @staticmethod
    def _arrow(painter: QPainter, start: QPointF, box: QRectF) -> None:
        middle = box.center()
        angle = math.atan2(middle.y() - start.y(), middle.x() - start.x())
        way = QPointF(math.cos(angle), math.sin(angle))
        # Stops at the edge of what it points to, not on top of it.
        reach = min(abs(box.width() / 2 / way.x()) if abs(way.x()) > 1e-6 else 1e9, abs(box.height() / 2 / way.y()) if abs(way.y()) > 1e-6 else 1e9)
        tip = middle - way * (reach + 4)
        painter.drawLine(start, tip)
        painter.drawPolyline(QPolygonF([tip + QPointF(math.cos(angle + turn), math.sin(angle + turn)) * 13 if turn else tip for turn in (2.6, 0, -2.6)]))


class Marks(QObject):
    def __init__(self, tokens: dict[str, Any], parent: Optional[QObject] = None, changed: Callable[[], None] = lambda: None) -> None:
        super().__init__(parent)
        self.tokens = tokens
        self._changed = changed
        self.shown: list[Mark] = []

    def add(self, kind: str, rect: tuple[float, float, float, float], *, text: str = "", severity: str = "info",
            start: Optional[tuple[float, float]] = None, seconds: float = 12.0) -> Mark:
        """``rect`` and ``start`` are in screen pixels."""
        if kind not in KINDS:
            raise ValueError(f"A mark is one of {', '.join(KINDS)}.")
        place = space.from_pixels(rect)
        begin = space.from_pixels((*start, 0, 0)).topLeft() if start else (place.topLeft() - QPointF(110, 80) if kind == "arrow" else None)
        mark = Mark(kind, place, self.tokens, text=text, severity=severity, start=begin)
        self.shown.append(mark)
        while len(self.shown) > MOST:
            self._drop(self.shown[0])
        self._changed()  # before it is drawn, so that no picture of the screen has it
        mark.show()
        keep_out_of_captures(mark)
        QTimer.singleShot(int(max(1.0, min(120.0, seconds)) * 1000), mark, lambda: self._drop(mark))
        return mark

    def drop(self, mark: Mark) -> None:
        self._drop(mark)

    def _drop(self, mark: Mark) -> None:
        if mark in self.shown:
            self.shown.remove(mark)
            mark.hide()
            mark.deleteLater()
            self._changed()

    def clear(self) -> None:
        for mark in list(self.shown):
            self._drop(mark)

    def boxes(self) -> list[tuple[int, int, int, int]]:
        return [space.rect_to_pixels(QRectF(mark.geometry())) for mark in self.shown if not getattr(mark, "kept_out", False)]
