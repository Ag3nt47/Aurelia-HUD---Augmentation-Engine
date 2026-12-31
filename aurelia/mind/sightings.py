"""A quick snapshot of every sign, vehicle and aircraft number that comes into a video, kept for as long as it takes to find out about it.

A street goes by faster than anything can be looked up. So what matters is not that a sign is still there, but that it was
there once: its sharpest view is kept, and read, translated and looked up from that, whether the camera has gone on or not.

Only the bookkeeping is here: what was seen, which view of it is best, and what is to be looked into next. People are never kept.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Iterable, Optional

import numpy as np

from . import closer

SIGN, VEHICLE, CALLSIGN = "sign", "vehicle", "aircraft number"
VIEWS, MOST = 3, 160            # views kept of each; and how many are kept in all
READ_AFTER_S = 0.7              # a sign is given this long to come nearer and be read once more, unless it is gone before
LOOK_AFTER_S = 1.0              # and a vehicle this long, for a better view of it
BETTER = 1.7                    # a view this much better than the one that was looked into is worth another look
NEARER = 1.25                   # an aircraft whose number was not to be read yet is looked at again sooner
APART_S = 0.4                   # two views of a vehicle are taken this far apart: two of one moment say the same, right or wrong
AGAIN_S = 6.0                   # what has to wait for a translator is asked again so soon
SAME_S = 45.0                   # the same words after this long are another sign of the same shop


@dataclass
class Sighting:
    kind: str
    number: int
    text: str = ""                              # what it says, or what the follower calls it: "grey car"
    lines: tuple[str, ...] = ()                 # of a sign: one below the other
    keys: set[str] = field(default_factory=set)     # what it is known by where it is followed
    views: list[tuple[float, Any]] = field(default_factory=list, repr=False)       # how good, and the picture, the best first
    said: dict[tuple[str, ...], tuple[int, float]] = field(default_factory=dict, repr=False)      # each reading: how often, how well
    fixed: tuple[str, ...] = ()                 # what the large reader made of it: that stands
    first: float = 0.0
    last: float = 0.0
    looked: float = 0.0                         # how good the best view was when it was looked into
    tries: int = 0
    again_at: float = 0.0
    done: bool = False
    busy: bool = False
    shown: bool = False                         # its window has been up
    english: str = ""                           # what it says, translated
    language: str = ""
    found: Any = None                           # what stands behind it on the map
    name: str = ""                              # of a vehicle: what it is, when that is sure enough
    chance: int = 0
    colour: str = ""
    kind_now: str = ""                          # what it was found to be, where that is another kind of thing than it was taken for: "tram"
    private: bool = False                       # a person or a plate is in the snapshot: it is shown to nobody else
    doubted: bool = False                       # that AI read something else here, and her own reading was hazy
    by: str = ""                                # the AI that read it, where her own readers could not
    nothing: bool = False                       # no vehicle at all: a sun shade that was taken for a bus
    airline: str = ""                           # what is painted on an aircraft
    tail: str = ""
    written: dict[str, str] = field(default_factory=dict)       # what stands on a vehicle, by what it is: its line, its number, words
    spot: Optional[tuple[float, float]] = None      # where the aircraft of that number is now
    globe: str = ""                             # the address that follows it on the globe
    newest: Any = field(default=None, repr=False)
    taken: float = 0.0                          # when its newest view was taken
    rows: dict[str, str] = field(default_factory=dict)

    @property
    def best(self) -> Any:
        return self.views[0][1] if self.views else None

    @property
    def title(self) -> str:
        """What a person would call it."""
        if self.kind == VEHICLE:
            if self.airline:
                return f"{self.airline} {self.name or self.text.split()[-1]}"
            return " ".join(filter(None, (self.colour, self.name or self.kind_now))) if self.name or self.kind_now else self.text
        return getattr(self.found, "name", "") or self.text

    @property
    def told(self) -> bool:
        """Whether anything is known of it that does not stand on it."""
        return bool(self.english or self.found is not None or self.name or self.rows)


    @property
    def sure(self) -> bool:
        """Whether it says what is written here. One hazy reading, never confirmed, is not a sign that was read."""
        if self.kind == SIGN and self.doubted and not self.by and max((good for _, good in self.said.values()), default=0.0) < 0.85:
            return False
        if self.kind != SIGN or self.told:
            return True
        if self.fixed:
            times, good = self.said.get(self.fixed, (0, 0.0))
            return good >= 0.75 or times >= 3 and good >= 0.65         # hazy, and the same every time
        return sum(times for times, _ in self.said.values()) >= 2 or max((good for _, good in self.said.values()), default=0.0) >= 0.88


#: Words that name no place, and are signs all the same. Nobody needs a map for them: what they mean is said beside them.
EVERYDAY = {word: means for means, words in {
    "A cash machine": "atm cash cashpoint bankomat geldautomat multibanco cajero", "What is served here": "menu speisekarte ementa", "Wireless internet": "wifi freewifi wlan",
    "Toilets": "wc toilet toilets restroom restrooms", "Taxis stop here": "taxi taxis", "It is open": "open", "It is closed": "closed", "Things cost less now": "sale sales sold soldes saldi saldos",
    "The way out": "exit wayout emergencyexit", "The way in": "entrance entry", "Cars can be left here": "parking carpark", "The police": "police", "Stop here": "stop",
    "Tickets are sold here": "tickets ticketsinside ticketoffice", "Information": "info information touristinformation", "To let": "tolet forrent", "For sale": "forsale", "Cork goods": "cork",
    "Coffee": "coffee", "Pizza": "pizza pizzas", "Pasta": "pasta pastas", "Ice cream": "icecream gelato gelati", "Mind the wet floor": "wetfloor cautionwetfloor", "Do not enter": "noentry donotenter",
}.items() for word in words.split()}


def everyday(text: str) -> str:
    return EVERYDAY.get(flat(text), "")


def flat(text: str) -> str:
    return re.sub(r"[\W_]", "", text.lower())


def alike(a: str, b: str) -> bool:
    """The same lettering, read twice: "Mobll" is "Mobil", and a part of a longer line is that line, half hidden."""
    a, b = flat(a), flat(b)
    if not a or not b:
        return False
    if a == b or min(len(a), len(b)) >= 4 and (a in b or b in a):
        return True
    return min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.78


def smeared(a: str, b: str) -> bool:
    """Two hazy readings of one line, a moment apart: a word of it came out the same, and much of the rest."""
    a, b = a.lower(), b.lower()
    same = {w for w in re.findall(r"[^\W\d_]{4,}", a)} & set(re.findall(r"[^\W\d_]{4,}", b))
    much = SequenceMatcher(None, flat(a), flat(b), autojunk=False).ratio()
    return min(len(a), len(b)) >= 10 and (bool(same) and much >= 0.6 or min(len(flat(a)), len(flat(b))) >= 12 and much >= 0.68)


def sharp(picture: np.ndarray) -> float:
    """How crisp it is: a smear while the camera turns has no edges."""
    import cv2
    grey = cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY) if picture.ndim == 3 else picture
    return float(np.sqrt(max(0.0, cv2.Laplacian(grey, cv2.CV_32F).var())))


def garbled(text: str) -> bool:
    """Whether a reading of several words is mostly bits of words: "-Jgl SL Soutn shExp West"."""
    if re.search(r"\w\.html?\b|:\d{4}/|^https?:", text):
        return True                             # the address of a page, read off the browser
    if len(re.findall(r"[\u3400-\u9fff]", text)) == 1 and len(re.findall(r"[A-Za-z0-9]", text)) >= 3:
        return True                             # one Chinese character amid Latin letters: a drawing beside them
    if re.fullmatch(r"[a-z]{1,3}(?: [a-z]{1,3})+", text.strip()):
        return True                             # "ne ane": bits of a word, and nothing else
    if any(len(word) >= 7 and len(set(word)) <= 3 for word in re.findall(r"[a-z]+", text.lower())):
        return True                             # "ERDDERERD": a pattern, a grille
    if any(len(re.findall(r"[a-z](?=[A-Z])", word)) >= 3 for word in re.findall(r"[A-Za-z]+", text)):
        return True                             # "cYanaGntaYelow": small print, guessed at
    words = re.findall(r"[A-Za-z]{2,}", text)
    odd = [w for w in words if re.search(r"[a-z][A-Z]", w) and not re.match(r"(?:Mc|Mac|De|La|Le)[A-Z]", w) or len(w) > 2 and not w.isupper() and not re.search(r"[aeiouyAEIOUY]", w) and w.lower() not in ("str", "blvd", "rd", "mrs", "ltd")]
    return len(words) >= 3 and len(odd) >= 0.4 * len(words)


class Album:
    """Safe to use from any thread."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.all: list[Sighting] = []
        self._count = 0

    def clear(self) -> None:
        with self.lock:
            self.all = []

    def _keep(self, one: Sighting, picture: Any, good: float) -> None:
        if picture is None or not picture.size:
            return
        if len(one.views) < VIEWS or good > one.views[-1][0]:
            one.views = sorted([*one.views, (good, picture)], key=lambda view: -view[0])[:VIEWS]

    def _new(self, kind: str, at: float) -> Sighting:
        self._count += 1
        one = Sighting(kind, self._count, first=at, last=at)
        self.all.append(one)
        for old in self.all:                        # of what is done with and gone the best view is enough
            if old.done and at - old.last > 20.0:
                old.newest = None
                del old.views[1:]
        if len(self.all) > MOST:                    # the oldest that is done with goes first
            self.all.remove(min(self.all[:-1], key=lambda s: (not s.done, s.last)))
        return one

    def sign(self, lines: Iterable[str], keys: Iterable[str], picture: Any, at: float, score: float, size: float, kind: str = SIGN,
             of: Optional[Sighting] = None, cut: bool = False) -> Optional[Sighting]:
        """A sign was read. ``keys``: what its lines are followed by. ``size``: how tall its letters are.
        ``cut``: part of it is outside the picture, so it only adds to a sign that was seen whole: "iyeshExp nmat" is no sign.
        ``of``: it is this one, read again from its snapshot with more care, and that reading stands."""
        lines, keys = tuple(line.strip() for line in lines if line.strip()), set(filter(None, keys))
        if not lines:
            return None
        text = " ".join(lines)
        with self.lock:
            one = of or next((s for s in reversed(self.all) if s.kind == kind and at - s.last < SAME_S and (keys & s.keys and at - s.last < 4.0 or alike(s.text, text)
                        or any(alike(a, b) and len(flat(a)) >= 5 for a in lines for b in s.lines))), None)
            if one is None and score < 0.85:
                one = next((s for s in reversed(self.all) if s.kind == kind and at - s.last < 3.0 and max(good for _, good in s.said.values()) < 0.85 and smeared(s.text, text)), None)
            if one is None and score < 0.9:         # as hazy as it was before somebody else read it: that sign once more
                one = next((s for s in reversed(self.all) if s.by and s.kind == kind and at - s.last < SAME_S and any(alike(" ".join(said), text) for said in s.said)), None)
            if one is None:
                if cut and len(re.findall(r"[^\W\d_]{3,}", text)) < 3:
                    return None                     # but a line of several words says something, though it goes on outside the picture
                one = self._new(kind, at)
            one.keys |= keys
            one.last = max(one.last, at)
            times, best = one.said.get(lines, (0, 0.0))
            one.said[lines] = (times + 1, max(best, score))
            # Read as most often; of those what says most, and then what was read best. A reading of more lines is the whole board.
            before = one.lines
            one.lines = max(one.said, key=lambda said: (min(one.said[said][0], 3) + (len(said) > 1) + 2 * (one.said[said][1] - 0.8), len("".join(said)), one.said[said][1]))
            if of is None and not one.fixed and len(one.said) >= 3 and max(good for _, good in one.said.values()) < 0.9:
                one.lines = self._between(one)
            if of is not None:              # it stands, unless a picture of the street had it plainer and as much of it
                better = max(one.said, key=lambda said: one.said[said][1])
                one.fixed = better if one.said[better][1] > score + 0.05 and len(flat("".join(better))) >= 0.9 * len(flat(text)) else lines
            elif one.fixed and score >= 0.95 and len(flat(text)) > len(flat("".join(one.fixed))):
                one.fixed = lines                   # nearer now, and more of it
            one.lines = one.fixed or one.lines
            one.text = " ".join(one.lines)
            if of is not None:
                self._absorb(one)
            self._keep(one, picture, size * (0.4 + score) * (1 + 0.15 * len(lines)))
            if one.done and one.found is None and one.tries < 3 and one.lines != before and not alike(" ".join(before), one.text):
                one.done, one.english, one.language = False, "", ""       # it says something else than was looked up
            return one

    def stands(self, one: Sighting, lines: Iterable[str], by: str) -> None:
        """Somebody who reads better was shown the snapshot: that is what it says. It is translated and looked for anew."""
        lines = tuple(line.strip() for line in lines if line.strip())
        if not lines:
            return
        with self.lock:
            same = " ".join(lines) == one.text
            one.said[lines] = (max(3, one.said.get(lines, (0, 0.0))[0]), 0.97)
            one.lines = one.fixed = lines
            one.text, one.by = " ".join(lines), by
            if one in self.all:
                self._absorb(one)
                twin = next((s for s in self.all if s is not one and s.by and not s.busy and s.kind == one.kind and abs(s.last - one.last) < SAME_S and smeared(s.text, one.text)), None)
                if twin is not None:            # one sign, made out in two ways: what was read off the better view stays
                    if twin.views and (not one.views or twin.views[0][0] > one.views[0][0]):
                        one.lines = one.fixed = twin.lines
                        one.text, same = twin.text, False
                    one.said |= twin.said
                    one.keys |= twin.keys
                    one.first, one.last, one.shown = min(one.first, twin.first), max(one.last, twin.last), one.shown or twin.shown
                    one.views = sorted([*one.views, *twin.views], key=lambda view: -view[0])[:VIEWS]
                    self.all.remove(twin)
            if not same:
                one.done, one.tries, one.again_at, one.english, one.language, one.found = False, 0, 0.0, "", "", None

    @staticmethod
    def _between(one: Sighting) -> tuple[str, ...]:
        """No picture had it plainly: what its readings have in common, line by line."""
        found = []
        for line in one.lines:
            same = [(other, times, good) for said, (times, good) in one.said.items() for other in said if SequenceMatcher(None, flat(line), flat(other), autojunk=False).ratio() >= 0.55]
            found.append(closer.mended(closer.joined(same), 0.0) or line)
        return tuple(found)

    def forget_marks(self, marks: Iterable[str]) -> None:
        """What turned out to be laid over the video, and no part of the street: it came along from one scene into the next. The
        readings of it so far go, however garbled: "Yasin itc", "Yasini"."""
        from difflib import SequenceMatcher
        marks = [mark for mark in map(flat, marks) if len(mark) >= 4]

        def same(text: str) -> bool:
            said = flat(text)
            return any(SequenceMatcher(None, said, mark, autojunk=False).find_longest_match().size >= max(4, 0.5 * min(len(said), len(mark))) for mark in marks)
        if marks:
            with self.lock:
                self.all = [one for one in self.all if one.kind != SIGN or not same(one.text)]

    def _absorb(self, one: Sighting) -> None:
        """The same sign may have been taken up twice, as long as one reading of it was garbled."""
        for other in [s for s in self.all if s is not one and s.kind == one.kind and not s.busy and abs(s.last - one.last) < SAME_S and alike(s.text, one.text)]:
            # What stands was read off a piece of the board: where the whole of it was read well too, that is what it says.
            # Not where an AI has read it: it was shown the sign, and her own reading was the hazy one.
            more = [said for said, (_, good) in other.said.items() if not one.by and good >= 0.88 and flat(one.text) in flat("".join(said)) and len(flat("".join(said))) >= len(flat(one.text)) + 2
                    and not garbled(" ".join(said))]
            if more:
                one.lines = one.fixed = max(more, key=lambda said: (len(flat("".join(said))), other.said[said][1]))
                one.text = " ".join(one.lines)
            for said, (times, good) in other.said.items():
                before = one.said.get(said, (0, 0.0))
                one.said[said] = (before[0] + times, max(before[1], good))
            one.by = one.by or other.by
            one.keys |= other.keys
            one.first, one.last, one.shown = min(one.first, other.first), max(one.last, other.last), one.shown or other.shown
            one.views = sorted([*one.views, *other.views], key=lambda view: -view[0])[:VIEWS]
            self.all.remove(other)

    def vehicle(self, number: int, words: str, colour: str, picture: Any, at: float, area: float, whole: bool = True) -> Sighting:
        """A vehicle is in the picture. ``whole``: none of it is cut off by the edge."""
        key = f"v{number}"
        with self.lock:
            one = next((s for s in reversed(self.all) if s.kind == VEHICLE and key in s.keys), None)
            if one is None:
                one = self._new(VEHICLE, at)
                one.keys.add(key)
            one.text, one.colour, one.last = words or one.text, colour or one.colour, max(one.last, at)
            good = (area ** 0.5) * (1.0 if whole else 0.6) * min(1.0, 0.5 + sharp(picture) / 60) if picture is not None else 0.0
            last = next((view for view in one.views if view[1] is one.newest), None)
            if last is not None and at - one.taken < APART_S:
                if good > last[0]:                  # a better view of the same moment takes its place
                    one.views, one.newest = [view for view in one.views if view is not last], picture
                    self._keep(one, picture, good)
            elif picture is not None:
                one.taken, one.newest = at, picture
                self._keep(one, picture, good)
            if one.done and one.tries < 3 and one.views and one.views[0][0] > (NEARER if one.text.endswith("airplane") and not one.tail else BETTER) * one.looked:
                one.done = False
            return one

    def callsign(self, number: str, key: str, picture: Any, at: float, good: float) -> Sighting:
        """An aircraft's number was read. One letter more or less is another aircraft, so only the very same number is the same."""
        with self.lock:
            one = next((s for s in reversed(self.all) if s.kind == CALLSIGN and s.text == number), None) or self._new(CALLSIGN, at)
            one.text, one.lines, one.last = number, (number,), max(one.last, at)
            one.keys.add(key)
            self._keep(one, picture, good)
            return one

    def same(self, number: int, before: int) -> bool:
        """What was followed under one number is followed under another now: it keeps its views and what is known of it."""
        with self.lock:
            one = next((s for s in reversed(self.all) if s.kind == VEHICLE and f"v{before}" in s.keys), None)
            if one is None or any(f"v{number}" in s.keys for s in self.all):
                return False
            one.keys.add(f"v{number}")
            return True

    def there(self, number: int, at: float) -> None:
        """It is still in the picture, also when no view of it is wanted: one that stands there is not gone by."""
        with self.lock:
            one = next((s for s in reversed(self.all) if s.kind == VEHICLE and f"v{number}" in s.keys), None)
            if one is not None:
                one.last = max(one.last, at)

    def wants_view(self, number: int, area: float) -> bool:
        """Whether a view of this size would be among the best of that vehicle: pictures are not cut out for nothing."""
        key = f"v{number}"
        with self.lock:
            one = next((s for s in reversed(self.all) if s.kind == VEHICLE and key in s.keys), None)
            return one is None or len(one.views) < VIEWS or area ** 0.5 > 1.12 * one.views[-1][0]

    def of(self, key: str) -> Optional[Sighting]:
        with self.lock:
            return next((s for s in reversed(self.all) if key in s.keys), None)

    def next(self, now: float, able: Iterable[str] = (SIGN, VEHICLE, CALLSIGN), first: str = "") -> Optional[Sighting]:
        """What is to be looked into now, marked as busy. ``first``: the one the person or she herself is on goes before all others."""
        able = tuple(able)
        with self.lock:
            open_ = [s for s in self.all if s.kind in able and not s.done and not s.busy and now >= s.again_at and s.views
                     and (now - s.first >= (LOOK_AFTER_S if s.kind == VEHICLE else READ_AFTER_S) or now - s.last > 0.5 or first and first in s.keys)]
            if not open_:
                return None
            one = max(open_, key=lambda s: (bool(first) and first in s.keys, s.tries == 0, s.kind != VEHICLE, s.views[0][0]))
            one.busy, one.tries, one.looked = True, one.tries + 1, one.views[0][0]
            return one

    def finish(self, one: Sighting, now: float, wait: bool = False) -> None:
        """``wait``: something it needs is still on its way, and it is asked again."""
        with self.lock:
            one.busy, one.done = False, not wait or one.tries >= 12
            one.again_at = now + AGAIN_S if wait else 0.0

    def known(self, kind: str) -> list[Sighting]:
        """What has been seen, the latest last."""
        with self.lock:
            return sorted((s for s in self.all if s.kind == kind), key=lambda s: s.first)

    def waiting(self) -> int:
        with self.lock:
            return sum(not s.done for s in self.all)
