# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""Puts a model's edit into the program it edits (language.md, section 7).

The model answers with only the statements that changed. One with a known name replaces the old
one, a new name is added, ``name = null`` removes one, and what ``root`` no longer reaches goes.
"""

from __future__ import annotations

from typing import NamedTuple

from .expressions import parse_expression
from .limits import TooMuch
from .nodes import Literal, Node, Ref, walk
from .statements import program_text, read_statements


class _Line(NamedTuple):
    source: str
    node: Node


def _lines(answer: str) -> list[tuple[str, _Line]]:
    text = program_text(answer)
    lines = []
    for statement in read_statements(text):
        try:
            node = parse_expression(statement.tokens)
        except TooMuch:
            # Nothing can be shown of it either, and the parser will say so about the result.
            node = Ref(statement.name)
        lines.append((statement.name, _Line(text[statement.start: statement.end].rstrip(), node)))
    return lines


def merge_statements(program: str, patch: str, root: str = "root") -> str:
    """The program after an edit. Give it the whole edit, never one that is still arriving: a
    half-written ``root`` would let go of everything it does not name yet.

    Both may come with markdown fences and prose around them. The result has neither.
    """
    merged: dict[str, _Line] = dict(_lines(program))
    edits = _lines(patch)
    if merged and not edits:
        return program
    deletes = bool(merged)
    for name, line in edits:
        if deletes and isinstance(line.node, Literal) and line.node.value is None:
            merged.pop(name, None)
        else:
            merged[name] = line
    if root in merged:
        reached = _reached(merged, root)
        merged = {name: line for name, line in merged.items() if name in reached}
    return "\n".join(line.source for line in merged.values())


def _reached(lines: dict[str, _Line], root: str) -> set[str]:
    """What ``root`` leads to, and every ``$variable`` with what its default needs."""
    reached = {root, *(name for name in lines if name.startswith("$"))}
    waiting = list(reached)
    while waiting:
        for node in walk(lines[waiting.pop()].node):
            if isinstance(node, Ref) and node.name in lines and node.name not in reached:
                reached.add(node.name)
                waiting.append(node.name)
    return reached
