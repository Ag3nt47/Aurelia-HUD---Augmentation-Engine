# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Statements into the tree they describe, checked against a library (language.md, 2.3 and 8.4).

A name is replaced by what its statement holds, the arguments of a component become its named
properties, and literals become plain values. What depends on state or on a query stays an
expression, for ``evaluator`` to work out each time it is shown.
"""

from __future__ import annotations

from typing import Any, Mapping, NamedTuple, Optional

from .catalog import LAZY, MISSING, Library, Param, allows_null, signature
from .checks import INVALID, Checker, instead
from .expressions import RESERVED
from .limits import MAX_DEPTH, MAX_ERRORS, MAX_NODES, short
from .nodes import (Array, Assign, Binary, Call, Element, Gap, Hole, Index, LangError, Literal, Member, Node, Object, Ref,
                    ResultRef, Ternary, Unary, children)

#: How many components a message lists before it stops.
_LISTED = 60


class _Kept(NamedTuple):
    """What a statement became, how deep and how large it is, and whether it was finished."""

    value: Any
    height: int
    size: int
    finished: bool


def literal_value(node: Node) -> Any:
    """The plain value an expression spells out, or MISSING when it has to be worked out."""
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Array):
        items = [literal_value(item) for item in node.items]
        return MISSING if any(item is MISSING for item in items) else items
    if isinstance(node, Object):
        entries = {key: literal_value(value) for key, value in node.entries}
        return MISSING if any(value is MISSING for value in entries.values()) else entries
    return MISSING


def literal_node(value: Any) -> Node:
    if isinstance(value, list):
        return Array([literal_node(item) for item in value])
    if isinstance(value, dict):
        return Object([(key, literal_node(item)) for key, item in value.items()])
    return Literal(value)


class Materializer:
    """One pass over a program.

    ``pending`` names the statement whose end has not arrived, ``partial`` says that the text
    ended inside a string or a bracket. With ``gaps``, a list keeps a Gap where it lost an item,
    for a caller that has to know what is still to come.
    """

    def __init__(self, statements: Mapping[str, Node], library: Library, *, partial: bool = False,
                 pending: Optional[str] = None, gaps: bool = False) -> None:
        self.errors: list[LangError] = []
        self.unresolved: dict[str, None] = {}
        self.reached: set[str] = set()
        #: The statement being read, which is the one a mistake is reported for.
        self.statement: Optional[str] = None
        self._statements = statements
        self._library = library
        self._partial = partial
        self._pending = pending
        self._gaps = gaps
        self._inside: set[str] = set()
        self._kept: dict[tuple[str, bool], _Kept] = {}
        self._depth = self._deepest = 0
        #: How many values were built so far, a shared one counted each time.
        self.size = 0
        self._loose_ends = 0
        self._loops = 0
        self._full = self._too_deep = False
        self._mistakes = 0

    # -- what a mistake becomes ---------------------------------------------------------------

    def report(self, code: str, component: str, path: str, message: str, *, severity: str = "", hint: str = "") -> None:
        self._mistakes += 1
        if len(self.errors) < MAX_ERRORS and (code == "limit" or not self._full):
            self.errors.append(LangError(code, message, self.statement, component, path, severity=severity, hint=hint))

    def _unknown(self, name: str) -> None:
        names = list(self._library.components)
        listed = ", ".join(names[:_LISTED]) + (", ..." if len(names) > _LISTED else "")
        self.report("unknown-component", short(name), "",
                    f'Unknown component "{short(name)}" — not found in catalog or builtins'
                    + (f". Available components: {listed}" if listed else ""),
                    hint=f"Available components: {listed}" if listed else "")

    def _lacks(self, name: str, param: Param, params: tuple[Param, ...], null: bool) -> None:
        said = f'required field "/{param.name}" cannot be null' if null else f'missing required field "/{param.name}"'
        names = ", ".join(one.name + ("*" if one.required else "") for one in params)
        self.report("null-required" if null else "missing-required", name, f"/{param.name}",
                    f"{said} — signature: {signature(name, params)}", hint=f"Signature: {name}({names}) — * marks required")

    def _excess(self, name: str, declared: int, got: int) -> None:
        if got > declared:
            self.report("excess-args", name, "", f"{name} takes {declared} arg(s), got {got} ({got - declared} excess dropped)")

    def _checker(self, name: str) -> Checker:
        return Checker(self._library.components, lambda code, path, message: self.report(code, name, path, message), self._partial)

    # -- the walk -----------------------------------------------------------------------------

    def value(self, node: Node) -> Any:
        """A plain value, an Element, or an expression that has to be evaluated."""
        if not self._enter():
            return None
        try:
            return self._value(node)
        finally:
            self._depth -= 1

    def expression(self, node: Node, loops: frozenset[str] = frozenset()) -> Node:
        """The expression with its names filled in. ``loops`` are the loop variables around it."""
        if not self._enter():
            return Hole("")
        try:
            return self._expression(node, loops)
        finally:
            self._depth -= 1

    def _enter(self) -> bool:
        self.size += 1
        if self.size > MAX_NODES:
            if not self._full:
                self.report("limit", "", "", f"The program describes more than {MAX_NODES} values. The rest is left out.")
            self._full = True
        elif self._depth >= MAX_DEPTH:
            if not self._too_deep:
                self.report("limit", "", "", f"The program is nested deeper than {MAX_DEPTH} levels. What is deeper is left out.")
            self._too_deep = True
            self._loops += 1
        else:
            self._depth += 1
            self._deepest = max(self._deepest, self._depth)
            return True
        return False

    def _resolve(self, name: str, as_value: bool) -> Any:
        """What a name stands for. A statement used many times is worked out once and counted
        each time, so a few lines that double each other are stopped by the size they come to."""
        target = self._statements.get(name)
        if target is None or name in self._inside:
            self.unresolved[name] = None
            self._loose_ends += 1
            self._loops += target is not None
            return Hole(name)
        self.reached.add(name)
        if name == self._pending:
            self._loose_ends += 1
        if isinstance(target, Call) and target.name in RESERVED:
            return ResultRef(name, RESERVED[target.name])
        kept = self._kept.get((name, as_value))
        if kept is not None and self._depth + kept.height <= MAX_DEPTH and self.size + kept.size <= MAX_NODES:
            self.size += kept.size
            self._deepest = max(self._deepest, self._depth + kept.height)
            self._loose_ends += not kept.finished
            return kept.value
        size, deepest, loose, loops, outer = self.size, self._deepest, self._loose_ends, self._loops, self.statement
        self._deepest, self.statement = self._depth, name
        self._inside.add(name)
        value = self.value(target) if as_value else self.expression(target)
        self._inside.discard(name)
        self.statement = outer
        if isinstance(value, Element) and value.statement_id != name:
            value = Element(value.type, value.props, name, value.unfinished)
        # What a cycle or the depth cut short depends on the way here, so it is not kept.
        if loops == self._loops and not self._full:
            self._kept[name, as_value] = _Kept(value, self._deepest - self._depth, self.size - size, loose == self._loose_ends)
        self._deepest = max(deepest, self._deepest)
        return value

    def _value(self, node: Node) -> Any:
        if isinstance(node, Ref):
            found = self._resolve(node.name, True)
            return None if isinstance(found, Hole) else found
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Array):
            return self._items(node.items)
        if isinstance(node, Object):
            return {key: self.value(value) for key, value in node.entries}
        if isinstance(node, Call):
            if node.name in RESERVED:
                self.report("inline-reserved", node.name, "",
                            f"{node.name}() must be declared as a top-level statement, not used inline as a value",
                            hint=f"Declare as a top-level statement: myVar = {node.name}(...)")
                return None
            if node.at or node.name in self._library.calls:
                called = self._expression(node, frozenset())
                return None if isinstance(called, Hole) else called
            return self._component(node)
        return None if isinstance(node, Hole) else self._expression(node, frozenset())

    def _items(self, nodes: list[Node]) -> list[Any]:
        """The items of a list. A component or a name that came to nothing is left out; a null
        that was written there stays."""
        items = []
        for node in nodes:
            loose = self._loose_ends
            value = self.value(node)
            if value is None and isinstance(node, (Call, Ref, Hole)):
                if self._gaps:
                    items.append(Gap(node.name, self._may_grow(loose)))
                continue
            items.append(value)
        return items

    def _component(self, node: Call) -> Optional[Element]:
        params = self._library.components.get(node.name)
        if params is None:
            self._unknown(node.name)
            return None
        loose, checker = self._loose_ends, self._checker(node.name)
        props: dict[str, Any] = {}
        dropped = False
        for param, arg in zip(params, node.args):
            value = checker.check(self.value(arg), param.schema, f"/{param.name}")
            if value is INVALID:
                value = instead(param.required, param.default)
            if value is INVALID:
                dropped = True
                props[param.name] = MISSING
            elif value is not MISSING:
                props[param.name] = value
        self._excess(node.name, len(params), len(node.args))
        for param in params:
            if not param.required or props.get(param.name) is not None or param.name in props and allows_null(param.schema):
                continue
            if param.default is not MISSING:
                props[param.name] = param.default
                continue
            dropped = True
            self._lacks(node.name, param, params, param.name in props)
        return None if dropped else Element(node.name, props, None, self._may_grow(loose))

    def _may_grow(self, loose: int) -> bool:
        """Whether what was read since ``loose`` was noted can still become more than it is."""
        return loose != self._loose_ends or self._pending is not None and self.statement == self._pending

    def _expression(self, node: Node, loops: frozenset[str]) -> Node:
        if isinstance(node, Ref):
            return node if node.name in loops else self._resolve(node.name, False)
        if isinstance(node, Array):
            items = (self.expression(item, loops) for item in node.items)
            return Array([item for item in items if not isinstance(item, Hole)])
        if isinstance(node, Object):
            return Object([(key, self.expression(value, loops)) for key, value in node.entries])
        if isinstance(node, Binary):
            return Binary(node.op, self.expression(node.left, loops), self.expression(node.right, loops))
        if isinstance(node, Unary):
            return Unary(node.op, self.expression(node.operand, loops))
        if isinstance(node, Ternary):
            return Ternary(*(self.expression(part, loops) for part in children(node)))
        if isinstance(node, Member):
            return Member(self.expression(node.target, loops), node.field)
        if isinstance(node, Index):
            return Index(self.expression(node.target, loops), self.expression(node.index, loops))
        if isinstance(node, Assign):
            return Assign(node.target, self.expression(node.value, loops))
        return self._called(node, loops) if isinstance(node, Call) else node

    def _called(self, node: Call, loops: frozenset[str]) -> Node:
        """A call inside an expression. One that cannot be made is a Hole, which reads as null."""
        if node.name in RESERVED:
            return Literal(None)
        callee = self._library.calls.get(node.name)
        if callee is None and node.at:
            self.report("unknown-function", short(node.name), "",
                        f'Unknown function "@{short(node.name)}": not a built-in or action step. The call evaluates to null')
            return Hole("")
        if node.name == "Each":
            return self._each(node, loops)
        args = [self.expression(arg, loops) for arg in node.args]
        if callee is None:
            params = self._library.components.get(node.name)
            if params is None:
                self._unknown(node.name)
                return Hole("")
            named = self._arguments(node.name, args, params)
        elif callee.builtin:
            named = {} if node.name in LAZY else {param.name: arg for param, arg in zip(callee.params, args)}
        else:
            named = self._arguments(node.name, args, callee.params, strict=callee.kind == "action")
        if named is None:
            return Call("Action", [Array([])]) if callee is not None and callee.kind == "action" else Hole("")
        return Call(node.name, args, node.at, named)

    def _each(self, node: Call, loops: frozenset[str]) -> Node:
        """``@Each(list, name, template)``. The name counts inside the template only."""
        name = node.args[1].name if len(node.args) > 2 and isinstance(node.args[1], Ref) else None
        if len(node.args) > 2 and isinstance(node.args[1], Literal) and isinstance(node.args[1].value, str):
            name = node.args[1].value
        if not name:
            return Array([])
        return Call("Each", [self.expression(node.args[0], loops), Literal(name),
                             self.expression(node.args[2], loops | {name})])

    def _arguments(self, name: str, args: list[Node], params: tuple[Param, ...], strict: bool = False) -> Optional[dict[str, Node]]:
        """Arguments by parameter, with the ones that are spelled out checked. None when the call
        cannot be made, and with ``strict`` when anything about it is wrong: an action never runs
        with a value the model did not write."""
        self._excess(name, len(params), len(args))
        named = {param.name: arg for param, arg in zip(params, args)}
        mistakes, checker, invalid = self._mistakes, self._checker(name), False
        for param in params:
            given = named.get(param.name)
            value = None if given is None else literal_value(given)
            if value is MISSING:
                continue
            if value is None:
                if isinstance(given, Hole) or not param.required or param.default is not MISSING:
                    continue
                if given is None or not allows_null(param.schema):
                    self._lacks(name, param, params, given is not None)
                    invalid = True
                continue
            checked = checker.check(value, param.schema, f"/{param.name}")
            if checked is INVALID:
                checked = instead(param.required, param.default)
            if checked is INVALID:
                invalid = True
            elif checked is MISSING:
                del named[param.name]
            elif checked is not value:
                named[param.name] = literal_node(checked)
        return None if invalid or strict and self._mistakes > mistakes else named
