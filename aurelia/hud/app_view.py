"""How a small app looks (``aurelia.mind.apps``): its figures on top, where they stay in sight, then what can be set, then
its charts, tables and maps. Drawn by the HUD's own widgets; what moves under the hand is worked out anew at once.

The person's hand is all that moves it. Nothing is sent anywhere: the figures are worked out here.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import QLocale, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QDoubleValidator, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from ..mind.apps import Input, Running, Shown
from ..mind.formula import FormulaError
from ..spatial.schema import PAYLOADS
from ..spatial.widgets import VIEWS, paint
from ..spatial.widgets.base_frame import HEADER, SceneContent
from ..spatial.widgets.card import CardContent
from ..spatial.widgets.form import _rgba, _Select

SLIDER, EDITOR, GAP, TITLE = 36, 42, 7, 18
TALL = {"chart": 160, "table": 240, "map_pin": 160}
TALLEST = 760               # what holds more is scrolled
SOON_MS, TYPED_MS = 16, 350
CHIPS = 4                   # so many choices stand side by side; more go into a list


class AppView(CardContent):
    """``source`` gives the app as it stands (it may be made anew while its window is up); ``touched`` is told of the person's hand."""

    by_line = False             # its parts each arrive in their own way

    def __init__(self, source: Callable[[], Running], tokens: dict[str, Any], touched: Callable[[], None] = lambda: None) -> None:
        super().__init__(None, tokens)
        self.source, self.touched = source, touched
        self.live = source()
        self.pane = QWidget(self)
        self.pane.setMouseTracking(True)
        self.editors: dict[str, QWidget] = {}
        self.parts: list[tuple[Shown, SceneContent]] = []       # the outputs under the inputs, each with the view that draws it
        self.figures: Optional[SceneContent] = None
        self.troubles: dict[int, str] = {}
        self.spans: dict[str, QRectF] = {}          # each input, in the part that scrolls
        self.chips: dict[tuple[str, int], QRectF] = {}
        self._drag, self._hot = "", ""
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self.work_out)
        self.takes_keyboard = any(one.kind in ("text", "number") for one in self.live.app.inputs)
        self._make()

    # -- its parts ------------------------------------------------------------------------------------------
    def _make(self) -> None:
        for piece in [*self.editors.values(), *(view for _, view in self.parts), *([self.figures] if self.figures else [])]:
            piece.hide()
            piece.deleteLater()
        self.editors, self.parts, self.figures, self.troubles = {}, [], None, {}
        for one in self.live.app.inputs:
            stands = self.live.at[one.id]
            if one.kind == "choice" and len(one.options) > CHIPS:
                box = _Select(self.pane)
                box.addItems([name for name, _ in one.options])
                box.setCurrentIndex(max(0, next((n for n, (_, value) in enumerate(one.options) if value == stands), 0)))
                box.currentIndexChanged.connect(lambda n, one=one: self.put(one.id, one.options[n][1]))
                self.editors[one.id] = box
            elif one.kind in ("text", "number"):
                line = QLineEdit("" if isinstance(stands, FormulaError) else _written(stands), self.pane)
                line.setMaxLength(80 if one.kind == "text" else 20)
                if one.kind == "number":
                    check = QDoubleValidator(line)
                    check.setLocale(QLocale.c())
                    check.setNotation(QDoubleValidator.Notation.StandardNotation)
                    line.setValidator(check)
                line.textEdited.connect(lambda text, one=one: self.put(one.id, text, TYPED_MS if one.kind == "text" else SOON_MS))
                self.editors[one.id] = line
        self._style()
        for shown in self.live.results():
            if shown.component == "stats":
                self.figures = self._view(shown, self)
            else:
                self.parts.append((shown, self._view(shown, self.pane)))
                self._fill(len(self.parts) - 1, shown)
        for piece in (*self.editors.values(), *([self.figures] if self.figures else [])):
            piece.show()

    def _view(self, shown: Shown, parent: QWidget) -> SceneContent:
        blank = {"stats": {"items": [{"label": "-", "value": "-"}]}, "chart": {"kind": "line", "series": [{"name": "-", "points": [[0, 0], [1, 1]]}]},
                 "table": {"columns": ["-"], "rows": []}, "map_pin": {"pins": [{"id": "p", "label": "-", "lat": 0, "lon": 0}]}}[shown.component]
        view = VIEWS[shown.component](PAYLOADS[shown.component].model_validate(shown.payload or blank), self.tokens)
        view.counts_on = False                          # under a hand the figure is right at once, not a moment later
        view._area = lambda: QRectF(view.rect())        # it stands inside a window that keeps the margin already
        view.setParent(parent)
        return view

    def _style(self) -> None:
        tokens = self.tokens
        box = (f"background: {_rgba(tokens['backing'], 0.85)}; color: {_rgba(tokens['text'])}; border: 1px solid {_rgba(tokens['text_dim'], 0.55)};"
               f" border-radius: {min(4, int(tokens.get('radius', 0)))}px; padding: 1px 6px; selection-background-color: {_rgba(tokens['accent'], 0.45)}; selection-color: {_rgba(tokens['text'])};")
        self.pane.setStyleSheet(f"QLineEdit, QComboBox {{ {box} }} QLineEdit:focus, QComboBox:focus {{ border: 1px solid {_rgba(tokens['accent'])}; }}"
                                f" QComboBox::drop-down {{ border: none; width: 18px; }} QComboBox QAbstractItemView {{ background: {_rgba(tokens['backing'])}; color: {_rgba(tokens['text'])};"
                                f" selection-background-color: {_rgba(tokens['accent'], 0.45)}; border: 1px solid {_rgba(tokens['text_dim'], 0.55)}; }}")
        for editor in self.editors.values():
            editor.setFont(paint.font(tokens, -1))
            if isinstance(editor, _Select):
                editor.tone = paint.color(tokens["text_dim"])

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self._style()
        for view in (*(view for _, view in self.parts), *([self.figures] if self.figures else [])):
            view.set_tokens(tokens)
        super().set_tokens(tokens)

    def set_data(self, data: Any, severity: str) -> None:
        """Its scene changed: the app itself may be another one now."""
        fresh = self.source()
        if fresh is not self.live:
            self.live = fresh
            self._make()
            self.layout(self._area())
        else:
            self.renew()

    def renew(self) -> None:
        """What was set by word shows in its editor too."""
        for one in self.live.app.inputs:
            editor, stands = self.editors.get(one.id), self.live.at[one.id]
            if isinstance(editor, QLineEdit) and not editor.hasFocus():
                editor.setText("" if isinstance(stands, FormulaError) else _written(stands))
            elif isinstance(editor, _Select):
                editor.blockSignals(True)
                editor.setCurrentIndex(next((n for n, (_, value) in enumerate(one.options) if value == stands), 0))
                editor.blockSignals(False)
        self.work_out()

    def close_answers(self) -> None:
        """Brought back from the dock it goes on working: nobody waits for an answer from it."""

    def set_populate(self, amount: float) -> None:
        super().set_populate(amount)
        for view in (*(view for _, view in self.parts), *([self.figures] if self.figures else [])):
            view.set_populate(amount)

    # -- working ----------------------------------------------------------------------------------------------
    def put(self, name: str, value: Any, soon: int = SOON_MS) -> None:
        """An input is set by hand. What follows from it is worked out once for all that happens within a frame or two."""
        self.live.set(name, value)
        self.touched()
        if soon != SOON_MS or not self._soon.isActive():
            self._soon.start(soon)
        self.update()

    def work_out(self) -> None:
        self._soon.stop()
        rest = 0
        for shown in self.live.results():
            if shown.component == "stats":
                self.figures.set_data(PAYLOADS["stats"].model_validate(shown.payload), "info")
            else:
                self._fill(rest, shown)
                rest += 1
        if self._tall_figures(self._area().width()) != self._head:
            self.layout(self._area())
        self.update()

    def _fill(self, n: int, shown: Shown) -> None:
        before, view = self.parts[n]
        trouble = shown.trouble
        if shown.payload is not None and (shown.payload != before.payload or n in self.troubles):
            try:
                data = PAYLOADS[shown.component].model_validate(shown.payload)
                trouble = (data.rules() if hasattr(data, "rules") else None) or ""
                if not trouble:
                    view.set_data(data, "info")
            except ValueError:
                trouble = "This cannot be drawn."
        self.parts[n] = (shown, view)
        self.troubles.pop(n, None)
        if trouble:
            self.troubles[n] = trouble
        view.setVisible(not trouble)

    # -- layout --------------------------------------------------------------------------------------------------
    _head = 0.0

    def _tall_figures(self, width: float) -> float:
        if self.figures is None:
            return 0.0
        items = self.figures.data.items
        across = 1 if width < 250 or len(items) == 1 else 2 if width < 500 or len(items) in (2, 4) else 3
        each = 58 + (16 if any(item.note for item in items) else 0)
        return min(-(-len(items) // across) * (each + 8), 2 * (each + 8) + each / 2)        # more than two rows of them scroll by themselves

    @staticmethod
    def _wide(one: Input) -> bool:
        """Whether it takes the whole width. The rest stand two to a line."""
        return one.kind == "slider" or one.kind == "choice" and len(one.options) <= CHIPS and sum(len(name) for name, _ in one.options) > 14

    def _measure(self, width: float) -> tuple[dict[str, QRectF], list[QRectF], float]:
        """Where everything stands in the part that scrolls, and how tall that is."""
        spans, y, half = {}, 0.0, False
        for one in self.live.app.inputs:
            tall = SLIDER if one.kind == "slider" else EDITOR
            if self._wide(one):
                y += (EDITOR + GAP) if half else 0
                half = False
                spans[one.id] = QRectF(0, y, width, tall)
                y += tall + GAP
            else:
                each = (width - 12) / 2
                spans[one.id] = QRectF(each + 12 if half else 0, y, each, tall)
                y += tall + GAP if half else 0
                half = not half
        y += (EDITOR + GAP) if half else 0
        parts = []
        for shown, _ in self.parts:
            tall = TALL[shown.component]
            if shown.component == "table" and shown.payload:
                tall = min(TALL["table"], 46 + 24 * len(shown.payload["rows"]))
            parts.append(QRectF(0, y, width, TITLE + tall))
            y += TITLE + tall + GAP
        if self.live.app.note:
            y += 14 * len(paint.wrap(paint.metrics(self.tokens, -3), self.live.app.note, width, 3)) + 2
        return spans, parts, y

    def wanted_height(self, wide: int) -> int:
        """How tall its window wants to be in a column so wide."""
        width = wide - 2 - 20
        return round(min(TALLEST, HEADER + 17 + self._tall_figures(width) + self._measure(width - 8)[2]))

    def layout(self, area: QRectF) -> None:
        self._head = self._tall_figures(area.width())
        if self.figures is not None:
            self.figures.setGeometry(QRectF(area.left(), area.top(), area.width(), max(0.0, self._head - 6)).toRect())
        view = QRectF(area.left(), area.top() + self._head, area.width(), max(0.0, area.height() - self._head))
        self.spans, self.places, extent = self._measure(area.width() - 8)
        self.pane.setGeometry(view.toRect())
        self.finish(view, {"app": QRectF(0, 0, 1, 1)}, extent)
        self.after_scroll()

    def after_scroll(self) -> None:
        for name, editor in self.editors.items():
            rect = self.spans[name]
            editor.setGeometry(int(rect.left()), int(rect.top() + 16 - self.scroll), int(rect.width()), EDITOR - 16)
        for (_, view), rect in zip(self.parts, self.places):
            view.setGeometry(int(rect.left()), int(rect.top() + TITLE - self.scroll), int(rect.width()), int(rect.height() - TITLE))

    # -- the hand --------------------------------------------------------------------------------------------------
    def _inside(self, position: QPointF) -> QPointF:
        return QPointF(position.x() - self.view.left(), position.y() - self.view.top() + self.scroll)

    def _under(self, position: QPointF) -> Optional[Input]:
        if not self.view.contains(position):
            return None
        at = self._inside(position)
        return next((one for one in self.live.app.inputs if self.spans[one.id].contains(at)), None)

    def _track(self, name: str) -> QRectF:
        rect = self.spans[name]
        return QRectF(rect.left() + 7, rect.top() + 19, rect.width() - 14, 14)

    def _slide(self, x: float) -> None:
        one, track = self.live.input(self._drag), self._track(self._drag)
        value = one.at((x - track.left()) / track.width())
        if value != self.live.at[one.id]:
            self.put(one.id, value)

    def mousePressEvent(self, event) -> None:
        one = self._under(event.position())
        if one is None or event.button() != Qt.MouseButton.LeftButton:
            return
        at = self._inside(event.position())
        if one.kind == "slider" and at.y() > self.spans[one.id].top() + 12:
            self._drag = one.id
            self._slide(at.x())
        elif one.kind == "switch":
            self.put(one.id, not self.live.at[one.id])
        elif one.kind == "choice":
            chosen = next((n for (name, n), rect in self.chips.items() if name == one.id and rect.contains(at)), None)
            if chosen is not None:
                self.put(one.id, one.options[chosen][1])

    def mouseMoveEvent(self, event) -> None:
        if self._drag and event.buttons() & Qt.MouseButton.LeftButton:
            self._slide(self._inside(event.position()).x())
            return
        one = self._under(event.position())
        hot = one.id if one is not None else ""
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._drag = ""
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        one = self._under(event.position())
        if one is not None and one.kind == "slider" and self._inside(event.position()).y() <= self.spans[one.id].top() + 14:
            self.put(one.id, one.value)             # on its name: back to where it stood at first
        else:
            self.mousePressEvent(event)

    def wheelEvent(self, event) -> None:
        if self.reach() <= 0:
            event.ignore()
            return
        self.scroll_to(self.scroll - event.angleDelta().y() / 120.0 * 54)
        event.accept()

    def leaveEvent(self, event) -> None:
        self._hot = ""
        self.update()

    # -- drawing ------------------------------------------------------------------------------------------------------
    def draw(self, painter: QPainter, area: QRectF) -> None:
        tokens = self.tokens
        dim, bright, accent = paint.color(tokens["text_dim"]), paint.color(tokens["text"]), paint.color(tokens["accent"])
        self.begin_view(painter)
        self.chips = {}
        for one in self.live.app.inputs:
            rect = self.spans[one.id]
            stands = self.live.at[one.id]
            hot = one.id in (self._hot, self._drag)
            painter.setFont(paint.font(tokens, -2))
            painter.setPen(bright if hot else dim)
            label = one.label + (f" ({one.unit})" if one.unit and one.kind != "slider" else "")
            if one.kind == "slider":
                told = one.said(stands)
                painter.setFont(paint.font(tokens, -1, bold=True))
                wide = painter.fontMetrics().horizontalAdvance(told) + 4
                painter.setPen(bright)
                paint.text(painter, QRectF(rect.right() - wide, rect.top(), wide, 16), told, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                painter.setFont(paint.font(tokens, -2))
                painter.setPen(bright if hot else dim)
                paint.text(painter, QRectF(rect.left(), rect.top(), rect.width() - wide - 6, 16), label)
                track = self._track(one.id)
                y, x = track.center().y(), track.left() + track.width() * one.along(stands)
                painter.setPen(QPen(paint.color(tokens["text_dim"], 0.4), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(track.left(), y), QPointF(track.right(), y))
                painter.setPen(QPen(accent, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(track.left(), y), QPointF(x, y))
                painter.setBrush(accent if hot else paint.color(tokens["backing"]))
                painter.drawEllipse(QPointF(x, y), 6 if hot else 5, 6 if hot else 5)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                continue
            paint.text(painter, QRectF(rect.left(), rect.top(), rect.width(), 15), label)
            line = QRectF(rect.left(), rect.top() + 16, rect.width(), EDITOR - 17)
            if one.kind == "switch":
                box = QRectF(line.left() + 1, line.center().y() - 8, 34, 16)
                painter.setPen(QPen(accent if stands else dim, 1.4))
                painter.setBrush(paint.color(tokens["accent"], 0.30 if stands else 0.0))
                painter.drawRoundedRect(box, 8, 8)
                painter.setBrush(accent if stands else dim)
                painter.drawEllipse(QPointF(box.right() - 8 if stands else box.left() + 8, box.center().y()), 4.5, 4.5)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(bright)
                painter.setFont(paint.font(tokens, -1))
                paint.text(painter, QRectF(box.right() + 8, line.top(), line.width() - 44, line.height()), "yes" if stands else "no")
            elif one.kind == "choice" and one.id not in self.editors:
                each = (line.width() - 4 * (len(one.options) - 1)) / len(one.options)
                for n, (name, value) in enumerate(one.options):
                    chip = QRectF(line.left() + n * (each + 4), line.top(), each, line.height() - 1)
                    self.chips[(one.id, n)] = chip
                    chosen = value == stands
                    painter.fillRect(chip, paint.color(tokens["accent"], 0.28 if chosen else 0.06))
                    painter.setPen(QPen(accent if chosen else paint.color(tokens["text_dim"], 0.5), 1.4 if chosen else 1))
                    painter.drawRect(chip)
                    painter.setFont(paint.font(tokens, -1, bold=chosen))
                    painter.setPen(bright if chosen else dim)
                    paint.text(painter, chip.adjusted(3, 0, -3, 0), name, Qt.AlignmentFlag.AlignCenter)
        for n, ((shown, _), rect) in enumerate(zip(self.parts, self.places)):
            painter.setFont(paint.font(tokens, -2, bold=True))
            painter.setPen(dim)
            paint.text(painter, QRectF(rect.left(), rect.top(), rect.width(), TITLE - 2), shown.title.upper())
            if n in self.troubles:
                painter.setFont(paint.font(tokens, -1))
                paint.lines(painter, rect.left(), rect.top() + TITLE + 8, rect.width(), paint.wrap(paint.metrics(tokens, -1), self.troubles[n], rect.width(), 4), 17)
        if self.live.app.note:
            painter.setFont(paint.font(tokens, -3))
            painter.setPen(dim)
            rows = paint.wrap(paint.metrics(tokens, -3), self.live.app.note, self.view.width() - 8, 3)
            paint.lines(painter, 0, self.extent - 14 * len(rows), self.view.width() - 8, rows, 14)
        self.end_view(painter)


def _written(value: Any) -> str:
    """A figure in an editor: as it is typed, with no commas."""
    return f"{value:.12g}" if isinstance(value, float) else str(value)
