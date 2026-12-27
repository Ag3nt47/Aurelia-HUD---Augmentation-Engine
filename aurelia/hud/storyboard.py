"""The live storyboard, drawn as a braid.

Time runs from left to right. Each document, page or subject is a strand with a bead for every
moment that added something. Where two strands share something they cross and tie a knot, and swap
places, so the picture weaves itself as the person reads and works. A red knot is a contradiction,
an amber one a change, a green one an agreement.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..mind.braid import Bead, Braid, Crossing
from ..spatial.widgets import paint

HEAD, LANE, NAMES, FOOT, STEP = 30, 38, 168, 46, 46
KNOT = {"conflict": "conflict", "change": "causal", "agree": "same", "shared": "default"}


def weave(snapshot: dict, columns: int) -> tuple[list[tuple[str, object]], dict[str, list[tuple[int, float]]], list[str]]:
    """Where everything goes, with no drawing: the newest events in order, one column each; for
    each strand its lane at every column; and the strands' order at the end."""
    threads = {t.id: t for t in snapshot["threads"]}
    events: list[tuple[float, str, object]] = [(bead.at, t.id, bead) for t in threads.values() for bead in t.beads]
    events += [(c.at, c.a, c) for c in snapshot["crossings"] if c.a in threads and c.b in threads]
    events.sort(key=lambda e: (e[0], isinstance(e[2], Crossing)))
    events = events[-columns:]
    lanes = sorted(threads, key=lambda tid: min((e[0] for e in events if e[1] == tid), default=threads[tid].last))
    paths: dict[str, list[tuple[int, float]]] = {tid: [(-1, float(i))] for i, tid in enumerate(lanes)}
    for column, (_, owner, what) in enumerate(events):
        if isinstance(what, Crossing) and what.a != what.b:
            a, b = lanes.index(what.a), lanes.index(what.b)
            for tid in lanes:
                paths[tid].append((column, (a + b) / 2 if tid in (what.a, what.b) else float(lanes.index(tid))))
            lanes[a], lanes[b] = lanes[b], lanes[a]
        else:
            for tid in lanes:
                paths[tid].append((column, float(lanes.index(tid))))
    for tid in lanes:
        paths[tid].append((len(events), float(lanes.index(tid))))
    return [(owner, what) for _, owner, what in events], paths, lanes


class Storyboard(QWidget):
    closed = Signal()
    #: A strand was clicked: its name.
    chosen = Signal(str)

    def __init__(self, braid: Braid, tokens: dict[str, Any]) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setAccessibleName("Aurelia live storyboard")
        self.braid, self.tokens = braid, tokens
        self._drawn = -1
        self._data = braid.snapshot()
        self._spots: list[tuple[QRectF, str]] = []
        self._labels: list[tuple[QRectF, str]] = []
        self._hover = ""
        self._grab: Optional[QPointF] = None
        self._placed = False

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.update()

    def refresh(self) -> None:
        """Draws again only when something was woven since."""
        if not self.isVisible() or self._drawn == self.braid.version:
            return
        self._data = self.braid.snapshot()
        self._drawn = self._data["version"]
        self._fit()
        self.setAccessibleDescription(self.braid.words())
        self.update()

    def _fit(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        lanes = max(2, min(8, len(self._data["threads"])))
        wide, tall = min(980, screen.width() - 40), HEAD + lanes * LANE + FOOT + 14
        if not self._placed:
            self.setGeometry(QRect(screen.left() + 20, screen.bottom() - tall - 110, wide, tall))
            self._placed = True
        elif self.height() != tall:
            bottom = self.geometry().bottom()
            self.setGeometry(self.x(), max(screen.top(), bottom - tall + 1), wide, tall)

    def show_board(self) -> None:
        self._data = self.braid.snapshot()
        self._drawn = self._data["version"]
        self._fit()
        self.show()
        self.update()

    def color_of(self, thread_id: str):
        series = self.tokens["series"]
        return paint.color(series[(int(thread_id[1:]) if thread_id[1:].isdigit() else hash(thread_id)) % len(series)])

    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        outline = paint.shell(box, tokens)
        painter.fillPath(outline, paint.color(tokens["backing"], 0.93))
        painter.setPen(QPen(paint.color(tokens["border"]), float(tokens["border_width"])))
        painter.drawPath(outline)
        painter.setFont(paint.font(tokens, 0, bold=True))
        painter.setPen(paint.color(tokens["accent"]))
        paint.text(painter, QRectF(16, 4, 260, HEAD - 6), "LIVE STORYBOARD")
        painter.setFont(paint.font(tokens, -1.5))
        painter.setPen(paint.color(tokens["text_dim"]))
        counts = {kind: sum(c.kind == kind for c in self._data["crossings"]) for kind in KNOT}
        told = " · ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((len(self._data["threads"]), "thread"), (counts["conflict"], "contradiction"),
                                                                              (counts["change"], "change"), (counts["agree"], "agreement")))
        paint.text(painter, QRectF(280, 4, self.width() - 330, HEAD - 6), told, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cross = self._cross()
        painter.setPen(QPen(paint.color(tokens["text_dim"]), 1.6))
        painter.drawLine(cross.topLeft(), cross.bottomRight())
        painter.drawLine(cross.topRight(), cross.bottomLeft())
        self._strands(painter)
        self._foot(painter)
        painter.end()

    def _cross(self) -> QRectF:
        return QRectF(self.width() - 26, 11, 9, 9)

    def _strands(self, painter: QPainter) -> None:
        tokens = self.tokens
        self._spots, self._labels = [], []
        if not self._data["threads"]:
            painter.setPen(paint.color(tokens["text_dim"]))
            painter.setFont(paint.font(tokens))
            paint.text(painter, QRectF(16, HEAD, self.width() - 32, 2 * LANE), "Rest the reticle on what you are reading, and the story starts here.", Qt.AlignmentFlag.AlignCenter)
            return
        left, right = NAMES + 18.0, self.width() - 24.0
        columns = max(4, int((right - left) / STEP))
        events, paths, order = weave(self._data, columns)
        step = min(STEP * 1.6, (right - left) / max(4, len(events) + 1))
        threads = {t.id: t for t in self._data["threads"]}
        lanes = max(1, len(order))
        lane = min(LANE, (self.height() - HEAD - FOOT - 6) / lanes)

        def place(column: float, row: float) -> QPointF:
            return QPointF(left + (column + 1) * step, HEAD + 6 + (row + 0.5) * lane)

        focus = self._data["focus"]
        for tid in sorted(order, key=lambda t: t == focus):
            tone = self.color_of(tid)
            points = [place(column, row) for column, row in paths[tid]]
            path = QPainterPath(points[0])
            for before, after in zip(points, points[1:]):
                bend = (after.x() - before.x()) / 2
                path.cubicTo(before + QPointF(bend, 0), after - QPointF(bend, 0), after)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(paint.color(tokens["backing"]), 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))  # so that one passes over the other
            painter.drawPath(path)
            painter.setPen(QPen(paint.color(tone.name(), 1.0 if tid == focus else 0.62), 3.4 if tid == focus else 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
        starts = {tid: paths[tid][0][1] for tid in order}
        painter.setFont(paint.font(tokens, -1, bold=False))
        for tid, row in starts.items():
            middle = place(-1, row)
            label = QRectF(14, middle.y() - 9, NAMES - 8, 18)
            painter.setPen(self.color_of(tid) if tid != focus else paint.color(tokens["text"]))
            paint.text(painter, label, threads[tid].name, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._labels.append((label, threads[tid].name))
        for column, (owner, what) in enumerate(events):
            if isinstance(what, Bead):
                row = next(r for c, r in paths[owner] if c == column)
                spot = place(column, row)
                tone = self.color_of(owner)
                hollow = what.kind in ("idea", "question", "plan")
                painter.setPen(QPen(tone, 2))
                painter.setBrush(paint.color(tokens["backing"]) if hollow else tone)
                painter.drawEllipse(spot, 4.6, 4.6)
                self._spots.append((QRectF(spot.x() - 11, spot.y() - 11, 22, 22), f"{time.strftime('%H:%M', time.localtime(what.at))}  {threads[owner].name}: {what.text}"))
            else:
                row = next(r for c, r in paths[what.a] if c == column)
                spot = place(column, row)
                tone = paint.color(tokens["link"][KNOT[what.kind]])
                size = 8.5 if what.kind in ("conflict", "change") else 5.5
                painter.setPen(QPen(paint.color(tokens["backing"]), 2))
                painter.setBrush(tone)
                diamond = QPainterPath(spot + QPointF(0, -size))
                for corner in (QPointF(size, 0), QPointF(0, size), QPointF(-size, 0)):
                    diamond.lineTo(spot + corner)
                diamond.closeSubpath()
                painter.drawPath(diamond)
                if what.kind in ("conflict", "change"):
                    painter.setFont(paint.font(tokens, -2.5, bold=True))
                    note = f"{what.left} ≠ {what.right}" if what.kind == "conflict" else f"{what.left} → {what.right}"
                    painter.setPen(tone)
                    paint.text(painter, QRectF(spot.x() - 62, spot.y() + 8, 124, 13), note, Qt.AlignmentFlag.AlignCenter)
                self._spots.append((QRectF(spot.x() - 12, spot.y() - 12, 24, 24), self.braid.say(what)))

    def _foot(self, painter: QPainter) -> None:
        tokens = self.tokens
        line = self._hover
        tone = paint.color(tokens["text"])
        if not line:
            loud = [c for c in self.braid.notable() if c.kind in ("conflict", "change")]
            if loud:
                line, tone = self.braid.say(loud[0]), paint.color(tokens["link"][KNOT[loud[0].kind]])
            elif self._data["threads"]:
                line = self.braid.brief()[0]
        painter.setFont(paint.font(tokens, -0.5))
        painter.setPen(tone)
        rows = paint.wrap(paint.metrics(tokens, -0.5), line, self.width() - 34, 2)
        height = paint.metrics(tokens, -0.5).height()
        paint.lines(painter, 16, self.height() - 8 - height * max(1, len(rows)), self.width() - 34, rows, height)

    # -- the pointer ------------------------------------------------------------------------------------
    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None:
            self.move((event.globalPosition() - self._grab).toPoint())
            return
        spot = event.position()
        found = next((text for rect, text in reversed(self._spots) if rect.contains(spot)), "")
        if found != self._hover:
            self._hover = found
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._cross().adjusted(-7, -7, 7, 7).contains(event.position()):
            self.hide()
            self.closed.emit()
            return
        name = next((name for rect, name in self._labels if rect.contains(event.position())), "")
        if name:
            self.chosen.emit(name)
            return
        self._grab = event.position()

    def mouseReleaseEvent(self, event) -> None:
        self._grab = None

    def leaveEvent(self, event) -> None:
        if self._hover:
            self._hover = ""
            self.update()
