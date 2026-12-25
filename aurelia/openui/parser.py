# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""A program, or as much of one as has arrived, into its tree (language.md, sections 2 and 4).

``parse`` reads a whole answer at once. ``StreamParser`` reads it as it arrives, and gives the
same tree at the end. Neither ever raises on what a model writes: mistakes are in ``errors``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .catalog import Library
from .evaluator import Evaluator
from .expressions import RESERVED, parse_expression
from .limits import MAX_NODES, MAX_PROGRAM_CHARS, MAX_STATEMENTS, Budget, TooMuch, short
from .materialize import Materializer
from .nodes import Call, Element, Gap, LangError, Literal, Node, Ref, ResultRef, StateRef, walk
from .statements import Fences, Statement, read_statements
from .values import clean_data

ROOT = "root"


@dataclass(slots=True)
class Request:
    """A Query or Mutation statement: which tool to call, and with what."""

    name: str
    kind: str
    tool: Optional[Node]
    args: Optional[Node]
    defaults: Optional[Node] = None
    refresh: Optional[Node] = None
    #: The state it reads, and the queries whose results it needs first.
    reads: tuple[str, ...] = ()
    after: tuple[str, ...] = ()


@dataclass
class ParseResult:
    """What a program says. ``root`` is the component to show, or None; ``root_expression`` takes
    its place when an expression has to choose it."""

    library: Library
    root: Optional[Element] = None
    root_expression: Optional[Node] = None
    errors: list[LangError] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    #: The text ended inside a string or a bracket.
    incomplete: bool = False
    #: The defaults of every ``$variable``, by name.
    state: dict[str, Any] = field(default_factory=dict)
    queries: list[Request] = field(default_factory=list)
    mutations: list[Request] = field(default_factory=list)
    statements: dict[str, Node] = field(default_factory=dict)


@dataclass(slots=True)
class _Read:
    """One statement, read. ``problem`` says why it could not be."""

    source: Statement
    node: Node
    problem: str = ""


def parse(text: str, library: Library, *, rescue: bool = False, gaps: bool = False) -> ParseResult:
    """Reads a model's whole answer, with or without markdown fences and prose around it."""
    parser = StreamParser(library, rescue=rescue, gaps=gaps)
    return parser.push(text, complete=True)


class StreamParser:
    """Reads a program while it arrives.

    ``push`` takes the next piece and gives the tree so far; ``complete=True`` says that was the
    last one. Until then its ``errors`` can be about what simply has not come yet, so wait for
    the end before showing them to anyone. With ``careful``, a word, number or string that may
    still grow is held back until it is whole. ``rescue`` is explained in ``read_statements``,
    ``gaps`` in ``Materializer``.
    """

    def __init__(self, library: Library, *, rescue: bool = False, gaps: bool = False, careful: bool = False) -> None:
        self._library = library
        self._rescue = rescue
        self._gaps = gaps
        self._careful = careful
        self._fences = Fences()
        self._length = 0
        self._too_long = False
        self._growing = False
        self._settled = ""
        self._reads: dict[str, _Read] = {}
        self._count = 0
        #: How much reading has cost so far, for a caller that reads a growing program often.
        self.work = 0

    def push(self, chunk: str, complete: bool = False) -> ParseResult:
        self.feed(chunk)
        return self.result(complete)

    def feed(self, chunk: str) -> None:
        """Takes the next piece without reading it yet."""
        room = MAX_PROGRAM_CHARS - self._length
        self._too_long = self._too_long or len(chunk) > room
        chunk = chunk[:room]
        self._length += len(chunk)
        if chunk:
            self._growing = not chunk[-1].isspace()
            self._fences.feed(chunk)

    def result(self, complete: bool = False) -> ParseResult:
        """The tree of everything taken so far."""
        text = self._fences.program()
        if not text.startswith(self._settled):
            # A fence arrived, and what looked like the program was the prose before it.
            self._settled, self._reads, self._count = "", {}, 0
        reads, last = self._reads, None
        for statement in read_statements(text, len(self._settled), rescue=self._rescue):
            if self._count >= MAX_STATEMENTS:
                break
            if not statement.settled:
                last = statement
                break
            self._count += 1
            self._settled = text[: statement.end]
            reads[statement.name] = self._read(statement)
        pending = growing = None
        if last is not None:
            tail = last.tokens[-1]
            if not complete and tail.end == len(text) and (self._growing or not tail.closed):
                if self._careful:
                    last.tokens = last.tokens[:-1]
                elif tail.kind == "state":
                    growing = tail.value
            if last.tokens and (complete or not last.cut_off or last.name not in reads):
                reads = {**reads, last.name: self._read(last)}
                pending = None if complete else last.name
        return self._build(reads, last is not None and last.cut_off, complete, pending, growing)

    def _read(self, statement: Statement) -> _Read:
        self.work += len(statement.tokens)
        try:
            return _Read(statement, parse_expression(statement.tokens))
        except TooMuch as problem:
            return _Read(statement, Literal(None), str(problem))

    def _build(self, reads: dict[str, _Read], cut_off: bool, complete: bool,
               pending: Optional[str], growing: Optional[str]) -> ParseResult:
        library = self._library
        statements = {name: read.node for name, read in reads.items()}
        entry, stands_in = _entry(statements, library.root)
        work = Materializer(statements, library, partial=cut_off, pending=pending, gaps=self._gaps)
        for name, read in reads.items():
            work.statement = name
            if read.problem:
                work.report("limit", "", "", read.problem)
            if read.source.unclosed:
                work.report("unclosed", "", "", f'A bracket of "{short(name)}" was never closed. It was closed where the next statement starts')
        work.statement = None
        if self._too_long or self._count >= MAX_STATEMENTS:
            work.report("limit", "", "", f"The program is longer than {MAX_PROGRAM_CHARS} characters or {MAX_STATEMENTS} statements. The rest was not read.")

        root = expression = None
        if entry is not None:
            work.statement = entry
            work.reached.add(entry)
            found = work.value(statements[entry])
            if isinstance(found, Element):
                root = Element(found.type, found.props, entry, found.unfinished)
            elif isinstance(found, Node) and any(_is_component(node) for node in walk(found)):
                expression = found
        result = ParseResult(library, root, expression, incomplete=cut_off, statements=statements)
        defaults = _Defaults(library)
        for name, node in statements.items():
            work.statement = name
            if _reserved(node):
                self._request(name, node, work, result)
            elif name.startswith("$"):
                result.state[name] = defaults.settle(work.value(node), result.state, work)
        work.statement = None
        _find_loops(result.queries, work)
        for name, read in reads.items():
            for node in walk(read.node):
                known = isinstance(node, StateRef) and (node.name != growing or name != pending or _names_twice(read, growing))
                if known:
                    result.state.setdefault(node.name, None)

        work.statement = entry
        if entry is None:
            if complete and statements:
                work.report("no-root", library.root or "", "", _no_root(library.root))
            elif complete and self._length:
                work.report("parse-failed", "", "", "The answer holds no OpenUI Lang statement")
        elif root is None and expression is None and not _leads_to_component(statements[entry], statements):
            work.report("no-root", library.root or "", "", "root does not evaluate to a component")
        elif stands_in and root is None:
            work.report("no-root", library.root or "", "", _no_root(library.root))
        elif stands_in:
            work.report("no-root", library.root or "", "", "No root statement. Rendering the first statement that calls "
                        f"the root component {library.root}", severity="warning")
        if entry is not None:
            result.orphans = [name for name, node in statements.items()
                              if name not in work.reached and not name.startswith("$") and not _reserved(node)]
        self.work += work.size
        result.errors, result.unresolved = work.errors, list(work.unresolved)
        return result

    def _request(self, name: str, node: Call, work: Materializer, result: ParseResult) -> None:
        kind = RESERVED[node.name]
        args = [work.expression(arg) for arg in node.args[:4 if kind == "query" else 2]]
        args += [None] * (4 - len(args))
        reads = tuple({read.name: None for read in walk(args[1]) if isinstance(read, StateRef)})
        after = tuple({read.name: None for read in walk(args[0], args[1])
                       if isinstance(read, ResultRef) and read.kind == "query"})
        request = Request(name, kind, *args, reads, after if kind == "query" else ())
        (result.queries if kind == "query" else result.mutations).append(request)


def _reserved(node: Node) -> bool:
    return isinstance(node, Call) and node.name in RESERVED


def _is_component(node: Node) -> bool:
    return isinstance(node, Call) and not node.at and node.name not in RESERVED and node.name not in _CALLS


_CALLS = Library({}).calls


def _entry(statements: dict[str, Node], root: Optional[str]) -> tuple[Optional[str], bool]:
    """The statement that shows, and whether it only stands in for a missing ``root``."""
    if ROOT in statements:
        return ROOT, False
    for name, node in statements.items():
        if not name.startswith("$") and _is_component(node) and node.name == root:
            return name, True
    return None, False


def _no_root(root: Optional[str]) -> str:
    return f"No root statement, and no statement calls the root component {root}" if root else "No root statement"


def _leads_to_component(node: Optional[Node], statements: dict[str, Node]) -> bool:
    """Whether the entry names a component after all, so its own mistakes were reported."""
    seen: set[str] = set()
    while isinstance(node, Ref) and node.name not in seen:
        seen.add(node.name)
        node = statements.get(node.name)
    return node is not None and _is_component(node)


def _names_twice(read: _Read, name: Optional[str]) -> bool:
    return sum(token.kind == "state" and token.value == name for token in read.source.tokens) > 1


class _Defaults:
    """Works out the default of each ``$variable`` once, with the ones declared above it. What
    only the running HUD can answer is null: a query, a function or an action of the library."""

    def __init__(self, library: Library) -> None:
        self._library = library
        self._budget = Budget(MAX_NODES)

    def settle(self, value: Any, above: dict[str, Any], work: Materializer) -> Any:
        if self._budget.used > self._budget.allowed:
            return None
        evaluator = Evaluator(self._library, above.get, lambda name: None, self._budget)
        try:
            return clean_data(self._plain(value, evaluator))
        except TooMuch as problem:
            work.report("limit", "", "", str(problem))
            return None

    def _plain(self, value: Any, evaluator: Evaluator) -> Any:
        if isinstance(value, Node):
            known = all(not isinstance(node, Call) or node.name in _CALLS and _CALLS[node.name].kind == "function"
                        for node in walk(value))
            value = evaluator.evaluate(value) if known else None
            evaluator.weigh(value)
            return value
        if isinstance(value, list):
            return [self._plain(item, evaluator) for item in value]
        if isinstance(value, dict):
            return {key: self._plain(item, evaluator) for key, item in value.items()}
        return None if isinstance(value, (Element, Gap)) else value


def _find_loops(queries: list[Request], work: Materializer) -> None:
    """Reports queries that wait for each other, directly or around a loop: none can run first."""
    order = {query.name: index for index, query in enumerate(queries)}
    after = {query.name: query.after for query in queries}
    done: set[str] = set()
    for first in order:
        if first in done:
            continue
        path, waiting = [first], [iter(after[first])]
        while path:
            name = next(waiting[-1], None)
            if name is None:
                done.add(path.pop())
                waiting.pop()
            elif name in path:
                loop = sorted(path[path.index(name):], key=order.__getitem__)
                work.statement = loop[0]
                work.report("query-cycle", "Query", "", f"Queries {_listed(loop)} read each other's results, so none of them "
                            "can run first. They do not run")
            elif name in after and name not in done:
                path.append(name)
                waiting.append(iter(after[name]))
    work.statement = None


def _listed(names: Iterable[str]) -> str:
    names = list(names)
    return ", ".join(short(name, 40) for name in names[:20]) + (", ..." if len(names) > 20 else "")
