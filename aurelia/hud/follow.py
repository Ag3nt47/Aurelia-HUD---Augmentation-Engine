"""Follows the things in a playing video, each in its own brackets, and stays on the one that is asked for.

Three hands work side by side: one takes pictures of the video and carries the brackets along, one looks what
is in it as often as the computer allows, and the window's own thread draws. None waits for another. The
finder is given at most half of the time of its few processor threads on a small computer: the video is what
one came to see.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections import Counter
from dataclasses import replace
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPainter, QPen, QPolygonF, QRegion
from PySide6.QtWidgets import QWidget

from .. import quiet
from ..mind.closer import EVERY_S
from ..mind.eyes import DOUBTED, LONG
from ..mind.finds import PLATE, Finds, describe, is_vehicle, plate_again, plate_among, plate_on, plate_view, same_plate
from ..mind.flight import FLIES, Flights, flies
from ..mind.nets import Seen
from . import targeting
from ..mind.tracks import fits, meant, Rounds, Track, Tracker
from ..reticle import space
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.comfort import no_full_screen_app
from ..spatial.widgets import paint

log = logging.getLogger("aurelia.follow")

#: Pictures a second, and the share of the time the finder may work, by profile.
PACE = {"lite": (8, 0.5), "balanced": (12, 0.65), "full": (20, 0.85)}
#: A ball crosses the picture in a second: so many are needed while one is about.
QUICK = {"lite": 14, "balanced": 18, "full": 24}
#: So long after a ball was last seen she still watches for one.
ABOUT_S = 12.0
#: The video is taken no larger than this: a face as large as a hand is enough to see that it is a face.
WIDEST = 1280
#: So long nothing moves before she takes it for stopped and looks only now and then.
STILL_S = 2.0
PEOPLE = {"person"}
#: Of these the colour helps to tell one from another.
COLOURED = {"car", "truck", "bus", "motorcycle", "bicycle", "umbrella", "kite", "suitcase", "handbag", "backpack", "boat", "train", "tram", "airplane"}
#: What a street is full of and nobody follows: left out as long as somebody or something that moves by itself is in sight.
SCENERY = {"chair", "dining table", "potted plant", "bench", "couch", "bottle", "wine glass", "cup", "bowl", "book", "vase", "clock", "handbag", "backpack", "tie", "umbrella",
           "television", "refrigerator", "fork", "knife", "spoon", "cell phone", "remote", "parking meter", "fire hydrant", "traffic light", "stop sign", "sink", "bed", "toilet", "oven", "microwave"}
GOES = {"person", "car", "truck", "bus", "motorcycle", "bicycle", "train", "tram", "airplane", "boat", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"}
REST_S = 1.5
#: Somebody walks on while the pointer goes along with them: it need not lie still, only stay on the same one for so long.
WITH_S = 0.9
#: So far the pointer has to go, in pixels, before it takes another one: who walks by under a pointer that lies still is not pointed at.
ONWARD_PX = 30
CHECK_S, MOST_CHECKS = 2.0, 5   # what a second look did not agree with gets another one after so long, and so many at most
#: So often the signs in it are read, and so long a count is kept once the video is out of sight.
READ_S, AGAIN_S = 4.0, 180.0
BEST_S = {False: 0.7, True: 1.4}         # so old the sharpest picture may be that is read; one seen beneath her windows is taken more seldom
LABELS_LATE_S = 0.5         # so late a picture may still show a label where it was: a busy computer puts on the screen what was drawn a while ago
BOXES_FIRST_S = 12.0        # so long the whole picture waits at most while there are boxes nobody has read
READ_EVERY = {"lite": 2.0, "balanced": 1.0, "full": 0.6}       # a street is read this often: a sign is gone in a few seconds
#: A number plate is carried along with the piece of the car around it, so many times its width and height: by itself it is too small to follow.
PLATE_ROOM = (2.5, 3.0)
#: A car is looked at for its plate from this width on, in pixels of the screen. A plate is about a sixth of a car's width, and of
#: plates under 40 pixels wide the plate finder found 3 of 22 in sharp photos, where it found 86 of 103 larger ones.
PLATE_FROM = 170
#: So sure a find is marked at once. Over four street videos all 8 such finds were plates; what was none (a tram's lamp, a label) came to 0.68.
PLATE_CLEAR = 0.75
#: A plate that is marked is looked at again this often, in seconds: what carries it between two looks follows whatever is in that place,
#: and would ride along on someone who walks by in front of the car. One that no look has seen for the second number is let go.
PLATE_CHECK_S, PLATE_UNSEEN_S = 1.5, 4.0
#: Between two looks a mark may become so much smaller or larger and no more, and it must still look this much like the plate it was put on.
PLATE_SIZES, PLATE_ALIKE = (0.6, 1.7), 0.4
#: A car on which three looks found no plate is looked at again when it has come a good deal nearer, or after so many seconds: a plate
#: that someone stood in front of shows again, and most cars in a street show none at all.
PLATE_REST_S = 5.0
#: A plate is read each time it is seen until it was read so well. It is shown from one good reading on, or from two that agree.
PLATE_READ, PLATE_GOOD, PLATE_TWICE = 0.97, 0.88, 0.6
#: In a street these are boxed by themselves, and signs. All else only when the pointer is on it or it was asked for.
FOCUS = {"car", "truck", "bus", "train", "tram", "van", "motorcycle", "airplane", "aeroplane", "helicopter", "boat"}
SAME_S = 9.0                    # one that is lost and found again this soon, where it would be by now, is the same one
REST = 0.25                     # of the time a picture took, this much is left to the video at least. Six pictures a second keep 200 of 316 people and cars boxed, four 171
GLIDE_S = 0.35                  # so far ahead a box is moved by its own speed until the next picture tells better
GLIDE_MS = {"lite": 50, "balanced": 33, "full": 16}      # so often it is moved
LABELS_S = 4.0                  # where her own words stood is known for so long: a picture is read a moment after it was taken, and they have moved on since
ALIKE = ({"boat", "gondola", "canoe", "ship", "ferry", "barge", "watercraft", "kayak"}, {"car", "van", "taxi", "truck", "bus", "land vehicle", "vehicle"},
         {"bicycle", "motorcycle"}, {"person", "man", "woman", "boy", "girl"})


def same_one(name: str, box: tuple, at: float, past: dict) -> bool:
    """Whether something that just came into the count was in it a moment ago under another number: of a kind with it,
    about as large, and about where that one would be by now."""
    kind = next((k for k in ALIKE if name.lower() in k), {name.lower()})
    x, y, w, h = box
    for was, (bx, by, bw, bh), (vx, vy), seen in past.values():
        gone = at - seen
        if not 0.0 <= gone <= SAME_S or was.lower() not in kind or not 0.4 <= (w * h) / max(1.0, bw * bh) <= 2.5:
            continue
        far = ((x + w / 2 - (bx + bw / 2 + vx * gone)) ** 2 + (y + h / 2 - (by + bh / 2 + vy * gone)) ** 2) ** 0.5
        if far <= 1.2 * max(w, h, bw, bh) + 30 * gone:
            return True
    return False


def moved_on(rect: QRectF, speed: tuple[float, float], since: float) -> QRectF:
    """Where something is by now that was there ``since`` seconds ago. The video goes on while a picture of it is worked out."""
    since = min(GLIDE_S, max(0.0, since))
    if abs(speed[0]) + abs(speed[1]) < 6.0:
        return QRectF(rect)
    return rect.translated(speed[0] * since, speed[1] * since)


class _Sheet(QWidget):
    """Brackets over the video. Every click goes through."""

    def __init__(self, tokens: dict[str, Any], area: QRectF) -> None:
        super().__init__()
        glass(self)
        self.setGeometry(area.toRect().adjusted(0, 0, 0, -2))       # never quite a whole screen: a HUD is no full-screen app
        self.tokens = tokens
        self.things: list[tuple[int, str, QRectF]] = []
        self.marks: list[tuple[str, str, str, QRectF, bool]] = []         # signs and number plates: key, kind, what stands beside it, where, whether she is on it
        self.boards: list[tuple[str, str, str, QRectF, bool]] = []       # every piece of lettering: key, how far she is with it, what it says, where, whether it is a plate
        self.motion = True
        self.locked: Optional[int] = None
        self.held: Optional[int] = None                     # the reticle itself is on this one, and draws it
        self.note = ""
        self.ball: Optional[dict[str, Any]] = None          # what flies: where it was when, how fast, the way it came and goes
        self.mark: Optional[_Mark] = None
        self._shown: tuple = ()
        self._places: dict[Any, tuple] = {}                 # of each that is drawn: how it looks and the room it takes, to paint only what changed
        self._placed: list[tuple] = []
        self._way = QRectF()
        self.tags: list[tuple[int, int, int, int]] = []       # where her own words stand under the signs, on the screen in pixels: they are not read as signs
        self.drawn: tuple[tuple[float, list], ...] = ()       # where all her words stood, over what she follows too, each time they were drawn lately. Replaced whole and never changed: the reader's thread looks at it

    def fly(self, ball: Optional[dict[str, Any]]) -> None:
        """Only its way is drawn on this large sheet, and only where that is. The brackets are a small window of their own."""
        self.ball = ball
        if ball is None:
            if self.mark is not None:
                self.mark.let_go()
            return
        if self.mark is None:
            self.mark = _Mark(self)
        self.mark.hold(ball)

    def renew(self) -> None:
        """Paints again what changed. A sheet over the whole screen is dear to paint, and a video goes on under it."""
        shown = ([(number, text, rect.toRect().getRect()) for number, text, rect in self.things], self.locked, self.held, self.note,
                 [(key, text, rect.toRect().getRect(), held) for key, _, text, rect, held in self.marks],
                 [(key, state, text, rect.toRect().getRect(), targeting.step(state, time.monotonic(), self.motion)) for key, state, text, rect, _ in self.boards])
        before, self._way = self._way, QRectF()
        if self.ball:
            points = QPolygonF([QPointF(*point) for point in [*self.ball["came"][-24:], *self.ball["goes"]]])
            self._way = points.boundingRect().adjusted(-4, -4, 4, 4)
        if shown != self._shown:
            self._shown = shown
            places, stale = self._rooms(), QRegion()
            for key in places.keys() | self._places.keys():
                was, now = self._places.get(key), places.get(key)
                if was != now:
                    for one in (was, now):
                        if one is not None:
                            stale += one[1]
            self._places = places
            self.update(stale + before.united(self._way).toAlignedRect())
        elif not (before.isNull() and self._way.isNull()):
            self.update(before.united(self._way).toAlignedRect())

    def _rooms(self) -> dict[Any, tuple]:
        """The room each one takes with its brackets and its words."""
        small = paint.metrics(self.tokens, -2, bold=True)
        out: dict[Any, tuple] = {}
        for number, text, rect in self.things:
            if number == self.held:
                continue
            mine = number == self.locked
            words = self._words(number, text)
            wide, high = small.horizontalAdvance(words) + 10, small.height() + 2
            tag = QRectF(max(0.0, min(rect.left(), self.width() - wide)), max(0.0, rect.top() - high - 1), wide, high)
            out[number] = ((words, mine, self.locked is None, rect.toRect().getRect()), rect.adjusted(-4, -4, 4, 4).united(tag.adjusted(-2, -2, 2, 2)).toAlignedRect())
        for key, kind, text, rect, held in self.marks:
            words = text if kind == PLATE or held else "≡"
            wide, high = small.horizontalAdvance(words) + 10, small.height() + 2
            tag = QRectF(max(0.0, min(rect.left() - 3, self.width() - wide)), min(rect.bottom() + 4, self.height() - high), wide, high)
            out[key] = ((words, held, rect.toRect().getRect()), rect.adjusted(-7, -7, 7, 7).united(tag.adjusted(-2, -2, 2, 2)).toAlignedRect())
        # Words that would stand on another's are left out, and the box is there all the same.
        self._placed = targeting.places(self.tokens, (self.width(), self.height()), self.boards, [])
        now = time.monotonic()
        for key, state, said, rect, tag, plate in self._placed:
            room = rect.adjusted(-8, -8, 8, 8)
            out[key] = ((state, said, rect.toRect().getRect(), tag.toRect().getRect() if tag is not None else None, targeting.step(state, now, self.motion)),
                        (room.united(tag.adjusted(-2, -2, 2, 2)) if tag is not None else room).toAlignedRect())
        return out

    def _words(self, number: int, text: str) -> str:
        return f"{number} {text}" + (f"  {self.note}" if self.note else "") if number == self.locked else str(number)     # what the others are stands in the list at the edge

    def close_all(self) -> None:
        if self.mark is not None:
            self.mark.let_go()
            self.mark.deleteLater()
            self.mark = None
        self.hide()
        self.deleteLater()

    def _paint_way(self, painter: QPainter) -> None:
        ball = self.ball
        assert ball is not None
        tone = self.tokens["severity"]["warning"] if ball["number"] == self.locked else self.tokens["accent"]
        way = [QPointF(*point) for point in ball["came"][-24:]]
        for n in range(1, len(way)):
            painter.setPen(QPen(paint.color(tone, 0.75 * n / len(way)), 2.0))
            painter.drawLine(way[n - 1], way[n])
        if ball["goes"]:
            painter.setPen(QPen(paint.color(tone, 0.7), 1.6, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF([ball["rect"].center(), *(QPointF(*point) for point in ball["goes"])]))

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = paint.metrics(self.tokens, -2, bold=True)
        painter.setFont(paint.font(self.tokens, -2, bold=True))
        accent, amber = self.tokens["accent"], self.tokens["severity"]["warning"]
        tags, over, corner = [], [], QPointF(self.geometry().topLeft())
        for number, text, rect in self.things:
            if number == self.held:
                continue
            mine = number == self.locked
            tone = paint.color(amber if mine else accent, 1.0 if mine or self.locked is None else 0.7)
            paint.brackets(painter, rect, QPen(paint.color(self.tokens["backing"], 0.8), 5.0 if mine else 4.0), min(20, rect.height() / 3))
            paint.brackets(painter, rect, QPen(tone, 3.0 if mine else 2.2), min(20, rect.height() / 3))
            words = self._words(number, text)
            tag = QRectF(rect.left(), rect.top() - small.height() - 3, small.horizontalAdvance(words) + 10, small.height() + 2)
            tag.moveLeft(max(0.0, min(tag.left(), self.width() - tag.width())))
            tag.moveTop(max(0.0, tag.top()))
            painter.fillRect(tag, paint.color(self.tokens["backing"], 0.85))
            painter.setPen(tone)
            painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), words)
            over.append(tag.translated(corner).adjusted(-2, -2, 2, 2))      # "25 white car  ANALYZING" is hers as much as what stands under a sign
        for key, kind, text, rect, held in self.marks:
            if kind == PLATE:                       # a light box round it, and what it says beside it
                painter.fillRect(rect, paint.color(amber, 0.22))
                painter.setPen(QPen(paint.color(self.tokens["backing"], 0.8), 3.0))
                painter.drawRect(rect)
                painter.setPen(QPen(paint.color(amber, 1.0), 1.4))
                painter.drawRect(rect)
            else:
                tone = paint.color(amber if held else accent, 1.0 if held else 0.8)
                paint.brackets(painter, rect.adjusted(-3, -3, 3, 3), QPen(paint.color(self.tokens["backing"], 0.8), 4.0 if held else 3.0), min(12, rect.height() / 2))
                paint.brackets(painter, rect.adjusted(-3, -3, 3, 3), QPen(tone, 2.6 if held else 1.8), min(12, rect.height() / 2))
            if kind == PLATE and text == "PLATE" and rect.width() < 40:
                continue                            # too small for a word beside it
            words = text if kind == PLATE or held else "≡"
            tag = QRectF(rect.left() - 3, rect.bottom() + 4, small.horizontalAdvance(words) + 10, small.height() + 2)
            tag.moveLeft(max(0.0, min(tag.left(), self.width() - tag.width())))
            tag.moveTop(min(tag.top(), self.height() - tag.height()))
            painter.fillRect(tag, paint.color(self.tokens["backing"], 0.85))
            painter.setPen(paint.color(amber if held or kind == PLATE else accent, 1.0))
            painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), words)
            tags.append(tag.translated(corner).adjusted(-2, -2, 2, 2))
        targeting.draw(painter, self.tokens, self._placed, time.monotonic(), self.motion)
        tags.extend(tag.translated(corner).adjusted(-2, -2, 2, 2) for _, _, _, _, tag, _ in self._placed if tag is not None)
        now, places, drawn = time.monotonic(), space.rects_to_pixels(tags + over), self.drawn       # in the screen's own pixels, as the picture that is read has them
        self.tags = places[:len(tags)]
        if not drawn or drawn[-1][1] != places:
            # The old ones come first. The last of them stays however old it is: there they stood until now.
            fresh = next((n for n, one in enumerate(drawn) if now - one[0] < LABELS_S), len(drawn))
            self.drawn = (*drawn[min(fresh, max(0, len(drawn) - 1)):], (now, places))
        if self.ball:
            self._paint_way(painter)
        painter.end()


def where_now(ball: dict[str, Any], now: float) -> QPointF:
    """The middle of what flies, by now: the video has gone on since the picture was taken."""
    since, middle = max(0.0, now - ball["at"] + 0.012), ball["rect"].center()
    goes, step = ball["goes"], ball.get("step", 0.08)
    if not goes:
        since = min(0.15, since)
        return middle + QPointF(ball["drift"][0] * since, ball["drift"][1] * since)
    way = [middle, *(QPointF(*point) for point in goes)]
    n, rest = divmod(min(since, step * (len(way) - 1.001)) / step, 1.0)
    return way[int(n)] + (way[int(n) + 1] - way[int(n)]) * rest


class _Mark(QWidget):
    """The brackets on what flies. Moving a small window costs next to nothing, so it keeps up with a ball."""

    def __init__(self, sheet: _Sheet) -> None:
        super().__init__()
        glass(self)
        self.sheet = sheet
        self.ball: Optional[dict[str, Any]] = None
        self._look: tuple = ()
        self._ring = 0.0
        self._clock = QTimer(self)
        self._clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock.setInterval(16)
        self._clock.timeout.connect(self.carry)

    def hold(self, ball: dict[str, Any]) -> None:
        self.ball = ball
        mine, tokens = ball["number"] == self.sheet.locked, self.sheet.tokens
        words = f"{ball['number']} {ball['name']}" + (f"  {self.sheet.note}" if mine and self.sheet.note else "")
        wish = max(26.0, 1.7 * ball["rect"].width())
        if not self._ring or abs(wish - self._ring) > 0.15 * self._ring:       # its size is measured anew each time, and trembles
            self._ring = wish
        look = (words, mine, round(self._ring))
        if look != self._look:
            self._look = look
            small = paint.metrics(tokens, -2, bold=True)
            side = round(self._ring) + 8
            self.resize(side + 6 + small.horizontalAdvance(words) + 10, side)
            self.update()
        self.carry()
        if not self.isVisible():
            self.show()
            keep_out_of_captures(self)
        self._clock.start()

    def let_go(self) -> None:
        self._clock.stop()
        self.ball, self._ring = None, 0.0
        self.hide()

    def carry(self) -> None:
        if self.ball is not None:
            at = where_now(self.ball, time.monotonic()) + QPointF(self.sheet.geometry().topLeft())
            half = (round(self._ring) + 8) / 2
            self.move(round(at.x() - half), round(at.y() - half))

    @paint.safely
    def paintEvent(self, event) -> None:
        words, mine, side = self._look
        tokens = self.sheet.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = paint.metrics(tokens, -2, bold=True)
        painter.setFont(paint.font(tokens, -2, bold=True))
        tone = paint.color(tokens["severity"]["warning"] if mine else tokens["accent"])
        ring = QRectF(4, 4, side, side)
        paint.brackets(painter, ring, QPen(paint.color(tokens["backing"], 0.8), 4.0), side / 4)
        paint.brackets(painter, ring, QPen(tone, 2.4 if mine else 1.6), side / 4)
        tag = QRectF(ring.right() + 6, 0, small.horizontalAdvance(words) + 10, small.height() + 2)
        painter.fillRect(tag, paint.color(tokens["backing"], 0.85))
        painter.setPen(tone)
        painter.drawText(tag, int(Qt.AlignmentFlag.AlignCenter), words)
        painter.end()


def _is_there_yet(box: tuple, then: Any, now: Any) -> bool:
    """Whether what was seen in one picture is still about there in a later one. A ball in the air is gone by then, and what is
    behind its old place is no ball."""
    import cv2
    x, y, w, h = (int(round(v)) for v in box)
    x, y = max(0, x), max(0, y)
    piece = then[y:y + h, x:x + w]
    left, top = max(0, x - w), max(0, y - h)
    there = now[top:y + 2 * h, left:x + 2 * w]
    if min(piece.shape[:2]) < 4 or then.shape != now.shape:
        return False
    return cv2.minMaxLoc(cv2.matchTemplate(there, piece, cv2.TM_CCOEFF_NORMED))[1] > 0.55


def _around(plate: tuple) -> tuple:
    """The piece of the car around a number plate, which is what is carried along."""
    x, y, w, h = plate
    return x - w * (PLATE_ROOM[0] - 1) / 2, y - h * (PLATE_ROOM[1] - 1) / 2, w * PLATE_ROOM[0], h * PLATE_ROOM[1]


def _within(piece: tuple) -> tuple:
    """The plate in the middle of that piece."""
    x, y, w, h = piece
    return x + w * (1 - 1 / PLATE_ROOM[0]) / 2, y + h * (1 - 1 / PLATE_ROOM[1]) / 2, w / PLATE_ROOM[0], h / PLATE_ROOM[1]


def _face(picture: Any, box: tuple, grey: int) -> Any:
    """What a plate looks like, small and in grey, to know the place by later: light and dark only, far too small to read. Nothing
    for one that is not all in the picture or is tiny."""
    import cv2
    x, y, w, h = (int(round(v)) for v in box)
    if x < 0 or y < 0 or w < 8 or h < 4 or x + w > picture.shape[1] or y + h > picture.shape[0]:
        return None
    return cv2.resize(cv2.cvtColor(picture[y:y + h, x:x + w], grey), (48, 16), interpolation=cv2.INTER_AREA)


def _still_alike(face: Any, picture: Any, box: tuple) -> bool:
    """Whether what is in the place of a mark in this picture, blue-green-red, still looks like the plate it was put on. True where that
    cannot be told: at the very edge of the picture."""
    import cv2
    import numpy as np
    x, y, w, h = box
    if float(face.std()) < 6.0:                 # nothing on it to know it by: then it is still as plain and as light or dark as it was
        now = _face(picture, box, cv2.COLOR_BGR2GRAY)
        return now is None or float(now.std()) < 24.0 and abs(float(now.mean()) - float(face.mean())) < 40.0
    left, top, right, bottom = max(0, int(x - 0.1 * w)), max(0, int(y - 0.25 * h)), min(picture.shape[1], int(x + 1.1 * w) + 1), min(picture.shape[0], int(y + 1.25 * h) + 1)
    if right - left < 8 or bottom - top < 4 or w < 4 or h < 2:
        return True
    there = cv2.resize(cv2.cvtColor(picture[top:bottom, left:right], cv2.COLOR_BGR2GRAY), None, fx=48 / w, fy=16 / h, interpolation=cv2.INTER_AREA)
    if there.shape[0] < 16 or there.shape[1] < 48:
        return True
    return float(np.nan_to_num(cv2.matchTemplate(there, face, cv2.TM_CCOEFF_NORMED), nan=0.0, posinf=0.0, neginf=0.0).max()) >= PLATE_ALIKE


def _beside(car: tuple, plate: tuple) -> tuple[float, float, float, float]:
    """How far the middle of a plate is from each edge of the box round its car: left, right, top, bottom."""
    across, down = plate[0] + plate[2] / 2, plate[1] + plate[3] / 2
    return across - car[0], car[0] + car[2] - across, down - car[1], car[1] + car[3] - down


def _on(box: tuple, point: tuple[float, float], more: float) -> bool:
    """Whether a point lies on a box, or no farther from it than that share of its width and height."""
    x, y, w, h = box
    return x - more * w <= point[0] <= x + (1 + more) * w and y - more * h <= point[1] <= y + (1 + more) * h


def sharpness(grey: Any) -> float:
    """How much fine detail is in a picture. Only for holding pictures of one street against each other."""
    import cv2
    return float(cv2.Laplacian(grey[::2], cv2.CV_16S).std())


class Follower(QObject):
    """``find(picture)`` is the quick finder. ``study(track, pictures)`` is told of the one that was asked for."""
    covered: Callable[[float, float], bool] = staticmethod(lambda x, y: False)      # whether a window of hers lies over that point
    passing: Optional[Callable[..., None]] = None       # told of every thing in each picture that is looked at: snapshots are kept of the vehicles

    _drawn = Signal(object)
    _over = Signal(int)
    held = Signal(object, object, str)      # its number, where it is on the desktop, and what to call it; or None where the pointer is on nothing that moves
    rested = Signal(object)                 # the pointer came to rest on this one, and she locked on to it
    playing = Signal(bool)                  # she follows a video now, or no more
    met = Signal(object)                    # something came by, and stayed long enough to be sure of it

    def __init__(self, tokens: dict[str, Any], parent: QObject, *, find: Callable[[Any], list], study: Callable[[Track, list], None], profile: str = "balanced",
                 own: Callable[[], list] = list, valid: Callable[[], bool] = lambda: True, screen: Optional[Callable[[], Any]] = None,
                 name: Optional[Callable[[Any, str, frozenset], tuple[str, int]]] = None, pointer: Optional[Callable[[], tuple[float, float, float]]] = None,
                 read: Optional[Callable[[Any], None]] = None, close: Optional[Callable[[Any], list]] = None,
                 check: Optional[Callable[[Any, str], Optional[bool]]] = None, lettering: Optional[Callable[[Any], list]] = None, plates: Optional[Callable[[Any], Optional[list]]] = None,
                 targets: Optional[Callable[["Follower"], "targeting.Targeting"]] = None) -> None:
        super().__init__(parent)
        self.tokens, self._find, self._study, self._own, self._valid, self._screen = tokens, find, study, own, valid, screen
        self._name, self._pointer, self._read = name, pointer, read
        self._check = check                     # whether a piece of the picture is a boat, say, or only rocks that look like one. None from it: nothing there can tell
        self._checked: dict[int, tuple[str, Optional[bool], int, float, float]] = {}      # number -> what was asked, what came of it, how often, when, and how large it was
        self._close = close                     # the thorough finder, for a piece of the picture at a time
        self._lettering = lettering             # where something is written on a piece of the picture, and not what
        self._plates = plates                   # where number plates are on a piece of the picture, and how sure. None from it: she has no plate finder
        self.targeting = targets(self) if targets is not None else None         # a box on every piece of lettering, from the moment it is seen
        self.motion = True
        self.finds = Finds()                    # the signs it goes by, carried from picture to picture
        self.plates: dict[int, tuple] = {}      # number of the car it was found on -> where a number plate is in the picture, carried along from each to the next. Never what it says
        # For each car: how many looks it has had since two last agreed on its plate, when the last one was, the one find that waits for a second look to agree (carried along too), and how wide the car was then.
        self._plate_seen: dict[int, tuple[int, float, Optional[tuple], float]] = {}
        # For each plate that is marked, as the last look saw it: what it looked like, where it was, and how far from the edges of its car's box (None where that was not known).
        self._plate_kept: dict[int, tuple[Any, tuple, Optional[tuple]]] = {}
        self.reads: Optional[Callable[[Any], tuple[str, float, str]]] = None     # what stands on a plate that was cut out, how well it was read, and its country
        self._plate_said: dict[int, dict[str, list[float]]] = {}        # of each car the readings of its plate and how good each was. In memory only, and gone with the video
        self.plate_views: dict[int, Any] = {}   # and the best piece of the picture with the plate on it
        self.plate_lands: dict[int, str] = {}
        self._plate_by: dict[int, int] = {}     # a car whose plate is marked already, found on the car beside it: its number -> that car's. Only as long as that mark is there
        self._grey: Any = None
        self.riding = True                      # whether the reticle takes hold of what moves
        self._kept: dict[tuple, tuple[Counter, float]] = {}         # what came by in a video, for when it is seen again
        self._names: dict[int, tuple[str, int, float, int]] = {}     # number -> what it is, how sure, how large it was then, and how often it was looked at
        self.refused: dict[int, set[str]] = {}                      # number -> what it was said not to be, for the rest of the video
        self.denied: set[int] = set()                               # looked at closely, and no vehicle at all: an awning, a market stall
        self._left_alone: Optional[int] = None                      # let go of on purpose: the pointer alone does not take it again
        self.profile = profile if profile in PACE else "balanced"
        self.flights = Flights()
        self.ball: Optional[Track] = None                   # what flies, one number for the whole video
        self._ball_at = 0.0                                 # when one was last seen or asked for
        self.rate, self.share = PACE.get(profile, PACE["balanced"])
        self.area: Optional[tuple[int, int, int, int]] = None
        self.tracker = Tracker()
        self.counted: Counter = Counter()                   # everything that came by, by its kind
        self._rounds, self._came = Rounds(), []             # whether the clip goes round, and when each was counted
        self.sheet: Optional[_Sheet] = None
        self._lock, self._fresh = threading.RLock(), threading.Condition()
        self._newest: Optional[tuple[float, Any, Any]] = None        # when, the picture for finding, the same as sharp as it is
        self._threads: list[threading.Thread] = []
        self._met: set[int] = set()
        self._trams: set[int] = set()                       # those that were counted anew as what they are
        self._last: dict[int, tuple] = {}                   # of each one that was counted: its name, box, speed and when it was last seen
        self._run, self._scale = 0, 1.0
        self._pid, self._beneath = 0, None                  # the program it plays in, and what tells whose window is where
        self._wanted = ""
        self._throws = ""                                   # the ball that was asked for: it goes out of the picture and comes back
        self._asked_at: Optional[tuple[float, float]] = None
        self._shots_since = 0.0
        self._shots: list[tuple[float, Any]] = []           # the best views of the one asked for
        self.to_read: Callable[[], int] = lambda: 0         # how many pictures of what went by wait to be read
        self.titled = ""                                    # "tram" where the page says that trams are what it shows
        self._best: Optional[tuple[bool, float, float, Any, Any]] = None      # the picture to read signs in: seen beneath her windows, how sharp, when, the picture, what stays hidden in it
        self.unseen: Any = None                             # of the picture that is read now: what is hidden in it, or None where that is not known
        self.keep: Optional[Callable[[Any, float, Any], None]] = None       # takes the sharpest picture of each moment, for a closer look later
        self._moment: Optional[tuple] = None                # how sharp, when, the picture, what stays hidden in it
        self._keeps: Optional[tuple] = None
        self._read_of = 0.0                                 # when the picture was taken that is read for signs now: her tags have moved on since
        self._told_of: Optional[int] = None
        self._by_pointer: Optional[int] = None              # taken because the pointer came to rest on it: it makes way when the pointer rests on another
        self._with: tuple[Optional[int], float] = (None, 0.0)       # who the pointer is on, and since when
        self._taken_at: Optional[tuple[int, float, float]] = None       # what the pointer took last, and where it was when it was last on that
        self._moved = 0.0
        self.looks, self.frames, self.began = 0, 0, 0.0
        self._boards_as: list[tuple] = []
        self._as_of, self._shown_as, self._marked_as = 0.0, [], []       # what the last picture showed, when, and which way each one goes
        self._glide = QTimer(self)
        self._glide.setTimerType(Qt.TimerType.PreciseTimer)
        self._glide.setInterval(GLIDE_MS.get(profile, 33))
        self._glide.timeout.connect(self._go_along)
        self._drawn.connect(self._draw)
        self._over.connect(lambda run: self.stop() if run == self._run else None)

    @property
    def run(self) -> int:
        """Another number for each video."""
        return self._run

    @property
    def wanted(self) -> str:
        """What was asked for and is not seen yet."""
        return self._wanted

    @property
    def on(self) -> bool:
        return self.area is not None

    @property
    def still(self) -> bool:
        """The video is halted: its picture has not changed for a while."""
        return self.on and time.monotonic() - self._moved > STILL_S

    @property
    def halted_since(self) -> Optional[float]:
        """Since when its picture has been the same, or None while it plays."""
        return self._moved if self.still else None

    # -- begins and ends, on the window's thread
    def start(self, area: tuple[int, int, int, int], pid: int = 0) -> None:
        if self.area == area:
            return
        self.stop()
        self._pid, self._beneath = pid, None
        self.area, self.began, self._moved = area, time.monotonic(), time.monotonic()
        self.looks = self.frames = 0
        self._best, self.unseen, self._read_of = None, None, 0.0
        self.tracker, self.counted, self._newest, self._shots, self._told_of = Tracker(), Counter(), None, [], None
        self._rounds, self._came = Rounds(), []
        self._met, self._trams, self._names, self.refused, self.denied, self._left_alone, self._last = set(), set(), {}, {}, set(), None, {}
        self._taken_at = None
        self.finds, self.plates, self._plate_seen, self._plate_kept, self._plate_by, self._grey = Finds(), {}, {}, {}, {}, None
        self._plate_said, self.plate_views, self.plate_lands = {}, {}, {}
        if (before := self._kept.get(area)) and time.monotonic() - before[1] < AGAIN_S:      # something lay over it for a while: it is the same video
            self.counted = before[0]
        self._checked = {}
        self.tracker.doubts = self._doubts
        self.tracker.keen = lambda name: bool(words := self._looked_for) and fits(words, name)
        self.flights, self.ball, self._ball_at, self._chasing = Flights(), None, 0.0, False
        self._scale = min(1.0, WIDEST / max(area[2], area[3], 1))
        self.sheet = _Sheet(self.tokens, space.from_pixels(area))
        self.sheet.motion = self.motion
        no_full_screen_app(self.sheet)
        self.sheet.show()
        keep_out_of_captures(self.sheet)
        self._run += 1
        quiet.turns.halted = lambda: self.still
        quiet.turns.beside_video(True)
        self.playing.emit(True)
        self._threads = [threading.Thread(target=self._watch, args=(self._run,), name="aurelia-follow", daemon=True), threading.Thread(target=self._seek, args=(self._run,), name="aurelia-find", daemon=True),
                         threading.Thread(target=self._read_on, args=(self._run,), name="aurelia-closer", daemon=True),
                         threading.Thread(target=self._signs_on, args=(self._run,), name="aurelia-signs", daemon=True)]
        self._moment = self._keeps = None
        if self.keep is not None:
            self._threads.append(threading.Thread(target=self._keep_on, args=(self._run,), name="aurelia-keeper", daemon=True))
        if self._plates is not None or self._lettering is not None:
            self._threads.append(threading.Thread(target=self._plates_on, args=(self._run,), name="aurelia-plates", daemon=True))
        if self.targeting is not None:
            self.targeting.begin()
            self._threads.extend(self.targeting.threads(self, self._run))
        for thread in self._threads:
            quiet.start(thread)

    def stop(self) -> None:
        self._run += 1
        if self.area is not None and self.counted:
            self._kept = {**{k: v for k, v in self._kept.items() if time.monotonic() - v[1] < AGAIN_S}, self.area: (self.counted, time.monotonic())}
        self._plate_said, self.plate_views, self.plate_lands = {}, {}, {}
        if self.area is not None:
            quiet.turns.beside_video(False)
            self.playing.emit(False)
        self._glide.stop()
        self.area, self._wanted, self._throws = None, "", ""
        with self._fresh:
            self._fresh.notify_all()
        if self.sheet is not None:
            if self.sheet.held is not None:
                self.held.emit(None, None, "")
            self.sheet.close_all()
            self.sheet = None

    def close(self) -> None:
        """For good: waits for a look that is under way, which must not outlive the program."""
        self.stop()
        for thread in self._threads:
            if thread.ident is not None:        # one that has not begun yet ends as soon as it does
                thread.join(3.0)

    # -- one of them
    def lock(self, words: str, pointer: Optional[tuple[int, int]] = None) -> Optional[Track]:
        """Stays on "the white car". None when it is not to be seen yet: it is taken as soon as it comes by."""
        if not self.area:
            return None
        at = ((pointer[0] - self.area[0]) * self._scale, (pointer[1] - self.area[1]) * self._scale) if pointer else None
        with self._lock:
            self._throws = words if flies(words) else ""
            if self._throws:
                self._ball_at = time.monotonic()
            track = self._meant(words, self.area[2] * self._scale, at)
            self._wanted, self._asked_at = ("" if track else words), at
            if track:
                self._take(track)
        return track

    def _meant(self, words: str, width: float, at: Optional[tuple[float, float]]) -> Optional[Track]:
        if flies(words) and self.ball and not self.ball.lost:
            return self.ball                                # a blurred frisbee is easily taken for a ball: there is one thing that flies
        return meant(words, [*self.tracker.shown, *([self.ball] if self.ball and not self.ball.lost else [])], width, at)

    def unlock(self) -> None:
        with self._lock:
            self._left_alone = self.tracker.locked
            self.tracker.locked, self._wanted, self._throws, self._told_of, self._shots = None, "", "", None, []
        if self.sheet:
            self.sheet.note = ""

    def handed_on(self, number: int) -> bool:
        """Whether the one locked on to was handed on to be looked at closely. Letting go of it forgets that."""
        return self._told_of == number

    def lets_go(self, number: int) -> None:
        """What the pointer rested on is done with. Resting on it once more takes it again."""
        with self._lock:
            if self.tracker.locked == number == self._by_pointer:
                self.tracker.locked, self._by_pointer, self._told_of, self._shots, self._with = None, None, None, [], (None, 0.0)
                if self.sheet:
                    self.sheet.note = ""

    def _makes_way(self, under: Track) -> bool:
        """Whether the one the pointer rested on before goes for this one: the pointer has left it, or it has left the picture."""
        if self._by_pointer is None or self.tracker.locked != self._by_pointer or under.number == self._by_pointer:
            return False
        held = self.locked
        return held is None or held.lost or not self._is_on(held)

    def _take(self, track: Track) -> None:
        self._by_pointer = None
        self.tracker.locked, self._wanted, self._told_of, self._shots = track.number, "", None, []
        if self.sheet:
            self.sheet.note = "" if track.name.lower() in PEOPLE else "ANALYZING"

    @property
    def locked(self) -> Optional[Track]:
        if self.ball and self.tracker.locked == self.ball.number:
            return self.ball
        return self.tracker.track(self.tracker.locked)

    def views(self) -> tuple[Any, list, Optional[Track]]:
        """The picture that plays now, as sharp as it is; the best views of the one locked on to; and that one."""
        import cv2
        with self._lock:
            held, mine, shots = self._newest, self.locked, [shot for _, shot in self._shots]
            if held is None:
                return None, [], mine
            picture = cv2.cvtColor(held[2], cv2.COLOR_RGB2BGR)
            if mine is not None and not shots:
                x, y, w, h = (round(v / self._scale) for v in mine.box)
                piece = picture[max(0, y):y + h, max(0, x):x + w]
                shots = [piece.copy()] if min(piece.shape[:2]) >= 24 else []
        return picture, shots, mine

    def cut(self, track: Track, most: int = 480) -> Any:
        """How this one looks in the picture that plays now, blue-green-red as her eyes want it and no larger than a window shows it.
        None while there is no picture of it. Only its piece is taken out of the picture: this is asked on the window's thread."""
        import cv2
        import numpy as np
        with self._lock:
            held = self._newest
            x, y, w, h = (v / self._scale for v in track.box)
        if held is None:
            return None
        side = 0.08 * max(w, h)
        piece = np.ascontiguousarray(held[2][max(0, int(y - side)):max(0, int(y + h + side)), max(0, int(x - side)):max(0, int(x + w + side)), ::-1])
        if min(piece.shape[:2]) < 24:
            return None
        small = most / max(piece.shape[:2])
        return cv2.resize(piece, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else piece

    def words(self, track: Track, closer: bool = True) -> str:
        """What its tag says: the colour of a thing and its name, the closer one where that is known. Without ``closer`` only what
        the follower saw itself: "grey car"."""
        kind = track.name.lower()
        if kind in PEOPLE:
            return kind
        name, chance, *_ = self._names.get(track.number, ("", 0)) if closer else ("", 0)
        if track is self.ball:
            return name if name and chance >= 50 else "ball" if kind == "sports ball" else kind
        coloured = kind in COLOURED and track.colour
        return " ".join(filter(None, (track.colour if coloured else "", name if name and chance >= 50 else kind)))

    def corrected(self, number: int, wrong: str, name: str, chance: int) -> None:
        """It is not what it was called. That holds as long as it is seen."""
        with self._lock:
            self.refused.setdefault(number, set()).add(wrong.lower())
            large = self._names.get(number, ("", 0, 0.0, 0))[2]
            self._names[number] = (name, max(chance, 50) if name else 0, max(large, 1e9 if name else 0.0), 3 if name else 0)

    def settled(self, number: int, name: str, chance: int) -> None:
        """What its best views together showed, looked at in peace: that goes before every quick look, and none comes after it. What was
        said of it by the person stays."""
        with self._lock:
            known = self._names.get(number, ("", 0, 0.0, 0))
            if name.lower() in self.refused.get(number, set()) or known[2] >= 1e9 and known[0]:
                return
            self._names[number] = (name, max(chance, 50), max(known[2], 1.0), 3)
            track = self.tracker.track(number)
            if name.lower() == "tram" and track is not None and number in self._met and number not in self._trams and self.counted[track.name] > 0:
                self._trams.add(number)             # it was counted as a bus or a train
                self.counted[track.name] -= 1
                self.counted["Tram"] += 1
                self.counted += Counter()           # none that is at nought

    def right(self, number: int, name: str, chance: int) -> None:
        with self._lock:
            self.refused.get(number, set()).discard(name.lower())
            self._names[number] = (name, max(chance, 50), 1e9, 3)

    def called(self, note: str) -> None:
        """What it turned out to be, beside its number."""
        if self.sheet:
            self.sheet.note = note[:60]
            self.sheet.update()

    def summary(self) -> str:
        """What came by, in words."""
        counted = self.counted or max(self._kept.values(), key=lambda kept: kept[1], default=(Counter(), 0.0))[0]
        parts = [f"{n} {name.lower() if n == 1 else {'Person': 'people', 'Bus': 'buses', 'Sheep': 'sheep'}.get(name, name.lower() + 's')}" for name, n in counted.most_common(6)]
        return "" if not parts else parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"

    # -- the work
    def _watch(self, run: int) -> None:
        """Takes pictures and carries the brackets along."""
        try:
            import cv2
            from ..sense.beneath import open_beneath
            from ..sense.screen import Eyes
            screen = self._screen() if self._screen else Eyes(self._own, open_beneath({os.getpid()}))
            self._beneath = getattr(screen, "_beneath", None)
            take = getattr(screen, "quick", lambda area, _: screen.grab(area))
            last, checked, told, before = None, 0.0, 0.0, None
            while run == self._run and self.area:
                began = time.monotonic()
                if began - checked > 0.5:                   # another window came over it, or the page is gone
                    checked = began
                    if not self._valid():
                        self._over.emit(run)
                        return
                picture, _ = take(self.area, 20.0 if self._watching(began) else 0.5)      # a careful one takes long enough to lose a ball
                taken = time.monotonic()
                if picture.size == 0:
                    self._over.emit(run)
                    return
                full = picture
                if self._scale < 1:
                    picture = cv2.resize(picture, None, fx=self._scale, fy=self._scale, interpolation=cv2.INTER_AREA)
                picture = cv2.cvtColor(picture, cv2.COLOR_RGB2BGR)
                tiny = cv2.resize(picture, (48, 27), interpolation=cv2.INTER_AREA).astype("int16")
                # A slow walk changes little from one picture to the next: it is also held against the picture of half a second ago.
                if last is None or abs(tiny - last).mean() > 0.6 or before is not None and began - before[0] >= 0.5 and abs(tiny - before[1]).mean() > 0.6:
                    self._moved = began
                if before is None or began - before[0] >= 0.5:
                    before = (began, tiny)
                last = tiny
                if self._rounds.next(tiny, began):
                    self._uncount(self._rounds.began)
                with self._lock:
                    on_ball = self.ball is not None and self.tracker.locked == self.ball.number
                    self.tracker.next(picture, began)
                    self._carry_plates(picture)
                    if on_ball:
                        self.tracker.locked = self.ball.number      # another scene, but the ball is what was asked for
                    self.frames += 1
                    ball = self._fly(picture, began)
                    shown = [(t.number, self.words(t), t.box, t.speed) for t in self.tracker.shown if self._boxed(t)]
                    self._grey = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)
                    self.finds.next(self._grey, began)
                    marks = [(one.key, one.kind, describe(one), one.box, one.held, one.speed) for one in self.finds.shown]
                    marks += [(f"plate{number}", PLATE, self.plate_text(number) or "PLATE", box, False, next((t.speed for t in self.tracker.tracks if t.number == number), (0.0, 0.0))) for number, box in self.plates.items()]
                    locked = self.tracker.locked
                boards: list = []
                if self.targeting is not None:
                    self.targeting.targets.next(self._grey, began)
                    boards = self.targeting.shown()
                    # One box for one thing: the plate's own, and the one of the sign she has taken hold of, stand for what is written there.
                    firm = [box for _, kind, _, box, held, _ in marks if kind == PLATE or held]
                    boards = [one for one in boards if not any(_inside(one[3], box) for box in firm)]
                    marks = [one for one in marks if one[1] == PLATE or one[4]]
                hidden = getattr(screen, "unseen", None) if self._beneath is not None else None
                view = (hidden is not None, sharpness(self._grey), began, full, hidden)
                with self._fresh:
                    self._newest = (began, picture, full)
                    # Somebody who walks shakes the picture: of the last ones the sharpest is read, and one in which she saw what lies
                    # beneath her own windows before one in which she did not. The signs of a street hang at its sides, where they stand.
                    if self._best is None or began - self._best[2] > BEST_S[self._best[0]] or view[:2] > self._best[:2]:
                        self._best = view
                    if self.keep is not None and began - self._moved < STILL_S:
                        since = self._moment[1] if self._moment is not None else began
                        if self._moment is None or view[1] > self._moment[0]:
                            self._moment = view[1], since, began, full, hidden
                        if began - since >= EVERY_S:
                            self._keeps, self._moment = self._moment, None
                    self._fresh.notify_all()
                self._drawn.emit((run, shown, locked, ball, marks, began, boards))
                if began - told > 3.0:
                    told = began
                    log.debug("a picture took %.0f ms to take and %.0f ms to follow; %.1f a second so far", 1000 * (taken - began), 1000 * (time.monotonic() - taken), self.frames / max(0.1, began - self.began))
                slow = 3.0 if began - self._moved > STILL_S else 1.0
                rate = max(self.rate, QUICK[self.profile]) if self._watching(began) else self.rate
                spent = time.monotonic() - began                # the boxes go on by themselves in between: a slow computer takes fewer pictures, and leaves the time to the video
                time.sleep(max(0.004, slow / rate - spent, 0.0 if self._watching(began) else REST * spent))
        except Exception:
            log.exception("Following stopped")
            self._over.emit(run)

    def _uncount(self, since: float) -> None:
        """The clip has begun again at that time: who came by from then on was counted before."""
        with self._lock:
            for at, name in self._came:
                if at >= since - 0.5 and self.counted[name] > 0:
                    self.counted[name] -= 1
            self._came, self.counted = [], +self.counted
        log.info("The clip goes round again: the count stands.")

    def _watching(self, now: float) -> bool:
        """Whether a ball is about: one was asked for, or seen not long ago."""
        return now - self._ball_at < ABOUT_S or flies(self._wanted) or self.ball is not None and self.tracker.locked == self.ball.number

    def _fly(self, picture: Any, at: float) -> Optional[dict[str, Any]]:
        """What flies, and how to draw it."""
        if not self._watching(at):
            if self.flights.paths:
                self.flights.clear()
            return None
        self.flights.next(picture, at, [t.box for t in self.tracker.shown if t.name.lower() in PEOPLE])
        self.flights.asked_for = flies(self._wanted) or bool(self._throws)
        path = self.flights.best
        if path is None or not self.flights.seen(path):
            if self.ball:
                self.ball.lost = True
            return None
        self.flights.kept = path.number
        self._ball_at = at
        box = self.flights.box(path)
        if self.ball is None:
            self.tracker._number += 1
            self.ball = Track(self.tracker._number, box, at, path.known, names=Counter(), since=at)
        ball = self.ball
        ball.box, ball.at, ball.lost, ball.score, ball.hits = box, at, False, min(1.0, path.known), ball.hits + 1
        ball.names[path.name or "Sports ball"] += 1
        held = self.tracker.track(self.tracker.locked)
        if flies(self._wanted):
            self._take(ball)
        elif held is not None and held.name.lower() in FLIES and path.flight > 0.2 and (held.lost or _apart(held.box, box) > 1.6) and (path.known > 0.6 or self._left_from(path, held.box)):
            self.tracker.locked = ball.number       # it left the hand
            self._told_of = ball.number if self._told_of == held.number else self._told_of
        came, goes = self.flights.way(path)
        return {"number": ball.number, "name": self.words(ball), "box": box, "at": path.at, "drift": self.flights.drift(path), "came": came, "goes": goes if path.flight > 0.2 else []}

    def _left_from(self, path: Any, box: tuple) -> bool:
        """Whether it set out from where the hand was. A speck somewhere else is no frisbee that was thrown."""
        _, x, y, _ = path.points[0]
        scale = self.flights._scale
        return max(abs(x / scale - box[0] - box[2] / 2), abs(y / scale - box[1] - box[3] / 2)) < 2.0 * max(box[2], box[3])

    def _seek(self, run: int) -> None:
        """Looks what is there, as often as it may."""
        seen_at, turn, pieces, glimpse = 0.0, 0, 0, None
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._newest is not None and self._newest[0] > seen_at, timeout=2.0)
                    if run != self._run or self._newest is None or self._newest[0] <= seen_at:
                        continue
                    seen_at, picture, full = self._newest
                began, turn = time.monotonic(), turn + 1
                hunting = self._watching(began)
                in_the_air = self.ball is not None and not self.ball.lost
                if hunting and (glimpse is None or turn % 3 == 0) and turn % (4 if in_the_air and (flies(self._wanted) or self.locked is self.ball) else 2):    # most looks are close ones at what flies
                    took = self._look_closer(full, run)
                    with self._fresh:
                        self._fresh.wait_for(lambda: run != self._run, timeout=took * (1 / max(self.share, 0.85) - 1))
                    continue
                if glimpse is not None:                     # it was there a moment ago: right after it, before it is somewhere else
                    held = self.locked
                    if held is not None and held is not self.ball and not held.lost:
                        glimpse = held.box                  # it has been carried on since
                    seen = self._in_front(self._look_at(full, self._around(glimpse, full.shape[1], full.shape[0], 420.0, 5.0), quick=True))
                else:
                    pieces += 1
                    spot = self._piece(pieces, full.shape[1], full.shape[0]) if self._close is not None else None
                    seen = self._in_front(self._look_at(full, spot, quick=flies(self._looked_for)) if spot else self._find(picture))
                seen = self._worth(seen)
                sought, again = self._looked_for, glimpse is not None
                took = time.monotonic() - began
                with self._lock:
                    if run != self._run:
                        return
                    log.debug("a look took %.1f s and saw %d things, %d of them balls", took, len(seen), len([one for one in seen if one.name.lower() in FLIES]))
                    self.flights.patience = min(20.0, max(6.0, 6.0 * took))
                    balls = [one for one in seen if one.name.lower() in FLIES]
                    if balls:
                        if max(one.score for one in balls) >= 0.2:
                            self._ball_at = time.monotonic()
                        self.flights.told([(one.name, one.score, one.box) for one in balls], seen_at)
                    # One that was asked for may as well be in somebody's hand: it need not fly to be locked on to.
                    plain = [one for one in balls if (flies(self._wanted) or self.ball is not None and self.tracker.locked == self.ball.number) and one.score >= 0.5] if self.ball is None or self.ball.lost else []
                    held = self.tracker.track(self.tracker.locked)
                    if held is not None and held.name.lower() in FLIES:
                        plain = balls
                    plain = [one for one in plain if _is_there_yet(one.box, picture, self._newest[1])] if self._newest is not None else []
                    self.tracker.found([one for one in seen if one not in balls or one in plain] if self._watching(began) else seen, seen_at)
                    self.looks += 1
                    showing = {track.number for track in self.tracker.shown}
                    for track in self.tracker.shown:
                        if track.stays and track.number not in self._met:     # a glimpse of something is not yet one that came by
                            self._met.add(track.number)
                            again = same_one(track.name, track.box, seen_at, {n: v for n, v in self._last.items() if n not in showing})
                            if not again and not self._rounds.again:       # lost for a moment and found again, or the clip began anew: it is not counted twice
                                self.counted[track.name] += 1
                                self._came.append((track.since or seen_at, track.name))
                            self.met.emit(track)
                        if track.number in self._met:
                            self._last[track.number] = (track.name, tuple(track.box), tuple(track.speed), seen_at)
                    self._last = {n: v for n, v in self._last.items() if seen_at - v[3] <= 2 * SAME_S}
                    if self._throws and not self._wanted and self.locked is None:
                        self.tracker.locked, self._wanted = None, self._throws      # gone for longer: it is taken again when it comes back
                    if self._wanted and (track := self._meant(self._wanted, picture.shape[1], self._asked_at)):
                        self._take(track)
                    if plain and self.ball is not None and self.tracker.locked == self.ball.number:     # it was caught, and is in somebody's hand now
                        if caught := next((t for t in self.tracker.shown if t.name.lower() in FLIES), None):
                            self._told_of = caught.number if self._told_of == self.ball.number else self._told_of
                            self.tracker.locked = caught.number
                    under = self._pointed_at()
                    if under is not None and not self._wanted and (self.tracker.locked is None or self._makes_way(under)):
                        self._take(under)
                        self._by_pointer = under.number
                        self._taken_at = (under.number, *self._pointer()[:2])
                        self.rested.emit(under)
                    mine = self.locked
                    if sought and self._looked_for:
                        glimpse = None if again else next((one.box for one in seen if one.score >= 0.4 and fits(sought, one.name)), None)
                    else:                                   # small, and in a hand that moves: only looks in quick succession stay on it
                        glimpse = mine.box if mine is not None and mine is not self.ball and mine.name.lower() in FLIES and self._newest is not None and self._newest[0] - mine.at < (0.6 if mine.lost else 1.5) else None
                    ready = self._keep_view(mine, seen, full) if mine and mine is not self.ball else None
                if ready:
                    self._told_of = mine.number
                    quiet.start(threading.Thread(target=self._study, args=(mine, ready), name="aurelia-study", daemon=True))
                self._chasing = glimpse is not None
                if glimpse is not None:
                    continue
                rest = took * (1 / (max(self.share, 0.85) if self._looked_for else self.share) - 1) + (0.0 if began - self._moved <= STILL_S else max(5.0, 2 * took) if self.to_read() else 0.8)       # a halted picture was looked at: the time is for what is still to be read
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run, timeout=rest)
        except Exception:
            log.exception("The finder stopped")
            self._over.emit(run)

    def _read_on(self, run: int) -> None:
        """What a thing is more closely, and what the signs say. It once stood between two looks, and then somebody who
        walks by was in the picture and out of it before the next: now the looks go on meanwhile."""
        done_at = 0.0
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._newest is not None and self._newest[0] > done_at, timeout=2.0)
                    if run != self._run or self._newest is None or self._newest[0] <= done_at:
                        continue
                    done_at, _, full = self._newest
                took = self._name_one(full, run) if not self._chasing and self.looks else 0.0       # a frisbee in a hand is looked at and nothing else
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run, timeout=max(0.12, took * (1 / self.share - 1)))
        except Exception:
            log.exception("What names the things in a video stopped")

    def _keep_on(self, run: int) -> None:
        """Puts by the sharpest picture of every moment, whatever is being read meanwhile."""
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._keeps is not None, timeout=2.0)
                    one, self._keeps = self._keeps, None
                if run == self._run and one is not None and self.keep is not None and self.looks:
                    self.keep(one[3][..., ::-1].copy(), one[2], one[4])
        except Exception:
            log.exception("What keeps pictures of a video stopped")

    def _signs_on(self, run: int) -> None:
        """The signs by themselves: one is gone in two or three seconds, and used to wait until a car had its name."""
        if self._read is None:
            return
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._best is not None and self._best[2] > self._read_of, timeout=2.0)
                    if run != self._run or self._best is None or self._best[2] <= self._read_of:
                        continue
                    best = self._best
                began, took = time.monotonic(), 0.0
                if not self._chasing and self.looks and not self._watching(began) and began - self._moved < STILL_S:
                    with self._fresh:
                        self._best = None
                    self._read_of, self.unseen = best[2], best[4]
                    self._read(best[3][..., ::-1].copy())
                    took = time.monotonic() - began
                    log.debug("a reading took %.1f s, of a picture %.1f s old, %s", took, began - best[2], "seen beneath my windows" if best[0] else "not seen beneath my windows")
                # Each box is read from close by, a hundred times as quickly. What one look at the whole picture adds to that can wait for them.
                while self.targeting is not None and run == self._run and self.targeting.targets.behind and time.monotonic() - began < BOXES_FIRST_S:
                    with self._fresh:
                        self._fresh.wait_for(lambda: run != self._run, timeout=0.3)
                # Where one such look takes many seconds, the boxes say the same sooner: it comes seldom then, and leaves them the processor.
                rare = 3 * took if self.targeting is not None and took > 3.0 and not self.still else 0.0
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run, timeout=max(0.12, rare, READ_EVERY.get(self.profile, READ_S) - took, 0.5 * took * (1 / self.share - 1)))
        except Exception:
            log.exception("What reads the signs in a video stopped")

    def _plates_on(self, run: int) -> None:
        """Number plates by themselves: a car that comes by shows its plate for two seconds, and a name or a sign takes longer than that."""
        done_at = 0.0
        try:
            while run == self._run:
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run or self._newest is not None and self._newest[0] > done_at, timeout=2.0)
                    if run != self._run or self._newest is None or self._newest[0] <= done_at:
                        continue
                    done_at, _, full = self._newest
                if self.passing is not None and not self._chasing and self.looks:
                    with self._lock:
                        by = [(t, self.words(t, closer=False)) for t in self.tracker.shown if not t.lost and t.stays and t.name.lower() not in PEOPLE]
                    for track, words in by:
                        try:
                            self.passing(track, full, self._scale, done_at, words)
                        except Exception:           # one view that goes wrong must not end the looking for all that is still to come by
                            log.exception("A view of a vehicle could not be kept")
                took = self._plate_one(full, run) if not self._chasing and self.looks else 0.0
                with self._fresh:
                    self._fresh.wait_for(lambda: run != self._run, timeout=max(0.15, took * (1 / self.share - 1)))
        except Exception:
            log.exception("What looks for number plates stopped")

    @property
    def _looked_for(self) -> str:
        """What is wanted and not in sight: what was asked for, or the ball she stays on, which somebody may have caught."""
        held = self.locked
        return self._wanted or (" and ".join(sorted(FLIES)) if held is not None and held.lost and (held is self.ball or held.name.lower() in FLIES) else "")

    def _piece(self, turn: int, width: int, height: int) -> Optional[tuple[int, int, int, int]]:
        """What to look at closely this time, in the video's own pixels, or None to look at all of it as always. What was asked for
        and is not seen is looked for in one part after the other, and one held that has got hard to see right where it is."""
        if turn % 2:
            return None
        with self._lock:
            mine = self.locked
            if mine is not None and mine is not self.ball and self._newest is not None and self._newest[0] - mine.at > 0.7:
                return self._around(mine.box, width, height, 360.0, 3.0)
        if not self._looked_for:
            return None
        if max(width, height) < 700:
            return 0, 0, width, height
        along = (None, 0.0, 0.5, 0.25)[turn // 2 % 4]
        if along is None:
            return 0, 0, width, height
        return (round(width * along), 0, width // 2, height) if width >= height else (0, round(height * along), width, height // 2)

    def _around(self, box: tuple, width: int, height: int, least: float, times: float) -> tuple[int, int, int, int]:
        """A square with this box in its middle, in the video's own pixels."""
        x, y, w, h = (v / self._scale for v in box)
        side = max(least, times * max(w, h))
        left, top = max(0.0, min(width - side, x + w / 2 - side / 2)), max(0.0, min(height - side, y + h / 2 - side / 2))
        return round(left), round(top), round(min(side, width)), round(min(side, height))

    def _look_at(self, full: Any, spot: tuple[int, int, int, int], quick: bool = False) -> list:
        """One piece, with the thorough finder unless it is to be ``quick``. Only what was asked for, or is held, is taken from it: it has
        other names for the rest."""
        left, top, wide, tall = spot
        piece = full[top:top + tall, left:left + wide, ::-1]
        seen = self._find(piece) if quick or self._close is None else self._close(piece)
        mine = self.locked
        words, held = self._looked_for, set(mine.names) if mine is not None else set()
        return [Seen(one.name, one.score, tuple(v * self._scale for v in (one.box[0] + left, one.box[1] + top, one.box[2], one.box[3])))    # type: ignore[arg-type]
                for one in seen if (words and fits(words, one.name)) or one.name in held]

    def _worth(self, seen: list) -> list:
        """Without the furniture of a street, once there is anybody in it. What is asked for by name, held, or under the pointer stays."""
        if getattr(self, "titled", ""):                         # a finder that knows no trams calls one a train and then a bus: the page says which it is
            seen = [replace(one, name=self.titled.capitalize() if one.name[:1].isupper() else self.titled) if one.name.lower() in ("train", "bus", "tram") else one for one in seen]
        if not any(one.name.lower() in GOES and one.score >= 0.4 for one in seen):
            return seen
        held, spot = self.locked, None
        if self._pointer is not None and self.area is not None:
            x, y, _ = self._pointer()
            spot = (x - self.area[0]) * self._scale, (y - self.area[1]) * self._scale

        def stays(one: Any) -> bool:
            if one.name.lower() not in SCENERY or held is not None and held.name == one.name or self._looked_for and fits(self._looked_for, one.name):
                return True
            x, y, w, h = one.box
            return spot is not None and x <= spot[0] <= x + w and y <= spot[1] <= y + h
        return [one for one in seen if stays(one)]

    def _in_front(self, seen: list) -> list:
        """Without what is in another program's window that lies over a part of the video."""
        its_own = self.place_check() if seen else None
        return [one for one in seen if its_own((one.box[0] + one.box[2] / 2) / self._scale, (one.box[1] + one.box[3] / 2) / self._scale)] if its_own else seen

    def place_check(self) -> Optional[Callable[[float, float], bool]]:
        """Tells whether a place in the video, in its own pixels, is not hidden behind another program's window. None where that cannot be known."""
        if not self._pid or self._beneath is None or self.area is None:
            return None
        area = self.area
        try:
            windows = [(self._beneath.pid(handle), self._beneath.seen(handle)) for handle in self._beneath.windows()]
        except Exception:
            return None
        def its_own(x: float, y: float) -> bool:
            x, y = area[0] + x, area[1] + y
            return next((pid for pid, (a, b, w, h) in windows if a <= x < a + w and b <= y < b + h), 0) == self._pid       # no window there at all: the video is closed, and that is the desktop
        return its_own

    def _look_closer(self, full: Any, run: int) -> float:
        """Asks the finder which of the things that fly is a ball. Returns how long it took."""
        began = time.monotonic()
        with self._lock:
            sheet, where = self.flights.closer()
        if sheet is None:
            return 0.05
        seen = self._find(sheet)
        ready = None
        with self._lock:
            if run != self._run:
                return 0.0
            self.flights.answered(where, [(one.name, one.score, one.box) for one in seen])
            log.debug("a close look at %d that fly took %.1f s and saw %s; %.1f pictures a second so far", len(where), time.monotonic() - began,
                      ", ".join(f"{one.name} {one.score:.2f}" for one in seen[:4]) or "nothing", self.frames / max(0.1, time.monotonic() - self.began))
            mine = self.locked
            if mine is not None and mine is self.ball and not mine.lost and self._told_of != mine.number:
                x, y, w, h = (v / self._scale for v in mine.box)
                side = max(w, h)
                piece = full[max(0, int(y - side)):int(y + h + side), max(0, int(x - side)):int(x + w + side), ::-1]
                if min(piece.shape[:2]) >= 24:
                    self._shots = sorted([*self._shots, (mine.score * side, piece.copy())], key=lambda shot: -shot[0])[:3]
                    if len(self._shots) >= 3:
                        ready, self._told_of = [shot for _, shot in self._shots], mine.number
        if ready:
            quiet.start(threading.Thread(target=self._study, args=(mine, ready), name="aurelia-study", daemon=True))
        return time.monotonic() - began

    def _pointed_at(self) -> Optional[Track]:
        """The one the pointer has rested on, for a second and a half. On somebody who walks it goes along with them, and that counts as well."""
        if self._pointer is None or self.area is None:
            return None
        x, y, since = self._pointer()
        now = time.monotonic()
        if self.covered(x, y):
            self._with = (None, 0.0)            # on a window of hers, on the way to a button: not on what lies under it
            return None
        under = [t for t in self.tracker.shown if t.stays and t.number != self._left_alone and self._is_on(t)]
        one = min(under, key=lambda t: t.box[2] * t.box[3], default=None)
        if self._taken_at is not None:
            if any(t.number == self._taken_at[0] for t in under):
                self._taken_at = (self._taken_at[0], x, y)
            elif math.hypot(x - self._taken_at[1], y - self._taken_at[2]) < ONWARD_PX:
                one = None
        if one is None or one.number != self._with[0]:
            self._with = (one.number if one is not None else None, now)
        if one is None or now - self.began < 1.0:
            return None
        rested = now - max(since, self.began + 1.0) >= REST_S
        return one if rested or one.name.lower() in PEOPLE and now - self._with[1] >= WITH_S else None

    def _boxed(self, track: Track) -> bool:
        """Whether it gets a box. In a street that is what drives or flies; everybody and everything else only where the pointer is,
        or when it was asked for. Where nothing drives and nothing is written, as in a film of animals, what moves gets one too, but nobody."""
        name = track.name.lower()
        if track.number == self.tracker.locked or name in FOCUS or self.ball is not None and track.number == self.ball.number or (words := self._looked_for) and fits(words, track.name):
            return True
        if self._pointer is not None and self.area is not None and self._is_on(track):
            return True
        return name not in PEOPLE and name not in SCENERY and not self.finds.all and not any(self.counted[kind] for kind in self.counted if kind.lower() in FOCUS)

    def plate_text(self, number: int) -> str:
        """What the plate of that car says, once it was read well or twice alike."""
        said = self._plate_said.get(number) or {}
        text, marks = max(said.items(), key=lambda one: sum(one[1]), default=("", [0.0]))
        return text if max(marks) >= PLATE_GOOD or len([m for m in marks if m >= PLATE_TWICE]) > 1 else ""

    def _read_plate(self, number: int, strip: Any) -> None:
        """What was just seen of a car's plate, blue-green-red."""
        if self.reads is None or strip.shape[0] < 8 or strip.shape[1] < 36 or max((m for marks in self._plate_said.get(number, {}).values() for m in marks), default=0.0) >= PLATE_READ:
            return
        text, score, land = self.reads(strip)
        with self._lock:
            if text:
                self._plate_said.setdefault(number, {}).setdefault(text, []).append(score)
            if land:
                self.plate_lands[number] = land
            if (held := self.plate_views.get(number)) is None or strip.shape[1] > held.shape[1]:
                self.plate_views[number] = strip

    def _is_on(self, track: Track) -> bool:
        """Whether the pointer is on it."""
        assert self._pointer is not None and self.area is not None
        x, y, _ = self._pointer()
        a, b, w, h = track.box
        return a <= (x - self.area[0]) * self._scale <= a + w and b <= (y - self.area[1]) * self._scale <= b + h

    def _doubts(self, track: Track) -> bool:
        """Whether the finder's word alone is not enough to show it: scenery is taken for a boat, a truck or a bench, and a wrong word
        is worse than none. What was asked for by name or is held is shown as it is."""
        kind = track.name.lower()
        if track.number in self.denied and kind in LONG and track.number != self.tracker.locked:
            return True
        if self._check is None or kind not in DOUBTED or track.number == self.tracker.locked or (words := self._looked_for) and fits(words, track.name):
            return False
        if kind in LONG and "Car" in track.names:
            return False                        # a car or a truck, it is not sure which: it is no awning
        if track.score >= (0.72 if kind in LONG else 0.8):          # no scenery got as far as that, and a tram is not kept waiting
            self._checked[track.number] = (kind, True, 1, time.monotonic(), track.box[2] * track.box[3])
            return False
        asked, agreed, *_ = self._checked.get(track.number, ("", False))
        if agreed is None:                      # nothing here can look a second time: it must be steady, and the finder sure of it
            return not (track.stays and track.score >= 0.7)
        return not agreed or asked != kind and not (asked in LONG and kind in LONG)

    def _check_one(self, full: Any, run: int) -> float:
        """The second look at one that is not shown yet. One that did not pass gets another when it has come closer, or after a while."""
        if self._check is None:
            return 0.0
        now, waiting = time.monotonic(), []
        with self._lock:
            for track in self.tracker.doubted:
                kind, size = track.name.lower(), track.box[2] * track.box[3]
                asked, agreed, times, at, large = self._checked.get(track.number, (kind, False, 0, 0.0, 0.0))
                if agreed is None or asked == kind and times and (size < 1.6 * large and now - at < CHECK_S or times >= MOST_CHECKS):
                    continue
                waiting.append((times, -size, track.number, kind, track.box, size))
        if not waiting:
            return 0.0
        times, _, number, kind, box, size = min(waiting)
        x, y, w, h = (v / self._scale for v in box)
        piece = full[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w), ::-1]
        if min(piece.shape[:2]) < 24:
            return 0.0                          # too small for anybody to tell
        agreed = self._check(piece.copy(), kind)
        if run == self._run:
            with self._lock:
                self._checked[number] = (kind, agreed, times + 1, time.monotonic(), size)
        log.debug("a second look at a %s: %s", kind, {None: "nothing to look with", True: "it is one", False: "it is none"}[agreed])
        return time.monotonic() - now

    def _name_one(self, full: Any, run: int) -> float:
        """A closer look at one of them that has no name of its own yet, or was much smaller when it got it. Returns how long it took.
        What is not shown yet for want of a second look goes first."""
        if took := self._check_one(full, run):
            return took
        if self._name is None:
            return 0.0
        with self._lock:
            waiting = [(t.number, t.name, t.box) for t in self.tracker.shown if t.stays and not t.lost and t.name.lower() not in PEOPLE and (t.name.lower() not in SCENERY or t.number == self.tracker.locked)
                       and min(t.box[2:]) >= 40 and (known := self._names.get(t.number, ("", 0, 0.0, 0)))[3] < 3 and t.box[2] * t.box[3] > 1.8 * known[2]]
        if not waiting:
            return 0.0
        number, kind, box = max(waiting, key=lambda one: one[2][2] * one[2][3])
        x, y, w, h = (v / self._scale for v in box)
        piece = full[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w), ::-1]
        if min(piece.shape[:2]) < 24:
            return 0.0
        began = time.monotonic()
        name, chance = self._name(piece.copy(), kind, frozenset(self.refused.get(number, ())))
        if run == self._run:
            before = self._names.get(number, ("", 0, 0.0, 0))
            if before[3] >= 3:
                return time.monotonic() - began         # its best views were gone through in the meantime: they know better
            best = (name, chance) if chance >= before[1] else before[:2]
            self._names[number] = (*best, box[2] * box[3], before[3] + 1)
        return time.monotonic() - began

    def _plate_one(self, full: Any, run: int) -> float:
        """Looks for the number plate on one car that is large enough, and marks it when it is plain or two looks agree. A plate that is marked is
        looked at again now and then, and let go when it is not seen in its place. Returns how long it took."""
        if self._plates is None and self._lettering is None:
            return 0.0
        with self._fresh:                       # the finder began with a picture that is old by now: the car is looked at where it is at this moment
            newest = self._newest
        if newest is None:
            return 0.0
        (taken, _, full), now, size, never = newest, time.monotonic(), self._scale, (0, 0.0, None, 0.0)
        with self._lock:
            self._plate_seen = {number: seen for number, seen in self._plate_seen.items() if self.tracker.track(number) is not None}
            self._plate_by = {number: other for number, other in self._plate_by.items() if other in self.plates and number in self._plate_seen}
            # A car whose plate was found once goes first: its second look is what marks it. Then a plate that is marked and due to be
            # looked at again: a mark in a wrong place is worse than a car without one. Then a car that is all in the picture, before
            # one that is on its way out of it and gone before a second look. The looks are counted from the last time two agreed, so
            # a car whose mark was lost is taken up again. One on which three looks found nothing is looked at again each time it
            # has come a good deal nearer, and its plate may show, or when it has been left alone for a while; a find that waits for
            # its second look gets that at once, but not for ever.
            wide, tall, waiting = full.shape[1] * size, full.shape[0] * size, []
            for t in self.tracker.shown:
                times, when, waits, width = self._plate_seen.get(t.number, never)
                marked = self.plates.get(t.number)
                if t.lost or not is_vehicle(t.name) or now - when <= (PLATE_CHECK_S if marked is not None else 0.6 if waits is None else 0.1):
                    continue
                if marked is None and (t.hits < 2 or t.box[2] / size < PLATE_FROM or t.number in self._plate_by or times >= 3 and (waits is None or times >= 6) and t.box[2] < 1.3 * width and now - when <= PLATE_REST_S):
                    continue
                inside = t.box[0] >= 0 and t.box[1] >= 0 and t.box[0] + t.box[2] <= wide and t.box[1] + t.box[3] <= tall
                waiting.append((waits is not None, marked is not None, inside, t.box[2] * t.box[3], t.number, t.box, marked or waits))
        if not waiting:
            return 0.0
        _, was_marked, _, _, number, box, before = max(waiting, key=lambda one: one[:4])
        x, y, w, h = (v / size for v in box)
        began, boxes, spots, fresh, clear, spot = time.monotonic(), None, [], None, False, None           # what this look saw, in the pixels the cars are followed in; and the plate it found by itself
        if self._plates is not None:            # in a square around the car: squashed to the car's own box, the plate finder misses most
            there = ((before[0] + before[2] / 2) / size, (before[1] + before[3] / 2) / size) if before is not None else None      # the second look is at that place, wherever the car's box has gone
            left, top, wide, tall = plate_view((x, y, w, h), full.shape[1], full.shape[0], middle=there)
            boxes = self._plates(full[top:top + tall, left:left + wide, ::-1].copy())
        if boxes is not None:
            spots = [((left + px) * size, (top + py) * size, pw * size, ph * size, sure) for px, py, pw, ph, sure in boxes]
            fresh = plate_among(spots, box)
            clear = fresh is not None and any(tuple(map(float, one[:4])) == fresh and one[4] >= PLATE_CLEAR for one in spots)
        elif self._lettering is not None:       # she has no plate finder, or not yet: by where lettering stands on the car, which finds few
            piece = full[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w)]
            # A car of which too little is in the picture has had its look all the same: else it is chosen again each round, before the others.
            if min(piece.shape[:2]) >= 40 and (at := plate_on(piece.copy(), self._lettering(piece[..., ::-1].copy()))):
                fresh = tuple(v * size for v in (max(0, int(x)) + at[0] * piece.shape[1], max(0, int(y)) + at[1] * piece.shape[0], at[2] * piece.shape[1], at[3] * piece.shape[0]))
                spots = [(*fresh, 1.0)]
        again = plate_again(spots, before) if before is not None else None      # the plate of the look before, seen in its place once more
        with self._lock:
            if run == self._run:
                import cv2
                times, _, waits, _ = self._plate_seen.get(number, never)
                spot = again or fresh
                here = self.tracker.to_now([spot], taken)[0] if spot else None       # the look took a moment: where it is by now
                beside = next((other for other, its in self.plates.items() if other != number and here is not None and same_plate(here, its)), None)
                still = number in self.plates       # not when it was let go while this look went on
                if beside is not None:              # it is marked already, found on the car beside this one: not twice, and not asked again while that mark is there
                    self._plate_by[number], waits, still = beside, None, False
                elif here is not None and clear and not was_marked:              # as plain as that it needs no second look: by then the car may be gone
                    own = self.tracker.track(number)
                    self.plates[number], waits, times = here, None, -1
                    self._plate_kept[number] = (_face(full, tuple(v / size for v in spot), cv2.COLOR_RGB2GRAY), here, _beside(own.box, here) if own is not None and not own.lost else None)
                elif here is not None and again and (not was_marked or still and PLATE_SIZES[0] <= again[2] / max(1.0, before[2]) <= PLATE_SIZES[1]):
                    own = self.tracker.track(number)                # twice in the same place: that is its plate. And so it is each time it is seen there again
                    self.plates[number], waits, times, still = here, None, -1, True
                    self._plate_kept[number] = (_face(full, tuple(v / size for v in spot), cv2.COLOR_RGB2GRAY), here, _beside(own.box, here) if own is not None and not own.lost else None)
                elif was_marked and not (again and here is None):   # a marked one that is not there any more, or of which only a part shows: the mark goes, and what this look found instead waits for a second
                    waits, still = here, False
                elif here is not None:
                    waits = here
                if was_marked and not still and number in self.plates:
                    self.plates = {other: its for other, its in self.plates.items() if other != number}
                self._plate_seen[number] = (times + 1, time.monotonic(), waits, box[2])
        if spot is not None and number in self.plates and run == self._run:
            px, py, pw, ph = (v / size for v in spot[:4])
            side = 0.12 * ph                        # with a little round it: it may stand aslant
            self._read_plate(number, full[max(0, int(py - side)):int(py + ph + side) + 1, max(0, int(px - side)):int(px + pw + side) + 1, ::-1].copy())
        return time.monotonic() - began

    def _carry_plates(self, picture: Any) -> None:
        """Brings each number plate, marked or waiting for its second look, on to the newest picture. Under the lock.

        A plate alone is too small to follow: the piece of the car around it is carried, and the plate keeps its place in that. One that
        cannot be made out any more, has left the picture or is on no car she follows is let go: no mark is better than one in a wrong place.
        What carries it follows whatever is in that place, which may be someone who walks by in front of the car. So a mark is also
        let go when it has shrunk or grown much since a look last saw it, has gone a plate's width from its place on the car, does not
        look like that plate any more, or has not been looked at for long."""
        held = [(number, box, True) for number, box in self.plates.items()] + [(number, seen[2], False) for number, seen in self._plate_seen.items() if seen[2] is not None]
        if not held:
            return
        height, width = picture.shape[:2]
        tracks, now = {t.number: t for t in self.tracker.tracks}, time.monotonic()
        cars = [t.box for t in tracks.values() if not t.lost and is_vehicle(t.name)]
        marked_now: dict[int, tuple] = {}
        for (number, _, marked), box in zip(held, self.tracker.to_now([_around(box) for _, box, _ in held])):
            if box is not None:
                x, y, w, h = box = _within(box)
                at, own = (x + w / 2, y + h / 2), tracks.get(number)
                # The box round a car is often a little off, and it stands still while the car is out of sight for a moment: only far from it is the plate not its own.
                on_one = own is not None and (own.lost or _on(own.box, at, 0.5)) or any(_on(car, at, 0.2) for car in cars)
                box = box if 0 <= at[0] < width and 0 <= at[1] < height and on_one else None
            if marked and box is not None and now - self._plate_seen.get(number, (0, now, None, 0.0))[1] > PLATE_UNSEEN_S:
                box = None
            if marked and box is not None and (kept := self._plate_kept.get(number)) is not None:
                face, then, edges = kept
                if not PLATE_SIZES[0] <= box[2] / max(1.0, then[2]) <= PLATE_SIZES[1]:
                    box = None
                elif edges is not None and own is not None and not own.lost:
                    # From the nearer-staying edge each way: the box of a car that leaves the picture is cut off at one side, and its plate has not moved on it.
                    moved = [abs(a - b) for a, b in zip(_beside(own.box, box), edges)]
                    if (min(moved[:2]) ** 2 + min(moved[2:]) ** 2) ** 0.5 > then[2]:
                        box = None
                if box is not None and face is not None and not _still_alike(face, picture, box):
                    box = None
            if marked and box is not None:
                marked_now[number] = box
            elif not marked:
                self._plate_seen[number] = (*self._plate_seen[number][:2], box, self._plate_seen[number][3])
        self.plates = marked_now                # all at once: it is also read where the lock is not held
        self._plate_kept = {number: kept for number, kept in self._plate_kept.items() if number in marked_now}

    def found(self, kind: str, text: str, box: tuple, picture: Any, at: float, score: float = 0.0) -> Optional[str]:
        """From the reader, of the picture it read: a sign, and where it stood in the whole picture. On the finder's thread."""
        import cv2
        grey = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY)
        if self._scale < 1:
            grey = cv2.resize(grey, None, fx=self._scale, fy=self._scale, interpolation=cv2.INTER_AREA)
        with self._lock:
            one = self.finds.add(grey, kind, text, tuple(v * self._scale for v in box), at, score=score)
        return one.key if one is not None else None

    def heard(self, box: tuple, text: str, score: float) -> None:
        """What was read in the picture that is read for signs now, and where: its lock-on box says so."""
        if self.targeting is not None:
            self.targeting.heard(tuple(v * self._scale for v in box), text, score, self._read_of)

    def laid_over(self, box: tuple) -> bool:
        """Whether what was read there, in the video's own picture, is laid over the video: its channel's mark, a clock, a caption."""
        from ..mind.finds import _shared
        scaled = tuple(v * self._scale for v in box)
        with self._lock:
            return any(_shared(one.box, scaled) > 0.3 for one in self.finds.laid_over)

    def read_well(self, box: tuple) -> bool:
        """Whether the sign there was read twice, and well, from no further away: reading it again tells nothing new. ``box`` is of
        the video's own picture. Most of what a look costs is reading, and most signs are still there at the next look."""
        x, y, w, h = (v * self._scale for v in box)
        if w <= 0 or h <= 0:
            return False
        with self._lock:
            for one in self.finds.all.values():
                a, b, c, d = one.box
                common = max(0.0, min(x + w, a + c) - max(x, a)) * max(0.0, min(y + h, b + d) - max(y, b))
                if one.reads >= 2 and one.score >= 0.92 and common > 0.65 * max(w * h, c * d) and h < 1.3 * d:
                    return True
        return False

    def labels(self) -> list[tuple[int, int, int, int]]:
        """Where her own words stand over the video, on the screen."""
        sheet = self.sheet
        return list(sheet.tags) if sheet is not None and not getattr(sheet, "kept_out", False) else []         # kept out, nothing is lost under them

    def tags_lately(self, taken: Optional[float] = None) -> list[tuple[int, int, int, int]]:
        """Where the tags she draws over the video have stood, on the screen in pixels: over each thing she follows and under the signs.
        They go along with what they name, so the picture that is read now shows them where they stood when it was taken, not where
        they stand by now: every place they have had since then is given, and the one they had just before."""
        sheet = self.sheet
        if sheet is None or getattr(sheet, "kept_out", False):
            return []                           # the desktop leaves them out of every picture: nothing of the street is lost under them
        drawn, since = sheet.drawn, (self._read_of if taken is None else taken) - LABELS_LATE_S
        stood = [tags for at, tags in drawn if at < since][-1:] + [tags for at, tags in drawn if at >= since]
        return list(dict.fromkeys(tag for tags in stood for tag in tags))

    def sign_box(self, key: str) -> Optional[tuple[float, float, float, float]]:
        """Where a sign is now, on the desktop."""
        one = self.finds.all.get(key)
        if one is None or self.area is None:
            return None
        x, y, w, h = (v / self._scale for v in one.box)
        return (self.area[0] + x, self.area[1] + y, w, h)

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
        run, shown, locked, ball, marks, self._as_of, boards = work
        if run != self._run or self.sheet is None or not self.area:
            return
        ratio = self.sheet.width() / max(1.0, self.area[2] * self._scale)
        self._shown_as = [(number, text, QRectF(x * ratio, y * ratio, w * ratio, h * ratio), (across * ratio, down * ratio)) for number, text, (x, y, w, h), (across, down) in shown]
        self._marked_as = [(key, kind, text, QRectF(x * ratio, y * ratio, w * ratio, h * ratio), held, (across * ratio, down * ratio)) for key, kind, text, (x, y, w, h), held, (across, down) in marks]
        self._boards_as = [(key, state, text, QRectF(x * ratio, y * ratio, w * ratio, h * ratio), (across * ratio, down * ratio), plate) for key, state, text, (x, y, w, h), (across, down), plate in boards]
        self.sheet.locked = locked
        self._place()
        if ball:
            x, y, w, h = (v * ratio for v in ball["box"])
            ball = {**ball, "rect": QRectF(x, y, w, h), "drift": tuple(v * ratio for v in ball["drift"]), "came": [(a * ratio, b * ratio) for a, b in ball["came"]],
                    "goes": [(a * ratio, b * ratio) for a, b in ball["goes"]]}
        self.sheet.fly(ball)
        self.sheet.renew()
        if not self._glide.isActive():
            self._glide.start()

    def _place(self) -> None:
        """Every box to where its thing is by now."""
        assert self.sheet is not None
        since = time.monotonic() - self._as_of
        self.sheet.things = [(number, text, moved_on(rect, speed, since)) for number, text, rect, speed in self._shown_as]
        self.sheet.marks = [(key, kind, text, moved_on(rect, speed, since), held) for key, kind, text, rect, held, speed in self._marked_as]
        self.sheet.boards = [(key, state, text, moved_on(rect, speed, since), plate) for key, state, text, rect, speed, plate in self._boards_as]
        self._hold()

    def _go_along(self) -> None:
        """Between two pictures: the boxes go on with what they are on."""
        if self.sheet is None or not self.area:
            self._glide.stop()
        elif time.monotonic() - self._as_of < GLIDE_S:
            self._place()
            self.sheet.renew()

    def _hold(self) -> None:
        """The reticle snaps on to what the pointer is on, and lets go when the pointer leaves it."""
        sheet = self.sheet
        assert sheet is not None
        at = QPointF(QCursor.pos()) - QPointF(sheet.geometry().topLeft())
        def on(rect: QRectF, number: int) -> bool:
            room = 14 if number == sheet.held else 2        # it is held a little longer than it is taken
            return rect.adjusted(-room, -room, room, room).contains(at)
        under = [one for one in sheet.things if one[0] != self._left_alone and on(one[2], one[0])] if self.riding else []
        one = next((t for t in under if t[0] == sheet.held), None) or min(under, key=lambda t: t[2].width() * t[2].height(), default=None)
        if one is not None:
            sheet.held = one[0]
            self.held.emit(one[0], one[2].translated(QPointF(sheet.geometry().topLeft())), f"{one[1]}{'  ' + sheet.note if one[0] == sheet.locked and sheet.note else ''}")
        elif sheet.held is not None:
            sheet.held = None
            self.held.emit(None, None, "")


def _apart(a: tuple, b: tuple) -> float:
    """How far the middles of two boxes are from each other, in sizes of the larger one."""
    return max(abs(a[0] + a[2] / 2 - b[0] - b[2] / 2), abs(a[1] + a[3] / 2 - b[1] - b[3] / 2)) / max(*a[2:], *b[2:], 1.0)


def _inside(small: tuple, large: tuple) -> bool:
    """Whether most of one box lies in the other."""
    wide, tall = min(small[0] + small[2], large[0] + large[2]) - max(small[0], large[0]), min(small[1] + small[3], large[1] + large[3]) - max(small[1], large[1])
    return wide > 0 and tall > 0 and wide * tall > 0.5 * small[2] * small[3]


def _in_common(a: tuple, b: tuple) -> float:
    from ..mind.tracks import shared
    return shared(a, b)
