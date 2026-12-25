# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""The functions every program can call with ``@`` (language.md, section 3.4).

They convert what they are given and never fail. ``@Each`` is not here: it does not evaluate all
of its arguments first, so the evaluator does it.
"""

from __future__ import annotations

import functools
import math
from typing import Any, Callable, Optional

from .limits import Budget
from .values import Number, collation_key, is_number, loosely_equal, member, parse_number, tidy, to_number, to_text, weight


def field_of(item: Any, path: str) -> Any:
    """A field of an item, by a dotted path such as "customer.name". The item itself for ""."""
    if not path:
        return item
    for name in path.split("."):
        item = member(item, name)
        if item is None:
            return None
    return item


def _count(budget: Budget, items: Any) -> Number:
    return len(items) if isinstance(items, list) else 0


def _first(budget: Budget, items: Any) -> Any:
    return items[0] if isinstance(items, list) and items else None


def _last(budget: Budget, items: Any) -> Any:
    return items[-1] if isinstance(items, list) and items else None


def _numbers(budget: Budget, items: Any) -> list[Number]:
    if not isinstance(items, list):
        return []
    budget.spend(sum(1 + weight(item) for item in items))
    return [to_number(item) for item in items]


def _sum(budget: Budget, items: Any) -> Number:
    total: Number = 0
    for number in _numbers(budget, items):
        total = total + number
    return tidy(total)


def _avg(budget: Budget, items: Any) -> Number:
    return tidy(_sum(budget, items) / len(items)) if isinstance(items, list) and items else 0


def _min(budget: Budget, items: Any) -> Number:
    return min(_numbers(budget, items), default=0)


def _max(budget: Budget, items: Any) -> Number:
    return max(_numbers(budget, items), default=0)


def _sort(budget: Budget, items: Any, path: Any = None, direction: Any = None) -> Any:
    """Numbers, and texts that are numbers, compare as numbers. Anything else compares as text."""
    if not isinstance(items, list):
        return items
    path = to_text(path, budget)
    keys = []
    for item in items:
        value = field_of(item, path)
        said = to_text(value, budget)
        number = value if is_number(value) else parse_number(value) if isinstance(value, str) and value else math.nan
        budget.spend(1 + len(said) // 4)
        keys.append((None if number != number else number, said))
    letters = functools.lru_cache(maxsize=None)(collation_key)

    def compare(a: int, b: int) -> int:
        budget.spend()
        (number_a, said_a), (number_b, said_b) = keys[a], keys[b]
        if number_a is not None and number_b is not None:
            return (number_a > number_b) - (number_a < number_b)
        key_a, key_b = letters(said_a), letters(said_b)
        return (key_a > key_b) - (key_a < key_b)

    order = sorted(range(len(items)), key=functools.cmp_to_key(compare), reverse=direction == "desc")
    return [items[index] for index in order]


def _filter(budget: Budget, items: Any, path: Any = None, operator: Any = None, wanted: Any = None) -> list:
    if not isinstance(items, list):
        return []
    test = _TESTS.get("==" if operator is None else to_text(operator, budget))
    path = to_text(path, budget)
    if test is None:
        return []
    kept = []
    for item in items:
        value = field_of(item, path)
        budget.spend(1 + weight(value) + weight(wanted))
        if test(value, wanted, budget):
            kept.append(item)
    return kept


def _contains(value: Any, wanted: Any, budget: Budget) -> bool:
    return to_text(wanted, budget) in to_text(value, budget)


_TESTS: dict[str, Callable[[Any, Any, Budget], bool]] = {
    "==": loosely_equal,
    "!=": lambda value, wanted, budget: not loosely_equal(value, wanted, budget),
    ">": lambda value, wanted, budget: to_number(value) > to_number(wanted),
    "<": lambda value, wanted, budget: to_number(value) < to_number(wanted),
    ">=": lambda value, wanted, budget: to_number(value) >= to_number(wanted),
    "<=": lambda value, wanted, budget: to_number(value) <= to_number(wanted),
    "contains": _contains,
}


def _each_number(budget: Budget, value: Any, change: Callable[[Number], Number]) -> Any:
    """``change`` of a number, or of every number in a list, lists inside it too."""
    budget.spend()
    if isinstance(value, list):
        return [_each_number(budget, item, change) for item in value]
    number = to_number(value)
    return tidy(change(number)) if math.isfinite(number) or change is abs else number


def _round(budget: Budget, value: Any, decimals: Any = None) -> Any:
    """Halves round up, also below zero, as ``Math.round`` does."""
    places = min(max(to_number(decimals), -400), 400)
    if places > 308:
        return _each_number(budget, value, lambda number: number)
    factor = math.pow(10, places)

    def nearest(number: Number) -> Number:
        scaled = number * factor
        if not factor or not math.isfinite(scaled):
            return number if factor else 0
        whole = math.floor(scaled)
        return (whole + (scaled - whole >= 0.5)) / factor

    return _each_number(budget, value, nearest)


def _abs(budget: Budget, value: Any) -> Any:
    return _each_number(budget, value, abs)


def _floor(budget: Budget, value: Any) -> Any:
    return _each_number(budget, value, math.floor)


def _ceil(budget: Budget, value: Any) -> Any:
    return _each_number(budget, value, math.ceil)


BUILTINS: dict[str, Callable[..., Any]] = {
    "Count": _count, "First": _first, "Last": _last, "Sum": _sum, "Avg": _avg, "Min": _min, "Max": _max,
    "Sort": _sort, "Filter": _filter, "Round": _round, "Abs": _abs, "Floor": _floor, "Ceil": _ceil,
}


def call_builtin(name: str, budget: Budget, args: list[Any]) -> Any:
    """Calls one of them with its arguments in order. Arguments left out are null."""
    return BUILTINS[name](budget, *args) if args else BUILTINS[name](budget, None)


def arithmetic(op: str, left: Any, right: Any, budget: Optional[Budget] = None) -> Any:
    """Every binary operator except the ones that may skip their right side (section 3.2)."""
    if op == "+" and (isinstance(left, str) or isinstance(right, str)):
        return to_text(left, budget) + to_text(right, budget)
    if op in ("==", "!="):
        return loosely_equal(left, right, budget) == (op == "==")
    a, b = to_number(left), to_number(right)
    if op == "+":
        return tidy(a + b)
    if op == "-":
        return tidy(a - b)
    if op == "*":
        return tidy(a * b)
    if op in ("/", "%"):
        if b == 0 or op == "%" and not math.isfinite(a):
            return 0
        return tidy(a / b if op == "/" else math.fmod(a, b))
    return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]
