"""A window one can look into: a model made of light (``aurelia.mind.hologram``), or a net of glowing nodes for what runs on
the computer (``aurelia.sense.twin``). It turns under the hand, comes nearer with the wheel, and a click picks a part or a
node, whose facts then stand beside it.

It draws only while something moves. At rest there is no timer; turning by itself is held to a few pictures a second, and
stops while its window is folded away or covered by a full-screen program.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient

from ..spatial.widgets import paint
from ..spatial.widgets.base_frame import HEADER, SceneContent

FRAME_MS = 42                   # 24 pictures a second while it turns
PULSE_MS = 125                  # 8 while only a failing node pulses
SPEED = 0.42                    # radians a second: once round in 15 seconds
APART_S = 0.7
BUDGET_MS = 4.0                 # a picture that took longer is followed by a coarser one, for as long as it moves
FINEST = (520, 400)             # the largest picture that is worked out; a larger window shows it a little softer
TILT = 1.45
LONG_S = 600.0                  # told to turn, it stops by itself after so long
GLIDE = 0.18                    # how much of the way to where it should stand it goes with each picture
LABELS = 12
#: From cold to hot. No colour of a warning is among them, and each is lighter than the one before, so the order reads without the hues.
HEAT = ((0.0, (0.36, 0.30, 0.80)), (0.35, (0.70, 0.30, 0.68)), (0.7, (0.95, 0.52, 0.40)), (1.0, (1.0, 0.88, 0.55)))
SIDES = {"front": (0.0, 0.0), "back": (math.pi, 0.0), "left": (math.pi / 2, 0.0), "right": (-math.pi / 2, 0.0), "side": (-math.pi / 2, 0.0), "top": (0.0, TILT), "above": (0.0, TILT), "below": (0.0, -TILT), "bottom": (0.0, -TILT)}


@dataclass
class Pose:
    """How it stands, kept outside of its window so that one that was closed comes back as it was."""
    turn: float = -0.6
    tilt: float = 0.42
    zoom: float = 1.0
    apart: float = 0.0
    want_apart: float = 0.0
    want: Optional[tuple[float, float]] = None      # the side it is to be seen from
    turning: bool = False
    until: float = 0.0                              # when it comes to rest by itself; 0 for never
    picked: str = ""
    motion: bool = True


@dataclass
class ModelStands:
    mesh: Any
    shape: Any
    pose: Pose = field(default_factory=Pose)
    measure: str = ""                               # what the figures on its parts are, as "Temperature"
    unit: str = ""
    source: str = ""                                # where they are from

    def span(self) -> Optional[tuple[float, float]]:
        values = [part.value for part in self.mesh.parts if part.value is not None]
        return (min(values), max(values)) if values and self.measure else None


@dataclass
class NetStands:
    net: Any
    places: dict[str, tuple[float, float, float]]
    pose: Pose = field(default_factory=lambda: Pose(tilt=0.3))


def heat(value: float, low: float, high: float) -> tuple[float, float, float]:
    share = 0.5 if high <= low else min(1.0, max(0.0, (value - low) / (high - low)))
    for (at, one), (then, two) in zip(HEAT, HEAT[1:]):
        if share <= then:
            part = (share - at) / (then - at)
            return tuple(a + (b - a) * part for a, b in zip(one, two))
    return HEAT[-1][1]


def said(value: float, unit: str) -> str:
    return f"{value:,.4g}" + (f" {unit}" if unit else "")


class Turning(SceneContent):
    """What both have in common: the pose, the hand, the clock and the window's lower half."""

    in_place = True
    by_line = False
    buttons: tuple[str, ...] = ("turn",)

    def __init__(self, source: Callable[[], Any], tokens: dict[str, Any], touched: Callable[[], None] = lambda: None, quiet: Callable[[], bool] = lambda: False) -> None:
        super().__init__(None, tokens)
        self.source, self.touched, self.quiet = source, touched, quiet
        self.stands = source()
        self.room = QRectF()                        # where the thing itself is
        self.pressed: dict[str, QRectF] = {}
        self._at: Optional[QPointF] = None
        self._moved = False
        self._hot = ""
        self._last = 0.0
        self.detail = 1.0
        self.took_ms = 0.0                          # the last picture, for whoever measures
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._step)

    @property
    def pose(self) -> Pose:
        return self.stands.pose

    # -- its clock --------------------------------------------------------------------------------------------
    def _moving(self) -> bool:
        pose = self.pose
        return pose.turning or pose.want is not None or pose.apart != pose.want_apart

    def _pulsing(self) -> bool:
        return False

    def wake(self) -> None:
        """Starts the clock if something moves, and stops it if nothing does."""
        every = 0 if not self.isVisible() or self.quiet() else FRAME_MS if self._moving() else PULSE_MS if self._pulsing() else 0
        if not every:
            self.clock.stop()
        elif not self.clock.isActive() or self.clock.interval() != every:
            self._last = time.monotonic()
            self.clock.start(every)

    def _step(self) -> None:
        pose, now = self.pose, time.monotonic()
        gone, self._last = min(0.2, now - self._last), now
        if pose.turning and self._at is None:
            pose.turn = (pose.turn + SPEED * gone) % (2 * math.pi)
            if pose.until and now >= pose.until:
                pose.turning = False
        if pose.want is not None:
            turn, tilt = pose.want
            around = (turn - pose.turn + math.pi) % (2 * math.pi) - math.pi
            if not pose.motion or abs(around) + abs(tilt - pose.tilt) < 0.01:
                pose.turn, pose.tilt, pose.want = turn, tilt, None
            else:
                pose.turn, pose.tilt = pose.turn + around * GLIDE, pose.tilt + (tilt - pose.tilt) * GLIDE
        if pose.apart != pose.want_apart:
            step = gone / APART_S if pose.motion else 1.0
            pose.apart = min(pose.want_apart, pose.apart + step) if pose.want_apart > pose.apart else max(pose.want_apart, pose.apart - step)
        self._measured()
        self.update()
        self.wake()

    def _measured(self) -> None:
        """While it moves, as much is drawn as this computer draws in time."""
        if self.took_ms > BUDGET_MS:
            self.detail = max(0.3, self.detail * 0.85)
        elif self.took_ms < BUDGET_MS * 0.6:
            self.detail = min(1.0, self.detail * 1.06)

    def showEvent(self, event) -> None:
        self.wake()

    def hideEvent(self, event) -> None:
        self.clock.stop()

    def set_data(self, data: Any, severity: str) -> None:
        self.stands = self.source()
        self.layout(self._area())
        self.update()
        self.wake()

    # -- where things are ----------------------------------------------------------------------------------------
    def rows(self) -> list[tuple[str, str]]:
        return []

    def tone_of(self, row: str) -> Optional[QColor]:
        """The colour that stands for a row, where one does."""
        return None

    def lines(self) -> list[str]:
        return []

    def _lower(self, width: float) -> float:
        """How tall what stands under the picture is."""
        small = paint.metrics(self.tokens, -2)
        return 34 * -(-len(self.rows()) // 2) + sum(len(paint.wrap(small, line, width, 2)) for line in self.lines()) * (small.height() + 1) + 6 + 28

    def wanted_height(self, wide: int) -> int:
        width = wide - 22
        return round(HEADER + 17 + min(340.0, width * 0.8) + self._lower(width))

    def layout(self, area: QRectF) -> None:
        tall = max(60.0, area.height() - self._lower(area.width()))
        self.room = QRectF(round(area.left()), round(area.top()), int(area.width()), int(tall))       # on whole pixels, so that the picture is laid down and not stretched
        self.regions = {"hologram": self.room}
        each = min(110.0, (area.width() - 8 * (len(self.buttons) - 1)) / len(self.buttons))
        self.pressed = {name: QRectF(area.left() + n * (each + 8), area.bottom() - 22, each, 22) for n, name in enumerate(self.buttons)}

    # -- the hand --------------------------------------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        name = next((name for name, rect in self.pressed.items() if rect.contains(event.position())), None)
        if name is not None:
            self.press(name)
        elif self.room.contains(event.position()):
            self._at, self._moved, self._from = event.position(), False, event.position()
        self.touched()

    def mouseMoveEvent(self, event) -> None:
        if self._at is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if not self._moved and (event.position() - self._from).manhattanLength() < 5:
                return
            self._moved = True
            step, self._at = event.position() - self._at, event.position()
            pose = self.pose
            pose.want = None
            pose.turn = (pose.turn + step.x() * 0.0095) % (2 * math.pi)
            pose.tilt = max(-TILT, min(TILT, pose.tilt + step.y() * 0.0095))
            self._measured()
            self.update()
            return
        hot = next((name for name, rect in self.pressed.items() if rect.contains(event.position())), "") or self._under(event.position())
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._at is not None and not self._moved:
            under = self._under(event.position())
            self.pose.picked = "" if under == self.pose.picked else under
        elif self._moved:                               # it was put as they want to see it: it does not turn away again
            self.pose.turning = False
        self._at, self._moved = None, False
        self.update()
        self.wake()

    def mouseDoubleClickEvent(self, event) -> None:
        if not self.room.contains(event.position()):
            return self.mousePressEvent(event)
        fresh = Pose()
        self.pose.zoom, self.pose.want = 1.0, (fresh.turn, fresh.tilt)
        self.wake()

    def wheelEvent(self, event) -> None:
        self.pose.zoom = max(0.5, min(8.0, self.pose.zoom * 1.15 ** (event.angleDelta().y() / 120.0)))
        self.touched()
        self.update()
        event.accept()

    def leaveEvent(self, event) -> None:
        self._hot = ""
        self.update()

    def press(self, name: str) -> None:
        pose = self.pose
        if name == "turn":
            pose.turning, pose.until = not pose.turning, time.monotonic() + LONG_S
        elif name == "apart":
            pose.want_apart = 0.0 if pose.want_apart else 1.0
        self.update()
        self.wake()

    def _under(self, position: QPointF) -> str:
        return ""

    # -- drawing -----------------------------------------------------------------------------------------------------
    def draw(self, painter: QPainter, area: QRectF) -> None:
        begun = time.perf_counter()
        painter.save()
        painter.setClipRect(self.room)
        self._floor(painter)
        self.thing(painter)
        painter.restore()
        self.took_ms = (time.perf_counter() - begun) * 1000
        self._under_it(painter, area)
        words = {"turn": "Stop turning" if self.pose.turning else "Turn", "apart": "Together" if self.pose.want_apart else "Take apart"}
        for name, rect in self.pressed.items():
            paint.button(painter, rect, words[name], self.tokens, paint.color(self.tokens["accent"]), lit=name == self._hot)

    def thing(self, painter: QPainter) -> None:
        """What it is about."""

    def _floor(self, painter: QPainter) -> None:
        """A ring under it with a mark at every eighth, which tells which way it is turned when the thing itself does not."""
        pose, centre = self.pose, self.room.center()
        wide = min(self.room.width(), self.room.height()) * 0.45 * pose.zoom
        squash, down = math.sin(pose.tilt), math.cos(pose.tilt) * 0.92 * wide
        middle = QPointF(centre.x(), centre.y() + down)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(paint.color(self.tokens["accent"], 0.20), 1))
        painter.drawEllipse(middle, wide, abs(squash) * wide)
        painter.setPen(QPen(paint.color(self.tokens["accent"], 0.45), 1.2))
        for n in range(8):
            turn = pose.turn + n * math.pi / 4
            c, s = math.cos(turn), -math.sin(turn)
            long = 0.90 if n else 0.82
            painter.drawLine(QPointF(middle.x() + c * wide * long, middle.y() + s * squash * wide * long), QPointF(middle.x() + c * wide, middle.y() + s * squash * wide))

    def _under_it(self, painter: QPainter, area: QRectF) -> None:
        tokens = self.tokens
        top, half = self.room.bottom() + 4, area.width() / 2
        for n, (name, value) in enumerate(self.rows()):
            cell = QRectF(area.left() + (n % 2) * half, top + n // 2 * 34, half - 6, 32)
            painter.setFont(paint.font(tokens, -3))
            left = cell.left()
            if (tone := self.tone_of(name)) is not None:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tone)
                painter.drawEllipse(QPointF(left + 4, cell.top() + 7), 3, 3)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                left += 12
            painter.setPen(paint.color(tokens["text_dim"]))
            paint.text(painter, QRectF(left, cell.top(), cell.right() - left, 14), name)
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(paint.color(tokens["text"]))
            paint.text(painter, QRectF(cell.left(), cell.top() + 14, cell.width(), 17), value)
        y = top + 34 * -(-len(self.rows()) // 2)
        small = paint.metrics(tokens, -2)
        painter.setFont(paint.font(tokens, -2))
        painter.setPen(paint.color(tokens["text_dim"]))
        for line in self.lines():
            for piece in paint.wrap(small, line, area.width(), 2):
                paint.text(painter, QRectF(area.left(), y, area.width(), small.height()), piece)
                y += small.height() + 1

    def _beside(self, painter: QPainter, at: QPointF, title: str, rows: list[tuple[str, str]], tone: QColor) -> None:
        """The facts of what was picked: on the side of the picture where it is not, tied to it by a line."""
        tokens, room = self.tokens, self.room
        wide = min(200.0, room.width() * 0.44)
        small, plain = paint.metrics(tokens, -3), paint.metrics(tokens, -2)
        told = [(name, paint.wrap(plain, value, wide - 16, 2)) for name, value in rows[:7]]
        tall = min(room.height() - 8, 26 + sum(small.height() + len(value) * plain.height() + 3 for _, value in told))
        right = self._right(at)
        box = QRectF(room.right() - wide - 2 if right else room.left() + 2, max(room.top() + 4, min(at.y() - tall / 2, room.bottom() - tall - 4)), wide, tall)
        painter.fillRect(box, paint.color(tokens["backing"], 0.90))
        painter.setPen(QPen(tone, 1.2))
        edge = QPointF(box.left() if right else box.right(), max(box.top() + 8, min(at.y(), box.bottom() - 8)))
        painter.drawLine(at, edge)
        painter.drawLine(QPointF(edge.x(), box.top()), QPointF(edge.x(), box.bottom()))
        y = box.top() + 5
        painter.setFont(paint.font(tokens, -1, bold=True))
        painter.setPen(paint.color(tokens["text"]))
        paint.text(painter, QRectF(box.left() + 8, y, wide - 16, 17), title)
        y += 19
        for name, value in told:
            if y + small.height() + len(value) * plain.height() > box.bottom():
                break
            painter.setFont(paint.font(tokens, -3))
            painter.setPen(paint.color(tokens["text_dim"]))
            paint.text(painter, QRectF(box.left() + 8, y, wide - 16, small.height()), name)
            y += small.height()
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(paint.color(tokens["text"]))
            for piece in value:
                paint.text(painter, QRectF(box.left() + 8, y, wide - 16, plain.height()), piece)
                y += plain.height()
            y += 3

    def _right(self, at: QPointF) -> bool:
        return at.x() < self.room.left() + self.room.width() * 0.6

    def _names(self, painter: QPainter, wanted: list[tuple[float, float, str, QColor]]) -> None:
        """Names beside what they name, the most important first; one that would lie on another is left out."""
        painter.setFont(paint.font(self.tokens, -3))
        metrics, taken = painter.fontMetrics(), []
        for x, y, name, tone in wanted:
            if len(taken) >= LABELS:
                break
            name = metrics.elidedText(name, Qt.TextElideMode.ElideRight, 150)
            wide = metrics.horizontalAdvance(name)
            left = x + 9 if x + 9 + wide < self.room.right() else x - 9 - wide
            rect = QRectF(left, y - metrics.height() / 2, wide + 1, metrics.height())
            if not self.room.contains(rect) or any(rect.intersects(other) for other in taken):
                continue
            taken.append(rect.adjusted(-3, -1, 3, 1))
            painter.fillRect(rect.adjusted(-2, 0, 2, 0), paint.color(self.tokens["backing"], 0.55))
            painter.setPen(tone)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine), name)


class ModelView(Turning):
    stands: ModelStands

    def __init__(self, *given: Any, **more: Any) -> None:
        super().__init__(*given, **more)
        self._picture: Optional[tuple[tuple, Any, QImage]] = None
        self.buttons = ("turn", "apart") if len(self.stands.mesh.parts) > 1 else ("turn",)

    def set_data(self, data: Any, severity: str) -> None:
        self._picture = None
        super().set_data(data, severity)
        self.buttons = ("turn", "apart") if len(self.stands.mesh.parts) > 1 else ("turn",)
        self.layout(self._area())

    def rows(self) -> list[tuple[str, str]]:
        return self.stands.mesh.facts()

    def lines(self) -> list[str]:
        mesh, span = self.stands.mesh, self.stands.span()
        out = [line for line in (mesh.unit(), *mesh.notes[:2]) if line]
        if span:
            without = sum(part.value is None for part in mesh.parts)
            out.append(f"{self.stands.measure} {self.stands.source}." + (f" {without} part{'s have' if without > 1 else ' has'} none, and stay{'' if without > 1 else 's'} grey." if without else ""))
        return out

    def _index(self, name: str) -> int:
        return next((n for n, part in enumerate(self.stands.mesh.parts) if part.name == name), -1)

    def _colours(self) -> tuple[Any, Any]:
        """One colour for all of it, or one for each part; and how bright each is, once one of them was picked."""
        import numpy as np
        mesh, span, picked = self.stands.mesh, self.stands.span(), self._index(self.pose.picked)
        accent = QColor(paint.color(self.tokens["accent"])).getRgbF()[:3]
        if span:
            grey = QColor(paint.color(self.tokens["text_dim"])).getRgbF()[:3]
            colours = np.array([heat(part.value, *span) if part.value is not None else tuple(c * 0.55 for c in grey) for part in mesh.parts])
        else:
            colours = np.array(accent)
        if picked < 0:
            return colours, None
        strength = np.full(len(mesh.parts), 0.32)
        strength[picked] = 1.25
        return colours, strength

    def picture(self) -> tuple[Any, QImage]:
        """The model as it stands now, worked out once for each pose."""
        from ..mind import hologram
        pose, room = self.pose, self.room
        detail = self.detail if self._at is not None and self._moved or self._moving() else 1.0         # at rest it is drawn once, and in full
        less = (1.0 if detail > 0.8 else 0.78) * min(1.0, FINEST[0] / max(1.0, room.width()), FINEST[1] / max(1.0, room.height()))
        width, height = max(16, int(room.width() * less)), max(16, int(room.height() * less))
        key = (pose.turn, pose.tilt, pose.zoom, pose.apart, pose.picked, width, height, round(detail, 2), id(self.stands), self.stands.measure, self.tokens["accent"])
        if self._picture is None or self._picture[0] != key:
            eased = pose.apart * pose.apart * (3 - 2 * pose.apart)
            made = hologram.draw(self.stands.shape, hologram.View(pose.turn, pose.tilt, pose.zoom, eased), width, height, *self._colours(), detail=detail)
            image = QImage(made.pixels.data, width, height, width * 4, QImage.Format.Format_ARGB32_Premultiplied)       # it shares the memory: ``made`` is kept as long
            self._picture = (key, made, image)
        return self._picture[1], self._picture[2]

    def _to_room(self, spot: Any) -> QPointF:
        image = self._picture[2]
        return QPointF(self.room.left() + float(spot[0]) * self.room.width() / image.width(), self.room.top() + float(spot[1]) * self.room.height() / image.height())

    def _under(self, position: QPointF) -> str:
        """The part whose skin is nearest to the eye there."""
        if self._picture is None or not self.room.contains(position):
            return ""
        import numpy as np
        made, image, shape = self._picture[1], self._picture[2], self.stands.shape
        x, y = (position.x() - self.room.left()) * image.width() / self.room.width(), (position.y() - self.room.top()) * image.height() / self.room.height()
        near = np.flatnonzero((np.abs(made.dust[:, 0] - x) < 7) & (np.abs(made.dust[:, 1] - y) < 7))
        return self.stands.mesh.parts[int(shape.dusted[near[np.argmax(made.dust[near, 2])]])].name if len(near) else ""

    def thing(self, painter: QPainter) -> None:
        made, image = self.picture()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, image.width() != int(self.room.width()))
        painter.drawImage(self.room, image)
        tokens, mesh, span = self.tokens, self.stands.mesh, self.stands.span()
        named = []
        if len(mesh.parts) > 1 and (span or self.pose.apart > 0.6 or self._hot):
            order = sorted(range(len(mesh.parts)), key=lambda n: (mesh.parts[n].name != self._hot, -(mesh.parts[n].value if mesh.parts[n].value is not None else -1e30) if span else 0, -mesh.parts[n].triangles))
            for n in order[:LABELS * 2 if span or self.pose.apart > 0.6 else 1]:
                at, part = self._to_room(made.middles[n]), mesh.parts[n]
                named.append((at.x(), at.y(), part.name + (f"  {said(part.value, self.stands.unit)}" if span and part.value is not None else ""), paint.color(tokens["text"])))
        picked = self._index(self.pose.picked)
        self._names(painter, [] if picked >= 0 else named)
        if span and (picked < 0 or self._right(self._to_room(made.middles[picked]))):
            self._scale(painter, *span)
        if picked >= 0:
            part = mesh.parts[picked]
            rows = [("Size", mesh.across(part.size)), ("Triangles", f"{part.triangles:,}"), ("Closed", "yes" if part.closed else "no hole, but its faces disagree" if part.turned else "no, it has open edges")]
            if part.volume is not None:
                rows.append(("Volume", mesh.holds(abs(part.volume)) + (" of hollow" if part.volume < 0 else "")))
            if span and part.value is not None:
                rows.insert(0, (self.stands.measure, said(part.value, self.stands.unit)))
            self._beside(painter, self._to_room(made.middles[picked]), part.name, rows, paint.color(tokens["accent"]))

    def _scale(self, painter: QPainter, low: float, high: float) -> None:
        """What the colours mean: a bar at the edge with its lowest and highest figure."""
        room = self.room
        bar = QRectF(room.left() + 4, room.top() + 26, 7, max(40.0, min(110.0, room.height() - 60)))
        ramp = QLinearGradient(bar.bottomLeft(), bar.topLeft())
        for at, colour in HEAT:
            ramp.setColorAt(at, QColor.fromRgbF(*colour))
        painter.fillRect(bar, ramp)
        painter.setFont(paint.font(self.tokens, -3))
        painter.setPen(paint.color(self.tokens["text"]))
        paint.text(painter, QRectF(bar.left(), bar.top() - 17, 120, 14), said(high, self.stands.unit))
        if high > low:
            paint.text(painter, QRectF(bar.left(), bar.bottom() + 3, 120, 14), said(low, self.stands.unit))


class NetView(Turning):
    stands: NetStands

    def __init__(self, *given: Any, **more: Any) -> None:
        super().__init__(*given, **more)
        self.spots: dict[str, tuple[float, float, float, float]] = {}       # where each was drawn: across, down, how near, how large
        self._glows: dict[tuple[str, int], QPixmap] = {}

    def _pulsing(self) -> bool:
        return self.pose.motion and bool(self.stands.net.failing)

    def _tone(self, node: Any) -> QColor:
        tokens = self.tokens
        if node.state == "fail":
            return paint.color(tokens["severity"]["critical"])
        if node.state == "idle":
            return paint.color(tokens["text_dim"])
        return paint.color(tokens["series"][self.SERIES[node.kind]] if node.kind in self.SERIES else tokens["accent"])

    WORDS = {"service": "Services", "program": "Programs that listen", "container": "Containers", "branch": "Branches"}
    SERIES = {"service": 0, "program": 2, "container": 6, "branch": 2}

    def tone_of(self, row: str) -> Optional[QColor]:
        if row == "Failing":
            return paint.color(self.tokens["severity"]["critical"]) if self.stands.net.failing else None
        return next((paint.color(self.tokens["series"][self.SERIES[kind]]) for kind, name in self.WORDS.items() if name == row), None)

    def rows(self) -> list[tuple[str, str]]:
        nodes = self.stands.net.nodes
        rows = [(name, str(count)) for kind, name in self.WORDS.items() if (count := sum(node.kind == kind or kind == "branch" and node.kind == "main" for node in nodes))]
        return [*rows, ("Failing", str(len(self.stands.net.failing)) if self.stands.net.failing else "none")]

    def lines(self) -> list[str]:
        net = self.stands.net
        return [*([f"{node.name}: {node.why}." for node in net.failing[:3]]), *net.notes[:3]]

    def _under(self, position: QPointF) -> str:
        near = [(math.hypot(x - position.x(), y - position.y()) - big, id_) for id_, (x, y, _, big) in self.spots.items()]
        far, id_ = min(near, default=(99.0, ""))
        return id_ if far < 8 and self.room.contains(position) else ""

    def _glow(self, tone: QColor) -> QPixmap:
        """A soft spot of light in one colour, made once."""
        key = (tone.name(), 48)
        if key not in self._glows:
            if len(self._glows) > 12:
                self._glows.clear()
            spot = QPixmap(48, 48)
            spot.fill(Qt.GlobalColor.transparent)
            ramp = QRadialGradient(24, 24, 24)
            for at, alpha in ((0.0, 1.0), (0.22, 0.85), (0.34, 0.38), (1.0, 0.0)):
                ramp.setColorAt(at, paint.color(tone.name(), alpha))
            inner = QPainter(spot)
            inner.fillRect(0, 0, 48, 48, ramp)
            inner.end()
            self._glows[key] = spot
        return self._glows[key]

    def thing(self, painter: QPainter) -> None:
        net, pose, room, tokens = self.stands.net, self.pose, self.room, self.tokens
        c, s, u, v = math.cos(pose.turn), math.sin(pose.turn), math.cos(pose.tilt), math.sin(pose.tilt)
        size, middle = min(room.width() * 0.44, room.height() * 0.44) * pose.zoom, room.center()
        self.spots = {}
        for node in net.nodes:
            x, y, z = self.stands.places.get(node.id, (0.0, 0.0, 0.0))
            back = s * x + c * y
            near = v * z - u * back
            big = 3.4 / (3.4 - near)
            self.spots[node.id] = (middle.x() + (c * x - s * y) * size * big * min(1.35, room.width() / room.height()), middle.y() - (u * z + v * back) * size * big, near, (4.0 + 5.0 * node.weight) * big * min(1.6, max(0.8, pose.zoom)))
        lit = pose.picked or self._hot
        for one, other, words in net.lines:
            if one not in self.spots or other not in self.spots:
                continue
            a, b = self.spots[one], self.spots[other]
            alpha = 0.16 + 0.22 * max(0.0, min(1.0, ((a[2] + b[2]) / 2 + 1) / 2)) + (0.25 if words else 0.0)
            if lit:
                alpha = 0.9 if lit in (one, other) else alpha * 0.5
            painter.setPen(QPen(paint.color(tokens["accent"] if words or lit in (one, other) else tokens["text_dim"], alpha), 1.4 if words else 1.0, Qt.PenStyle.DashLine if words else Qt.PenStyle.SolidLine))
            painter.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        beat = 0.5 + 0.5 * math.sin(time.monotonic() * 2 * math.pi * 0.8) if self._pulsing() else 0.5
        for node in sorted(net.nodes, key=lambda node: self.spots[node.id][2]):
            x, y, near, big = self.spots[node.id]
            tone = self._tone(node)
            painter.setOpacity((0.55 + 0.45 * max(0.0, min(1.0, (near + 1) / 2))) * (0.6 if node.state == "idle" else 1.0))
            wide = big * (2.6 + (1.0 * beat if node.state == "fail" else 0.0))
            painter.drawPixmap(QRectF(x - wide, y - wide, 2 * wide, 2 * wide), self._glow(tone), QRectF(0, 0, 48, 48))
            if node.state == "fail" or node.id == lit:
                painter.setOpacity(1.0)
                painter.setPen(QPen(tone, 1.4))
                painter.drawEllipse(QPointF(x, y), big + 4 + 5 * beat, big + 4 + 5 * beat) if node.state == "fail" else painter.drawEllipse(QPointF(x, y), big + 4, big + 4)
        painter.setOpacity(1.0)
        order = sorted(net.nodes, key=lambda node: (node.id != lit, node.state != "fail", node.kind not in ("computer", "main", "group"), -self.spots[node.id][2]))
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        self._names(painter, [(self.spots[node.id][0] + self.spots[node.id][3] * 0.6, self.spots[node.id][1], node.name, self._tone(node) if node.state == "fail" else bright if node.state == "ok" else dim) for node in order if node.id != pose.picked])
        if (node := net.node(pose.picked)) is not None:
            x, y, *_ = self.spots[node.id]
            linked = [f"{words} {net.node(other).name}" for one, other, words in net.lines if one == node.id and words and net.node(other)] + [f"{net.node(one).name} {words} it" for one, other, words in net.lines if other == node.id and words and net.node(one)]
            self._beside(painter, QPointF(x, y), node.name, [*node.facts, *([("Connected", "; ".join(linked[:4]))] if linked else [])], self._tone(node))
