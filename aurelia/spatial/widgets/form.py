"""Fields for the person to fill in. What they enter is reported to the app that asked.

This is the one window the person types into, so it is the one window that may take the
keyboard, and only once they click in a field. The boxes are plain-text editors: nothing typed
or shown in them is read as markup. A form that asks for a password, key or other secret never
gets this far; the contract refuses it.
"""

from __future__ import annotations

import math
from typing import Any, Optional

from PySide6.QtCore import QLocale, QPointF, QRectF, Qt
from PySide6.QtGui import QDoubleValidator, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QWidget

from ..schema import MAX_ACTION_PAYLOAD_CHARS, payload_chars
from . import paint
from .card import CardContent

LABEL = 16
BOX = 26
AREA = 62
TICK = 24
GAP = 9
BUTTON = 28
CAVEAT = "What you enter is reported to the app that asked. Do not enter passwords or keys."
MAX_LINE, MAX_AREA = 300, 2000


class _Select(QComboBox):
    tone = None

    def wheelEvent(self, event) -> None:
        event.ignore()  # the wheel scrolls the form; it does not change an answer the pointer happens to be over

    @paint.safely
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        # The mark that says this box opens a list, drawn here so it is there in every style.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.tone or self.palette().text().color(), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 13.0, self.height() / 2.0
        painter.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        painter.end()


class _Lines(QPlainTextEdit):
    def insertFromMimeData(self, source) -> None:
        self.insertPlainText(source.text())  # a paste is text, whatever else the clipboard offers


def _rgba(value: str, alpha: Optional[float] = None) -> str:
    tone = paint.color(value, alpha)
    return f"rgba({tone.red()},{tone.green()},{tone.blue()},{tone.alpha()})"


class FormView(CardContent):
    takes_keyboard = True

    def __init__(self, data, tokens, severity="info") -> None:
        super().__init__(data, tokens, severity)
        # The editors live in a pane the size of the scrolling part, so they are clipped to it.
        self.pane = QWidget(self)
        self.pane.setMouseTracking(True)
        self.editors: dict[str, QWidget] = {}
        self.ticks: dict[str, bool] = {}
        self.done: Optional[str] = None     # None, "sent" or "closed"
        self.problem = ""
        self._hot = False
        self._build()

    # -- the editors -------------------------------------------------------------------------
    def _build(self) -> None:
        for editor in self.editors.values():
            editor.hide()
            editor.deleteLater()
        self.editors, self.ticks, self.problem = {}, {}, ""
        for item in self.data.fields:
            value = item.value
            if item.kind == "checkbox":
                self.ticks[item.id] = value is True
                continue
            if item.kind == "select":
                editor: QWidget = _Select(self.pane)
                editor.addItems(list(item.options))
                editor.setCurrentIndex(item.options.index(value) if value in item.options else 0)
                editor.currentIndexChanged.connect(self._changed)
            elif item.kind == "textarea":
                editor = _Lines(self.pane)
                editor.setPlainText(value if isinstance(value, str) else "")
                editor.setPlaceholderText(item.placeholder)
                editor.setTabChangesFocus(True)
                # No scroll bars of the desktop's own inside a themed window; the wheel and the keys still move the text.
                editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                editor.textChanged.connect(lambda editor=editor: self._trim(editor))
            else:
                editor = QLineEdit(self.pane)
                editor.setMaxLength(MAX_LINE)
                editor.setPlaceholderText(item.placeholder)
                if item.kind == "number":
                    # Digits with a point, the same in every country: what is sent is a number, not a spelling of one.
                    validator = QDoubleValidator(editor)
                    validator.setLocale(QLocale.c())
                    validator.setNotation(QDoubleValidator.Notation.StandardNotation)
                    editor.setValidator(validator)
                    editor.setText("" if value in (None, "") else paint.fmt(value) if isinstance(value, float) and value.is_integer() else str(value))
                else:
                    editor.setText(value if isinstance(value, str) else "")
                editor.textChanged.connect(self._changed)
            self.editors[item.id] = editor
        self._style()

    def _trim(self, editor: QPlainTextEdit) -> None:
        text = editor.toPlainText()
        if len(text) > MAX_AREA:
            editor.blockSignals(True)
            editor.setPlainText(text[:MAX_AREA])
            editor.blockSignals(False)
        self._changed()

    def _changed(self, *_) -> None:
        self.problem = ""
        self.update()

    def _style(self) -> None:
        tokens = self.tokens
        box = (f"background: {_rgba(tokens['backing'], 0.85)}; color: {_rgba(tokens['text'])}; border: 1px solid {_rgba(tokens['text_dim'], 0.55)};"
               f" border-radius: {min(4, int(tokens.get('radius', 0)))}px; padding: 2px 6px;"
               f" selection-background-color: {_rgba(tokens['accent'], 0.45)}; selection-color: {_rgba(tokens['text'])};")
        focus = f"border: 1px solid {_rgba(tokens['accent'])};"
        sheet = (f"QLineEdit, QPlainTextEdit, QComboBox {{ {box} }} QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ {focus} }}"
                 f" QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{ color: {_rgba(tokens['text_dim'])}; }}"
                 f" QComboBox::drop-down {{ border: none; width: 18px; }}"
                 f" QComboBox QAbstractItemView {{ background: {_rgba(tokens['backing'])}; color: {_rgba(tokens['text'])};"
                 f" selection-background-color: {_rgba(tokens['accent'], 0.45)}; border: 1px solid {_rgba(tokens['text_dim'], 0.55)}; }}")
        self.pane.setStyleSheet(sheet)
        for editor in self.editors.values():
            editor.setFont(paint.font(tokens, -1))
            if isinstance(editor, _Select):
                editor.tone = paint.color(tokens["text_dim"])

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self._style()
        super().set_tokens(tokens)

    def fresh_data(self) -> None:
        # A newer version is a new form: what was typed into the old one is not carried into it.
        self.done = None
        self._build()

    def close_answers(self) -> None:
        self.done = self.done or "closed"
        self._lock()
        self.update()

    def _lock(self) -> None:
        for editor in self.editors.values():
            editor.setEnabled(False)

    # -- layout ------------------------------------------------------------------------------
    def layout(self, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        width = area.width() - 8
        self.intro = paint.wrap(paint.metrics(tokens, -1), data.intro, width, 4) if data.intro else []
        y = len(self.intro) * 17 + (6 if self.intro else 0)
        self.blocks = []
        spots = {}
        for item in data.fields:
            if item.kind == "checkbox":
                rect = QRectF(0, y, width, TICK)
            else:
                rect = QRectF(0, y, width, LABEL + (AREA if item.kind == "textarea" else BOX))
            self.blocks.append((item, rect))
            spots[item.id] = rect
            y = rect.bottom() + GAP
        self.caveat = paint.wrap(paint.metrics(tokens, -3), CAVEAT, area.width(), 3)
        foot = BUTTON + 8 + len(self.caveat) * 14
        self.send = QRectF(area.left(), area.bottom() - foot + 2, 130, BUTTON)
        view = QRectF(area.left(), area.top(), area.width(), max(0.0, area.height() - foot - 4))
        self.finish(view, spots, max(0.0, y - GAP))
        self.pane.setGeometry(view.toRect())
        self.after_scroll()

    def after_scroll(self) -> None:
        for item, rect in self.blocks:
            editor = self.editors.get(item.id)
            if editor is not None:
                editor.setGeometry(1, int(rect.top() + LABEL - self.scroll), int(rect.width() - 2), int(rect.height() - LABEL))

    # -- answering ---------------------------------------------------------------------------
    def values(self) -> dict[str, Any]:
        """What is in the fields now, as it would be sent."""
        out: dict[str, Any] = {}
        for item in self.data.fields:
            editor = self.editors.get(item.id)
            if item.kind == "checkbox":
                out[item.id] = self.ticks[item.id]
            elif item.kind == "select":
                out[item.id] = editor.currentText()
            elif item.kind == "textarea":
                out[item.id] = editor.toPlainText().replace("\r\n", "\n").replace("\r", "\n")
            elif item.kind == "number":
                text = editor.text().strip()
                try:
                    number = float(text) if text else None
                except ValueError:
                    number = None
                if number is None or not math.isfinite(number) or abs(number) > 1e18:
                    out[item.id] = ""  # empty, or not yet a number: said as empty, as Consilium's form does
                else:
                    out[item.id] = int(number) if number.is_integer() else number
            else:
                out[item.id] = editor.text()
        return out

    def missing(self) -> bool:
        values = self.values()
        return any(item.required and values[item.id] in ("", False) for item in self.data.fields)

    def submit(self) -> bool:
        """Reports what was entered, once. False when something required is still empty."""
        if self.done or self.missing():
            return False
        values = self.values()
        if payload_chars({"values": values}) > MAX_ACTION_PAYLOAD_CHARS:
            self.problem = "That is too long to send. Shorten an answer."
            self.update()
            return False
        self.done = "sent"
        self._lock()
        self.update()
        self.answer.emit("submit", {"values": values})
        return True

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        hot = self.send.contains(event.position())
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.done:
            return
        if self.send.contains(event.position()):
            self.submit()
            return
        key = self._hit(event.position())
        if key in self.ticks:
            self.ticks[key] = not self.ticks[key]
            self._changed()

    # -- drawing -----------------------------------------------------------------------------
    def draw(self, painter: QPainter, area: QRectF) -> None:
        data, tokens = self.data, self.tokens
        dim, bright, accent = paint.color(tokens["text_dim"]), paint.color(tokens["text"]), paint.color(tokens["accent"])
        self.begin_view(painter)
        if self.intro:
            painter.setFont(paint.font(tokens, -1))
            painter.setPen(paint.color(tokens["text"], 0.9))
            paint.lines(painter, 0, 0, self.view.width() - 8, self.intro, 17)
        for item, rect in self.blocks:
            if not self.visible(rect):
                continue
            self.highlight(painter, item.id, QRectF(rect.left(), rect.top(), rect.width(), LABEL if item.id in self.editors else rect.height()))
            label = item.label + (" *" if item.required else "")
            if item.kind == "checkbox":
                on = self.ticks[item.id]
                box = QRectF(2, rect.center().y() - 7, 14, 14)
                painter.setPen(QPen(accent if on else dim, 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(box)
                if on:
                    paint.state_mark(painter, box.center(), "done", accent, 4.2)
                painter.setFont(paint.font(tokens, -1))
                painter.setPen(dim if self.done else bright)
                paint.text(painter, QRectF(24, rect.top(), rect.width() - 26, TICK), label)
            else:
                painter.setFont(paint.font(tokens, -2))
                painter.setPen(dim)
                # A little in from the edge, so the brackets of a focus do not sit on the first letter.
                paint.text(painter, QRectF(7, rect.top(), rect.width() - 12, LABEL), label)
        self.end_view(painter)
        ready = not self.done and not self.missing()
        label = "Sent" if self.done == "sent" else (data.submit_label or "Send")
        paint.button(painter, self.send, label, tokens, accent, lit=self.done == "sent" or (ready and self._hot), spent=not ready and self.done != "sent")
        painter.setFont(paint.font(tokens, -3))
        painter.setPen(paint.color(tokens["severity"]["warning"]) if self.problem else dim)
        beside = (self.problem or ("Reported to the app that asked." if self.done == "sent" else "This form is closed." if self.done
                                   else "Fill in what is marked *." if not ready else ""))
        paint.text(painter, QRectF(self.send.right() + 10, self.send.top(), area.right() - self.send.right() - 10, BUTTON), beside)
        painter.setPen(dim)
        paint.lines(painter, area.left(), area.bottom() - len(self.caveat) * 14, area.width(), self.caveat, 14)
