"""What is on the picture or in the video that is looked at, as one numbered list at the edge of the screen: things, signs,
prices, scores, times and any other figure. On the picture itself only a small number stands beside each.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint

HEAD, WITH_PICTURE, PLAIN = 26, 46, 24          # the title, and one row with and without a picture
MOST = 9


@dataclass
class Row:
    mark: str                           # the number that stands beside it on the picture
    name: str
    line: str = ""
    image: Optional[QImage] = None
    tone: str = ""                      # "" for a thing, "read" for what is written there, "held" for the one in focus

    def same(self, other: "Row") -> bool:
        return (self.mark, self.name, self.line, self.tone) == (other.mark, other.name, other.line, other.tone) and self.image is other.image


class ScanPanel(QWidget):
    """Stands in a column of windows; ``changed`` is told when it needs more room or less. ``foot``: under the windows, as what is in
    a video changes twice a second, and a button above it must not move with that. It shows as many rows as it is given room for."""

    rank = float("inf")                 # it is never rolled up
    place = "left"                      # the column it belongs in: what is known stands there
    foot = 0                            # 1 and 2: under the windows, 2 below 1

    def __init__(self, tokens: dict[str, Any], changed: Callable[[], None]) -> None:
        super().__init__()
        glass(self)
        self.tokens, self._changed = tokens, changed
        self.side, self.title = "", ""
        self.rows: list[Row] = []
        self._more, self._at = 0, QPointF()
        self._kept_out = False

    def show_rows(self, title: str, rows: list[Row], at: QPointF) -> None:
        more, rows = max(0, len(rows) - MOST), rows[:MOST]
        if title == self.title and more == self._more and len(rows) == len(self.rows) and all(a.same(b) for a, b in zip(rows, self.rows)):
            return
        before = self.wanted()
        self.title, self.rows, self._more, self._at = title, rows, more, at
        if self.wanted() != before or not self.isVisible():
            self._changed()
        self.update()

    def clear(self) -> None:
        if self.rows:
            self.rows, self._more = [], 0
            self.hide()
            self._changed()

    # -- as one of the windows of a column
    def wanted(self) -> int:
        if not self.rows:
            return 0
        return HEAD + sum(self._tall(row) for row in self.rows) + (18 if self._more else 0) + 8

    def shorter(self) -> tuple[int, ...]:
        """How tall it is with fewer of its rows, down to two, and the line that says how many more there are."""
        return tuple(HEAD + sum(self._tall(row) for row in self.rows[:n]) + 18 + 8 for n in range(len(self.rows) - 1, 1, -1))

    @staticmethod
    def _tall(row: Row) -> int:
        return WITH_PICTURE if row.image is not None else PLAIN

    def shown(self) -> list[Row]:
        """The rows there is room for."""
        if self.height() >= self.wanted():
            return self.rows
        room, out = self.height() - HEAD - 18 - 8, []
        for row in self.rows:
            room -= self._tall(row)
            if room < 0:
                break
            out.append(row)
        return out

    def about(self) -> QPointF:
        return self._at

    def put(self, rect: Optional[QRect]) -> None:
        if rect is None:
            self.hide()
            return
        self.setGeometry(rect)
        if not self.isVisible():
            self.show()
            if not self._kept_out:
                self._kept_out = True
                keep_out_of_captures(self)

    @paint.safely
    def paintEvent(self, event) -> None:
        t = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        whole = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        accent, words, faint = paint.color(t["accent"]), paint.color(t["text"]), paint.color(t["text_dim"])
        tones = {"": accent, "read": paint.color(t["link"]["same"]), "held": paint.color(t["severity"]["warning"])}
        outline = paint.shell(whole, t)
        painter.fillPath(outline, paint.color(t["backing"], 0.94))
        painter.setPen(QPen(paint.color(t["border"]), float(t["border_width"])))
        painter.drawPath(outline)
        left, middle = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignCenter
        painter.setFont(paint.font(t, -1, bold=True))
        painter.setPen(accent)
        paint.text(painter, QRectF(14, 4, whole.width() - 90, HEAD - 4), self.title.upper(), left)
        painter.setPen(faint)
        paint.text(painter, QRectF(whole.width() - 70, 4, 58, HEAD - 4), str(len(self.rows) + self._more), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        y, rows = float(HEAD), self.shown()
        for row in rows:
            tall, tone = self._tall(row), tones.get(row.tone, accent)
            badge = QRectF(12, y + (tall - 16) / 2, 24, 16)
            painter.fillRect(badge, paint.color(tone.name(), 0.22))
            painter.setFont(paint.font(t, -2, bold=True))
            painter.setPen(tone)
            paint.text(painter, badge, row.mark, middle)
            x = 44.0
            if row.image is not None and row.image.width() and row.image.height():
                spot = QRectF(x, y + 3, 56, tall - 6)
                scale = min(spot.width() / row.image.width(), spot.height() / row.image.height())
                wide, high = row.image.width() * scale, row.image.height() * scale
                painter.drawImage(QRectF(spot.center().x() - wide / 2, spot.center().y() - high / 2, wide, high), row.image)
                x += 64
            room = whole.width() - x - 10
            painter.setFont(paint.font(t, -1, bold=True))
            painter.setPen(tone if row.tone else words)
            if tall == WITH_PICTURE:
                paint.text(painter, QRectF(x, y + (5 if row.line else 14), room, 18), row.name, left)
                painter.setFont(paint.font(t, -2))
                painter.setPen(faint)
                paint.text(painter, QRectF(x, y + 23, room, 16), row.line, left)
            else:
                named = min(room * (0.62 if row.line else 1.0), painter.fontMetrics().horizontalAdvance(row.name) + 10)
                paint.text(painter, QRectF(x, y, named, tall), row.name, left)
                painter.setFont(paint.font(t, -2))
                painter.setPen(faint)
                paint.text(painter, QRectF(x + named, y, room - named, tall), row.line, left)
            y += tall
        if more := self._more + len(self.rows) - len(rows):
            painter.setFont(paint.font(t, -2))
            painter.setPen(faint)
            paint.text(painter, QRectF(44, y, 200, 18), f"and {more} more", left)
        painter.end()
