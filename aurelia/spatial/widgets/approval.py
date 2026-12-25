"""A request for the person's say: what would happen, how risky it is, how to undo it.

Showing one approves nothing, and neither does answering it. The answer is reported to the app
that asked, exactly as a choice in an action deck is; whatever that app then wants done still
goes through Aurelia's own approval path. A command on the card is text to read.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from ..schema import APPROVAL_CHOICES
from . import paint
from .card import CardContent

LINE = 17
SMALL = 15
BUTTON = 30
GAP = 8
NOTE = 30
LABELS = {"approve_once": "Approve once", "approve_session": "Approve for this session", "reject": "Reject"}
RISK_SEVERITY = {"low": "neutral", "medium": "warning", "high": "critical"}
#: The same promise the action deck makes, in the same words.
PROMISE = "Your answer is reported to the app that asked and does nothing else. It approves and runs nothing here."


class ApprovalView(CardContent):
    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        self.chosen: Optional[str] = None   # an answer id once given; "" when it can no longer be given

    def fresh_data(self) -> None:
        # A newer version asks something else, so the answer to the old one does not stand for it.
        self.chosen = None

    def close_answers(self) -> None:
        if self.chosen is None:
            self.chosen = ""
            self.update()

    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        width = area.width() - 8
        body, small = paint.metrics(tokens, -1), paint.metrics(tokens, -2)
        self.parts: list[tuple[str, float, list[str], str]] = []   # kind, top, lines, label
        y = 0.0
        asks = paint.wrap(paint.metrics(tokens, 0, bold=True), data.action, width)
        self.parts.append(("action", y, asks, ""))
        y += len(asks) * (LINE + 1) + 6
        if data.command:
            rows = paint.wrap(small, data.command.rstrip("\n"), width - 18)
            self.parts.append(("command", y, rows, ""))
            y += len(rows) * SMALL + 14
        for detail in data.details:
            rows = paint.wrap(body, detail, width - 14)
            self.parts.append(("detail", y, rows, ""))
            y += len(rows) * LINE + 2
        for label, value in (("Affects", data.blast_radius), ("To undo", data.rollback)):
            if value:
                rows = paint.wrap(body, value, width - 66)
                self.parts.append(("fact", y + 3, rows, label))
                y += len(rows) * LINE + 5
        self.promise = paint.wrap(paint.metrics(tokens, -3), PROMISE, area.width(), 2)
        note = len(self.promise) * 14 + 4
        row = area.bottom() - note - BUTTON
        # The middle answer has the longest words, so it gets the widest button.
        unit = (area.width() - 2 * GAP) / 10
        widths = (unit * 2.9, unit * 4.9, unit * 2.2)
        self.buttons, x = {}, area.left()
        for choice, wide in zip(APPROVAL_CHOICES, widths):
            self.buttons[choice] = QRectF(x, row, wide, BUTTON)
            x += wide + GAP
        head = 24
        view = QRectF(area.left(), area.top() + head, area.width(), max(0.0, row - 8 - area.top() - head))
        self.finish(view, {}, y)

    # The keys are the three answers. They sit under the part that scrolls, not in it.
    def _sync(self) -> None:
        self.regions = dict(self.buttons)

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        return self.regions.get(key)

    def _hit(self, position: QPointF) -> Optional[str]:
        return next((key for key, rect in self.buttons.items() if rect.contains(position)), None)

    def mousePressEvent(self, event) -> None:
        key = self._hit(event.position())
        if key is None or event.button() != Qt.MouseButton.LeftButton or self.chosen is not None:
            return
        # One answer per card, sent once, and reported the way an action deck's choice is.
        self.chosen = key
        self.update()
        self.action.emit(key)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        risk = paint.color(tokens["severity"][RISK_SEVERITY[data.risk]])
        # How much is being asked for, as a word first.
        word = f"{data.risk.upper()} RISK"
        painter.setFont(paint.font(tokens, -2, bold=True))
        width = painter.fontMetrics().horizontalAdvance(word) + 14
        badge = QRectF(area.left(), area.top() + 1, width, 18)
        painter.fillRect(badge, paint.color(risk.name(), 0.16))
        painter.setPen(QPen(risk, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(badge)
        painter.setPen(bright)
        paint.text(painter, badge, word, Qt.AlignmentFlag.AlignCenter)
        painter.setFont(paint.font(tokens, -2))
        painter.setPen(dim)
        paint.text(painter, QRectF(badge.right() + 8, badge.top(), area.right() - badge.right() - 8, 18), "asks for your say")
        self.begin_view(painter)
        for kind, top, rows, label in self.parts:
            if kind == "action":
                painter.setFont(paint.font(tokens, 0, bold=True))
                painter.setPen(bright)
                paint.lines(painter, 0, top, self.view.width() - 8, rows, LINE + 1)
            elif kind == "command":
                box = QRectF(0, top, self.view.width() - 8, len(rows) * SMALL + 8)
                painter.fillRect(box, paint.color(tokens["backing"], 0.75))
                painter.fillRect(QRectF(0, top, 2, box.height()), dim)
                painter.setFont(paint.font(tokens, -2))
                painter.setPen(paint.color(tokens["text"], 0.9))
                paint.lines(painter, 10, top + 4, box.width() - 14, rows, SMALL)
            elif kind == "detail":
                painter.setFont(paint.font(tokens, -1))
                painter.setPen(dim)
                paint.text(painter, QRectF(0, top, 12, LINE), "–")
                painter.setPen(paint.color(tokens["text"], 0.9))
                paint.lines(painter, 14, top, self.view.width() - 22, rows, LINE)
            else:
                painter.setFont(paint.font(tokens, -2, bold=True))
                painter.setPen(dim)
                paint.text(painter, QRectF(0, top, 60, LINE), label)
                painter.setFont(paint.font(tokens, -1))
                painter.setPen(paint.color(tokens["text"], 0.9))
                paint.lines(painter, 62, top, self.view.width() - 70, rows, LINE)
        self.end_view(painter)
        tones = {"approve_once": tokens["accent"], "approve_session": tokens["text_dim"], "reject": tokens["severity"]["critical"]}
        for choice in APPROVAL_CHOICES:
            spent = self.chosen is not None and self.chosen != choice
            lit = choice == self.chosen or (self.chosen is None and (choice == self._hover or choice in self.marks))
            paint.button(painter, self.buttons[choice], LABELS[choice], tokens, paint.color(tones[choice]), lit=lit, spent=spent,
                         ticked=choice == self.chosen)
        painter.setFont(paint.font(tokens, -3))
        painter.setPen(dim)
        paint.lines(painter, area.left(), area.bottom() - len(self.promise) * 14, area.width(), self.promise, 14)
