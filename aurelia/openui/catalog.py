# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""A library: the components, functions and actions a program may use.

A ``Library`` is made from OpenUI's LibrarySpec (prompt.md, section 2), a plain JSON document, so
any library OpenUI exports works here too. Code only comes in through ``functions``, which the
host gives as Python callables by name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from .expressions import BUILTIN_NAMES, RESERVED
from .lexer import json_text


class _Missing:
    """No value at all, which is not the same as null."""

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING: Any = _Missing()

_RECURSIVE = re.compile(r"__schema[0-9]++")
_BINDABLE = re.compile(r"([A-Za-z0-9_]++)\??+: \$binding<")
_ACTION_SHAPES = ("ActionExpression", "OpenUrl", "ToAssistant")


@dataclass(frozen=True)
class Param:
    """One argument of a component, a function or an action. Its place in the list is its place
    in a call."""

    name: str
    required: bool = False
    schema: Any = None
    default: Any = field(default=MISSING, repr=False)


@dataclass(frozen=True)
class Callee:
    """Something called with ``@``. Built-ins convert what they get, so only the library's own
    functions and actions have their arguments checked."""

    kind: str
    params: tuple[Param, ...]
    returns: Any = None
    builtin: bool = False
    run: Optional[Callable[..., Any]] = field(default=None, repr=False)


def _builtin(kind: str, *names: str) -> Callee:
    return Callee(kind, tuple(Param(name) for name in names), builtin=True)


#: What every library can call.
BUILTIN_CALLS: dict[str, Callee] = {
    **{name: _builtin("function", "array") for name in ("Count", "First", "Last")},
    **{name: _builtin("function", "numbers") for name in ("Sum", "Avg", "Min", "Max")},
    "Sort": _builtin("function", "array", "field", "direction"),
    "Filter": _builtin("function", "array", "field", "operator", "value"),
    "Round": _builtin("function", "number", "decimals"),
    **{name: _builtin("function", "number") for name in ("Abs", "Floor", "Ceil")},
    "Each": _builtin("function", "array", "varName", "template"),
    "Run": _builtin("action", "ref"),
    "ToAssistant": _builtin("action", "message", "context"),
    "OpenUrl": _builtin("action", "url"),
    "Set": _builtin("action", "variable", "value"),
    "Reset": _builtin("action", "variable"),
    "Action": _builtin("action", "steps"),
}
#: The ones whose arguments are not simply evaluated before the call.
LAZY = frozenset({"Each", "Run", "Set", "Reset", "Action"})
assert set(BUILTIN_CALLS) == BUILTIN_NAMES


class Library:
    """The components, functions and actions of one LibrarySpec."""

    def __init__(self, spec: Mapping[str, Any], functions: Optional[Mapping[str, Callable[..., Any]]] = None) -> None:
        schema = spec.get("schema") or {}
        defs = schema.get("$defs") or {}
        named = schema.get("properties")
        actions = schema.get("actions") or {}
        shapes = {f"#/$defs/{name}": body for name, body in defs.items() if not _RECURSIVE.fullmatch(name)
                  and (name not in named if named is not None else name in _ACTION_SHAPES or name in actions)}
        self.spec = spec
        self.root: Optional[str] = spec.get("root")
        self.components: dict[str, tuple[Param, ...]] = {
            name: _params(body, shapes) for name, body in defs.items()
            if (name in named if named is not None else f"#/$defs/{name}" not in shapes and not _RECURSIVE.fullmatch(name))}
        self.calls = dict(BUILTIN_CALLS)
        given = dict(functions or {})
        for kind, declared in (("function", schema.get("functions") or {}), ("action", actions)):
            for name, body in declared.items():
                if name in self.calls or name in RESERVED or name in self.components:
                    raise ValueError(f"The library cannot name a {kind} {name}: that name is taken.")
                run = given.pop(name, None) if kind == "function" else None
                if kind == "function" and run is None:
                    raise ValueError(f"The library declares the function {name}, but none was given.")
                self.calls[name] = Callee(kind, _params(body.get("params") or {}, shapes), body.get("returns"), run=run)
        if given:
            raise ValueError(f"The library does not declare the function {next(iter(given))}.")
        taken = sorted(self.components.keys() & (BUILTIN_NAMES | RESERVED.keys()))
        if taken:
            raise ValueError(f"The library cannot name a component {taken[0]}: that name is taken.")
        #: The properties that write back to a ``$variable``, by component.
        self.bindable: dict[str, frozenset[str]] = {
            name: frozenset(_BINDABLE.findall(entry.get("signature") or ""))
            for name, entry in (spec.get("components") or {}).items()}


def _params(body: Mapping[str, Any], shapes: Mapping[str, Any]) -> tuple[Param, ...]:
    required = body.get("required") or ()
    params = []
    for name, schema in (body.get("properties") or {}).items():
        schema = _inline(schema, shapes, ())
        params.append(Param(name, name in required, schema, default_of(schema)))
    return tuple(params)


def _inline(schema: Any, shapes: Mapping[str, Any], inside: tuple[str, ...]) -> Any:
    """A schema with the shapes it names written out, so they are checked like any other. A shape
    that contains itself stays a name inside itself, so this ends."""
    if isinstance(schema, list):
        return [_inline(item, shapes, inside) for item in schema]
    if not isinstance(schema, dict):
        return schema
    name = schema.get("$ref")
    if not isinstance(name, str):
        return {key: _inline(value, shapes, inside) for key, value in schema.items()}
    if name not in shapes or name in inside:
        return schema
    beside = {key: value for key, value in schema.items() if key != "$ref"}
    return {**_inline(shapes[name], shapes, (*inside, name)), **beside}


def default_of(schema: Any) -> Any:
    return schema.get("default", MISSING) if isinstance(schema, dict) else MISSING


def allows_null(schema: Any) -> bool:
    if not isinstance(schema, dict):
        return False
    kind = schema.get("type")
    if kind == "null" or isinstance(kind, list) and "null" in kind or schema.get("const", MISSING) is None:
        return True
    if None in (schema.get("enum") or ()):
        return True
    options = schema.get("anyOf") or schema.get("oneOf") or ()
    return any(allows_null(option) for option in options)


def ref_name(schema: Mapping[str, Any]) -> Optional[str]:
    name = schema.get("$ref")
    return name.rsplit("/", 1)[-1] if isinstance(name, str) else None


def type_text(schema: Any) -> str:
    """The type of an argument in a word, as a signature shows it."""
    if not isinstance(schema, dict):
        return ""
    name = ref_name(schema)
    if name:
        return name
    values = schema["enum"] if isinstance(schema.get("enum"), list) else [schema["const"]] if "const" in schema else None
    if values is not None:
        return "|".join(json_text(value) for value in values)
    kind = schema.get("type")
    return "number" if kind == "integer" else kind if isinstance(kind, str) else ""


def signature(name: str, params: tuple[Param, ...]) -> str:
    """``Header(title*: string, variant: "a"|"b")``, where ``*`` marks what is required."""
    parts = []
    for param in params:
        kind = type_text(param.schema)
        parts.append(f"{param.name}{'*' if param.required else ''}{': ' + kind if kind else ''}")
    return f"{name}({', '.join(parts)})"
