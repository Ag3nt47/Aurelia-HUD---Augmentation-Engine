# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""A tree of components back into OpenUI Lang (language.md, section 9.2).

What comes out reads back as the same tree, so a scene that is showing can be given to a model to
edit. Queries and mutations are not in a tree and do not come back.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Optional

from .catalog import Library
from .expressions import PRECEDENCE, UNARY
from .lexer import KEYWORDS, json_text
from .limits import MAX_NODES, TooMuch
from .materialize import literal_node
from .nodes import (ActionPlan, ActionStep, Array, Assign, Binary, Binding, Call, Deferred, Element, Gap, Hole, Index, Literal,
                    Member, Node, Object, Ref, ResultRef, StateRef, Ternary, Unary)
from .values import number_text

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*+")
_EVERYTHING = 10


def serialize(root: Element, library: Library, state: Optional[Mapping[str, Any]] = None) -> str:
    """The program of a tree: the entry first, then every named component before what holds it,
    then the defaults in ``state``. Raises TooMuch for a tree larger than a program may be."""
    writer = _Writer(library)
    first = root.statement_id or "root"
    writer.lines[first] = ""
    writer.lines[first] = f"{first} = {writer.component(root)}"
    lines = list(writer.lines.values())
    lines += [f"{name} = {writer.value(value)}" for name, value in (state or {}).items() if value is not None]
    return "\n".join(lines)


class _Writer:
    def __init__(self, library: Library) -> None:
        self.lines: dict[str, str] = {}
        self._library = library
        self._written = 0

    def value(self, value: Any) -> str:
        self._written += 1
        if self._written > MAX_NODES:
            raise TooMuch("The tree is too large to write as a program.")
        if isinstance(value, Element):
            name = value.statement_id
            if not name:
                return self.component(value)
            if name not in self.lines:
                written = self.component(value)
                self.lines[name] = f"{name} = {written}"
            return name
        if isinstance(value, Binding):
            return value.target if value.value is None else f"{value.target} = {self.node(value.value, value.scope)}"
        if isinstance(value, ActionPlan):
            return f"Action([{', '.join(self._step(step) for step in value.steps)}])"
        if isinstance(value, Node):
            return self.node(value, {})
        if isinstance(value, list):
            return f"[{', '.join(self.value(item) for item in value if not isinstance(item, Gap))}]"
        if isinstance(value, dict):
            return f"{{{', '.join(f'{_key(key)}: {self.value(item)}' for key, item in value.items())}}}"
        return json_text(value) if isinstance(value, str) else _plain(value)

    def component(self, element: Element) -> str:
        params = self._library.components.get(element.type)
        if params is None:
            return f"{element.type}({', '.join(self.value(value) for value in element.props.values())})"
        args = [self.value(element.props.get(param.name)) for param in params]
        while args and args[-1] == "null" and not params[len(args) - 1].required:
            args.pop()
        return f"{element.type}({', '.join(args)})"

    def _step(self, step: ActionStep) -> str:
        args = step.args
        if step.name == "Run" and not step.custom:
            return f"@Run({args['ref']})"
        if step.name == "Reset" and not step.custom:
            return f"@Reset({', '.join(args['variables'])})"
        if step.name == "Set" and not step.custom:
            value: Deferred = args["value"]
            return f"@Set({args['variable']}, {self.node(value.node, value.scope)})"
        written = [self.value(args.get(param.name)) for param in self._library.calls[step.name].params]
        while written and written[-1] == "null":
            written.pop()
        return f"@{step.name}({', '.join(written)})"

    def node(self, node: Node, scope: Mapping[str, Any]) -> str:
        """An expression. Loop variables that were already set are written as their values."""
        def write(node: Node, least: int = 0) -> str:
            text, tightness = self._expression(node, scope, write)
            return text if tightness >= least else f"({text})"

        return write(node)

    def _expression(self, node: Node, scope: Mapping[str, Any], write: Any) -> tuple[str, int]:
        """The text of an expression, and how tightly it holds together."""
        self._written += 1
        if self._written > MAX_NODES:
            raise TooMuch("The tree is too large to write as a program.")
        if isinstance(node, Literal):
            negative = isinstance(node.value, (int, float)) and node.value < 0
            return self.value(node.value), UNARY if negative else _EVERYTHING
        if isinstance(node, Ref) and node.name in scope:
            return write(literal_node(scope[node.name])), _EVERYTHING
        if isinstance(node, (Ref, StateRef, ResultRef)):
            return node.name, _EVERYTHING
        if isinstance(node, Hole):
            return node.name or "null", _EVERYTHING
        if isinstance(node, Array):
            return f"[{', '.join(write(item) for item in node.items)}]", _EVERYTHING
        if isinstance(node, Object):
            return f"{{{', '.join(f'{_key(key)}: {write(value)}' for key, value in node.entries)}}}", _EVERYTHING
        if isinstance(node, Binary):
            tightness = PRECEDENCE[node.op]
            return f"{write(node.left, tightness)} {node.op} {write(node.right, tightness + 1)}", tightness
        if isinstance(node, Unary):
            return f"{node.op}{write(node.operand, UNARY)}", UNARY
        if isinstance(node, Ternary):
            return f"{write(node.condition, 2)} ? {write(node.then, 2)} : {write(node.otherwise, 2)}", 1
        if isinstance(node, Member):
            return f"{write(node.target, PRECEDENCE['.'])}.{_key(node.field)}", _EVERYTHING
        if isinstance(node, Index):
            return f"{write(node.target, PRECEDENCE['.'])}[{write(node.index)}]", _EVERYTHING
        if isinstance(node, Assign):
            return f"{node.target} = {write(node.value)}", 0
        if isinstance(node, Call):
            sign = "@" if node.at or node.name in self._library.calls and node.name != "Action" else ""
            return f"{sign}{node.name}({', '.join(write(arg) for arg in node.args)})", _EVERYTHING
        return "null", _EVERYTHING


def _key(name: str) -> str:
    return name if _NAME.fullmatch(name) and name not in KEYWORDS else json_text(name)


def _plain(value: Any) -> str:
    """A number, true, false or null. The language has no word for infinity, so it is a number
    too large to hold."""
    if value is None or isinstance(value, bool):
        return {None: "null", True: "true", False: "false"}[value]
    if value in (float("inf"), float("-inf")):
        return "1e999" if value > 0 else "-1e999"
    return number_text(value)
