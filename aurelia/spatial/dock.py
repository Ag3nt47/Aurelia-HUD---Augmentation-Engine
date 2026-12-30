"""The edge dock and the caption bar.

The dock is a short column of pills on the right edge of the screen: storylines that are waiting
(held during quiet hours), a hypothesis still being checked, and storylines that were resolved.
The caption bar is where a briefing is read: the sentence being said, which beat it is, where
the facts came from, and the controls to pause, step or silence it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .widgets import paint

PILL_W, PILL_H, PILL_GAP = 380, 34, 6
STATE_TAG = {"held": "NEW", "triage": "TRIAGE", "resolved": "DONE", "expired": "EXPIRED"}
_FLAGS = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
          | Qt.WindowType.WindowDoesNotAcceptFocus)


@dataclass
class Pill:
    storyline_id: str
    text: str
    state: str = "resolved"
    severity: str = "info"


def _screen_rect(screen: Optional[QRect]) -> QRect:
    if screen is not None:
        return screen
    primary = QGuiApplication.primaryScreen()
    return primary.availableGeometry() if primary else QRect(0, 0, 1280, 720)


class EdgeDock(QWidget):
    pill_clicked = Signal(str)
    pill_dismissed = Signal(str)

    def __init__(self, tokens: dict[str, Any], screen: Optional[QRect] = None, limit: int = 8) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.tokens, self._screen, self._limit = tokens, screen, limit
        self.pills: list[Pill] = []
        self.away = False  # nothing is shown for now
        self._hover: Optional[int] = None

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.update()

    def put(self, pill: Pill) -> None:
        """Adds a pill, or replaces the one for the same storyline. The newest is at the top."""
        self.pills = [pill] + [other for other in self.pills if other.storyline_id != pill.storyline_id]
        del self.pills[self._limit:]
        self._arrange()

    def remove(self, storyline_id: str) -> None:
        self.pills = [pill for pill in self.pills if pill.storyline_id != storyline_id]
        self._arrange()

    def _arrange(self) -> None:
        if not self.pills:
            self.hide()
            return
        if self.away:
            return
        screen = _screen_rect(self._screen)
        height = len(self.pills) * (PILL_H + PILL_GAP) - PILL_GAP
        self.setGeometry(screen.right() - PILL_W - 12, screen.bottom() - height - 12, PILL_W, height)      # the corner: a column of windows stands above it
        self.show()
        self.update()

    def refresh(self) -> None:
        self._arrange()

    def home(self, storyline_id: Optional[str] = None) -> QPointF:
        """Where a storyline's pill is, or will appear: where its windows retract to."""
        screen = _screen_rect(self._screen)
        index = next((i for i, pill in enumerate(self.pills) if pill.storyline_id == storyline_id), None)
        if index is None or not self.isVisible():
            return QPointF(screen.right() - 12, screen.bottom() - 12 - PILL_H / 2)
        return QPointF(self.geometry().left(), self.geometry().top() + index * (PILL_H + PILL_GAP) + PILL_H / 2)

    def _index_at(self, y: float) -> Optional[int]:
        index, inside = divmod(int(y), PILL_H + PILL_GAP)
        return index if 0 <= index < len(self.pills) and inside < PILL_H else None

    def mouseMoveEvent(self, event) -> None:
        hover = self._index_at(event.position().y())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = None
        self.update()

    def mousePressEvent(self, event) -> None:
        index = self._index_at(event.position().y())
        if index is None:
            return
        pill = self.pills[index]
        # The cross at the end of a pill, or a right click anywhere on it, puts it away.
        if event.button() == Qt.MouseButton.RightButton or event.position().x() > PILL_W - 26:
            self.pill_dismissed.emit(pill.storyline_id)
        elif event.button() == Qt.MouseButton.LeftButton:
            self.pill_clicked.emit(pill.storyline_id)

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        for index, pill in enumerate(self.pills):
            rect = QRectF(0.5, index * (PILL_H + PILL_GAP) + 0.5, PILL_W - 1, PILL_H - 1)
            tone = paint.color(tokens["severity"].get(pill.severity, tokens["accent"]))
            outline = paint.shell(rect, {**tokens, "chamfer": min(8, tokens.get("chamfer", 0))})
            painter.fillPath(outline, paint.color(tokens["backing"], 0.94))
            painter.setPen(QPen(paint.color(tokens["accent"] if index == self._hover else tokens["border"]), float(tokens["border_width"])))
            painter.drawPath(outline)
            painter.fillRect(QRectF(rect.left() + 1, rect.top() + 6, 3, rect.height() - 12), tone)
            tag = STATE_TAG.get(pill.state, "")
            painter.setFont(paint.font(tokens, -3, bold=True))
            painter.setPen(tone if pill.state != "resolved" else paint.color(tokens["text_dim"]))
            tag_width = painter.fontMetrics().horizontalAdvance(tag) + 10
            paint.text(painter, QRectF(rect.left() + 10, rect.top(), tag_width, rect.height()), tag)
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(paint.color(tokens["text"]))
            paint.text(painter, QRectF(rect.left() + 12 + tag_width, rect.top(), rect.width() - tag_width - 40, rect.height()), pill.text)
            painter.setPen(QPen(paint.color(tokens["text_dim"]), 1.2))
            centre = QPointF(rect.right() - 14, rect.center().y())
            painter.drawLine(centre + QPointF(-3.5, -3.5), centre + QPointF(3.5, 3.5))
            painter.drawLine(centre + QPointF(-3.5, 3.5), centre + QPointF(3.5, -3.5))
        painter.end()


CONTROLS = ("back", "pause", "next", "mute", "stop")
BAR_W, BAR_H = 760, 74
_WRAP = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
TYPE_MS = 7


class CaptionBar(QWidget):
    """The briefing, in words, at the bottom of the screen."""

    control = Signal(str)  # one of CONTROLS

    def __init__(self, tokens: dict[str, Any], screen: Optional[QRect] = None, *, motion: bool = True) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.tokens, self._screen, self.motion = tokens, screen, motion
        self.tag, self.sentence, self.footnote = "AURELIA", "", ""
        self.paused = self.muted = False
        self.controls = True
        self._top = 26
        self.away = False  # nothing is shown for now
        self._typed = 0
        self._room = 34.0
        self._hot: Optional[str] = None
        self._typing = QTimer(self)
        self._typing.setInterval(TYPE_MS)
        self._typing.timeout.connect(self._type)
        self._linger = QTimer(self)
        self._linger.setSingleShot(True)
        self._linger.timeout.connect(self.hide)

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.update()

    def say(self, sentence: str, tag: str = "AURELIA", footnote: str = "", *, controls: bool = True, linger_ms: int = 0) -> None:
        """Shows one sentence. ``linger_ms`` hides the bar by itself (a hypothesis, a notice)."""
        self.sentence, self.tag, self.footnote, self.controls = sentence, tag, footnote, controls
        self._typed = 0 if self.motion else len(sentence)
        screen = _screen_rect(self._screen)
        width = min(BAR_W, screen.width() - 40)
        room = QFontMetricsF(paint.font(self.tokens, 1)).boundingRect(QRectF(0, 0, width - 33, 2000), _WRAP, sentence).height()
        self._room = min(room + 2, screen.height() * 0.4)  # as tall as the sentence needs, and no taller than is sensible
        self._top = 36 if controls else 26           # under the buttons, which a long line would run into
        height = max(BAR_H, round(self._top + self._room + (20 if footnote else 10)))
        self.setGeometry(screen.left() + (screen.width() - width) // 2, screen.bottom() - height - 18, width, height)
        if not self.away:
            self.show()
            self.raise_()
        self._typing.start() if self.motion else self._typing.stop()
        self._linger.start(linger_ms) if linger_ms else self._linger.stop()
        self.update()

    @staticmethod
    def place(screen: QRect) -> QRect:
        """Where a sentence of two lines goes, for windows to stay clear of."""
        width, height = min(BAR_W, screen.width() - 40), BAR_H + 32
        return QRect(screen.left() + (screen.width() - width) // 2, screen.bottom() - height - 18, width, height)

    def set_state(self, *, paused: bool, muted: bool) -> None:
        self.paused, self.muted = paused, muted
        self.update()

    def _type(self) -> None:
        self._typed = min(len(self.sentence), self._typed + 2)
        if self._typed >= len(self.sentence):
            self._typing.stop()
        self.update()

    def _buttons(self) -> dict[str, QRectF]:
        if not self.controls:
            return {}
        size, right = 24.0, self.width() - 12.0
        return {name: QRectF(right - (len(CONTROLS) - index) * (size + 4), 8, size, size) for index, name in enumerate(CONTROLS)}

    def mouseMoveEvent(self, event) -> None:
        hot = next((name for name, rect in self._buttons().items() if rect.contains(event.position())), None)
        if hot != self._hot:
            self._hot = hot
            self.update()

    def leaveEvent(self, event) -> None:
        self._hot = None
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        for name, rect in self._buttons().items():
            if rect.contains(event.position()):
                self.control.emit(name)
                return

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = paint.shell(rect, tokens)
        painter.fillPath(outline, paint.color(tokens["panel"]))
        painter.setPen(QPen(paint.color(tokens["border"]), float(tokens["border_width"])))
        painter.drawPath(outline)
        buttons = self._buttons()
        right = (min(button.left() for button in buttons.values()) - 10) if buttons else rect.right() - 14
        painter.setFont(paint.font(tokens, -2, bold=True))
        painter.setPen(paint.color(tokens["accent"]))
        paint.text(painter, QRectF(16, 8, right - 16, 18), f"{self.tag}  ▸")
        words = QRectF(16, self._top, rect.width() - 32, self._room)
        if event.region().intersects(words.toAlignedRect()):    # not when only the waveform above them moved
            painter.setFont(paint.font(tokens, 1))
            painter.setPen(paint.color(tokens["text"]))
            painter.drawText(words, _WRAP, self.sentence[:self._typed])
        if self.footnote:
            painter.setFont(paint.font(tokens, -3))
            painter.setPen(paint.color(tokens["text_dim"]))
            paint.text(painter, QRectF(16, rect.bottom() - 16, rect.width() - 32, 14), self.footnote)
        for name, box in buttons.items():
            lit = name == self._hot or (name == "mute" and self.muted) or (name == "pause" and self.paused)
            tone = paint.color(tokens["accent"] if lit else tokens["text_dim"])
            painter.setPen(QPen(tone, 1))
            painter.setBrush(paint.color(tokens["accent"], 0.16) if lit else Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
            self._glyph(painter, name, box, tone)
        painter.end()

    def _glyph(self, painter: QPainter, name: str, box: QRectF, tone) -> None:
        """Drawn, not typed: a symbol font may be missing, a line never is."""
        c = box.center()
        painter.setPen(QPen(tone, 1.6))
        painter.setBrush(tone)
        if name == "pause" and not self.paused:
            painter.drawLine(c + QPointF(-3, -5), c + QPointF(-3, 5))
            painter.drawLine(c + QPointF(3, -5), c + QPointF(3, 5))
        elif name == "pause":
            painter.drawPolygon([c + QPointF(-4, -6), c + QPointF(6, 0), c + QPointF(-4, 6)])
        elif name in ("next", "back"):
            s = 1 if name == "next" else -1
            painter.drawPolygon([c + QPointF(-5 * s, -5), c + QPointF(2 * s, 0), c + QPointF(-5 * s, 5)])
            painter.drawLine(c + QPointF(5 * s, -5), c + QPointF(5 * s, 5))
        elif name == "mute":
            painter.drawPolygon([c + QPointF(-6, -2), c + QPointF(-2, -2), c + QPointF(3, -6), c + QPointF(3, 6), c + QPointF(-2, 2), c + QPointF(-6, 2)])
            if self.muted:
                painter.drawLine(c + QPointF(-7, 7), c + QPointF(7, -7))
        else:  # stop
            painter.drawLine(c + QPointF(-5, -5), c + QPointF(5, 5))
            painter.drawLine(c + QPointF(-5, 5), c + QPointF(5, -5))
