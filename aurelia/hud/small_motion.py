"""Two small things that lie on her caption: the waveform of what is heard, and the corners that light up for a silent notice.

Each is a small child of the caption, so a new picture of it paints a few hundred pixels and not the whole line. Neither has a
timer running while there is nothing to show.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QObject, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..spatial.micro import FRAME_MS, Trail
from ..spatial.widgets import paint

BARS, STEP, TALL = 30, 4, 16
WATCH_MS = 120                  # while a caption is up and nothing sounds, it is only asked now and then
PULSE_MS, CORNER = 700, 46


class _OnCaption(QWidget):
    def __init__(self, caption: QWidget) -> None:
        super().__init__(caption)
        self.caption = caption
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()


class Wave(_OnCaption):
    """``heard`` gives how loud it is now, 0 to 1, and in which of the theme's colours: "accent" for her, "text" for the person; None while nothing sounds."""

    def __init__(self, caption: QWidget, heard: Callable[[], Optional[tuple[float, str]]]) -> None:
        super().__init__(caption)
        self.heard, self.trail, self.kind = heard, Trail(BARS), "accent"
        self.resize(BARS * STEP, TALL)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.step)

    def wake(self) -> None:
        """The caption is up: from now on something may be heard."""
        if not self.clock.isActive():
            self.clock.start(WATCH_MS)

    def rest(self) -> None:
        self.clock.stop()
        self.trail.clear()
        self.hide()

    def step(self) -> None:
        heard = self.heard()
        if heard is not None:
            level, self.kind = heard
            self.trail.add(level)
        elif self.isHidden() or not self.trail.sink():
            self.hide()
            self._pace(WATCH_MS)
            return
        self._pace(FRAME_MS)
        self._stand()
        self.update()

    def _pace(self, pace: int) -> None:
        if self.clock.interval() != pace:
            self.clock.setInterval(pace)

    def _stand(self) -> None:
        """Right behind the word that says who speaks, as long as there is room before the buttons."""
        left = round(16 + paint.metrics(self.caption.tokens, -2, bold=True).horizontalAdvance(f"{self.caption.tag}  ▸") + 12)
        buttons = self.caption._buttons().values()
        room = min((box.left() for box in buttons), default=self.caption.width() - 14.0) - 10
        self.move(left, 8)
        self.setVisible(left + self.width() <= room)

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.caption.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.wave(painter, QRectF(self.rect()), self.trail.levels, paint.color(tokens[self.kind]))
        painter.end()


class _Corner(_OnCaption):
    def __init__(self, caption: QWidget, right: bool, bottom: bool) -> None:
        super().__init__(caption)
        self.right, self.bottom, self.lit = right, bottom, 0.0
        self.resize(CORNER, CORNER)

    def stand(self) -> None:
        self.move(self.caption.width() - CORNER if self.right else 0, self.caption.height() - CORNER if self.bottom else 0)

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.caption.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        reach = 14 + (CORNER - 14) * self.lit           # the light runs outwards along the edge, and is gone at its end
        painter.setClipRect(QRectF(CORNER - reach if self.right else 0, CORNER - reach if self.bottom else 0, reach, reach))
        painter.translate(-self.pos())
        edge = paint.shell(QRectF(self.caption.rect()).adjusted(1.5, 1.5, -1.5, -1.5), tokens)
        left = 1.0 - self.lit ** 2
        for wide, share in ((7.0, 0.22), (2.6, 1.0)):
            painter.setPen(QPen(paint.color(tokens["accent"], left * share), wide))
            painter.drawPath(edge)
        painter.end()


class Pulse(QObject):
    """Two opposite corners of the caption light up once."""

    def __init__(self, caption: QWidget) -> None:
        super().__init__(caption)
        self.corners = [_Corner(caption, True, False), _Corner(caption, False, True)]
        self.run = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=PULSE_MS)
        self.run.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.run.valueChanged.connect(self._lit)
        self.run.finished.connect(self.rest)

    def beat(self) -> None:
        self.run.stop()
        for corner in self.corners:
            corner.lit = 0.0
            corner.stand()
            corner.show()
        self.run.start()

    def rest(self) -> None:
        self.run.stop()
        for corner in self.corners:
            corner.hide()

    def _lit(self, amount: float) -> None:
        for corner in self.corners:
            corner.lit = float(amount)
            corner.stand()              # a longer line may have come meanwhile
            corner.update()
