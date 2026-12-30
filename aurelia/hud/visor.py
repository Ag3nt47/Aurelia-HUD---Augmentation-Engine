"""The instruments around the edge of the screen, as in a helmet. Each shows something real:

- the tape at the top is the time, with what is coming up on it;
- the ladder on the right is what the person has given their attention to, and for how long;
- the block at the top right is the target: what it is, where, and, for a place, how far;
- the dials at the bottom left are the computer: processor, memory, graphics card, battery;
- the globe at the bottom right is the storyboard: a blip for each subject, joined where two meet,
  red where they disagree;
- the scale down the right side is the whole day, with what is on it;
- the large ring closes around whatever is locked on to, and a line leads from it to a box that says what it
  is, what state it is in and what can be done with it. Held, it turns amber and stays.

Each is a small window of its own that lets every click through, dims when the pointer comes near, and
is painted again only when what it says has changed. Together they cost next to nothing at rest.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..reticle.window import glass, keep_out_of_captures
from ..spatial.widgets import paint

NEAR, DIMMED = 36, 0.14
FADE_MS = 400                   # the box about what the pointer is on goes out this slowly when nobody is at the pointer: nothing happened that should catch the eye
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
    known: tuple[tuple[str, str, str], ...] = ()    # about what is locked: what, its value, and agree, conflict, change or nothing
    vitals: dict[str, float] = field(default_factory=dict)
    locked: bool = False            # rested on long enough to be told about
    title: str = ""                 # what kind of thing it is
    tag: str = ""                   # a state of hers that lasts, in a word or two


class Piece(QWidget):
    """One instrument."""

    stays = True                    # has a place of its own; otherwise it goes where the target is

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

    @paint.safely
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
    def plate(self, painter: QPainter, rect: QRectF, cut: float = 9, cover: float = 0.84) -> None:
        path = QPainterPath()
        path.moveTo(rect.left() + cut, rect.top())
        for point in ((rect.right(), rect.top()), (rect.right(), rect.bottom() - cut), (rect.right() - cut, rect.bottom()), (rect.left(), rect.bottom()), (rect.left(), rect.top() + cut)):
            path.lineTo(*point)
        path.closeSubpath()
        painter.fillPath(path, paint.color(self.tokens["panel"], cover))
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
        return r.now.replace(second=0, microsecond=0), tuple(around), ahead if ahead and ahead.at - r.now < timedelta(hours=18) else None, r.tag

    def draw(self, painter, tone, soft, words) -> None:
        now, around, ahead, tag = self._shown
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
            if long and abs(x - middle) > 34 and not (tag and x < 144):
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
        if tag:
            painter.fillRect(QRectF(8, 3, 112, 15), paint.color(self.tokens["panel"], 0.9))
            self.write(painter, QRectF(12, 3, 106, 15), tag, paint.color(self.tokens["severity"]["warning"]), -3, True)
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

    def end(self) -> int:
        """Where the last gauge ends: a computer without a graphics card or a battery has fewer of them than there is room for."""
        return self.geometry().left() + 64 * len(self._shown or ())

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


class DayScale(Piece):
    """The day from midnight to midnight. What is over is dim."""

    def says(self, r: Readings) -> Any:
        day = r.now.date()
        return r.now.hour * 60 + r.now.minute // 5 * 5, tuple((m.at.hour * 60 + m.at.minute, m.due) for m in r.marks if m.at.date() == day)

    def draw(self, painter, tone, soft, words) -> None:
        now, marks = self._shown
        top, tall, line = 10, self.height() - 20, self.width() - 12
        at = lambda minute: top + tall * minute / 1440
        green, amber = paint.color(self.tokens["link"]["same"]), paint.color(self.tokens["severity"]["warning"])
        painter.fillRect(QRectF(4, 0, self.width() - 4, self.height()), paint.color(self.tokens["panel"], 0.55))
        painter.setPen(Qt.PenStyle.NoPen)
        for quarter in range(0, 1441, 15):
            colour = QColor(green)
            colour.setAlphaF(0.35 if quarter < now else 0.95)
            painter.setBrush(colour)
            painter.drawEllipse(QPointF(line, at(quarter)), 1.1, 1.1)
        for hour in range(0, 25, 3):
            colour = QColor(green)
            colour.setAlphaF(0.45 if hour * 60 < now else 1.0)
            painter.setPen(QPen(colour, 1.4))
            painter.drawLine(QPointF(line - 9, at(hour * 60)), QPointF(line - 2, at(hour * 60)))
            if abs(at(hour * 60) - at(now)) > 11:
                self.write(painter, QRectF(4, at(hour * 60) - 7, line - 16, 14), f"{hour:02d}", colour, -3, flags=RIGHT)
        painter.setPen(Qt.PenStyle.NoPen)
        for minute, due in marks:
            painter.setBrush(paint.color(self.tokens["severity"]["critical"]) if due else amber)
            painter.drawPolygon([QPointF(line + 1, at(minute)), QPointF(line + 6, at(minute) - 4), QPointF(line + 11, at(minute)), QPointF(line + 6, at(minute) + 4)])
        painter.setBrush(tone)
        painter.drawPolygon([QPointF(line - 1, at(now)), QPointF(line - 9, at(now) - 5), QPointF(line - 9, at(now) + 5)])
        self.write(painter, QRectF(0, at(now) - 8, line - 11, 16), "NOW", words, -3, True, RIGHT)


def _seen_by_the_ring(rect: Optional[QRectF]) -> Optional[QRectF]:
    """Something large has corners of its own already and gets no ring."""
    return rect if rect is not None and rect.width() <= 420 and rect.height() <= 260 else None


def _reach(rect: QRectF) -> float:
    return math.hypot(rect.width(), rect.height()) / 2 + 34


class _Unfolds(Piece):
    """A piece that comes with a movement, once, and then stands still."""

    stays = False
    TAKES_MS = 150

    def __init__(self, tokens) -> None:
        super().__init__(tokens)
        self.rect_of: Optional[QRectF] = None
        self.motion, self.come = True, 1.0
        self._turn = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=self.TAKES_MS)
        self._turn.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._turn.valueChanged.connect(self._turned)

    def _turned(self, value: float) -> None:
        self.come = float(value)
        self.update()

    def sync(self, r: Readings) -> bool:
        was = self.isVisible()
        if self.motion and not was:
            self.come = 0.0
        changed = super().sync(r)
        if self.isVisible() and not was and self.motion:
            self._turn.start()
        elif self._shown is None or not self.motion:
            self._turn.stop()
            self.come = 1.0
        return changed


class LockCard(_Unfolds):
    """What there is to say about the thing that is locked on to, at the end of a line from its ring."""

    WIDE, RUN = 320, 34             # the box, and how far the line goes sideways and down to it
    LINES = 3                       # of one value

    def __init__(self, tokens) -> None:
        super().__init__(tokens)
        self.sides, self._area = (1, 1), QRect(0, 0, 1920, 1080)
        self.over: Optional[QRectF] = None      # a window that no other can be above: the box goes beside it
        self.others: list[QRect] = []           # what it had better not cover
        self.reading: Optional[QRect] = None    # the box of text the target is a word of: that least of all
        # On a picture it does not lie beside the target, which is on the picture too, but in the column at the edge.
        self.aside = False
        self.told: Callable[[], bool] = lambda: False       # a window there says the same already
        self.moved_aside: Callable[[], None] = lambda: None
        self.resting = False                    # nobody is at the pointer, and she follows a video by herself: it is out of the picture until the pointer moves
        self.side, self.rank, self._tall_now = "", float("inf"), 0

    def says(self, r: Readings) -> Any:
        if self.resting and not r.held or not (r.held or r.locked) or not r.known or self.rect_of is None or self.aside and self.told():
            return None
        measure = paint.metrics(self.tokens, -1.5)
        rows = tuple((name, tuple(paint.wrap(measure, value, self.WIDE - 108, self.LINES)), state) for name, value, state in r.known)
        if self.aside:
            self._tall_now = self._tall(rows)
        else:
            self._fit(self._tall(rows))
        return r.title, rows, r.held, self.sides

    def sync(self, r: Readings) -> bool:
        before = self.wanted()
        changed = super().sync(r)
        if self.wanted() != before:
            self.moved_aside()
        return changed

    # -- as one of the windows of a column
    def wanted(self) -> int:
        return self._tall_now + 2 if self.aside and self._shown is not None else 0

    def about(self) -> QPointF:
        return self.rect_of.center() if self.rect_of is not None else QPointF()

    def put(self, rect: Optional[QRect]) -> None:
        if rect is None:
            self.hide()
        else:
            self.setGeometry(rect)

    @staticmethod
    def _tall(rows) -> int:
        return 26 + sum(16 * len(lines) + 2 for _, lines, _ in rows)

    def around(self, rect: Optional[QRectF], area: QRect, point: Optional[QPointF] = None) -> None:
        """Beside the target. One too large to be beside gets it near the pointer."""
        self._area = area
        if rect is not None and _seen_by_the_ring(rect) is None:
            rect = None if point is None else QRectF(point.x() - 20, point.y() - 20, 40, 40)
        self.rect_of = rect

    def _fit(self, box: int) -> None:
        rect, area = self.rect_of, self._area
        wide, tall = self.WIDE + self.RUN + 8, box + self.RUN + 2
        x, y = rect.center().x(), rect.center().y()
        if self.over is not None:
            right = self.over.right() + wide <= area.right()
            self.sides = (1 if right else -1, 1)
            self.setGeometry(round(self.over.right() if right else self.over.left() - wide), round(max(area.top(), min(y, area.bottom() - tall))), wide, tall)
            return
        out = (_reach(rect) - 12) * math.sqrt(0.5)      # where the ring is at 45 degrees
        inner, best = area.adjusted(0, 0, -60, -100), None
        for right, down in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            place = QRect(round(x + out if right > 0 else x - out - wide), round(y + out if down > 0 else y - out - tall), wide, tall)
            size = lambda r: r.width() * r.height() if r.isValid() else 0
            cost = 4 * (size(place) - size(place.intersected(inner))) + sum(size(place.intersected(other)) for other in self.others)
            if self.reading is not None:        # of the four sides, the one that hides least of what is being read
                cost += 2 * size(place.intersected(self.reading))
            if best is None or cost < best[0] - 200:
                best = cost, place, (right, down)
        self.sides = best[2]
        self.setGeometry(best[1])

    def draw(self, painter, tone, soft, words) -> None:
        title, rows, held, (right, down) = self._shown
        w, h, tall = self.width(), self.height(), self._tall(rows)
        flip_x, flip_y = (lambda x: x if right > 0 else w - x), (lambda y: y if down > 0 else h - y)
        left = self.RUN + 6 if right > 0 else 1
        box = QRectF(left, self.RUN if down > 0 else h - self.RUN - tall, self.WIDE, tall) if not self.aside else QRectF(1, 1, w - 2, tall)
        bad, good, amber = paint.color(self.tokens["severity"]["critical"]), paint.color(self.tokens["link"]["same"]), paint.color(self.tokens["severity"]["warning"])
        colours = {"conflict": bad, "agree": good, "change": amber}
        clash = any(state == "conflict" for _, _, state in rows)
        head = bad if clash else amber if held else tone
        # First the line runs out to where the box will be, then the box opens.
        run, fold = min(1.0, self.come / 0.4), max(0.0, (self.come - 0.4) / 0.6)
        if self.aside:
            run, fold = 0.0, self.come
        painter.setPen(QPen(head, 1.6))
        way = [QPointF(flip_x(1), flip_y(1)), QPointF(flip_x(self.RUN / 2), flip_y(self.RUN / 2)), QPointF(flip_x(self.RUN + 60), flip_y(self.RUN / 2)), QPointF(flip_x(self.RUN + 60), flip_y(self.RUN))]
        for number, (a, b) in enumerate(zip(way, way[1:])):
            part = min(1.0, max(0.0, run * 3 - number))
            if part > 0:
                painter.drawLine(a, a + (b - a) * part)
        if fold <= 0:
            return
        if not self.aside:
            painter.fillRect(QRectF(way[2].x() - 3, way[2].y() - 3, 6, 6), head)
        if fold < 1:
            open_ = QRectF(box.left() - 1, box.top() - 1, box.width() + 2, (box.height() + 2) * fold)
            if down < 0:
                open_.moveBottom(box.bottom() + 1)
            painter.setClipRect(open_)
        self.plate(painter, box, cover=0.96)           # it often lies on text
        painter.fillRect(QRectF(box.left(), box.top() + 9, 2, 14), head)
        self.write(painter, QRectF(box.left() + 10, box.top() + 3, box.width() - 80, 16), "SOURCES DISAGREE" if clash else title, head, -2, True)
        self.write(painter, QRectF(box.right() - 72, box.top() + 3, 62, 16), "HELD" if held else "LOCKED", head, -3, True, RIGHT)
        y = box.top() + 21
        for name, lines, state in rows:
            self.write(painter, QRectF(box.left() + 10, y, 78, 16), name, self.faint, -2.5)
            for line in lines:
                self.write(painter, QRectF(box.left() + 92, y, box.width() - 102, 16), line, colours.get(state, words), -1.5, state == "conflict")
                y += 16
            y += 2


class Ring(_Unfolds):
    """The large broken ring around a target that is locked on to. It turns and closes in once, and then
    stands still: thin while the pointer only rests there, whole and with amber marks when it is held."""

    TAKES_MS = 210
    OUT = 16                        # how much wider it starts

    def says(self, r: Readings) -> Any:
        return (round(self.rect_of.width()), round(self.rect_of.height()), r.held) if (r.held or r.locked) and self.rect_of is not None else None

    def around(self, rect: Optional[QRectF]) -> None:
        """Fits it to the target."""
        self.rect_of = _seen_by_the_ring(rect)
        if self.rect_of is not None:
            reach = _reach(rect) + self.OUT
            self.setGeometry(QRect(round(rect.center().x() - reach), round(rect.center().y() - reach), round(reach * 2), round(reach * 2)))

    def draw(self, painter, tone, soft, words) -> None:
        c = QRectF(self.rect()).center()
        held = self._shown[2]
        r = self.width() / 2 - 12 - self.OUT * self.come        # closing in from outside
        amber = paint.color(self.tokens["severity"]["warning"])
        painter.setPen(QPen(tone, 3 if held else 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        ring = QRectF(c.x() - r, c.y() - r, r * 2, r * 2)
        for start, span in ((20, 50), (110, 50), (200, 50), (290, 50)):
            painter.drawArc(ring, round((start + 140 * (1 - self.come)) * 16), round(span * self.come * 16))
        painter.setPen(QPen(soft, 1))
        if not held:
            for degree in (0, 90, 180, 270):
                way = QPointF(math.cos(math.radians(degree)), math.sin(math.radians(degree)))
                painter.drawLine(c + way * (r - 4), c + way * (r + 7))
            return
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
        self.day, self.card = DayScale(tokens), LockCard(tokens)
        self.pieces: tuple[Piece, ...] = (self.tape, self.ladder, self.block, self.dials, self.globe, self.day, self.ring, self.card)
        self.area = QRect(0, 0, 1920, 1080)
        self.on = False
        self.taken: Callable[[], list[QRect]] = list        # her windows: an instrument makes way for them
        self.lit = 99                           # how many are awake: at the start they come one after another
        self.resting = False                    # the box about what the pointer is on is put away: see ``rest``
        self._fade = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=FADE_MS)
        self._fade.valueChanged.connect(lambda value: self.card.setWindowOpacity(float(value)))
        self._fade.finished.connect(self._rested)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.sync)

    def _place(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        self.area = area = screen.availableGeometry()
        wide = min(540, area.width() // 3)
        self.tape.setGeometry(area.left() + (area.width() - wide) // 2, area.top() + 6, wide, 48)
        self.ladder.setGeometry(area.right() - 246, area.top() + 14 + 125 + 24, 176, 24 + 30 * Ladder.ROOM + 6)     # the left edge is where the desktop has its icons
        self.block.setGeometry(area.right() - 244, area.top() + 14, 230, 18 + 15 * 7 + 2)
        self.dials.setGeometry(area.left() + 14, area.bottom() - 74, 64 * len(Dials.NAMES), 62)
        self.globe.setGeometry(area.right() - 172, area.bottom() - 176, 160, 166)
        top = self.block.geometry().bottom() + 24
        self.day.setGeometry(area.right() - 58, top, 48, max(160, self.globe.geometry().top() - 24 - top))

    def hold(self, rect: Optional[QRectF], point: Optional[QPointF] = None, anew: bool = False, over: Optional[QRectF] = None, others: tuple = (),
             reading: Optional[QRectF] = None, aside: bool = False) -> None:
        """What is locked on to, or nothing. Shown at once. ``anew``: it is another thing than before."""
        if rect is None and self.ring.rect_of is None and self.card.rect_of is None:
            return
        if anew:
            for piece in (self.ring, self.card):
                piece.hide()
                piece._shown = None
        self.ring.around(rect)
        self.card.over, self.card.others = over, list(others)
        self.card.reading = reading.toAlignedRect() if reading is not None else None
        if self.card.aside != aside:
            self.card.aside, self.card._shown = aside, None
            self.card.hide()
            self.card.moved_aside()
        self.card.around(rect, self.area, point)
        self.sync()

    def set_motion(self, on: bool) -> None:
        self.ring.motion = self.card.motion = on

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
        taken = self.taken()
        under = {piece for piece in self.pieces if piece.stays and any(piece.geometry().intersects(box) for box in taken)}
        gone = [piece for piece in under if piece.isVisible()]
        for piece in gone:
            piece.hide()
        for piece in under:
            piece._shown = None
        if any([piece.sync(readings) for number, piece in enumerate(self.pieces) if piece not in under and (number < self.lit or not piece.stays)]) or gone:
            self._changed()

    def rest(self, resting: bool) -> None:
        """Nobody is at the pointer while she follows a video by herself: the box about what the pointer was left on says nothing
        anybody reads, and lies in the picture. It fades away, and is back the moment the pointer moves. Not the box of what the
        person pinned: that was put there on purpose, and a mouse held still beside a video may be somebody reading it."""
        if resting == self.resting:
            return
        self.resting = resting
        self._fade.stop()
        pinned = bool(self.card._shown and self.card._shown[2])
        if resting and self.card.motion and self.card.isVisible() and not pinned:
            self._fade.start()                  # put away at its end
        else:
            self._rested()

    def _rested(self) -> None:
        self.card.resting = self.resting
        self.sync()                             # gone, or there again
        self.card.setWindowOpacity(1.0)         # once it is hidden, or when it is wanted again in the middle of going: it comes as it always does

    def pointer(self, x: float, y: float) -> None:
        if self.resting:
            self.rest(False)
        for piece in self.pieces:
            if piece.stays and piece.isVisible():
                piece.near(x, y)

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        for piece in self.pieces:
            piece.tokens = tokens
            piece.update()

    def visible(self) -> list[Piece]:
        return [piece for piece in self.pieces if piece.isVisible()]
