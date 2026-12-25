# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Tokens into an expression (language.md, sections 1.5 and 1.6).

The parser never fails on what a model writes. A missing bracket is taken as closed where the
statement ends, a token that cannot start an expression reads as null, and commas are optional.
"""

from __future__ import annotations

from typing import Callable, Sequence

from .limits import MAX_DEPTH, TooMuch
from .nodes import Array, Assign, Binary, Call, Index, Literal, Member, Node, Object, Ref, StateRef, Ternary, Unary, too_deep
from .lexer import Token
from .values import number_text

#: How tightly each operator holds what stands next to it. Unary ones are 8, members 9.
PRECEDENCE = {"?": 1, "||": 2, "&&": 3, "==": 4, "!=": 4, ">": 5, "<": 5, ">=": 5, "<=": 5,
              "+": 6, "-": 6, "*": 7, "/": 7, "%": 7, ".": 9, "[": 9}
UNARY = 8

#: The names the language keeps for itself (language.md, section 1.3).
FUNCTIONS = ("Count", "First", "Last", "Sum", "Avg", "Min", "Max", "Sort", "Filter", "Round", "Abs", "Floor", "Ceil", "Each")
STEPS = ("Run", "ToAssistant", "OpenUrl", "Set", "Reset")
BUILTIN_NAMES = frozenset({*FUNCTIONS, *STEPS, "Action"})
RESERVED = {"Query": "query", "Mutation": "mutation"}

_END = Token("end", None, 0, 0)


def parse_expression(tokens: Sequence[Token]) -> Node:
    """The expression at the start of ``tokens``. Raises TooMuch when it is nested too deep."""
    node = _Parser(tokens).expression(0)
    if too_deep(node):
        raise TooMuch(f"The expression is nested deeper than {MAX_DEPTH} levels.")
    return node


class _Parser:
    def __init__(self, tokens: Sequence[Token]) -> None:
        self._tokens = tokens
        self._at = 0
        self._depth = 0

    def _peek(self, ahead: int = 0) -> Token:
        at = self._at + ahead
        return self._tokens[at] if at < len(self._tokens) else _END

    def _next(self) -> Token:
        token = self._peek()
        self._at += 1
        return token

    def _skip(self, kind: str) -> None:
        if self._peek().kind == kind:
            self._at += 1

    def expression(self, floor: int) -> Node:
        """A value and every operator after it that holds tighter than ``floor``."""
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise TooMuch(f"The expression is nested deeper than {MAX_DEPTH} levels.")
        left = self._operand()
        while PRECEDENCE.get(self._peek().kind, 0) > floor:
            left = self._operator(left)
        self._depth -= 1
        return left

    def _operand(self) -> Node:
        token = self._next()
        kind, value = token.kind, token.value
        if kind in ("text", "number", "literal"):
            return Literal(value)
        if kind == "[":
            return Array(self._list("]"))
        if kind == "{":
            return Object(self._entries())
        if kind == "state":
            if self._peek().kind == "=":
                self._at += 1
                return Assign(value, self.expression(0))
            return StateRef(value)
        called = self._peek().kind == "("
        if kind == "type" and called and (value not in BUILTIN_NAMES or value == "Action"):
            return self._call(value, False)
        if kind == "at" and called:
            return self._call(value, value not in BUILTIN_NAMES)
        if kind in ("type", "at", "name"):
            return Ref(value)
        if kind in ("!", "-"):
            return Unary(kind, self.expression(UNARY))
        if kind == "(":
            inner = self.expression(0)
            self._skip(")")
            return inner
        return Literal(None)

    def _operator(self, left: Node) -> Node:
        kind = self._next().kind
        if kind == "?":
            then = self.expression(0)
            self._skip(":")
            return Ternary(left, then, self.expression(0))
        if kind == ".":
            return Member(left, self._key())
        if kind == "[":
            index = self.expression(0)
            self._skip("]")
            return Index(left, index)
        return Binary(kind, left, self.expression(PRECEDENCE[kind]))

    def _call(self, name: str, at: bool) -> Call:
        self._skip("(")
        return Call(name, self._list(")"), at)

    def _list(self, close: str) -> list[Node]:
        return self._until(close, lambda: self.expression(0))

    def _entries(self) -> list[tuple[str, Node]]:
        def entry() -> tuple[str, Node]:
            key = self._key()
            self._skip(":")
            return key, self.expression(0)

        return self._until("}", entry)

    def _until(self, close: str, item: Callable) -> list:
        items = []
        while self._peek().kind not in (close, "end"):
            items.append(item())
            self._skip(",")
        self._skip(close)
        return items

    def _key(self) -> str:
        """The name of a field: a word, a string, a number, or a ``$name`` without its ``$``."""
        token = self._next()
        if token.kind in ("name", "type", "text"):
            return token.value
        if token.kind == "number":
            return number_text(token.value)
        return token.value[1:] if token.kind == "state" else "?"
