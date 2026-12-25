# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""The rules a form field can have, such as ``{required: true, minLength: 8}`` (language.md, 5.4)."""

from __future__ import annotations

import math
import re
from typing import Any, Callable, Mapping, Optional

from .patterns import BadPattern, found_in
from .values import is_number, number_text, parse_float, parse_number, text_length, tidy, to_text

Rule = Callable[[Any, Any], Optional[str]]

# A scheme, then a host: what makes a URL absolute.
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*+:/{2}(?:[^\s/?#@]*+@)?+(?:\[[0-9A-Fa-f:.]++\]|[^\s/?#@:\[\]<>^|%\\]++)(?::[0-9]*+)?+(?:[/?#]\S*+)?+")


def check_field(value: Any, rules: Any, custom: Optional[Mapping[str, Rule]] = None) -> Optional[str]:
    """What is wrong with a field, by the first rule it breaks, or None.

    ``rules`` is the object from the program. A rule that is false or null is off, and one nobody
    knows is passed over. ``custom`` adds rules, or replaces built-in ones by name.
    """
    if not isinstance(rules, dict):
        return None
    for name, arg in rules.items():
        if arg is None or arg is False:
            continue
        rule = (custom or {}).get(name) or RULES.get(name)
        problem = rule(value, None if arg is True else arg) if rule else None
        if problem:
            return problem
    return None


def is_empty(value: Any) -> bool:
    if isinstance(value, dict) and "value" in value:
        return is_empty(value["value"])
    return value is None or value == "" or isinstance(value, (list, dict)) and not value


def _required(value: Any, arg: Any) -> Optional[str]:
    if is_empty(value):
        return "This field is required"
    if isinstance(value, dict) and all(one is False for one in value.values()):
        return "At least one option is required"
    return None


def _email(value: Any, arg: Any) -> Optional[str]:
    """``^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$``, checked in one pass: one ``@``, no spaces, and a dot in
    the domain with something on both sides."""
    if isinstance(value, str) and value.count("@") == 1 and not any(letter.isspace() for letter in value):
        local, domain = value.split("@")
        if local and "." in domain[1:-1]:
            return None
    return "Please enter a valid email"


def _url(value: Any, arg: Any) -> Optional[str]:
    return None if isinstance(value, str) and _URL.fullmatch(value.strip()) else "Please enter a valid URL"


def _numeric(value: Any, arg: Any) -> Optional[str]:
    number = value if is_number(value) else parse_float(value) if isinstance(value, str) else None
    return "Must be a number" if number is None or number != number else None


def _bound(value: Any, arg: Any, below: bool) -> Optional[str]:
    number = value if is_number(value) else parse_float(to_text(value))
    limit = arg if is_number(arg) else math.nan if arg is None else parse_number(to_text(arg))
    if number != number or limit != limit:
        return None
    if number >= limit if below else number <= limit:
        return None
    return f"Must be {'at least' if below else 'no more than'} {number_text(tidy(limit))}"


def _length(value: Any, arg: Any, below: bool) -> Optional[str]:
    if not isinstance(value, str) or _bound(text_length(value), arg, below) is None:
        return None
    return f"{_bound(text_length(value), arg, below)} characters"


def _pattern(value: Any, arg: Any) -> Optional[str]:
    """A pattern that is none, or that this port cannot read, does not hold anyone up."""
    if not isinstance(value, str) or not isinstance(arg, str):
        return None
    try:
        return None if found_in(arg, value) else "Invalid format"
    except BadPattern:
        return None


def _unless_empty(rule: Rule) -> Rule:
    return lambda value, arg: None if is_empty(value) else rule(value, arg)


RULES: dict[str, Rule] = {
    "required": _required,
    "email": _unless_empty(_email),
    "url": _unless_empty(_url),
    "numeric": _unless_empty(_numeric),
    "min": _unless_empty(lambda value, arg: _bound(value, arg, True)),
    "max": _unless_empty(lambda value, arg: _bound(value, arg, False)),
    "minLength": _unless_empty(lambda value, arg: _length(value, arg, True)),
    "maxLength": _unless_empty(lambda value, arg: _length(value, arg, False)),
    "pattern": _unless_empty(_pattern),
}
