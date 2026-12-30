"""Where the hands are in a picture from the camera: twenty-one points on each, and nothing else.

Two small networks. One finds palms in the whole picture; the other lays the points on one hand. Once a hand is found the
next picture is searched where it was, so the first one rests while a hand is followed. What comes out is numbers: no
picture leaves this file. Whose hand it is, is not asked and cannot be told from it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .. import quiet

WRIST, THUMB, INDEX, MIDDLE, RING, LITTLE = 0, 4, 8, 12, 16, 20         # the wrist, and the tip of each finger; its joints are the three numbers before
PALM_SURE, HAND_SURE = 0.55, 0.7
MOST = 2
_SEES, _LAYS = 192, 224                         # the sides of the squares the two networks look at
_BODY = [0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18]       # what of a hand moves least: its next place is told from these


@dataclass(frozen=True)
class Hand:
    """``points``: 21 rows of x, y and depth, as in a mirror. Both across and down are counted in widths of the picture,
    so a hand keeps its shape. ``sure``: how sure the network is that this is a hand at all."""

    points: np.ndarray
    sure: float = 1.0


@dataclass(frozen=True)
class Place:
    """A square on the picture, turned so that the fingers point up in it."""

    x: float
    y: float
    side: float
    turn: float


def anchors() -> np.ndarray:
    """The middles of the fields the palm network answers for: two for each of 24 x 24, six for each of 12 x 12."""
    out = []
    for fields, each in ((24, 2), (12, 6)):
        at = (np.arange(fields) + 0.5) / fields
        out.append(np.stack([np.tile(at, fields), np.repeat(at, fields)], 1).repeat(each, 0))
    return np.concatenate(out).astype(np.float32)


_ANCHORS = anchors()


def _towards(a: np.ndarray, b: np.ndarray) -> float:
    """How far a hand from ``a`` to ``b`` is turned from upright, clockwise as it is seen."""
    return math.atan2(float(b[0] - a[0]), float(a[1] - b[1]))


def _square(points: np.ndarray, turn: float, larger: float, up: float) -> Place:
    """The square around points in a hand that is turned so, made larger and moved towards the fingers."""
    c, s = math.cos(turn), math.sin(turn)
    across, down = points @ (c, s), points @ (-s, c)
    w, h = float(np.ptp(across)), float(np.ptp(down))
    x, y = (across.min() + across.max()) / 2, (down.min() + down.max()) / 2 - up * h
    return Place(float(c * x - s * y), float(s * x + c * y), max(w, h) * larger, turn)


def follow(points: np.ndarray) -> Place:
    """Where to look for this hand in the next picture."""
    xy = points[:, :2]
    return _square(xy[_BODY], _towards(xy[0], (xy[6] + 2 * xy[10] + xy[14]) / 4), 2.0, 0.1)


class Hands:
    """``find`` gives the hands in a picture. It holds the places of the last ones, and no picture."""

    LOOK_AGAIN = 6          # with one hand in sight, the whole picture is searched for the other one in every so many

    def __init__(self, palm: Any, hand: Any) -> None:
        self._palm, self._hand = palm, hand     # each takes a square picture and gives what its network answers
        self._places: list[Place] = []
        self._since = 0

    @classmethod
    def open(cls, folder: Path, threads: int = 1) -> "Hands":
        import onnxruntime

        def net(name: str) -> Any:
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = threads
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            options.log_severity_level = 3
            made = quiet.workers(lambda: onnxruntime.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"]), quiet.SOON)
            asked = made.get_inputs()[0].name

            def run(given: np.ndarray) -> list[np.ndarray]:
                with quiet.counting(quiet.SOON):
                    return made.run(None, {asked: given})
            return run
        return cls(net("palm.onnx"), net("hand.onnx"))

    def forget(self) -> None:
        self._places, self._since = [], 0

    def find(self, picture: np.ndarray) -> list[Hand]:
        """``picture``: rows, columns, blue-green-red, as the camera gives it."""
        self._since += 1
        found, places = [], []
        self._lay(picture, self._places, found, places)
        if not found or len(found) < MOST and self._since >= self.LOOK_AGAIN:
            self._since = 0
            self._lay(picture, self.palms(picture), found, places)
        self._places = places
        return found

    def _lay(self, picture: np.ndarray, where: list[Place], found: list[Hand], places: list[Place]) -> None:
        for place in where:
            # Not one hand twice: the palm that was just found may be the hand that is followed already.
            if len(found) == MOST or any(math.hypot(place.x - other.x, place.y - other.y) < 0.35 * max(place.side, other.side) for other in places):
                continue
            points, sure = self.points(picture, place)
            if points is None:
                continue
            now = follow(points)
            if any(math.hypot(now.x - other.x, now.y - other.y) < 0.3 * max(now.side, other.side) for other in places):
                continue
            wide = picture.shape[1]
            mirrored = points / wide
            mirrored[:, 0] = 1.0 - mirrored[:, 0]
            found.append(Hand(mirrored.astype(np.float32), sure))
            places.append(now)

    def palms(self, picture: np.ndarray) -> list[Place]:
        """Every palm in the picture, the surest first, as the square its whole hand is in."""
        import cv2
        tall, wide = picture.shape[:2]
        scale = _SEES / max(tall, wide)
        w, h = round(wide * scale), round(tall * scale)
        left, top = (_SEES - w) // 2, (_SEES - h) // 2
        given = np.zeros((_SEES, _SEES, 3), np.uint8)
        given[top:top + h, left:left + w] = cv2.resize(picture, (w, h), interpolation=cv2.INTER_AREA)
        boxes, scores = self._palm(given[None, ..., ::-1].astype(np.float32) / 255)
        scores = 1 / (1 + np.exp(-np.clip(scores[0, :, 0], -60, 60)))
        out: list[Place] = []
        taken: list[tuple[float, float, float]] = []
        for n in np.argsort(-scores)[:60]:
            if scores[n] < PALM_SURE:
                break
            told = boxes[0, n] / _SEES
            x, y = told[:2] + _ANCHORS[n]
            size = float(max(told[2:4]))
            if any(math.hypot(x - a, y - b) < 0.5 * max(size, c) for a, b, c in taken):
                continue
            taken.append((x, y, size))
            marks = told[4:].reshape(7, 2) + _ANCHORS[n]
            turn = _towards(marks[0], marks[2])                 # from the wrist to where the middle finger begins
            away = 0.5 * float(told[3])                         # the hand is above its palm
            middle = (np.array([x + math.sin(turn) * away, y - math.cos(turn) * away]) * _SEES - (left, top)) / scale
            out.append(Place(float(middle[0]), float(middle[1]), size * 2.6 * _SEES / scale, turn))
        return out

    def points(self, picture: np.ndarray, place: Place) -> tuple[Optional[np.ndarray], float]:
        """The points of the hand in that square, in pixels of the picture; None when there is none."""
        import cv2
        if not (8 <= place.side < 8 * max(picture.shape)):
            return None, 0.0
        each = place.side / _LAYS
        c, s = math.cos(place.turn) * each, math.sin(place.turn) * each
        half = _LAYS / 2
        back = np.array([[c, -s, place.x - c * half + s * half], [s, c, place.y - s * half - c * half]])       # from the square to the picture
        piece = cv2.warpAffine(picture, back, (_LAYS, _LAYS), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        laid, sure, *_ = self._hand(piece[None, ..., ::-1].astype(np.float32) / 255)
        sure = float(sure.reshape(-1)[0])
        if sure < HAND_SURE:
            return None, sure
        laid = laid.reshape(21, 3)
        xy = laid[:, :2] @ back[:, :2].T + back[:, 2]
        return np.concatenate([xy, laid[:, 2:] * each], 1), sure
