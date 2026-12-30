"""Proposed changes, each to be accepted or rejected, and the decisions sent together.

Nothing is changed here. The decisions are reported to the app that proposed the changes.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .card import CardContent

HEAD = 24
LINE = 15
BUTTON = 28
FOOT = BUTTON + 10
CHOICE_W, CHOICE_H = 58, 19
WORD = {"accept": "Accept", "reject": "Reject"}


class DiffView(CardContent):
    #: False for changes that are only shown, with nobody who waits for a decision: then there are no switches and no buttons.
    asks = True

    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        self.choices: dict[str, str] = {}      # change id → "accept" | "reject"
        self.done: Optional[str] = None        # None, "sent" or "closed"
        self._hot: Optional[str] = None

    def fresh_data(self) -> None:
        # Decisions made on the earlier version do not carry over to changes that may now read differently.
        self.choices, self.done = {}, None

    def close_answers(self) -> None:
        self.done = self.done or "closed"
        self.update()

    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        mono = paint.metrics(tokens, -2)
        self.head = HEAD if data.subject else 0
        width = area.width() - 8
        self.blocks = []
        self.toggles: dict[tuple[str, str], QRectF] = {}
        spots, y = {}, 0.0
        for change in data.changes:
            before = paint.wrap(mono, change.before.rstrip("\n"), width - 26) if change.before else []
            after = paint.wrap(mono, change.after.rstrip("\n"), width - 26) if change.after else []
            height = 26 + (len(before) * LINE + 4 if before else 0) + (len(after) * LINE + 4 if after else 0) + 6
            rect = QRectF(0, y, width, height)
            self.blocks.append((change, rect, before, after))
            spots[change.id] = rect
            for index, choice in enumerate(("accept", "reject") if self.asks else ()):
                self.toggles[(change.id, choice)] = QRectF(width - (2 - index) * (CHOICE_W + 4), y + 4, CHOICE_W, CHOICE_H)
            y += height + 4
        row = area.bottom() - BUTTON
        self.buttons = {"accept_all": QRectF(area.left(), row, 92, BUTTON), "reject_all": QRectF(area.left() + 98, row, 92, BUTTON),
                        "send": QRectF(area.right() - 150, row, 150, BUTTON)} if self.asks else {}
        view = QRectF(area.left(), area.top() + self.head, area.width(), max(0.0, area.height() - self.head - (FOOT if self.asks else 0)))
        self.finish(view, spots, max(0.0, y - 4))

    def decided(self) -> bool:
        return all(change.id in self.choices for change in self.data.changes)

    def _control(self, position: QPointF) -> Optional[tuple[str, ...]]:
        """The button or the accept/reject switch under a point."""
        for name, rect in self.buttons.items():
            if rect.contains(position):
                return (name,)
        if self.view.contains(position):
            inside = QPointF(position.x() - self.view.left(), position.y() - self.view.top() + self.scroll)
            for (change_id, choice), rect in self.toggles.items():
                if rect.contains(inside):
                    return (change_id, choice)
        return None

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        control = self._control(event.position())
        hot = "/".join(control) if control else None
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        control = self._control(event.position())
        if control is None:
            super().mousePressEvent(event)  # a click on a change itself locks the focus on it, as anywhere
            return
        if self.done:
            return
        if control == ("send",):
            if self.decided():
                self.done = "sent"
                self.answer.emit("apply_changes", {
                    "accepted": [change.id for change in self.data.changes if self.choices[change.id] == "accept"],
                    "rejected": [change.id for change in self.data.changes if self.choices[change.id] == "reject"]})
        elif control in (("accept_all",), ("reject_all",)):
            self.choices = {change.id: control[0].split("_")[0] for change in self.data.changes}
        else:
            change_id, choice = control
            # A second click on the same switch takes the decision back.
            if self.choices.get(change_id) == choice:
                del self.choices[change_id]
            else:
                self.choices[change_id] = choice
        self.update()

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        gone, come = paint.state_color(tokens, "reject"), paint.state_color(tokens, "accept")
        if data.subject:
            count = "1 change" if len(data.changes) == 1 else f"{len(data.changes)} changes"
            painter.setFont(paint.font(tokens, -2))
            width = painter.fontMetrics().horizontalAdvance(count) + 6
            painter.setPen(dim)
            paint.text(painter, QRectF(area.right() - width, area.top(), width, HEAD - 4), count, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(bright)
            paint.text(painter, QRectF(area.left(), area.top(), area.width() - width - 8, HEAD - 4), data.subject)
        self.begin_view(painter)
        shown = int(len(self.blocks) * self.populate + 0.999)
        for change, rect, before, after in self.blocks[:shown]:
            if not self.visible(rect):
                continue
            choice = self.choices.get(change.id)
            painter.fillRect(rect, paint.inset(tokens))
            if not self.highlight(painter, change.id, rect):
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(paint.color(tokens["grid"]), 1))
                painter.drawRect(rect)
            # The heading, then the two switches at the trailing edge.
            room = rect.width() - (2 * (CHOICE_W + 4) if self.asks else 0) - 14
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(bright)
            heading = change.heading or change.id
            width = min(painter.fontMetrics().horizontalAdvance(heading) + 4, room)
            paint.text(painter, QRectF(8, rect.top() + 2, width, 22), heading)
            if change.note and room - width > 40:
                painter.setFont(paint.font(tokens, -3))
                painter.setPen(dim)
                paint.text(painter, QRectF(8 + width + 6, rect.top() + 3, room - width - 6, 22), change.note)
            for value in ("accept", "reject") if self.asks else ():
                box = self.toggles[(change.id, value)]
                tone = come if value == "accept" else gone
                on = choice == value
                hot = self._hot == f"{change.id}/{value}" and not self.done
                painter.fillRect(box, paint.color(tone.name(), 0.30 if on else 0.16 if hot else 0.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(paint.color(tone.name(), 1.0 if on or hot else 0.55 if not self.done else 0.25), 1.5 if on else 1.0))
                painter.drawRect(box)
                painter.setFont(paint.font(tokens, -3, bold=on))
                painter.setPen(paint.color(tokens["text"], 1.0 if on else 0.75 if not self.done else 0.4))
                if on:
                    paint.state_mark(painter, QPointF(box.left() + 9, box.center().y()), value, tone, 3.2)
                paint.text(painter, box.adjusted(15 if on else 2, 0, -2, 0), WORD[value], Qt.AlignmentFlag.AlignCenter)
            y = rect.top() + 26
            painter.setFont(paint.font(tokens, -2))
            # What goes is marked with a minus, what comes with a plus; the wash only repeats the sign.
            for sign, rows, tone in (("−", before, gone), ("+", after, come)):
                if not rows:
                    continue
                block = QRectF(6, y, rect.width() - 12, len(rows) * LINE + 2)
                painter.fillRect(block, paint.color(tone.name(), 0.11))
                painter.fillRect(QRectF(block.left(), block.top(), 2, block.height()), tone)
                # Only the lines on show are drawn: a change can be thousands of lines long.
                first = max(0, int((self.scroll - block.top()) // LINE) - 1)
                last = min(len(rows), int((self.scroll + self.view.height() - block.top()) // LINE) + 2)
                for index in range(first, last):
                    row = rows[index]
                    line = QRectF(block.left() + 6, block.top() + 1 + index * LINE, block.width() - 10, LINE)
                    painter.setPen(tone)
                    paint.text(painter, QRectF(line.left(), line.top(), 12, LINE), sign)
                    painter.setPen(bright)
                    paint.text(painter, line.adjusted(14, 0, 0, 0), row)
                y = block.bottom() + 2
        self.end_view(painter)
        if not self.asks:
            return
        accepted = sum(1 for choice in self.choices.values() if choice == "accept")
        rejected = len(self.choices) - accepted
        accent = paint.color(tokens["accent"])
        ready = self.decided() and not self.done
        if self.done == "sent":
            label = f"Sent · {accepted} accepted, {rejected} rejected"
            box = QRectF(area.left(), self.buttons["send"].top(), area.width(), BUTTON)
            paint.button(painter, box, label, tokens, accent, lit=True)
            return
        for name, word in (("accept_all", "Accept all"), ("reject_all", "Reject all")):
            paint.button(painter, self.buttons[name], word, tokens, paint.color(tokens["text_dim"]), lit=self._hot == name and not self.done, spent=bool(self.done))
        paint.button(painter, self.buttons["send"], "Send decisions", tokens, accent, lit=ready and self._hot == "send", spent=not ready)
        painter.setFont(paint.font(tokens, -3))
        painter.setPen(dim)
        note = "This review is over." if self.done else f"{len(self.choices)} of {len(data.changes)} decided"
        gap = QRectF(self.buttons["reject_all"].right() + 8, self.buttons["send"].top(), self.buttons["send"].left() - self.buttons["reject_all"].right() - 16, BUTTON)
        paint.text(painter, gap, note, Qt.AlignmentFlag.AlignCenter)


class ReadDiff(DiffView):
    """Changes to be read, and nothing to decide."""
    asks = False
