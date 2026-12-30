"""The reticle itself.

It is a handful of small windows, not one large one. A dot rides exactly on the pointer, since that
is where a click lands; a ring chases it and leaves ghosts behind; four brackets close in on whatever
the pointer means and snap onto it; a scanline crosses it once, and a tether runs out to a tag that
names it. Moving a small window costs next to nothing, while repainting a clear sheet over the whole
desktop sixty times a second is what makes an overlay heavy on a gaming laptop. Each is painted again
only when it looks different. All of them let clicks and keys through to the app below and never take
the focus.

The timing is in ``motion.Timing``. Two other ways of showing the same things need no loop at all:

- **less motion**, when the system asks for it: a still ring round the target and its name, nothing else;
- **touch**: brackets on what was tapped, and nothing that follows.
"""

from __future__ import annotations

import sys
import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..sense.snap import overlap
from ..sense.watch import Focus
from ..spatial.widgets import paint
from . import space
from .cursor import NoCursor, open_cursor
from .motion import Follower, Phase, Sequence, Timing, along, calmed, decipher, trace

DOT, RING, ARM = 26, 64, 34
ELBOW = 7.0                     # a bracket's corner inside its window, with room for the glitch around it
RED, CYAN = "#ff2a55", "#00f0ff"
#: What the reticle can be doing, and the theme colour each is shown in.
STATES = {"seek": "accent", "listen": "info", "think": "accent", "act": "warning", "stopped": "critical"}


def glass(widget: QWidget) -> None:
    """A window that is only ever looked through: no clicks, no focus, no place in a screenshot
    where the desktop can keep it out of one."""
    widget.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                          | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
                          | Qt.WindowType.BypassWindowManagerHint | Qt.WindowType.NoDropShadowWindowHint)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def keep_out_of_captures(widget: QWidget) -> bool:
    """Whether the desktop leaves it out of every picture of the screen. Older ones cannot."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    keep = ctypes.WinDLL("user32").SetWindowDisplayAffinity
    keep.argtypes, keep.restype = (wintypes.HWND, wintypes.DWORD), wintypes.BOOL
    widget.kept_out = bool(keep(int(widget.winId()), 0x11))  # WDA_EXCLUDEFROMCAPTURE
    return widget.kept_out


def _parted(painter: QPainter, tone: QColor, offset: tuple[int, int], draw: Callable[[QColor], None]) -> None:
    """Draws something with its red and its blue pulled apart, as on a badly tuned screen."""
    if offset != (0, 0):
        for colour, way in ((RED, -1), (CYAN, 1)):
            painter.save()
            painter.translate(offset[0] * way, offset[1] * way)
            draw(paint.color(colour, tone.alphaF() * 0.75))
            painter.restore()
    draw(tone)


class _Piece(QWidget):
    """One small window. ``lit`` says whether anything of it can be seen just now."""

    def __init__(self, owner: "Reticle", width: int = 8, height: int = 8) -> None:
        super().__init__()
        glass(self)
        self.owner = owner
        self.resize(width, height)
        self.lit = True
        self._looks: tuple = ()

    def looks(self, *key) -> None:
        """Paints again only when it would look different."""
        if key != self._looks:
            self._looks = key
            self.update()

    def appear(self, on: bool = True) -> None:
        if on != self.isVisible():
            self.setVisible(on)
            if on:
                keep_out_of_captures(self)

    def centre_on(self, x: float, y: float) -> None:
        self.move(round(x - self.width() / 2), round(y - self.height() / 2))

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(painter)
        painter.end()

    def draw(self, painter: QPainter) -> None:
        raise NotImplementedError


class _Dot(_Piece):
    """Its centre is exactly where a click lands. It never lags."""

    def __init__(self, owner: "Reticle") -> None:
        super().__init__(owner, DOT, DOT)

    def draw(self, painter: QPainter) -> None:
        own, middle = self.owner, QPointF(DOT / 2, DOT / 2)
        tone = own.tone()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint.color(own.tokens["backing"], 0.9))
        painter.drawEllipse(middle, 3.6, 3.6)
        painter.setBrush(tone)
        painter.drawEllipse(middle, 2.1, 2.1)
        if own.pressed:
            painter.setPen(QPen(tone, 2.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(middle, 7, 7)


class _Ring(_Piece):
    """The ring that follows, with its ticks. Closed round a target it is small and tight."""

    def __init__(self, owner: "Reticle") -> None:
        super().__init__(owner, RING, RING)

    def draw(self, painter: QPainter) -> None:
        own, middle = self.owner, QPointF(RING / 2, RING / 2)
        radius = 9.0 + 11.0 * (1.0 - own.grip)
        box = QRectF(middle.x() - radius, middle.y() - radius, radius * 2, radius * 2)
        busy = own.state in ("think", "listen", "act")
        parts, span = (3, 78) if busy else (4, 58)

        def shape(pen: QPen) -> None:
            painter.setPen(pen)
            for part in range(parts):
                painter.drawArc(box, int((own.turn + part * 360 / parts + 16) * 16), span * 16)
            for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                way = QPointF(dx, dy)
                painter.drawLine(middle + way * (radius + 2), middle + way * (radius + 6))

        painter.setOpacity(own.calm)
        shape(QPen(paint.color(own.tokens["backing"], 0.92 if own.locked else 0.75), 4.6 if own.locked else 3.6))
        _parted(painter, paint.color(own.tone().name(), 0.95), own.parting(), lambda colour: shape(QPen(colour, 1.5)))
        if own.level > 0.02:  # how loudly the person is speaking
            painter.setPen(QPen(paint.color(own.tone().name(), 0.5), 2))
            painter.drawEllipse(middle, radius + 6 * own.level, radius + 6 * own.level)


class _Ghost(_Piece):
    def __init__(self, owner: "Reticle", index: int) -> None:
        super().__init__(owner, RING - 10, RING - 10)
        self.index, self.lit = index, False

    def draw(self, painter: QPainter) -> None:
        if not self.lit:
            return
        own, middle = self.owner, QPointF(self.width() / 2, self.height() / 2)
        left = 1 - self.index / max(1, own.timing.ghosts)
        radius = 20.0 - 6.0 * (1 - left)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def ring(colour: QColor) -> None:
            painter.setPen(QPen(colour, 1.4))
            painter.drawEllipse(middle, radius, radius)

        _parted(painter, paint.color(own.tone().name(), own.timing.ghost_alpha * left ** 1.3), own.follower.fringe(), ring)


class _Corner(_Piece):
    def __init__(self, owner: "Reticle", right: bool, bottom: bool) -> None:
        super().__init__(owner, ARM, ARM)
        self.right, self.bottom = right, bottom

    def draw(self, painter: QPainter) -> None:
        own = self.owner
        x, dx = (ARM - ELBOW, -1) if self.right else (ELBOW, 1)
        y, dy = (ARM - ELBOW, -1) if self.bottom else (ELBOW, 1)
        elbow = QPolygonF([QPointF(x + dx * own.arm, y), QPointF(x, y), QPointF(x, y + dy * own.arm)])

        def shape(colour: QColor, width: float) -> None:
            painter.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin))
            painter.drawPolyline(elbow)

        hard = own.sequence.phase in (Phase.LOCK, Phase.LOCKED)
        # Locked, light on a heavy dark edge: it has to stand out on white paper as much as on black.
        shape(paint.color(own.tokens["backing"], 0.96 if hard else 0.7), 8.0 if hard else 4.4)
        _parted(painter, own.tone(), own.flash(), lambda colour: shape(colour, 3.0 if hard else 1.8))


TICK = 16                       # a corner mark of the box of text a word is in


class _Tick(_Piece):
    """One quiet corner of the box that is read as a whole, while the brackets are on a word of it."""

    def __init__(self, owner: "Reticle", right: bool, bottom: bool) -> None:
        super().__init__(owner, TICK, TICK)
        self.right, self.bottom = right, bottom

    def draw(self, painter: QPainter) -> None:
        x, dx = (TICK - 3, -1) if self.right else (3, 1)
        y, dy = (TICK - 3, -1) if self.bottom else (3, 1)
        elbow = QPolygonF([QPointF(x + dx * (TICK - 6), y), QPointF(x, y), QPointF(x, y + dy * (TICK - 6))])
        for colour, width in ((paint.color(self.owner.tokens["backing"], 0.7), 3.6), (paint.color(self.owner.tokens["accent"], 0.9), 1.4)):
            painter.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin))
            painter.drawPolyline(elbow)


class _Edge(_Piece):
    """One side of the still ring that takes the brackets' place when less motion is wanted."""

    def draw(self, painter: QPainter) -> None:
        tone = self.owner.tone()
        painter.fillRect(self.rect(), paint.color(self.owner.tokens["backing"], 0.85))
        painter.fillRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), tone)


class _Scan(_Piece):
    """One bright line that crosses the target once, with a short glow behind it."""

    def draw(self, painter: QPainter) -> None:
        tone, box = paint.color(self.owner.tokens["accent"]), QRectF(self.rect())
        down = self.owner.timing.sweep == "down"
        glow = QLinearGradient(box.topLeft(), box.bottomLeft() if down else box.topRight())
        glow.setColorAt(0, paint.color(tone.name(), 0.0))
        glow.setColorAt(1, paint.color(tone.name(), 0.38))
        painter.fillRect(box, glow)
        painter.fillRect(QRectF(box.left(), box.bottom() - 2, box.width(), 2) if down else QRectF(box.right() - 2, box.top(), 2, box.height()), tone)


class _Tether(_Piece):
    """The line from the reticle to the tag, laid like a track on a circuit board."""

    MARGIN = 6

    def __init__(self, owner: "Reticle") -> None:
        super().__init__(owner)
        self.points: list[tuple[float, float]] = []
        self.whole = False

    def lay(self, points: list[tuple[float, float]], part: float) -> None:
        """``points`` are on the desktop. The window is a little larger than the line and only grows
        in steps, so that following the pointer rarely changes its size."""
        left, top = min(x for x, _ in points) - self.MARGIN, min(y for _, y in points) - self.MARGIN
        right, bottom = max(x for x, _ in points) + self.MARGIN, max(y for _, y in points) + self.MARGIN
        size = (int(-(-(right - left) // 32) * 32), int(-(-(bottom - top) // 32) * 32))
        if size != (self.width(), self.height()):
            self.resize(*size)
        self.move(round(left), round(top))
        self.whole = part >= 1
        self.points = [(x - round(left), y - round(top)) for x, y in along(points, part)]
        self.looks(tuple((round(x), round(y)) for x, y in self.points), size, self.owner.calm)

    def draw(self, painter: QPainter) -> None:
        line = QPolygonF([QPointF(*point) for point in self.points])
        tone = paint.color(self.owner.tokens["accent"])
        painter.setOpacity(self.owner.calm)
        for pen in (QPen(paint.color(self.owner.tokens["backing"], 0.8), 3.4), QPen(tone, 1.3)):
            painter.setPen(pen)
            painter.drawPolyline(line)
        painter.setPen(QPen(paint.color(self.owner.tokens["backing"], 0.8), 1))
        painter.setBrush(tone)
        for bend in list(line)[1:-1]:  # the joints of the track
            painter.drawEllipse(bend, 2.4, 2.4)
        if self.whole:
            painter.drawRect(QRectF(line.last().x() - 3, line.last().y() - 3, 6, 6))

    def strips(self) -> list[QRectF]:
        """Tight boxes along the line. The window's own box would cover what is being read."""
        out = []
        for (ax, ay), (bx, by) in zip(self.points, self.points[1:]):
            out.append(QRectF(min(ax, bx) - 4, min(ay, by) - 4, abs(bx - ax) + 8, abs(by - ay) + 8).translated(self.x(), self.y()))
        return out


class _Tag(_Piece):
    def __init__(self, owner: "Reticle") -> None:
        super().__init__(owner)
        self.code = self.words = self.shown = ""

    def name(self, code: str, words: str) -> None:
        """What it will say. It has its full size from the start, so nothing jumps while it is deciphered."""
        if (code, words) == (self.code, self.words):
            return
        measure = paint.metrics(self.owner.tokens, -2, bold=True)
        self.code, self.words = code, paint.wrap(measure, words, 230.0, 1)[0] if words else ""
        wide = measure.horizontalAdvance(f"[{self.code}] {self.words}")
        # A scrambled glyph can be wider than the letter it stands for where the font is not monospaced.
        self.resize(int(wide) + 20 + int(measure.averageCharWidth()) * self.owner.timing.veil, int(measure.height()) + 8)

    def tell(self, told_ms: float) -> None:
        self.shown = decipher(f"[{self.code}] {self.words}", told_ms, self.owner.timing)
        self.looks(self.shown, self.owner.tone().name())

    def draw(self, painter: QPainter) -> None:
        tokens, tone = self.owner.tokens, self.owner.tone()
        painter.fillRect(self.rect(), paint.color(tokens["backing"], 0.92))
        painter.fillRect(QRectF(0, 0, 2.5, self.height()), tone)
        painter.setFont(paint.font(tokens, -2, bold=True))
        lead = len(self.code) + 3
        code, words = self.shown[:lead], self.shown[lead:]
        wide = painter.fontMetrics().horizontalAdvance(f"[{self.code}] ")
        painter.setPen(paint.color(tokens["accent"]) if not self.owner.private else tone)
        painter.drawText(QRectF(9, 0, wide + 20, self.height()), int(Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine), code)
        painter.setPen(paint.color(tokens["text"]))
        painter.drawText(QRectF(9 + wide, 0, self.width(), self.height()), int(Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine), words)


class Reticle(QObject):
    """``moved`` tells where the pointer is, in screen pixels, each time it moves, once everything
    is drawn in its new place. ``placed`` tells of a frame in which only the drawing changed.

    ``touch`` is ``auto``, ``on`` or ``off``. ``clock`` gives milliseconds and is there for tests and
    for watching the design in slow motion."""

    moved = Signal(int, int)
    placed = Signal()
    #: A mouse button went down or up.
    clicked = Signal()
    elsewhere = Signal(bool)     # an admin prompt or the lock screen came up (True), or went

    def __init__(self, tokens: dict[str, Any], *, hz: int = 60, motion: bool = True, replace_cursor: bool = True, touch: str = "auto",
                 timing: Timing = Timing(), cursor=None, pointer=None, clock: Optional[Callable[[], float]] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.tokens, self.motion, self.replace_cursor, self.timing = tokens, motion, replace_cursor, timing
        self._under = False
        self.cursor = cursor if cursor is not None else (open_cursor() if replace_cursor else NoCursor())
        self._pointer = pointer or QCursor.pos
        self._clock = clock or (lambda: time.perf_counter() * 1000)
        self._touch_wanted = touch
        self.touch = touch == "on"
        self.state = "seek"
        self.focus: Optional[Focus] = None
        self.private = False
        self.pressed = False
        self.level = 0.0
        self.grip = 0.0        # 0 free, 1 closed round a target
        self.turn = 0.0
        self.arm = 12.0
        self.follower = Follower(timing)
        self.sequence = Sequence(timing, still=not motion)
        self._goal: Optional[QRectF] = None
        self._box: Optional[QRectF] = None
        self._speed = [0.0] * 4
        self._at = QPointF(-1, -1)
        self._where: tuple = ()
        self.calm = 1.0        # how much of the ring and the tether shows
        self._calm_from = 0.0  # when the pointer came to rest, or the target was locked
        self._rides: Any = None  # what moves in a video and has the reticle on it, by its number
        self._led: Optional[tuple[float, float]] = None  # where the keyboard took the reticle
        self._scans: Optional[float] = None     # since when what it is on is being analysed
        self._stirred = True   # something was changed from outside since the last frame
        self.ghosts = [_Ghost(self, index) for index in range(timing.ghosts)]
        self.ring, self.dot = _Ring(self), _Dot(self)
        self.scan, self.tether = _Scan(self), _Tether(self)
        self.windows: list[QRectF] = []                 # her own windows, which the corners keep off
        self.corners = [_Corner(self, right, bottom) for bottom in (False, True) for right in (False, True)]
        self.edges = [_Edge(self) for _ in range(4)]
        self.ticks = [_Tick(self, right, bottom) for bottom in (False, True) for right in (False, True)]
        self._around: Optional[QRectF] = None       # the box of text that is read as a whole
        self.tag = _Tag(self)
        self.tag_box: Optional[tuple[int, int, int, int]] = None       # where its tag stood when the boxes were last asked for, in screen pixels: her own words, and no sign of the street
        self._last = self._clock()
        # Rounded down: 60 a second is the least it does, not the most.
        self._fast = max(4, int(1000 / hz))
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.away = False
        self._sentry = QTimer(self, interval=50)
        self._sentry.timeout.connect(self.look_out)
        self.on = False

    # -- what it shows ----------------------------------------------------------------------------
    @property
    def locked(self) -> bool:
        return self.sequence.phase in (Phase.LOCK, Phase.LOCKED)

    def tone(self) -> QColor:
        """Cyan when free, amber while it closes in, and the text colour, the strongest there is, once
        locked. What Aurelia is doing, and anything private, comes before that."""
        if self.private:
            return paint.color(self.tokens["severity"]["critical"])
        if self.state != "seek":
            name = STATES.get(self.state, "accent")
            return paint.color(self.tokens["accent"] if name == "accent" else self.tokens["severity"][name])
        if self.motion and self.sequence.phase in (Phase.FLASH, Phase.ACQUIRE):
            return paint.color(self.tokens["severity"]["warning"])
        return paint.color(self.tokens["text"] if self.motion and self.locked else self.tokens["accent"])

    def flash(self) -> tuple[int, int]:
        """The glitch: one way in its first frame, the other way in its second."""
        if self.sequence.phase is not Phase.FLASH:
            return 0, 0
        return (self.timing.flash_px, 0) if self.sequence.frames % 2 else (-self.timing.flash_px, 1)

    def parting(self) -> tuple[int, int]:
        return self.flash() if self.sequence.phase is Phase.FLASH else self.follower.fringe()

    def start(self) -> None:
        if self.on:
            return
        self.on = True
        self._sentry.start()
        if not self.away:
            self._come_up()

    def look_out(self) -> None:
        """An admin prompt may come up at any moment. The computer's own pointer is back at once, and she is out of the way."""
        self.cursor.beat()
        away = self.cursor.away()
        if away == self.away:
            return
        self.away = away
        if away:
            self._go_away()
        elif self.on:
            self._come_up()
        self.elsewhere.emit(away)

    def _come_up(self) -> None:
        self._at = QPointF(-1, -1)
        self._last = self._calm_from = self._clock()
        self.follower.jump((float(self._pointer().x()), float(self._pointer().y())), self._last)
        if self.replace_cursor and self._touch_wanted != "on":  # with touch there is no dot to stand in for it
            self.cursor.hide()
        self._dress()
        self._timer.start(self._fast)
        self._tick()

    def stop(self) -> None:
        """No timer, no window and no hidden pointer is left behind."""
        self.on = self.away = False
        self._sentry.stop()
        self._go_away()

    def _go_away(self) -> None:
        self.cursor.show()                      # first of all
        self._timer.stop()
        self._let_go()
        for piece in self.pieces():
            piece.hide()

    def close(self) -> None:
        """For good: the windows themselves go too."""
        self.stop()
        for piece in self.pieces():
            piece.deleteLater()

    def pieces(self) -> list[_Piece]:
        return [*self.ghosts, *self.edges, *self.ticks, self.scan, *self.corners, self.tether, self.ring, self.tag, self.dot]

    def keep_off(self, windows: list[QRectF]) -> None:
        self.windows, self._stirred = windows, True

    def boxes(self) -> list[tuple[int, int, int, int]]:
        """Where the reticle is drawn now, in screen pixels, so a capture can leave it out."""
        out = []
        for piece in self.pieces():
            if piece.isVisible() and piece.lit and not getattr(piece, "kept_out", False):
                out += piece.strips() if piece is self.tether else [QRectF(piece.geometry())]
        # Its tag is told apart, and also where a capture is said to leave it out: read as a sign it would be one that follows the hand.
        words = [QRectF(self.tag.geometry())] if self.tag.isVisible() and self.tag.lit else []
        boxes = space.rects_to_pixels(out + words)
        self.tag_box = boxes[-1] if words else None
        return boxes[:len(out)]

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self._repaint()

    def set_motion(self, on: bool) -> None:
        """Follows the system when the person changes their mind while Aurelia runs."""
        if on != self.motion:
            self.motion = on
            self.sequence = Sequence(self.timing, still=not on)
            focus, self.focus = self.focus, None
            self._let_go()
            if self.on and not self.away:
                self._dress()
                if focus is not None:
                    self.show_focus(focus)

    def set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self._repaint()

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, level))
        self.ring.update()

    def set_scanning(self, on: bool) -> None:
        """Whether what it is on is being analysed just now: the scanline goes over it for as long as that is so."""
        if on != (self._scans is not None):
            self._scans, self._stirred = self._clock() if on else None, True

    def _scanning(self) -> bool:
        return self._scans is not None and self.motion and not self.touch and not self.private and self.sequence.phase is Phase.LOCKED

    def _scanned(self, now: float) -> float:
        """How far down the scanline is on this pass. 1 between two passes, when there is none."""
        if not self._scanning():
            return 1.0
        part = min(1.0, min(now - self._scans, self.sequence.told(now)) % (self.timing.scan_ms + self.timing.scan_rest_ms) / self.timing.scan_ms)
        return part * part * (3 - 2 * part)

    def set_pressed(self, down: bool) -> None:
        self.pressed = down
        self.dot.update()

    def _repaint(self) -> None:
        self._stirred = True
        for piece in self.pieces():
            piece.update()

    def _dress(self) -> None:
        """Which windows this way of showing needs all the time."""
        self._stirred = True
        for piece in (self.ring, self.dot):
            piece.appear(not self.touch)
        for ghost in self.ghosts:
            ghost.appear(self.motion and not self.touch)

    def _let_go(self) -> None:
        self._rides = None
        self.sequence.leave()
        self._goal = self._box = None
        for piece in (*self.corners, *self.edges, self.scan, self.tether, self.tag):
            piece.hide()
        self.around(None)

    def around(self, box: Optional[QRectF]) -> None:
        """Marks the corners of the box of text the word under the brackets is in, or takes the marks away."""
        box = QRectF(box) if box is not None and self.on and not self.away and not self.touch else None
        if box == self._around:
            return
        self._around = box
        for tick in self.ticks:
            if box is None:
                tick.appear(False)
                continue
            tick.move(round(box.right() + 5 - TICK + 3 if tick.right else box.left() - 5 - 3), round(box.bottom() + 4 - TICK + 3 if tick.bottom else box.top() - 4 - 3))
            tick.appear()

    def under(self, on: bool) -> None:
        """The pointer is over a window that Windows keeps above every program, such as the Start menu. No
        drawing can be there; only the pointer can, and so the pointer looks like the reticle."""
        if on != self._under:
            self._under = on
            if self.replace_cursor and self.on and not self.touch:
                self.cursor.stand_in(on)

    def show_focus(self, focus: Focus) -> None:
        now = self._clock()
        before, self.focus = self.focus.target if self.focus else None, focus
        target = focus.target
        if self._rides is not None:
            if target is not None and not target.private and not focus.pinned:
                return                          # it is on something that moves there, and stays on it
            self._rides, before = None, None
        self._led = None
        if target is None:
            self.private = False
            self._let_go()
        else:
            same = self._goal is not None and before is not None and (
                before.key() == target.key() or before.kind == target.kind and overlap(before.rect, target.rect) > (0.1 if before.label == target.label != "" else 0.5))
            self.private = target.private
            self._goal = space.from_pixels(target.rect)
            if focus.keyboard:
                self._led = (self._goal.center().x(), self._goal.center().y())
            if not same:
                self.scan.hide(), self.tether.hide(), self.tag.hide()
                self.sequence.enter(focus.locked, now)
                self._calm_from = now
                self._box, self._speed = QRectF(self._goal), [0.0] * 4
            elif focus.locked:
                self.sequence.confirm(True)
            if not self.motion:
                self._box = QRectF(self._goal)
            words = "" if self.private else (target.label or target.text or target.role or target.kind)
            self.tag.name(target.tag, ("PINNED · " if focus.pinned else "") + " ".join(words.split())[:80])
            self.arm = max(4.0, min(ARM - ELBOW - 6.0, min(self._goal.width(), self._goal.height()) * 0.42 + 2))
        self._stirred = True
        if self.on and not self.away:
            self._place(now)
            self._look()

    def ride(self, number: Any, rect: Optional[QRectF] = None, words: str = "") -> None:
        """Snaps on to something that moves in a video and goes with it. ``None`` lets go: back to what lies there."""
        if number is None:
            if self._rides is not None:
                self._rides, focus, self.focus = None, self.focus, None
                self._let_go()
                if focus is not None and self.on:
                    self.show_focus(focus)
            return
        now = self._clock()
        assert rect is not None
        self._goal = QRectF(rect)
        if number != self._rides:
            self._rides, self.private, self._led = number, False, None
            self.scan.hide(), self.tether.hide(), self.tag.hide()
            self.sequence.enter(True, now)
            self._box, self._speed = QRectF(rect), [0.0] * 4
        if not self.motion:
            self._box = QRectF(rect)
        self._calm_from = now                   # what moves is looked at, not read: the ring stays as it is
        self.tag.name("VID", words)
        self.arm = max(4.0, min(ARM - ELBOW - 6.0, min(rect.width(), rect.height()) * 0.42 + 2))
        self._stirred = True

    def _wide(self) -> bool:
        """The target is most of the screen, a video or a page. Its corners are far away, and only the ring shows where the pointer is."""
        screen = QGuiApplication.primaryScreen().geometry() if self._goal is not None else None
        return screen is not None and self._goal.width() * self._goal.height() > 0.4 * screen.width() * screen.height()

    # -- motion --------------------------------------------------------------------------------------
    def _tick(self) -> None:
        now = self._clock()
        step = max(0.0, min(0.05, (now - self._last) / 1000))
        self._last = now
        if self._touch_wanted == "auto" and self.cursor.touch() != self.touch:
            self.touch = not self.touch
            self._dress()
        here = QPointF(self._pointer())
        down = self.cursor.pressed()
        if down != self.pressed:
            self.set_pressed(down)
            self.clicked.emit()
        went = here != self._at
        if went:
            self._at, self._led, self._calm_from = here, None, now
            self.dot.centre_on(here.x(), here.y())
            self._stirred = True
        aim = self._led or (here.x(), here.y())
        grip = 1.0 if self._goal is not None else 0.0
        busy = self.sequence.busy(now) or self._box != self._goal
        turning = self.motion and self.state in ("think", "listen", "act")
        scanning = self._scanning()
        calm = calmed(now - self._calm_from, self.timing) if self.sequence.phase is Phase.LOCKED and self.state == "seek" else 1.0
        if not self.motion:
            calm = self.timing.calm if calm < 1 else 1.0
        if calm < 0.75 and self._wide():
            calm = 0.75
        if not (self._stirred or busy or turning or scanning or self.grip != grip or calm != self.calm or not self.follower.still):
            self._pace(busy, now)
            return  # nothing moves: a frame at rest costs a look at the pointer and no more
        self.calm = calm
        self._stirred = busy or scanning  # so the frame after the last of a movement is drawn too, settled
        if self.motion and not self.touch:
            self.follower.step(aim, now)
        elif self.follower.at != aim:
            self.follower.jump(aim, now)
        self.sequence.step(now)
        if self._goal is not None and self._box != self._goal:
            self._spring(step)
        if self.grip != grip:
            near = not self.motion or abs(grip - self.grip) < 0.02
            self.grip = grip if near else self.grip + (grip - self.grip) * min(1.0, step * 16)
        if turning:
            self.turn = (self.turn + step * 200) % 360
        self._place(now)
        self._look()
        where = tuple((piece.isVisible() and piece.lit, piece.x(), piece.y(), piece.width()) for piece in self.pieces()
                      if not (scanning and piece is self.scan and getattr(piece, "kept_out", False)))     # no picture has it: nobody need be told where it is
        changed, self._where = where != self._where, where
        if went:
            self.moved.emit(*space.to_pixels(here))
        elif changed:
            self.placed.emit()
        self._pace(busy, now)

    def _pace(self, busy: bool, now: float) -> None:
        away = now - self._calm_from > self.timing.away_ms
        pace = self.timing.touch_poll_ms if (self.touch or away) and not busy else self._fast
        if self._timer.interval() != pace:
            self._timer.setInterval(pace)

    def _look(self) -> None:
        """Has each window painted again if, and only if, it would look different."""
        tone, phase = self.tone().name(), self.sequence.phase
        self.dot.looks(tone, self.pressed)
        self.ring.looks(tone, round(self.grip, 2), round(self.turn), self.state, self.locked, self.parting(), self.calm)
        fringe = self.follower.fringe()
        for ghost in self.ghosts:
            ghost.looks(ghost.lit, tone, fringe) if ghost.lit else ghost.looks(False)
        for corner in self.corners:
            corner.looks(tone, phase, self.flash(), round(self.arm))
        for edge in self.edges:
            edge.looks(tone)

    def _spring(self, step: float) -> None:
        """A stiff, critically damped spring on each edge, for a target that moves or grows: quick,
        with no wobble."""
        goal, box = self._goal, self._box
        now, want = [box.left(), box.top(), box.right(), box.bottom()], [goal.left(), goal.top(), goal.right(), goal.bottom()]
        rate, left = 30.0, step
        while left > 0:
            dt = min(left, 0.008)
            left -= dt
            for index in range(4):
                pull = rate * rate * (want[index] - now[index]) - 2 * rate * self._speed[index]
                self._speed[index] += pull * dt
                now[index] += self._speed[index] * dt
        if all(abs(a - b) < 0.6 for a, b in zip(now, want)):
            self._box, self._speed = QRectF(goal), [0.0] * 4
        else:
            self._box = QRectF(QPointF(now[0], now[1]), QPointF(now[2], now[3]))

    def _place(self, now: float) -> None:
        x, y = self.follower.at
        if not self.touch:
            self.ring.centre_on(x, y)
            if self.motion:
                for ghost, spot in zip(self.ghosts, self.follower.ghosts()):
                    ghost.lit = spot is not None
                    if spot is not None:
                        ghost.centre_on(*spot)
        if self._goal is None:
            return
        box, phase = self._box, self.sequence.phase
        if not self.motion:
            self._still_ring(box)
        else:
            gap = self.sequence.gap(now, min(box.width(), box.height())) + 1.0  # flush: the line lies just outside
            for corner in self.corners:
                left = box.right() + gap - ARM + ELBOW if corner.right else box.left() - gap - ELBOW
                top = box.bottom() + gap - ARM + ELBOW if corner.bottom else box.top() - gap - ELBOW
                corner.move(round(self._beside(corner, left, top, box)), round(top))
                corner.appear()
            self._sweep(box, self.sequence.progress(now) if phase is Phase.LOCK else self._scanned(now))
        if self.locked:
            self._name(box, now)

    def _beside(self, corner: "_Corner", left: float, top: float, box: QRectF) -> float:
        """Where a corner would lie on one of her windows it goes to that window's edge: what is held is seen up to there."""
        spot, middle = QRectF(left, top, corner.width(), corner.height()), box.center()
        for window in self.windows:
            if not window.intersects(spot) or window.contains(middle):
                continue                                # it is the window itself that is held
            moved = window.left() - corner.width() if window.center().x() > middle.x() else window.right()
            if box.left() - ARM <= moved <= box.right() + ARM:
                return moved
        return left

    def _still_ring(self, box: QRectF) -> None:
        left, top, right, bottom, thick = round(box.left()) - 4, round(box.top()) - 4, round(box.right()) + 4, round(box.bottom()) + 4, 4
        for edge, place in zip(self.edges, ((left, top, right - left, thick), (left, bottom - thick, right - left, thick),
                                            (left, top + thick, thick, bottom - top - 2 * thick), (right - thick, top + thick, thick, bottom - top - 2 * thick))):
            if edge.geometry().getRect() != place:
                edge.setGeometry(*place[:2], max(1, place[2]), max(1, place[3]))
            edge.appear()

    def _sweep(self, box: QRectF, part: float) -> None:
        if part >= 1:
            self.scan.appear(False)
            return
        down = self.timing.sweep == "down"
        length, breadth = (box.height(), box.width()) if down else (box.width(), box.height())
        thick = max(3, round(min(26.0, length * 0.5)))
        size = (max(1, round(breadth)), thick) if down else (thick, max(1, round(breadth)))
        if (self.scan.width(), self.scan.height()) != size:
            self.scan.resize(*size)
        run = (length - thick) * part
        self.scan.move(round(box.left() + (0 if down else run)), round(box.top() + (run if down else 0)))
        self.scan.appear()

    def _name(self, box: QRectF, now: float) -> None:
        """The tag rides beside the ring, clear of the target, on the end of its tether."""
        x, y = self.follower.at if not self.touch else (box.center().x(), box.center().y())
        x, y = min(max(x, box.left()), box.right()), min(max(y, box.top()), box.bottom())
        screen = QRectF((QGuiApplication.screenAt(box.center().toPoint()) or QGuiApplication.primaryScreen()).geometry())
        wide, tall = self.tag.width(), self.tag.height()
        top = box.top() - tall - 20
        if y - top > 190:  # deep in something tall: near the reticle, not at the far end of a long line
            top = y - tall - 44
        if top < screen.top():
            top = min(box.bottom() + 20, screen.bottom() - tall)
        left = x + 26 if x + 26 + wide <= screen.right() else max(screen.left(), x - 26 - wide)
        self.tag.move(round(left), round(top))
        middle = top + tall / 2
        end = (left, middle) if left > x else (left + wide, middle) if left + wide < x else (x, top + tall if y > middle else top)
        if self.motion:
            start = x, y
            self.tether.lay(trace(start, end), self.sequence.progress(now) if self.sequence.phase is Phase.LOCK else 1.0)
            self.tether.appear()
        if self.sequence.phase is Phase.LOCKED:
            self.tag.tell(self.sequence.told(now))
            self.tag.appear()
