# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""A model's answer into statements (language.md, sections 1.2 and 1.4).

One reader finds where statements begin and end, for a whole program, for one that is still
arriving, and for merging an edit. So the three cannot disagree about it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, Optional

from .lexer import KEYWORDS, Token, tokenize

# What a statement starts with, after characters that mean nothing: `name =`, never `name ==`.
_START = re.compile(r"[^A-Za-z0-9_$@\"'=!<>+\-*/%&|?:.,()\[\]{}#\n]*+(?P<name>\$?+[A-Za-z_][A-Za-z0-9_]*+)[ \t\r]*+=(?!=)")
_FENCE = re.compile(r"[ \t]*+```[ \t]*+(?P<tag>[A-Za-z0-9_.+-]*+)[ \t]*+(?P<rest>[^\r]*+)")
_BLANK_OR_COMMENT = re.compile(r"(?:\s++|//[^\n]*+|\#[^\n]*+)*+")
_SCRIPT = "openui-js"
_OPEN = {"(": ")", "[": "]", "{": "}"}
_CLOSE = frozenset(_OPEN.values())


def starts_statement(text: str, at: int = 0) -> bool:
    found = _START.match(text, at)
    return found is not None and found["name"] not in KEYWORDS


class Fences:
    """Takes the program out of a model's answer: out of markdown fences, or out of the prose
    around it. Lines are given as they arrive, so a long answer is never read twice."""

    def __init__(self) -> None:
        self._blocks: list[str] = []
        self._outside: list[str] = []
        self._body: Optional[list[str]] = None
        self._script = False
        self._in_text = False
        self._depth = 0
        self._loose = False
        self._rest = ""

    def feed(self, text: str) -> None:
        *lines, self._rest = (self._rest + text).split("\n")
        for line in lines:
            self._line(line)

    def program(self) -> str:
        """The program as far as it came, without blank space around it."""
        now = Fences()
        now.__dict__.update(self.__dict__, _blocks=list(self._blocks), _outside=list(self._outside),
                            _body=None if self._body is None else list(self._body))
        now._line(self._rest)
        if now._body is not None and not now._script:
            now._blocks.append("\n".join(now._body))
        blocks, outside = "\n".join(now._blocks), "\n".join(now._outside)
        if any(starts_statement(block, _BLANK_OR_COMMENT.match(block).end()) for block in now._blocks):
            return blocks.strip()
        return (outside if now._loose or not blocks.strip() else blocks).strip()

    def _line(self, line: str) -> None:
        fence = None if self._in_text else _FENCE.match(line)
        if fence is None:
            if self._script:
                return
            (self._outside if self._body is None else self._body).append(line)
            starts = starts_statement(line)
            if self._body is None and starts:
                self._loose = True
            # Outside a block only a statement can hold a string, so a quote in prose is harmless.
            if self._in_text or self._depth or self._body is not None or starts:
                self._scan(line)
            return
        self._depth = 0
        if self._body is not None:
            if not self._script:
                self._blocks.append("\n".join(self._body))
            self._body, self._script = None, False
            return
        tag, rest = fence["tag"], fence["rest"].rstrip()
        if "```" in rest:
            return
        code = rest if starts_statement(rest) else f"{tag} {rest}" if tag and re.match("=(?!=)", rest) else None
        self._script = tag.lower() == _SCRIPT
        self._body = [] if code is None else [code]
        if code is not None:
            self._scan(code)

    def _scan(self, line: str) -> None:
        """Follows double-quoted strings and brackets through a line, to know whether a fence
        on the next one is text inside a string."""
        for part in _QUOTE_OR_BRACKET.finditer(line):
            sign = part.group()
            if self._in_text:
                self._in_text = sign != '"'
            elif sign == '"':
                self._in_text = True
            elif sign in _OPEN:
                self._depth += 1
            elif sign in _CLOSE and self._depth:
                self._depth -= 1


_QUOTE_OR_BRACKET = re.compile(r'\\.?|["()\[\]{}]')


def program_text(answer: str) -> str:
    """The program inside a model's whole answer."""
    fences = Fences()
    fences.feed(answer)
    return fences.program()


@dataclass(slots=True)
class Statement:
    """``name = tokens``, as found in the text."""

    name: str
    tokens: list[Token]
    start: int
    end: int
    #: Nothing that may still arrive can make it longer.
    settled: bool
    #: The text ended inside one of its strings or brackets.
    cut_off: bool
    #: Its brackets were never closed, and the next statement was taken as the end of it.
    unclosed: bool = False


def read_statements(text: str, start: int = 0, *, rescue: bool = False) -> Iterator[Statement]:
    """Every statement of a program, in order. Lines that are none are passed over.

    With ``rescue``, a line that starts a statement ends an open bracket or ternary too, so one
    forgotten ``)`` costs one statement and not all that follow. The language itself reads on.
    """
    at, size = start, len(text)
    while at < size:
        found = _START.match(text, at)
        if found is None or found["name"] in KEYWORDS:
            newline = text.find("\n", at)
            if newline < 0:
                return
            at = newline + 1
            continue
        statement = _read(text, found, rescue)
        at = statement.end
        if statement.tokens:
            yield statement


def _read(text: str, found: re.Match, rescue: bool) -> Statement:
    tokens: list[Token] = []
    brackets: list[str] = []
    depth = ternaries = 0
    needs_value = False
    end = len(text)
    settled = unclosed = False
    for token in tokenize(text, found.end()):
        kind = token.kind
        if kind == "newline":
            if depth or ternaries or needs_value:
                if not (rescue and starts_statement(text, token.end)):
                    continue
                unclosed = True
            following = _BLANK_OR_COMMENT.match(text, token.end).end()
            if text[following:following + 1] == "?" and not unclosed:
                continue
            end, settled = token.start, following < len(text)
            break
        if kind in _OPEN:
            depth += 1
            brackets.append(_OPEN[kind])
        elif kind in _CLOSE:
            depth = max(0, depth - 1)
            if brackets and brackets[-1] == kind:
                brackets.pop()
        if depth == 0 and kind == "?":
            ternaries += 1
        elif depth == 0 and kind == ":" and ternaries:
            ternaries -= 1
            needs_value = not ternaries
        elif kind not in ("!", "-"):
            needs_value = False
        tokens.append(token)
    text_open = bool(tokens) and not tokens[-1].closed
    return Statement(found["name"], tokens, found.start("name"), end, settled,
                     not settled and (text_open or bool(brackets)), unclosed)
