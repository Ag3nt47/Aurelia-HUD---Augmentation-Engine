"""The small networks she can add: finding things in a picture, reading what is written on them, clearing them up.

All of them run on the processor, so the graphics card stays free, and on few threads. A network is read when it is
first wanted and let go after a while without it.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import numpy as np

from .. import quiet
from . import apart, card, scripts, signs
from .abilities import Abilities

log = logging.getLogger(__name__)

Box = tuple[int, int, int, int]                 # left, top, width, height


@dataclass(frozen=True)
class Seen:
    """One thing in a picture."""

    name: str
    score: float
    box: Box


@dataclass(frozen=True)
class Written:
    """One piece of lettering in a picture, at whatever angle it stands."""

    text: str
    score: float
    middle: tuple[float, float]
    size: tuple[float, float]
    tilt: float

    @property
    def box(self) -> Box:
        a, b, t = *self.size, math.radians(self.tilt)
        w, h = abs(a * math.cos(t)) + abs(b * math.sin(t)), abs(a * math.sin(t)) + abs(b * math.cos(t))
        return round(self.middle[0] - w / 2), round(self.middle[1] - h / 2), round(w), round(h)


class Nets:
    REST_S = 180.0

    def __init__(self, abilities: Abilities, threads: int = 2) -> None:
        self.abilities, self.threads = abilities, threads
        self._held: dict[tuple[str, str, bool], Any] = {}
        self._lock, self._used = threading.RLock(), 0.0
        self._opening: dict[tuple[str, str, bool], threading.Lock] = {}
        self._views: dict[tuple, tuple[np.ndarray, list, int]] = {}        # each part that was looked at for lettering: how it looked, what was found, and how often that was taken again
        self.unread: deque = deque(maxlen=8)        # lettering that was there and could not be read well: it may be in letters another reader knows

    def _net(self, key: str, name: str, soon: bool = False) -> Any:
        which = key, name, soon
        with self._lock:
            self._used = time.monotonic()
            if which in self._held:
                return self._held[which]
            opening = self._opening.setdefault(which, threading.Lock())
        # Each has a lock of its own: with one for all of them, signs were neither found nor read while the network for clothes was being
        # opened, and on a busy computer that is half a minute.
        with opening:
            with self._lock:
                if which in self._held:
                    return self._held[which]
            path = self.abilities.file(key, name)
            made = card.session(path, lambda: self._on_processor(path, soon))
            with self._lock:
                self._used = time.monotonic()
                self._held[which] = made
            return made

    _light: Optional[bool] = None               # whether the light finder is the quicker one here; not known yet

    def _on_processor(self, path: Path, soon: bool) -> Any:
        """Opened for the processor. The finder of lettering has a lighter build for that, which takes half the time there and finds the
        same; a graphics card is quicker with the whole one. Where the light one cannot be opened, the whole one does."""
        def opened(file: Path) -> Any:
            return apart.session(file, self.threads, soon, lambda: apart.load(str(file), self.threads, False, quiet.SOON if soon else quiet.LOWEST))
        if path.name != WHERE or not LIGHT.is_file() or Nets._light is False:
            return opened(path)
        try:
            light = opened(LIGHT)
            if Nets._light is None:
                # Processors differ: one without instructions for 8 bits may be slower with it. Each computer is asked once a start.
                whole = opened(path)
                took = _quickest(light, whole)
                Nets._light = took[0] <= took[1]
                log.info("Finding lettering: %.0f ms with the light network, %.0f ms with the whole one", 1000 * took[0], 1000 * took[1])
                return light if Nets._light else whole
            return light
        except Exception as error:              # the library's own kinds of error, and it has many
            log.warning("The light finder of lettering could not be used: %s", error)
            Nets._light = False
        return opened(path)

    def rest(self, after_s: Optional[float] = None) -> None:
        """Gives the memory back when nothing was asked for a while."""
        with self._lock:
            if self._held and time.monotonic() - self._used >= (self.REST_S if after_s is None else after_s):
                self._held.clear()

    # -- each thing in a picture
    def things(self, picture: np.ndarray, least: float = 0.4, soon: bool = False) -> list[Seen]:
        """Where things are, the surest first. The names are rough: a lion may be called a bear. ``soon``: it goes by and will be gone."""
        return self._find(self._net("finder", "finder.onnx", soon), _OBJECTS, picture, least, quiet.SOON if soon else quiet.LOWEST)

    def moving(self, picture: np.ndarray, least: float = 0.18) -> list[Seen]:
        """The same, several times a second, for what plays: it knows 80 kinds of things. The smallest network of
        its family was used once and took under half the time: of 21 people who stood large in eleven street pictures it saw none, this one all.

        It is given the picture in its own shape. Pulled to a square, a wide one took more than twice as long (0.45 s and 0.20 s) and
        showed no more: 91 and 90 of 100 people and cars in twelve street pictures."""
        return self._find(self._net("tracker", "following.onnx", True), _COMMON, picture, least, quiet.SOON, _as_wide(picture))

    @staticmethod
    def _find(net: Any, called: tuple[str, ...], picture: np.ndarray, least: float, level: int = quiet.LOWEST, size: tuple[int, int] = (640, 640)) -> list[Seen]:
        import cv2
        height, width = picture.shape[:2]
        given = cv2.resize(picture, size)[..., 2::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        with quiet.counting(level):
            logits, boxes = net.run(["logits", "pred_boxes"], {net.get_inputs()[0].name: given})
        scores = 1 / (1 + np.exp(-logits[0]))
        names, best = scores.argmax(1), scores.max(1)
        out: list[Seen] = []
        for n in np.argsort(-best):
            if best[n] < least:
                break
            cx, cy, w, h = boxes[0][n]
            box = _inside((cx - w / 2) * width, (cy - h / 2) * height, w * width, h * height, width, height)
            if box and not any(_shared(box, other.box) > 0.7 for other in out):
                out.append(Seen(called[int(names[n])] if int(names[n]) < len(called) else "", float(best[n]), box))
        return out

    # -- the number plate on a car
    def plates(self, picture: np.ndarray, least: float = 0.3) -> list[tuple[int, int, int, int, float]]:
        """Where number plates are in a picture and how sure of each, the surest first: left, top, width and height in the picture's own pixels.

        Only where. This network cannot read, and what it finds is not handed to one that can. It squashes the picture to a
        square, so it wants a square piece with the car in it: a plate that is small in a whole street is missed."""
        import cv2
        height, width = picture.shape[:2]
        given = cv2.resize(picture, (640, 640))[..., 2::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        with quiet.counting(quiet.SOON):
            scores, boxes = self._net("plates", "plates.onnx", True).run(["scores", "boxes"], {"pixel_values": given})
        out: list[tuple[int, int, int, int, float]] = []
        for n in np.argsort(-scores[0, :, 0]):
            if scores[0, n, 0] < least:
                break
            cx, cy, w, h = boxes[0][n]
            box = _inside((cx - w / 2) * width, (cy - h / 2) * height, w * width, h * height, width, height)
            if box and not any(_shared(box, other[:4]) > 0.5 for other in out):
                out.append((*box, float(scores[0, n, 0])))
        return out

    # -- a thing by its name
    def seek(self, picture: np.ndarray, names: Iterable[str], least: float = 0.27, each: int = 3, soon: bool = False) -> list[Seen]:
        """Takes some seconds, whatever the number of names. ``soon``: somebody waits for it."""
        import cv2
        from tokenizers import Tokenizer
        names = list(names)
        height, width = picture.shape[:2]
        side = max(height, width)
        square = np.full((side, side, 3), 127, np.uint8)
        square[:height, :width] = picture[..., :3]
        given = cv2.resize(square, (960, 960), interpolation=cv2.INTER_AREA if side > 960 else cv2.INTER_LINEAR)[..., ::-1].astype(np.float32) / 255
        given = ((given - np.array([0.48145466, 0.4578275, 0.40821073], np.float32)) / np.array([0.26862954, 0.26130258, 0.27577711], np.float32)).transpose(2, 0, 1)[None]
        words = Tokenizer.from_file(str(self.abilities.file("seeker", "words.json")))
        ids = np.zeros((len(names), 16), np.int64)
        mask = ids.copy()
        for row, name in enumerate(names):
            found = [i for i in words.encode(f"a photo of a {name}").ids if i][:16]
            ids[row, :len(found)], mask[row, :len(found)] = found, 1
        with quiet.counting(quiet.SOON if soon else quiet.LOWEST):
            logits, boxes = self._net("seeker", "seeker.onnx", soon).run(["logits", "pred_boxes"], {"input_ids": ids, "attention_mask": mask, "pixel_values": given})
        scores, out = 1 / (1 + np.exp(-logits[0].astype(np.float32))), []
        for column, name in enumerate(names):
            kept: list[Seen] = []
            for n in np.argsort(-scores[:, column])[:40]:
                if scores[n, column] < least or len(kept) >= each:
                    break
                if scores[n].argmax() != column:                # it looks more like another of the names
                    continue
                cx, cy, w, h = boxes[0][n] * side
                box = _inside(cx - w / 2, cy - h / 2, w, h, width, height)
                if box and not any(_shared(box, other.box) > 0.4 for other in kept):
                    kept.append(Seen(name, float(scores[n, column]), box))
            out += kept
        return sorted(out, key=lambda s: -s.score)

    # -- what is written on things
    def writing(self, picture: np.ndarray, least: float = 0.6, longest: int = 1280, letters: str = "", known: Optional[Callable[[Box], bool]] = None, soon: bool = False,
                fine: bool = False, traces: Optional[list] = None,
                seen: Optional[Callable[[list[Box]], None]] = None) -> list[Written]:
        """``seen``: told where lettering stands before any of it is read. ``traces``: gets the chart of where lettering may be, over the whole of the picture. ``letters``: another reader that is asked as well, for the letters of the country this is in. ``known``: tells of a place
        that what stands there was read well already, and need not be read again. ``soon``: it goes by and will be gone. ``fine``: what is not read well is given to the large, slow reader."""
        import cv2
        height, width = picture.shape[:2]
        scale = min(longest / max(height, width), 4.0)
        tall, wide = (max(32, round(v * scale / 32) * 32) for v in (height, width))
        given = (cv2.resize(picture[..., :3], (wide, tall), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC).astype(np.float32) / 255 - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        with quiet.counting(quiet.SOON if soon else quiet.LOWEST):
            chart = self._net("reader", "where.onnx", soon).run(None, {"x": given.transpose(2, 0, 1)[None]})[0][0, 0]
        if traces is not None:
            traces.append(chart)
        out, doubtful, there, lost = [], [], [], []
        for outline in cv2.findContours((chart > 0.3).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0][:200]:
            if len(outline) < 4:
                continue
            (cx, cy), (a, b), tilt = cv2.minAreaRect(outline)
            if a < b:
                a, b, tilt = b, a, tilt + 90
            tilt = tilt - 180 if tilt > 90 else tilt
            if b < 4:
                continue
            x, y, w, h = cv2.boundingRect(outline)
            mask = np.zeros((h, w), np.uint8)
            cv2.fillPoly(mask, [outline - (x, y)], 1)
            if float(chart[y:y + h, x:x + w][mask > 0].mean()) < 0.5:
                continue
            more = 1.5 * a * b / (a + b)
            there.append(((cx * width / wide, cy * height / tall), ((a + more) * width / wide, (b + more) * height / tall), tilt, (x, y, mask)))
        there.sort(key=lambda one: -one[1][1])              # the largest first: those are looked at, and read the soonest
        if seen is not None and there:
            seen([Written("", 0.0, *one[:3]).box for one in there])
        for middle, size, tilt, spot in there:
            if known is not None and known(Written("", 0.0, middle, size, tilt).box):
                continue
            strip = _cut(picture, middle, size, tilt)
            # "36" on a car is taller than it is wide. Read along its longer side it lay on its side, and was no number at all.
            stands = abs(tilt) > 45 and size[0] < STUBBY * size[1]
            if stands:
                upright = tilt - 90 if tilt > 0 else tilt + 90
                standing = _cut(picture, middle, (size[1], size[0]), upright)
                text, score = self.line(standing, turned=False, letters=letters, soon=soon)
                if score < SURE:
                    other, good = self.line(strip, letters=letters, soon=soon)
                    stands = not good > score + 0.1
                    text, score = (text, score) if stands else (other, good)
                if stands:
                    strip, size, tilt = standing, (size[1], size[0]), upright
            else:
                text, score = self.line(strip, letters=letters, soon=soon)
            if score < scripts.UNREAD and strip.shape[0] >= 12 and strip.shape[1] >= 1.5 * strip.shape[0]:
                self.unread.append((strip, score))
            if text and (score >= least or fine and score >= least - 0.25):
                out.append(Written(text, score, middle, size, tilt))
                if fine and score < SURE:
                    doubtful.append((size[1], len(out) - 1, strip))
            if fine and (score < SURE or len(text) == 1 and size[0] > 1.8 * size[1]):          # one letter cannot be twice as long as it is wide
                lost.append((min(size), len(out) - 1 if out and out[-1].middle == middle else None, Written(text, score, middle, size, tilt), spot))
        for _, n, strip in sorted(doubtful, key=lambda one: -one[0])[:FINE_LINES]:
            text, score = self.finer(strip, out[n].score, soon)
            if text:
                out[n] = replace(out[n], text=text, score=score)
        # What stands in a column, and boards at the side of the street that are seen from their edge: the largest few are laid out level and read again.
        slow = [one for one in lost if one[0] >= LEAST_TALL and (one[1] is None or out[one[1]].score < SURE or len(out[one[1]].text) == 1) and (5 < abs(one[2].tilt) or one[2].size[0] < 2.5 * one[2].size[1])]
        for _, n, one, (x, y, mask) in sorted(slow, key=lambda one: -one[0])[:AGAIN] if self.abilities.has("reader_fine") else ():
            down, along = np.nonzero(mask)
            text, score = signs.again(lambda strip: self._line("reader", strip, False, soon), lambda strip: self._line("reader_fine", strip, False, soon), picture, np.stack([(along + x) * width / wide, (down + y) * height / tall], 1))
            if text and (n is None or score > out[n].score + 0.05 or len(out[n].text) == 1 < len(text)):
                one = replace(one, text=text, score=score)
                if n is None:
                    out.append(one)
                else:
                    out[n] = one
        out = [one for one in out if one.score >= least]
        return sorted(out, key=lambda w: (round(w.middle[1] / 12), w.middle[0]))

    def street(self, picture: np.ndarray, turn: int, least: float = 0.6, known: Optional[Callable[[Box], bool]] = None, both: bool = True, **more: Any) -> list[Written]:
        """One of the looks at a street that goes by: the whole picture, and by turns its left or its right part from nearer. What is
        small, far away or in the dark is found only there. What the first look read well is not read again in the second.
        Every third turn the second look is from afar instead, for the largest boards. Without ``both`` it is one or the other, for a slow computer."""
        height, width = picture.shape[:2]
        found: list[Written] = []
        if both or turn % 2 == 0:
            found = self.writing(clearer(picture), least, longest=1600 if max(height, width) >= 1500 else 1280, known=known, **more)
            if not both:
                return found
        step = (turn if both else turn // 2) % (len(STREET) + 1)
        from_afar = step == len(STREET)         # letters a hand high are taken for shapes, unless the picture is looked at small
        x0, x1, y1 = (0.0, 1.0, 1.0) if from_afar else STREET[step]
        left, right, bottom = round(x0 * width), round(x1 * width), round(y1 * height)
        there = [one.box for one in found if one.score >= 0.9]

        def seen(box: Box) -> bool:
            box = (box[0] + left, *box[1:])
            return any(_shared(box, other) > 0.4 for other in there) or known is not None and known(box)
        # What the cut through the picture goes through is half a word, and read whole at another turn.
        near = [replace(one, middle=(one.middle[0] + left, one.middle[1])) for one in self.writing(clearer(picture[:bottom, left:right]), least, longest=800 if from_afar else 1280, known=seen, **more)
                if (left == 0 or one.box[0] > 6) and (right == width or one.box[0] + one.box[2] < right - left - 6) and one.box[1] + one.box[3] < bottom - 4]
        better = [one for one in near if all(one.score >= other.score or _shared(one.box, other.box) < 0.3 for other in found)]
        return [one for one in found if all(_shared(one.box, other.box) < 0.3 for other in better)] + better

    def lettering(self, picture: np.ndarray, longest: int = 480, part: Optional[int] = None) -> list[tuple[int, int, int, int]]:
        """Only where something is written, and not what: quick enough for a car that drives by. Boxes in the picture's own pixels.
        ``part``: only the left (0) or the right part (1) of a street, from nearer: of 60 small signs in a street at 1280x720 the whole
        picture showed 27, and the two parts 39, each in the same time."""
        import cv2
        if part is not None:
            x0, x1, y1 = STREET[part % len(STREET)]
            left, right, bottom = round(x0 * picture.shape[1]), round(x1 * picture.shape[1]), round(y1 * picture.shape[0])
            # What the cut goes through is half a sign: it is whole in the other part.
            return [(x + left, y, w, h) for x, y, w, h in self.lettering(picture[:bottom, left:right], longest) if (left == 0 or x > 2) and (right == picture.shape[1] or x + w < right - left - 2)]
        height, width = picture.shape[:2]
        scale = min(longest / max(height, width), 4.0)
        tall, wide = (max(32, round(v * scale / 32) * 32) for v in (height, width))
        given = (cv2.resize(picture[..., :3], (wide, tall), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC).astype(np.float32) / 255 - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        with quiet.counting():
            chart = self._net("reader", "where.onnx").run(None, {"x": given.transpose(2, 0, 1)[None]})[0][0, 0]
        out = []
        for outline in cv2.findContours((chart > 0.3).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0][:200]:
            x, y, w, h = cv2.boundingRect(outline)
            if w < 6 or h < 4:
                continue
            # Within its outline, and not its upright box: a line that climbs fills little of that one, and was thrown away.
            mask = np.zeros((h, w), np.uint8)
            cv2.fillPoly(mask, [outline - (x, y)], 1)
            if float(chart[y:y + h, x:x + w][mask > 0].mean()) < 0.5:
                continue
            grow = 0.75 * w * h / (w + h)           # the chart marks the middle of the letters: the strip is larger
            out.append((round((x - grow) * width / wide), round((y - grow) * height / tall), round((w + 2 * grow) * width / wide), round((h + 2 * grow) * height / tall)))
        return out

    def spots(self, picture: np.ndarray, turn: int, carriers: Iterable[tuple] = ()) -> list[Box]:
        """Where lettering stands, in one of four looks that take turns, each in about a third of a second. ``carriers``: the vehicles in it,
        each (number, name, box). Every turn has a look at the whole street from afar, and one at a fourth of it from nearer: see ``LOOKS``.

        The detector weighs a place by all that is around it, so a small cut shows lettering that the whole picture at the same size does not:
        letters a hand high on the side of a near tram were in no look at the whole street, however fine. Four cuts of a fourth showed more
        than two of a half at a larger scale, and fewer windows."""
        height, width = picture.shape[:2]
        long = max(height, width)
        views = [((left, top, right, bottom), size / long, soft) for left, top, right, bottom, size, soft in LOOKS[turn % len(LOOKS)]]
        sides = sorted((one[2] for one in carriers if max(one[2][2:]) >= 0.25 * width), key=lambda box: -box[2] * box[3])[:2]
        if sides and turn % 2 == 0:
            # The nearest vehicle, and after it the second, or else the lower half of the first, where the advertisements are.
            x, y, w, h = sides[0] if turn % 4 == 0 else sides[-1]
            top = y + 0.45 * h if turn % 4 == 2 and len(sides) == 1 else y
            cut = tuple(min(1.0, max(0.0, v)) for v in ((x - 0.03 * w) / width, (top - 0.03 * h) / height, (x + 1.03 * w) / width, (y + 1.03 * h) / height))
            side = max((cut[2] - cut[0]) * width, (cut[3] - cut[1]) * height)
            if (cut[2] - cut[0]) * width >= 48 and (cut[3] - cut[1]) * height >= 48:
                views.append((cut, min(2.0, SIDE / side), False))
        found: list[tuple[Box, float]] = []
        for cut, scale, soft in views:
            found += self._spots_in(picture, cut, scale, soft)
        return [box for box, sure in _one_each(found) if sure >= CERTAIN or self._is_lettering(picture, box)]

    def _spots_in(self, picture: np.ndarray, cut: tuple[float, float, float, float], scale: float, soft: bool) -> list[tuple[Box, float]]:
        """Boxes in the whole picture's pixels, with how sure the detector is of each."""
        import cv2
        height, width = picture.shape[:2]
        left, top, right, bottom = round(cut[0] * width), round(cut[1] * height), round(cut[2] * width), round(cut[3] * height)
        piece = picture[top:bottom, left:right]
        view, small = (cut, round(scale, 3), soft, height, width), _glance(piece)
        before = self._views.get(view)
        if before is not None and before[2] < KEPT and _unmoved(before[0], small):
            self._views[view] = before[0], before[1], before[2] + 1
            return list(before[1])              # nothing has moved there since: what was found stands there still
        chart = self._chart(piece, scale, soft=max(0.8, 3.0 * max(height, width) / 1920 * scale) if soft else 0.0)
        tall, wide = chart.shape
        across, down = piece.shape[1] / wide, piece.shape[0] / tall
        out: list[tuple[Box, float]] = []
        for outline in cv2.findContours((chart > 0.3).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0][:200]:
            (_, _), (a, b), lean = cv2.minAreaRect(outline)
            if a < b:
                a, b, lean = b, a, lean + 90
            lean = lean - 180 if lean > 90 else lean
            x, y, w, h = cv2.boundingRect(outline)
            if len(outline) < 4 or b < 3:
                continue
            # What a cut goes through is half a word, and whole in another look.
            if x <= 1 and left > 0 or y <= 1 and top > 0 or x + w >= wide - 1 and right < width or y + h >= tall - 1 and bottom < height:
                continue
            mask = np.zeros((h, w), np.uint8)
            cv2.fillPoly(mask, [outline - (x, y)], 1)
            sure = float(chart[y:y + h, x:x + w][mask > 0].mean())
            if sure < 0.5:
                continue
            grow = 0.75 * a * b / (a + b)
            box = _inside((x - grow) * across + left, (y - grow) * down + top, (w + 2 * grow) * across, (h + 2 * grow) * down, width, height)
            if box and max(box[2:]) >= 12:
                if a > 1.8 * b and LEANS <= abs(lean) <= 45:
                    box = Spot(box, lean, ((a + 2 * grow) * across, (b + 2 * grow) * down))
                out.append((box, sure if cv2.contourArea(outline) >= 0.6 * a * b else min(sure, CERTAIN - 0.01)))
        self._views.pop(view, None)
        self._views[view] = small, list(out), 0
        while len(self._views) > 24:
            self._views.pop(next(iter(self._views)))
        return out

    def _is_lettering(self, picture: np.ndarray, box: Box) -> bool:
        """A quick look of the reader, a hundredth of a second, at what the detector was not sure of: in a window, a wheel or a lamp it sees
        no sign at all. Those are about as wide as high; a long box it is blind to is mostly blurred lettering, and what stands on end it
        cannot judge, so both stay."""
        x, y, w, h = box
        return not 0.6 * h < w < 2.2 * h or self._line("reader", picture[y:y + h, x:x + w], False, False)[1] > 0.0

    def _chart(self, picture: np.ndarray, scale: float, soft: float = 0.0) -> np.ndarray:
        """How likely there is lettering, for each point of the picture at that scale. ``soft``: sharpened first, by what is blurred that wide."""
        import cv2
        tall, wide = (max(32, round(v * scale / 32) * 32) for v in picture.shape[:2])
        given = cv2.resize(picture[..., :3], (wide, tall), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        if soft:
            given = clearer(given)
            given = cv2.addWeighted(given, 2.0, cv2.GaussianBlur(given, (0, 0), soft), -1.0, 0)
        given = (given.astype(np.float32) / 255 - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        with quiet.counting():
            return self._net("reader", "where.onnx").run(None, {"x": given.transpose(2, 0, 1)[None]})[0][0, 0]

    def line(self, strip: np.ndarray, turned: bool = True, letters: str = "", soon: bool = False) -> tuple[str, float]:
        """One line of lettering, already cut out and level. Either way up. With ``letters`` the reader of a country reads it too, and is
        believed where it is about as sure: it knows the accents, or a script the other has never seen. ``letters`` may name several, with
        gaps between them: each further one is asked only where the line is not read well yet."""
        best = self._line("reader", strip, turned, soon)
        for n, one in enumerate(letters.split()):
            if self.abilities.has(f"reader_{one}") and (n == 0 or best[1] < SURE):
                other = self._line(f"reader_{one}", strip, turned, soon)
                if other[0] and other[1] >= best[1] - 0.06:
                    best = other
        return best

    def finer(self, strip: np.ndarray, before: float, soon: bool = False) -> tuple[str, float]:
        """The large, slow reader's word on a line the quick one was not sure of. ("", 0) when it has nothing better.
        It is right more often than the quick one, and says so less loudly."""
        if not self.abilities.has("reader_fine"):
            return "", 0.0
        text, score = self._line("reader_fine", strip, False, soon)
        return (text, score) if text and score >= max(0.6, before - 0.15) else ("", 0.0)

    def _line(self, reader: str, strip: np.ndarray, turned: bool, soon: bool) -> tuple[str, float]:
        import cv2
        best = ("", 0.0)
        for piece in (strip, cv2.rotate(strip, cv2.ROTATE_180)) if turned else (strip,):
            if best[1] >= CLEAR:
                break                           # it reads well as it is: nobody hangs a sign upside down
            wide = max(48, min(1200, round(48 * piece.shape[1] / piece.shape[0])))
            given = (cv2.resize(piece[..., :3], (wide, 48), interpolation=cv2.INTER_AREA if piece.shape[0] > 48 else cv2.INTER_CUBIC).astype(np.float32) / 255 - 0.5) / 0.5
            with quiet.counting(quiet.SOON if soon else quiet.LOWEST):
                net = self._net(reader, "what.onnx", soon)
                said = net.run(None, {net.get_inputs()[0].name: given.transpose(2, 0, 1)[None]})[0][0]
            signs, sure = said.argmax(1), said.max(1)
            at = [n for n in range(len(signs)) if signs[n] and (n == 0 or signs[n] != signs[n - 1])]
            letters = _signs(self.abilities.file(reader, "signs.yml"))
            text = "".join(letters[signs[n]] if signs[n] < len(letters) else "" for n in at)
            score = float(np.mean([sure[n] for n in at])) if at else 0.0
            if score > best[1]:
                best = (scripts.in_order(" ".join(text.split())), score)
        return best

    # -- clearer
    def sharpen(self, picture: np.ndarray, largest: int = 420) -> np.ndarray:
        """Four times the size. What it adds is a likely guess, not something that was seen."""
        import cv2
        height, width = picture.shape[:2]
        if max(height, width) > largest:
            scale = largest / max(height, width)
            picture = cv2.resize(picture, (max(8, round(width * scale)), max(8, round(height * scale))), interpolation=cv2.INTER_AREA)
        given = picture[..., 2::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        with quiet.counting():
            out = self._net("sharpener", "sharpener.onnx").run(None, {"input": given})[0][0]
        return (np.clip(out, 0, 1) * 255).round().astype(np.uint8).transpose(1, 2, 0)[..., ::-1].copy()


@lru_cache(4)
def _signs(path: Path) -> list[str]:
    """The letters the reader knows, in its order."""
    out, on = [""], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not on:
            on = line.strip() == "character_dict:"
            continue
        found = re.match(r"\s*- (.*)$", line)
        if not found:
            break
        sign = found[1]
        if len(sign) > 2 and sign[0] == sign[-1] and sign[0] in "'\"":
            sign = sign[1:-1].replace("''", "'") if sign[0] == "'" else sign[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        out.append(sign)
    return [*out, " "]


def _quickest(*networks: Any) -> list[float]:
    """The shortest time each takes for the same small picture, in seconds. By turns, so that a busy moment meets all of them."""
    given, took = {"x": np.zeros((1, 3, 384, 640), np.float32)}, [math.inf] * len(networks)
    for turn in range(4):
        for n, network in enumerate(networks):
            began = time.perf_counter()
            network.run(None, given)
            if turn:                            # the first one still sets things up
                took[n] = min(took[n], time.perf_counter() - began)
    return took


def clearer(picture: np.ndarray) -> np.ndarray:
    """A dim picture with its contrasts brought out. One in daylight is given back as it is."""
    import cv2
    if float(np.median(picture[::8, ::8, :3])) >= DIM:
        return picture
    parts = cv2.cvtColor(np.ascontiguousarray(picture[..., :3]), cv2.COLOR_BGR2LAB)
    parts[..., 0] = cv2.createCLAHE(2.0, (8, 8)).apply(parts[..., 0])
    return cv2.cvtColor(parts, cv2.COLOR_LAB2BGR)


def _as_wide(picture: np.ndarray, longest: int = 640) -> tuple[int, int]:
    """The width and height a picture is given to the quick finder in: its own shape, in steps of 32, which that network needs."""
    height, width = picture.shape[:2]
    wide, tall = (max(256, 32 * math.ceil(longest * side / max(height, width) / 32)) for side in (width, height))
    return wide, tall


def _glance(piece: np.ndarray) -> np.ndarray:
    """A part of the picture at a glance, grey and small: enough to see whether anything in it has changed."""
    import cv2
    small = cv2.resize(piece[::4, ::4].copy(), (128, 72), interpolation=cv2.INTER_AREA)
    return small.mean(axis=2).astype(np.float32) if small.ndim == 3 else small.astype(np.float32)


def _unmoved(before: np.ndarray, now: np.ndarray) -> bool:
    """Whether it is the same view still. One sign that lights up, or a car that drives in, is a change of a few of its points."""
    return int((np.abs(before - now) > MOVED).sum()) < 4


class Spot(tuple):
    """A box, left, top, width and height, that also knows how the lettering in it leans, and how long and tall it is along its own line."""

    lean: float
    size: tuple[float, float]

    def __new__(cls, box: Iterable[float], lean: float = 0.0, size: tuple[float, float] = (0.0, 0.0)) -> "Spot":
        made = super().__new__(cls, box)
        made.lean, made.size = lean, size
        return made

    def scaled(self, by: float) -> "Spot":
        return Spot((v * by for v in self), self.lean, (self.size[0] * by, self.size[1] * by))


def level(picture: np.ndarray, middle: tuple[float, float], size: tuple[float, float], lean: float) -> np.ndarray:
    """A line that leans, laid level: an upright piece around it has the line above it and the one below in it as well."""
    reach = int(np.hypot(*size) / 2) + 4                # only what is around it is turned, and not the whole picture
    left, top = max(0, int(middle[0]) - reach), max(0, int(middle[1]) - reach)
    piece = picture[top:int(middle[1]) + reach, left:int(middle[0]) + reach]
    return _cut(piece, (middle[0] - left, middle[1] - top), size, lean) if min(piece.shape[:2], default=0) > 3 else piece


def _cut(picture: np.ndarray, middle: tuple[float, float], size: tuple[float, float], tilt: float) -> np.ndarray:
    import cv2
    wide, tall = max(4, round(size[0])), max(4, round(size[1]))
    turn = cv2.getRotationMatrix2D(middle, tilt, 1.0)
    turn[:, 2] += (wide / 2 - middle[0], tall / 2 - middle[1])
    return cv2.warpAffine(picture, turn, (wide, tall), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _inside(x: float, y: float, w: float, h: float, width: int, height: int) -> Optional[Box]:
    left, top = max(0, round(x)), max(0, round(y))
    right, bottom = min(width, round(x + w)), min(height, round(y + h))
    return (left, top, right - left, bottom - top) if right - left > 3 and bottom - top > 3 else None


def _one_each(found: list[tuple[Box, float]]) -> list[tuple[Box, float]]:
    """Several looks at one piece of lettering make one box, and the letters of one word, found each by itself, as well. Lines and words
    that a look from afar took for one stay apart where another look told them apart."""
    left = sorted(found, key=lambda one: one[0][2] * one[0][3])
    out: list[tuple[Box, float]] = []
    while left:
        box, sure = left.pop()                  # the largest that is left
        x, y, w, h = box
        within = [one for one in left if _common(one[0], box) > 0.6]
        rows = sorted((one for one in within if one[0][2] > 0.35 * w and one[0][3] < 0.6 * h), key=lambda one: one[0][1])
        if any(b[0][1] > a[0][1] + 0.7 * a[0][3] for a, b in zip(rows, rows[1:])):
            continue
        left = [one for one in left if one not in within]
        sure = max([sure, *(one[1] for one in within)])
        words: list[tuple[Box, float]] = []
        for one in sorted((one for one in within if one[1] >= 0.95 and one[0][2] < 0.8 * w and one[0][3] > 0.6 * h), key=lambda one: -one[0][2]):
            if all(_common(one[0], word[0]) < 0.25 for word in words):
                words.append(one)
        if words:
            # What is left and right of them was seen too, if only together with them.
            words.sort(key=lambda one: one[0][0])
            ends = [x, *(edge for (a, _, c, _), _ in words for edge in (a, a + c)), x + w]
            out += words + [((a, y, b - a, h), sure) for a, b in zip(ends[::2], ends[1::2]) if b - a > 0.5 * h]
        else:
            out.append((box, sure))
    out.sort(key=lambda one: one[0][0])
    joined: list[tuple[Box, float]] = []
    for box, sure in out:
        x, y, w, h = box
        for n, ((ox, oy, ow, oh), other) in enumerate(joined):
            level = min(y + h, oy + oh) - max(y, oy) > 0.65 * min(h, oh) and max(h, oh) < 1.5 * min(h, oh)
            if level and x - (ox + ow) < 0.3 * min(h, oh) and min(w, ow) < 1.2 * max(h, oh):
                top = min(y, oy)
                joined[n] = (min(x, ox), top, max(x + w, ox + ow) - min(x, ox), max(y + h, oy + oh) - top), max(sure, other)
                break
        else:
            joined.append((box, sure))
    return sorted(joined, key=lambda one: -one[0][2] * one[0][3])


def _common(a: Box, b: Box) -> float:
    """How much of the smaller one lies within the larger."""
    wide, tall = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, wide) * max(0, tall) / max(1, min(a[2] * a[3], b[2] * b[3]))


def _shared(a: Box, b: Box) -> float:
    wide, tall = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    both = max(0, wide) * max(0, tall)
    return both / (a[2] * a[3] + b[2] * b[3] - both)


#: What the finder was taught to look for, in its order.
#: What the quick finder knows, in its order.
WHERE, LIGHT = "where.onnx", Path(__file__).resolve().parents[1] / "data" / "where8.onnx"      # see tools/build_where8.py
STREET = ((0.0, 0.56, 0.8), (0.44, 1.0, 0.8))         # from, to and how far down: signs do not lie on the road
#: The looks of ``spots``, by turns: left, top, right and bottom of a cut, how long the whole picture would be at its scale, and whether it is
#: sharpened, which helps from afar only. Corners across from each other come one after the other, and the road is left to the look from afar.
_AFAR, _FARTHER = (0.0, 0.0, 1.0, 1.0, 640, True), (0.0, 0.0, 1.0, 1.0, 480, False)
LOOKS = ((_AFAR, (0.0, 0.0, 0.52, 0.45, 1920, False)),
         (_FARTHER, (0.48, 0.4, 1.0, 0.85, 1920, False), (0.0, 0.0, 0.56, 0.56, 691, False), (0.44, 0.0, 1.0, 0.56, 691, False)),
         (_AFAR, (0.48, 0.0, 1.0, 0.45, 1920, False)),
         (_FARTHER, (0.0, 0.4, 0.52, 0.85, 1920, False), (0.0, 0.44, 0.56, 1.0, 691, False), (0.44, 0.44, 1.0, 1.0, 691, False)))
SIDE = 640                      # pixels: how long the side of a near vehicle is shown to the detector
KEPT, MOVED = 3, 12.0            # so many looks at a part in which nothing moves go by what was found there last; a point is another one by so much of 255
LEANS = 3.0                     # degrees: what leans less is read as it stands
CERTAIN = 0.93                  # the detector is as sure as this of nearly everything that can be read, and of half of what is none
DIM = 95                        # of 255: a street in the shade or in the evening
AGAIN, LEAST_TALL = 3, 14       # so many are straightened and read again, and no smaller ones
FINE_LINES = 4                  # of one sign, the largest: a menu is not a name
STUBBY = 3.4                    # a piece no longer than this for its height may be two figures that stand, and not a word that lies
CLEAR = 0.85                    # read this well, it is not tried the other way up
SURE = 0.93                     # lettering read this well is right; below it the large reader is asked
_COMMON = tuple(" ".join(name.split()).capitalize() for name in """person|bicycle|car|motorcycle|airplane|bus|train|truck|boat|traffic light|fire hydrant|stop sign|
parking meter|bench|bird|cat|dog|horse|sheep|cow|elephant|bear|zebra|giraffe|backpack|umbrella|handbag|
tie|suitcase|frisbee|skis|snowboard|sports ball|kite|baseball bat|baseball glove|skateboard|surfboard|
tennis racket|bottle|wine glass|cup|fork|knife|spoon|bowl|banana|apple|sandwich|orange|broccoli|carrot|
hot dog|pizza|donut|cake|chair|couch|potted plant|bed|dining table|toilet|television|laptop|mouse|remote|
keyboard|cell phone|microwave|oven|toaster|sink|refrigerator|book|clock|vase|scissors|teddy bear|
hair drier|toothbrush""".split("|"))

_OBJECTS = tuple(" ".join(name.split()) for name in """None|Person|Sneakers|Chair|Other Shoes|Hat|Car|Lamp|Glasses|Bottle|Desk|Cup|Street Lights|Cabinet/shelf|Handbag/Satchel|Bracelet|Plate|Picture/Frame|Helmet|Book|Gloves|Storage
box|Boat|Leather Shoes|Flower|Bench|Potted Plant|Bowl/Basin|Flag|Pillow|Boots|Vase|Microphone|Necklace|Ring|SUV|Wine Glass|Belt|Monitor/TV|Backpack|Umbrella|Traffic
Light|Speaker|Watch|Tie|Trash bin Can|Slippers|Bicycle|Stool|Barrel/bucket|Van|Couch|Sandals|Basket|Drum|Pen/Pencil|Bus|Wild Bird|High Heels|Motorcycle|Guitar|Carpet|Cell
Phone|Bread|Camera|Canned|Truck|Traffic cone|Cymbal|Lifesaver|Towel|Stuffed Toy|Candle|Sailboat|Laptop|Awning|Bed|Faucet|Tent|Horse|Mirror|Power outlet|Sink|Apple|Air
Conditioner|Knife|Hockey Stick|Paddle|Pickup Truck|Fork|Traffic Sign|Balloon|Tripod|Dog|Spoon|Clock|Pot|Cow|Cake|Dinning Table|Sheep|Hanger|Blackboard/Whiteboard|Napkin|Other
Fish|Orange/Tangerine|Toiletry|Keyboard|Tomato|Lantern|Machinery Vehicle|Fan|Green Vegetables|Banana|Baseball
Glove|Airplane|Mouse|Train|Pumpkin|Soccer|Skiboard|Luggage|Nightstand|Tea pot|Telephone|Trolley|Head Phone|Sports Car|Stop
Sign|Dessert|Scooter|Stroller|Crane|Remote|Refrigerator|Oven|Lemon|Duck|Baseball Bat|Surveillance Camera|Cat|Jug|Broccoli|Piano|Pizza|Elephant|Skateboard|Surfboard|Gun|Skating and
Skiing shoes|Gas stove|Donut|Bow Tie|Carrot|Toilet|Kite|Strawberry|Other Balls|Shovel|Pepper|Computer Box|Toilet Paper|Cleaning
Products|Chopsticks|Microwave|Pigeon|Baseball|Cutting/chopping Board|Coffee Table|Side Table|Scissors|Marker|Pie|Ladder|Snowboard|Cookies|Radiator|Fire
Hydrant|Basketball|Zebra|Grape|Giraffe|Potato|Sausage|Tricycle|Violin|Egg|Fire Extinguisher|Candy|Fire Truck|Billiards|Converter|Bathtub|Wheelchair|Golf
Club|Briefcase|Cucumber|Cigar/Cigarette|Paint Brush|Pear|Heavy Truck|Hamburger|Extractor|Extension Cord|Tong|Tennis Racket|Folder|American
Football|earphone|Mask|Kettle|Tennis|Ship|Swing|Coffee Machine|Slide|Carriage|Onion|Green beans|Projector|Frisbee|Washing Machine/Drying
Machine|Chicken|Printer|Watermelon|Saxophone|Tissue|Toothbrush|Ice cream|Hot-air balloon|Cello|French Fries|Scale|Trophy|Cabbage|Hot
dog|Blender|Peach|Rice|Wallet/Purse|Volleyball|Deer|Goose|Tape|Tablet|Cosmetics|Trumpet|Pineapple|Golf Ball|Ambulance|Parking meter|Mango|Key|Hurdle|Fishing
Rod|Medal|Flute|Brush|Penguin|Megaphone|Corn|Lettuce|Garlic|Swan|Helicopter|Green Onion|Sandwich|Nuts|Speed Limit Sign|Induction Cooker|Broom|Trombone|Plum|Rickshaw|Goldfish|Kiwi
fruit|Router/modem|Poker Card|Toaster|Shrimp|Sushi|Cheese|Notepaper|Cherry|Pliers|CD|Pasta|Hammer|Cue|Avocado|Hamimelon|Flask|Mushroom|Screwdriver|Soap|Recorder|Bear|Eggplant|Board
Eraser|Coconut|Tape Measure/Ruler|Pig|Showerhead|Globe|Chips|Steak|Crosswalk Sign|Stapler|Camel|Formula 1|Pomegranate|Dishwasher|Crab|Hoverboard|Meat ball|Rice
Cooker|Tuba|Calculator|Papaya|Antelope|Parrot|Seal|Butterfly|Dumbbell|Donkey|Lion|Urinal|Dolphin|Electric Drill|Hair Dryer|Egg tart|Jellyfish|Treadmill|Lighter|Grapefruit|Game
board|Mop|Radish|Baozi|Target|French|Spring Rolls|Monkey|Rabbit|Pencil Case|Yak|Red Cabbage|Binoculars|Asparagus|Barbell|Scallop|Noddles|Comb|Dumpling|Oyster|Table Tennis
paddle|Cosmetics Brush/Eyeliner Pencil|Chainsaw|Eraser|Lobster|Durian|Okra|Lipstick|Cosmetics Mirror|Curling|Table Tennis""".split("|"))
