"""Follows the things in a playing video, each in its own brackets, and stays on the one that is asked for.

Three hands work side by side: one takes pictures of the video and carries the brackets along, one looks what
is in it as often as the computer allows, and the window's own thread draws. None waits for another. The
finder is given at most half of the time of its few processor threads on a small computer: the video is what
one came to see.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..mind.tracks import Track, Tracker, meant
from ..reticle import space
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.comfort import no_full_screen_app
from ..spatial.widgets import paint

log = logging.getLogger("aurelia.follow")

#: Pictures a second, and the share of the time the finder may work, by profile.
PACE = {"lite": (8, 0.5), "balanced": (12, 0.65), "full": (20, 0.85)}
#: The video is taken no larger than this: a face as large as a hand is enough to see that it is a face.
WIDEST = 1280
#: So long nothing moves before she takes it for stopped and looks only now and then.
STILL_S = 2.0
PEOPLE = {"person"}
#: Of these the colour helps to tell one from another.
COLOURED = {"car", "truck", "bus", "motorcycle", "bicycle", "umbrella", "kite", "suitcase", "handbag", "backpack", "boat", "train", "airplane"}
REST_S = 1.5
#: Seen so often before it counts among those that came by.
STAYED = 6


class _Sheet(QWidget):
    """Brackets over the video. Every click goes through."""

    def __init__(self, tokens: dict[str, Any], area: QRectF) -> None:
        super().__init__()
        glass(self)
        self.setGeometry(area.toRect().adjusted(0, 0, 0, -2))       # never quite a whole screen: a HUD is no full-screen app
        self.tokens = tokens
        self.things: list[tuple[int, str, QRectF]] = []
        self.locked: Optional[int] = None
        self.note = ""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = paint.metrics(self.tokens, -2, bold=True)
        painter.setFont(paint.font(self.tokens, -2, bold=True))
        accent, amber = self.tokens["accent"], self.tokens["severity"]["warning"]
        for number, text, rect in self.things:
            mine = number == self.locked
            tone = paint.color(amber if mine else accent, 1.0 if mine or self.locked is None else 0.45)
            paint.brackets(painter, rect, QPen(paint.color(self.tokens["backing"], 0.8), 4.0 if mine else 3.0), min(16, rect.height() / 3))
            paint.brackets(painter, rect, QPen(tone, 2.4 if mine else 1.4), min(16, rect.height() / 3))
            words = f"{number} {text}" + (f"  {self.note}" if mine and self.note else "")
            tag = QRectF(rect.left(), rect.top() - small.height() - 3, small.horizontalAdvance(words) + 10, small.height() + 2)
            tag.moveLeft(max(0.0, min(tag.left(), self.width() - tag.width())))
            tag.moveTop(max(0.0, tag.top()))
            painter.fillRect(tag, paint.color(self.tokens["backing"], 0.85))
            painter.setPen(tone)
            painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), words)
        painter.end()


class Follower(QObject):
    """``find(picture)`` is the quick finder. ``study(track, pictures)`` is told of the one that was asked for."""

    _drawn = Signal(object)
    _over = Signal(int)
    met = Signal(object)                    # something came by, and stayed long enough to be sure of it

    def __init__(self, tokens: dict[str, Any], parent: QObject, *, find: Callable[[Any], list], study: Callable[[Track, list], None], profile: str = "balanced",
                 own: Callable[[], list] = list, valid: Callable[[], bool] = lambda: True, screen: Optional[Callable[[], Any]] = None,
                 name: Optional[Callable[[Any, str], tuple[str, int]]] = None, pointer: Optional[Callable[[], tuple[float, float, float]]] = None) -> None:
        super().__init__(parent)
        self.tokens, self._find, self._study, self._own, self._valid, self._screen = tokens, find, study, own, valid, screen
        self._name, self._pointer = name, pointer
        self._names: dict[int, tuple[str, int, float, int]] = {}     # number -> what it is, how sure, how large it was then, and how often it was looked at
        self._left_alone: Optional[int] = None                      # let go of on purpose: the pointer alone does not take it again
        self.rate, self.share = PACE.get(profile, PACE["balanced"])
        self.area: Optional[tuple[int, int, int, int]] = None
        self.tracker = Tracker()
        self.counted: Counter = Counter()                   # everything that came by, by its kind
        self.sheet: Optional[_Sheet] = None
        self._lock, self._fresh = threading.RLock(), threading.Condition()
        self._newest: Optional[tuple[float, Any, Any]] = None        # when, the picture for finding, the same as sharp as it is
        self._threads: list[threading.Thread] = []
        self._met: set[int] = set()
        self._run, self._scale = 0, 1.0
        self._wanted = ""
        self._asked_at: Optional[tuple[float, float]] = None
        self._shots_since = 0.0
        self._shots: list[tuple[float, Any]] = []           # the best views of the one asked for
        self._told_of: Optional[int] = None
        self._moved = 0.0
        self.looks, self.frames, self.began = 0, 0, 0.0
        self._drawn.connect(self._draw)
        self._over.connect(lambda run: self.stop() if run == self._run else None)

    @property
    def on(self) -> bool:
        return self.area is not None

    # -- begins and ends, on the window's thread
    def start(self, area: tuple[int, int, int, int]) -> None:
        if self.area == area:
            return
        self.stop()
        self.area, self.began, self._moved = area, time.monotonic(), time.monotonic()
        self.looks = self.frames = 0
        self.tracker, self.counted, self._newest, self._shots, self._told_of = Tracker(), Counter(), None, [], None
        self._met, self._names, self._left_alone = set(), {}, None
        self._scale = min(1.0, WIDEST / max(area[2], area[3], 1))
        self.sheet = _Sheet(self.tokens, space.from_pixels(area))
        no_full_screen_app(self.sheet)
        self.sheet.show()
        keep_out_of_captures(self.sheet)
        self._run += 1
        self._threads = [threading.Thread(target=self._watch, args=(self._run,), name="aurelia-follow", daemon=True), threading.Thread(target=self._seek, args=(self._run,), name="aurelia-find", daemon=True)]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._run += 1
        self.area, self._wanted = None, ""
        with self._fresh:
            self._fresh.notify_all()
        if self.sheet is not None:
            self.sheet.hide()
            self.sheet.deleteLater()
            self.sheet = None

    def close(self) -> None:
        """For good: waits for a look that is under way, which must not outlive the program."""
        self.stop()
        for thread in self._threads:
            thread.join(3.0)

    # -- one of them
    def lock(self, words: str, pointer: Optional[tuple[int, int]] = None) -> Optional[Track]:
        """Stays on "the white car". None when it is not to be seen yet: it is taken as soon as it comes by."""
        if not self.area:
            return None
        at = ((pointer[0] - self.area[0]) * self._scale, (pointer[1] - self.area[1]) * self._scale) if pointer else None
        with self._lock:
            track = meant(words, self.tracker.shown, self.area[2] * self._scale, at)
            self._wanted, self._asked_at = ("" if track else words), at
            if track:
                self._take(track)
        return track

    def unlock(self) -> None:
        with self._lock:
            self._left_alone = self.tracker.locked
            self.tracker.locked, self._wanted, self._told_of, self._shots = None, "", None, []
        if self.sheet:
            self.sheet.note = ""

    def _take(self, track: Track) -> None:
        self.tracker.locked, self._wanted, self._told_of, self._shots = track.number, "", None, []
        if self.sheet:
            self.sheet.note = "" if track.name.lower() in PEOPLE else "ANALYZING"

    @property
    def locked(self) -> Optional[Track]:
        return self.tracker.track(self.tracker.locked)

    def words(self, track: Track) -> str:
        """What its tag says: the colour of a thing and its name, the closer one where that is known."""
        kind = track.name.lower()
        if kind in PEOPLE:
            return kind
        name, chance, *_ = self._names.get(track.number, ("", 0))
        coloured = kind in COLOURED and track.colour
        return " ".join(filter(None, (track.colour if coloured else "", name if name and chance >= 50 else kind)))

    def called(self, note: str) -> None:
        """What it turned out to be, beside its number."""
        if self.sheet:
            self.sheet.note = note[:60]
            self.sheet.update()

    def summary(self) -> str:
        """What came by, in words."""
        parts = [f"{n} {name.lower() if n == 1 else {'Person': 'people', 'Bus': 'buses', 'Sheep': 'sheep'}.get(name, name.lower() + 's')}" for name, n in self.counted.most_common(6)]
        return "" if not parts else parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"

    # -- the work
    def _watch(self, run: int) -> None:
        """Takes pictures and carries the brackets along."""
        try:
            import cv2
            from ..sense.screen import Eyes
            screen = self._screen() if self._screen else Eyes(own=self._own)
            last, checked = None, 0.0
            while run == self._run and self.area:
                began = time.monotonic()
                if began - checked > 0.5:                   # another window came over it, or the page is gone
                    checked = began
                    if not self._valid():
                        self._over.emit(run)
                        return
                picture, _ = screen.grab(self.area)
                if picture.size == 0:
                    self._over.emit(run)
                    return
                full = picture
                if self._scale < 1:
                    picture = cv2.resize(picture, None, fx=self._scale, fy=self._scale, interpolation=cv2.INTER_AREA)
                picture = cv2.cvtColor(picture, cv2.COLOR_RGB2BGR)
                tiny = cv2.resize(picture, (48, 27), interpolation=cv2.INTER_AREA).astype("int16")
                if last is None or abs(tiny - last).mean() > 0.6:
                    self._moved = began
                last = tiny
                with self._lock:
                    self.tracker.next(picture, began)
                    self.frames += 1
                    shown = [(t.number, self.words(t), t.box) for t in self.tracker.shown]
                    locked = self.tracker.locked
                with self._fresh:
                    self._newest = (began, picture, full)
                    self._fresh.notify_all()
                self._drawn.emit((run, shown, locked))
                slow = 3.0 if began - self._moved > STILL_S else 1.0
                time.sleep(max(0.004, slow / self.rate - (time.monotonic() - began)))
        except Exception:
            log.exception("Following stopped")
            self._over.emit(run)

    def _seek(self, run: int) -> None:
        """Looks what is there, as often as it may."""
        seen_at = 0.0
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._newest is not None and self._newest[0] > seen_at, timeout=2.0)
                    if run != self._run or self._newest is None or self._newest[0] <= seen_at:
                        continue
                    seen_at, picture, full = self._newest
                began = time.monotonic()
                seen = self._find(picture)
                took = time.monotonic() - began
                with self._lock:
                    if run != self._run:
                        return
                    self.tracker.found(seen, seen_at)
                    self.looks += 1
                    for track in self.tracker.shown:
                        if track.hits >= STAYED and track.number not in self._met:     # a glimpse of something is not yet one that came by
                            self._met.add(track.number)
                            self.counted[track.name] += 1
                            self.met.emit(track)
                    if self._wanted and (track := meant(self._wanted, self.tracker.shown, picture.shape[1], self._asked_at)):
                        self._take(track)
                    if self.tracker.locked is None and not self._wanted and (under := self._pointed_at()):
                        self._take(under)
                    mine = self.locked
                    ready = self._keep_view(mine, seen, full) if mine else None
                if ready:
                    self._told_of = mine.number
                    threading.Thread(target=self._study, args=(mine, ready), name="aurelia-study", daemon=True).start()
                took += self._name_one(full, run)
                rest = took * (1 / self.share - 1) + (0.8 if began - self._moved > STILL_S else 0.0)
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run, timeout=rest)
        except Exception:
            log.exception("The finder stopped")
            self._over.emit(run)

    def _pointed_at(self) -> Optional[Track]:
        """The one the pointer has rested on, for a second and a half."""
        if self._pointer is None or self.area is None:
            return None
        x, y, since = self._pointer()
        if time.monotonic() - max(since, self.began + 1.0) < REST_S:
            return None
        x, y = (x - self.area[0]) * self._scale, (y - self.area[1]) * self._scale
        under = [t for t in self.tracker.shown if t.hits >= STAYED and t.number != self._left_alone and t.box[0] <= x <= t.box[0] + t.box[2] and t.box[1] <= y <= t.box[1] + t.box[3]]
        return min(under, key=lambda t: t.box[2] * t.box[3], default=None)

    def _name_one(self, full: Any, run: int) -> float:
        """A closer look at one of them that has no name of its own yet, or was much smaller when it got it. Returns how long it took."""
        if self._name is None:
            return 0.0
        with self._lock:
            waiting = [(t.number, t.name, t.box) for t in self.tracker.shown if t.hits >= STAYED and not t.lost and t.name.lower() not in PEOPLE
                       and min(t.box[2:]) >= 40 and (known := self._names.get(t.number, ("", 0, 0.0, 0)))[3] < 3 and t.box[2] * t.box[3] > 1.8 * known[2]]
        if not waiting:
            return 0.0
        number, kind, box = max(waiting, key=lambda one: one[2][2] * one[2][3])
        x, y, w, h = (v / self._scale for v in box)
        piece = full[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w), ::-1]
        if min(piece.shape[:2]) < 24:
            return 0.0
        began = time.monotonic()
        name, chance = self._name(piece.copy(), kind)
        if run == self._run:
            before = self._names.get(number, ("", 0, 0.0, 0))
            best = (name, chance) if chance >= before[1] else before[:2]
            self._names[number] = (*best, box[2] * box[3], before[3] + 1)
        return time.monotonic() - began

    def _keep_view(self, mine: Track, seen: list, picture: Any) -> Optional[list]:
        """The best views of it so far. Given once there are three of them, or after a second and a half."""
        if self._told_of == mine.number or mine.lost:
            return None
        height, width, up = picture.shape[0], picture.shape[1], 1 / self._scale
        near = max((one for one in seen if one.score >= 0.28), key=lambda one: _in_common(one.box, mine.box), default=None)
        if near is not None and _in_common(near.box, mine.box) > 0.6:
            x, y, w, h = (v * up for v in near.box)
            side = 0.08 * max(w, h)
            piece = picture[max(0, int(y - side)):min(height, int(y + h + side)), max(0, int(x - side)):min(width, int(x + w + side)), ::-1]
            if min(piece.shape[:2]) >= 24:
                whole = x > 2 and y > 2 and x + w < width - 2 and y + h < height - 2
                self._shots = sorted([*self._shots, (w * h * near.score * (1.0 if whole else 0.4), piece.copy())], key=lambda shot: -shot[0])[:3]
                self._shots_since = self._shots_since if len(self._shots) > 1 else time.monotonic()
        if self._shots and (len(self._shots) >= 3 or time.monotonic() - self._shots_since > 1.5):
            return [shot for _, shot in self._shots]
        return None

    def _draw(self, work: tuple) -> None:
        run, shown, locked = work
        if run != self._run or self.sheet is None or not self.area:
            return
        ratio = self.sheet.width() / max(1.0, self.area[2] * self._scale)
        self.sheet.things = [(number, text, QRectF(x * ratio, y * ratio, w * ratio, h * ratio)) for number, text, (x, y, w, h) in shown]
        self.sheet.locked = locked
        self.sheet.update()


def _in_common(a: tuple, b: tuple) -> float:
    from ..mind.tracks import shared
    return shared(a, b)
