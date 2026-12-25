"""The ``pattern`` rule's regular expressions, matched in time that cannot run away.

A model writes the pattern and a user the text, so handing both to ``re`` would let a pattern
like ``(a+)+$`` hold the HUD for years. This engine walks the text once and keeps every place in
the pattern that is still possible, so the work is at most their lengths multiplied. It knows
what language.md (section 5.4) asks for: classes, quantifiers, anchors, groups and alternation.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable, NamedTuple, Optional

MAX_PATTERN = 1_000
MAX_STEPS = 300_000
_MAX_PROGRAM = 2_000
_MAX_GROUPS = 40
_MAX_RANGES = 40

Test = Callable[[str], bool]


class BadPattern(ValueError):
    """The pattern is broken, too large, or uses something this engine does not know."""


class _Op(NamedTuple):
    """One instruction. "take" reads a character that passes ``test``, "fork" goes on in two
    places, "at" goes on only where the text is at an anchor, "done" is a match."""

    kind: str
    test: Optional[Test] = None
    first: int = 0
    second: int = 0
    anchor: str = ""


def _is_digit(letter: str) -> bool:
    return "0" <= letter <= "9"


def _is_word(letter: str) -> bool:
    return letter.isascii() and (letter.isalnum() or letter == "_")


def _is_space(letter: str) -> bool:
    return letter.isspace() or letter == "\ufeff"


_CLASSES: dict[str, Test] = {"d": _is_digit, "w": _is_word, "s": _is_space}
_CONTROLS = {"n": "\n", "r": "\r", "t": "\t", "v": "\v", "f": "\f", "0": "\0"}


def _negated(test: Test) -> Test:
    return lambda letter: not test(letter)


def _equals(wanted: str) -> Test:
    return lambda letter: letter == wanted


def _between(low: str, high: str) -> Test:
    return lambda letter: low <= letter <= high


class _Compiler:
    """Reads a pattern into instructions. Each method leaves its instructions at the end of the
    list, so what follows a piece simply comes after it."""

    def __init__(self, pattern: str) -> None:
        self._text = pattern
        self._at = 0
        self._groups = 0
        self.ops: list[_Op] = []

    def compile(self) -> list[_Op]:
        self._either()
        if self._at < len(self._text):
            raise BadPattern("a bracket is closed that was never opened")
        self._add(_Op("done"))
        return self.ops

    def _add(self, op: _Op) -> int:
        if len(self.ops) >= _MAX_PROGRAM:
            raise BadPattern("the pattern is too large")
        self.ops.append(op)
        return len(self.ops) - 1

    def _peek(self) -> str:
        return self._text[self._at:self._at + 1]

    def _next(self) -> str:
        letter = self._peek()
        if not letter:
            raise BadPattern("the pattern ends too early")
        self._at += 1
        return letter

    def _either(self) -> None:
        start, exits = len(self.ops), []
        self._sequence()
        while self._peek() == "|":
            self._at += 1
            self._move(start, 1)
            self.ops[start] = _Op("fork", first=start + 1, second=len(self.ops) + 1)
            exits.append(self._add(_Op("fork")))
            start = len(self.ops)
            self._sequence()
        for place in exits:
            self.ops[place] = _Op("fork", first=len(self.ops), second=len(self.ops))

    def _move(self, start: int, by: int) -> None:
        """Makes room before the instructions from ``start`` on."""
        moved = [op._replace(first=op.first + by, second=op.second + by) for op in self.ops[start:]]
        self.ops[start:] = [_Op("fork")] * by + moved
        if len(self.ops) > _MAX_PROGRAM:
            raise BadPattern("the pattern is too large")

    def _sequence(self) -> None:
        while self._peek() not in ("", "|", ")"):
            start = len(self.ops)
            repeats = self._piece()
            least, most = self._quantifier()
            if (least, most) != (1, 1):
                if not repeats:
                    raise BadPattern("nothing to repeat")
                self._repeat(start, least, most)

    def _piece(self) -> bool:
        """One character, class, group or anchor. Says whether it can be repeated."""
        letter = self._next()
        if letter in "^$":
            self._add(_Op("at", anchor=letter))
            return False
        if letter == "(":
            self._group()
        elif letter == "[":
            self._add(_Op("take", self._class()))
        elif letter == ".":
            self._add(_Op("take", lambda letter: letter not in "\n\r\u2028\u2029"))
        elif letter == "\\":
            if self._peek() in ("b", "B"):
                self._add(_Op("at", anchor=self._next()))
                return False
            self._add(_Op("take", self._escape()[0]))
        elif letter in "*+?":
            raise BadPattern("nothing to repeat")
        else:
            self._add(_Op("take", _equals(letter)))
        return True

    def _group(self) -> None:
        self._groups += 1
        if self._groups > _MAX_GROUPS:
            raise BadPattern("the pattern has too many groups")
        if self._peek() == "?":
            self._at += 1
            kind = self._next()
            if kind == "<" and self._peek() not in ("=", "!"):
                while self._next() != ">":
                    pass
            elif kind != ":":
                raise BadPattern("this kind of group is not known")
        self._either()
        if self._next() != ")":
            raise BadPattern("a group is not closed")

    def _quantifier(self) -> tuple[int, Optional[int]]:
        letter = self._peek()
        counts = {"*": (0, None), "+": (1, None), "?": (0, 1)}.get(letter)
        if counts:
            self._at += 1
        elif letter == "{":
            counts = self._counts()
        if counts is None:
            return 1, 1
        if self._peek() == "?":
            self._at += 1
        return counts

    def _counts(self) -> Optional[tuple[int, Optional[int]]]:
        """``{2}``, ``{2,}`` or ``{2,5}``. Anything else after ``{`` is plain text."""
        end = self._text.find("}", self._at, self._at + 12)
        low, comma, high = self._text[self._at + 1:max(end, self._at + 1)].partition(",")
        if end < 0 or not low.isdecimal() or not (high.isdecimal() or not high):
            return None
        self._at = end + 1
        least = int(low)
        most = int(high) if high else None if comma else least
        if most is not None and most < least:
            raise BadPattern("the numbers of a quantifier are out of order")
        return least, most

    def _repeat(self, start: int, least: int, most: Optional[int]) -> None:
        piece = [op._replace(first=op.first - start, second=op.second - start) for op in self.ops[start:]]
        del self.ops[start:]

        if max(least, most or 0) > _MAX_PROGRAM:
            raise BadPattern("the pattern repeats too often")

        def place() -> None:
            base = len(self.ops)
            for op in piece:
                self._add(op._replace(first=op.first + base, second=op.second + base))

        for _ in range(least):
            place()
        if most is None:
            fork = self._add(_Op("fork"))
            place()
            self._add(_Op("fork", first=fork, second=fork))
            self.ops[fork] = _Op("fork", first=fork + 1, second=len(self.ops))
            return
        forks = []
        for _ in range(most - least):
            forks.append(self._add(_Op("fork")))
            place()
        for fork in forks:
            self.ops[fork] = _Op("fork", first=fork + 1, second=len(self.ops))

    def _escape(self) -> tuple[Test, Optional[str]]:
        """What follows a backslash: its test, and the character itself when it is one."""
        letter = self._next()
        if letter.lower() in _CLASSES:
            test = _CLASSES[letter.lower()]
            return (test if letter.islower() else _negated(test)), None
        size = {"x": 2, "u": 4}.get(letter)
        if size:
            digits = self._text[self._at:self._at + size]
            if len(digits) == size and all(digit in "0123456789abcdefABCDEF" for digit in digits):
                self._at += size
                letter = chr(int(digits, 16))
        elif letter in "123456789k":
            raise BadPattern("a pattern cannot refer back to a group")
        else:
            letter = _CONTROLS.get(letter, letter)
        return _equals(letter), letter

    def _class(self) -> Test:
        """``[...]`` or ``[^...]``."""
        inverted = self._peek() == "^"
        self._at += inverted
        letters: set[str] = set()
        tests: list[Test] = []
        while self._peek() != "]":
            test, low = self._member()
            if low is not None and self._peek() == "-" and self._text[self._at + 1:self._at + 2] not in ("]", ""):
                self._at += 1
                other, high = self._member()
                if high is None:
                    letters.add("-")
                    tests.append(other)
                elif high < low:
                    raise BadPattern("a range is out of order")
                else:
                    low, test = None, _between(low, high)
            if low is None:
                tests.append(test)
            else:
                letters.add(low)
            if len(tests) > _MAX_RANGES:
                raise BadPattern("a class has too many ranges")
        self._at += 1
        tests.append(letters.__contains__)
        return lambda letter: any(test(letter) for test in tests) != inverted

    def _member(self) -> tuple[Test, Optional[str]]:
        letter = self._next()
        if letter != "\\":
            return _equals(letter), letter
        if self._peek() == "b":
            self._at += 1
            return _equals("\b"), "\b"
        return self._escape()


@lru_cache(maxsize=64)
def _compiled(pattern: str) -> tuple[_Op, ...]:
    if len(pattern) > MAX_PATTERN:
        raise BadPattern("the pattern is too long")
    return tuple(_Compiler(pattern).compile())


def found_in(pattern: str, text: str) -> bool:
    """Whether the pattern matches anywhere in the text. Raises BadPattern when it is no pattern
    for this engine. A text too long to finish checking does not match."""
    ops, steps = _compiled(pattern), 0
    places: set[int] = set()
    for at in range(len(text) + 1):
        before = _is_word(text[at - 1]) if at else False
        after = _is_word(text[at]) if at < len(text) else False
        anchors = {"^": at == 0, "$": at == len(text), "b": before != after, "B": before == after}
        waiting, places = [0, *places], set()
        takes = []
        while waiting:
            place = waiting.pop()
            if place in places:
                continue
            places.add(place)
            op = ops[place]
            if op.kind == "done":
                return True
            if op.kind == "take":
                takes.append(place)
            elif op.kind == "fork":
                waiting += (op.first, op.second)
            elif anchors[op.anchor]:
                waiting.append(place + 1)
        steps += len(places)
        if at == len(text) or steps > MAX_STEPS:
            return False
        places = {place + 1 for place in takes if ops[place].test(text[at])}
    return False
