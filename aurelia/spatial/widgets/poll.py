"""A vote. What is picked is reported to the app that asked and decides nothing by itself."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .card import CardContent

LINE = 17
SMALL = 14
BUTTON = 28
FOOT = BUTTON + 10


class PollView(CardContent):
    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        self.picked: list[str] = []
        #: None while it can still be answered, "sent" once it has been, "closed" when it is only for reading.
        self.done: Optional[str] = None
        self._hot = False

    def fresh_data(self) -> None:
        # A newer version is a new question: nothing picked for the old one carries over.
        self.picked, self.done = [], None

    def close_answers(self) -> None:
        self.done = self.done or "closed"
        self.update()

    def layout(self, area: QRectF) -> None:
        tokens = self.tokens
        body, small = paint.metrics(tokens, -1), paint.metrics(tokens, -3)
        self.question = paint.wrap(paint.metrics(tokens, 0, bold=True), self.data.question, area.width(), 4)
        head = len(self.question) * (LINE + 1) + 6
        self.rows = []
        spots, y = {}, 0.0
        for option in self.data.options:
            labels = paint.wrap(body, option.label, area.width() - 34, 2)
            notes = paint.wrap(small, option.note, area.width() - 34, 1) if option.note else []
            rect = QRectF(0, y, area.width(), 6 + len(labels) * LINE + len(notes) * SMALL + 4)
            self.rows.append((option, rect, labels, notes))
            spots[option.id] = rect
            y = rect.bottom()
        self.send = QRectF(area.left(), area.bottom() - BUTTON, 130, BUTTON)
        view = QRectF(area.left(), area.top() + head, area.width(), max(0.0, area.height() - head - FOOT))
        self.finish(view, spots, y)

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        hot = self.send.contains(event.position())
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.done:
            return
        if self.send.contains(event.position()):
            if self.picked:
                self.done = "sent"
                self.update()
                # In the order the options are listed, whatever order they were picked in.
                self.answer.emit("vote", {"options": [option.id for option in self.data.options if option.id in self.picked]})
            return
        key = self._hit(event.position())
        if key is None:
            return
        if self.data.multiple:
            self.picked = [one for one in self.picked if one != key] if key in self.picked else self.picked + [key]
        else:
            self.picked = [key]
        self.update()

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright, accent = paint.color(tokens["text_dim"]), paint.color(tokens["text"]), paint.color(tokens["accent"])
        painter.setFont(paint.font(tokens, 0, bold=True))
        painter.setPen(bright)
        paint.lines(painter, area.left(), area.top(), area.width(), self.question, LINE + 1)
        self.begin_view(painter)
        shown = int(len(self.rows) * self.populate + 0.999)
        for option, rect, labels, notes in self.rows[:shown]:
            if not self.visible(rect):
                continue
            chosen = option.id in self.picked
            if chosen:
                painter.fillRect(rect.adjusted(0, 1, 0, -1), paint.color(tokens["accent"], 0.10))
            self.highlight(painter, option.id, rect)
            # A ring for one answer, a box for several, filled when picked.
            centre = QPointF(13, rect.top() + 6 + LINE / 2)
            painter.setPen(QPen(accent if chosen else dim, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if data.multiple:
                painter.drawRect(QRectF(centre.x() - 6, centre.y() - 6, 12, 12))
                if chosen:
                    paint.state_mark(painter, centre, "done", accent, 4)
            else:
                painter.drawEllipse(centre, 6.5, 6.5)
                if chosen:
                    painter.setBrush(accent)
                    painter.drawEllipse(centre, 3.2, 3.2)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setFont(paint.font(tokens, -1, bold=chosen))
            painter.setPen(paint.color(tokens["text"], 0.5 if self.done and not chosen else 1.0))
            paint.lines(painter, 28, rect.top() + 6, rect.width() - 34, labels, LINE)
            if notes:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.lines(painter, 28, rect.top() + 6 + len(labels) * LINE, rect.width() - 34, notes, SMALL)
        self.end_view(painter)
        count = len(self.picked)
        if self.done == "sent":
            label = "Sent · 1 option" if count == 1 else f"Sent · {count} options"
        else:
            label = "Send vote"
        paint.button(painter, self.send, label, tokens, accent, lit=self.done == "sent" or (self._hot and bool(self.picked) and not self.done),
                     spent=self.done == "closed" or (not self.picked and not self.done))
        painter.setFont(paint.font(tokens, -3))
        painter.setPen(dim)
        note = ("Reported to the app that asked." if self.done == "sent" else "This vote is over." if self.done
                else "Pick any that apply." if data.multiple else "Pick one.")
        paint.text(painter, QRectF(self.send.right() + 10, self.send.top(), area.right() - self.send.right() - 10, BUTTON), note)
