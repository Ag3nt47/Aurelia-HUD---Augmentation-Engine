"""One sign is read many times, from afar, half hidden and at an angle, and each time a little differently. What all of those
readings say together is one sign: a scrap of it adds nothing, a fuller reading takes the scrap's place, and a letter that looks
like another is set right where that makes a word of it.

Only what is written is compared here, so it holds while the camera moves and after the sign has gone by.
"""

from __future__ import annotations

import gzip
import re
from bisect import bisect_left
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from importlib.resources import files
from typing import Iterable, Optional

#: Letters the reader takes for each other in capitals and figures, both ways.
_PAIRS = ("cg", "ce", "ef", "il", "i1", "l1", "o0", "oq", "od", "uv", "s5", "b8", "z2", "g6", "hn", "pr", "yv", "vw", "mn")
_LIKE: dict[str, str] = {}
for _a, _b in _PAIRS:
    _LIKE[_a], _LIKE[_b] = _LIKE.get(_a, "") + _b, _LIKE.get(_b, "") + _a
_THIN = "il"                    # a thin letter between two others is soon lost
LEAST = 5                       # of fewer letters too many words can be made
SCRAP = 4                       # as long as this, a word nobody knows is not yet a word
SURE = 0.93
SHORT = {"us", "uk", "eu", "ny", "la", "wc", "tv", "cd", "dj", "vr", "ai", "hm"}        # two letters that do stand on signs
#: Words that run together with the next one where the reader lost the gap between them: "ofeditors", "fromall".
_GLUE = ("from", "with", "your", "that", "this", "the", "and", "for", "are", "all", "you", "our", "has", "of", "to", "in", "is", "at", "by", "on", "we", "a")
ENGLISH = {"US", "GB", "IE", "AU", "NZ", "CA"}


@lru_cache(maxsize=1)
def english() -> frozenset[str]:
    with (files("aurelia") / "data" / "english.txt.gz").open("rb") as raw:
        return frozenset(gzip.decompress(raw.read()).decode().split("\n"))


#: Letters that are written without a gap, also between them and the English beside them.
_GAPLESS = "\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f"


def words(text: str) -> list[str]:
    return [word for word in re.findall(rf"[{_GAPLESS}]+|[^\W_{_GAPLESS}]+(?:['’][^\W_{_GAPLESS}]+)*", text.lower())]


def _bare(word: str) -> str:
    return re.sub(r"['’]", "", word)


def known(word: str) -> bool:
    word = re.sub(r"['’]s$", "", word.lower())
    return word in english()


@lru_cache(maxsize=1)
def _towns() -> frozenset[str]:
    """Names of towns, which are often one letter away from a word: Redding is not "redoing"."""
    from .places import _table
    return frozenset(part for name in _table() for part in name.split() if len(part) >= LEAST)


def righted(word: str) -> str:
    """The word with one letter set right, when there is just one that makes an English word of it. "EUPHORIG" is EUPHORIC."""
    low = word.lower()
    if len(low) < LEAST or not low.isascii() or not low.isalnum() or sum(c.isdigit() for c in low) > 1 or known(low):
        return word
    could = {low[:n] + other + low[n + 1:] for n, letter in enumerate(low) for other in _LIKE.get(letter, "") if other.isalpha()}
    found = {one for one in could if one in english()}
    if not found and low.isalpha() and len(low) > LEAST:
        found = {one for n in range(len(low) + 1) for thin in _THIN if (one := low[:n] + thin + low[n:]) in english()}
    if len(found) != 1 or low in _towns():
        return word
    one = found.pop()
    return one.upper() if word.isupper() or not word.isalpha() and word.upper() == word else one.capitalize() if word[0].isupper() else one


@lru_cache(maxsize=2000)
def parted(word: str) -> str:
    """"25yearsof" is "25 years of". Only small letters, and only where one of the small words of English is at either end: STARBUCKS is a name."""
    figures = re.fullmatch(r"(\d{1,4})([a-z]{4,})", word)
    if figures:
        rest = parted(figures[2])
        return f"{figures[1]} {rest}" if rest != figures[2] or known(rest) else word
    if len(word) < 5 or not word.isascii() or not word.islower() or not word.isalpha() or known(word):
        return word
    for small in _GLUE:
        for rest, before in ((word[len(small):], True), (word[:-len(small)], False)):
            if not (word.startswith(small) if before else word.endswith(small)) or len(rest) < (5 if small == "a" else 4):
                continue
            whole = rest if known(rest) else parted(rest) if len(rest) >= 7 else rest
            if whole != rest or known(rest):
                return f"{small} {whole}" if before else f"{whole} {small}"
    return word


def set_right(text: str, country: str = "") -> str:
    """All of a sign. Only where English is to be expected: in such a country, or beside another English word."""
    all_of = words(text)
    if country.upper() not in ENGLISH and not any(len(word) >= LEAST and known(word) for word in all_of):
        return text
    return re.sub(r"[^\W_]+", lambda found: righted(found[0]) if (apart := parted(found[0])) == found[0] else apart, text)


def part(new: str, old: str) -> bool:
    """Whether one word is another, misread or cut off."""
    new, old = _bare(new), _bare(old)
    if new == old:
        return True
    if any(c.isdigit() for c in new) or len(new) < 3 and new.isascii():
        return False                            # 33 is neither 38 nor a part of 133
    if re.fullmatch(f"[{_GAPLESS}]+", new) and re.fullmatch(f"[{_GAPLESS}]+", old):
        # Each of these is a word or half of one, and the reader takes some for others: most of the shorter one in the longer, in the same order.
        few = min(len(new), len(old))
        return new in old or old in new or few >= 3 and sum(one.size for one in SequenceMatcher(None, new, old, autojunk=False).get_matching_blocks()) >= 0.6 * few
    if new in old:
        return not known(new) or len(new) >= len(old) - 1               # "PARK" on a door is no scrap of "BRYANTPARK"
    return len(new) >= LEAST and abs(len(new) - len(old)) <= 2 and not (known(new) and known(old)) and SequenceMatcher(None, new, old, autojunk=False).ratio() >= 0.75


def _share(new: list[str], old: list[str]) -> float:
    """How much of the one is in the other, by letters."""
    tells = [word for word in new if len(word) >= 3 or any(c.isdigit() for c in word) or not word.isascii()] or new
    all_of = sum(map(len, tells))
    return sum(len(word) for word in tells if any(part(word, other) or 2 * len(other) >= len(word) and len(other) >= LEAST and part(other, word) for other in old)) / all_of if all_of else 0.0


def worth(text: str, seen: Iterable[str] = ()) -> float:
    """How much a reading says: words count for it, scraps against it. ``seen``: words that were read before, known or not."""
    seen = {_bare(word) for word in seen}
    return sum(len(word) * (1.0 if known(word) or word.isdigit() or not word.isascii() else 0.7 if _bare(word) in seen else 0.3 if len(word) > LEAST else -0.4) for word in words(text))


SAME, BETTER = "same", "better"


@dataclass
class Match:
    index: int
    how: str                    # SAME: it says nothing new. BETTER: it takes the earlier one's place


_SERIAL = re.compile(r"(?:\d{1,3} )?([A-Z]{1,4}-\d{3,6})")


def serial(text: str) -> str:
    """A number like those on ships and aircraft, without figures the reader saw in the emblem before it: "292 PCG-1636". "" when it is none."""
    found = _SERIAL.fullmatch(" ".join(text.split()))
    return found[1] if found else ""


def compare(new: str, earlier: list[str]) -> Optional[Match]:
    """Which of the earlier readings this is another of. Nothing when it is a sign of its own."""
    if number := serial(new):
        for n, text in enumerate(earlier):
            other = serial(text)
            if other and (number.endswith(other) or other.endswith(number)):
                return Match(n, BETTER if len(number) > len(other) else SAME)       # "G-1636" is the end of PCG-1636, behind a door
    mine = words(new)
    if not mine or all(word.isdigit() for word in mine):
        return None                             # a number is itself, or another number
    best: Optional[tuple[float, int]] = None
    for n, text in enumerate(earlier):
        theirs = words(text)
        if not theirs or all(word.isdigit() for word in theirs):
            continue
        if {w for w in mine if w.isdigit()} - set(theirs) and {w for w in theirs if w.isdigit()} - set(mine):
            continue                            # "Gate 4" is not "Gate 5"
        share = max(_share(mine, theirs), _share(theirs, mine))
        fresh = [word for word in mine if known(word) and len(word) > 3 and not any(part(word, other) or part(other, word) for other in theirs)]
        gone = [word for word in theirs if known(word) and len(word) > 3 and not any(part(word, other) or part(other, word) for other in mine)]
        if fresh and gone:
            continue                            # each says something that the other does not
        if share >= 0.7 and (best is None or share > best[0]):
            best = share, n
    if best is None:
        return None
    old = earlier[best[1]]
    # A word of the old one that is a misreading of one in the new speaks for nothing.
    stands = [word for word in words(old) if not any(known(other) and not known(word) and part(word, other) for other in mine)]
    return Match(best[1], BETTER if worth(joined(new, old), stands) > worth(old, stands) + 1 else SAME)


def joined(new: str, old: str) -> str:
    """The better reading, with each word as whole as it was read in either."""
    if serial(new) and serial(old):
        return max(serial(new), serial(old), key=len)
    theirs = [word for word in re.findall(r"[^\W_]+(?:['’][^\W_]+)*", old) if len(word) > 3]

    def whole(found: re.Match) -> str:
        word = found[0]
        return next((other for other in theirs if len(other) > len(word) > 2 and known(other) and not known(word) and part(word.lower(), other.lower())), word)
    return re.sub(r"[^\W_]+(?:['’][^\W_]+)*", whole, new)


def half(text: str) -> bool:
    """Whether what stands at the very edge of the picture is most likely the end of a word: "KOF" of BOOK OF."""
    mine = words(text)
    return bool(mine) and all(word.isalpha() and word.isascii() and len(word) <= SCRAP and not (known(word) and len(word) > 2) for word in mine)


@lru_cache(maxsize=1)
def _both_ways() -> tuple[list[str], list[str]]:
    plain = [word for word in english() if word.isalpha()]
    return sorted(plain), sorted(word[::-1] for word in plain)


@lru_cache(maxsize=2000)
def cut(word: str) -> bool:
    """Whether it is the first or the last piece of an English word, and no word or town itself: CELEBRA, UGGAGE."""
    if len(word) < LEAST or not word.isascii() or not word.isalpha() or known(word) or word in _towns():
        return False
    for held, piece in zip(_both_ways(), (word, word[::-1])):
        at = bisect_left(held, piece)
        if at < len(held) and held[at].startswith(piece):
            return True
    return False


def scrap(text: str, score: float) -> bool:
    """Letters that are no word: a few that were not read for certain, two however sure, a row of cut-off pieces ("KOF 10N"), or a
    piece of a longer word.
    Worth a window only when they are read again."""
    mine = words(text)
    odd = [word for word in mine if word.isascii() and word.isalpha() and len(word) <= SCRAP and not known(word)]
    if any(map(cut, mine)) and all(word in odd or cut(word) for word in mine):
        return True
    if not odd:
        return False
    if len(mine) == 1:
        return score < SURE or len(mine[0]) <= 2 and mine[0] not in SHORT
    if len(text.split()) == 1:
        return score < SURE and len(odd) == len(mine)               # 9N-AIY is one thing, and no row of pieces
    mixed = [word for word in mine if word.isascii() and len(word) <= 3 and word.isalnum() and not word.isalpha() and not word.isdigit()]
    return len(odd) + len(mixed) == len(mine) and (bool(mixed) or score < SURE)


def overlapped(a: str, b: str) -> str:
    """One number of two halves that lie over each other: "PCG-16" and "G-1636" are PCG-1636. What they share has a letter and two
    figures in it at least; else nothing."""
    def halves(first: str, second: str) -> str:
        for long in range(min(len(first), len(second)) - 1, 2, -1):
            shared = second[:long]
            if first.endswith(shared) and any(c.isalpha() for c in shared) and sum(c.isdigit() for c in shared) >= 2:
                return first + second[long:]
        return ""
    a, b = a.strip().upper(), b.strip().upper()
    if " " in a or " " in b or not all(any(c.isdigit() for c in one) and len(one) <= 12 for one in (a, b)):
        return ""
    return halves(a, b) or halves(b, a)
