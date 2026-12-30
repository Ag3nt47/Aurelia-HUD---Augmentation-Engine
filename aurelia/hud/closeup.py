"""The details she locks on to in a picture: thin brackets with a small number on each. What they are stands in the list
at the edge of the screen, under the same number, so the picture itself stays free. Nothing here takes a click.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QImage, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget

from ..mind.sureness import doubt
from ..reticle import space
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint
from .scan import Row, ScanPanel

MOST_NAMES = 14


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
    def __init__(self, tokens: dict[str, Any], changed: Callable[[], None] = lambda: None, panel: Optional[ScanPanel] = None) -> None:
        super().__init__()
        glass(self)
        self.tokens, self._changed = tokens, changed
        self.motion = True
        self.shown: list[_Shown] = []
        self.windows: list = []                 # her own, which no bracket is drawn over
        self.story, self.about = "", QRectF()
        self.panel = panel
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
        self.shown, self.story = [], ""
        if self.panel is not None:
            self.panel.clear()
        if self.isVisible():
            self.hide()
            self._changed()

    def _closes(self, value: float) -> None:
        if self.shown:
            self.shown[-1].born = float(value)
            self.update()

    def boxes(self) -> list[tuple[int, int, int, int]]:
        """What it covers: the list. The brackets are thin, and where they can be kept out of a picture, all are."""
        panel = self.panel
        return [space.rect_to_pixels(QRectF(panel.geometry()))] if panel is not None and panel.isVisible() and not getattr(panel, "kept_out", False) else []

    def keep_off(self, windows: list) -> None:
        """Her own windows: no bracket is drawn over them."""
        if windows != self.windows:
            self.windows = windows
            self.update()

    # -- where
    def _lay_out(self) -> None:
        if not self.shown:
            return
        middle = self.about.center()
        screen = QRectF(space._screen_of(middle.x(), middle.y()).geometry()).adjusted(8, 8, -8, -8)
        self._list()
        whole = QRectF(self.about).intersected(screen.adjusted(-8, -8, 8, 8))
        self.setGeometry(whole.adjusted(-6, -6, 6, 6).toAlignedRect())
        self.update()
        if not self.isVisible():
            self.show()
            if not self._kept_out:
                self._kept_out = True
                keep_out_of_captures(self)
        self._changed()

    def _numbered(self) -> list[_Shown]:
        """In the order of the list: what is written there first, then what could be named, the rest as it was found."""
        return sorted(self.shown[:MOST_NAMES] if self.shown and self.shown[0].detail.how == "atlas" else self.shown,
                      key=lambda one: (one.detail.how == "atlas", one.detail.sort not in ("number", "sign"), one.detail.vain, one.detail.how == "seeker"))

    def _list(self) -> None:
        if self.panel is None:
            return
        rows = []
        for number, one in enumerate(self._numbered(), 1):
            detail = one.detail
            line = next((f"{k}: {v}" for k, v in detail.rows.items() if k not in ("Read", "What")), "") or ", ".join(str(v) for v in detail.rows.values())
            sure = doubt(detail.chance)
            rows.append(Row(str(number), detail.name, "  ·  ".join(part for part in (sure, line) if part), None if detail.how == "atlas" else one.image,
                            "held" if detail.how == "pointed" else "read" if detail.sort in ("number", "sign") else ""))
        self.panel.foot, self.panel.place = 0, "right"        # she is looking into it this moment
        self.panel.show_rows("On this picture", rows, self.about.center())

    # -- how
    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.windows:
            free = QRegion(self.rect())
            for window in self.windows:
                free -= QRegion(window.translated(-self.geometry().topLeft()))
            painter.setClipRegion(free)
        painter.translate(-QPointF(self.geometry().topLeft()))
        t = self.tokens
        tone, amber, good = paint.color(t["accent"]), paint.color(t["severity"]["warning"]), paint.color(t["link"]["same"])
        dark = paint.color(t["backing"], 0.6)
        for number, one in enumerate(self._numbered(), 1):
            colour = amber if one.born < 1 or one.detail.cleared is not None and not one.detail.chance else good if one.detail.rows else tone
            self._brackets(painter, one.rect.adjusted(-3, -3, 3, 3), one.born, colour, dark, round_=one.detail.how == "atlas")
            self._mark(painter, one, str(number), colour)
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

    def _mark(self, painter: QPainter, one: _Shown, number: str, colour) -> None:
        """Its number, at the corner of the brackets: outside of it, where there is room."""
        measure = paint.metrics(self.tokens, -3, bold=True)
        wide, tall = measure.horizontalAdvance(number) + 7, 13
        here = QRectF(self.geometry())
        spot = QRectF(one.rect.left() - 4, one.rect.top() - 5 - tall, wide, tall)
        if spot.top() < here.top():
            spot.moveTop(one.rect.bottom() + 5 if one.rect.bottom() + 5 + tall < here.bottom() else one.rect.top())
        painter.fillRect(spot, paint.color(self.tokens["backing"], 0.82))
        painter.setFont(paint.font(self.tokens, -3, bold=True))
        painter.setPen(colour)
        paint.text(painter, spot, number, Qt.AlignmentFlag.AlignCenter)
