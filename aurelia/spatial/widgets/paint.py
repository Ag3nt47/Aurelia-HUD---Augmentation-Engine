"""Drawing helpers shared by every window: colours, fonts and shapes from the theme tokens."""

from __future__ import annotations

import functools
import logging
from typing import Any

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen


def color(value: str, alpha: float | None = None) -> QColor:
    """A token colour. Tokens are ``#rrggbb`` or ``#rrggbbaa``; Qt reads alpha first, so swap."""
    text = value.strip()
    found = QColor(f"#{text[7:9]}{text[1:7]}") if len(text) == 9 and text.startswith("#") else QColor(text)
    if alpha is not None:
        found.setAlphaF(max(0.0, min(1.0, alpha)))
    return found


def font(tokens: dict[str, Any], delta: float = 0, bold: bool = False) -> QFont:
    made = QFont()
    made.setFamilies([name.strip() for name in str(tokens["font"]).split(",")])
    made.setPointSizeF(max(6.0, float(tokens["font_size"]) + delta))
    made.setBold(bold)
    return made


def shell(rect: QRectF, tokens: dict[str, Any]) -> QPainterPath:
    """The window outline: chamfered corners, or rounded when the theme gives a radius."""
    path = QPainterPath()
    radius = float(tokens.get("radius", 0))
    cut = min(float(tokens.get("chamfer", 0)), rect.width() / 2, rect.height() / 2)
    if radius > 0 or cut <= 0:
        path.addRoundedRect(rect, radius, radius)
        return path
    # Opposite corners are cut, the HUD's own shape.
    path.moveTo(rect.left() + cut, rect.top())
    path.lineTo(rect.right(), rect.top())
    path.lineTo(rect.right(), rect.bottom() - cut)
    path.lineTo(rect.right() - cut, rect.bottom())
    path.lineTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + cut)
    path.closeSubpath()
    return path


def elided(painter: QPainter, text: str, width: float) -> str:
    return QFontMetricsF(painter.font()).elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, width))


def text(painter: QPainter, rect: QRectF, value: str, flags=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) -> None:
    """One line of plain text, cut with an ellipsis. Never rich text: a scene's words are data."""
    painter.drawText(rect, int(flags) | int(Qt.TextFlag.TextSingleLine), elided(painter, value, rect.width()))


def brackets(painter: QPainter, rect: QRectF, pen: QPen, arm: float = 7) -> None:
    """Reticle corners around an element."""
    painter.save()
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    arm = min(arm, rect.width() / 2, rect.height() / 2)
    for x, y, dx, dy in ((rect.left(), rect.top(), 1, 1), (rect.right(), rect.top(), -1, 1),
                         (rect.left(), rect.bottom(), 1, -1), (rect.right(), rect.bottom(), -1, -1)):
        painter.drawLine(QPointF(x, y), QPointF(x + dx * arm, y))
        painter.drawLine(QPointF(x, y), QPointF(x, y + dy * arm))
    painter.restore()


def fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value)


def metrics(tokens: dict[str, Any], delta: float = 0, bold: bool = False) -> QFontMetricsF:
    """The measure of a token font, for laying text out before anything is painted."""
    return QFontMetricsF(font(tokens, delta, bold))


def _fits(measure: QFontMetricsF, word: str, width: float) -> int:
    """How many characters of ``word`` fit in ``width``: at least one. Only the start of the
    word is ever measured, so a word of thousands of characters costs no more than a short one."""
    count = max(1, min(len(word), int(width / max(1.0, measure.averageCharWidth())) + 2))
    most = count * 4 + 16  # letters far narrower than usual: the line is ended there all the same
    while count > 1 and measure.horizontalAdvance(word[:count]) > width:
        count -= 1
    while count < min(len(word), most) and measure.horizontalAdvance(word[:count + 1]) <= width:
        count += 1
    return count


def wrap(measure: QFontMetricsF, value: str, width: float, most: int = 0) -> list[str]:
    """Plain text as lines no wider than ``width``. A line break in the text is kept, a word too
    long for a line is broken where it has to be, and with ``most`` the text stops at that many
    lines, the last one ending in an ellipsis. Text is never drawn past its box."""
    width = max(width, measure.averageCharWidth() * 2)
    lines: list[str] = []
    for paragraph in value.replace("\t", "    ").split("\n"):
        if most and len(lines) > most:
            break  # already more than will be shown
        if len(paragraph) <= width and measure.horizontalAdvance(paragraph) <= width:
            lines.append(paragraph)  # the usual case: the whole line fits
            continue
        # The spaces a line starts with are kept: in a command's output or a change they mean something.
        body = paragraph.lstrip(" ")
        line = paragraph[:min(len(paragraph) - len(body), 24)] if body else ""
        for word in body.split(" "):
            trial = f"{line} {word}" if line.strip() else line + word
            # More characters than the line has pixels cannot fit, and is not worth measuring.
            if len(trial) <= width and measure.horizontalAdvance(trial) <= width:
                line = trial
                continue
            if line.strip():
                lines.append(line)
            # A word wider than the whole line is cut into pieces that fit.
            while True:
                count = _fits(measure, word, width)
                if count >= len(word) or (most and len(lines) > most):
                    break
                lines.append(word[:count])
                word = word[count:]
            line = word
        lines.append(line)
    if most and len(lines) > most:
        lines = lines[:most]
        lines[-1] = measure.elidedText(lines[-1] + "…", Qt.TextElideMode.ElideRight, width)
        if not lines[-1].endswith("…"):
            lines[-1] = lines[-1].rstrip() + "…"
    return lines


def lines(painter: QPainter, left: float, top: float, width: float, rows: list[str], height: float,
          flags=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) -> None:
    """Wrapped lines, one under the other, each ``height`` tall."""
    for index, row in enumerate(rows):
        text(painter, QRectF(left, top + index * height, width, height), row, flags)


def inset(tokens: dict[str, Any]) -> QColor:
    """The fill of a box inside a window: a tile, a card on a board, one proposed change. It is
    the theme's solid backing, thinned, so the words on it can be read whatever shows through
    a translucent panel."""
    return color(tokens["backing"], 0.5)


#: What a state looks like when it is said without colour: a shape, the same in every theme.
STATE_MARK = {
    "done": "tick", "pass": "tick", "ok": "tick", "accept": "tick",
    "failed": "cross", "fail": "cross", "bad": "cross", "reject": "cross",
    "running": "play", "doing": "play",
    "paused": "pause",
    "blocked": "bang", "warn": "bang",
    "skipped": "dash", "skip": "dash",
    "queued": "ring", "todo": "ring", "none": "ring",
}


def state_color(tokens: dict[str, Any], state: str) -> QColor:
    """The theme's colour for a state word. It always travels with ``state_mark`` or the word
    itself, because several themes have no green and a colour alone would say nothing."""
    kind = STATE_MARK.get(state, "ring")
    if kind == "tick":
        return color(tokens["link"]["same"])
    if kind == "cross":
        return color(tokens["severity"]["critical"])
    if kind in ("bang", "pause"):
        return color(tokens["severity"]["warning"])
    if kind == "play":
        return color(tokens["accent"])
    return color(tokens["text_dim"])


def state_mark(painter: QPainter, centre: QPointF, state: str, tone: QColor, size: float = 5.0) -> None:
    """A tick, a cross, a triangle, two bars, an exclamation mark, a dash or a ring, drawn with
    lines so it does not depend on which symbols a font happens to have."""
    kind = STATE_MARK.get(state, "ring")
    painter.save()
    painter.setPen(QPen(tone, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    x, y, s = centre.x(), centre.y(), size
    if kind == "tick":
        painter.drawPolyline([QPointF(x - s, y), QPointF(x - s * 0.3, y + s * 0.7), QPointF(x + s, y - s * 0.7)])
    elif kind == "cross":
        painter.drawLine(QPointF(x - s * 0.8, y - s * 0.8), QPointF(x + s * 0.8, y + s * 0.8))
        painter.drawLine(QPointF(x - s * 0.8, y + s * 0.8), QPointF(x + s * 0.8, y - s * 0.8))
    elif kind == "play":
        painter.setBrush(tone)
        painter.drawPolygon([QPointF(x - s * 0.6, y - s * 0.8), QPointF(x + s * 0.8, y), QPointF(x - s * 0.6, y + s * 0.8)])
    elif kind == "pause":
        painter.drawLine(QPointF(x - s * 0.45, y - s * 0.8), QPointF(x - s * 0.45, y + s * 0.8))
        painter.drawLine(QPointF(x + s * 0.45, y - s * 0.8), QPointF(x + s * 0.45, y + s * 0.8))
    elif kind == "bang":
        painter.drawLine(QPointF(x, y - s), QPointF(x, y + s * 0.2))
        painter.drawPoint(QPointF(x, y + s * 0.9))
    elif kind == "dash":
        painter.drawLine(QPointF(x - s * 0.8, y), QPointF(x + s * 0.8, y))
    else:
        painter.drawEllipse(QPointF(x, y), s * 0.8, s * 0.8)
    painter.restore()


def button(painter: QPainter, rect: QRectF, label: str, tokens: dict[str, Any], tone: QColor, *, lit: bool = False,
           spent: bool = False, ticked: bool = False) -> None:
    """A choice, drawn as the action deck draws one: outlined, brighter under the pointer or
    once chosen, faded when it can no longer be chosen. ``ticked`` puts a tick before the words:
    this is the answer that was given."""
    outline = shell(rect, {**tokens, "chamfer": min(8, tokens.get("chamfer", 0)), "radius": min(8, tokens.get("radius", 0))})
    painter.fillPath(outline, color(tone.name(), 0.30 if lit else 0.10))
    painter.setPen(QPen(color(tone.name(), 0.35 if spent else 1.0), 1.6 if lit else 1.1))
    painter.drawPath(outline)
    painter.setFont(font(tokens, -1, bold=True))
    inner = rect.adjusted(8, 0, -8, 0)
    if ticked:
        # The tick and the words are centred together, and the words give way first.
        room = inner.width() - 16
        wide = min(room, QFontMetricsF(painter.font()).horizontalAdvance(label))
        left = inner.center().x() - (wide + 16) / 2
        state_mark(painter, QPointF(left + 5, rect.center().y()), "done", color(tokens["text"]), 4)
        inner = QRectF(left + 16, inner.top(), wide + 1, inner.height())
    painter.setPen(color(tokens["text"], 0.4 if spent else 1.0))
    text(painter, inner, label, Qt.AlignmentFlag.AlignCenter)


def wave(painter: QPainter, box: QRectF, levels, tone: QColor) -> None:
    """Loudness as bars about a middle line, the newest at the right. A flat one is a row of dots."""
    step, middle = box.width() / max(1, len(levels)), box.center().y()
    painter.setPen(QPen(tone, max(1.4, step * 0.5), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLines([QLineF(x, middle - half, x, middle + half) for x, half in
                       ((box.left() + step * (n + 0.5), max(0.1, level * (box.height() / 2 - 1))) for n, level in enumerate(levels))])


def safely(draw):
    """For a paintEvent: a mistake in it leaves this one picture unfinished, and is told once. An exception that gets
    out of a paintEvent leaves the painter open, and Qt ends the whole program for that."""
    told: set[str] = set()

    @functools.wraps(draw)
    def paint_event(self, event) -> None:
        try:
            draw(self, event)
        except Exception as error:
            trace = error.__traceback__
            while trace is not None:
                for held in list(trace.tb_frame.f_locals.values()):
                    if isinstance(held, QPainter) and held.isActive():
                        held.end()
                trace = trace.tb_next
            key = f"{type(self).__name__} {type(error).__name__}: {error}"
            if key not in told:
                told.add(key)
                logging.getLogger("aurelia.spatial").exception("%s could not be drawn", type(self).__name__)
    return paint_event
