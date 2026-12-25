# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""What a program is made of: expressions, the components and actions they become, and mistakes.

Each of these is a class of its own and never a plain dict, so data from a tool or a query can
look like anything and still not pass for a component, an expression or an action to run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

from .limits import MAX_DEPTH


class Node:
    """An expression, as read from the text and as kept until something evaluates it."""

    __slots__ = ()


def _node(cls: type) -> type:
    return dataclass(slots=True, eq=False)(cls)


@_node
class Literal(Node):
    """A string, a number, true, false or null."""

    value: Any = None


@_node
class Array(Node):
    items: list[Node]


@_node
class Object(Node):
    entries: list[tuple[str, Node]]


@_node
class Ref(Node):
    """A name: another statement, or the loop variable of an ``@Each``."""

    name: str


@_node
class Hole(Node):
    """A reference nothing answers (yet). It reads as null, and a list leaves it out."""

    name: str


@_node
class StateRef(Node):
    """``$name``, read from the state store. The ``$`` is part of the name."""

    name: str


@_node
class ResultRef(Node):
    """The result of a Query or Mutation statement."""

    name: str
    kind: str


@_node
class Binary(Node):
    op: str
    left: Node
    right: Node


@_node
class Unary(Node):
    op: str
    operand: Node


@_node
class Ternary(Node):
    condition: Node
    then: Node
    otherwise: Node


@_node
class Member(Node):
    target: Node
    field: str


@_node
class Index(Node):
    target: Node
    index: Node


@_node
class Assign(Node):
    """``$name = expression`` inside an expression: a binding that changes what it writes."""

    target: str
    value: Node


@_node
class Call(Node):
    """``Name(...)`` or ``@Name(...)``. ``at`` marks an ``@`` name the language does not know
    itself. ``named`` holds the arguments by parameter once the library was asked for them."""

    name: str
    args: list[Node]
    at: bool = False
    named: Optional[dict[str, Node]] = None


def children(node: Node) -> list[Node]:
    if isinstance(node, Array):
        return node.items
    if isinstance(node, Object):
        return [value for _, value in node.entries]
    if isinstance(node, Binary):
        return [node.left, node.right]
    if isinstance(node, Unary):
        return [node.operand]
    if isinstance(node, Ternary):
        return [node.condition, node.then, node.otherwise]
    if isinstance(node, Member):
        return [node.target]
    if isinstance(node, Index):
        return [node.target, node.index]
    if isinstance(node, Assign):
        return [node.value]
    if isinstance(node, Call):
        return node.args
    return []


def walk(*nodes: Optional[Node]) -> Iterator[Node]:
    """Every expression inside these, each one once however often it is shared."""
    seen: set[int] = set()
    waiting = [node for node in reversed(nodes) if node is not None]
    while waiting:
        node = waiting.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        yield node
        waiting.extend(reversed(children(node)))


def too_deep(node: Node) -> bool:
    """Whether an expression as written is nested deeper than anything here will follow."""
    level = [node]
    for _ in range(MAX_DEPTH):
        level = [child for parent in level for child in children(parent)]
        if not level:
            return False
    return True


@dataclass(slots=True, eq=False)
class Element:
    """One component of the program, its arguments sorted into its named properties."""

    type: str
    props: dict[str, Any]
    #: The statement it was written as, if it has a name of its own.
    statement_id: Optional[str] = None
    #: True while something inside it is still to come, or never came.
    unfinished: bool = False


@dataclass(slots=True, eq=False)
class Gap:
    """Where a list lost an item that is missing or was dropped. Only kept when asked for."""

    name: Optional[str]
    unfinished: bool


@dataclass(slots=True, eq=False)
class Binding:
    """A ``$variable`` given to a property that writes back to it. ``value`` is what to store
    when that is not simply the new input: an expression that reads the input as ``$value``."""

    target: str
    value: Optional[Node] = None
    scope: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, eq=False)
class Deferred:
    """An expression to evaluate when an action runs, with the loop variables around it."""

    node: Node
    scope: dict[str, Any]


@dataclass(slots=True, eq=False)
class ActionStep:
    """One thing a control does: a built-in step, or one of the library's own actions."""

    name: str
    args: dict[str, Any]
    custom: bool = False


@dataclass(slots=True, eq=False)
class ActionPlan:
    """What a control does, in order. No steps means it does nothing."""

    steps: list[ActionStep]


@dataclass(slots=True)
class LangError:
    """One mistake, in words that can go straight back to the model that made it."""

    code: str
    message: str
    statement_id: Optional[str] = None
    component: str = ""
    path: str = ""
    source: str = "parser"
    #: "warning" when the program still shows, otherwise empty.
    severity: str = ""
    hint: str = ""
    tool_name: str = ""

    def as_dict(self) -> dict[str, str]:
        """The error as OpenUI sends it to a host (language.md, section 8.3)."""
        names = (("source", self.source), ("code", self.code), ("statementId", self.statement_id),
                 ("component", self.component), ("path", self.path), ("message", self.message),
                 ("hint", self.hint), ("toolName", self.tool_name), ("severity", self.severity))
        return {name: value for name, value in names if value}

    def sentence(self) -> str:
        """The error as one line of text, naming the statement to repair."""
        where = f"{self.statement_id}: " if self.statement_id else ""
        about = f"{self.component} " if self.component and self.path and self.source == "parser" else ""
        return f"{where}{about}{self.message}"
