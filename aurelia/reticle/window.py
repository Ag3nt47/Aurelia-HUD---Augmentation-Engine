"""The reticle itself.

It is six small windows, not one large one: a core that rides on the pointer, four corner
brackets that close in on whatever the pointer means, and a tag that names it. Moving a small
window costs next to nothing, while repainting a clear sheet over the whole desktop sixty times
a second is what makes an overlay heavy on a gaming laptop. Every one of them lets clicks and
keys through to the app below and never takes the focus.
"""

from __future__ import annotations

import math
import sys
import time
from typing import Any, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..sense.watch import Focus
from ..spatial.widgets import paint
from . import space
from .cursor import NoCursor, open_cursor

CORE, ARM = 56, 26
#: What the reticle can be doing, and the theme colour each is shown in.
STATES = {"seek": "accent", "listen": "info", "think": "accent", "act": "warning", "stopped": "critical"}


def glass(widget: QWidget) -> None:
    """A window that is only ever looked through: no clicks, no focus, no place in a screenshot
    where the desktop can keep it out of one."""
    widget.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                          | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
                          | Qt.WindowType.BypassWindowManagerHint | Qt.WindowType.NoDropShadowWindowHint)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def keep_out_of_captures(widget: QWidget) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), 0x11)  # WDA_EXCLUDEFROMCAPTURE


class _Core(QWidget):
    """The ring on the pointer. Its centre point is exactly where a click lands."""

    def __init__(self, owner: "Reticle") -> None:
        super().__init__()
        glass(self)
        self.owner = owner
        self.resize(CORE, CORE)

    def paintEvent(self, event) -> None:
        own, tokens = self.owner, self.owner.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QPointF(CORE / 2, CORE / 2)
        tone = own.tone()
        # Closed round a target it is a small tight ring; free, it opens out.
        radius = 9.0 + 11.0 * (1.0 - own.grip)
        shade = QPen(paint.color(tokens["backing"], 0.75), 3.6)
        for pen in (shade, QPen(paint.color(tone.name(), 0.95), 1.5)):
            painter.setPen(pen)
            box = QRectF(middle.x() - radius, middle.y() - radius, radius * 2, radius * 2)
            busy = own.state in ("think", "listen", "act")
            for quarter in range(4 if not busy else 3):
                span = 58 if not busy else 78
                start = own.turn + quarter * (90 if not busy else 120) + 16
                painter.drawArc(box, int(start * 16), int(span * 16))
            for angle in range(0, 360, 90):
                a = math.radians(angle)
                painter.drawLine(middle + QPointF(math.cos(a), math.sin(a)) * (radius + 2), middle + QPointF(math.cos(a), math.sin(a)) * (radius + 6))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint.color(tokens["backing"], 0.9))
        painter.drawEllipse(middle, 3.4, 3.4)
        painter.setBrush(tone)
        painter.drawEllipse(middle, 2.0, 2.0)
        if own.pressed:
            painter.setPen(QPen(tone, 2.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(middle, 6, 6)
        if own.level > 0.02:  # how loudly the person is speaking
            painter.setPen(QPen(paint.color(tone.name(), 0.5), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(middle, radius + 6 * own.level, radius + 6 * own.level)
        painter.end()


class _Corner(QWidget):
    def __init__(self, owner: "Reticle", right: bool, bottom: bool) -> None:
        super().__init__()
        glass(self)
        self.owner, self.right, self.bottom = owner, right, bottom
        self.resize(ARM, ARM)

    def paintEvent(self, event) -> None:
        own = self.owner
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tone = own.tone()
        arm = own.arm
        x, dx = (ARM - 2.5, -1) if self.right else (2.5, 1)
        y, dy = (ARM - 2.5, -1) if self.bottom else (2.5, 1)
        elbow = QPolygonF([QPointF(x + dx * arm, y), QPointF(x, y), QPointF(x, y + dy * arm)])
        painter.setPen(QPen(paint.color(own.tokens["backing"], 0.7), 5.0 if own.locked else 4.0))
        painter.drawPolyline(elbow)
        painter.setPen(QPen(tone, 2.4 if own.locked else 1.5))
        painter.drawPolyline(elbow)
        painter.end()


class _Tag(QWidget):
    def __init__(self, owner: "Reticle") -> None:
        super().__init__()
        glass(self)
        self.owner = owner
        self.code, self.words = "", ""

    def show_text(self, code: str, words: str) -> None:
        if (code, words) != (self.code, self.words):
            self.code, self.words = code, words
            measure = paint.metrics(self.owner.tokens, -2, bold=True)
            wide = measure.horizontalAdvance(f"[{code}] ") + min(230.0, measure.horizontalAdvance(words)) + 18
            self.resize(int(wide), int(measure.height()) + 8)
            self.update()

    def paintEvent(self, event) -> None:
        tokens, tone = self.owner.tokens, self.owner.tone()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.fillRect(box, paint.color(tokens["backing"], 0.88))
        painter.fillRect(QRectF(0, 0, 2.5, self.height()), tone)
        painter.setFont(paint.font(tokens, -2, bold=True))
        code = f"[{self.code}] "
        lead = painter.fontMetrics().horizontalAdvance(code)
        painter.setPen(tone)
        paint.text(painter, QRectF(8, 0, lead + 2, self.height()), code)
        painter.setPen(paint.color(tokens["text"]))
        paint.text(painter, QRectF(8 + lead, 0, self.width() - lead - 12, self.height()), self.words)
        painter.end()


class Reticle(QObject):
    """``moved`` tells where the pointer is, in screen pixels, each time it moves."""

    moved = Signal(int, int)
    #: Its windows are somewhere else than they were, though the pointer may not have moved.
    placed = Signal()

    def __init__(self, tokens: dict[str, Any], *, hz: int = 60, motion: bool = True, replace_cursor: bool = True, cursor=None,
                 pointer=None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.tokens, self.motion, self.replace_cursor = tokens, motion, replace_cursor
        self.cursor = cursor if cursor is not None else (open_cursor() if replace_cursor else NoCursor())
        self._pointer = pointer or QCursor.pos
        self.state = "seek"
        self.focus: Optional[Focus] = None
        self.locked = False
        self.private = False
        self.pressed = False
        self.level = 0.0
        self.grip = 0.0        # 0 free, 1 closed round a target
        self.turn = 0.0
        self.arm = 12.0
        self._goal: Optional[QRectF] = None
        self._box: Optional[QRectF] = None
        self._speed = [0.0, 0.0, 0.0, 0.0]
        self._at = QPointF(-1, -1)
        self._drawn: tuple = ()
        self._where: tuple = ()
        self.core = _Core(self)
        self.corners = [_Corner(self, right, bottom) for bottom in (False, True) for right in (False, True)]
        self.tag = _Tag(self)
        self._last = time.monotonic()
        self._fast, self._slow = max(6, round(1000 / hz)), 24
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.on = False
        self._idle_ticks = 0

    # -- what it shows ----------------------------------------------------------------------------
    def tone(self):
        if self.private:
            return paint.color(self.tokens["severity"]["critical"])
        name = STATES.get(self.state, "accent")
        return paint.color(self.tokens["accent"] if name == "accent" else self.tokens["severity"][name])

    def start(self) -> None:
        if self.on:
            return
        self.on = True
        self.core.show()
        keep_out_of_captures(self.core)
        if self.replace_cursor:
            self.cursor.hide()
        self._at = QPointF(-1, -1)
        self._timer.start(self._fast)
        self._tick()

    def stop(self) -> None:
        self.on = False
        self._timer.stop()
        self.cursor.show()
        for piece in self.pieces():
            piece.hide()

    def pieces(self) -> list[QWidget]:
        return [*self.corners, self.tag, self.core]

    def boxes(self) -> list[tuple[int, int, int, int]]:
        """Where the reticle is drawn now, in screen pixels, so a capture can leave it out."""
        return [space.rect_to_pixels(QRectF(piece.geometry())) for piece in self.pieces() if piece.isVisible()]

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        for piece in self.pieces():
            piece.update()

    def set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            for piece in self.pieces():
                piece.update()
            self._wake()

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, level))
        self.core.update()

    def set_pressed(self, down: bool) -> None:
        self.pressed = down
        self.core.update()

    def show_focus(self, focus: Focus) -> None:
        self.focus = focus
        target = focus.target
        was = self.private
        self.private = bool(target and target.private)
        changed = self.locked != focus.locked or was != self.private
        self.locked = focus.locked
        if target is None:
            self._goal = None
            for corner in self.corners:
                corner.hide()
            self.tag.hide()
            self._box = None
        else:
            goal = space.from_pixels(target.rect)
            self._goal = goal
            if self._box is None or not self.motion:
                # Springs out of the pointer itself, so the eye sees where the box came from.
                here = QPointF(self._pointer())
                self._box = QRectF(goal) if not self.motion else QRectF(here.x() - 14, here.y() - 14, 28, 28)
                self._speed = [0.0] * 4
            words = "" if self.private else (target.label or target.text or target.role or target.kind)
            self.tag.show_text(target.tag, ("PINNED · " if focus.pinned else "") + " ".join(words.split())[:80])
            self._place()
            for corner in self.corners:
                if not corner.isVisible():
                    corner.show()
                    keep_out_of_captures(corner)
        if changed:
            for piece in self.pieces():
                piece.update()
        self._wake()

    # -- motion --------------------------------------------------------------------------------------
    def _wake(self) -> None:
        self._idle_ticks = 0
        if self.on and self._timer.interval() != self._fast:
            self._timer.setInterval(self._fast)

    def _tick(self) -> None:
        now = time.monotonic()
        step = min(0.05, now - self._last)
        self._last = now
        here = QPointF(self._pointer())
        busy = False
        down = self.cursor.pressed()
        if down != self.pressed:
            self.set_pressed(down)
        if here != self._at:
            self._at = here
            self.core.move(round(here.x() - CORE / 2), round(here.y() - CORE / 2))
            self.moved.emit(*space.to_pixels(here))
            busy = True
        if self._goal is not None and self._box is not None and self._box != self._goal:
            self._spring(step)
            self._place()
            busy = True
        grip = 1.0 if self._goal is not None else 0.0
        if abs(grip - self.grip) > 0.01:
            self.grip = grip if not self.motion else self.grip + (grip - self.grip) * min(1.0, step * 16)
            busy = True
        if self.motion and self.state in ("think", "listen", "act"):
            self.turn = (self.turn + step * 200) % 360
            busy = True
        where = tuple((piece.isVisible(), piece.x(), piece.y(), piece.width()) for piece in self.pieces())
        if where != self._where:
            self._where = where
            self.placed.emit()
        drawn = (round(self.grip, 2), round(self.turn), self.state)
        if drawn != self._drawn:
            self._drawn = drawn
            self.core.update()
        self._idle_ticks = 0 if busy else self._idle_ticks + 1
        if self._idle_ticks > 40 and self._timer.interval() != self._slow:
            self._timer.setInterval(self._slow)  # nothing is happening: look at the pointer less often
        elif busy:
            self._wake()

    def _spring(self, step: float) -> None:
        """A stiff, critically damped spring on each edge: quick, with no wobble."""
        goal, box = self._goal, self._box
        now, want = [box.left(), box.top(), box.right(), box.bottom()], [goal.left(), goal.top(), goal.right(), goal.bottom()]
        rate = 30.0
        left = step
        while left > 0:
            dt = min(left, 0.008)
            left -= dt
            for index in range(4):
                pull = rate * rate * (want[index] - now[index]) - 2 * rate * self._speed[index]
                self._speed[index] += pull * dt
                now[index] += self._speed[index] * dt
        if all(abs(a - b) < 0.6 for a, b in zip(now, want)):
            self._box = QRectF(goal)
            self._speed = [0.0] * 4
        else:
            self._box = QRectF(QPointF(now[0], now[1]), QPointF(now[2], now[3]))

    def _place(self) -> None:
        box = self._box
        gap = 3.0 if self.locked else 6.0
        arm = max(4.0, min(ARM - 6.0, min(box.width(), box.height()) * 0.42 + 2))
        if abs(arm - self.arm) > 0.5:
            self.arm = arm
            for corner in self.corners:
                corner.update()
        for corner in self.corners:
            x = box.right() + gap - ARM + 2.5 if corner.right else box.left() - gap - 2.5
            y = box.bottom() + gap - ARM + 2.5 if corner.bottom else box.top() - gap - 2.5
            corner.move(round(x), round(y))
        if self.locked or self.private:
            goal = self._goal
            above = goal.top() - self.tag.height() - 10
            screen = space._screen_of(goal.center().x(), goal.center().y()).geometry()
            y = above if above >= screen.top() else min(goal.bottom() + 10, screen.bottom() - self.tag.height())
            x = max(screen.left(), min(goal.left() - 6, screen.right() - self.tag.width()))
            self.tag.move(round(x), round(y))
            if not self.tag.isVisible():
                self.tag.show()
                keep_out_of_captures(self.tag)
        else:
            self.tag.hide()
