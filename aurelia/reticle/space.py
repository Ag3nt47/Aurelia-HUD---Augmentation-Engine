"""Between the screen's own pixels and Qt's.

The sensing code, the capture and the mouse work in the screen's pixels. Qt works in units that
each monitor scales by its own factor, from that monitor's top left corner.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF
from PySide6.QtGui import QGuiApplication


def to_pixels(point: QPointF | QPoint) -> tuple[int, int]:
    point = QPointF(point)
    screen = QGuiApplication.screenAt(point.toPoint()) or QGuiApplication.primaryScreen()
    corner, scale = QPointF(screen.geometry().topLeft()), screen.devicePixelRatio()
    return round(corner.x() + (point.x() - corner.x()) * scale), round(corner.y() + (point.y() - corner.y()) * scale)


def _screen_of(x: float, y: float):
    for screen in QGuiApplication.screens():
        place, scale = screen.geometry(), screen.devicePixelRatio()
        if place.left() <= x < place.left() + place.width() * scale and place.top() <= y < place.top() + place.height() * scale:
            return screen
    return QGuiApplication.primaryScreen()


def from_pixels(rect: tuple[float, float, float, float]) -> QRectF:
    x, y, width, height = rect
    screen = _screen_of(x + width / 2, y + height / 2)
    corner, scale = screen.geometry().topLeft(), screen.devicePixelRatio()
    return QRectF(corner.x() + (x - corner.x()) / scale, corner.y() + (y - corner.y()) / scale, width / scale, height / scale)


def rect_to_pixels(rect: QRectF) -> tuple[int, int, int, int]:
    return rects_to_pixels([rect])[0]


def rects_to_pixels(rects: list[QRectF]) -> list[tuple[int, int, int, int]]:
    """Many at once, each by the screen its middle is on. The screens are asked once: this runs
    for every window of the reticle in every frame."""
    main = QGuiApplication.primaryScreen()
    screens = [(*map(float, screen.geometry().getRect()), screen.devicePixelRatio()) for screen in (main, *(s for s in QGuiApplication.screens() if s is not main))]
    out = []
    for rect in rects:
        x, y, wide, tall = rect.getRect()
        left, top, _, _, scale = next((s for s in screens if s[0] <= x + wide / 2 < s[0] + s[2] and s[1] <= y + tall / 2 < s[1] + s[3]), screens[0])
        out.append((round(left + (x - left) * scale), round(top + (y - top) * scale), round(wide * scale), round(tall * scale)))
    return out
