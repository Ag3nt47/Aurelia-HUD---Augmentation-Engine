# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""The system prompt that teaches a model OpenUI Lang and one library (prompt.md, sections 4 and 5).

The same library and options always give the same text, and the text is the one OpenUI's own
``generateSystemPrompt`` gives. ``read_only`` is an addition for Aurelia: it teaches queries and
leaves out everything about changing data, for a library that has nothing to click.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence, Union

from . import prompt_text as text
from .catalog import Library
from .lexer import json_text

ToolSpec = Union[str, Mapping[str, Any]]
"""A tool's name, or ``{name, description?, inputSchema?, outputSchema?}`` with JSON Schemas."""

_RESTRICTED = re.compile(r"[:|] @[A-Z]")
_DEFAULT = re.compile(r"[^=!<>]= ")
_STRING = re.compile(r'"(?:[^"\\]|\\.)*+"')
_RECURSIVE = re.compile(r"__schema[0-9]++")

_QUERY_READ_ONLY = """\
## Query — Live Data Fetching

Fetch data from available tools. Your answer shows the defaults first, and the real data once the answer is complete.

```
metrics = Query("tool_name", {arg1: value}, {defaultField: 0, defaultData: []})
```

- First arg: tool name (string)
- Second arg: arguments object
- Third arg: default data (used before the fetch resolves, and if it fails)
- Use dot access on results: metrics.totalEvents, metrics.data.day (array pluck)
- Query(...) must be a statement of its own, never written inside a component call"""

_WORKFLOW_READ_ONLY = """\
## Data Workflow

When tools are available:
1. Use Query() for data that a tool can give — NEVER invent numbers a tool could answer
2. Use @-prefixed builtins (@Count, @Filter, @Sort, @Sum) on Query results for totals and rankings
3. Write values out by hand ONLY for what no tool gives

```
data = Query("tool_name", {}, {rows: []})
openCount = @Count(@Filter(data.rows, "field", "==", "value"))
list = @Each(data.rows, "item", SomeComp(item.title, item.field))
```"""


def system_prompt(library: Library, *, tools: Sequence[ToolSpec] = (), edit: bool = False, inline: bool = False,
                  tool_calls: Optional[bool] = None, bindings: Optional[bool] = None, functions: Optional[bool] = None,
                  read_only: bool = False, preamble: Optional[str] = None, examples: Sequence[str] = (),
                  tool_examples: Sequence[str] = (), rules: Sequence[str] = (), instructions: str = "") -> str:
    """The whole system prompt.

    ``tools`` lists what ``Query`` and ``Mutation`` may call and turns on the parts about them;
    ``tool_calls``, ``bindings`` (``$variables``) and ``functions`` turn single parts on or off.
    ``edit`` teaches answering with only the statements that change, ``inline`` teaches prose
    around a fenced program. The rest is text of the host's own: ``preamble`` replaces the first
    lines, ``rules`` and ``instructions`` go last.
    """
    components = library.spec.get("components") or {}
    root = library.root or "SomeComponent"
    tool_calls = bool(tools) if tool_calls is None else tool_calls
    bindings = tool_calls and not read_only if bindings is None else bindings
    expressions = tool_calls or bindings
    signatures = [entry.get("signature") or "" for entry in components.values()]
    acts = any("ActionExpression" in line or _RESTRICTED.search(line) for line in signatures)
    actions = [f"- {_line_of_call(entry)}" for entry in (library.spec.get("actions") or {}).values()]
    own = [_line_of_call(entry) for entry in (library.spec.get("functions") or {}).values()]
    steps = [line for name, line in text.STEPS.items()
             if (name != "Run" or tool_calls) and (name not in ("Set", "Reset") or bindings)]

    parts = [text.PREAMBLE if preamble is None else preamble,
             _syntax(root, expressions, bindings),
             _signatures(library, [line[2:].split("(")[0] for line in steps] if acts else [], bindings)]
    if functions if functions is not None else expressions:
        source = "Query results" if tool_calls else "data"
        parts.append(f"{text.FUNCTIONS_INTRO.replace('SOURCE', source)}\n\n{_lines(text.FUNCTIONS, *own)}\n\n{text.FUNCTIONS_USE}")
    elif own:
        parts.append("## Built-in Functions\n\n" + _lines(*own))
    if tool_calls:
        parts += [_QUERY_READ_ONLY] if read_only else [text.QUERY, text.MUTATION]
    if acts:
        parts.append(_actions([*steps, *actions], tool_calls))
    elif actions:
        parts.append("## Action — Button Behavior\n\nPass one step, or Action([...]) with several steps, as a button's action."
                     "\n\n" + _lines("Available steps:", *actions))
    if tool_calls and bindings:
        parts.append(text.FILTERS)
    if tool_calls:
        parts.append(_WORKFLOW_READ_ONLY if read_only else text.WORKFLOW)
    if tools:
        parts.append(_tools(tools, read_only))
    parts.append(_streaming(root, expressions, tool_calls, read_only))
    shown = [*examples, *tool_examples]
    if shown:
        parts.append("## Examples\n\n" + "\n\n".join(shown) + "\n")
    if edit:
        parts.append(text.EDIT)
    if inline:
        parts.append(text.INLINE)
    # The last section follows the one before it without a blank line, as in the original.
    whole = "\n\n".join(parts) + "\n" + _important(root, tool_calls, bindings)
    if rules:
        whole += "\n\n" + _lines(*(f"- {rule}" for rule in rules))
    return f"{whole}\n\n{instructions}" if instructions else whole


def _lines(*lines: str) -> str:
    return "\n".join(lines)


def _numbered(lines: Sequence[str]) -> str:
    return _lines(*(f"{number}. {line}" for number, line in enumerate(lines, 1)))


def _line_of_call(entry: Mapping[str, Any]) -> str:
    return "@" + _line_of(entry)


def _line_of(entry: Mapping[str, Any]) -> str:
    said = entry.get("description")
    return f"{entry.get('signature') or ''} — {said}" if said else entry.get("signature") or ""


def _syntax(root: str, expressions: bool, bindings: bool) -> str:
    rules = [rule.replace("ROOT", root) for rule in text.SYNTAX]
    rules += [text.SYNTAX_STATE] if bindings else []
    rules += text.SYNTAX_EXPRESSIONS if expressions else ()
    return f"## Syntax Rules\n\n{_numbered(rules)}\n- Strings use double quotes with backslash escaping"


def _actions(steps: Sequence[str], tool_calls: bool) -> str:
    examples = [text.ACTION_MUTATION_EXAMPLE] if tool_calls else []
    rules = [text.ACTION_RULE] + ([text.ACTION_RUN_RULES] if tool_calls else [])
    return "\n\n".join(["## Action — Button Behavior", text.ACTION_INTRO, _lines("Available steps:", *steps),
                        *examples, text.ACTION_EXAMPLE, _lines(*rules)])


def _streaming(root: str, expressions: bool, tool_calls: bool, read_only: bool) -> str:
    steps = [f"`root = {root}(...)` — UI shell appears immediately"]
    if expressions:
        if not read_only:
            steps.append("$variable declarations — state ready for bindings")
        if tool_calls:
            steps.append("Query statements — defaults resolve immediately so components render with data")
        steps.append("Component definitions — fill in with data already available")
    else:
        steps.append("Component definitions — fill in as they stream")
    steps.append("Data values — leaf content last")
    return f"{text.STREAMING_INTRO}\n{_numbered(steps)}\n\n{text.STREAMING_LAST.replace('ROOT', root)}"


def _important(root: str, tool_calls: bool, bindings: bool) -> str:
    checks = [f"root = {root}(...) is the FIRST line (for optimal streaming).",
              "Every referenced name is defined. Every defined name (other than root) is reachable from root."]
    if tool_calls:
        checks.append("Every Query result is referenced by at least one component.")
    if bindings:
        checks.append("Every $binding appears in at least one component or expression.")
    if tool_calls and bindings:
        checks.append("Every visible filter $binding appears in at least one Query args object.")
    return f"{text.IMPORTANT}\n{_numbered(checks)}"


# -- the library ------------------------------------------------------------------------------


def _signatures(library: Library, steps: Sequence[str], bindings: bool) -> str:
    """Every component on a line of its own, by group, and the named types they use."""
    spec = library.spec
    components = spec.get("components") or {}
    lines = ["## Component Signatures", "", "Arguments marked with ? are optional. Sub-components can be inline or referenced; "
             "prefer references for better streaming."]
    written = [entry.get("signature") or "" for entry in components.values()]
    called = [entry.get("signature") or "" for kind in ("functions", "actions") for entry in (spec.get(kind) or {}).values()]
    types = _named_types(library)
    if any(_DEFAULT.search(_STRING.sub('""', line).split(" — ")[0])
           for line in (*written, *called, *(line.partition(" = ")[2] for line in types))):
        lines.append("`= value` after an argument is the value used when it is left out.")
    if steps:
        names = ", ".join([*steps, *(f"@{name}" for name in spec.get("actions") or {})])
        lines.append("Props typed `ActionExpression` accept one @step, or Action([@steps...]) for several. "
                     f"See the Action section for available steps ({names}).")
        if any(_RESTRICTED.search(line) for line in written):
            lines.append("Props typed like `@OpenUrl | @ToAssistant` accept only the steps listed.")
    if bindings or any("$binding" in line for line in written):
        lines.append("Props marked `$binding<type>` accept a `$variable` reference for two-way binding.")

    left = dict(components)
    groups = spec.get("componentGroups") or ()
    for group in groups:
        lines += ["", f"### {group['name']}", *(_line_of(left.pop(name)) for name in group["components"] if name in left)]
        lines += ["", *group["notes"]] if group.get("notes") else []
    if left:
        lines += ["", "### Other"] if groups else [""]
        lines += [_line_of(entry) for entry in left.values()]
    return _lines(*lines, *(["", "### Types", *types] if types else []))


def _named_types(library: Library) -> list[str]:
    schema = library.spec.get("schema") or {}
    actions = {"ActionExpression", "OpenUrl", "ToAssistant", *(schema.get("actions") or {})}
    known = set(schema.get("properties") or library.spec.get("components") or {}) | actions
    return [f"{name} = {schema_text(body, actions)}" for name, body in (schema.get("$defs") or {}).items()
            if name not in known and not _RECURSIVE.fullmatch(name)]


def schema_text(schema: Mapping[str, Any], actions: Any = ()) -> str:
    """The type a JSON Schema describes, as a signature writes it: ``"a" | "b"``, ``string[]``."""
    ref = schema.get("$ref")
    if isinstance(ref, str):
        name = ref.rsplit("/", 1)[-1]
        return "any" if _RECURSIVE.fullmatch(name) else f"@{name}" if name in actions and name != "ActionExpression" else name
    options = schema.get("anyOf") or schema.get("oneOf")
    if options:
        return " | ".join(dict.fromkeys(schema_text(option, actions) for option in options))
    if isinstance(schema.get("enum"), list):
        return " | ".join(json_text(value) for value in schema["enum"])
    if "const" in schema:
        return json_text(schema["const"])
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(dict.fromkeys(schema_text({**schema, "type": one}, actions) for one in kind))
    if kind == "array":
        items = schema.get("items")
        inner = schema_text(items, actions) if isinstance(items, Mapping) else "any"
        return f"({inner})[]" if _is_union(inner) else f"{inner}[]"
    if kind == "object":
        return _object_text(schema, actions)
    return {"integer": "number"}.get(kind, kind) if kind in ("string", "boolean", "null", "number", "integer") else "any"


def _object_text(schema: Mapping[str, Any], actions: Any) -> str:
    fields = []
    for name, body in (schema.get("properties") or {}).items():
        given = "default" in body and name in (schema.get("required") or ())
        sign = "?" if given or name not in (schema.get("required") or ()) else ""
        fields.append(f"{name}{sign}: {schema_text(body, actions)}{' = ' + json_text(body['default']) if given else ''}")
    values = schema.get("additionalProperties")
    if not fields and isinstance(values, Mapping):
        return f"Record<string, {schema_text(values, actions)}>"
    return f"{{{', '.join(fields)}}}"


def _is_union(kind: str) -> bool:
    """Whether a type has a ``|`` outside all of its brackets and strings."""
    depth = 0
    for letter in _STRING.sub("", kind):
        depth += (letter in "({[<") - (letter in ")}]>")
        if letter == "|" and not depth:
            return True
    return False


# -- tools ------------------------------------------------------------------------------------


def _tools(tools: Sequence[ToolSpec], read_only: bool) -> str:
    names = [tool for tool in tools if isinstance(tool, str)]
    described = [tool for tool in tools if not isinstance(tool, str)]
    if not all(names) or any(not isinstance(tool.get("name"), str) or not tool["name"] for tool in described):
        raise ValueError("Every tool needs a name.")
    if read_only:
        use, calls = "Use these with Query().", "Query() calls"
        # The original asks for realistic mock data here. A window that shows it would pass for the real thing.
        otherwise = "leave it out or say in a window what is missing. NEVER make data up."
    else:
        use = ("Use these with Query() for read operations or Mutation() for write operations. The LLM decides which is "
               "appropriate based on the tool's purpose.")
        calls = "Query() and Mutation() calls"
        otherwise = "use realistic mock data instead of fabricating a tool call."
    lines = ["## Available Tools", "", use, "", *(f"- {name}" for name in names), *(_tool(tool) for tool in described)]
    answers = [tool for tool in described if _schema_of(tool, "output") is not None]
    if answers:
        lines += ["", "### Default values for Query results", "", "Use these shapes as minimal Query defaults:"]
        lines += [f"- {tool['name']}: `{json_text(_empty(_schema_of(tool, 'output')))}`" for tool in answers]
    return _lines(*lines, "", f"CRITICAL: Use ONLY the tools listed above in {calls}. Do NOT invent or guess tool names. If the "
                  f"user asks for functionality that doesn't match any available tool, {otherwise}")


def _schema_of(tool: Mapping[str, Any], side: str) -> Optional[Mapping[str, Any]]:
    schema = tool.get(f"{side}Schema", tool.get(f"{side}_schema"))
    return schema if isinstance(schema, Mapping) else None


def _tool(tool: Mapping[str, Any]) -> str:
    takes, gives = _schema_of(tool, "input"), _schema_of(tool, "output")
    fields = _tool_fields(takes) if takes else ""
    said = f"\n  {tool['description']}" if tool.get("description") else ""
    return f"- {tool['name']}({fields}){'' if gives is None else ' → ' + _tool_type(gives)}{said}"


def _tool_fields(schema: Mapping[str, Any]) -> str:
    required = schema.get("required") or ()
    return ", ".join(f"{name}{'' if name in required else '?'}: {_tool_type(body)}"
                     for name, body in (schema.get("properties") or {}).items())


def _tool_type(schema: Any) -> str:
    """The type of a tool's argument or answer. Simpler than ``schema_text``, as in the original."""
    kind = schema.get("type") if isinstance(schema, Mapping) else None
    if kind == "string" and schema.get("enum"):
        return " | ".join(f'"{value}"' for value in schema["enum"])
    if kind == "array":
        return f"{_tool_type(schema['items'])}[]" if isinstance(schema.get("items"), Mapping) else "any[]"
    if kind == "object":
        return f"{{{_tool_fields(schema)}}}" if schema.get("properties") else "object"
    return {"integer": "number"}.get(kind, kind) if kind in ("string", "number", "integer", "boolean") else "any"


def _empty(schema: Any) -> Any:
    """The smallest answer of a type, to show as a query's default."""
    kind = schema.get("type") if isinstance(schema, Mapping) else None
    if kind == "object":
        return {name: _empty(body) for name, body in (schema.get("properties") or {}).items()}
    return {"string": "", "number": 0, "integer": 0, "boolean": False, "array": []}.get(kind)
