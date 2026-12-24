"""Where things are and how far their effect reaches, drawn on a plain graticule.

No map tiles are loaded: the HUD does not call out to the network to draw a scene. The pins are
projected onto a latitude and longitude grid, which is enough to see where they sit against each
other and how wide each one's radius is.
"""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen

from . import paint
from .base_frame import SceneContent

KM_PER_DEGREE = 111.32
FOOT = 18


class MapPinView(SceneContent):
    def layout(self, area: QRectF) -> None:
        pins = self.data.pins
        self.plot = QRectF(area.left(), area.top(), area.width(), area.height() - FOOT)
        mid_lat = sum(pin.lat for pin in pins) / len(pins)
        self.squeeze = max(0.2, math.cos(math.radians(mid_lat)))  # a degree of longitude is narrower away from the equator
        reach = lambda pin: (pin.radius_km or 0) / KM_PER_DEGREE
        south = min(pin.lat - reach(pin) for pin in pins)
        north = max(pin.lat + reach(pin) for pin in pins)
        west = min(pin.lon - reach(pin) / self.squeeze for pin in pins)
        east = max(pin.lon + reach(pin) / self.squeeze for pin in pins)
        span = max(north - south, (east - west) * self.squeeze * self.plot.height() / max(1.0, self.plot.width()), 0.05) * 1.35
        self.lat0, self.lon0 = (south + north) / 2, (west + east) / 2
        self.scale = (self.plot.height() - 28) / span  # pixels per degree of latitude
        self.regions = {}
        for pin in pins:
            point = self._project(pin.lat, pin.lon)
            self.regions[pin.id] = QRectF(point.x() - 9, point.y() - 9, 18, 18)

    def _project(self, lat: float, lon: float) -> QPointF:
        centre = self.plot.center()
        return QPointF(centre.x() + (lon - self.lon0) * self.squeeze * self.scale, centre.y() - (lat - self.lat0) * self.scale)

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        return self.regions.get(key)

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens, plot = self.data, self.tokens, self.plot
        dim = paint.color(tokens["text_dim"])
        painter.save()
        painter.setClipRect(plot)
        # Graticule: a line every step that gives three to six lines across the view.
        span = plot.height() / self.scale
        step = next((s for s in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 45) if span / s <= 6), 45)
        painter.setFont(paint.font(tokens, -3))
        lat = math.floor((self.lat0 - span) / step) * step
        while lat <= self.lat0 + span:
            y = self._project(lat, self.lon0).y()
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(dim)
            paint.text(painter, QRectF(plot.left() + 3, y - 14, 70, 14), f"{abs(lat):g}°{'N' if lat >= 0 else 'S'}")
            lat += step
        wide = plot.width() / (self.scale * self.squeeze)
        lon = math.floor((self.lon0 - wide) / step) * step
        while lon <= self.lon0 + wide:
            x = self._project(self.lat0, lon).x()
            painter.setPen(QPen(paint.color(tokens["grid"]), 1))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.setPen(dim)
            paint.text(painter, QRectF(x + 3, plot.bottom() - 14, 70, 14), f"{abs(lon):g}°{'E' if lon >= 0 else 'W'}")
            lon += step
        shown = data.pins[:int(len(data.pins) * self.populate + 0.999)]
        for pin in shown:
            point = self._project(pin.lat, pin.lon)
            tone = self.severity_color(pin.severity)
            if pin.radius_km:
                radius = pin.radius_km / KM_PER_DEGREE * self.scale
                painter.setPen(QPen(paint.color(tone.name(), 0.7), 1, Qt.PenStyle.DashLine))
                painter.setBrush(paint.color(tone.name(), 0.10))
                painter.drawEllipse(point, radius, radius)
            painter.setBrush(tone)
            painter.setPen(QPen(paint.color(tokens["panel"]), 1))
            painter.drawPolygon([point + QPointF(0, -6), point + QPointF(6, 0), point + QPointF(0, 6), point + QPointF(-6, 0)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen = self.mark_pen(pin.id)
            if pen:
                paint.brackets(painter, self.regions[pin.id].adjusted(-2, -2, 2, 2), pen, 6)
            painter.setFont(paint.font(tokens, -2, bold=bool(pen)))
            painter.setPen(paint.color(tokens["text"]))
            label_left = point.x() + 12 if point.x() < plot.center().x() + plot.width() * 0.2 else point.x() - 152
            flags = Qt.AlignmentFlag.AlignLeft if label_left > point.x() else Qt.AlignmentFlag.AlignRight
            paint.text(painter, QRectF(label_left, point.y() - 8, 140, 16), pin.label, flags | Qt.AlignmentFlag.AlignVCenter)
        painter.restore()
        painter.setFont(paint.font(tokens, -2))
        painter.setPen(dim)
        focus = next((pin for pin in data.pins if pin.id == self._hover or pin.id in self.marks), None)
        foot = (f"{focus.label}  ·  {focus.lat:.4f}, {focus.lon:.4f}" + (f"  ·  {paint.fmt(focus.radius_km)} km" if focus.radius_km else "")
                if focus else (data.region or f"{len(data.pins)} locations"))
        paint.text(painter, QRectF(area.left(), area.bottom() - FOOT + 2, area.width(), FOOT), foot)
