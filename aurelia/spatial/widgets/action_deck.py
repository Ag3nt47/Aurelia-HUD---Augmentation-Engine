"""Choices for the person. A click is reported to the app that asked and does nothing else."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

BUTTON = 34
GAP = 10
LEAST = 150             # a button narrower than this cuts off what it says


def across(count: int, wide: float) -> int:
    """How many buttons stand beside each other."""
    return max(1, min(count, int((wide + GAP) // (LEAST + GAP))))


def height_for(count: int, prompt: bool, wide: float) -> int:
    rows = -(-count // across(count, wide - 24))
    return (24 if prompt else 2) + rows * (BUTTON + GAP) - GAP + 10


class ActionDeckView(SceneContent):
    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        self.chosen: Optional[str] = None

    def layout(self, area: QRectF) -> None:
        actions = self.data.actions
        top = area.top() + (24 if self.data.prompt else 2)
        beside = across(len(actions), area.width())
        width = (area.width() - GAP * (beside - 1)) / beside
        rows = -(-len(actions) // beside)
        tall = min(BUTTON, (area.bottom() - top - GAP * (rows - 1)) / rows)
        self.regions = {action.id: QRectF(area.left() + (index % beside) * (width + GAP), top + (index // beside) * (tall + GAP), width, tall)
                        for index, action in enumerate(actions)}

    def mousePressEvent(self, event) -> None:
        key = self._hit(event.position())
        if key is None or event.button() != Qt.MouseButton.LeftButton or self.chosen is not None:
            return
        # One answer per deck: the choice is sent once and the deck then shows what was chosen.
        self.chosen = key
        self.update()
        self.action.emit(key)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        if data.prompt:
            painter.setFont(paint.font(tokens, 0))
            painter.setPen(paint.color(tokens["text"]))
            paint.text(painter, QRectF(area.left(), area.top(), area.width(), 20), data.prompt)
        for action in data.actions:
            rect = self.regions[action.id]
            tone = paint.color({"primary": tokens["accent"], "danger": tokens["severity"]["critical"]}.get(action.style or "default", tokens["text_dim"]))
            spent = self.chosen is not None and self.chosen != action.id
            lit = action.id == self.chosen or (self.chosen is None and (action.id == self._hover or action.id in self.marks))
            outline = paint.shell(rect, {**tokens, "chamfer": min(8, tokens.get("chamfer", 0))})
            painter.fillPath(outline, paint.color(tone.name(), 0.30 if lit else 0.10))
            painter.setPen(QPen(paint.color(tone.name(), 0.35 if spent else 1.0), 1.6 if lit else 1.1))
            painter.drawPath(outline)
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(paint.color(tokens["text"], 0.4 if spent else 1.0))
            label = f"Sent · {action.label}" if action.id == self.chosen else action.label
            paint.text(painter, rect.adjusted(8, 0, -8, 0), label, Qt.AlignmentFlag.AlignCenter)
