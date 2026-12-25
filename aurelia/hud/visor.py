"""The instruments around the edge of the screen, as in a helmet. Each shows something real:

- the tape at the top is the time, with what is coming up on it;
- the ladder on the left is what the person has given their attention to, and for how long;
- the block at the top right is the target: what it is, where, and, for a place, how far;
- the dials at the bottom left are the computer: processor, memory, graphics card, battery;
- the globe at the bottom right is the storyboard: a blip for each subject, joined where two meet,
  red where they disagree;
- the large ring stands around a target that is held.

Each is a small window of its own that lets every click through, dims when the pointer comes near, and
is painted again only when what it says has changed. Together they cost next to nothing at rest.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint

NEAR, DIMMED = 36, 0.14
PER_MINUTE = 3.0                # pixels of the time tape


@dataclass(frozen=True)
class Mark:
    """Something on the time tape."""

    at: datetime
    title: str
    due: bool = False


@dataclass(frozen=True)
class Blip:
    name: str
    minutes: float = 0.0            # of attention
    ago: float = 0.0                # minutes since it was last looked at
    conflict: bool = False


@dataclass
class Readings:
    """Everything the instruments show. The host fills it; nothing here is worked out twice."""

    now: datetime
    marks: list[Mark] = field(default_factory=list)
    blips: list[Blip] = field(default_factory=list)
    ties: list[tuple[int, int, bool]] = field(default_factory=list)
    here: str = ""                  # the subject under the reticle
    target: tuple[tuple[str, str], ...] = ()
    held: bool = False
    vitals: dict[str, float] = field(default_factory=dict)


class Piece(QWidget):
    """One instrument."""

    def __init__(self, tokens: dict[str, Any]) -> None:
        super().__init__()
        glass(self)
        self.tokens = tokens
        self._shown: Any = None
        self._dim = False
        self._hidden_from_captures = False

    def says(self, r: Readings) -> Any:
        """What it shows, as something to compare. None hides it."""
        raise NotImplementedError

    def draw(self, painter: QPainter, tone: QColor, soft: QColor, words: QColor) -> None:
        raise NotImplementedError

    def sync(self, r: Readings) -> bool:
        found = self.says(r)
        if found == self._shown:
            return False
        self._shown = found
        if found is None:
            self.hide()
        else:
            self.update()
            if not self.isVisible():
                self.show()
                if not self._hidden_from_captures:
                    self._hidden_from_captures = True
                    keep_out_of_captures(self)
        return True

    def near(self, x: float, y: float) -> None:
        dim = QRectF(self.geometry()).adjusted(-NEAR, -NEAR, NEAR, NEAR).contains(x, y)
        if dim != self._dim:
            self._dim = dim
            self.setWindowOpacity(DIMMED if dim else 1.0)

    def paintEvent(self, event) -> None:
        if self._shown is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.tokens
        self.draw(painter, paint.color(t["accent"]), paint.color(t["accent"], 0.35), paint.color(t["text"]))
        painter.end()

    @property
    def faint(self) -> QColor:
        return paint.color(self.tokens["text_dim"])

    # -- shared strokes
    def plate(self, painter: QPainter, rect: QRectF, cut: float = 9) -> None:
        path = QPainterPath()
        path.moveTo(rect.left() + cut, rect.top())
        for point in ((rect.right(), rect.top()), (rect.right(), rect.bottom() - cut), (rect.right() - cut, rect.bottom()), (rect.left(), rect.bottom()), (rect.left(), rect.top() + cut)):
            path.lineTo(*point)
        path.closeSubpath()
        painter.fillPath(path, paint.color(self.tokens["panel"], 0.84))
        painter.setPen(QPen(paint.color(self.tokens["accent"], 0.45), 1))
        painter.drawPath(path)

    def write(self, painter: QPainter, rect: QRectF, text: str, tone: QColor, size: float = -2, bold: bool = False, flags=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) -> None:
        painter.setFont(paint.font(self.tokens, size, bold=bold))
        painter.setPen(tone)
        paint.text(painter, rect, text, flags)


CENTRE = Qt.AlignmentFlag.AlignCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class TimeTape(Piece):
    """Now is in the middle; what is coming slides towards it."""

    def says(self, r: Readings) -> Any:
        around = [m for m in r.marks if abs((m.at - r.now).total_seconds()) < 5400]
        ahead = next((m for m in r.marks if m.at >= r.now), None)
        return r.now.replace(second=0, microsecond=0), tuple(around), ahead if ahead and ahead.at - r.now < timedelta(hours=18) else None

    def draw(self, painter, tone, soft, words) -> None:
        now, around, ahead = self._shown
        w, middle = self.width(), self.width() / 2
        self.plate(painter, QRectF(0.5, 0.5, w - 1, 29))
        painter.save()
        painter.setClipRect(QRectF(6, 0, w - 12, 30))
        first = now - timedelta(minutes=(w / 2) / PER_MINUTE)
        minute = first + timedelta(minutes=(5 - first.minute % 5) % 5)
        while (x := middle + (minute - now).total_seconds() / 60 * PER_MINUTE) < w:
            long = minute.minute % 30 == 0
            painter.setPen(QPen(tone if long else soft, 1))
            painter.drawLine(QPointF(x, 29), QPointF(x, 20 if long else 24))
            if long and abs(x - middle) > 34:
                self.write(painter, QRectF(x - 24, 4, 48, 14), f"{minute:%H:%M}", words, -3, flags=CENTRE)
            minute += timedelta(minutes=5)
        for mark in around:
            x = middle + (mark.at - now).total_seconds() / 60 * PER_MINUTE
            painter.setBrush(paint.color(self.tokens["severity"]["warning"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon([QPointF(x, 19), QPointF(x + 4, 24), QPointF(x, 29), QPointF(x - 4, 24)])
        painter.restore()
        painter.setBrush(tone)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon([QPointF(middle - 5, 30), QPointF(middle + 5, 30), QPointF(middle, 23)])
        self.write(painter, QRectF(middle - 34, 3, 68, 16), f"{now:%H:%M}", words, 0, True, CENTRE)
        if ahead:
            left = round((ahead.at - now).total_seconds() / 60)
            painter.fillRect(QRectF(20, 31, w - 40, 16), paint.color(self.tokens["panel"], 0.78))
            told = f"{ahead.title.upper()}  ·  {'NOW' if left < 1 else f'{left} MIN' if left < 60 else f'{left // 60} H {left % 60:02d}'}"
            self.write(painter, QRectF(20, 32, w - 40, 15), told, paint.color(self.tokens["severity"]["warning"]) if left <= 15 else words, -2, left <= 15, CENTRE)


class Ladder(Piece):
    """Minutes of attention, a rung for each subject."""

    ROOM = 7

    def says(self, r: Readings) -> Any:
        kept = sorted(r.blips, key=lambda b: b.ago)[:self.ROOM]
        return tuple((b.name, round(b.minutes, 1) if b.minutes < 10 else round(b.minutes), b.name == r.here, b.conflict) for b in kept) or None

    def draw(self, painter, tone, soft, words) -> None:
        rows, top, step = self._shown, 24, 30
        height = top + step * len(rows) + 4
        painter.fillRect(QRectF(4, 1, 116, 17), paint.color(self.tokens["panel"], 0.78))
        self.write(painter, QRectF(10, 2, 120, 16), "ATTENTION · MIN", self.faint, -3)
        most = max(1.0, *(row[1] for row in rows))
        painter.setPen(QPen(soft, 1))
        painter.drawLine(QPointF(4, top - 4), QPointF(4, height))
        for tick in range(int((height - top + 4) / 7.5) + 1):
            y = top - 4 + tick * 7.5
            painter.drawLine(QPointF(4, y), QPointF(9 if tick % 4 else 15, y))
        good, bad = paint.color(self.tokens["link"]["same"]), paint.color(self.tokens["severity"]["critical"])
        for number, (name, minutes, here, conflict) in enumerate(rows):
            y = top + number * step
            colour = bad if conflict else good if here else tone
            painter.fillRect(QRectF(18, y, self.width() - 19, 24), paint.color(self.tokens["panel"], 0.86 if here else 0.72))
            painter.fillRect(QRectF(18, y + 22, (self.width() - 20) * minutes / most, 2), colour)
            self.write(painter, QRectF(22, y + 1, 38, 20), f"{minutes:g}", colour, 0, True)
            self.write(painter, QRectF(58, y + 1, self.width() - 62, 20), name, words if here else self.faint, -2)
            if here:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(good)
                painter.drawPolygon([QPointF(10, y + 7), QPointF(17, y + 12), QPointF(10, y + 17)])


class TargetBlock(Piece):
    def says(self, r: Readings) -> Any:
        return (r.target, r.held) if r.target else None

    def draw(self, painter, tone, soft, words) -> None:
        rows, held = self._shown
        self.plate(painter, QRectF(0.5, 0.5, self.width() - 1, 18 + 15 * len(rows)))
        amber = paint.color(self.tokens["severity"]["warning"])
        for corner, (dx, dy) in ((QPointF(3, 3), (1, 1)),):
            painter.setPen(QPen(amber if held else tone, 1.6))
            painter.drawLine(corner, corner + QPointF(10 * dx, 0))
            painter.drawLine(corner, corner + QPointF(0, 10 * dy))
        self.write(painter, QRectF(18, 2, 110, 14), "TGT HELD" if held else "TGT", amber if held else tone, -2, True)
        for number, (name, value) in enumerate(rows):
            y = 16 + 15 * number
            self.write(painter, QRectF(10, y, 44, 15), name, self.faint, -2.5)
            self.write(painter, QRectF(56, y, self.width() - 64, 15), value, words, -2, flags=RIGHT)


class Dials(Piece):
    """Round gauges. A needle that would only tremble is left where it is."""

    NAMES = (("cpu", "CPU"), ("memory", "MEM"), ("gpu", "GPU"), ("vram", "VRAM"), ("battery", "BAT"))

    def says(self, r: Readings) -> Any:
        before = dict(self._shown or ())
        found = []
        for key, name in self.NAMES:
            if key in r.vitals:
                value = round(r.vitals[key])
                old = before.get(name)
                found.append((name, old if old is not None and abs(old - value) < 4 else value))
        return tuple(found) or None

    def draw(self, painter, tone, soft, words) -> None:
        size = 58
        for number, (name, value) in enumerate(self._shown):
            c = QPointF(30 + number * (size + 6), 31)
            high = value <= 15 if name == "BAT" else value >= 90
            colour = paint.color(self.tokens["severity"]["critical"]) if high else tone
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(paint.color(self.tokens["panel"], 0.84))
            painter.drawEllipse(c, 28, 28)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = QRectF(c.x() - 25, c.y() - 25, 50, 50)
            painter.setPen(QPen(soft, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(ring, 225 * 16, -270 * 16)
            painter.setPen(QPen(colour, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(ring, 225 * 16, round(-270 * 16 * min(100, value) / 100))
            painter.setPen(QPen(soft, 1))
            for tick in range(0, 11, 2):
                angle = math.radians(225 - 27 * tick)
                painter.drawLine(c + QPointF(math.cos(angle) * 19, -math.sin(angle) * 19), c + QPointF(math.cos(angle) * 22, -math.sin(angle) * 22))
            self.write(painter, QRectF(c.x() - 20, c.y() - 10, 40, 18), f"{value}", words, 0, True, CENTRE)
            self.write(painter, QRectF(c.x() - 20, c.y() + 8, 40, 14), name, self.faint, -3.5, flags=CENTRE)


class Globe(Piece):
    """Subjects around the middle: the nearer, the more recently looked at. A subject keeps its
    direction for good, so the picture is learned rather than read."""

    ROOM = 9

    def says(self, r: Readings) -> Any:
        if not r.blips:
            return None
        order = sorted(range(len(r.blips)), key=lambda i: r.blips[i].ago)[:self.ROOM]
        place = {i: n for n, i in enumerate(order)}
        rings = lambda ago: 0 if ago < 1 else 1 if ago < 5 else 2 if ago < 20 else 3
        return (tuple((r.blips[i].name, rings(r.blips[i].ago), r.blips[i].conflict, r.blips[i].name == r.here) for i in order),
                tuple((place[a], place[b], bad) for a, b, bad in r.ties if a in place and b in place))

    def draw(self, painter, tone, soft, words) -> None:
        blips, ties = self._shown
        c, full = QPointF(self.width() / 2, 74), 70
        painter.setPen(QPen(paint.color(self.tokens["accent"], 0.5), 1.4))
        painter.setBrush(paint.color(self.tokens["panel"], 0.84))
        painter.drawEllipse(c, full, full)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(paint.color(self.tokens["accent"], 0.2), 1))
        for part in (0.33, 0.66):
            painter.drawEllipse(c, full * part, full * part)         # and the meridians of a globe
            painter.drawEllipse(c, full * part, full)
        painter.drawLine(c - QPointF(full, 0), c + QPointF(full, 0))
        painter.drawLine(c - QPointF(0, full), c + QPointF(0, full))
        spots = []
        for name, ring, _, _ in blips:
            turn = int.from_bytes(hashlib.sha256(name.encode()).digest()[:2], "big") / 65536 * math.tau
            far = full * (0.24, 0.45, 0.66, 0.86)[ring]
            spots.append(c + QPointF(math.cos(turn) * far, math.sin(turn) * far))
        bad, good = paint.color(self.tokens["severity"]["critical"]), paint.color(self.tokens["link"]["same"])
        for a, b, conflict in ties:
            painter.setPen(QPen(bad if conflict else paint.color(self.tokens["accent"], 0.55), 1.3 if conflict else 1))
            painter.drawLine(spots[a], spots[b])
        for spot, (name, _, conflict, here) in zip(spots, blips):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bad if conflict else good if here else tone)
            painter.drawEllipse(spot, 4 if here or conflict else 3, 4 if here or conflict else 3)
        clash = next((name for name, _, conflict, _ in blips if conflict), "")
        here = next((name for name, _, _, at in blips if at), "")
        painter.fillRect(QRectF(0, 148, self.width(), 16), paint.color(self.tokens["panel"], 0.78))
        self.write(painter, QRectF(0, 148, self.width(), 15), f"CONFLICT · {clash}" if clash else here or f"{len(blips)} SUBJECTS", bad if clash else words, -2.5, bool(clash), CENTRE)


class Ring(Piece):
    """The large broken ring around a target that is held."""

    def __init__(self, tokens) -> None:
        super().__init__(tokens)
        self.rect_of: Optional[QRectF] = None

    def says(self, r: Readings) -> Any:
        return (round(self.rect_of.width()), round(self.rect_of.height())) if r.held and self.rect_of is not None else None

    def around(self, rect: Optional[QRectF]) -> None:
        """Fits it to what is held. Something large has corners of its own already and gets no ring."""
        self.rect_of = rect if rect is not None and rect.width() <= 420 and rect.height() <= 260 else None
        if self.rect_of is not None:
            reach = math.hypot(rect.width(), rect.height()) / 2 + 34
            self.setGeometry(QRect(round(rect.center().x() - reach), round(rect.center().y() - reach), round(reach * 2), round(reach * 2)))

    def draw(self, painter, tone, soft, words) -> None:
        c = QRectF(self.rect()).center()
        r = self.width() / 2 - 12
        amber = paint.color(self.tokens["severity"]["warning"])
        painter.setPen(QPen(tone, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        ring = QRectF(c.x() - r, c.y() - r, r * 2, r * 2)
        for start, span in ((20, 50), (110, 50), (200, 50), (290, 50)):
            painter.drawArc(ring, start * 16, span * 16)
        painter.setPen(QPen(soft, 1))
        painter.drawEllipse(c, r - 6, r - 6)
        for degree in range(0, 360, 6):
            angle, long = math.radians(degree), degree % 30 == 0
            way = QPointF(math.cos(angle), math.sin(angle))
            painter.drawLine(c + way * (r + 4), c + way * (r + (11 if long else 7)))
        painter.setPen(QPen(amber, 2))
        for degree in (0, 90, 180, 270):
            way = QPointF(math.cos(math.radians(degree)), math.sin(math.radians(degree)))
            painter.drawLine(c + way * (r - 10), c + way * (r + 11))


class Visor(QObject):
    """``readings`` is asked once a second; ``changed`` is called when something was drawn."""

    def __init__(self, tokens: dict[str, Any], parent: QObject, readings: Callable[[], Readings], changed: Callable[[], None]) -> None:
        super().__init__(parent)
        self._readings, self._changed = readings, changed
        self.tape, self.ladder, self.block = TimeTape(tokens), Ladder(tokens), TargetBlock(tokens)
        self.dials, self.globe, self.ring = Dials(tokens), Globe(tokens), Ring(tokens)
        self.pieces: tuple[Piece, ...] = (self.tape, self.ladder, self.block, self.dials, self.globe, self.ring)
        self.on = False
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.sync)

    def _place(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        wide = min(540, area.width() // 3)
        self.tape.setGeometry(area.left() + (area.width() - wide) // 2, area.top() + 6, wide, 48)
        self.ladder.setGeometry(area.left() + 14, area.top() + area.height() // 6, 176, 24 + 30 * Ladder.ROOM + 6)
        self.block.setGeometry(area.right() - 244, area.top() + 14, 230, 18 + 15 * 7 + 2)
        self.dials.setGeometry(area.left() + 14, area.bottom() - 74, 64 * len(Dials.NAMES), 62)
        self.globe.setGeometry(area.right() - 172, area.bottom() - 176, 160, 166)

    def start(self) -> None:
        self.on = True
        self._place()
        self.sync()
        self._timer.start()

    def stop(self) -> None:
        self.on = False
        self._timer.stop()
        for piece in self.pieces:
            piece.hide()
            piece._shown = None
        self._changed()

    def sync(self) -> None:
        if not self.on:
            return
        self._place()
        readings = self._readings()
        # Every one is asked, also after the first that changed.
        if any([piece.sync(readings) for piece in self.pieces]):
            self._changed()

    def pointer(self, x: float, y: float) -> None:
        for piece in self.pieces:
            if piece is not self.ring and piece.isVisible():
                piece.near(x, y)

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        for piece in self.pieces:
            piece.tokens = tokens
            piece.update()

    def visible(self) -> list[Piece]:
        return [piece for piece in self.pieces if piece.isVisible()]
