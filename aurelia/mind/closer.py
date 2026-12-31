"""Pictures of a video that are gone through once more, closely, for lettering the quick look missed.

While a video plays the quick look has to keep up with it, and small, slanted or dim lettering is past before it is seen. So the
sharpest picture of every moment is kept, and gone through from near when there is time: also when the scene is long gone. Nothing
here is ever waited for by the video. The pictures are in memory only and go with the video."""

from __future__ import annotations

import re
import threading
from collections import Counter, deque
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any, Callable, Iterator, Optional

import numpy as np

from .lettering import CARRIERS

EVERY_S = 0.19          # the best picture of so long is kept: while somebody walks a small sign is plain for a few pictures only
MOST = 280              # and no more than these: some ninety megabytes
BESIDE_S = 0.6          # so near in time to one that was gone through, only the parts of it that had lettering are looked at from near
BEHIND = 8              # with more than this many waiting she is behind: first a glimpse of every stretch, and what it leaves later
APART_S = 1.0           # so far apart in time the glimpses are: a sign is there for longer than that, as a rule
CRISPER = 1.25          # so much sharper than the one before, a picture is kept though it shows the same
LEAST_TALL = 9          # letters lower than this say nothing, even enlarged
CHANGED = 5.0           # a picture that differs less than this from the one before shows nothing new
COLUMNS, ROWS, OVER = 3, 2, 0.3
TIMES = 4               # so often a vehicle's pictures go before all others; by then its number was read twice, or is not to be read
HINT = 0.1              # of 1: lettering is where the chart says 0.3. In 50 pictures of streets no part without so much as this had any
CLOSE = 0.05            # a vehicle that fills so much of a picture is near enough for what stands on it, and such a picture goes first


@dataclass
class Moment:
    at: float
    jpeg: bytes = field(repr=False)
    small: Any = field(repr=False)
    carriers: list = field(default_factory=list)    # the vehicles in it: what is written on one is told of that one
    only: Optional[set[int]] = None                 # the parts to look at from near: those that had lettering a moment before or after. None: all of them
    near: dict[int, float] = field(default_factory=dict)      # the vehicles that bear lettering and are close in it, and how well each is seen: large and crisp
    glimpse: bool = False                           # only the whole of it, and from near where that shows lettering
    theirs: Optional[Callable[[Any], bool]] = field(default=None, repr=False)      # tells what was laid over the video then, and is no sign

    def picture(self) -> Any:
        import cv2
        return cv2.imdecode(np.frombuffer(self.jpeg, np.uint8), cv2.IMREAD_COLOR)


class Moments:
    """Safe to use from any thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: deque[Moment] = deque()
        self._best: Optional[tuple] = None          # crispness, when, the picture, a small one, what drives, what is not the street's
        self._since = 0.0
        self._last: Any = None
        self._last_crisp = 0.0
        self._later: list[Moment] = []              # had a glimpse, and are to be gone through from near
        self._glimpsed: list[float] = []            # when those were taken
        self._gone: dict[float, Optional[set[int]]] = {}      # when those that were gone through were taken, and which parts had lettering
        self._read_on: Counter = Counter()          # how often each vehicle was read from near
        self.dropped = 0

    def clear(self) -> None:
        with self._lock:
            self._kept.clear()
            self._best, self._last, self._since, self.dropped = None, None, 0.0, 0
            self._last_crisp = 0.0
            self._gone.clear()
            self._read_on.clear()
            self._later, self._glimpsed = [], []

    def __len__(self) -> int:
        with self._lock:
            return len(self._kept) + len(self._later)

    def _unseen(self) -> list[int]:
        """Which of the kept ones are so far in time from every one she had a look at that they may show what no other did."""
        seen, out = [*self._glimpsed, *self._gone], []
        for n, one in enumerate(self._kept):
            if all(abs(one.at - at) >= APART_S for at in seen):
                seen.append(one.at)
                out.append(n)
        return out

    @property
    def unseen(self) -> int:
        """How many stretches of the video she had no look at so far."""
        with self._lock:
            return len(self._unseen()) if len(self._kept) > BEHIND else len(self._kept)

    @property
    def left(self) -> int:
        """How many pictures wait, those not counted that show what the one beside them shows."""
        with self._lock:
            return (len(self._unseen()) if len(self._kept) > BEHIND else len(self._kept)) + len(self._later)

    def offer(self, picture: Any, at: float, carriers: Optional[list] = None, theirs: Optional[Callable[[Any], bool]] = None) -> None:
        import cv2
        small = cv2.resize(cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY), (96, 54), interpolation=cv2.INTER_AREA)
        half = cv2.resize(picture[..., :3], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        crisp = float(cv2.Laplacian(cv2.cvtColor(half, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())
        with self._lock:
            if self._best is None:
                self._since = at
            if self._best is None or crisp > self._best[0]:
                self._best = (crisp, at, picture[..., :3].copy(), small, list(carriers or []), theirs)
            due = at - self._since >= EVERY_S
        if due:
            self.settle()

    def settle(self) -> None:
        """The best picture of the moment that is over is kept, unless it shows what the one before showed."""
        import cv2
        with self._lock:
            best, self._best = self._best, None
            if best is None or self._last is not None and float(np.abs(best[3].astype(np.int16) - self._last).mean()) < CHANGED and best[0] < CRISPER * self._last_crisp:
                return
            self._last, self._last_crisp = best[3].astype(np.int16), best[0]
        ok, jpeg = cv2.imencode(".jpg", best[2], [cv2.IMWRITE_JPEG_QUALITY, 93])
        if not ok:
            return
        with self._lock:
            near = {one[2]: best[0] ** 0.5 * part for one in best[4] if (part := share(one, best[2].shape)) >= CLOSE}
            self._kept.append(Moment(best[1], jpeg.tobytes(), best[3], best[4], theirs=best[5], near=near))
            if len(self._kept) > MOST:              # of the closest two in time one goes: every stretch keeps a picture
                kept = list(self._kept)
                del self._kept[min(range(1, len(kept) - 1), key=lambda n: kept[n + 1].at - kept[n - 1].at)]
                self.dropped += 1

    def next(self) -> Optional[Moment]:
        """The latest, then always the one furthest in time from all that were gone through: a slow computer gets round the whole
        video too, and a quick one fills in what lies between. When she is behind, a glimpse of each stretch comes first."""
        with self._lock:
            if len(self._kept) > BEHIND and (due := self._unseen()):
                seen = [*self._glimpsed, *self._gone]
                def worth(n: int) -> tuple:
                    one = self._kept[n]
                    # Of a vehicle that is close its best picture first, and one read less often before one read more often.
                    least = min((self._read_on[number] for number in one.near), default=None)
                    if least is not None and least < TIMES:
                        return 1, -least, max(good for number, good in one.near.items() if self._read_on[number] == least)
                    return 0, min((abs(one.at - at) for at in seen), default=0.0), one.at
                n = max(due, key=worth)
                one = self._kept[n]
                self._read_on.update(one.near.keys())
                del self._kept[n]
                self._later.append(one)
                self._glimpsed.append(one.at)
                return replace(one, only=set(), glimpse=True)
            waiting = [*self._later, *self._kept]
            if not waiting:
                return None
            one = max(waiting, key=lambda one: (min((abs(one.at - at) for at in self._gone), default=0.0), one.at))
            if any(one is other for other in self._later):
                self._later = [other for other in self._later if other is not one]
            else:
                self._kept = deque(other for other in self._kept if other is not one)
            near = [had for at, had in self._gone.items() if abs(at - one.at) <= BESIDE_S and had is not None]
            one.only = set().union(*near) if near else None
            self._gone[one.at] = None
            return one

    def had(self, one: Moment, boxes: list[tuple], width: int, height: int) -> None:
        """Where lettering was found in a picture that was gone through."""
        parts = {n for n, (x, y, w, h, _) in enumerate(_parts(width, height)) if n and any(x <= a + c / 2 <= x + w and y <= b + d / 2 <= y + h for a, b, c, d in boxes)}
        with self._lock:
            if one.at in self._gone:
                self._gone[one.at] = parts


def share(carrier: tuple, shape: tuple) -> float:
    """How much of a picture a vehicle fills that bears lettering."""
    name, (x, y, w, h), _ = carrier
    if not name or name.lower().split()[-1] not in CARRIERS:
        return 0.0
    across, down = min(x + w, shape[1]) - max(x, 0), min(y + h, shape[0]) - max(y, 0)
    return max(0.0, across) * max(0.0, down) / (shape[0] * shape[1])


def on_vehicles(nets: Any, picture: Any, carriers: list, letters: str = "", fine: bool = False, most: int = 2) -> Iterator[tuple[tuple, list]]:
    """What stands on the vehicles that are close in a picture: each cut out and enlarged by itself, where the whole picture shows a smear."""
    for one in sorted(carriers, key=lambda one: -share(one, picture.shape))[:most]:
        if share(one, picture.shape) < CLOSE:
            return
        x, y, w, h = (max(0, int(v)) for v in one[1])
        cut = picture[y:y + h, x:x + w]
        yield one, [replace(piece, middle=(piece.middle[0] + x, piece.middle[1] + y)) for piece in nets.writing(cut, 0.6, longest=1600, letters=letters, fine=fine)]


def _parts(width: int, height: int) -> list[tuple[int, int, int, int, int]]:
    """The whole picture, then parts of it that overlap: where each is, and how long it is made for the reader."""
    wide, tall = width / (COLUMNS - (COLUMNS - 1) * OVER), height / (ROWS - (ROWS - 1) * OVER)
    return [(0, 0, width, height, 1600)] + [(round(c * wide * (1 - OVER)), round(r * tall * (1 - OVER)), round(wide), round(tall), 1280) for r in range(ROWS) for c in range(COLUMNS)]


def _hint(chart: Any, left: float, top: float, right: float, bottom: float) -> bool:
    high, wide = chart.shape[:2]
    return bool((chart[int(top * high):int(np.ceil(bottom * high)), int(left * wide):int(np.ceil(right * wide))] > HINT).any())


def pieces(nets: Any, picture: Any, letters: str = "", go_on: Callable[[], bool] = lambda: True, only: Optional[set[int]] = None) -> Iterator[list]:
    """All lettering of one picture, a part at a time: the whole of it, and then overlapping parts of it, enlarged."""
    from .nets import _shared, clearer
    height, width = picture.shape[:2]
    there: list = []
    traces: list = []                           # where the look at the whole found the faintest hint of lettering
    for n, (x, y, w, h, longest) in enumerate(_parts(width, height)):
        if n and only is not None and n not in only and not any(x <= one.middle[0] <= x + w and y <= one.middle[1] <= y + h for one in there):
            continue
        if n and traces and not _hint(traces[0], x / width, y / height, (x + w) / width, (y + h) / height):
            continue                                # none there: nearer by there is none either, and most of the time went into that
        if not go_on():
            return
        part = clearer(picture[y:y + h, x:x + w])
        high, broad = part.shape[:2]

        def known(box: tuple) -> bool:
            return any(one.score >= 0.9 and _shared((box[0] + x, box[1] + y, box[2], box[3]), one.box) > 0.4 for one in there)
        new = []
        for one in nets.writing(part, 0.6, longest=longest, letters=letters, known=known, traces=traces if n == 0 else None):
            left, top, across, down = one.box
            if one.size[1] < LEAST_TALL or x and left < 5 or y and top < 4 or x + w < width - 2 and left + across > broad - 5 or y + h < height - 2 and top + down > high - 4:
                continue                            # cut through by the edge of this part, and whole in the next
            one = replace(one, middle=(one.middle[0] + x, one.middle[1] + y), text=mended(one.text, one.score))
            if all(one.score > other.score for other in there if _shared(one.box, other.box) >= 0.3):
                new.append(one)
        there += new
        yield new


#: Words that stand on signs all over the world. A reading that is one of them but for a letter or two is that word.
_WORDS = """restaurante restaurant ristorante trattoria pizzeria osteria taverna cafeteria coffee bakery panaderia pasteleria pastelaria padaria boulangerie patisserie brasserie bistro
farmacia pharmacy pharmacie apotheke hospital hotel hostal hostel pousada pensao apartments supermercado supermarket supermarche mercado market marche minimarket
tickets ticket inside outside information entrance entrada exit salida saida sortie ausgang eingang welcome closed fechado cerrado aberto abierto open
yellow orange purple silver tours official sightseeing historical premium tourist museum museu museo gallery theatre teatro cinema library biblioteca university universidade school
station estacion estacao airport aeropuerto aeroporto parking police policia polizei bombeiros souvenirs souvenir jewellery fashion shoes sapataria florist optica barber salon beauty
avenue avenida boulevard street square piazza plaza praca parque garden jardim bridge castle palace palacio cathedral church igreja iglesia
menu cocktails cerveja cerveza breakfast lunch dinner sandwich burger chicken espetada espetadas espada banana chocolate gelateria icecream seafood marisqueira bacalhau
private property warning caution danger peligro perigo attention speed limit bicycle pedestrian electronics telephone insurance immobilien imobiliaria exchange cambio
""".split()
_BY_LENGTH: dict[int, list[str]] = {}
for _word in _WORDS:
    _BY_LENGTH.setdefault(len(_word), []).append(_word)


def joined(readings: list[tuple[str, int, float]], least: int = 3) -> str:
    """One line out of several hazy readings of it, each with how often and how well it was read. A smear spoils another letter
    in every picture: "HILLS TRAMO TOUR", "HILLS TIIMCAR TOUR" and "HILLS TRAMCAE TOUN" have the whole of it between them.
    "" where there are too few of them, or they are not of the same line."""
    def like(a: str, b: str) -> float:
        return SequenceMatcher(None, a.lower(), b.lower(), autojunk=False).ratio()
    readings = [(text.strip(), times, good) for text, times, good in readings if len(text.strip()) >= 4 and good >= 0.5]
    if len(readings) < least:
        return ""
    middle = max(readings, key=lambda one: sum(like(one[0], other[0]) * other[2] for other in readings))[0]
    near = [one for one in readings if like(one[0], middle) >= 0.6]
    if len(near) < least:
        return ""
    votes: list[dict[str, float]] = [{} for _ in middle]             # what stands in the place of each letter of the middle one
    between: list[dict[str, float]] = [{} for _ in range(len(middle) + 1)]
    for text, times, good in near:
        weight = min(times, 3) * good
        filled = [False] * (len(middle) + 1)
        for what, a, b, c, d in SequenceMatcher(None, middle.lower(), text.lower(), autojunk=False).get_opcodes():
            for n in range(a, b):
                mine = text[c + n - a] if c + n - a < d else ""
                votes[n][mine] = votes[n].get(mine, 0.0) + weight
            if d - c > b - a:                       # it has more letters here than the middle one
                between[b][text[c + b - a:d]] = between[b].get(text[c + b - a:d], 0.0) + weight
                filled[b] = True
        for n, has in enumerate(filled):
            if not has:
                between[n][""] = between[n].get("", 0.0) + weight
    out = []
    for n in range(len(middle) + 1):
        out.append(max(between[n], key=lambda letters: between[n][letters]))
        if n < len(middle):
            out.append(max(votes[n], key=lambda letter: (votes[n][letter], letter == middle[n])))
    return " ".join("".join(out).split())


def mended(text: str, score: float) -> str:
    """"Reslaurante" is "Restaurante": only for words of six letters or more that were not read plainly, and off by one or two letters."""
    if score >= 0.97:
        return text

    def one(found: re.Match) -> str:
        word = found[0]
        low = word.lower()
        if len(low) < 6 or low in _WORDS:
            return word
        near = sorted(((SequenceMatcher(None, low, w, autojunk=False).ratio(), w) for n in (len(low) - 1, len(low), len(low) + 1) for w in _BY_LENGTH.get(n, [])), reverse=True)[:2]
        if not near or near[0][0] < 0.76 or len(near) > 1 and near[0][0] - near[1][0] < 0.05:      # or two are as near: then it is not known which
            return word
        best = near[0][1]
        return best.upper() if word.isupper() else best.capitalize() if word[0].isupper() else best
    return re.sub(r"[^\W\d_]+", one, text)
