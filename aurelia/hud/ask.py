"""Aurelia's own question before it does something that matters.

It is a window of its own kind, which no app on the scene bus can open: a card from a provider only
reports an answer, while a yes here lets the action happen. It shows everything the yes covers,
word for word. The buttons wake after a moment, so a click meant for something else is not a yes.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from ..control.operator import Ask
from ..spatial.widgets import paint

WAKE_MS = 650
WAIT_MS = 180_000


class AskCard(QWidget):
    def __init__(self, ask: Ask, tokens: dict[str, Any], answered: Callable[[str], None]) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Aurelia asks")
        self.setAccessibleName(f"Aurelia asks: {ask.title}")
        self.ask, self.tokens, self._answered = ask, tokens, answered
        self._open = True
        tone = {"low": tokens["accent"], "medium": tokens["severity"]["warning"], "high": tokens["severity"]["critical"]}[ask.risk]
        self._tone = tone
        self.setStyleSheet(
            f"QLabel {{ color: {tokens['text']}; background: transparent; }}"
            f"QPlainTextEdit {{ color: {tokens['text']}; background: rgba(0,0,0,110); border: 1px solid {tone}; padding: 5px; }}"
            f"QPushButton {{ color: {tokens['text']}; background: rgba(255,255,255,14); border: 1px solid {tokens['text_dim']}; padding: 7px 14px; }}"
            f"QPushButton:hover, QPushButton:focus {{ border: 1px solid {tokens['accent']}; background: rgba(255,255,255,34); }}"
            f"QPushButton:disabled {{ color: {tokens['text_dim']}; }}")
        inside = QVBoxLayout(self)
        inside.setContentsMargins(22, 16, 22, 16)
        inside.setSpacing(9)
        head = QLabel(f"MAY I?   {ask.risk.upper()} RISK")
        head.setFont(paint.font(tokens, -1, bold=True))
        head.setStyleSheet(f"color: {tone};")
        title = self._label(ask.title, 2, True)
        inside.addWidget(head)
        inside.addWidget(title)
        whole = QPlainTextEdit(ask.command)
        whole.setReadOnly(True)
        whole.setFont(paint.font(tokens))
        whole.setAccessibleName("Exactly what will be done")
        rows = min(10, max(1, len(paint.wrap(paint.metrics(tokens), ask.command, 480, 11))))
        whole.setFixedHeight(int(rows * paint.metrics(tokens).lineSpacing()) + 24)
        inside.addWidget(whole)
        for line in (*ask.details, f"To undo it: {ask.undo}" if ask.undo else ""):
            if line:
                inside.addWidget(self._label(line, -1))
        row = QHBoxLayout()
        row.setSpacing(9)
        self.buttons: dict[str, QPushButton] = {}
        for answer, words in (("once", "Yes, this once"), ("session", "Yes, until I quit"), ("no", "No")):
            if answer == "session" and not ask.allow_session:
                continue
            button = QPushButton(words)
            button.setFont(paint.font(tokens, 0, bold=answer == "once"))
            button.setEnabled(answer == "no")
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, answer=answer: self.answer(answer))
            self.buttons[answer] = button
            row.addWidget(button)
        inside.addLayout(row)
        self.setFixedWidth(540)
        QTimer.singleShot(WAKE_MS, self, self._wake)
        QTimer.singleShot(WAIT_MS, self, lambda: self.answer("no"))

    def _label(self, words: str, delta: float, bold: bool = False) -> QLabel:
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setText(words)
        label.setWordWrap(True)
        label.setFont(paint.font(self.tokens, delta, bold))
        return label

    def _wake(self) -> None:
        for button in self.buttons.values():
            button.setEnabled(True)

    def place(self) -> None:
        self.adjustSize()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        x, y = screen.right() - self.width() - 26, screen.top() + 40
        if self.ask.rect is not None:
            # Beside what it is about, never over it: the person should see both.
            from ..reticle import space
            about = space.from_pixels(self.ask.rect)
            mine = QRectF(x, y, self.width(), self.height())
            if mine.intersects(about.adjusted(-20, -20, 20, 20)):
                x = screen.left() + 26
        self.move(int(x), int(y))

    def answer(self, answer: str) -> None:
        if self._open:
            self._open = False
            self.hide()
            self._answered(answer)
            self.deleteLater()

    def closeEvent(self, event) -> None:
        self.answer("no")

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.answer("no")
        else:
            super().keyPressEvent(event)

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = paint.shell(QRectF(self.rect()).adjusted(1, 1, -1, -1), self.tokens)
        painter.fillPath(outline, paint.color(self.tokens["backing"], 0.97))
        painter.setPen(QPen(paint.color(self._tone), 2))
        painter.drawPath(outline)
        painter.end()


class Asker:
    """Shows one question at a time and hands back the answer. Used on the drawing thread."""

    def __init__(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.card: Optional[AskCard] = None

    def show(self, ask: Ask, answered: Callable[[str], None]) -> AskCard:
        self.dismiss()

        def done(answer: str) -> None:
            self.card = None
            answered(answer)

        self.card = AskCard(ask, self.tokens, done)
        self.card.place()
        self.card.show()
        self.card.raise_()
        return self.card

    def dismiss(self) -> None:
        if self.card is not None:
            self.card.answer("no")
