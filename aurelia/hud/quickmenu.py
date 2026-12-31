"""The quick menu: her name and version, one button that brings her up to date, and every setting.

The settings are those of the menu in the notification area, taken from it as it is, so that the two are always the same.
It stands at the right edge, never over the middle, and goes when one clicks elsewhere or presses Escape."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from ..spatial.widgets import paint

WIDE, TALLEST, BESIDE = 430, 760, 14
BUSY = ("checking", "downloading", "verifying", "installing")


class _Bar(QWidget):
    """The thin line under the button: how much of the download is here, or that she is at it."""

    def __init__(self, menu: "QuickMenu") -> None:
        super().__init__(menu)
        self.menu, self._at = menu, 0.0
        self.setFixedHeight(4)
        self._timer = QTimer(self, interval=50)
        self._timer.timeout.connect(self._on)

    def _on(self) -> None:
        self._at = (self._at + 0.03) % 1.0
        self.update()

    def show_state(self, state: str) -> None:
        moving = state in BUSY and self.menu.isVisible()
        self._timer.start() if moving else self._timer.stop()
        self.update()

    @paint.safely
    def paintEvent(self, event) -> None:
        painter, updater, tokens = QPainter(self), self.menu.updater, self.menu.tokens
        painter.fillRect(self.rect(), paint.color(tokens["border"], 0.25))
        if updater is None or updater.state not in BUSY:
            return
        tone, wide = paint.color(tokens["accent"]), self.width()
        if updater.state == "downloading" and updater.part:
            painter.fillRect(QRectF(0, 0, wide * updater.part, self.height()), tone)
        else:
            painter.fillRect(QRectF((wide + 90) * self._at - 90, 0, 90, self.height()), tone)


class QuickMenu(QWidget):
    def __init__(self, tokens: dict[str, Any], menu: Optional[QMenu], updater: Any, version: str) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Aurelia: quick menu")
        self.tokens, self.menu, self.updater, self.version = tokens, menu, updater, version
        self._open = ""                 # the setting whose choices are unfolded
        self._gone = 0.0
        self._shown: Any = None
        self.on_close: Callable[[], None] = lambda: None
        whole = QVBoxLayout(self)
        whole.setContentsMargins(16, 14, 16, 14)
        whole.setSpacing(8)
        head = QHBoxLayout()
        self.name = QLabel("AURELIA")
        self.number = QLabel(f"v{version}")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setAccessibleName("Close the quick menu")
        close.clicked.connect(self.dismiss)
        head.addWidget(self.name)
        head.addWidget(self.number)
        head.addStretch(1)
        head.addWidget(close)
        whole.addLayout(head)
        self.update_button = QPushButton()
        self.update_button.setObjectName("update")
        self.update_button.clicked.connect(self._update)
        whole.addWidget(self.update_button)
        self.bar = _Bar(self)
        whole.addWidget(self.bar)
        self.about = QLabel()
        self.about.setObjectName("about")
        self.about.setWordWrap(True)
        whole.addWidget(self.about)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        whole.addWidget(self.area, 1)
        if updater is not None:
            updater.changed.connect(self.show_update)
        self._style()
        self.show_update()

    # -- how it looks
    def _style(self) -> None:
        t = self.tokens
        accent, words, faint, line = (paint.color(t[name]).name() for name in ("accent", "text", "text_dim", "border"))
        soft = paint.color(t["accent"], 0.16)
        glow = f"rgba({soft.red()},{soft.green()},{soft.blue()},40)"
        self.name.setFont(paint.font(t, 3, bold=True))
        self.number.setFont(paint.font(t, 0, bold=True))
        for piece in (self.update_button, self.about):
            piece.setFont(paint.font(t, 0 if piece is self.update_button else -2, bold=piece is self.update_button))
        self.setStyleSheet(
            f"QLabel {{ color: {words}; background: transparent; }} QLabel#about, QLabel#section {{ color: {faint}; }}"
            f"QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}"
            f"QPushButton {{ color: {words}; background: transparent; border: none; text-align: left; padding: 5px 8px; }}"
            f"QPushButton:hover, QPushButton:focus {{ background: {glow}; color: {accent}; outline: none; }} QPushButton:disabled {{ color: {faint}; }}"
            f"QPushButton#update {{ border: 1px solid {accent}; color: {accent}; text-align: center; padding: 9px; }} QPushButton#update:disabled {{ border-color: {line}; color: {words}; }}"
            f"QPushButton#close {{ padding: 2px 8px; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 6px; }} QScrollBar::handle:vertical {{ background: {line}; min-height: 30px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }")
        self.name.setStyleSheet(f"color: {accent}; letter-spacing: 3px;")

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self.tokens = tokens
        self._style()
        self.fill()
        self.update()

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = paint.shell(QRectF(self.rect()).adjusted(1, 1, -1, -1), self.tokens)
        painter.fillPath(outline, paint.color(self.tokens["backing"], 0.97))
        painter.setPen(QPen(paint.color(self.tokens["border"]), 1.6))
        painter.drawPath(outline)

    # -- up to date
    def _update(self) -> None:
        if self.updater is not None:
            self.updater.go()

    def show_update(self) -> None:
        updater = self.updater
        if updater is None:
            self.update_button.setText("Updates are off in this session")
            self.update_button.setEnabled(False)
            return self.about.hide()
        self.update_button.setText("Check for update" if updater.state == "blocked" else updater.words())       # why not stands below it
        self.update_button.setEnabled(updater.state not in BUSY)
        self.about.setText(updater.more())
        self.bar.show_state(updater.state)

    # -- the settings
    def fill(self) -> None:
        """The rows, made anew from the menu: each action, switch and choice of it."""
        now = (id(self.tokens), self._open, self._state(self.menu))
        if now == self._shown:
            return
        self._shown = now
        at = self.area.verticalScrollBar().value()
        inside = QWidget()
        rows = QVBoxLayout(inside)
        rows.setContentsMargins(0, 0, 4, 0)
        rows.setSpacing(1)
        actions = [a for a in (self.menu.actions() if self.menu is not None else ()) if not a.isSeparator() and a.isVisible() and a.property("quick") is not False]
        for title, wanted in (("SWITCHES", [a for a in actions if a.isCheckable()]), ("CHOICES", [a for a in actions if a.menu() is not None]),
                              ("ACTIONS", [a for a in actions if not a.isCheckable() and a.menu() is None])):
            if not wanted:
                continue
            section = QLabel(title)
            section.setObjectName("section")
            section.setFont(paint.font(self.tokens, -2, bold=True))
            section.setContentsMargins(8, 8, 0, 2)
            rows.addWidget(section)
            for action in wanted:
                self._row(rows, action)
        rows.addStretch(1)
        self.area.setWidget(inside)
        QTimer.singleShot(0, self, lambda: self.area.verticalScrollBar().setValue(at))

    def _state(self, menu: Optional[QMenu]) -> list:
        return [(a.text(), a.isChecked(), a.isEnabled(), a.isVisible(), self._state(a.menu())) for a in (menu.actions() if menu is not None else ()) if a.property("quick") is not False]

    def _row(self, rows: QVBoxLayout, action: QAction, inner: bool = False) -> None:
        words, _, keys = action.text().replace("&", "").partition("\t")
        choices = action.menu()
        if choices is not None:
            chosen = next((a.text() for a in choices.actions() if a.isChecked() and a.actionGroup() is not None), "")
            mark, more = "▾" if self._open == words else "▸", chosen.partition(":")[0]
        else:
            mark, more = ("●" if action.isChecked() else "○") if action.isCheckable() else "·", keys
        row = QPushButton()
        row.setFont(paint.font(self.tokens, -1))
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)      # the row fits the menu, not the menu the row
        room = WIDE - 74 - (18 if inner else 0)
        short = words.partition(" (")[0].partition(": ")[0] if choices is None and not inner else words      # the whole of it is in the tip
        line = f"{mark}  {short}" + (f"   {more}" if more else "")
        row.setText(row.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, room))
        row.setToolTip(words + (f": {more}" if more else ""))
        row.setAccessibleName(words + (", on" if action.isCheckable() and action.isChecked() else ", off" if action.isCheckable() else ""))
        row.setEnabled(action.isEnabled())
        if inner:
            row.setStyleSheet("padding-left: 26px;")
        row.clicked.connect(lambda: self._press(action, words))
        rows.addWidget(row)
        if choices is not None and self._open == words:
            for one in choices.actions():
                if not one.isSeparator():
                    self._row(rows, one, True)

    def _press(self, action: QAction, words: str) -> None:
        if action.menu() is not None:
            self._open = "" if self._open == words else words
        elif action.isCheckable():
            action.trigger()
        else:
            self.dismiss()              # it does something elsewhere on the screen
            QTimer.singleShot(0, action.trigger)
            return
        QTimer.singleShot(0, self, self.fill)       # not while its own button is being pressed

    # -- up and away
    def toggle(self) -> None:
        if self.isVisible():
            self.dismiss()
        elif time.monotonic() - self._gone > 0.25:      # the click that would open it has just closed it
            self.open()

    def open(self, at: Optional[QPoint] = None) -> None:
        screen = (QGuiApplication.screenAt(at) if at is not None else None) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry()
        self._open = ""
        self.fill()
        tall = min(TALLEST, room.height() - 2 * BESIDE)
        wide = min(WIDE, room.width() - 2 * BESIDE)
        self.setFixedWidth(wide)            # whatever its rows would like: a wider font is no reason to stick out of the screen
        self.setGeometry(room.right() - wide - BESIDE, room.top() + BESIDE, wide, tall)
        self.show()
        self.raise_()
        self.activateWindow()
        self.update_button.setFocus()
        self.show_update()

    def dismiss(self) -> None:
        if self.isVisible():
            self._gone = time.monotonic()
            self.hide()
            self.bar.show_state("")
            self.on_close()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isVisible() and not self.isActiveWindow():
            QTimer.singleShot(120, self, lambda: self.isActiveWindow() or self.dismiss())

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.focusNextPrevChild(event.key() == Qt.Key.Key_Down)
        else:
            super().keyPressEvent(event)
