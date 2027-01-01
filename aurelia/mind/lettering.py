"""Everything that is written in a video, and what it is written on.

A sign has rules of its own (``signs``): what is no shop, street or warning was thrown away there. So the number on a tram, its
line and where it goes, the name on a boat and the platform's number were read, and nobody was told. Here every piece of
lettering is kept: with the vehicle it stands on, or by itself. One reading is not believed unless it was a very plain one:
a window frame is an "L" to a reader, and "FFS" now and then. What two pictures of different moments say alike stands.

Number plates are not kept here. They have a reader of their own and are shown beside their car only."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Iterable, Sequence

from . import scripts, tails

ALOFT = frozenset({"airplane", "helicopter"})
ON_RAILS = frozenset({"tram", "train"})
#: What bears lettering that says something of it. On a car that is the plate, and a sign mirrored in its window.
CARRIERS = ALOFT | ON_RAILS | {"bus", "truck", "van", "boat"}
PLATED = frozenset({"car", "truck", "bus", "van", "motorcycle"})
PRIVATE = frozenset({"car", "van", "motorcycle"})
_HALF_PLATE = re.compile(r"[A-Z]{1,3}|\d{4,}|[A-Z]{1,3}\d{1,2}", re.IGNORECASE)      # on an old car the plate has two lines: never kept, not even half of it
APART_S = 0.3                   # two readings of one moment say the same, right or wrong
PLAIN = 0.96                    # read this well, once is enough for a word or a number of three signs and more
LEAST = 0.6
MOST = 60                       # pieces kept for one vehicle, or by themselves

LINE, NUMBER, TO, SAYS = "Line", "Vehicle number", "To", "Written on it"

_LINE = re.compile(r"(?:[A-Z]{1,3}[ -]?\d{1,3}|[1-9]\d{0,2}[A-Z]?)")
_NUMBER = re.compile(r"\d{4,7}|\d{3}[ -]\d{3}(?:[ -]\d)?")
#: One letter for another that looks like it, for telling whether two readings are of one word.
_SAME = str.maketrans("0125867", "OIZSBGT")


def flat(text: str) -> str:
    return re.sub(r"[\W_]", "", text).upper()


def is_plate(text: str) -> bool:
    """Whether this may be a number plate: letters and figures mixed, and no word in it. On one with Arabic letters the country may stand as a word."""
    if scripts.plate(text):
        return True
    said = flat(text)
    return 5 <= len(said) <= 9 and bool(re.search(r"\d", said) and re.search(r"[^\W\d_]", said)) and not re.search(r"[^\W\d_]{4,}", text) and len(re.findall(r"\d", said)) >= 2


def two_lines(pieces: Sequence[Any]) -> list[Any]:
    """Those that are the halves of a plate in two lines, letters over figures, as old cars and motorcycles have it."""
    upper = [one for one in pieces if re.fullmatch(r"[A-Z]{2,3}(?: ?\d{1,2})?", one.text.strip())]
    lower = [one for one in pieces if re.fullmatch(r"(?:[A-Z]{1,2} ?)?\d{3,4}", one.text.strip())]
    out = []
    for a in upper:
        for b in lower:
            tall = max(a.size[1], b.size[1])
            if a is not b and 0 < b.middle[1] - a.middle[1] < 1.8 * tall and abs(a.middle[0] - b.middle[0]) < tall and min(a.size[1], b.size[1]) > 0.6 * tall:
                out += [a, b]
    return out


def by_a_road(carriers: Iterable[tuple[str, tuple, int]]) -> bool:
    """Whether a car or the like is in the picture, by whose late box its plate may seem to stand in the street by itself."""
    return any(name.lower().split()[-1:] and name.lower().split()[-1] in PLATED for name, _, _ in carriers)


def says_something(text: str) -> bool:
    """Not a single stroke, nor a letter of a script that stands alone where a window frame was."""
    said = flat(text)
    if re.fullmatch(r"\d[a-z]{3,}", text.strip()):          # "1frey": the beginning of a word that was cut off, or none at all
        return False
    return len(said) >= 2 and len(set(said)) > (0 if said.isdigit() and said.strip("0") else 1) and not re.fullmatch(r"[IL1|T]+", said)


@dataclass
class Mark:
    """One piece of lettering, by all its readings."""

    readings: dict[str, tuple[int, float]] = field(default_factory=dict)       # what it was read as: how often, how well at best
    moments: list[float] = field(default_factory=list)
    beside: str = ""                                                            # the line's number it stands next to, on a display
    tall: float = 0.0

    @property
    def text(self) -> str:
        best = max(self.readings, key=lambda said: (self.readings[said][0] * self.readings[said][1], self.readings[said][1], len(said)))
        # A gap between two words is missed far more easily than one is seen where there is none.
        whole = [said for said, (_, good) in self.readings.items() if good >= 0.85 and flat(said).isalpha() and len(flat(said)) > len(flat(best)) and flat(best) in flat(said)]
        best = max(whole, key=len, default=best)            # it comes into the picture and leaves it: VIKING LI is seen as often as VIKING LINE
        apart = [said for said, (_, good) in self.readings.items() if flat(said) == flat(best) and flat(said).isalpha() and good >= 0.85]
        return max(apart, key=lambda said: said.count(" "), default=best) if best.count(" ") == 0 else best

    @property
    def best(self) -> float:
        return max(good for _, good in self.readings.values())

    @property
    def sure(self) -> bool:
        said = flat(self.text)
        times, good = max(self.readings[text] for text in self.readings if flat(text) == said)
        if said.isdigit() and len(said) <= 3 and good < 0.93:
            return False                        # the edge of a door is an 11 and a 28, and M10 in lamps a 104: the same each time
        if len(self.moments) >= 2 and good >= 0.75:
            return times >= 2 or not re.search(r"\d", said)      # a number is the same number twice, or it is not known
        return good >= PLAIN and len(said) >= 3

    def add(self, text: str, score: float, at: float, tall: float) -> None:
        times, good = self.readings.get(text, (0, 0.0))
        apart = all(abs(at - then) >= APART_S for then in self.moments)
        if apart:
            self.moments.append(at)
        self.readings[text] = (times + (apart or not times), max(good, score))
        self.tall = max(self.tall, tall)


_MAKERS = ("Dornier", "Fairchild", "Embraer", "Bombardier", "Bernina", "Alstom", "Stadler", "Siemens")


def maker(text: str) -> str:
    """An r and an n side by side are an m to a reader: "Domier" is Dornier."""
    text = re.sub(r"^(Dom|Dorn)ier(?=\d)", "Dornier ", text)
    words = text.split(" ")
    return " ".join(next((name for name in _MAKERS if word != name and word.replace("m", "rn") == name.replace("m", "rn")), word) for word in words)


def _one(a: str, b: str) -> bool:
    """Whether two readings are of one piece. Numbers are told apart by a single figure, words by more."""
    a, b = flat(a), flat(b)
    if a == b:
        return True
    if a.isdigit() or b.isdigit() or _LINE.fullmatch(a) or _LINE.fullmatch(b) or min(len(a), len(b)) < 4:
        return False
    return SequenceMatcher(None, a.translate(_SAME), b.translate(_SAME), autojunk=False).ratio() >= 0.75


def _part_of_one(mark: Mark, others: Iterable[Mark]) -> bool:
    """A word that is a piece of a longer one read there too: LIN, LINE and KING LINE of VIKING LINE. A number that is the beginning or the end of a longer one, cut off by the edge: 905 of 9055. Or the same number with one figure
    wrong, read less often and less well: 0055."""
    said = flat(mark.text)
    if not said.isdigit():
        return said.isalpha() and any(other is not mark and (said in (full := flat(other.text)) and len(full) > len(said) and full.isalpha() or full == said and other.text.count(" ") > mark.text.count(" "))
                                      for other in others)
    for other in others:
        full = flat(other.text)
        if other is mark or not full.isdigit() or len(full) < 4:
            continue
        if len(full) > len(said) >= 2 and (full.startswith(said) or full.endswith(said)):
            return True
        if len(full) == len(said) and sum(a != b for a, b in zip(said, full)) == 1 and other.best > mark.best and len(other.moments) >= len(mark.moments) and min(other.best, 0.98) > mark.best:
            return True
    return False


class Lettering:
    """Safe to use from any thread."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._on: dict[int, list[Mark]] = {}
        self._kind: dict[int, str] = {}
        self.loose: list[Mark] = []

    def clear(self) -> None:
        with self._lock:
            self._on.clear()
            self._kind.clear()
            self.loose = []

    # -- taking in
    def sort_out(self, written: Sequence[Any], carriers: Iterable[tuple[str, tuple, int]], at: float) -> tuple[list[Any], set[int]]:
        """What stands on a vehicle is put down for it. Gives back the rest, which may be signs, and the vehicles that have something new."""
        carriers = [(name.lower().split()[-1] if name else "", box, number) for name, box, number in carriers]
        rest, touched, taken = [], set(), {}
        halves = {id(one) for one in two_lines(written)} if any(name in PLATED for name, _, _ in carriers) else set()
        for one in written:
            if id(one) in halves:
                continue
            x, y = one.middle
            on = min(((name, box, number) for name, box, number in carriers if box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]),
                     key=lambda c: c[1][2] * c[1][3], default=None)
            if on is not None and on[0] in PLATED and is_plate(one.text):
                continue
            if on is None or on[0] not in CARRIERS:
                rest.append(one)
                continue
            taken.setdefault(on[2], (on[0], []))[1].append(one)
        for number, (kind, pieces) in taken.items():
            if self.on_vehicle(number, kind, pieces, at):
                touched.add(number)
        for one in rest:                        # it stands there by itself too: it was behind the vehicle, not on it
            if not tails.may_be(one.text):      # but an aircraft's number is on the aircraft, also where the box around it was late
                self._not_on(one.text)
        return rest, touched

    def on_vehicle(self, number: int, kind: str, pieces: Sequence[Any], at: float) -> bool:
        """Lettering read on one vehicle, in a picture of the street or in a view of the vehicle alone."""
        new = False
        with self._lock:
            self._kind[number] = kind
            marks = self._on.setdefault(number, [])
            for one in pieces:
                if one.score < LEAST or not says_something(one.text) or kind not in ALOFT | {"boat"} and is_plate(one.text) or kind in PRIVATE and _HALF_PLATE.fullmatch(flat(one.text)):
                    continue
                mark = self._into(marks, one, at)
                if kind not in ALOFT and not _NUMBER.fullmatch(one.text.strip()) and not _LINE.fullmatch(one.text.strip()):
                    line = next((other for other in pieces if other is not one and _LINE.fullmatch(other.text.strip()) and abs(other.middle[1] - one.middle[1]) < 0.7 * max(other.size[1], one.size[1])
                                 and 0 < one.middle[0] - other.middle[0] < 0.5 * (one.size[0] + other.size[0]) + 3 * one.size[1]), None)
                    mark.beside = line.text.strip() if line is not None else mark.beside
                new = True
        return new

    def by_itself(self, one: Any, at: float) -> None:
        """What is no sign by the rules for signs: a number, a line's name, three letters."""
        if one.score >= 0.75 and says_something(one.text) and not is_plate(one.text) and len(one.text) <= 40:
            with self._lock:
                self._into(self.loose, one, at)

    def _into(self, marks: list[Mark], one: Any, at: float) -> Mark:
        text = maker(" ".join(one.text.split()).strip(" .,:;-_|'\""))
        mark = next((mark for mark in marks if any(_one(text, said) for said in mark.readings)), None)
        if mark is None:
            mark = Mark()
            marks.append(mark)
        mark.add(text, one.score, at, one.size[1])
        if len(marks) > MOST:
            marks.remove(min(marks[:-1], key=lambda m: (m.sure, len(m.moments), m.best)))
        return mark

    def _not_on(self, text: str) -> None:
        with self._lock:
            if len(flat(text)) >= 5:
                for number, marks in self._on.items():
                    self._on[number] = [mark for mark in marks if len(flat(mark.text)) < 5 or not _one(mark.text, text)]

    # -- what is known
    def tail(self, number: int) -> str:
        """The aircraft's number, by all that was read on it."""
        with self._lock:
            if self._kind.get(number) not in ALOFT:
                return ""
            said = [(text, times, good) for mark in self._on.get(number, ()) for text, (times, good) in mark.readings.items()]
            all_ = [(text, times, good) for marks in (*(marks for other, marks in self._on.items() if self._kind.get(other) in ALOFT), self.loose)
                    for mark in marks for text, (times, good) in mark.readings.items()]
        if own := tails.agreed(said):
            return own
        # Read plainly on this one once, and by all that was read in this video it is a number that is there.
        for text, _, good in sorted(said, key=lambda reading: -reading[2]):
            if good >= 0.85 and (plain := tails.number(text)) and "-" in plain:
                rest = plain.split("-")[1]
                if tails.agreed(r for r in all_ if flat(r[0]).endswith(rest)) == plain:
                    return plain
        return ""

    def support(self, text: str) -> float:
        """How often and how well something was read, on whatever: which of two readings of one thing is the right one."""
        said = flat(text)
        with self._lock:
            return sum(times * good for marks in (*self._on.values(), self.loose) for mark in marks for text, (times, good) in mark.readings.items() if said in flat(text))

    def rows(self, number: int) -> dict[str, str]:
        """What stands on a vehicle, each piece by what it is."""
        with self._lock:
            kind, marks = self._kind.get(number, ""), [mark for mark in self._on.get(number, ()) if mark.sure or self._borne_out(number, mark)]
        tail = flat(self.tail(number))
        marks = [mark for mark in marks if not _part_of_one(mark, marks) and not (tail and flat(mark.text) in tail)]
        out: dict[str, list[str]] = {}
        for mark in sorted(marks, key=lambda mark: (-self.support(mark.text) if _LINE.fullmatch(mark.text) else 0, -len(mark.moments), -mark.tall)):
            text = mark.text
            if len(flat(text)) <= 2 and len(mark.moments) < (2 if mark.best >= 0.98 and flat(text).isdigit() and kind in ON_RAILS | {"bus"} else 3):
                continue                        # an NG and a 23: the corner of something, read alike twice
            if re.fullmatch(r"\d{3}", text) and kind in ON_RAILS | {"bus"} and len(mark.moments) < 4 and not any(other.beside == text for other in marks):
                continue                        # three figures with no destination beside them, seen briefly: a piece of the vehicle's own number, misread
            if _LINE.fullmatch(text) and not text[0].isdigit():
                text = max((said for said in self._lines_like(text)), key=self.support)
            if kind in ALOFT:
                if len(flat(text)) < 4 or tails.number(text) or re.search(r"\w-[A-Z0-9]{3,}$", text):
                    continue                    # the aircraft's number has a line of its own, once it is sure
                what = SAYS
            elif _NUMBER.fullmatch(text):
                what = NUMBER
            elif _LINE.fullmatch(text) and kind in ON_RAILS | {"bus"}:
                what = LINE
            elif mark.beside and kind in ON_RAILS | {"bus"} and len(flat(text)) >= 3:
                what = TO
            else:
                what = SAYS
            most = {LINE: 1, NUMBER: 1, TO: 1, SAYS: 5}[what]
            if len(out.setdefault(what, [])) < most and text not in out[what]:
                out[what].append(text)
        return {what: ", ".join(out[what]) for what in (LINE, TO, NUMBER, SAYS) if out.get(what)}

    def _borne_out(self, number: int, mark: Mark) -> bool:
        """A vehicle's number or line that was read on it only once, and the same once more where no vehicle was seen, or on the one
        it was taken for before: a tram that is lost for a moment gets another number of hers, and is the same tram."""
        said = flat(mark.text)
        if mark.best < 0.8 or not (_NUMBER.fullmatch(mark.text) or _LINE.fullmatch(mark.text) and not mark.text[0].isdigit()):
            return False
        others = [*self.loose, *(one for other, marks in self._on.items() if other != number and self._kind.get(other) == self._kind.get(number) for one in marks)]
        return any(good >= 0.75 and flat(text) == said and any(abs(at - mark.moments[-1]) >= APART_S for at in one.moments) for one in others for text, (_, good) in one.readings.items())

    def _lines_like(self, text: str) -> set[str]:
        """The same figures with another letter before them, wherever they were read: in lamps M10 is now and then an H10."""
        figures = re.sub(r"\D", "", text)
        with self._lock:
            return {text} | {said for marks in (*self._on.values(), self.loose) for mark in marks for said in mark.readings if _LINE.fullmatch(said) and not said[0].isdigit() and re.sub(r"\D", "", said) == figures
                             and said[0] in "MHNW" and text[0] in "MHNW"}

    def by_themselves(self) -> list[str]:
        """Numbers and short words that stand on no vehicle and are no sign, the ones seen most first. What stands on a vehicle is not told twice."""
        with self._lock:
            told = {flat(mark.text) for number, marks in self._on.items() for mark in marks if mark.sure or self._borne_out(number, mark)}
            sure = [mark for mark in self.loose if mark.sure]
            driven = [mark for marks in self._on.values() for mark in marks if mark.sure]
            kinds = set(self._kind.values())
            if kinds & PLATED and not kinds & (CARRIERS - PRIVATE - {"truck"}):
                sure = [mark for mark in sure if not re.fullmatch(r"\d{4,}", flat(mark.text))]      # only cars about: it may be half of a plate
            return [mark.text for mark in sorted(sure, key=lambda mark: -len(mark.moments)) if flat(mark.text) not in told and not _part_of_one(mark, [*sure, *driven])]


#: How a firm that carries people or goods often ends its name, but not a word that only sounds so.
_FIRM_ENDS = re.compile(r"^(?!(?:AIR|SKY|ON|OFF|HEAD|MAIN|PIPE|DEAD|OUT|TIME|COAST|TRAM|WATER|SHORE)LINES?$)([^\W\d_]{3,})(LINES?|FERRIES|CRUISES|TOURS|TRANSPORT|LOGISTICS|EXPRESS|CARGO|RAILWAYS?)$", re.IGNORECASE)


def apart(name: str) -> str:
    """The gap that was missed in a firm's name: "VIKINGLINE" is VIKING LINE."""
    return _FIRM_ENDS.sub(r"\1 \2", name)


def line_of(rows: dict[str, str]) -> str:
    """In one line: "Line M10 to S+U Hauptbahnhof · number 9068 · BVG"."""
    way = " ".join(filter(None, (f"Line {rows[LINE]}" if LINE in rows else "", f"to {rows[TO]}" if TO in rows else "")))
    return " · ".join(filter(None, (way, f"number {rows[NUMBER]}" if NUMBER in rows else "", rows.get(SAYS, ""))))


def lines(vehicles: Iterable[tuple[str, dict[str, str]]], loose: Sequence[str]) -> list[list[str]]:
    """For a table of all that was read: what it says, and what it stands on."""
    out = [[line_of(rows), f"on a {name}" if not name.lower().startswith(("a ", "an ")) else name] for name, rows in vehicles if rows]
    return out + ([[" · ".join(loose[:24]), "numbers and letters by themselves"]] if loose else [])
