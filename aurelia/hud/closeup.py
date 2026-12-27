"""The details she locks on to in a picture: brackets on each, and the last few enlarged at the side, each tied to its
place by a line. One sheet of glass draws it all: nothing here takes a click, and the middle of the picture stays free.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..mind.sureness import doubt
from ..reticle import space
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint

WIDE, TALL, GAP = 168, 104, 10          # one enlarged detail
MOST_INSETS, MOST_NAMES = 4, 14


@dataclass
class _Shown:
    detail: Any
    rect: QRectF                        # on the screen
    image: Optional[QImage]
    born: float = 0.0                   # how far its brackets have closed, 0 to 1


def _image(crop: Any) -> Optional[QImage]:
    if crop is None or not crop.size:
        return None
    rgb = crop[..., ::-1].copy()
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format.Format_RGB888).copy()


class Closeups(QWidget):
    def __init__(self, tokens: dict[str, Any], changed: Callable[[], None] = lambda: None) -> None:
        super().__init__()
        glass(self)
        self.tokens, self._changed = tokens, changed
        self.motion = True
        self.shown: list[_Shown] = []
        self.story, self.about = "", QRectF()
        self._insets: list[QRectF] = []
        self.avoid: Callable[[], list[QRect]] = list
        self._turn = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=260)
        self._turn.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._turn.valueChanged.connect(self._closes)
        self._kept_out = False
        self._late = QTimer(self, singleShot=True, interval=90)
        self._late.timeout.connect(self._lay_out)

    # -- what is shown
    def show_detail(self, story: str, about: tuple, detail: Any) -> None:
        """One more, or one that changed. ``about`` and ``detail.rect`` are in screen pixels."""
        if story != self.story:
            self.clear()
            self.story, self.about = story, space.from_pixels(about)
        old = next((s for s in self.shown if s.detail is detail), None)
        if old is None:                         # found once more, after the pointer was elsewhere
            again = lambda s: s.detail.name == detail.name and all(abs(a - b) < 12 for a, b in zip(s.detail.rect, detail.rect))
            self.shown = [s for s in self.shown if not again(s)]
        if old is None:
            self.shown.append(_Shown(detail, space.from_pixels(detail.rect), _image(detail.crop), 0.0 if self.motion else 1.0))
            if self.motion:
                self._turn.stop()
                for one in self.shown[:-1]:
                    one.born = 1.0
                self._turn.start()
        elif detail.cleared is not None and detail.cleared.picture is not None:
            old.image = _image(detail.cleared.picture)
        self._lay_out() if not self.isVisible() else self._late.start()

    def clear(self) -> None:
        self._turn.stop()
        self._late.stop()
        self.shown, self._insets, self.story = [], [], ""
        if self.isVisible():
            self.hide()
            self._changed()

    def _closes(self, value: float) -> None:
        if self.shown:
            self.shown[-1].born = float(value)
            self.update()

    def boxes(self) -> list[tuple[int, int, int, int]]:
        """What it covers: the enlarged ones. The brackets are thin, and where they can be kept out of a picture, all are."""
        if not self.isVisible() or getattr(self, "kept_out", False):
            return []
        return [space.rect_to_pixels(r) for r in self._insets]

    # -- where
    def _lay_out(self) -> None:
        if not self.shown:
            return
        middle = self.about.center()
        screen = QRectF(space._screen_of(middle.x(), middle.y()).geometry()).adjusted(8, 8, -8, -8)
        count = len(self._last())
        self._insets = self._place(screen, count)
        whole = QRectF(self.about).intersected(screen.adjusted(-8, -8, 8, 8))
        for inset in self._insets:
            whole = whole.united(inset)
        self.setGeometry(whole.adjusted(-6, -6, 6, 6).toAlignedRect())
        self.update()
        if not self.isVisible():
            self.show()
            if not self._kept_out:
                self._kept_out = True
                keep_out_of_captures(self)
        self._changed()

    def _last(self) -> list[_Shown]:
        """The ones worth enlarging: numbers and what could be named first, then the latest."""
        worth = [s for s in self.shown if s.image is not None and not s.detail.vain]
        return sorted(worth, key=lambda s: (s.detail.how == "pointed", s.detail.how == "lettering", bool(s.detail.rows), s.detail.how != "seeker", self.shown.index(s) if s.detail.how != "atlas" else -self.shown.index(s)))[-MOST_INSETS:][::-1]

    def _place(self, screen: QRectF, count: int) -> list[QRectF]:
        """A column beside the picture, a row above or below it, or down its edge: the first that is free."""
        a, tall, wide = self.about, count * (TALL + GAP) - GAP, count * (WIDE + GAP) - GAP
        top = max(screen.top(), min(a.center().y() - tall / 2, screen.bottom() - tall))
        left = max(screen.left(), min(a.center().x() - wide / 2, screen.right() - wide))
        column = lambda x: [QRectF(x, top + n * (TALL + GAP), WIDE, TALL) for n in range(count)]
        row = lambda y: [QRectF(left + n * (WIDE + GAP), y, WIDE, TALL) for n in range(count)]
        places = [column(a.right() + 14), column(a.left() - WIDE - 14), row(a.top() - TALL - 14), row(a.bottom() + 14),
                  column(min(a.right(), screen.right()) - WIDE - 8), column(max(a.left(), screen.left()) + 8)]
        taken = [QRectF(r) for r in self.avoid()]
        fits = lambda spots: all(screen.contains(s) for s in spots)
        free = lambda spots: not any(s.intersects(t) for s in spots for t in taken)
        return next((p for p in places if fits(p) and free(p)), None) or next((p for p in places if fits(p)), places[-1])

    # -- how
    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(-QPointF(self.geometry().topLeft()))
        t = self.tokens
        tone, amber, good = paint.color(t["accent"]), paint.color(t["severity"]["warning"]), paint.color(t["link"]["same"])
        dark = paint.color(t["backing"], 0.6)
        large = self._last()
        for number, one in enumerate(self.shown):
            if one.detail.how == "atlas" and number >= MOST_NAMES:
                break                       # they can all be locked on to; the best known are shown
            colour = amber if one.born < 1 or one.detail.cleared is not None and not one.detail.chance else good if one.detail.rows else tone
            self._brackets(painter, one.rect.adjusted(-3, -3, 3, 3), one.born, colour, dark, round_=one.detail.how == "atlas")
            if one not in large and number < MOST_NAMES and one.rect.width() > 26:
                self._name(painter, one, colour)
        for one, inset in zip(large, self._insets):
            colour = good if one.detail.rows else tone
            self._line(painter, one.rect, inset, colour, dark)
        for one, inset in zip(large, self._insets):
            self._inset(painter, one, inset, good if one.detail.rows else tone)
        painter.end()

    @staticmethod
    def _brackets(painter: QPainter, rect: QRectF, come: float, colour, dark, round_: bool) -> None:
        out = (1 - come) * 26
        r = rect.adjusted(-out, -out, out, out)
        arm = max(5.0, min(16.0, min(r.width(), r.height()) * 0.28))
        for pen in (QPen(dark, 4), QPen(colour, 1.6)):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if round_:
                for start in (20, 110, 200, 290):
                    painter.drawArc(r, round((start + 90 * (1 - come)) * 16), 50 * 16)
                continue
            for x, y, dx, dy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1), (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
                painter.drawLine(QPointF(x, y), QPointF(x + arm * dx, y))
                painter.drawLine(QPointF(x, y), QPointF(x, y + arm * dy))

    def _name(self, painter: QPainter, one: _Shown, colour) -> None:
        said = one.detail.said[:30]
        measure = paint.metrics(self.tokens, -3, bold=True)
        wide = measure.horizontalAdvance(said) + 10
        below = one.rect.bottom() + 5
        spot = QRectF(one.rect.left() - 3, below if below + 16 < self.geometry().bottom() else one.rect.top() - 21, wide, 16)
        painter.fillRect(spot, paint.color(self.tokens["backing"], 0.82))
        painter.setFont(paint.font(self.tokens, -3, bold=True))
        painter.setPen(colour)
        paint.text(painter, spot.adjusted(5, 0, -3, 0), said, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    @staticmethod
    def _line(painter: QPainter, rect: QRectF, inset: QRectF, colour, dark) -> None:
        """Out of the bracket, then straight to the enlarged one."""
        side = inset.left() if inset.center().x() > rect.center().x() else inset.right()
        start = QPointF(rect.right() + 3 if side > rect.center().x() else rect.left() - 3, rect.center().y())
        end = QPointF(side, inset.center().y())
        if inset.left() < rect.center().x() < inset.right():
            start = QPointF(rect.center().x(), rect.top() - 3 if inset.center().y() < rect.center().y() else rect.bottom() + 3)
            end = QPointF(inset.center().x(), inset.bottom() if inset.center().y() < rect.center().y() else inset.top())
        reach = math.copysign(min(18.0, abs(end.x() - start.x()) / 2), end.x() - start.x())
        way = [start, QPointF(start.x() + reach, start.y()), QPointF(end.x() - reach, end.y()), end]
        for pen in (QPen(dark, 3.4), QPen(colour, 1.2)):
            painter.setPen(pen)
            painter.drawPolyline(way)

    def _inset(self, painter: QPainter, one: _Shown, inset: QRectF, colour) -> None:
        t, detail = self.tokens, one.detail
        painter.fillRect(inset, paint.color(t["backing"], 0.94))
        photo = inset.adjusted(3, 3, -3, -33)
        image = one.image
        if image is not None and image.width() and image.height():
            scale = min(photo.width() / image.width(), photo.height() / image.height())
            wide, tall = image.width() * scale, image.height() * scale
            painter.drawImage(QRectF(photo.center().x() - wide / 2, photo.center().y() - tall / 2, wide, tall), image)
        painter.setPen(QPen(colour, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(inset)
        text = QRectF(inset.left() + 7, inset.bottom() - 30, inset.width() - 12, 15)
        painter.setFont(paint.font(t, -2, bold=True))
        painter.setPen(colour)
        paint.text(painter, text.adjusted(0, 0, -34 if doubt(detail.chance) else 0, 0), detail.name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if doubt(detail.chance):
            paint.text(painter, text, doubt(detail.chance), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        line = next((f"{k}: {v}" for k, v in detail.rows.items() if k not in ("Read", "What")), "") or ", ".join(str(v) for v in detail.rows.values())
        painter.setFont(paint.font(t, -3))
        painter.setPen(paint.color(t["text_dim"]))
        paint.text(painter, text.translated(0, 14), line or {"finder": "found in the picture", "seeker": "looked for by name", "pointed": "where you point", "atlas": "from the map"}.get(detail.how, ""), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
