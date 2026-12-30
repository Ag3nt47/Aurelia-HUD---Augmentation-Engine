"""The command bar: one line to type to Aurelia, which also shows that it is listening."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from ..spatial.micro import Trail, small
from ..spatial.widgets import paint

HEIGHT = 54


class CommandBar(QWidget):
    said = Signal(str)
    closed = Signal()

    def __init__(self, tokens: dict[str, Any]) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Aurelia")
        self.tokens = tokens
        self.level, self.listening, self.about = 0.0, False, ""
        self.trail = Trail(8)
        self._history: list[str] = []
        self._back = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(50, 8, 16, 8)
        self.line = QLineEdit()
        self.line.setAccessibleName("Say something to Aurelia")
        self.line.setMaxLength(8000)
        self.line.returnPressed.connect(self._send)
        row.addWidget(self.line)
        self._style()

    def _style(self) -> None:
        self.line.setFont(paint.font(self.tokens, 2))
        self.line.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {self.tokens['text']}; selection-background-color: {self.tokens['accent']}; }}")

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self._style()
        self.update()

    def open(self, about: str = "", listening: bool = False, beside: Optional[QRectF] = None) -> None:
        self.about, self.listening = about, listening
        self.trail.clear()
        self.line.setPlaceholderText(("Listening. " if listening else "") + (f"Ask about “{about[:50]}”, or tell me what to do" if about else "Ask, or tell me what to do"))
        screen = (QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()
        width = min(680, screen.width() - 40)
        place = QRectF(screen.left() + (screen.width() - width) // 2, screen.top() + round(screen.height() * 0.2), width, HEIGHT)
        if beside is not None and beside.height() < screen.height() / 3 and place.intersects(beside.adjusted(-10, -40, 10, 30)):
            below = beside.bottom() + 36  # what is asked about stays in view
            place.moveTop(below if below + HEIGHT < screen.bottom() else beside.top() - HEIGHT - 48)
        self.setGeometry(place.toRect())
        self.show()
        self.raise_()
        self.activateWindow()
        self.line.setFocus()
        self._back = 0

    def set_level(self, level: float) -> None:
        self.level = level
        self.trail.add(level)
        self.update(0, 0, 50, HEIGHT)

    def heard(self, text: str) -> None:
        """What was understood, so that a mishearing is seen."""
        if self.isVisible():
            self.line.setText(text)

    def _send(self) -> None:
        text = self.line.text().strip()
        self.line.clear()
        self.dismiss()
        if text:
            self._history = [*[old for old in self._history if old != text], text][-50:]
            self.said.emit(text)

    def dismiss(self) -> None:
        if self.isVisible():
            self.hide()
            self.listening = False
            self.closed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._history:
            self._back = max(0, min(len(self._history), self._back + (1 if event.key() == Qt.Key.Key_Up else -1)))
            self.line.setText(self._history[-self._back] if self._back else "")
        else:
            super().keyPressEvent(event)

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = paint.shell(QRectF(self.rect()).adjusted(1, 1, -1, -1), tokens)
        painter.fillPath(outline, paint.color(tokens["backing"], 0.96))
        painter.setPen(QPen(paint.color(tokens["border"]), 1.6))
        painter.drawPath(outline)
        tone = paint.color(tokens["accent"])
        middle = QRectF(17, HEIGHT / 2 - 9, 18, 18)
        if self.listening and small.on:         # what the microphone hears, as it comes
            paint.wave(painter, QRectF(12, HEIGHT / 2 - 11, 32, 22), self.trail.levels, tone)
            painter.end()
            return
        painter.setPen(QPen(tone, 2))
        painter.drawEllipse(middle)
        reach = 3 + 6 * self.level if self.listening else 3
        painter.setBrush(tone)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(middle.center(), reach, reach)
        painter.end()
