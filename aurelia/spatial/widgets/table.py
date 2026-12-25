"""Rows under named columns. The header stays put, the rows scroll, and a click on a column's
name puts the rows in that column's order."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from ..schema import number_key, table_keys
from . import paint
from .card import CardContent

HEAD = 24
LINE = 16
FOOT = 18
GUTTER = 14
#: How many rows are measured to size the columns. A table can have three hundred.
MEASURED = 80
#: A cell with more to say than its column is wide runs on to this many lines, then is cut.
MAX_LINES = 3


def cell_text(value) -> str:
    return number_key(value) if isinstance(value, (int, float)) else value


def sort_key(value):
    """Numbers in their own order and before any text; text without regard to case."""
    return (0, value, "") if isinstance(value, (int, float)) else (1, 0, value.casefold())


class TableView(CardContent):
    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        #: The column the rows are ordered by and whether that is downwards; None is the order they came in.
        self.sort: Optional[tuple[int, bool]] = None
        #: Every row's cells as wrapped lines, kept while the data, the widths and the font stay the same.
        self._wrapped: tuple[object, list[list[list[str]]]] = (None, [])

    def fresh_data(self) -> None:
        self._wrapped = (None, [])
        # The rows stay sorted by the same column, if the newer table still has it.
        if self.sort is not None and self.sort[0] >= len(self.data.columns):
            self.sort = None

    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        body, head = paint.metrics(tokens, -1), paint.metrics(tokens, -2, bold=True)
        keys = table_keys(data)
        # A column of numbers is set against its right edge, so the digits line up.
        self.numeric = [bool(data.rows) and all(isinstance(row[index], (int, float)) for row in data.rows) for index in range(len(data.columns))]
        wanted = []
        for index, name in enumerate(data.columns):
            width = head.horizontalAdvance(name) + 12  # and room for the mark that says it is sorted
            for row in data.rows[:MEASURED]:
                width = max(width, body.horizontalAdvance(cell_text(row[index])))
            wanted.append(min(240.0, max(36.0, width)) + GUTTER)
        room = area.width() - 4
        total = sum(wanted)
        if total > room:
            # Too wide to show in full: every column gives up the same share, and its cells run on to more lines.
            floor = min(56.0, room / len(wanted))
            spare = room - floor * len(wanted)
            over = sum(max(0.0, width - floor) for width in wanted)
            wanted = [floor + (max(0.0, width - floor) / over * spare if over else 0.0) for width in wanted]
        else:
            wanted = [width + (room - total) * width / total for width in wanted]
        self.columns = [0.0]
        for width in wanted:
            self.columns.append(self.columns[-1] + width)
        order = list(range(len(data.rows)))
        if self.sort is not None:
            column, down = self.sort
            order.sort(key=lambda index: sort_key(data.rows[index][column]), reverse=down)
        # Sorting moves rows and changes no cell, so the wrapping is done once for a set of widths.
        signature = (id(data), tuple(round(width, 1) for width in wanted), tokens["font"], tokens["font_size"])
        if self._wrapped[0] != signature:
            wrapped = []
            for row in data.rows:
                cells = []
                for column, value in enumerate(row):
                    words, inner = cell_text(value), wanted[column] - GUTTER - 2
                    fits = self.numeric[column] or body.horizontalAdvance(words) <= inner
                    cells.append([words] if fits else paint.wrap(body, words, inner, MAX_LINES))
                wrapped.append(cells)
            self._wrapped = (signature, wrapped)
        self.rows = []
        spots, y = {}, 0.0
        for index in order:
            cells = self._wrapped[1][index]
            rect = QRectF(0, y, area.width(), max(len(lines) for lines in cells) * LINE + 8)
            self.rows.append((keys[index], rect, cells))
            if keys[index] is not None:
                spots[keys[index]] = rect
            y = rect.bottom()
        # The keys stay in the order the rows came in, however they are sorted on the screen.
        spots = {key: spots[key] for key in keys if key is not None}
        self.foot = FOOT if data.caption or len(data.rows) > 1 else 0
        self.head = QRectF(area.left(), area.top(), area.width(), HEAD)
        view = QRectF(area.left(), area.top() + HEAD, area.width(), max(0.0, area.height() - HEAD - self.foot))
        self.finish(view, spots, y)

    def _column(self, position: QPointF) -> Optional[int]:
        """The column whose name is under a point."""
        if not self.head.contains(position):
            return None
        x = position.x() - self.head.left()
        return next((index for index in range(len(self.data.columns)) if self.columns[index] <= x < self.columns[index + 1]), None)

    def mousePressEvent(self, event) -> None:
        column = self._column(event.position())
        if column is None or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        # Upwards, then downwards, then back to the order the rows came in.
        self.sort = (column, False) if self.sort is None or self.sort[0] != column else (column, True) if not self.sort[1] else None
        self.layout(self._area())
        self.update()
        self.scrolled.emit()  # the rows have moved, and so has whatever a line was touching

    def _cell(self, painter: QPainter, index: int, top: float, height: float, value: str) -> None:
        left, right = self.columns[index], self.columns[index + 1]
        flags = (Qt.AlignmentFlag.AlignRight if self.numeric[index] else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        paint.text(painter, QRectF(left + 6, top, right - left - GUTTER + 4, height), value, flags)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        painter.save()
        painter.translate(area.left(), area.top())
        painter.setFont(paint.font(tokens, -2, bold=True))
        for index, name in enumerate(data.columns):
            sorted_by = self.sort is not None and self.sort[0] == index
            painter.setPen(bright if sorted_by else dim)
            left, right = self.columns[index], self.columns[index + 1]
            if not sorted_by:
                self._cell(painter, index, 0, HEAD, name)
                continue
            # A small arrowhead beside the name: up for smallest first, down for largest first.
            width = min(painter.fontMetrics().horizontalAdvance(name) + 2, right - left - GUTTER - 8)
            x = right - GUTTER + 6 - width - 12 if self.numeric[index] else left + 6
            paint.text(painter, QRectF(x, 0, width, HEAD), name)
            tip, base = (HEAD / 2 - 3, HEAD / 2 + 3) if not self.sort[1] else (HEAD / 2 + 3, HEAD / 2 - 3)
            painter.setBrush(bright)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon([QPointF(x + width + 7, tip), QPointF(x + width + 3, base), QPointF(x + width + 11, base)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.restore()
        painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
        painter.drawLine(QPointF(area.left(), area.top() + HEAD - 0.5), QPointF(area.right(), area.top() + HEAD - 0.5))
        self.begin_view(painter)
        shown = int(len(self.rows) * self.populate + 0.999)
        for index, (key, rect, cells) in enumerate(self.rows[:shown]):
            if not self.visible(rect):
                continue
            lit = key is not None and self.highlight(painter, key, rect)
            if index and not lit:
                painter.setPen(QPen(paint.color(tokens["grid"]), 1))
                painter.drawLine(QPointF(0, rect.top()), QPointF(rect.right(), rect.top()))
            for column, lines in enumerate(cells):
                painter.setFont(paint.font(tokens, -1, bold=column == 0 and lit))
                painter.setPen(bright if column == 0 or lit else paint.color(tokens["text"], 0.86))
                for row, words in enumerate(lines):
                    self._cell(painter, column, rect.top() + 4 + row * LINE, LINE, words)
        if not data.rows:
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(dim)
            paint.text(painter, QRectF(6, 0, self.view.width() - 12, LINE + 8), "No rows.")
        self.end_view(painter)
        if self.foot:
            count = "1 row" if len(data.rows) == 1 else f"{len(data.rows)} rows"
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(dim)
            width = painter.fontMetrics().horizontalAdvance(count) + 8
            line = QRectF(area.left(), area.bottom() - FOOT + 2, area.width(), FOOT)
            paint.text(painter, QRectF(line.right() - width, line.top(), width, FOOT), count, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            paint.text(painter, QRectF(line.left(), line.top(), line.width() - width - 8, FOOT), data.caption)
