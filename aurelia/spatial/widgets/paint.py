"""Drawing helpers shared by every window: colours, fonts and shapes from the theme tokens."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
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
