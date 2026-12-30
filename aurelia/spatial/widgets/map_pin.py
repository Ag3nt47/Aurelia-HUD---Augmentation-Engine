"""Where things are, how far their effect reaches, and what lies between them.

Coasts and borders are drawn from data that comes with the HUD, so a map needs no network. Streets
are drawn under them once the person has allowed those (``aurelia.spatial.streets``). The wheel zooms,
a drag moves, a double click goes back.
"""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from .. import globe
from ..streets import CREDIT, DEEPEST, streets
from . import paint
from .base_frame import SceneContent

KM_AROUND = 40075.0
FOOT = 18
#: Pixels for the width of the whole world: a single place is shown with the country around it, or,
#: where streets are allowed, with its own neighbourhood.
ALONE, ALONE_STREETS = 256 * 2 ** 4.6, 256 * 2 ** 13
CLOSEST = 256 * 2 ** DEEPEST


def _way(a, b) -> list[tuple[float, float]]:
    """The shortest way over the globe between two pins, on the square map. A step over the date
    line goes on past the edge, so the line stays one."""
    lat1, lon1, lat2, lon2 = (math.radians(v) for v in (a.lat, a.lon, b.lat, b.lon))
    d = 2 * math.asin(min(1.0, math.sqrt(math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)))
    if d < 1e-5 or math.pi - d < 1e-5:
        return [globe.forward(a.lat, a.lon), globe.forward(b.lat, b.lon)]
    out: list[tuple[float, float]] = []
    for step in range(41):
        f = step / 40
        p, q = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
        x = p * math.cos(lat1) * math.cos(lon1) + q * math.cos(lat2) * math.cos(lon2)
        y = p * math.cos(lat1) * math.sin(lon1) + q * math.cos(lat2) * math.sin(lon2)
        z = p * math.sin(lat1) + q * math.sin(lat2)
        point = globe.forward(math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x)))
        if out:
            point = (point[0] - round(point[0] - out[-1][0]), point[1])
        out.append(point)
    return out


def _together(xs: list[float]) -> float:
    """Where to cut the round world open so that these fall closest together: Auckland and Anchorage
    are neighbours over the Pacific, not at two ends of a map."""
    ring = sorted({x % 1.0 for x in xs})
    gaps = [((ring[(i + 1) % len(ring)] - x) % 1.0 or 1.0, ring[(i + 1) % len(ring)]) for i, x in enumerate(ring)]
    widest = max(gap for gap, _ in gaps)
    usual = ring[0] + 1.0 - ring[-1] if len(ring) > 1 else 1.0
    return 0.0 if widest - usual < 0.02 else max(gaps)[1]


class MapPinView(SceneContent):
    by_line = False

    in_place = True

    def __init__(self, data, tokens, severity: str = "info") -> None:
        super().__init__(data, tokens, severity)
        self._moved = False                    # the person chose this view
        self._drag: Optional[QPointF] = None
        self._ground: Optional[QPixmap] = None
        self._ground_of: tuple = ()
        self._cx, self._cy, self._wide = 0.5, 0.5, ALONE
        self._ways: list = []
        self._at: dict[str, tuple[float, float]] = {}      # each pin on the square map
        self.plot = QRectF()
        streets().arrived.connect(self._came)

    def _came(self) -> None:
        self._ground = None
        self.update()

    def set_data(self, data, severity: str) -> None:
        if data != self.data:
            self.data, self._moved = data, False
        self.severity = severity
        self.layout(self._area())
        self.update()

    def set_tokens(self, tokens) -> None:
        self._ground = None
        super().set_tokens(tokens)

    # -- the view ------------------------------------------------------------------------------------
    def layout(self, area: QRectF) -> None:
        self.plot = QRectF(area.left(), area.top(), area.width(), max(1.0, area.height() - FOOT))
        pins = {pin.id: pin for pin in self.data.pins}
        ways = [(route, _way(pins[route.from_pin], pins[route.to_pin])) for route in self.data.routes]
        at = {pin.id: globe.forward(pin.lat, pin.lon) for pin in self.data.pins}
        cut = _together([x for x, _ in at.values()] + [x for _, way in ways for x, _ in way])
        self._at = {name: (x if x >= cut else x + 1.0, y) for name, (x, y) in at.items()}
        self._ways = []
        for route, way in ways:
            shift = round(self._at[route.from_pin][0] - way[0][0])
            self._ways.append((route, [(x + shift, y) for x, y in way]))
        if not self._moved:
            self._fit()
        self._place()

    def _fit(self) -> None:
        boxes = []
        for pin in self.data.pins:
            x, y = self._at[pin.id]
            reach = (pin.radius_km or 0) / KM_AROUND / max(0.1, math.cos(math.radians(pin.lat)))
            boxes.append((x - reach, y - reach, x + reach, y + reach))
        boxes += [(x, y, x, y) for _, way in self._ways for x, y in way]
        left, top, right, bottom = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
        self._cx, self._cy = (left + right) / 2, (top + bottom) / 2
        room_x, room_y = max(40.0, self.plot.width() - 110), max(40.0, self.plot.height() - 56)
        alone = ALONE_STREETS if streets().on else ALONE
        self._wide = max(self.plot.width(), min(alone, room_x / max(right - left, 1e-9), room_y / max(bottom - top, 1e-9)))

    def _spot(self, x: float, y: float) -> QPointF:
        centre = self.plot.center()
        return QPointF(centre.x() + (x - self._cx) * self._wide, centre.y() + (y - self._cy) * self._wide)

    def _project(self, lat: float, lon: float) -> QPointF:
        return self._spot(*globe.forward(lat, lon))

    def _place(self) -> None:
        self.regions = {}
        for pin in self.data.pins:
            point = self._spot(*self._at[pin.id])
            self.regions[pin.id] = QRectF(point.x() - 9, point.y() - 9, 18, 18)

    def anchor_rect(self, key: str) -> Optional[QRectF]:
        return self.regions.get(key)

    # -- the hand -----------------------------------------------------------------------------------------
    def wheelEvent(self, event) -> None:
        # What is under the pointer stays under it.
        here, centre = event.position(), self.plot.center()
        x, y = self._cx + (here.x() - centre.x()) / self._wide, self._cy + (here.y() - centre.y()) / self._wide
        self._wide = max(self.plot.width(), min(CLOSEST if streets().on else CLOSEST / 64, self._wide * 1.35 ** (event.angleDelta().y() / 120)))
        self._cx, self._cy = x - (here.x() - centre.x()) / self._wide, y - (here.y() - centre.y()) / self._wide
        self._now_theirs()
        event.accept()

    def _now_theirs(self) -> None:
        self._moved = True
        self._cy = min(1.0, max(0.0, self._cy))
        self._place()
        self.update()

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._hit(event.position()) is None:
            self._drag = event.position()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            step, self._drag = event.position() - self._drag, event.position()
            self._cx, self._cy = self._cx - step.x() / self._wide, self._cy - step.y() / self._wide
            self._now_theirs()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def mouseDoubleClickEvent(self, event) -> None:
        self._moved = False
        self.layout(self._area())
        self.update()

    # -- drawing -------------------------------------------------------------------------------------------
    def _draw_ground(self) -> QPixmap:
        """Everything under the pins, kept as one picture until the view changes."""
        ratio, plot, tokens = self.devicePixelRatioF(), self.plot, self.tokens
        key = (self._cx, self._cy, self._wide, plot.width(), plot.height(), ratio, streets().on)
        if self._ground is not None and self._ground_of == key:
            return self._ground
        picture = QPixmap(max(1, round(plot.width() * ratio)), max(1, round(plot.height() * ratio)))
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(-plot.topLeft())
        left, top = self._cx - plot.width() / 2 / self._wide, self._cy - plot.height() / 2 / self._wide
        box = (left, top, left + plot.width() / self._wide, top + plot.height() / self._wide)
        covered = self._draw_streets(painter, box) if streets().on else False
        self._draw_grid(painter, box)
        if self._wide < 256 * 2 ** 9 or not covered:
            coasts, borders = globe.lines()
            for which, alpha, width in ((borders, 0.28, 0.8), (coasts, 0.75, 1.1)):
                path = QPainterPath()
                for shift in range(math.floor(box[0]), math.floor(box[2]) + 1):  # past the date line the world goes on
                    for line in globe.within(which, (box[0] - shift, box[1], box[2] - shift, box[3]), 1.2 / self._wide):
                        path.addPolygon(QPolygonF([self._spot(x + shift, y) for x, y in line]))
                painter.setPen(QPen(paint.color(tokens["accent"], alpha), width))
                painter.drawPath(path)
        painter.end()
        self._ground, self._ground_of = picture, key
        return picture

    def _draw_streets(self, painter: QPainter, box) -> bool:
        zoom = max(1, min(DEEPEST, round(math.log2(self._wide / 256))))
        size, whole = self._wide / 2 ** zoom, True
        first, last = math.floor(box[0] * 2 ** zoom), math.floor(box[2] * 2 ** zoom)
        dark, light = paint.color(self.tokens["panel"]).name(), paint.color(self.tokens["accent"]).name()
        for x in range(first, last + 1):
            for y in range(max(0, math.floor(box[1] * 2 ** zoom)), min(2 ** zoom - 1, math.floor(box[3] * 2 ** zoom)) + 1):
                tile = streets().tile(zoom, x, y, dark, light)
                if tile is None:
                    whole = False
                    continue
                at = self._spot(x / 2 ** zoom, y / 2 ** zoom)
                painter.setOpacity(0.85)
                painter.drawImage(QRectF(at.x(), at.y(), size + 0.5, size + 0.5), tile)
                painter.setOpacity(1.0)
        return whole

    def _draw_grid(self, painter: QPainter, box) -> None:
        plot, dim = self.plot, paint.color(self.tokens["text_dim"])
        (north, west), (south, east) = globe.back(box[0], max(0.0, box[1])), globe.back(box[2], min(1.0, box[3]))
        step = next((s for s in (0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 45) if (east - west) / s <= 5), 45)
        painter.setFont(paint.font(self.tokens, -3))
        for number in range(math.floor(south / step), math.ceil(north / step) + 1):
            lat = number * step
            y = self._project(lat, 0).y()
            painter.setPen(QPen(paint.color(self.tokens["grid"]), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(dim)
            paint.text(painter, QRectF(plot.left() + 3, y - 14, 70, 14), f"{abs(lat):g}°{'N' if lat >= 0 else 'S'}")
        for number in range(math.floor(west / step), math.ceil(east / step) + 1):
            lon = number * step
            x = self._spot((lon + 180) / 360, 0).x()
            painter.setPen(QPen(paint.color(self.tokens["grid"]), 1))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.setPen(dim)
            told = (lon + 180) % 360 - 180
            paint.text(painter, QRectF(x + 3, plot.bottom() - 14, 70, 14), f"{abs(told):g}°{'E' if told >= 0 else 'W'}")

    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens, plot = self.data, self.tokens, self.plot
        dim = paint.color(tokens["text_dim"])
        painter.save()
        painter.setClipRect(plot)
        painter.drawPixmap(plot.topLeft(), self._draw_ground())
        taken: list[QRectF] = [rect.adjusted(-1, -1, 1, 1) for rect in self.regions.values()]
        painter.setFont(paint.font(tokens, -2, bold=True))
        measure = painter.fontMetrics()

        def label(text: str, spots, tone) -> None:
            """Writes it at the first of these spots where nothing else is."""
            rect = next((r for r in spots if plot.contains(r) and not any(r.intersects(t) for t in taken)), None)
            if rect is None:    # nowhere is free: at least all of it can be read
                rect = QRectF(spots[0])
                rect.moveLeft(max(plot.left() + 2, min(rect.left(), plot.right() - rect.width() - 2)))
                rect.moveTop(max(plot.top() + 2, min(rect.top(), plot.bottom() - rect.height() - 2)))
            taken.append(rect)
            painter.fillRect(rect, paint.color(tokens["panel"], 0.72))
            painter.setPen(tone)
            paint.text(painter, rect, text, Qt.AlignmentFlag.AlignCenter)

        for route, way in self._ways:
            points = [self._spot(x, y) for x, y in way]
            shown = points[:max(2, int(len(points) * self.populate + 0.999))]
            lit = route.from_pin in self.marks and route.to_pin in self.marks or self.marks.get(route.to_pin)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(paint.color(tokens["accent"], 0.9 if lit else 0.6), 1.8 if lit else 1.3, Qt.PenStyle.DashLine))
            painter.drawPolyline(QPolygonF(shown))
            apart = points[0] - points[-1]
            if route.label and self.populate >= 1.0 and math.hypot(apart.x(), apart.y()) > 48:     # else the pins themselves are in its way
                wide, middle = measure.horizontalAdvance(route.label) + 8, points[len(points) // 2]
                label(route.label, [QRectF(points[i].x() - wide / 2, points[i].y() - 8, wide, 16) for i in (len(points) * n // 10 for n in (5, 3, 7, 4, 6, 2, 8))]
                      + [QRectF(middle.x() - wide / 2, middle.y() + dy, wide, 16) for dy in (-26, 10)], paint.color(tokens["accent"]))
        for pin in data.pins[:int(len(data.pins) * self.populate + 0.999)]:
            point = self._spot(*self._at[pin.id])
            tone = self.severity_color(pin.severity)
            if pin.radius_km:
                radius = pin.radius_km / KM_AROUND / max(0.1, math.cos(math.radians(pin.lat))) * self._wide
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
            wide = min(190.0, measure.horizontalAdvance(pin.label) + 8)
            label(pin.label, [QRectF(point.x() + 12, point.y() - 8, wide, 16), QRectF(point.x() - 12 - wide, point.y() - 8, wide, 16),
                              QRectF(point.x() - wide / 2, point.y() + 12, wide, 16), QRectF(point.x() - wide / 2, point.y() - 28, wide, 16)], paint.color(tokens["text"]))
        painter.restore()
        painter.setFont(paint.font(tokens, -2))
        painter.setPen(dim)
        right = 0.0
        if streets().on:
            right = painter.fontMetrics().horizontalAdvance(CREDIT) + 6
            paint.text(painter, QRectF(area.right() - right, area.bottom() - FOOT + 2, right, FOOT), CREDIT, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        focus = next((pin for pin in data.pins if pin.id == self._hover or pin.id in self.marks), None)
        foot = (f"{focus.label}  ·  {focus.lat:.4f}, {focus.lon:.4f}" + (f"  ·  {paint.fmt(focus.radius_km)} km" if focus.radius_km else "")
                if focus else (data.region or f"{len(data.pins)} location{'' if len(data.pins) == 1 else 's'}"))
        paint.text(painter, QRectF(area.left(), area.bottom() - FOOT + 2, area.width() - right - 8, FOOT), foot)
