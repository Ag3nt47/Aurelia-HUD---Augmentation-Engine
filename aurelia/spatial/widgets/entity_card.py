"""One named thing: a contact, a CVE, a ticker, a file, a host, a commit."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

ROW = 24
KIND_TAG = {"contact": "CNT", "cve": "CVE", "ticker": "TKR", "file": "FILE", "host": "HOST",
            "service": "SVC", "commit": "GIT", "generic": "ENT"}


class EntityCardView(SceneContent):
    def layout(self, area: QRectF) -> None:
        self.head = 46 if self.data.subtitle else 30
        top = area.top() + self.head + 4
        self.regions = {item.key: QRectF(area.left(), top + index * ROW, area.width(), ROW)
                        for index, item in enumerate(self.data.fields)}

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright = paint.color(tokens["text_dim"]), paint.color(tokens["text"])
        tag = f"[{KIND_TAG.get(data.kind, 'ENT')}]"
        painter.setFont(paint.font(tokens, -1, bold=True))
        painter.setPen(self.severity_color())
        width = painter.fontMetrics().horizontalAdvance(tag) + 8
        paint.text(painter, QRectF(area.left(), area.top(), width, 26), tag)
        painter.setFont(paint.font(tokens, 2, bold=True))
        painter.setPen(bright)
        paint.text(painter, QRectF(area.left() + width, area.top(), area.width() - width, 26), data.name)
        if data.subtitle:
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(dim)
            paint.text(painter, QRectF(area.left(), area.top() + 24, area.width(), 18), data.subtitle)
        painter.setPen(QPen(paint.color(tokens["grid"]), 1))
        painter.drawLine(area.left(), area.top() + self.head, area.right(), area.top() + self.head)
        shown = int(len(data.fields) * self.populate + 0.999)
        for item in data.fields[:shown]:
            rect = self.regions[item.key]
            if rect.bottom() > area.bottom() + 1:
                break
            pen = self.mark_pen(item.key)
            if pen:
                painter.fillRect(rect.adjusted(0, 1, 0, -1), paint.color(tokens["accent"], 0.14))
                paint.brackets(painter, rect.adjusted(1, 2, -1, -2), pen)
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(dim)
            paint.text(painter, QRectF(rect.left() + 8, rect.top(), rect.width() * 0.42, ROW), item.label)
            painter.setFont(paint.font(tokens, -1, bold=True))
            painter.setPen(bright)
            paint.text(painter, QRectF(rect.left() + rect.width() * 0.44, rect.top(), rect.width() * 0.56 - 8, ROW), paint.fmt(item.value))
        if data.tags:
            painter.setFont(paint.font(tokens, -3))
            x = area.left()
            y = min(area.bottom() - 18, area.top() + self.head + 8 + len(data.fields) * ROW)
            for tag_text in data.tags:
                width = painter.fontMetrics().horizontalAdvance(tag_text) + 12
                if x + width > area.right():
                    break
                painter.setPen(QPen(paint.color(tokens["text_dim"], 0.6), 1))
                painter.drawRect(QRectF(x, y, width, 16))
                painter.setPen(dim)
                paint.text(painter, QRectF(x, y, width, 16), tag_text, Qt.AlignmentFlag.AlignCenter)
                x += width + 5
