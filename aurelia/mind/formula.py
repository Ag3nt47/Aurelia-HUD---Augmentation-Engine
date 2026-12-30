"""A small language for the figures of a small app: "amount * rate / 12", "if(days > 7, 0.9, 1) * price".

A formula is read by the parser below into plain tuples and worked out by the loop below that. Python's own ``eval``,
``exec`` and ``compile`` are never used, so whatever a model or a page puts into a formula, it can only be a sum:
there are no attributes, no indexing, no assignments, no loops, and no name but the app's own and those in ``FUNCTIONS``.
Its length, its depth and the steps it may take are bounded, so a formula always comes to an end soon.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Union

Value = Union[float, bool, str]

LONGEST = 400           # characters
DEEPEST = 24            # brackets in brackets
LARGEST = 1e18
TEXT = 200              # characters a text may have


class FormulaError(ValueError):
    """What is wrong with a formula, in a sentence."""


@dataclass
class Steps:
    """How much work is left: one step for each part of a formula that is worked out."""
    left: int = 50_000

    def take(self) -> None:
        self.left -= 1
        if self.left < 0:
            raise FormulaError("It takes too many steps to work out.")


# -- what a formula may call ------------------------------------------------------------------------------------
def _round(value: float, places: float = 0) -> float:
    places = int(max(-9, min(9, places)))
    scaled = value * 10.0 ** places         # half goes up, as in a shop; Python's own round goes to the even one
    return math.copysign(math.floor(abs(scaled) + 0.5 + 1e-12), scaled) / 10.0 ** places


def _root(value: float) -> float:
    if value < 0:
        raise FormulaError("There is no square root of a negative figure.")
    return math.sqrt(value)


def _log(name: str, work: Callable[[float], float]) -> Callable[[float], float]:
    def log(value: float) -> float:
        if value <= 0:
            raise FormulaError(f"{name} needs a figure above zero.")
        return work(value)
    return log


def _arc(name: str, work: Callable[[float], float]) -> Callable[[float], float]:
    def arc(value: float) -> float:
        if not -1 <= value <= 1:
            raise FormulaError(f"{name} needs a figure from -1 to 1.")
        return work(value)
    return arc


#: name -> (fewest figures it takes, most, what it does). All of these take and give plain figures.
FUNCTIONS: dict[str, tuple[int, int, Callable[..., float]]] = {
    "min": (1, 16, min), "max": (1, 16, max), "sum": (1, 16, lambda *v: math.fsum(v)), "avg": (1, 16, lambda *v: math.fsum(v) / len(v)),
    "abs": (1, 1, abs), "round": (1, 2, _round), "floor": (1, 1, math.floor), "ceil": (1, 1, math.ceil), "sign": (1, 1, lambda v: (v > 0) - (v < 0)),
    "clamp": (3, 3, lambda v, low, high: max(low, min(high, v))), "sqrt": (1, 1, _root), "exp": (1, 1, math.exp),
    "ln": (1, 1, _log("ln", math.log)), "log10": (1, 1, _log("log10", math.log10)), "log2": (1, 1, _log("log2", math.log2)),
    "sin": (1, 1, math.sin), "cos": (1, 1, math.cos), "tan": (1, 1, math.tan), "atan": (1, 1, math.atan), "atan2": (2, 2, math.atan2),
    "asin": (1, 1, _arc("asin", math.asin)), "acos": (1, 1, _arc("acos", math.acos)), "hypot": (2, 2, math.hypot),
    "rad": (1, 1, math.radians), "deg": (1, 1, math.degrees),
}
CONSTANTS = {"pi": math.pi, "e": math.e, "true": True, "false": False}

_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(\"[^\"]*\"|'[^']*')|(<=|>=|==|!=|<>|&&|\|\||\*\*|[-+*/%^()<>=,?:&!]))")
_SAME = {"&&": "and", "||": "or", "**": "^", "=": "==", "<>": "!=", "!": "not"}
#: How tightly each sign between two values holds.
_BINDS = {"or": 1, "and": 2, "==": 4, "!=": 4, "<": 5, "<=": 5, ">": 5, ">=": 5, "&": 6, "+": 7, "-": 7, "*": 8, "/": 8, "%": 8, "^": 10}


def _tokens(text: str) -> list[tuple[str, Any]]:
    out, at = [], 0
    text = text.translate(str.maketrans({"×": "*", "÷": "/", "−": "-", "·": "*", "“": '"', "”": '"', "’": "'"})).rstrip()
    while at < len(text):
        found = _TOKEN.match(text, at)
        if found is None:
            raise FormulaError(f"“{text[at:].strip()[:12]}” does not belong in a formula.")
        number, name, words, sign = found.groups()
        if number is not None:
            if float(number) > LARGEST:
                raise FormulaError(f"{number[:12]} is larger than I can write.")
            out.append(("number", float(number)))
        elif name is not None:
            out.append(("sign", name.lower()) if name.lower() in ("and", "or", "not") else ("name", name))
        elif words is not None:
            out.append(("text", words[1:-1][:TEXT]))
        else:
            out.append(("sign", _SAME.get(sign, sign)))
        at = found.end()
    return out


class _Reader:
    """Reads one formula from the left, holding what binds tighter together first."""

    def __init__(self, text: str) -> None:
        self.tokens, self.at = _tokens(text), 0

    def next(self) -> tuple[str, Any]:
        return self.tokens[self.at] if self.at < len(self.tokens) else ("end", "")

    def take(self, sign: str) -> bool:
        if self.next() == ("sign", sign):
            self.at += 1
            return True
        return False

    def need(self, sign: str) -> None:
        if not self.take(sign):
            raise FormulaError(f"A “{sign}” is missing" + (f" before “{self.next()[1]}”." if self.next()[0] != "end" else " at the end."))

    def value(self, deep: int, least: int = 0) -> tuple:
        if deep > DEEPEST:
            raise FormulaError("It is nested too deep.")
        left = self.one(deep)
        while True:
            kind, sign = self.next()
            if kind == "sign" and sign == "?" and least == 0:
                self.at += 1
                yes = self.value(deep + 1)
                self.need(":")
                left = ("if", left, yes, self.value(deep + 1))
                continue
            binds = _BINDS.get(sign) if kind == "sign" else None
            if binds is None or binds < least:
                if kind in ("number", "name", "text"):
                    raise FormulaError(f"A sign is missing before “{sign if kind != 'number' else f'{sign:g}'}”.")
                return left
            self.at += 1
            # 2 ^ 3 ^ 2 is read from the right, everything else from the left.
            left = ("sign", sign, left, self.value(deep + 1, binds if sign == "^" else binds + 1))

    def one(self, deep: int) -> tuple:
        if deep > DEEPEST:
            raise FormulaError("It is nested too deep.")
        kind, what = self.next()
        self.at += 1
        if kind in ("number", "text"):
            return ("is", what)
        if kind == "name":
            if self.take("("):
                given = []
                while not self.take(")"):
                    if given:
                        self.need(",")
                    given.append(self.value(deep + 1))
                    if len(given) > 16:
                        raise FormulaError(f"{what} is given too much.")
                return ("call", what.lower(), tuple(given))
            return ("name", what)
        if kind == "sign" and what == "(":
            inner = self.value(deep + 1)
            self.need(")")
            return inner
        if kind == "sign" and what in ("-", "+"):
            inner = self.value(deep + 1, 9)         # -2 ^ 2 is -4, as on paper
            return ("minus", inner) if what == "-" else inner
        if kind == "sign" and what == "not":
            return ("not", self.value(deep + 1, 3))
        raise FormulaError("It ends too soon." if kind == "end" else f"“{what}” stands where a value belongs.")


@dataclass(frozen=True)
class Formula:
    """A formula that was read. ``names`` are the values it needs, ``calls`` the functions it asks for."""
    text: str
    tree: tuple
    names: frozenset
    calls: frozenset

    def work(self, values: Mapping[str, Value], steps: Optional[Steps] = None, more: Mapping[str, Callable[..., Value]] = {}) -> Value:
        """The value it comes to. ``more``: functions an app brings, which look after their own input."""
        try:
            return _work(self.tree, values, steps or Steps(), more)
        except (OverflowError, ValueError, ZeroDivisionError) as error:
            raise error if isinstance(error, FormulaError) else FormulaError("It comes to no figure I can write.") from None


def read(text: Any) -> Formula:
    """The formula that ``text`` is; a leading "=" is allowed. Raises ``FormulaError`` with what is wrong."""
    if isinstance(text, bool) or isinstance(text, (int, float)):
        text = repr(text).lower() if isinstance(text, bool) else repr(text)
    if not isinstance(text, str) or not text.strip():
        raise FormulaError("There is no formula.")
    if len(text) > LONGEST:
        raise FormulaError(f"It is longer than {LONGEST} characters.")
    reader = _Reader(re.sub(r"^\s*=(?!=)", "", text))
    tree = reader.value(0)
    if reader.next()[0] != "end":
        raise FormulaError(f"“{reader.next()[1]}” is left over.")
    names, calls, stack = set(), set(), [tree]
    while stack:
        part = stack.pop()
        if part[0] == "name":
            names.add(part[1])
        elif part[0] == "call":
            calls.add(part[1])
            stack.extend(part[2])
        else:
            stack.extend(p for p in part[1:] if isinstance(p, tuple))
    return Formula(text, tree, frozenset(name for name in names if name.lower() not in CONSTANTS), frozenset(calls))


def _figure(value: Value) -> float:
    if isinstance(value, str):
        raise FormulaError(f"“{value[:24]}” is no figure.")
    return float(value)


def _kept(value: Any) -> Value:
    """A result that can be drawn: a finite figure of a sensible size, or a short text."""
    if isinstance(value, (str, bool)):
        return value[:TEXT] if isinstance(value, str) else value
    value = float(value)
    if not math.isfinite(value) or abs(value) > LARGEST:
        raise FormulaError("It comes to more than I can write.")
    return value


def said(value: Value, places: Optional[int] = None) -> str:
    """A value inside a text: 12, 8.05, yes."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "yes" if value else "no"
    shown = f"{value:,.{2 if places is None else places}f}"
    return shown.rstrip("0").rstrip(".") if places is None and "." in shown else shown


def _work(part: tuple, values: Mapping[str, Value], steps: Steps, more: Mapping[str, Callable[..., Value]]) -> Value:
    steps.take()
    kind = part[0]
    if kind == "is":
        return part[1]
    if kind == "name":
        name = part[1]
        if name in values:
            found = values[name]
            if isinstance(found, FormulaError):     # what it is built on could not be worked out: the reason is passed on
                raise found
            return found
        if name.lower() in CONSTANTS:
            return CONSTANTS[name.lower()]
        raise FormulaError(f"There is no “{name}”.")
    if kind == "minus":
        return -_figure(_work(part[1], values, steps, more))
    if kind == "not":
        return not _work(part[1], values, steps, more)
    if kind == "if":
        return _work(part[2] if _work(part[1], values, steps, more) else part[3], values, steps, more)
    if kind == "call":
        name, given = part[1], part[2]
        if name == "if":
            if len(given) != 3:
                raise FormulaError("if takes three things: what is asked, then the value for yes and the one for no.")
            return _work(given[1] if _work(given[0], values, steps, more) else given[2], values, steps, more)
        if name == "text":
            if not 1 <= len(given) <= 2:
                raise FormulaError("text takes a value, and how many places to write.")
            places = int(max(0, min(9, _figure(_work(given[1], values, steps, more))))) if len(given) == 2 else None
            return said(_work(given[0], values, steps, more), places)[:TEXT]
        got = [_work(one, values, steps, more) for one in given]
        if name in more:
            try:
                return _kept(more[name](*got))
            except TypeError:
                raise FormulaError(f"{name} is not given what it takes.") from None
        if name not in FUNCTIONS:
            raise FormulaError(f"There is no function “{name}”.")
        least, most, work = FUNCTIONS[name]
        if not least <= len(got) <= most:
            raise FormulaError(f"{name} takes {least if least == most else f'{least} to {most}'} figure{'s' if most != 1 else ''}.")
        return _kept(work(*(_figure(one) for one in got)))
    _, sign, left, right = part
    a = _work(left, values, steps, more)
    if sign in ("and", "or"):
        return bool(a) and bool(_work(right, values, steps, more)) if sign == "and" else bool(a) or bool(_work(right, values, steps, more))
    b = _work(right, values, steps, more)
    if sign == "&":
        return (said(a) + said(b))[:TEXT]
    if sign in ("==", "!="):
        same = a.casefold() == b.casefold() if isinstance(a, str) and isinstance(b, str) else isinstance(a, str) == isinstance(b, str) and a == b
        return same if sign == "==" else not same
    a, b = _figure(a), _figure(b)
    if sign == "+":
        return _kept(a + b)
    if sign == "-":
        return _kept(a - b)
    if sign == "*":
        return _kept(a * b)
    if sign in ("/", "%"):
        if b == 0:
            raise FormulaError("It divides by zero.")
        return _kept(a / b if sign == "/" else a % b)
    if sign == "^":
        if a < 0 and not float(b).is_integer() or a == 0 and b < 0:
            raise FormulaError("That power has no figure.")
        return _kept(a ** b)            # two floats: too large a power is an OverflowError at once, and takes no time
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[sign]
