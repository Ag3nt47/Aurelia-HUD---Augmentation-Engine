"""The shell every scene window shares, and the base of what is drawn inside one.

``BaseFrame`` is a frameless, always-on-top window that never takes keyboard focus from the app
the person is working in. It is drawn entirely from a theme token dict. ``SceneContent`` is the
inside: it knows which of its elements can be named by a key, where each one is, and reports a
hover or a click on one.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget

from ..micro import small, unrolled
from ..schema import WHOLE_WINDOW, WindowSpec
from . import paint

HEADER = 28
PAD = 10
SEVERITY_TAG = {"neutral": "", "info": "INFO", "warning": "WARN", "critical": "CRIT"}


class SceneContent(QWidget):
    """What a component draws. Subclasses fill ``self.regions`` (key → rectangle) in ``layout``."""

    key_hovered = Signal(str, bool)
    key_clicked = Signal(str)
    action = Signal(str)
    #: An answer that carries something with it: the action's name and a small dict.
    answer = Signal(str, object)
    #: True for content that takes a newer payload where it stands (see ``card.CardContent``).
    in_place = False
    #: True for content the person types into. Its window may then take the keyboard, and only
    #: once they click in it; every other window never does.
    takes_keyboard = False
    #: It arrives line by line from the top. False for what arrives in a way of its own, as a chart draws its line.
    by_line = True

    def __init__(self, data: Any, tokens: dict[str, Any], severity: str = "info") -> None:
        super().__init__()
        self.data, self.tokens, self.severity = data, tokens, severity
        self.regions: dict[str, QRectF] = {}
        self.marks: dict[str, str] = {}
        self.populate = 1.0
        self._hover: Optional[str] = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    # -- what a subclass provides ------------------------------------------------------------
    def layout(self, area: QRectF) -> None:
        """Works out where everything goes and fills ``self.regions``."""

    def draw(self, painter: QPainter, area: QRectF) -> None:
        """Draws the content. ``self.populate`` (0 to 1) is how much of it has arrived."""

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        """The spot a leader line should touch for ``key``. Defaults to the element's rectangle."""
        return self.regions.get(key)

    # -- shared behaviour --------------------------------------------------------------------
    def keys(self) -> list[str]:
        return list(self.regions)

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.update()

    def set_marks(self, marks: dict[str, str]) -> None:
        """``key → "source" | "target" | "lock"``: which elements are part of the current focus."""
        if marks != self.marks:
            self.marks = dict(marks)
            self.update()

    def set_populate(self, amount: float) -> None:
        self.populate = max(0.0, min(1.0, amount))
        self.update()

    def close_answers(self) -> None:
        """Makes the content for reading only: whatever it asked can no longer be answered.
        Content that asks nothing has nothing to close."""

    def severity_color(self, severity: Optional[str] = None):
        return paint.color(self.tokens["severity"].get(severity or self.severity, self.tokens["accent"]))

    def mark_pen(self, key: str) -> Optional[QPen]:
        kind = self.marks.get(key) or ("hover" if key == self._hover else None)
        if not kind:
            return None
        return QPen(paint.color(self.tokens["accent"], 1.0 if kind != "hover" else 0.7), 1.6 if kind == "lock" else 1.2)

    def _area(self) -> QRectF:
        return QRectF(self.rect()).adjusted(PAD, 6, -PAD, -PAD)

    def _hit(self, position: QPointF) -> Optional[str]:
        return next((key for key, rect in self.regions.items() if rect.adjusted(-2, -2, 2, 2).contains(position)), None)

    def _set_hover(self, key: Optional[str]) -> None:
        if key == self._hover:
            return
        if self._hover is not None:
            self.key_hovered.emit(self._hover, False)
        self._hover = key
        if key is not None:
            self.key_hovered.emit(key, True)
        self.update()

    def resizeEvent(self, event) -> None:
        self.layout(self._area())

    def mouseMoveEvent(self, event) -> None:
        self._set_hover(self._hit(event.position()))

    def leaveEvent(self, event) -> None:
        self._set_hover(None)

    def mousePressEvent(self, event) -> None:
        key = self._hit(event.position())
        if key is not None and event.button() == Qt.MouseButton.LeftButton:
            self.key_clicked.emit(key)

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        area = self._area()
        if not self.regions:
            self.layout(area)
        if small.on and self.by_line and 0.0 < self.populate < 1.0:
            self._unroll(painter, area)
        else:
            painter.setOpacity(min(1.0, self.populate * 1.6))
            self.draw(painter, area)
        painter.end()

    def rows_at(self) -> list[tuple[float, float]]:
        """The top and bottom of each thing that arrives at once. A view with text of several lines tells of each line."""
        return [(rect.top(), rect.bottom()) for rect in self.regions.values()]

    def _unroll(self, painter: QPainter, area: QRectF) -> None:
        """The lines that are there so far, as they will stay, over a thin light where the next one comes."""
        reach = min(area.bottom(), max((rect.bottom() for rect in self.regions.values()), default=area.bottom()))      # its time is not spent on empty room at the foot
        part, y = self.populate, unrolled(self.populate, area.top(), max(area.top() + 1, reach), self.rows_at())
        painter.save()
        painter.setClipRect(QRectF(0, 0, self.width(), y))
        self.populate = 1.0
        try:
            self.draw(painter, area)
        finally:
            self.populate = part
        painter.restore()
        painter.fillRect(QRectF(area.left(), y, area.width(), 1), paint.color(self.tokens["accent"], 0.55))


class BaseFrame(QWidget):
    """One scene window: the shell, a header, and a ``SceneContent`` inside."""

    key_hovered = Signal(str, str, bool)   # window id, key, active
    unrolled = Signal(str)                 # a click on the title of one that is rolled up
    key_clicked = Signal(str, str)
    action = Signal(str, str)              # window id, action id
    answer = Signal(str, str, object)      # window id, action id, what goes with it
    closed = Signal(str)
    acknowledged = Signal(str)             # the tick: fold the whole storyline away
    moved = Signal(str)
    entered = Signal(str, bool)            # the pointer is over this window, or left it

    def __init__(self, spec: WindowSpec, content: SceneContent, tokens: dict[str, Any], provider: str = "") -> None:
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if not content.takes_keyboard:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.spec, self.tokens, self.provider = spec, tokens, provider
        self.window_id = spec.id
        self.expand = 1.0          # 0: the beginning of its title, 1: the whole box
        self.whole_mark: Optional[str] = None
        self._drag: Optional[QPoint] = None
        self.by_hand = False            # somebody put it where it is
        self.rolled = False             # only its title is shown, for want of room
        self._close_hot = False
        self._ack_hot = False
        self.content = content
        content.setParent(self)
        content.key_hovered.connect(lambda key, active: self.key_hovered.emit(self.window_id, key, active))
        content.key_clicked.connect(lambda key: self.key_clicked.emit(self.window_id, key))
        content.action.connect(lambda action_id: self.action.emit(self.window_id, action_id))
        content.answer.connect(lambda action_id, payload: self.answer.emit(self.window_id, action_id, payload))
        if hasattr(content, "scrolled"):
            # What scrolls moves the elements a leader line touches, as dragging the window does.
            content.scrolled.connect(lambda: self.moved.emit(self.window_id))

    # -- geometry ----------------------------------------------------------------------------
    def place(self, rect: QRect) -> None:
        """Sets the window's place and lays its content out now, shown or not, so the leader
        lines can find an element before the window has ever been painted."""
        self.setGeometry(rect)
        self.content.setGeometry(1, HEADER, rect.width() - 2, rect.height() - HEADER - 1)
        self.content.layout(self.content._area())

    def resizeEvent(self, event) -> None:
        if not self.rolled:
            self.content.setGeometry(1, HEADER, self.width() - 2, self.height() - HEADER - 1)

    def roll(self, up: bool) -> None:
        """Up: the title alone is left of it. What it holds stays as it is."""
        if up != self.rolled:
            self.rolled = up
            self._show_content()
            self.update()

    def _close_rect(self) -> QRectF:
        return QRectF(self.width() - HEADER, 0, HEADER, HEADER)

    def _ack_rect(self) -> QRectF:
        return QRectF(self.width() - 2 * HEADER + 4, 0, HEADER - 4, HEADER)

    def key_rect_global(self, key: str) -> Optional[QRect]:
        """Where ``key`` is on the screen, for the leader lines. ``*`` is the whole window."""
        if key == WHOLE_WINDOW:
            return self.geometry()
        if self.rolled:
            return self.geometry()
        rect = self.content.anchor_rect(key)
        if rect is None:
            return None
        return QRect(self.content.mapToGlobal(rect.topLeft().toPoint()), rect.size().toSize())

    # -- state -------------------------------------------------------------------------------
    def update_spec(self, spec: WindowSpec) -> bool:
        """Takes a newer version of this window without rebuilding it. False when the content
        cannot do that (another component, or one that is always drawn afresh)."""
        if spec.component != self.spec.component or not self.content.in_place:
            return False
        self.spec = spec
        self.content.set_data(spec.data(), spec.severity)
        self.update()
        return True

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self.content.set_tokens(tokens)
        self.update()

    def set_expand(self, amount: float) -> None:
        self.expand = max(0.0, min(1.0, amount))
        self._show_content()
        self.update()

    def _open_part(self) -> tuple[int, int]:
        """How wide and how tall the box is so far. It begins with its title and runs down over what it holds, so at no time is it
        an empty box: a busy computer may stand still at any of these steps for a second."""
        across = 0.35 + 0.65 * min(1.0, self.expand / 0.45)
        down = max(0.0, (self.expand - 0.45) / 0.55)
        head = min(HEADER, self.height())
        return round(self.width() * across), round(head + (self.height() - head) * down)

    def _show_content(self) -> None:
        """What it holds is there as far as the box has opened."""
        if self.expand >= 1.0 or self.rolled:
            self.content.clearMask()
            self.content.setVisible(not self.rolled)
            return
        wide, tall = self._open_part()
        if tall > HEADER + 1:
            self.content.setMask(QRegion(0, 0, max(1, wide - 2), tall - HEADER - 1))
        self.content.setVisible(tall > HEADER + 1)

    def set_marks(self, marks: dict[str, str]) -> None:
        whole = marks.get(WHOLE_WINDOW)
        if whole != self.whole_mark:
            self.whole_mark = whole
            self.update()
        self.content.set_marks({key: kind for key, kind in marks.items() if key != WHOLE_WINDOW})

    # -- input -------------------------------------------------------------------------------
    def enterEvent(self, event) -> None:
        self.entered.emit(self.window_id, True)

    def leaveEvent(self, event) -> None:
        self._close_hot = self._ack_hot = False
        self.update()
        self.entered.emit(self.window_id, False)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or event.position().y() > HEADER:
            return
        if self._close_rect().contains(event.position()):
            self.closed.emit(self.window_id)
            return
        if self._ack_rect().contains(event.position()):
            self.acknowledged.emit(self.window_id)
            return
        if self.rolled:
            self.unrolled.emit(self.window_id)
            return
        self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
            self.by_hand = True
            self.moved.emit(self.window_id)
            return
        hot, ack = self._close_rect().contains(event.position()), self._ack_rect().contains(event.position())
        if hot != self._close_hot or ack != self._ack_hot:
            self._close_hot, self._ack_hot = hot, ack
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    # -- drawing -----------------------------------------------------------------------------
    @paint.safely
    def paintEvent(self, event) -> None:
        tokens = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        full = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        wide, tall = self._open_part()          # first across, with its title, then down
        box = QRectF(full.left(), full.top(), wide - 1.0, tall - 1.0)
        severity = paint.color(tokens["severity"].get(self.spec.severity, tokens["accent"]))
        outline = paint.shell(box, tokens)
        painter.fillPath(outline, paint.color(tokens["panel"]))
        painter.save()
        painter.setClipPath(outline)
        painter.fillRect(QRectF(box.left(), box.top(), box.width(), HEADER), paint.color(tokens["panel_header"]))
        if tokens.get("scanlines") and self.expand >= 1.0:
            painter.setPen(QPen(paint.color(tokens["text"], 0.035), 1))
            y = box.top() + HEADER + 3
            while y < box.bottom():
                painter.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
                y += 3
        # The severity is a bar down the leading edge, so it reads before any text does.
        painter.fillRect(QRectF(box.left(), box.top(), 3, box.height()), severity)
        self._draw_header(painter, full, severity)
        painter.restore()
        lit = self.whole_mark is not None
        border = paint.color(tokens["accent"]) if lit else paint.color(tokens["border"])
        if tokens.get("glow") and (lit or self.expand < 1.0):
            painter.setPen(QPen(paint.color(tokens["accent"], 0.22), float(tokens["border_width"]) + 3))
            painter.drawPath(outline)
        painter.setPen(QPen(border, float(tokens["border_width"]) + (0.6 if lit else 0)))
        painter.drawPath(outline)
        painter.end()

    def _draw_header(self, painter: QPainter, full: QRectF, severity) -> None:
        tokens = self.tokens
        title = self.spec.title.upper() if tokens.get("uppercase_titles") else self.spec.title
        tag = SEVERITY_TAG.get(self.spec.severity, "")
        left = full.left() + 12
        painter.setFont(paint.font(tokens, -1, bold=True))
        if tag:
            painter.setPen(severity)
            width = painter.fontMetrics().horizontalAdvance(f"[{tag}]") + 8
            paint.text(painter, QRectF(left, 0, width, HEADER), f"[{tag}]")
            left += width
        right = full.right() - 2 * HEADER + 4
        if self.provider:
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(paint.color(tokens["text_dim"]))
            label = self.provider.upper()
            width = painter.fontMetrics().horizontalAdvance(label) + 6
            paint.text(painter, QRectF(right - width, 0, width, HEADER), label, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            right -= width + 6
        painter.setFont(paint.font(tokens, -1, bold=True))
        painter.setPen(paint.color(tokens["text"]))
        paint.text(painter, QRectF(left, 0, right - left, HEADER), title)
        painter.setPen(QPen(paint.color(tokens["severity"]["critical"] if self._close_hot else tokens["text_dim"]), 1.4))
        centre = self._close_rect().center()
        painter.drawLine(centre + QPointF(-4, -4), centre + QPointF(4, 4))
        painter.drawLine(centre + QPointF(-4, 4), centre + QPointF(4, -4))
        painter.setPen(QPen(paint.color(tokens["link"]["same"] if self._ack_hot else tokens["text_dim"]), 1.6))
        centre = self._ack_rect().center()
        painter.drawPolyline([centre + QPointF(-5, 0), centre + QPointF(-1.5, 4), centre + QPointF(5, -4)])
