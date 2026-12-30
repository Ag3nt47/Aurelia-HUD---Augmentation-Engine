"""What the card components share: content that can be longer than its window, and data that
can be replaced where it stands.

A card can hold a table of three hundred rows or a change of a hundred lines, and its window
stays the size it opened at. So the part of a card that lists things scrolls: with the wheel,
and by itself when a link, a focus or a briefing points at an element that is out of sight.
A newer version of a card is drawn in the same window, without closing it.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter

from . import paint
from .base_frame import SceneContent

WHEEL_STEP = 54
BAR = 3


class CardContent(SceneContent):
    """A ``SceneContent`` with a scrolling part.

    A subclass's ``layout`` works out its fixed parts, then calls ``finish`` with the rectangle
    that scrolls (``view``), where each keyed element sits inside it measured from its top-left
    corner (``spots``), and how tall everything in it is (``extent``). ``draw`` paints the
    scrolling part between ``begin_view`` and ``end_view``, in those same coordinates.
    """

    #: A newer payload is drawn in this same widget (``set_data``); the window is not rebuilt.
    in_place = True
    scrolled = Signal()

    def __init__(self, data: Any, tokens: dict[str, Any], severity: str = "info") -> None:
        super().__init__(data, tokens, severity)
        self.scroll = 0.0
        self.extent = 0.0
        self.view = QRectF()
        self.spots: dict[str, QRectF] = {}

    # -- layout ------------------------------------------------------------------------------
    def finish(self, view: QRectF, spots: dict[str, QRectF], extent: float) -> None:
        self.view, self.spots, self.extent = view, spots, extent
        self.scroll = max(0.0, min(self.scroll, self.reach()))
        self._sync()

    def reach(self) -> float:
        """How far the content can be scrolled."""
        return max(0.0, self.extent - self.view.height())

    def _sync(self) -> None:
        self.regions = {key: rect.translated(self.view.left(), self.view.top() - self.scroll) for key, rect in self.spots.items()}

    def visible(self, rect: QRectF) -> bool:
        """Whether a rectangle of the scrolling part is on show, for skipping what is not."""
        return rect.bottom() >= self.scroll - 1 and rect.top() <= self.scroll + self.view.height() + 1

    # -- scrolling ---------------------------------------------------------------------------
    def scroll_to(self, value: float) -> None:
        value = max(0.0, min(value, self.reach()))
        if value == self.scroll:
            return
        self.scroll = value
        self._sync()
        self.after_scroll()
        self.update()
        self.scrolled.emit()

    def after_scroll(self) -> None:
        """For a subclass that keeps something else in step with the scroll."""

    def reveal(self, key: str) -> None:
        """Scrolls just far enough that ``key`` is on show."""
        spot = self.spots.get(key)
        if spot is None:
            return
        if spot.top() < self.scroll:
            self.scroll_to(spot.top())
        elif spot.bottom() > self.scroll + self.view.height():
            self.scroll_to(min(spot.top(), spot.bottom() - self.view.height()))

    def wheelEvent(self, event) -> None:
        if self.reach() <= 0:
            event.ignore()
            return
        self.scroll_to(self.scroll - event.angleDelta().y() / 120.0 * WHEEL_STEP)
        self._set_hover(self._hit(event.position()))
        event.accept()

    def set_marks(self, marks: dict[str, str]) -> None:
        fresh = [key for key in marks if key not in self.marks]
        super().set_marks(marks)
        # What a link, a focus or a beat points at is brought into view; the person's own
        # pointer is already on what it marks.
        if fresh and fresh[0] != self._hover:
            self.reveal(fresh[0])

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        rect = self.regions.get(key)
        if rect is None:
            return None
        shown = rect.intersected(self.view)
        if shown.height() >= 4:
            return shown
        # Scrolled out of sight: the line stops at the edge it lies beyond.
        edge = self.view.top() if rect.center().y() < self.view.center().y() else self.view.bottom() - 2
        return QRectF(rect.left(), edge, rect.width(), 2)

    def _hit(self, position: QPointF) -> Optional[str]:
        return super()._hit(position) if self.view.contains(position) else None

    # -- a newer version ---------------------------------------------------------------------
    def set_data(self, data: Any, severity: str) -> None:
        """Takes a newer payload. What the person was pointing at is forgotten if it is gone."""
        self.data, self.severity = data, severity
        self.marks = {}
        self.fresh_data()
        self.layout(self._area())
        if self._hover is not None and self._hover not in self.regions:
            self._hover = None
        self.update()

    def fresh_data(self) -> None:
        """For a subclass that keeps an answer in progress: a new question starts it again."""

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.layout(self._area())  # another theme is another font, so everything is measured again
        self.update()

    # -- drawing -----------------------------------------------------------------------------
    def begin_view(self, painter: QPainter) -> None:
        painter.save()
        painter.setClipRect(self.view, Qt.ClipOperation.IntersectClip)      # within what has arrived of it
        painter.translate(self.view.left(), self.view.top() - self.scroll)

    def end_view(self, painter: QPainter) -> None:
        painter.restore()
        if self.reach() <= 0:
            return
        # A thumb down the trailing edge says there is more, and how far through it is.
        track = QRectF(self.view.right() - BAR, self.view.top(), BAR, self.view.height())
        length = max(18.0, track.height() * self.view.height() / self.extent)
        top = track.top() + (track.height() - length) * self.scroll / self.reach()
        painter.fillRect(track, paint.color(self.tokens["text_dim"], 0.12))
        painter.fillRect(QRectF(track.left(), top, BAR, length), paint.color(self.tokens["text_dim"], 0.7))

    def highlight(self, painter: QPainter, key: str, rect: QRectF) -> bool:
        """The wash and corner brackets an element wears while it is hovered, linked to or locked."""
        pen = self.mark_pen(key)
        if not pen:
            return False
        painter.fillRect(rect.adjusted(0, 1, 0, -1), paint.color(self.tokens["accent"], 0.14))
        paint.brackets(painter, rect.adjusted(1, 2, -1, -2), pen)
        return True
