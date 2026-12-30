"""Her windows moved by something other than the mouse: taken hold of, let go, thrown to the next screen, opened wide, folded.

Everything here is about windows of her own, through the scene manager that owns them. It presses nothing in them, and
cannot reach the window of another program.
"""

from __future__ import annotations

import math
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QGuiApplication

from ..spatial import rails
from ..spatial.layout import card_size, size_for
from ..spatial.widgets import BaseFrame
from ..spatial.widgets.base_frame import HEADER, PAD

REACH = 170                     # so far beside a window a hand in the air still means it, in pixels
WIDEST = 760                    # as wide as a card opens at most, and never more than this share of the screen: the middle stays free
SHARE = 0.42
DRAWN = ("map_pin", "image_canvas", "chart", "chart_diff")      # what shows more by being larger, not by being taller

Key = tuple[str, str]           # a storyline and one of its windows


def screens() -> list[QRect]:
    return [screen.availableGeometry() for screen in QGuiApplication.screens()]


def beyond(here: QRect, way: str, others: list[QRect]) -> Optional[QRect]:
    """The screen that lies next to this one on that side."""
    ahead = {"right": lambda s: s.left() >= here.right() - 40, "left": lambda s: s.right() <= here.left() + 40,
             "down": lambda s: s.top() >= here.bottom() - 40, "up": lambda s: s.bottom() <= here.top() + 40}[way]
    found = [screen for screen in others if screen != here and ahead(screen)]
    return min(found, key=lambda s: math.hypot(s.center().x() - here.center().x(), s.center().y() - here.center().y()), default=None)


class Carry:
    def __init__(self, manager: Any) -> None:
        self.manager = manager
        self.held: Optional[Key] = None
        self.last: Optional[Key] = None         # what was last handled
        self._from, self._hand = QPointF(), QPointF()
        self._was_by_hand = self._moved = False
        self.wide: set[Key] = set()             # what was opened wide

    # -- which one
    def frame(self, key: Optional[Key]) -> Optional[BaseFrame]:
        """The window as it is now: a newer version of a card can be another widget."""
        story = self.manager.stories.get(key[0]) if key else None
        if story is None or story.state != "open" or key[1] in story.closed or key[1] not in story.revealed:
            return None
        frame = story.frames.get(key[1])
        return frame if frame is not None and frame.isVisible() else None

    def windows(self) -> list[tuple[Key, BaseFrame]]:
        """Those that are up, the newest last."""
        keys = [(name, window.id) for name, story in sorted(self.manager.stories.items(), key=lambda one: one[1].opened) for window in story.scene.windows]
        return [(key, frame) for key in keys if (frame := self.frame(key)) is not None]

    def near(self, at: QPointF, reach: float = REACH) -> Optional[Key]:
        def away(frame: BaseFrame) -> float:
            box = frame.geometry()
            return math.hypot(max(box.left() - at.x(), 0, at.x() - box.right()), max(box.top() - at.y(), 0, at.y() - box.bottom()))
        found = [(away(frame), key) for key, frame in self.windows()]
        far, key = min(found, default=(reach + 1, None))
        return key if far <= reach else None

    def meant(self) -> Optional[Key]:
        """The one that is meant when nothing points at any: what the pointer is on, else what was handled last, else the newest."""
        there = [key for key, _ in self.windows()]
        under = next((key for key in there if key[1] in self.manager.stories[key[0]].under_pointer), None)
        return under or (self.last if self.last in there else None) or (there[-1] if there else None)

    def screen(self, key: Optional[Key] = None) -> QRect:
        """The screen a window stands on, or the one with the most of hers, or the one the pointer is on."""
        if key is not None and (frame := self.frame(key)) is not None:
            return self.manager._screen_for(QPointF(frame.geometry().center()))
        stands = [self.manager._screen_for(QPointF(frame.geometry().center())) for _, frame in self.windows()]
        return max(stands, key=stands.count) if stands else self.manager._screen_for(QPointF(self.manager._pointer()))

    # -- held
    def take(self, key: Key, at: QPointF) -> bool:
        frame = self.frame(key)
        if frame is None:
            return False
        self.manager.animator.cancel(f"{key[0]}/{key[1]}/place")
        self.held = self.last = key
        self._from, self._hand, self._was_by_hand, self._moved = QPointF(frame.pos()), QPointF(at), frame.by_hand, False
        frame.raise_()
        return True

    def move(self, at: QPointF) -> bool:
        frame = self.frame(self.held)
        if frame is None:                       # it went meanwhile
            self.held = None
            return False
        screen = self.screen(self.held)
        spot = self._from + at - self._hand
        x = min(max(spot.x(), screen.left()), screen.right() + 1 - frame.width())
        y = min(max(spot.y(), screen.top()), screen.bottom() + 1 - frame.height())
        frame.by_hand = self._moved = True
        frame.move(round(x), round(y))
        frame.moved.emit(frame.window_id)
        return True

    def let_go(self) -> str:
        """At the edge it takes its place in the column there, and says which. Anywhere else it stays where it was put, as with the mouse."""
        key, self.held = self.held, None
        frame = self.frame(key)
        if frame is None or not self._moved:
            return ""
        screen = self.screen(key)
        wide, middle = rails.width(screen.getRect()) + rails.EDGE, frame.geometry().center().x()
        side = "left" if middle < screen.left() + wide else "right" if middle > screen.right() - wide else ""
        if side:
            self._into(key, side)
        self.manager.tidy()
        return side

    def _into(self, key: Key, side: str) -> None:
        story = self.manager.stories[key[0]]
        story.sides[key[1]] = side
        if key not in self.wide:
            story.frames[key[1]].by_hand = False

    def throw(self, key: Optional[Key], way: str) -> str:
        """To the next screen on that side, with the rest of its storyline, or to the column at that edge. Says which: "screen", "edge" or nothing."""
        self.held = None
        frame = self.frame(key)
        if frame is None:
            return ""
        story, here = self.manager.stories[key[0]], self.screen(key)
        self.last = key
        there = beyond(here, way, screens())
        if there is not None and self.manager._screen_for(QPointF(there.center())) == there:
            story.anchor = QPointF(there.center())      # its windows belong together: their lines would run across both screens
            for window_id, each in story.frames.items():
                each.by_hand = False
                self.wide.discard((key[0], window_id))
                story.sides[window_id] = {"right": "left", "left": "right"}.get(way, story.sides.get(window_id, "right"))
            self.manager.tidy(free=True)
            return "screen"
        if way in ("left", "right"):
            self.wide.discard(key)
            self._into(key, way)
            self.manager.tidy(free=True)
            return "edge"
        self.held, self._moved = key, True
        self.let_go()
        return ""

    # -- opened wide, and folded
    def widen(self, key: Optional[Key]) -> bool:
        """All it holds, as far as there is room beside the middle. The others in its column roll up where they must."""
        frame = self.frame(key)
        if frame is None:
            return False
        self.last = key
        self.wide = {one for one in self.wide if self.frame(one) is not None}
        if frame.rolled:                        # first what it says at all
            self.manager.unroll(*key)
            return True
        if key in self.wide:
            return False
        screen, before = self.screen(key), QRect(frame.geometry())
        most = min(WIDEST, round(screen.width() * SHARE))
        data = frame.spec.data()
        natural = card_size(frame.spec.component, data) or size_for(frame.spec.component, len(frame.content.regions))
        wide = min(most, max(before.width(), natural[0], round(1.5 * before.width()) if frame.spec.component in DRAWN else 0))
        side = [other for other, _ in self.windows() if other != key and self._beside(other, before)]
        tallest = max(before.height(), screen.height() - 2 * rails.EDGE - len(side) * (rails.TITLE + rails.GAP))
        tall = max(before.height(), round(wide * 0.72) + HEADER if frame.spec.component in DRAWN else natural[1])
        frame.content.setGeometry(1, HEADER, wide - 2, min(tall, tallest) - HEADER - 1)     # laid out once at the new width, to see how much is left over
        frame.content.layout(frame.content._area())
        over = frame.content.reach() if hasattr(frame.content, "reach") else max((rect.bottom() for rect in frame.content.regions.values()), default=0) + PAD - frame.content.height()
        tall = min(tallest, tall + max(0, round(over)))
        if (wide, tall) == (before.width(), before.height()):
            frame.place(before)
            return False
        x = before.right() + 1 - wide if before.center().x() > screen.center().x() else before.left()
        rect = QRect(x, min(before.top(), screen.bottom() + 1 - rails.EDGE - tall), wide, tall)
        self.wide.add(key)
        self._go(key, frame, before, rect)
        return True

    def _beside(self, key: Key, box: QRect) -> bool:
        other = self.frame(key).geometry()
        return other.left() < box.right() and other.right() > box.left()

    def _go(self, key: Key, frame: BaseFrame, before: QRect, rect: QRect) -> None:
        frame.by_hand = True
        name = f"{key[0]}/{key[1]}/place"
        self.manager.animator.cancel(name)
        if not frame.rolled:
            frame.content.setGeometry(1, HEADER, rect.width() - 2, rect.height() - HEADER - 1)
        frame.setGeometry(rect)                 # the others make way for where it will be
        self.manager.tidy()
        if self.manager.motion:
            self.manager.animator.glide(name, frame, before, rect)

    def fold(self, key: Optional[Key]) -> bool:
        """What was opened wide is as it was; and once more, only its title is left. A click on that opens it."""
        frame = self.frame(key)
        if frame is None or frame.rolled:
            return False
        self.last = key
        if key in self.wide:
            self.wide.discard(key)
            frame.by_hand = False
            self.manager.tidy(free=True)
            return True
        before = QRect(frame.geometry())
        frame.roll(True)
        self._go(key, frame, before, QRect(before.left(), before.top(), before.width(), rails.TITLE))
        return True
