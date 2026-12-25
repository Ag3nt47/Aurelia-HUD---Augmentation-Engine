# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Text into tokens (language.md, section 1.3). Lexing never fails: what fits no rule is skipped.

All of it is one pattern, matched once from left to right. Its quantifiers are possessive, so it
never goes back over what it has read and takes time in proportion to the text.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator, NamedTuple

from .limits import short
from .values import tidy

_TOKEN = re.compile(r"""
    (?P<space>[ \t\r]++ | //[^\n]*+ | \#[^\n]*+)
  | (?P<newline>\n)
  | (?P<number>[0-9]++ (?:\.[0-9]++)?+ (?:[eE][+-]?+[0-9]*+)?+)
  | (?P<word>[A-Za-z_][A-Za-z0-9_]*+)
  | (?P<state>\$[A-Za-z_][A-Za-z0-9_]*+)
  | (?P<at>@[A-Za-z_][A-Za-z0-9_]*+)
  | "(?P<double>(?:[^"\\]++|\\[\s\S])*+\\?+)(?P<double_end>"?+)
  | '(?P<single>(?:[^'\\]++|\\[\s\S])*+\\?+)(?P<single_end>'?+)
  | (?P<mark>==|!=|>=|<=|&&|\|\||[-=!<>+*/%&|?:.,()\[\]{}])
""", re.VERBOSE)

KEYWORDS = {"true": True, "false": False, "null": None}
#: The kinds of token that end a value, after which ``-`` subtracts. ``}`` is not one of them.
_VALUES = frozenset({"text", "number", "literal", "name", "type", "state", "at", ")", "]"})
_ESCAPES = {"n": "\n", "t": "\t"}
_SURROGATES = re.compile("[\ud800-\udfff]")


class Token(NamedTuple):
    """``kind`` is the sign itself for signs, otherwise text, number, literal, name, type,
    state, at or newline."""

    kind: str
    value: Any
    start: int
    end: int
    #: False for a string whose closing quote has not come (yet).
    closed: bool = True


def tokenize(text: str, start: int = 0) -> Iterator[Token]:
    """The tokens of ``text`` from ``start`` on, read only as far as they are asked for."""
    at, before = start, ""
    size = len(text)
    while at < size:
        found = _TOKEN.match(text, at)
        if found is None:
            at += 1
            continue
        kind, begin, at = found.lastgroup, at, found.end()
        if kind == "space":
            continue
        if kind == "newline":
            yield Token("newline", None, begin, at)
            continue
        if kind == "mark":
            sign = found.group()
            sign = {"&": "&&", "|": "||"}.get(sign, sign)
            if sign == "-" and before not in _VALUES and text[at:at + 1] in _DIGITS:
                found = _TOKEN.match(text, at)
                at = found.end()
                token = _number("-" + found.group(), begin, at)
            else:
                token = Token(sign, None, begin, at)
        elif kind == "number":
            token = _number(found.group(), begin, at)
        elif kind == "word":
            word = found.group()
            if word in KEYWORDS:
                token = Token("literal", KEYWORDS[word], begin, at)
            else:
                token = Token("type" if word[0] in _CAPITALS else "name", word, begin, at)
        elif kind == "state":
            token = Token("state", found.group(), begin, at)
        elif kind == "at":
            token = Token("at", found.group()[1:], begin, at)
        elif kind == "double_end":
            token = Token("text", _double_quoted(found["double"]), begin, at, bool(found["double_end"]))
        else:
            token = Token("text", _single_quoted(found["single"]), begin, at, bool(found["single_end"]))
        before = token.kind
        yield token


_CAPITALS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_DIGITS = frozenset("0123456789")


def _number(digits: str, start: int, end: int) -> Token:
    """An ``e`` with no digits after it makes a number nobody can use: it reads as null."""
    if digits[-1] not in _DIGITS:
        return Token("literal", None, start, end)
    return Token("number", tidy(float(digits)), start, end)


def _whole(text: str) -> str:
    """Half of a surrogate pair is no character, and no message to the HUD could carry it."""
    return _SURROGATES.sub("\ufffd", text) if not text.isascii() else text


def _double_quoted(inner: str) -> str:
    """JSON's escapes. A raw newline counts as itself, since a string may hold one. An escape
    JSON does not know leaves the whole text as it was written."""
    if "\\" not in inner:
        return _whole(inner)
    if (len(inner) - len(inner.rstrip("\\"))) % 2:
        inner += "\\"
    try:
        return _whole(json.loads(f'"{inner}"', strict=False))
    except ValueError:
        return _whole(inner)


def _single_quoted(inner: str) -> str:
    """``\\'``, ``\\\\``, ``\\n`` and ``\\t``. Any other escaped character is that character."""
    if "\\" not in inner:
        return _whole(inner)
    return _whole(re.sub(r"\\([\s\S]?)", lambda found: _ESCAPES.get(found[1], found[1] or "\\"), inner))


def json_text(value: Any) -> str:
    """``JSON.stringify(value)``, as it appears in messages, prompts and serialized programs."""
    if isinstance(value, float):
        value = tidy(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def quoted(value: Any) -> str:
    """A value as an error message shows it: written like JSON, and never long."""
    return json_text(short(value) if isinstance(value, str) else value)
