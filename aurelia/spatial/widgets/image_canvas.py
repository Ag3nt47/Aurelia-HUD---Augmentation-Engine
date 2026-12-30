"""A still image with named regions marked on it.

The picture arrives inside the message as a data URI and is decoded here. An address is never
fetched, and an image that is too large or will not decode is replaced by its description.
"""

from __future__ import annotations

import base64
import binascii
from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter, QPen
from PySide6.QtCore import QBuffer, QByteArray

from . import paint
from .base_frame import HEADER, PAD, SceneContent

MAX_BYTES = 2 * 1024 * 1024
MAX_SIDE = 4096
FOOT = 18


def decode(uri: Optional[str]) -> Optional[QImage]:
    """The image in a ``data:image/…;base64,`` URI, or None when there is none or it is unsafe."""
    if not uri or not uri.startswith("data:image/") or ";base64," not in uri:
        return None
    kind = uri[11:uri.index(";")]
    if kind not in ("png", "jpeg", "webp"):
        return None
    try:
        raw = base64.b64decode(uri.split(",", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) > MAX_BYTES:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(raw))
    buffer.open(QBuffer.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, kind.encode())
    size = reader.size()
    # Checked before decoding, so a small file that claims a vast canvas is never allocated.
    if not size.isValid() or size.width() > MAX_SIDE or size.height() > MAX_SIDE or size.width() < 1 or size.height() < 1:
        return None
    image = reader.read()
    return None if image.isNull() else image


class ImageCanvasView(SceneContent):
    by_line = False

    in_place = True

    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        self.image = decode(data.image)

    def set_data(self, data, severity: str) -> None:
        if data.image != self.data.image:
            self.image = decode(data.image)
        self.data, self.severity = data, severity
        self.layout(self._area())
        self.update()

    def wanted_height(self, wide: int) -> int:
        """In a column no taller than the picture needs: a strip with a shop's name on it is no reason for a square window."""
        most = round(min(320, wide * 0.72))
        if self.image is None:
            return most
        return max(110, min(most, HEADER + 17 + FOOT + round((wide - 2 - 2 * PAD) * self.image.height() / self.image.width())))

    def layout(self, area: QRectF) -> None:
        canvas = QRectF(area.left(), area.top(), area.width(), area.height() - FOOT)
        if self.image is not None:
            fitted = QSize(self.image.size()).scaled(canvas.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            canvas = QRectF(canvas.center().x() - fitted.width() / 2, canvas.center().y() - fitted.height() / 2, fitted.width(), fitted.height())
        self.canvas = canvas
        self.regions = {
            region.id: QRectF(canvas.left() + region.x * canvas.width(), canvas.top() + region.y * canvas.height(),
                              min(region.w, 1 - region.x) * canvas.width(), min(region.h, 1 - region.y) * canvas.height())
            for region in self.data.regions
        }

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim = paint.color(tokens["text_dim"])
        if self.image is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(self.canvas, self.image)
        else:
            painter.setPen(QPen(paint.color(tokens["grid"]), 1, Qt.PenStyle.DashLine))
            painter.drawRect(self.canvas)
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(dim)
            painter.drawText(self.canvas.adjusted(10, 10, -10, -10), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), data.alt)
        for region in data.regions[:int(len(data.regions) * self.populate + 0.999)]:
            rect = self.regions[region.id]
            tone = self.severity_color(region.severity)
            pen = self.mark_pen(region.id)
            if pen:
                painter.fillRect(rect, paint.color(tokens["accent"], 0.12))
            paint.brackets(painter, rect, pen or QPen(tone, 1.4), 9)
            painter.setFont(paint.font(tokens, -3, bold=True))
            width = painter.fontMetrics().horizontalAdvance(region.label) + 10
            tab = QRectF(rect.left(), max(self.canvas.top(), rect.top() - 16), min(width, rect.width()), 15)
            painter.fillRect(tab, paint.color(tokens["backing"]))
            painter.setPen(tone)
            paint.text(painter, tab.adjusted(5, 0, -3, 0), region.label)
        painter.setFont(paint.font(tokens, -2))
        painter.setPen(dim)
        paint.text(painter, QRectF(area.left(), area.bottom() - FOOT + 2, area.width(), FOOT), data.caption or data.alt)
