"""Everything on the screen, marked at once.

A line runs down the screen, and whatever it passes gets its brackets: buttons, links and fields with a
number to go to them by, text and shapes without. It lets every click through and goes by itself.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..reticle import space
from ..reticle.window import glass, keep_out_of_captures
from ..sense.snap import Target
from ..spatial.comfort import no_full_screen_app
from ..spatial.widgets import paint

STAYS_MS, DOWN_MS = 12_000, 700
USED = ("control", "link", "field")     # what gets a number
COUNTS = (("control", "control"), ("link", "link"), ("field", "field"), ("image", "picture"), ("word", "word"), ("line", "piece of text"), ("shape", "shape"))


def in_words(targets: list[Target]) -> str:
    """How much of what there is."""
    if not targets:
        return "I see nothing I can name on this screen."
    counted = [(sum(t.kind == kind for t in targets), word) for kind, word in COUNTS]
    parts = [f"{n} {word if n == 1 else word.replace('piece', 'pieces') if word.startswith('piece') else word + 's'}" for n, word in counted if n]
    windows = len({(t.pid, t.window) for t in targets})
    said = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    return f"I see {said}, in {windows} window{'s' if windows != 1 else ''}." + (" Say a number, and I lock on to it." if any(t.kind in USED for t in targets) else "")


class _Sheet(QWidget):
    def __init__(self, tokens: dict[str, Any], place, things: list[tuple[int, str, QRectF]]) -> None:
        super().__init__()
        glass(self)
        self.setGeometry(place.adjusted(0, 0, 0, -2))       # never quite a whole screen: a HUD is no full-screen app
        self.tokens, self.things, self.down = tokens, things, 1.0

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        tones = {"control": self.tokens["accent"], "field": self.tokens["severity"]["warning"], "link": self.tokens["link"]["same"]}
        y, small = self.down * self.height(), paint.metrics(self.tokens, -2, bold=True)
        painter.setFont(paint.font(self.tokens, -2, bold=True))
        for number, kind, rect in self.things:
            if rect.top() > y:
                continue
            tone = paint.color(tones.get(kind, self.tokens["accent"]), 1.0 if number else 0.4)
            paint.brackets(painter, rect.adjusted(-2, -2, 2, 2), QPen(tone, 1.6 if number else 1.0), min(7, rect.height() / 3))
            if number:
                word = str(number)
                tag = QRectF(rect.left() - 3, rect.top() - 9, small.horizontalAdvance(word) + 8, small.height())
                tag.moveTop(max(0.0, tag.top()))
                painter.fillRect(tag, tone)
                painter.setPen(paint.color(self.tokens["backing"]))
                painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), word)
        if self.down < 1.0:
            glow = QLinearGradient(QPointF(0, y - 60), QPointF(0, y))
            glow.setColorAt(0, paint.color(self.tokens["accent"], 0.0))
            glow.setColorAt(1, paint.color(self.tokens["accent"], 0.3))
            painter.fillRect(QRectF(0, y - 60, self.width(), 60), glow)
            painter.fillRect(QRectF(0, y, self.width(), 2), paint.color(self.tokens["accent"]))
        painter.end()


class Sweep(QObject):
    def __init__(self, tokens: dict[str, Any], parent: QObject, changed: Callable[[], None]) -> None:
        super().__init__(parent)
        self.tokens, self.motion, self._changed = tokens, True, changed
        self.sheets: list[_Sheet] = []
        self.numbered: dict[int, Target] = {}
        self._line = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=DOWN_MS)
        self._line.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._line.valueChanged.connect(self._went)
        self._gone = QTimer(self, singleShot=True, interval=STAYS_MS)
        self._gone.timeout.connect(self.clear)

    @property
    def shown(self) -> bool:
        return bool(self.sheets)

    def show(self, targets: list[Target]) -> None:
        self.clear()
        # As they are read: line by line.
        used = sorted((t for t in targets if t.kind in USED), key=lambda t: (round(t.rect[1] / 24), t.rect[0]))
        self.numbered = {number: target for number, target in enumerate(used[:299], 1)}
        marked = [(number, t) for number, t in self.numbered.items()] + [(0, t) for t in targets if t.kind not in USED]
        for screen in QGuiApplication.screens():
            place, here = screen.geometry(), []
            for number, target in marked:
                rect = space.from_pixels(target.rect)
                if QRectF(place).contains(rect.center()):
                    here.append((number, target.kind, rect.translated(-place.left(), -place.top())))
            if here:
                sheet = _Sheet(self.tokens, place, here)
                sheet.down = 0.0 if self.motion else 1.0
                self.sheets.append(sheet)
        self._changed()                 # before it is drawn, so that no picture of the screen has it
        for sheet in self.sheets:
            no_full_screen_app(sheet)
            sheet.show()
            keep_out_of_captures(sheet)
        if self.motion and self.sheets:
            self._line.start()
        self._gone.start()

    def _went(self, value: float) -> None:
        for sheet in self.sheets:
            sheet.down = float(value)
            sheet.update()

    def clear(self) -> None:
        self._line.stop()
        self._gone.stop()
        if self.sheets:
            for sheet in self.sheets:
                sheet.hide()
                sheet.deleteLater()
            self.sheets = []
            self._changed()

    def boxes(self) -> list[tuple[int, int, int, int]]:
        return [space.rect_to_pixels(QRectF(sheet.geometry())) for sheet in self.sheets if not getattr(sheet, "kept_out", False)]


def named(targets: list[Target], words: str) -> Optional[Target]:
    """The one that is called this, or nearest to it."""
    wanted = words.lower().split()
    best, best_score = None, 0.0
    for target in targets:
        label = target.label.lower()
        hits = sum(word in label for word in wanted)
        if hits < max(1, len(wanted) - 1):
            continue
        score = hits / len(wanted) + (0.5 if label == words.lower() else 0) + (0.2 if target.kind in USED else 0) - min(len(label), 200) / 1000
        if score > best_score:
            best, best_score = target, score
    return best
