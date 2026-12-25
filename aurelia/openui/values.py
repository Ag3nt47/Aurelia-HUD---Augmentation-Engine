# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Values the way the language sees them: JavaScript's conversions, in Python.

The language's values are strings, numbers, booleans, null, lists, objects and component
instances, and spec/language.md (section 3.1) fixes how one turns into another by ECMA-262. A
number is a Python int while it is whole and exact, otherwise a float. NaN never appears: where
JavaScript would give it, the result is 0.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Optional, Union

from ..spatial.schema import number_key
from .limits import MAX_DATA_CHARS, MAX_DATA_NODES, MAX_TEXT, Budget, TooMuch

Number = Union[int, float]

#: What JavaScript trims from both ends of a string.
JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_NUMBER = re.compile(r"[+-]?(?:[0-9]++(?:\.[0-9]*+)?+|\.[0-9]++)(?:[eE][+-]?[0-9]++)?+")
_INTEGER_BASES = {"0x": 16, "0o": 8, "0b": 2}
_BASE_DIGITS = {16: re.compile(r"[0-9a-fA-F]+"), 8: re.compile(r"[0-7]+"), 2: re.compile(r"[01]+")}
_MAX_EXACT = 2 ** 53
_MAX_DATA_DEPTH = 100


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def tidy(number: Number) -> Number:
    """A number as the language holds it: whole numbers as int, and never NaN."""
    if isinstance(number, int):
        return number if -_MAX_EXACT <= number <= _MAX_EXACT else float(number)
    if number != number:
        return 0
    if number.is_integer() and abs(number) <= _MAX_EXACT:
        return int(number)
    return number


def parse_number(text: str) -> float:
    """``Number(text)``: the whole text as one number, NaN when it is not one."""
    text = text.strip(JS_SPACE)
    if not text:
        return 0.0
    base = _INTEGER_BASES.get(text[:2].lower())
    if base:
        digits = text[2:]
        if len(digits) > 256 or not _BASE_DIGITS[base].fullmatch(digits):
            return math.nan
        return float(int(digits, base))
    if text.lstrip("+-") == "Infinity" and len(text) <= 9:
        return -math.inf if text[0] == "-" else math.inf
    return float(text) if _NUMBER.fullmatch(text) else math.nan


def parse_float(text: str) -> float:
    """``parseFloat(text)``: the number the text starts with, so ``"12abc"`` is 12."""
    text = text.lstrip(JS_SPACE)
    found = _NUMBER.match(text)
    if found:
        return float(found.group())
    infinite = re.match(r"([+-]?)Infinity", text)
    return math.nan if not infinite else -math.inf if infinite.group(1) == "-" else math.inf


def to_number(value: Any) -> Number:
    """What arithmetic and comparisons read: text that is no number, and anything else, is 0."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return tidy(value)
    if isinstance(value, str):
        return tidy(parse_number(value))
    return 0


def number_text(value: Number) -> str:
    """``String(number)``."""
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if value != value else "-Infinity" if value < 0 else "Infinity"
    return number_key(value)


def to_text(value: Any, budget: Optional[Budget] = None) -> str:
    """``String(value)``, with null as nothing."""
    if value is None:
        return ""
    if isinstance(value, str):
        if budget is not None:
            budget.spend(weight(value))
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return number_text(value)
    if isinstance(value, list):
        budget = budget or Budget()
        parts, size = [], 0
        for item in value:
            budget.spend()
            parts.append(to_text(item, budget))
            size += len(parts[-1]) + 1
            if size > MAX_TEXT:
                raise TooMuch("A text the program builds is too long.")
        return ",".join(parts)
    return "[object Object]"


def weight(value: Any) -> int:
    """How many extra steps it costs to read a value through once: a long text is not free."""
    return len(value) // 64 if isinstance(value, str) else 0


def clean_data(value: Any) -> Any:
    """A copy of data from outside or for outside: a tool's result, or what an action sends.

    Only what JSON can hold passes, within the limits on size and depth, and nothing inside it is
    shared with the original. Raises TooMuch or TypeError.
    """
    left = [MAX_DATA_NODES, MAX_DATA_CHARS]

    def copy(item: Any, depth: int) -> Any:
        left[0] -= 1
        if left[0] < 0 or depth > _MAX_DATA_DEPTH:
            raise TooMuch("The data is too large or too deeply nested.")
        if item is None or isinstance(item, bool):
            return item
        if isinstance(item, (int, float)):
            return tidy(item)
        if isinstance(item, str):
            left[1] -= len(item)
            if left[1] < 0:
                raise TooMuch("The data holds too much text.")
            return str(item) if item.isascii() else item.encode("utf-8", "replace").decode("utf-8")
        if isinstance(item, (list, tuple)):
            return [copy(one, depth + 1) for one in item]
        if isinstance(item, dict):
            return {to_text(copy(key, depth)): copy(one, depth + 1) for key, one in item.items()}
        raise TypeError(f"{type(item).__name__} is not data: use text, numbers, booleans, lists and dicts.")

    return copy(value, 0)


def truthy(value: Any) -> bool:
    """JavaScript's ToBoolean: every list, object and component is true, the empty ones too."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return bool(value) and value == value
    return True


def loosely_equal(a: Any, b: Any, budget: Optional[Budget] = None) -> bool:
    """``a == b`` by ECMA-262 IsLooselyEqual."""
    if a is None or b is None:
        return a is None and b is None
    plain_a, plain_b = isinstance(a, (bool, int, float, str)), isinstance(b, (bool, int, float, str))
    if not plain_a and not plain_b:
        return a is b
    if not plain_a:
        a = to_text(a, budget)
    if not plain_b:
        b = to_text(b, budget)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return (parse_number(a) if isinstance(a, str) else a) == (parse_number(b) if isinstance(b, str) else b)


def same(a: Any, b: Any) -> bool:
    """Whether two plain values are the same one: ``1`` is not ``true`` and not ``"1"``."""
    return isinstance(a, bool) == isinstance(b, bool) and isinstance(a, str) == isinstance(b, str) and a == b


def text_length(text: str) -> int:
    """``text.length``: UTF-16 units, so an emoji counts as two."""
    return len(text) + sum(1 for letter in text if letter > "\uffff") if not text.isascii() else len(text)


def member(value: Any, name: str) -> Any:
    """``value.name`` for one value, by data alone: a dict's key, or an element of a list. Nothing
    is ever looked up on a Python object."""
    if isinstance(value, dict):
        return value.get(name)
    if isinstance(value, (list, str)) and len(name) <= 9:
        if name == "length":
            return text_length(value) if isinstance(value, str) else len(value)
        if name.isascii() and name.isdigit() and (name == "0" or name[0] != "0") and int(name) < len(value):
            return value[int(name)]
    return None


# The order ICU's root collation gives what is not a letter: space, punctuation, symbols, digits.
_ORDER = {letter: index for index, letter in enumerate("_-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$")}


def collation_key(text: str) -> tuple:
    """A key that sorts text the way ``localeCompare`` does in the root locale: letters without
    their accents and case first, then accents, then small letters before capitals.

    Python has no collation of its own that is the same on every machine. This one is exact for
    Latin, Greek and Cyrillic text and orders other scripts by code point.
    """
    base, accents, capitals = [], [], []
    for letter in unicodedata.normalize("NFD", text):
        if unicodedata.combining(letter):
            accents.append((len(base), ord(letter)))
            continue
        if letter.isspace():
            place = (0, 0, 0)
        elif letter in _ORDER:
            place = (1, _ORDER[letter], 0)
        elif letter.isdigit():
            place = (3, unicodedata.digit(letter, 0), 0)
        elif letter.isalpha():
            place = (4, *([ord(part) for part in letter.casefold()] + [0])[:2])
        else:
            place = (2, ord(letter), 0)
        base.append(place)
        capitals.append(letter.isupper())
    return base, accents, capitals
