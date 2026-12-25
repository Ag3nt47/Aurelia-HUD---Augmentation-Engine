# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Expressions into values (language.md, section 3), and a tree of components into what shows.

This is an interpreter over the classes in ``nodes``. Names from a program are only ever looked
up in dicts: the library's, the state, the results of queries and the loop variables. Every step
is counted, so no program can run for long.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional

from .builtins import arithmetic, call_builtin
from .catalog import LAZY, MISSING, Callee, Library, Param, allows_null
from .checks import INVALID, Checker
from .limits import MAX_ERRORS, MAX_TEXT, Budget, TooMuch
from .nodes import (ActionPlan, ActionStep, Array, Assign, Binary, Binding, Call, Deferred, Element, Index, LangError,
                    Literal, Member, Node, Object, Ref, ResultRef, StateRef, Ternary, Unary)
from .values import clean_data, member, to_number, to_text, truthy, weight

Lookup = Callable[[str], Any]
Scope = Mapping[str, Any]

_NO_LOOPS: Scope = {}


class Evaluator:
    """Evaluates with one state of the world. ``state`` answers ``$names``, ``results`` answers
    the names of queries and mutations. What goes wrong is listed in ``errors``."""

    def __init__(self, library: Library, state: Lookup, results: Lookup, budget: Optional[Budget] = None) -> None:
        self.errors: list[LangError] = []
        self._library = library
        self._state = state
        self._results = results
        self._budget = budget or Budget()
        self._where: tuple[str, str, Optional[str]] = ("", "", None)
        self._exhausted = False
        self._mistakes = 0

    @property
    def steps(self) -> int:
        return self._budget.used

    def root(self, element: Optional[Element], expression: Optional[Node]) -> Optional[Element]:
        """The component the entry gives, or None when it gives something else."""
        if element is not None:
            return self.element(element)
        if expression is None:
            return None
        try:
            found = self.evaluate(expression)
        except TooMuch as problem:
            self._failed(str(problem))
            return None
        if isinstance(found, Element):
            found.statement_id = found.statement_id or "root"
            return found
        self.errors.append(LangError("no-root", "root does not evaluate to a component", "root", source="runtime"))
        return None

    def element(self, element: Element, scope: Scope = _NO_LOOPS) -> Element:
        """A copy of a component with every property worked out. One that fails becomes null."""
        bindable = self._library.bindable.get(element.type, ())
        outside, props = self._where, {}
        for name, value in element.props.items():
            self._where = (element.type, name, element.statement_id)
            try:
                props[name] = self.prop(value, scope, name in bindable)
            except TooMuch as problem:
                props[name] = None
                self._failed(str(problem))
        self._where = outside
        return Element(element.type, props, element.statement_id, element.unfinished)

    def prop(self, value: Any, scope: Scope = _NO_LOOPS, bindable: bool = False) -> Any:
        """The value of a property, or of something inside one."""
        self._budget.spend()
        if isinstance(value, Assign):
            return Binding(value.target, value.value, dict(scope)) if bindable else self._state(value.target)
        if isinstance(value, StateRef) and bindable:
            return Binding(value.name)
        if isinstance(value, Node):
            found = self.evaluate(value, scope)
            self.weigh(found)
            return found
        if isinstance(value, Element):
            return self.element(value, scope)
        if isinstance(value, list):
            return [self.prop(item, scope, bindable) for item in value]
        if isinstance(value, dict):
            return {key: self.prop(item, scope, bindable) for key, item in value.items()}
        return value

    def weigh(self, value: Any) -> None:
        """Counts a result as large as it looks from outside. A list that holds one item twice is
        small here, but not for whoever walks through it."""
        waiting = [value]
        while waiting:
            value = waiting.pop()
            if isinstance(value, Element):
                value = value.props
            items = value if isinstance(value, list) else value.values() if isinstance(value, dict) else ()
            if items:
                self._budget.spend(1 + len(items) // 8)
                waiting.extend(item for item in items if isinstance(item, (list, dict, Element)))

    def _failed(self, why: str) -> None:
        """Reports what went wrong while the current property was worked out."""
        self._mistakes += 1
        if self._budget.used > self._budget.allowed:
            if self._exhausted:
                return
            self._exhausted = True
        component, prop, statement = self._where
        message = f'Evaluating prop "{prop}" on {component} failed: {why}' if component else why
        if len(self.errors) < MAX_ERRORS:
            hint = f'Check the expression used for prop "{prop}"' if component else ""
            self.errors.append(LangError("runtime-error", message, statement, component, source="runtime", hint=hint))

    # -- expressions --------------------------------------------------------------------------

    def evaluate(self, node: Node, scope: Scope = _NO_LOOPS) -> Any:
        """The value of an expression. Raises TooMuch when it asks for more than a limit allows."""
        self._budget.spend()
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Ref):
            return scope.get(node.name)
        if isinstance(node, StateRef):
            return self._state(node.name)
        if isinstance(node, ResultRef):
            return self._results(node.name)
        if isinstance(node, Member):
            return self._member(self.evaluate(node.target, scope), node.field)
        if isinstance(node, Index):
            return self._index(self.evaluate(node.target, scope), self.evaluate(node.index, scope))
        if isinstance(node, Binary):
            return self._binary(node, scope)
        if isinstance(node, Unary):
            value = self.evaluate(node.operand, scope)
            return not truthy(value) if node.op == "!" else -to_number(value)
        if isinstance(node, Ternary):
            return self.evaluate(node.then if truthy(self.evaluate(node.condition, scope)) else node.otherwise, scope)
        if isinstance(node, Array):
            return [self.evaluate(item, scope) for item in node.items]
        if isinstance(node, Object):
            return {key: self.evaluate(value, scope) for key, value in node.entries}
        if isinstance(node, Assign):
            return self._state(node.target)
        return self._call(node, scope) if isinstance(node, Call) else None

    def _member(self, value: Any, name: str) -> Any:
        """``value.name``. On a list it is that field of every item."""
        if isinstance(value, list) and name != "length":
            self._budget.spend(len(value))
            return [member(item, name) for item in value]
        return member(value, name)

    def _index(self, value: Any, index: Any) -> Any:
        if index is None:
            return None
        if isinstance(value, list):
            place = to_number(index)
            return value[place] if isinstance(place, int) and 0 <= place < len(value) else None
        return member(value, to_text(index, self._budget))

    def _binary(self, node: Binary, scope: Scope) -> Any:
        left = self.evaluate(node.left, scope)
        if node.op in ("&&", "||"):
            return self.evaluate(node.right, scope) if truthy(left) == (node.op == "&&") else left
        right = self.evaluate(node.right, scope)
        self._budget.spend(weight(left) + weight(right))
        value = arithmetic(node.op, left, right, self._budget)
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise TooMuch("A text the program builds is too long.")
        return value

    # -- calls --------------------------------------------------------------------------------

    def _call(self, node: Call, scope: Scope) -> Any:
        callee = self._library.calls.get(node.name)
        if callee is None:
            return self._component(node, scope)
        if node.name == "Each":
            return self._each(node, scope)
        if callee.builtin and callee.kind == "function":
            return call_builtin(node.name, self._budget, [self.evaluate(arg, scope) for arg in (node.named or {}).values()])
        if node.name in LAZY:
            return self._lazy_step(node, scope)
        args = {name: self.evaluate(arg, scope) for name, arg in (node.named or {}).items()}
        if not callee.builtin:
            return self._action(node.name, callee, args) if callee.kind == "action" else self._function(node.name, callee, args)
        if node.name == "OpenUrl":
            return ActionPlan([ActionStep("OpenUrl", {"url": to_text(args.get("url"), self._budget)})])
        return ActionPlan([ActionStep("ToAssistant", {"message": to_text(args.get("message"), self._budget),
                                                      "context": args.get("context")})])

    def _component(self, node: Call, scope: Scope) -> Optional[Element]:
        """A component written inside an expression, such as a branch of a ternary."""
        return None if node.named is None else self.element(Element(node.name, node.named), scope)

    def _each(self, node: Call, scope: Scope) -> list:
        items, name = self.evaluate(node.args[0], scope), self.evaluate(node.args[1], scope)
        if not isinstance(items, list):
            return []
        return [self.evaluate(node.args[2], {**scope, name: item}) for item in items]

    def _lazy_step(self, node: Call, scope: Scope) -> ActionPlan:
        """The steps that name what they act on, and ``Action([...])``, which joins several."""
        args = node.args
        if node.name == "Action":
            plans = self.evaluate(args[0], scope) if args else None
            if isinstance(plans, ActionPlan):
                return plans
            plans = plans if isinstance(plans, list) else []
            return ActionPlan([step for plan in plans if isinstance(plan, ActionPlan) for step in plan.steps])
        if node.name == "Run" and args and isinstance(args[0], ResultRef):
            return ActionPlan([ActionStep("Run", {"ref": args[0].name, "kind": args[0].kind})])
        if node.name == "Set" and len(args) > 1 and isinstance(args[0], StateRef):
            return ActionPlan([ActionStep("Set", {"variable": args[0].name, "value": Deferred(args[1], dict(scope))})])
        names = [arg.name for arg in args if isinstance(arg, StateRef)] if node.name == "Reset" else []
        return ActionPlan([ActionStep("Reset", {"variables": names})] if names else [])

    def _function(self, name: str, callee: Callee, args: dict[str, Any]) -> Any:
        """Runs one of the library's own functions. Whatever goes wrong there reads as null."""
        args = self._arguments(name, callee.params, args)
        if args is None:
            return None
        try:
            found = clean_data(callee.run(**args))
        except Exception as problem:
            self._failed(f"@{name} threw: {problem}")
            return None
        self.weigh(found)
        if callee.returns is None:
            return found
        found = self._checker(name).check(found, callee.returns, "/returns")
        return None if found is INVALID else found

    def _action(self, name: str, callee: Callee, args: dict[str, Any]) -> ActionPlan:
        """One of the library's own actions. With any argument wrong it does nothing."""
        before = self._mistakes
        args = self._arguments(name, callee.params, args)
        return ActionPlan([] if args is None or self._mistakes > before else [ActionStep(name, args, custom=True)])

    def _checker(self, name: str) -> Checker:
        return Checker(self._library.components, lambda code, path, message: self._failed(f"@{name}: {message}"))

    def _arguments(self, name: str, params: tuple[Param, ...], args: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Arguments ready for a call, or None when it cannot be made. A required one that is
        null, such as a ``$variable`` nobody has set, is no mistake: there is nothing to call yet."""
        ready, checker = {}, self._checker(name)
        for param in params:
            value = args.get(param.name, MISSING)
            if value is None and not (param.required and allows_null(param.schema)):
                value = MISSING
            if value is MISSING:
                if param.default is not MISSING:
                    ready[param.name] = param.default
                elif param.required:
                    return None
                continue
            value = checker.check(value, param.schema, f"/{param.name}")
            if value is INVALID:
                value = param.default
                if value is MISSING and param.required:
                    return None
            if value is not MISSING:
                ready[param.name] = value
        return ready
