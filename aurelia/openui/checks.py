# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Checks a value against a JSON Schema, and repairs what it can (language.md, section 8).

A mistake costs as little as possible: a wrong value falls back to the schema's default, an
optional one is left out, and a wrong item leaves its list. Only a required value with no default
takes what it belongs to down with it, one level at a time.
"""

from __future__ import annotations

from typing import Any, Callable

from .catalog import MISSING, allows_null, default_of, ref_name
from .lexer import quoted
from .nodes import ActionPlan, Element, Gap, Node
from .values import is_number, same

Report = Callable[[str, str, str], None]
"""Called with the code of a mistake, the path to it, and what is wrong."""


class _Invalid:
    def __repr__(self) -> str:
        return "INVALID"


INVALID: Any = _Invalid()

_COMPOSITE = ("$ref", "anyOf", "oneOf", "allOf")


def type_name(value: Any) -> str:
    """What JavaScript calls the type of a value, with a list as "array"."""
    if isinstance(value, bool):
        return "boolean"
    if is_number(value):
        return "number"
    if isinstance(value, str):
        return "string"
    return "array" if isinstance(value, list) else "object"


def instead(required: bool, default: Any) -> Any:
    """What takes the place of an invalid value: its default, nothing, or INVALID again."""
    if default is not MISSING:
        return default
    return INVALID if required else MISSING


class Checker:
    """One round of checks. ``components`` are the names a component slot may hold. While
    ``partial``, what the rest of the text may still put right is not reported."""

    def __init__(self, components: Any, report: Report, partial: bool = False) -> None:
        self._components = components
        self._report = report
        self._partial = partial

    def check(self, value: Any, schema: Any, path: str) -> Any:
        """The value, a repaired copy of it, or INVALID. The value itself never changes."""
        if not isinstance(schema, dict) or value is None or isinstance(value, (Node, ActionPlan, Gap)):
            return value
        composite = any(word in schema for word in _COMPOSITE)
        if isinstance(value, Element):
            plain = isinstance(schema.get("type"), str) or isinstance(schema.get("enum"), list) or "const" in schema
            if composite or not plain:
                return value
            wanted = schema["type"] if isinstance(schema.get("type"), str) else "a literal value"
            return self._mismatch(path, wanted, f'component "{value.type}"')
        if composite:
            options = [ref_name(option) for option in schema.get("anyOf") or schema.get("oneOf") or [schema]
                       if isinstance(option, dict)]
            if not options or any(name not in self._components for name in options):
                return value
            kind = type_name(value)
            return self._mismatch(path, " | ".join(options), "plain object" if kind == "object" else kind)
        if schema.get("type") == "object":
            return self._object(value, schema, path)
        if schema.get("type") == "array":
            return self._array(value, schema, path)
        return self._leaf(value, schema, path)

    def _mismatch(self, path: str, wanted: str, got: str) -> Any:
        self._report("type-mismatch", path, f'field "{path}" expects {wanted} but got {got}')
        return INVALID

    def _object(self, value: Any, schema: dict, path: str) -> Any:
        if not isinstance(value, dict):
            return self._mismatch(path, "object", type_name(value))
        props = schema.get("properties") or {}
        required = schema.get("required") or ()
        out, valid = dict(value), True
        for key in () if self._partial else required:
            kind = props.get(key, schema.get("additionalProperties"))
            if value.get(key) is not None or key in value and allows_null(kind):
                continue
            out[key] = default_of(kind)
            if out[key] is MISSING:
                del out[key]
                valid = False
                if key in value:
                    self._report("null-required", f"{path}/{key}", f'required field "{path}/{key}" cannot be null')
                else:
                    self._report("missing-required", f"{path}/{key}", f'missing required field "{path}/{key}"')
        for key, kind in props.items():
            if key not in value:
                continue
            item = self.check(value[key], kind, f"{path}/{key}")
            if item is INVALID:
                item = instead(key in required, default_of(kind))
                if item is INVALID:
                    valid = False
            elif value[key] is None:
                continue
            if item is MISSING:
                out.pop(key, None)
            else:
                out[key] = item
        return out if valid else INVALID

    def _array(self, value: Any, schema: dict, path: str) -> Any:
        if not isinstance(value, list):
            return self._mismatch(path, "array", type_name(value))
        items = schema.get("items")
        if not isinstance(items, dict):
            return value
        checked = (self.check(item, items, f"{path}/{index}") for index, item in enumerate(value))
        return [item for item in checked if item is not INVALID]

    def _leaf(self, value: Any, schema: dict, path: str) -> Any:
        allowed = schema["enum"] if isinstance(schema.get("enum"), list) else [schema["const"]] if "const" in schema else None
        if allowed is not None:
            if self._partial or isinstance(value, (list, dict)) or any(same(value, one) for one in allowed):
                return value
            return self._mismatch(path, f"one of [{', '.join(quoted(one) for one in allowed)}]", quoted(value))
        wanted = "number" if schema.get("type") == "integer" else schema.get("type")
        if wanted in ("string", "number", "boolean") and wanted != type_name(value):
            return self._mismatch(path, wanted, type_name(value))
        return value
