"""The leader lines: one transparent canvas, no larger than what is drawn on it.

A window over the whole screen is a full-screen app to Windows, to games and to other programs, and a HUD is none.
It sits above everything, lets every click and key through to whatever is underneath, and draws
three things: the sweep line that leads each new window out from the anchor, the hairline
vectors from a focused element to its matches in sibling windows, and the reticle at the anchor.
It holds no scene state of its own; the scene manager tells it what to draw.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import themes
from .comfort import no_full_screen_app
from .widgets import paint

PULSE_MS = 1100
TICK_MS = 33


@dataclass
class Leader:
    """A line from one element to another, both given as screen rectangles."""

    source: QRect
    target: QRect
    relation: str = "CORRELATED"
    label: str = ""


@dataclass
class Sweep:
    """The line that leads a window out from the anchor. ``amount`` runs 0 to 1."""

    origin: QPointF
    target: QRect
    amount: float = 0.0


def _edge_point(rect: QRectF, toward: QPointF, row: bool = False) -> QPointF:
    """Where a line toward ``toward`` leaves ``rect``: the middle of the nearest side. With
    ``row``, a wide, low rectangle is left by its nearer end instead: it is a row of a table or
    a list, and a line out of its top or bottom would run across the rows next to it."""
    centre = rect.center()
    sideways = abs(toward.x() - centre.x()) * rect.height() >= abs(toward.y() - centre.y()) * rect.width()
    if sideways or (row and rect.width() > 3 * rect.height()):
        return QPointF(rect.right() if toward.x() > centre.x() else rect.left(), centre.y())
    return QPointF(centre.x(), rect.bottom() if toward.y() > centre.y() else rect.top())


def route(start: QPointF, end: QPointF) -> list[QPointF]:
    """A HUD-style path: out level, across on a diagonal, in level. Never a bare slanted line."""
    dx, dy = end.x() - start.x(), end.y() - start.y()
    if abs(dx) < 2 or abs(dy) < 2:
        return [start, end]
    run = min(abs(dx), abs(dy))
    if abs(dx) >= abs(dy):
        lead = (abs(dx) - run) / 2
        sign = 1 if dx > 0 else -1
        return [start, QPointF(start.x() + sign * lead, start.y()), QPointF(end.x() - sign * lead, end.y()), end]
    lead = (abs(dy) - run) / 2
    sign = 1 if dy > 0 else -1
    return [start, QPointF(start.x(), start.y() + sign * lead), QPointF(end.x(), end.y() - sign * lead), end]


def _along(points: list[QPointF], amount: float) -> tuple[list[QPointF], QPointF]:
    """The first ``amount`` (0 to 1) of a path, and the point where it stops."""
    lengths = [((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5 for a, b in zip(points, points[1:])]
    left = sum(lengths) * max(0.0, min(1.0, amount))
    out = [points[0]]
    for (a, b), length in zip(zip(points, points[1:]), lengths):
        if left >= length:
            out.append(b)
            left -= length
            continue
        share = left / length if length else 0
        out.append(QPointF(a.x() + (b.x() - a.x()) * share, a.y() + (b.y() - a.y()) * share))
        break
    return out, out[-1]


class LinkOverlay(QWidget):
    def __init__(self, tokens: dict[str, Any], *, motion: bool = True) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.tokens = tokens
        self.motion = motion
        self.leaders: list[Leader] = []
        self.sweeps: dict[str, Sweep] = {}
        self.reticle: Optional[QPointF] = None
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self.cover_desktop()

    def cover_desktop(self) -> None:
        """The canvas may lie across monitors, so a line can run from a window on one to another."""
        self._fit()

    def _fit(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        points = [self.reticle] if self.reticle is not None else []
        rects = [QRectF(leader.source) for leader in self.leaders] + [QRectF(leader.target) for leader in self.leaders] + [QRectF(sweep.target) for sweep in self.sweeps.values()]
        points += [sweep.origin for sweep in self.sweeps.values()]
        whole = QRectF()
        for rect in [*rects, *(QRectF(p.x() - 1, p.y() - 1, 2, 2) for p in points)]:
            whole = whole.united(rect)
        place = whole.adjusted(-60, -60, 60, 60).toAlignedRect().intersected(screen.virtualGeometry())
        if any(place.contains(each.geometry()) for each in QGuiApplication.screens()):
            place.setHeight(place.height() - 2)         # never quite a whole screen
        if not place.isEmpty() and place != self.geometry():
            self.setGeometry(place)

    # -- what to draw -------------------------------------------------------------------------
    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.update()

    def set_leaders(self, leaders: list[Leader]) -> None:
        self.leaders = list(leaders)
        self._refresh()

    def set_sweep(self, key: str, sweep: Optional[Sweep]) -> None:
        if sweep is None:
            self.sweeps.pop(key, None)
        else:
            self.sweeps[key] = sweep
        self._refresh()

    #: Off with the assistant, whose own reticle is the only one there should be.
    marks_place = True

    def set_reticle(self, point: Optional[QPointF]) -> None:
        self.reticle = point if self.marks_place else None
        self._refresh()

    def _refresh(self) -> None:
        self._fit()
        busy = bool(self.leaders or self.sweeps or self.reticle is not None)
        # The canvas is only on screen, and only animating, while there is something on it.
        if busy and not self.isVisible():
            no_full_screen_app(self)
            self.show()
        elif not busy and self.isVisible():
            self.hide()
        if busy and self.leaders and self.motion:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self.raise_()
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + TICK_MS / PULSE_MS) % 1.0
        self.update()

    # -- drawing ------------------------------------------------------------------------------
    def _local(self, point: QPointF) -> QPointF:
        return point - QPointF(self.geometry().topLeft())

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.reticle is not None:
            self._draw_reticle(painter, self._local(self.reticle))
        for sweep in self.sweeps.values():
            target = QRectF(sweep.target).translated(-QPointF(self.geometry().topLeft()))
            start = self._local(sweep.origin)
            points, tip = _along(route(start, _edge_point(target, start)), sweep.amount)
            self._stroke(painter, points, paint.color(tokens["accent"]), 1.2)
            painter.setBrush(paint.color(tokens["accent"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(tip, 2.5, 2.5)
        for leader in self.leaders:
            offset = QPointF(self.geometry().topLeft())
            source, target = QRectF(leader.source).translated(-offset), QRectF(leader.target).translated(-offset)
            tone = paint.color(themes.link_color(tokens, leader.relation))
            points = route(_edge_point(source, target.center(), row=True), _edge_point(target, source.center(), row=True))
            self._stroke(painter, points, tone, 1.1)
            # A pulse travels from what the person is on to what it matches.
            if self.motion:
                _, tip = _along(points, self._phase)
                painter.setBrush(tone)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(tip, 3, 3)
            paint.brackets(painter, target.adjusted(-3, -3, 3, 3), QPen(tone, 1.4), 7)
            if leader.label:
                self._draw_label(painter, points, leader.label, tone)
        painter.end()

    def _stroke(self, painter: QPainter, points: list[QPointF], tone, width: float) -> None:
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.tokens.get("glow"):
            painter.setPen(QPen(paint.color(tone.name(), 0.22), width + 3.5))
            painter.drawPath(path)
        painter.setPen(QPen(tone, width))
        painter.drawPath(path)

    def _draw_label(self, painter: QPainter, points: list[QPointF], label: str, tone) -> None:
        _, middle = _along(points, 0.5)
        painter.setFont(paint.font(self.tokens, -3, bold=True))
        text = label.replace("_", " ")
        width = painter.fontMetrics().horizontalAdvance(text) + 12
        box = QRectF(middle.x() - width / 2, middle.y() - 9, width, 18)
        painter.fillRect(box, paint.color(self.tokens["backing"]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(tone, 1))
        painter.drawRect(box)
        paint.text(painter, box, text, Qt.AlignmentFlag.AlignCenter)

    def _draw_reticle(self, painter: QPainter, centre: QPointF) -> None:
        tone = paint.color(self.tokens["accent"])
        painter.setPen(QPen(tone, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, 9, 9)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            painter.drawLine(centre + QPointF(dx * 13, dy * 13), centre + QPointF(dx * 22, dy * 22))
        paint.brackets(painter, QRectF(centre.x() - 30, centre.y() - 30, 60, 60), QPen(paint.color(tone.name(), 0.7), 1.2), 9)
