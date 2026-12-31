"""What ties the findings of a video together, drawn: the place in the middle, round it what was read, driven past and
reported, each with her snapshot of it, and a numbered line for every tie. The same numbers stand before the sentences below.

A line that fits is drawn whole, one that goes against the rest is broken and in the colour of a warning.
"""

from __future__ import annotations

import math
import time
from typing import Any, Callable, Mapping, Optional, Sequence

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..mind.fieldreport import AGAINST, FITS, Tie
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint

HEAD, FOOT = 26, 8
DRAWN = 250                     # the drawing's height
WIDER = 150                     # so much further than its column it reaches, on a screen that has the room
SIDE = 46                       # a node with a snapshot
DRAW_S = 0.35                   # one line after another is drawn in this time
MOST = 6                        # ties
LINE = 16


class LinkBoard(QWidget):
    """A guest of the right column, as ``ScanPanel`` is of the left."""

    rank = float("inf")
    place = "right"

    def __init__(self, tokens: dict[str, Any], changed: Callable[[], None], still: bool = False) -> None:
        super().__init__()
        glass(self)
        self.tokens, self._changed, self._still = tokens, changed, still
        self.side, self.title = "", ""
        self.ties: list[Tie] = []
        self.pictures: Mapping[str, QImage] = {}
        self.nodes: list[str] = []
        self._at, self._since = QPointF(), 0.0
        self._wide = 280                # as wide as it stands: how tall it wants to be follows from that
        self._kept_out = False
        self._moves = QTimer(self, interval=33)
        self._moves.timeout.connect(self._step)

    def show_ties(self, title: str, ties: Sequence[Tie], pictures: Mapping[str, QImage], at: QPointF) -> None:
        ties = list(ties)[:MOST]
        if ties == self.ties and title == self.title:
            return
        fresh = not self.ties
        self.title, self.ties, self.pictures, self._at = title, ties, pictures, at
        self.nodes = list(dict.fromkeys(source for tie in ties for source in tie.from_))
        middle = next((node for node in self.nodes if node.startswith("place: ")), None)
        if middle is not None:
            self.nodes.remove(middle)
            self.nodes.insert(0, middle)
        if fresh and not self._still:
            self._since = time.monotonic()
            self._moves.start()
        self._changed()
        self.update()

    def clear(self) -> None:
        if self.ties:
            self.ties, self.nodes, self.pictures = [], [], {}
            self._moves.stop()
            self.hide()
            self._changed()

    def _step(self) -> None:
        self.update()
        if time.monotonic() - self._since > DRAW_S * (len(self.ties) + 1):
            self._moves.stop()

    # -- as one of the windows of a column
    def wanted(self) -> int:
        return self._with(len(self.ties)) if self.ties else 0

    def shorter(self) -> tuple[int, ...]:
        """How tall it is with fewer of its sentences, down to the drawing alone: it never lies over what stands under it."""
        return tuple(self._with(n) for n in range(len(self.ties) - 1, -1, -1))

    def _with(self, lines: int) -> int:
        return HEAD + DRAWN + self._lines(self._wide, lines) + FOOT

    def _lines(self, wide: float, many: int) -> int:
        measure = paint.metrics(self.tokens, -1)
        return sum(LINE * len(paint.wrap(measure, tie.what, wide - 48, 4)) + 6 for tie in self.ties[:many])

    def about(self) -> QPointF:
        return self._at

    def put(self, rect: Optional[QRect]) -> None:
        if rect is None:
            self.hide()
            return
        screen = self.screen().geometry() if self.screen() is not None else rect
        room = WIDER if screen.width() >= 1500 else 0
        self.setGeometry(rect.adjusted(-room, 0, 0, 0) if rect.center().x() > screen.center().x() else rect.adjusted(0, 0, room, 0))
        if self.width() != self._wide:
            self._wide = self.width()
            QTimer.singleShot(0, self._changed)
        if not self.isVisible():
            self.show()
            if not self._kept_out:
                self._kept_out = True
                keep_out_of_captures(self)

    # -- the drawing
    def spots(self, area: QRectF) -> dict[str, QPointF]:
        """Where each node stands: the place in the middle, the others round it. Without a place they stand on the ring alone."""
        ring = self.nodes[1:] if self.nodes and self.nodes[0].startswith("place: ") else self.nodes
        out = {} if ring is self.nodes else {self.nodes[0]: area.center()}
        for n, node in enumerate(ring):
            turn = -math.pi / 2 + 2 * math.pi * (n + (0.5 if len(ring) == 2 else 0.0)) / max(1, len(ring))
            out[node] = QPointF(area.center().x() + math.cos(turn) * (area.width() / 2 - (62 if area.width() > 340 else 42)), area.center().y() + math.sin(turn) * (area.height() / 2 - 40))
        return out

    @paint.safely
    def paintEvent(self, event) -> None:
        t = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        whole = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        accent, words, faint = paint.color(t["accent"]), paint.color(t["text"]), paint.color(t["text_dim"])
        warning, good = paint.color(t["severity"]["warning"]), paint.color(t["link"]["same"])
        outline = paint.shell(whole, t)
        painter.fillPath(outline, paint.color(t["backing"], 0.94))
        painter.setPen(QPen(paint.color(t["border"]), float(t["border_width"])))
        painter.drawPath(outline)
        left, middle = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignCenter
        painter.setFont(paint.font(t, -1, bold=True))
        painter.setPen(accent)
        paint.text(painter, QRectF(14, 4, whole.width() - 28, HEAD - 4), self.title.upper(), left)
        area = QRectF(10, HEAD, whole.width() - 20, DRAWN)
        spots, gone = self.spots(area), 1e9 if self._still or not self._moves.isActive() else (time.monotonic() - self._since) / DRAW_S
        tone = {AGAINST: warning, FITS: good}
        badges = []
        for n, tie in enumerate(self.ties):
            share = max(0.0, min(1.0, gone - n))
            if not share or len(tie.from_) < 2:
                continue
            a, b = spots[tie.from_[0]], spots[tie.from_[1]]
            pen = QPen(tone.get(tie.how, accent), 1.6, Qt.PenStyle.DashLine if tie.how == AGAINST else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            # Two ties between the same two stand beside each other, each a little bent.
            twin = sum(set(other.from_) == set(tie.from_) for other in self.ties[:n])
            bend = QPointF(-(b.y() - a.y()), b.x() - a.x()) * (0.16 * twin * (-1 if twin % 2 else 1))
            path = QPainterPath(a)
            path.quadTo((a + b) / 2 + bend, a + (b - a) * share)
            painter.drawPath(path)
            if share == 1.0:
                badges.append((path.pointAtPercent(0.5), str(n + 1), pen.color()))
        for node, spot in spots.items():
            kind, _, name = node.partition(": ")
            name, image = name or kind, self.pictures.get(node)
            main = kind == "place"
            box = QRectF(0, 0, 76 if main else SIDE + 12, 30 if main else SIDE - 8 if image is not None else 22)
            box.moveCenter(spot)
            painter.fillRect(box, paint.color(t["backing"], 1.0))
            painter.setPen(QPen(accent if main else faint, 1.6 if main else 1.0))
            painter.drawRect(box)
            painter.setFont(paint.font(t, -2, bold=True))
            if image is not None and image.width() and image.height():
                scale = min((box.width() - 4) / image.width(), (box.height() - 4) / image.height())
                wide, high = image.width() * scale, image.height() * scale
                painter.drawImage(QRectF(spot.x() - wide / 2, spot.y() - high / 2, wide, high), image)
            else:
                painter.setPen(accent if main else faint)
                paint.text(painter, box, "◎ PLACE" if main else {"sign": "≡", "signs": "≡", "aircraft": "✈", "news": "NEWS", "number plates": "▣", "live position": "NOW"}.get(kind, "·"), middle)
            across = min(124.0, painter.fontMetrics().horizontalAdvance(name) + 6.0)
            label = QRectF(max(4.0, min(whole.width() - across - 4, spot.x() - across / 2)), box.bottom() + 1, across, 15)
            painter.fillRect(label, paint.color(t["backing"], 0.85))
            painter.setPen(words)
            paint.text(painter, label, name, middle)
        painter.setFont(paint.font(t, -2, bold=True))
        for spot, number, color in badges:
            painter.setBrush(paint.color(t["backing"], 1.0))
            painter.setPen(QPen(color, 1.4))
            painter.drawEllipse(spot, 8.5, 8.5)
            paint.text(painter, QRectF(spot.x() - 9, spot.y() - 9, 18, 18), number, middle)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        y = HEAD + DRAWN + 2.0
        for n, tie in enumerate(self.ties):
            rows = paint.wrap(paint.metrics(t, -1), tie.what, self.width() - 48, 4)
            if gone < n or y + LINE * len(rows) > self.height():
                break
            painter.setFont(paint.font(t, -1, bold=True))
            painter.setPen(tone.get(tie.how, accent))
            paint.text(painter, QRectF(12, y, 22, 16), str(n + 1), left)
            painter.setFont(paint.font(t, -1))
            painter.setPen(words)
            paint.lines(painter, 36, y, whole.width() - 46, rows, LINE)
            y += LINE * len(rows) + 6
        painter.end()
