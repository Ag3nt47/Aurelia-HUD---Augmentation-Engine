"""Which letters a sign is written in, which reader knows them, and in what order they are read.

The reader for Arabic letters goes over a line from left to right like the others, and so it gives the last letter of every word
first: what it said was written backwards, was found in no table and on no map, and no translator could make anything of it.
``in_order`` puts it right, with the numbers and Latin words in it left as they are.

Persian, Urdu and Arabic share most letters and write a few of them differently, and a reader takes one form for the other.
``as_written`` gives the forms of a country, ``folded`` one form for all, for comparing.

``Letters`` says which other reader is asked beside the usual one. First the one of the country the video is in. Where that is not
known, or where signs of another country hang, the lettering itself says it: what the usual reader can make nothing of is given to
the other readers, and the one that reads two such pieces plainly, in letters of its own, is the one.
"""

from __future__ import annotations

import re
import threading
from collections import Counter, deque
from typing import Any, Callable, Iterable, Optional, Sequence

#: Letters that run from right to left: Hebrew and Arabic, with the forms of each letter that some readers give.
_BACK = "\u0590-\u05ff\u0620-\u065f\u066e-\u06ef\u06fa-\u08ff\ufb1d-\ufdfd\ufe70-\ufefc"
_ARABIC = re.compile(r"[\u0620-\u064a\u066e-\u06d3\u06fa-\u06ff\u0750-\u077f\ufb50-\ufdfd\ufe70-\ufefc]")
_RTL = re.compile(f"[{_BACK}]")
#: What runs from left to right also within such a line: numbers, in any figures, and words in other letters.
_FORTH = re.compile(rf"(?:[^\W_{_BACK}]|[\u0660-\u0669\u06f0-\u06f9])(?:[^{_BACK}\u060c\u061b\u061f()\[\]«»<>]*(?:[^\W_{_BACK}]|[\u0660-\u0669\u06f0-\u06f9])[%°]?)?")
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")
_FIGURES = {ord(sign): str(n % 10) for n, sign in enumerate("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")} | {ord("٫"): ".", ord("٬"): ",", ord("٪"): "%"}
_PERSIAN = str.maketrans("كيىةۀ", "کییهه")
_ARAB = str.maketrans("کیہھ", "كيهه")
#: One form for letters that are written one way here and another way there. Marks above and below go.
_ONE = str.maketrans("كيىۍېۀہھةأإآٱؤئڤ", "کییییههههاااا" + "ویف")
_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
#: Letters that only their dots tell apart. In a moving picture the dots go first.
_DOTS = str.maketrans("پتثنیئجچخذزژشضظغقگ", "ببببببحححدررسصطعفک")
#: Countries where the letters of Persian are written, and those of Urdu.
PERSIAN, URDU = frozenset({"IR", "AF"}), frozenset({"PK"})

UNREAD = 0.8                    # read less well than this by the usual reader, it may be in letters she does not know
PLAIN_IN = 0.8                  # so well must another reader read it, for its word to count
VOTES = 2                       # pieces of lettering that must say the same
HOPELESS = 0.6                  # lettering as tall and as long as a word, and read as badly as this: for that a reader is fetched
AT_LEAST, TALL, LONG = 4, 16, 2.5
#: Each reader, and the letters that only it knows. In the order in which they are tried where nothing says which.
OWN = (("arabic", _ARABIC), ("eslav", re.compile(r"[\u0400-\u04ff]")), ("korean", re.compile(r"[\uac00-\ud7af]")), ("greek", re.compile(r"[\u0370-\u03ff]")), ("thai", re.compile(r"[\u0e00-\u0e7f]")))


def backwards(text: str) -> bool:
    """Whether this is written from right to left."""
    return len(_RTL.findall(text)) * 2 > len(re.findall(r"[^\W\d_]", text))


def in_order(text: str) -> str:
    """What a reader said, going from left to right, as one reads and types it. Only for a line with letters that run the other way."""
    if not _RTL.search(text):
        return text
    out = _FORTH.sub(lambda run: run[0][::-1], text)[::-1]
    at = [run.span() for run in _FORTH.finditer(text)]                      # what stands between such runs is mirrored: a bracket opens to the other side
    whole = len(text)
    kept = [(whole - b, whole - a) for a, b in at]
    return "".join(sign if any(a <= n < b for a, b in kept) else sign.translate(_MIRROR) for n, sign in enumerate(out))


def along(pieces: Iterable[Any], x: Callable[[Any], float] = lambda one: one.box[0]) -> list[Any]:
    """Pieces of one line in the order they are read: from the right, where most of what is written there runs that way."""
    pieces = sorted(pieces, key=x)
    return pieces[::-1] if sum(backwards(one.text) for one in pieces) * 2 > sum(bool(re.search(r"[^\W\d_]", one.text)) for one in pieces) else pieces


def figures(text: str) -> str:
    """The same with the figures everybody knows: "۸۰" is 80."""
    return text.translate(_FIGURES)


def as_written(text: str, country: str = "") -> str:
    """With the letters of the language: the reader knows Arabic best, and gives its k and y in Persian words too."""
    if country in PERSIAN or country not in PERSIAN | URDU and re.search("[پچژگ]", text) and not re.search("[ةٹڈڑںے]", text):
        return text.translate(_PERSIAN)
    return text


def folded(text: str) -> str:
    """One form for what is the same word: without marks, and with one k, one y, one a. Other letters are left alone."""
    return figures(_MARKS.sub("", text).translate(_ONE)) if _ARABIC.search(text) else text


def without_dots(text: str) -> str:
    """Only the strokes, where a dot was missed or seen that is not there."""
    return folded(text).translate(_DOTS)


_LANDS = re.compile(r"ایران|مصر|السعودی[هة]|الامارات|الاردن|الکویت|قطر|عمان|البحرین|العراق|لبنان|المغرب|دبی|ابوظبی|\b(?:IR|I\.?R\.?\s*IRAN|IRAN|KSA|EGYPT|UAE|DUBAI|QATAR|KUWAIT|JORDAN|OMAN|IRAQ)\b", re.IGNORECASE)


def plate(text: str) -> bool:
    """Whether a line with Arabic letters may be a number plate: figures, one to three letters that stand alone, and the country at most.
    "۵۰۰ م" is a distance, and no plate."""
    if not _ARABIC.search(text):
        return False
    rest = _LANDS.sub(" ", folded(text))
    letters, many = re.findall(r"[^\W\d_]+", rest), len(re.findall(r"\d", rest))
    if not letters or not 3 <= many <= 8 or sum(map(len, letters)) > 3 or any(word in ("کم", "طن", "متر") for word in letters):
        return False
    return not re.fullmatch(r"\s*(?:م\s*[\d.,]+|[\d.,]+\s*م)\s*", rest)


def reader_of(land: str) -> str:
    """The reader for what is spoken in a country, or ""."""
    from .tongues import READER, SPOKEN
    spoken = SPOKEN.get(land, "").split()
    return READER.get(spoken[0], "") if spoken else ""


def reader_by(text: str) -> str:
    """The reader for the letters a text is in, such as the title of the video. "" for those the usual one knows."""
    count = Counter({name: len(letters.findall(text)) for name, letters in OWN})
    name, many = count.most_common(1)[0]
    return name if many >= 3 else ""


class Letters:
    """Which other readers are asked. Only from the thread that reads: trying a piece takes some hundredths of a second."""

    TRIED_AT_ONCE = 3

    def __init__(self, nets: Any) -> None:
        self.nets, self._lock = nets, threading.Lock()
        self.clear()

    def clear(self) -> None:
        """Another video."""
        self._votes: Counter = Counter()
        self._left: deque = deque(maxlen=12)        # what is still to be tried: the strip, how badly it was read, and who had it already
        self._hopeless, self._asked = 0, ""
        getattr(self.nets, "unread", deque()).clear()

    def ask(self, land: str = "", title: str = "") -> str:
        """The readers to ask beside the usual one, as ``Nets.writing`` wants them: "arabic", "latin arabic", "". Each is fetched when it is first of use."""
        want = self.nets.abilities.want
        named = list(dict.fromkeys(filter(None, (reader_of(land), reader_by(title)))))
        with self._lock:
            self._try(named, bool(land))
            seen = [name for name, times in self._votes.most_common() if times >= VOTES]
        return " ".join(name for name in dict.fromkeys([*named, *seen]) if want(f"reader_{name}"))

    def _try(self, named: Sequence[str], known: bool) -> None:
        """Some of what nobody could read is given to the readers that are there and were not asked."""
        unread = getattr(self.nets, "unread", None)
        while unread:
            strip, score = unread.popleft()
            self._left.append([strip, score, set(named)])
            self._hopeless += score < HOPELESS and strip.shape[0] >= TALL and strip.shape[1] >= LONG * strip.shape[0]
        here = [name for name, _ in OWN if self.nets.abilities.has(f"reader_{name}")]
        tries = 0
        for one in list(self._left):
            strip, _, had = one
            for name in here:
                if name in had or self._votes[name] >= VOTES:
                    continue
                if tries >= self.TRIED_AT_ONCE:
                    return
                tries += 1
                had.add(name)
                if self._reads(name, strip):
                    self._votes[name] += 1
                    had.update(other for other, _ in OWN)
        if known or self._votes or self._hopeless < AT_LEAST:
            return                              # it is known where this is: no reader is fetched for a smear
        missing = next((name for name, _ in OWN if name not in here), "")
        if missing and self._asked != missing and not self._asked:
            self._asked = missing               # one for each video, and it is kept: five in all, of 8 MB each
            self.nets.abilities.want(f"reader_{missing}")

    def _reads(self, name: str, strip: Any) -> bool:
        text, score = self.nets._line(f"reader_{name}", strip, False, False)
        own = len(dict(OWN)[name].findall(text))
        return score >= PLAIN_IN and own >= 3 and own * 10 >= 7 * len(re.sub(r"[\W\d_]", "", text))


def other(text: str) -> bool:
    """Whether it is in other letters than Latin ones."""
    return bool(_RTL.search(text) or reader_by(text) or re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text))


def paired(lines: Sequence[str]) -> list[tuple[str, str]]:
    """The names on a sign in two scripts, each with its other form: ("Kordestan", "کردستان"). A sign gives both in the same order.
    Where there are not as many of one as of the other, each stands by itself."""
    own = [line for line in lines if other(line) and re.search(r"[^\W\d_]{2}", line)]
    latin = [line for line in lines if line not in own and re.search(r"[^\W\d_]{2}", line)]
    if len(latin) == len(own):
        return list(zip(latin, own))
    return [(line, "") for line in latin] + [("", line) for line in own if not latin]


__all__ = ["Letters", "along", "as_written", "backwards", "figures", "folded", "in_order", "other", "paired", "plate", "reader_by", "reader_of", "without_dots"]
