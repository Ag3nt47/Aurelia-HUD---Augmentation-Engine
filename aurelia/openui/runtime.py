# Ported from OpenUI (https://github.com/thesysdev/openui), MIT License, Copyright (c) 2011-2024 Thesys Inc. See third_party/openui.
"""A program while it is shown: its state, its queries, and what its controls do (language.md, 5 and 6).

A ``Session`` belongs to one program and does nothing on its own. The host starts it, tells it
what the user did, and reads the tree again. Everything runs in the caller's thread, one call
after the other: a tool is a plain Python function, and an answer is there when it returns.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from .catalog import MISSING
from .evaluator import Evaluator
from .lexer import json_text
from .limits import MAX_TOOL_CALLS, Budget, TooMuch, short
from .nodes import ActionPlan, ActionStep, Binding, Deferred, Element, LangError, Node
from .parser import ParseResult, Request
from .values import clean_data, is_number, to_text

Tool = Callable[[dict[str, Any]], Any]
"""A function the host offers to programs: takes the arguments as a dict, returns plain data."""
Event = dict[str, Any]


class ToolFailed(Exception):
    """A tool could not answer. ``code`` is the error's code in the language."""

    def __init__(self, code: str, why: str, hint: str = "") -> None:
        super().__init__(why)
        self.code = code
        self.hint = hint


def call_tool(tools: Optional[Mapping[str, Tool]], name: Any, args: Any) -> Any:
    """Calls one of the host's tools and returns plain data, or raises ToolFailed.

    The name is looked up as it is, and only among the tools the host gave.
    """
    tools = tools or {}
    tool = tools.get(name) if isinstance(name, str) else None
    if tool is None:
        known = ", ".join(sorted(tools))
        raise ToolFailed("tool-not-found", f'tool "{short(name)}" not found', f"Available tools: {known}" if known else "")
    if args is not None and not isinstance(args, dict):
        raise ToolFailed("tool-error", f'"{name}" failed: its arguments are not an object')
    try:
        found = tool(clean_data(args or {}))
        if inspect.isawaitable(found):
            if inspect.iscoroutine(found):
                found.close()
            raise TypeError("the tool is asynchronous, and Aurelia calls tools directly")
        return clean_data(found)
    except Exception as problem:
        raise ToolFailed("tool-error", f'"{name}" failed: {short(problem, 200)}') from problem


class Store:
    """The values of a program's ``$variables`` and form fields.

    A declared default only counts until something else is set. A later parse, of a stream that
    went on or of an edit, may bring a new default, but never changes what the user entered.
    """

    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self._defaults: set[str] = set()

    def get(self, name: str) -> Any:
        return self.values.get(name)

    def set(self, name: str, value: Any) -> None:
        self._defaults.discard(name)
        self.values[name] = value

    def reset(self, name: str, default: Any) -> None:
        self._defaults.add(name)
        self.values[name] = default

    def declare(self, defaults: Mapping[str, Any], saved: Optional[Mapping[str, Any]] = None) -> None:
        for name, value in (saved or {}).items():
            self.set(name, clean_data(value))
        for name, value in defaults.items():
            if name not in self.values or name in self._defaults:
                self.reset(name, value)


@dataclass
class _Query:
    """What is known about one query: the call its data came from, the data, and the last failure."""

    call: Optional[str] = None
    data: Any = MISSING
    error: Optional[LangError] = None
    due: bool = False


_IDLE = {"status": "idle", "data": None, "error": None}


class Session:
    """One program on the screen.

    ``tools`` are the functions its queries and mutations may call. ``saved`` is state from an
    earlier session. ``on_event`` gets what the program asks of the host: a message to send, an
    address to open, or one of the library's own actions. The session opens nothing itself.
    """

    def __init__(self, program: ParseResult, tools: Optional[Mapping[str, Tool]] = None, *,
                 on_event: Optional[Callable[[Event], None]] = None, saved: Optional[Mapping[str, Any]] = None) -> None:
        self.program = program
        self.store = Store()
        self.store.declare(program.state, saved)
        self._tools = tools
        self._on_event = on_event
        self._queries: dict[str, _Query] = {}
        self._mutations: dict[str, dict[str, Any]] = {}
        self._mutation_errors: dict[str, LangError] = {}
        self._runtime_errors: list[LangError] = []
        self._action_errors: list[LangError] = []
        #: How many steps ``tree`` has taken so far, over all its calls.
        self.work = 0

    # -- what shows ---------------------------------------------------------------------------

    def tree(self) -> Optional[Element]:
        """The components with every value worked out, or None when nothing shows."""
        evaluator = self._evaluator()
        root = evaluator.root(self.program.root, self.program.root_expression)
        self.work += evaluator.steps
        self._runtime_errors = evaluator.errors
        return root

    @property
    def errors(self) -> list[LangError]:
        """Every mistake known now: from reading, the last ``tree()``, the last action, and the tools."""
        failed = [query.error for query in self._queries.values() if query.error]
        return [*self.program.errors, *self._runtime_errors, *self._action_errors, *failed, *self._mutation_errors.values()]

    def update(self, program: ParseResult) -> None:
        """Goes on with a new version of the program and keeps what the user entered."""
        self.program = program
        self.store.declare(program.state)
        names = {request.name for request in program.queries}
        self._queries = {name: query for name, query in self._queries.items() if name in names}
        names = {request.name for request in program.mutations}
        self._mutations = {name: result for name, result in self._mutations.items() if name in names}
        self._mutation_errors = {name: error for name, error in self._mutation_errors.items() if name in names}

    def _evaluator(self, budget: Optional[Budget] = None) -> Evaluator:
        """An evaluator for the state as it is now. Defaults of queries are worked out once."""
        budget = budget or Budget()
        budget.spend(len(self.program.queries))
        queries = {request.name: request for request in self.program.queries}
        defaults: dict[str, Any] = {}

        def result(name: str) -> Any:
            request = queries.get(name)
            if request is None:
                return self._mutations.get(name, _IDLE)
            query = self._queries.get(name)
            if query is not None and query.data is not MISSING:
                return query.data
            if name not in defaults:
                defaults[name] = None
                defaults[name] = evaluator.evaluate(request.defaults) if request.defaults else None
            return defaults[name]

        evaluator = Evaluator(self.program.library, self.store.get, result, budget)
        return evaluator

    # -- queries ------------------------------------------------------------------------------

    def start(self) -> None:
        """Runs the queries. Call it when the program has arrived in full, never before."""
        self._fetch()

    def refresh(self, *names: str) -> None:
        """Runs these queries again, or all of them, and whatever reads them."""
        for name in names or [request.name for request in self.program.queries]:
            self._queries.setdefault(name, _Query()).due = True
        self._fetch()

    def refresh_seconds(self) -> dict[str, float]:
        """How often each query asked to be run again. The host keeps the time and calls ``refresh``."""
        evaluator, wanted = self._evaluator(), {}
        for request in self.program.queries:
            try:
                every = evaluator.evaluate(request.refresh) if request.refresh else None
            except TooMuch:
                every = None
            if is_number(every) and every > 0:
                wanted[request.name] = float(every)
        return wanted

    def _fetch(self) -> None:
        """Runs every query whose call changed or that is due. One that reads another waits until
        that has a result, so this goes around until nothing is left to run."""
        requests = self.program.queries
        calls, budget = 0, Budget()
        for _ in range(len(requests) + 1):
            ran = False
            waiting = {request.name for request in requests if self._queries.setdefault(request.name, _Query()).due}
            for request in requests:
                query = self._queries[request.name]
                if any(name in waiting or self._queries[name].data is MISSING for name in request.after):
                    continue
                tool, args, call = self._call_of(request, query, budget)
                if call is None or call == query.call and not query.due:
                    continue
                query.due, ran = False, True
                calls += 1
                if calls > MAX_TOOL_CALLS:
                    query.error = LangError("limit", f"The program ran more than {MAX_TOOL_CALLS} queries at once", request.name,
                                            "Query", source="query")
                    return
                query.call = call
                twin = next((other for name, other in self._queries.items()
                             if other is not query and other.call == call and not other.due and other.data is not MISSING), None)
                try:
                    query.data = twin.data if twin and query.data is MISSING else call_tool(self._tools, tool, args)
                    query.error = None
                except ToolFailed as problem:
                    query.error = LangError(problem.code, f"Query {problem}", request.name, "Query", source="query",
                                            hint=problem.hint, tool_name=to_text(tool)[:80])
                waiting.discard(request.name)
            if not ran:
                return

    def _call_of(self, request: Request, query: _Query, budget: Budget) -> tuple[Any, Any, Optional[str]]:
        """The tool and arguments of a query as things are now, and both as one text to compare."""
        try:
            evaluator = self._evaluator(budget)
            tool = evaluator.evaluate(request.tool) if request.tool else ""
            args = clean_data(evaluator.evaluate(request.args)) if request.args else None
            state = {name: self.store.get(name) for name in request.reads}
            return tool, args, json_text([to_text(tool), args, state])
        except (TooMuch, TypeError) as problem:
            query.due = False
            query.error = LangError("runtime-error", f"The arguments of the query failed: {problem}", request.name, "Query",
                                    source="query")
            return None, None, None

    def _mutate(self, name: str) -> bool:
        """Runs a mutation. Says whether it worked, since what follows it depends on that."""
        request = next((one for one in self.program.mutations if one.name == name), None)
        if request is None or self._mutations.get(name, _IDLE)["status"] == "loading":
            return False
        self._mutations[name] = {"status": "loading", "data": None, "error": None}
        self._mutation_errors.pop(name, None)
        evaluator, tool = self._evaluator(), ""
        try:
            tool = evaluator.evaluate(request.tool) if request.tool else ""
            args = clean_data(evaluator.evaluate(request.args)) if request.args else {}
            data = call_tool(self._tools, tool, args)
        except (TooMuch, TypeError, ToolFailed) as problem:
            code, hint = (problem.code, problem.hint) if isinstance(problem, ToolFailed) else ("runtime-error", "")
            self._mutations[name] = {"status": "error", "data": None, "error": str(problem)}
            self._mutation_errors[name] = LangError(code, f"Mutation {problem}", name, "Mutation", source="mutation",
                                                    hint=hint, tool_name=to_text(tool)[:80])
            return False
        self._mutations[name] = {"status": "success", "data": data, "error": None}
        return True

    # -- what the user does -------------------------------------------------------------------

    def field(self, name: str, value: Any = None, form: Optional[str] = None) -> Any:
        """What an input shows: its ``$variable``, or what was entered, or the value it was given."""
        if isinstance(value, Binding):
            return self.store.get(value.target)
        fields = self.store.get(form) if form else self.store.values
        entered = fields.get(name) if isinstance(fields, dict) else None
        if isinstance(entered, dict) and "value" in entered:
            entered = entered["value"]
        return value if entered is None else entered

    def enter(self, name: str, text: Any, value: Any = None, form: Optional[str] = None, kind: str = "input") -> None:
        """The user changed an input. ``value`` is the input's own value property: when that is a
        Binding the ``$variable`` is written, otherwise the field of the form around it."""
        text = clean_data(text)
        if isinstance(value, Binding):
            self.store.set(value.target, text if value.value is None else self._written(value, text))
        elif not form:
            self.store.set(name, {"value": text, "componentType": kind})
        else:
            fields = self.store.get(form)
            self.store.set(form, {**(fields if isinstance(fields, dict) else {}), name: {"value": text, "componentType": kind}})
        self._fetch()

    def _written(self, binding: Binding, entered: Any) -> Any:
        """What a binding with an expression stores. In there the new input is ``$value``."""
        evaluator = Evaluator(self.program.library, lambda name: entered if name == "$value" else self.store.get(name),
                              lambda name: None)
        try:
            return clean_data(evaluator.evaluate(binding.value, binding.scope))
        except (TooMuch, TypeError):
            return entered

    def trigger(self, label: str, action: Any = None, form: Optional[str] = None) -> list[Event]:
        """The user used a control. Does what its action says, in order, and returns the events
        for the host. A control with no action says its label to the assistant."""
        events: list[Event] = []
        self._action_errors = []

        def send(kind: str, params: dict[str, Any], said: str = "") -> None:
            fields = self.store.get(form) if form else None
            event = {"type": kind, "params": params, "humanFriendlyMessage": said,
                     "formState": {form: fields} if isinstance(fields, dict) else dict(self.store.values)}
            if form:
                event["formName"] = form
            events.append(event)
            if self._on_event is not None:
                self._on_event(event)

        if isinstance(action, ActionPlan):
            try:
                for step in action.steps:
                    if not self._step(step, send):
                        break
            finally:
                self._fetch()
        elif isinstance(action, dict):
            self._plain_action(action, label, send)
        else:
            send("continue_conversation", {}, label)
        return events

    def _plain_action(self, action: dict[str, Any], label: str, send: Callable[..., None]) -> None:
        """An action written as data, as in the first version of the language. Data can never pose
        as one of the library's own actions: those have to be called."""
        kind, params = action.get("type") or "continue_conversation", action.get("params")
        if not isinstance(kind, str) or kind in self.program.library.calls:
            return
        params = dict(params) if isinstance(params, dict) else {}
        params.update({name: action[name] for name in ("url", "context") if action.get(name)})
        send(kind, params, label)

    def _step(self, step: ActionStep, send: Callable[..., None]) -> bool:
        """Does one step. Only a failed mutation says to stop."""
        args = step.args
        if step.custom:
            send(step.name, args)
        elif step.name == "ToAssistant":
            context = args.get("context")
            send("continue_conversation", {} if context is None else {"context": context}, args["message"])
        elif step.name == "OpenUrl":
            send("open_url", {"url": args["url"]})
        elif step.name == "Set":
            self._set(args["variable"], args["value"])
        elif step.name == "Reset":
            for name in args["variables"]:
                self.store.reset(name, self.program.state.get(name))
        elif step.name == "Run" and args["kind"] == "mutation":
            return self._mutate(args["ref"])
        elif step.name == "Run":
            self._queries.setdefault(args["ref"], _Query()).due = True
        return True

    def _set(self, name: str, value: Deferred) -> None:
        try:
            self.store.set(name, clean_data(self._evaluator().evaluate(value.node, value.scope)))
        except (TooMuch, TypeError) as problem:
            self._action_errors.append(LangError("runtime-error", f"@Set({name}) failed: {problem}", source="runtime"))


def summarize(value: Any, session: Session) -> Any:
    """A tree as plain JSON, the way OpenUI's conformance cases write it (language.md, Appendix B).
    Made for tests and for looking at a tree."""
    if isinstance(value, Element):
        props = {name: summarize(item, session) for name, item in value.props.items()}
        return {"type": value.type, "props": {name: item for name, item in props.items() if item is not None}}
    if isinstance(value, list):
        return [summarize(item, session) for item in value]
    if isinstance(value, dict):
        return {key: summarize(item, session) for key, item in value.items()}
    if isinstance(value, Binding):
        return {"$binding": value.target}
    if isinstance(value, ActionPlan):
        return {"actions": [_summarize_step(step, session) for step in value.steps]}
    return None if isinstance(value, Node) else value


def _summarize_step(step: ActionStep, session: Session) -> dict[str, Any]:
    args = step.args
    if step.custom:
        params = session.program.library.calls[step.name].params
        said = [summarize(args.get(param.name), session) for param in params]
    elif step.name == "Set":
        said = [args["variable"], summarize(session._evaluator().evaluate(args["value"].node, args["value"].scope), session)]
    elif step.name == "Reset":
        said = args["variables"]
    elif step.name == "Run":
        said = [args["ref"]]
    else:
        said = [value for value in args.values() if value is not None] if step.name == "ToAssistant" else [args["url"]]
    return {"action": step.name, "args": said}
