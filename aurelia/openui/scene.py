"""A model's program, as it streams in, into scene messages for the HUD.

What comes out is only ever the existing contract: ``SCENE_SPAWN`` messages, each of them passed
by ``aurelia.spatial.schema.accept`` before anyone sees it. A window goes out as soon as it is
valid and again when it has grown, links go out once both of their ends are there, and what is
read aloud waits for the end of the answer. What cannot be shown is left out and explained in
``problems``, one readable sentence each, so the model can be asked to repair it.

Two things follow from the contract, which has no message that takes a window back: a window that
was valid while it grew and breaks a rule at the end stays as it last was, and so does one whose
statement was written again under another id. Both are listed in ``problems`` or simply remain.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator, Mapping, Optional

from ..spatial.schema import MAX_MESSAGE_BYTES, SceneError, SceneSpawn, accept, window_keys
from .catalog import ref_name
from .library import BODIES, LIBRARY, MODELS
from .limits import MAX_NODES, MAX_STEPS, TooMuch, short
from .nodes import Element, Gap
from .parser import ParseResult, StreamParser
from .runtime import Session, Tool
from .values import is_number, number_text

MAX_WINDOWS = 12
MAX_LINKS = 64
MAX_BEATS = 24
MAX_PROBLEMS = 50

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
_NOT_ID = re.compile(r"[^A-Za-z0-9._:-]++")
#: The part of one message that windows may fill. The rest is for the envelope and the links.
_ROOM = MAX_MESSAGE_BYTES - 200_000
#: Work spent on showing a program while it is still arriving. A program that costs more than
#: this (five times the largest real scene) is shown when it is complete.
_STREAM_WORK = 2 * MAX_STEPS
_FIXED = frozenset({"type", "storyline_id", "title", "windows", "links", "briefing"})


def to_scene(result: ParseResult, storyline_id: str, *, title: str = "", provider: Optional[Mapping[str, Tool]] = None,
             problems: Optional[list[str]] = None, **extra: Any) -> Optional[dict[str, Any]]:
    """The one message that shows a whole program, or None when nothing of it can be shown.

    ``result`` comes from ``parse(text, LIBRARY)``. ``provider`` holds the tools its queries may
    call. ``extra`` are more fields of the message, such as ``phase`` or ``ttl_seconds``.
    Sentences about what was left out are added to ``problems``.
    """
    show = _Show(storyline_id, title, provider, extra)
    messages = show.update(result, done=True)
    whole = None
    if messages:
        whole = {**messages[-1], "windows": [window for message in messages for window in message.get("windows", ())]}
        # Only images can make a scene this large. A SceneStream sends it in several messages.
        if _size(whole) > MAX_MESSAGE_BYTES:
            whole = None
            show.problems.append("The scene is too large for one message.")
    if problems is not None:
        problems += show.problems
    return whole


class SceneStream:
    """Turns a model's answer into scene messages while it arrives.

    Give every piece of text to ``push`` and call ``finish`` once after the last. Both return the
    messages to send, in order. ``provider`` holds the tools the program's queries may call, by
    name; they run in ``finish`` and never before. ``title`` shows until the program brings its
    own. ``extra`` is as for ``to_scene``.
    """

    def __init__(self, storyline_id: str, *, title: str = "", provider: Optional[Mapping[str, Tool]] = None, **extra: Any) -> None:
        self._show = _Show(storyline_id, title, provider, extra)
        self._parser = StreamParser(LIBRARY, rescue=True, gaps=True, careful=True)
        self._length = self._fresh = 0
        self._done = False

    @property
    def scene(self) -> Optional[SceneSpawn]:
        """The storyline as it stands after every message so far."""
        return self._show.scene

    @property
    def problems(self) -> list[str]:
        """What could not be shown and why. Empty until ``finish``: before that, most of what
        looks wrong has simply not arrived yet."""
        return self._show.problems

    @property
    def session(self) -> Optional[Session]:
        """The program's state and queries, for a host that wants to go on with it."""
        return self._show.session

    def push(self, chunk: str) -> list[dict[str, Any]]:
        """Takes the next piece of the answer."""
        if self._done or not chunk:
            return []
        self._parser.feed(chunk)
        self._length += len(chunk)
        self._fresh += len(chunk)
        # Reading again after every letter would show nothing new and cost more and more.
        if self._fresh * 40 < self._length or not _MAY_COMPLETE.search(chunk) or self._parser.work + self._show.work > _STREAM_WORK:
            return []
        self._fresh = 0
        return self._show.update(self._parser.result(), done=False)

    def finish(self) -> list[dict[str, Any]]:
        """Says that the answer is complete. Runs the queries, and sends the rest."""
        if self._done:
            return []
        self._done = True
        return self._show.update(self._parser.result(complete=True), done=True)

    def refresh(self, *names: str) -> list[dict[str, Any]]:
        """Runs these queries of a finished program again, or all of them, and gives what changed.
        Nothing is read aloud a second time."""
        return self._show.again(names) if self._done else []


# Something can only become valid when an argument, a list or a statement ends.
_MAY_COMPLETE = re.compile(r"[,)\]}\n]")


class _Bad(ValueError):
    """Something that cannot be shown, and why."""


class _Show:
    """What has been sent for one storyline, and what to send next."""

    def __init__(self, storyline_id: str, title: str, provider: Optional[Mapping[str, Tool]], extra: dict[str, Any]) -> None:
        wrong = _FIXED & extra.keys()
        if wrong:
            raise SceneError(f"The program decides about {min(wrong)}, so it cannot be given.")
        self._message = {"type": "SCENE_SPAWN", "storyline_id": storyline_id, **extra}
        self._title = title
        accept({**self._message, "title": title, "hypothesis": self._message.get("hypothesis") or "-"})
        self.scene: Optional[SceneSpawn] = None
        self.problems: list[str] = []
        self.session: Optional[Session] = None
        self._provider = provider
        self._sent: dict[str, str] = {}
        self._checked: dict[str, tuple[str, Optional[str]]] = {}
        self._head: dict[str, str] = {}

    @property
    def work(self) -> int:
        return self.session.work if self.session else 0

    def update(self, program: ParseResult, done: bool) -> list[dict[str, Any]]:
        if self.session is None:
            self.session = Session(program, self._provider)
        else:
            self.session.update(program)
        if done:
            self.session.start()
        said: list[str] = []
        root = _as_scene(self.session.tree(), said)
        messages = [] if root is None else self._messages(root, done, said)
        if done:
            self.problems = _tell(self.session, said, bool(self.scene and self.scene.windows))
        return messages

    def again(self, names: tuple[str, ...]) -> list[dict[str, Any]]:
        if self.session is None or self.scene is None:
            return []
        self.session.refresh(*names)
        said: list[str] = []
        root = _as_scene(self.session.tree(), said)
        if root is None:
            return []
        messages = []
        for group in _groups(list(self._windows(root.props.get("windows"), _Names(), True, said))):
            self._send({**self._head, "windows": group}, messages)
        return messages

    def _messages(self, root: Element, done: bool, said: list[str]) -> list[dict[str, Any]]:
        names = _Names()
        windows = list(self._windows(root.props.get("windows"), names, done, said))
        head = {**self._head, **self._new_head(root, said)}
        messages: list[dict[str, Any]] = []
        for group in _groups(windows):
            self._send({**head, "windows": group}, messages)
        if head != self._head and not messages and (self.scene or head.get("hypothesis")):
            self._send(dict(head), messages)
        self._head = head
        if self.scene is None:
            return messages
        links = self._links(root.props.get("links"), names, done, said)
        beats = self._beats(root.props.get("beats"), names, said) if done else []
        more: dict[str, Any] = {"links": links} if links else {}
        if beats:
            more["briefing"] = {"beats": beats}
        if more and messages:
            # Tried on the storyline as it is now, so they fit into the last message as well.
            last = {**messages.pop(), **more}
            self.scene = accept({**self._message, **head, **more}, onto=self.scene).message
            messages.append(last)
        elif more:
            self._send({**head, **more}, messages)
        return messages

    def _send(self, fields: dict[str, Any], messages: list[dict[str, Any]]) -> None:
        message = {**self._message, **fields}
        self.scene = accept(message, onto=self.scene).message
        messages.append(message)

    def _new_head(self, root: Element, said: list[str]) -> dict[str, str]:
        """The title and the hypothesis, on one line each and no longer than they may be."""
        head = {}
        for name, limit, given in (("title", 160, self._title), ("hypothesis", 240, "")):
            text = _one_line(root.props.get(name)) or given
            if len(text) > limit:
                said.append(f"The {name} is longer than {limit} characters and was cut.")
            if text:
                head[name] = text[:limit]
        return head

    # -- windows ------------------------------------------------------------------------------

    def _windows(self, listed: Any, names: "_Names", done: bool, said: list[str]) -> Iterator[dict[str, Any]]:
        """The windows that are new or have changed, in the order of the program.

        A new one waits for those before it, unless they can no longer become valid: so a scene
        is always in the order the model gave it, however its parts arrive.
        """
        waiting = False
        shown = len(self.scene.windows) if self.scene else 0
        for item in listed if isinstance(listed, list) else []:
            if isinstance(item, Gap):
                waiting = waiting or item.unfinished and not done
                continue
            try:
                window = self._window(item, names, said)
                if window["id"] in names.known:
                    raise _Bad(f'Two windows are both called "{window["id"]}". Only the first is shown.')
                text = self._check(window)
            except _Bad as problem:
                said.append(str(problem))
                waiting = waiting or isinstance(item, Element) and item.unfinished and not done
                continue
            sent = self._sent.get(window["id"])
            if sent is None:
                if shown >= MAX_WINDOWS:
                    said.append(f'A scene holds at most {MAX_WINDOWS} windows, so "{window["id"]}" is not shown.')
                    continue
                if waiting:
                    continue
                shown += 1
            names.known.add(window["id"])
            if sent != text:
                self._sent[window["id"]] = text
                yield window

    def _window(self, item: Any, names: "_Names", said: list[str]) -> dict[str, Any]:
        if not isinstance(item, Element) or item.type != "Window":
            raise _Bad(f"The windows of a Scene are Window components, not {_kind(item)}.")
        raw = item.props.get("id")
        if not isinstance(raw, str) or not raw.strip():
            raise _Bad(f'The window "{short(item.statement_id or item.props.get("title") or "?")}" has no id.')
        known = names.window(raw)
        window: dict[str, Any] = {"id": known}
        if item.statement_id:
            names.aliases.setdefault(item.statement_id, known)
        body = item.props.get("body")
        if not isinstance(body, Element) or body.type not in BODIES:
            raise _Bad(f'Window "{known}": its body is {_kind(body)}, which cannot fill a window.')
        writer = _Writer(names.inside(known), known, said)
        for name in ("title", "slot", "severity"):
            if item.props.get(name) is not None:
                window[name] = writer.value(item.props[name], {})
        try:
            return {**window, "component": BODIES[body.type], "payload": writer.element(body)}
        except TooMuch as problem:
            raise _Bad(f'Window "{known}": {problem}') from None

    def _check(self, window: dict[str, Any]) -> str:
        """The window as text, if the contract takes it. Raises _Bad with its reason otherwise."""
        text = json.dumps(window, sort_keys=True)
        before = self._checked.get(window["id"])
        if before is None or before[0] != text:
            problem = None
            try:
                accept({"type": "SCENE_SPAWN", "storyline_id": "check", "windows": [window]})
            except SceneError as error:
                problem = re.sub(r"^windows\.0\.?", f'Window "{window["id"]}": ', str(error))
            before = self._checked[window["id"]] = (text, problem)
        if before[1]:
            raise _Bad(before[1])
        return text

    # -- links and beats ----------------------------------------------------------------------

    def _links(self, listed: Any, names: "_Names", done: bool, said: list[str]) -> list[dict[str, Any]]:
        """The links that are not in the storyline yet, in order, as far as their ends exist."""
        open_links = {json.dumps(link.model_dump(), sort_keys=True) for link in self.scene.links}
        keys = {window.id: set(window_keys(window)) for window in self.scene.windows}
        fresh: list[dict[str, Any]] = []
        for item in listed if isinstance(listed, list) else []:
            if not done and (isinstance(item, Gap) or isinstance(item, Element) and item.unfinished):
                # A link cannot be changed once it is sent, so it waits until it is whole.
                break
            if isinstance(item, Gap):
                continue
            try:
                link = self._try("links", _link(item, names, keys), keys)
            except _Bad as problem:
                if not done:
                    break
                said.append(str(problem))
                continue
            if json.dumps(link, sort_keys=True) in open_links:
                continue
            if len(open_links) >= MAX_LINKS:
                said.append(f"A storyline holds at most {MAX_LINKS} links. The rest is left out.")
                break
            open_links.add(json.dumps(link, sort_keys=True))
            fresh.append(link)
        return fresh

    def _beats(self, listed: Any, names: "_Names", said: list[str]) -> list[dict[str, Any]]:
        keys = {window.id: set(window_keys(window)) for window in self.scene.windows}
        beats: list[dict[str, Any]] = []
        for item in listed if isinstance(listed, list) else []:
            if isinstance(item, Gap):
                continue
            try:
                if not isinstance(item, Element) or item.type != "Beat":
                    raise _Bad(f"The beats of a Scene are Beat components, not {_kind(item)}.")
                if len(beats) == MAX_BEATS:
                    raise _Bad(f"A scene holds at most {MAX_BEATS} beats. The rest is left out.")
                beat = {"id": f"b{len(beats) + 1}", "say": _one_line(item.props.get("say"))}
                window, key = item.props.get("window"), item.props.get("focus_key")
                if window is not None:
                    beat["window"] = names.find(window)
                    if beat["window"] not in keys:
                        said.append(f'A beat points at the window "{short(window)}", which is not there.')
                        del beat["window"]
                    elif key is not None:
                        beat["focus_key"] = names.key(beat["window"], key, keys)
                        if beat["focus_key"] not in keys[beat["window"]] | {"*"}:
                            said.append(f'A beat points at "{short(key)}" in "{beat["window"]}", which is not there.')
                            del beat["focus_key"]
                beats.append(self._try("beats", beat, keys))
            except _Bad as problem:
                if str(problem) not in said:
                    said.append(str(problem))
        return beats

    def _try(self, kind: str, item: dict[str, Any], keys: Mapping[str, Any]) -> dict[str, Any]:
        """One link or beat, if the contract takes it."""
        message = {**self._message, **({"links": [item]} if kind == "links" else {"briefing": {"beats": [item]}})}
        try:
            taken = accept({**message, "hypothesis": "-"}, onto=self.scene.model_copy(update={"links": [], "briefing": None}))
        except SceneError as error:
            raise _Bad(f"A {kind[:-1]} is not valid: {re.sub(r'^(briefing[.])?(links|beats)[.]0[.]?', '', str(error))}") from None
        if taken.dropped:
            raise _Bad(taken.dropped[0])
        return item


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _one_line(text: Any) -> str:
    return " ".join(_CONTROL.sub(" ", text).split()) if isinstance(text, str) else ""


def _link(item: Any, names: "_Names", keys: Mapping[str, set[str]]) -> dict[str, Any]:
    if not isinstance(item, Element) or item.type != "Link":
        raise _Bad(f"The links of a Scene are Link components, not {_kind(item)}.")
    link = dict(item.props)
    for end in ("from", "to"):
        window = names.find(link.get(f"{end}_window"))
        link[f"{end}_window"] = window
        link[f"{end}_key"] = names.key(window, link.get(f"{end}_key"), keys)
    if link.get("relation") is None:
        link["relation"] = "CORRELATED"
    return link


def _as_scene(root: Optional[Element], said: list[str]) -> Optional[Element]:
    """The program's root as a Scene. A single Window is a scene of one."""
    if root is None or root.type == "Scene":
        return root
    if root.type == "Window":
        return Element("Scene", {"title": root.props.get("title"), "windows": [root]}, root.statement_id, root.unfinished)
    said.append(f"root has to be a Scene, not {_kind(root)}.")
    return None


def _groups(windows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The windows for one message, or for several when images make them too large for one."""
    groups: list[list[dict[str, Any]]] = []
    room = 0
    for window in windows:
        size = _size(window)
        if not groups or size > room:
            groups.append([])
            room = _ROOM
        groups[-1].append(window)
        room -= size
    return groups


def _size(message: dict[str, Any]) -> int:
    return len(json.dumps(message))


def _kind(value: Any) -> str:
    """What something is, in the middle of a sentence."""
    if isinstance(value, Element):
        return f"a {value.type}"
    if value is None:
        return "empty"
    return "a list" if isinstance(value, list) else "a plain object" if isinstance(value, dict) else "a plain value"


def _tell(session: Session, said: list[str], shown: bool) -> list[str]:
    """Every problem as one sentence, what the language found first, none of them twice."""
    program = session.program
    all_said = [error.sentence() for error in session.errors]
    all_said += [f'"{short(name)}" is used but never defined.' for name in program.unresolved if name]
    all_said += [f'"{short(name)}" is defined but nothing leads to it from root.' for name in program.orphans]
    all_said += said
    if not shown and not all_said:
        all_said.append("The scene has no windows.")
    told = list(dict.fromkeys(short(one, 400) for one in all_said))
    if len(told) > MAX_PROBLEMS:
        told[MAX_PROBLEMS:] = [f"... and {len(told) - MAX_PROBLEMS} more."]
    return told


# -- names ------------------------------------------------------------------------------------


class _Ids:
    """Turns the ids a model wrote into ids the contract takes, always the same one for the same
    text, and never the same one for two texts."""

    def __init__(self) -> None:
        self._given: dict[str, str] = {}
        self._used: set[str] = set()

    def of(self, raw: str) -> str:
        if raw not in self._given:
            base = raw if _ID.fullmatch(raw) else _NOT_ID.sub("-", raw[:200]).strip("-._:")[:64] or "id"
            found, count = base, 1
            while found in self._used:
                count += 1
                found = f"{base[:60 - len(str(count))]}-{count}"
            self._given[raw] = found
            self._used.add(found)
        return self._given[raw]

    def find(self, raw: str) -> Optional[str]:
        return self._given.get(raw)


class _Names:
    """The ids of one scene. A link or a beat may name a window by its id or by the name of its
    statement, and an element by its key or by the id it was written with."""

    def __init__(self) -> None:
        self.known: set[str] = set()
        self.aliases: dict[str, str] = {}
        self._windows = _Ids()
        self._inside: dict[str, _Ids] = {}

    def window(self, raw: str) -> str:
        return self._windows.of(raw)

    def inside(self, window: str) -> _Ids:
        return self._inside.setdefault(window, _Ids())

    def find(self, raw: Any) -> Any:
        if not isinstance(raw, str):
            return raw
        return self._windows.find(raw) or self.aliases.get(raw, raw)

    def key(self, window: Any, raw: Any, keys: Mapping[str, set[str]]) -> Any:
        if is_number(raw):
            raw = number_text(raw)
        if not isinstance(raw, str) or not isinstance(window, str) or raw in keys.get(window, ()):
            return raw
        return self.inside(window).find(raw) or raw


# -- payloads ---------------------------------------------------------------------------------


def _id_fields() -> dict[str, frozenset[str]]:
    """The fields that hold an id, by component, read off the contract's own patterns."""
    wanted = SceneSpawn.model_json_schema()["properties"]["storyline_id"]["pattern"]
    return {name: frozenset(field for field, body in LIBRARY.spec["schema"]["$defs"][name]["properties"].items()
                            if body.get("pattern") == wanted) for name in MODELS}


_ID_FIELDS = _id_fields()
_PARAMS = {name: {param.name: param for param in LIBRARY.components[name]} for name in MODELS}


class _Writer:
    """Turns the components inside one window into the plain JSON of its payload."""

    def __init__(self, ids: _Ids, window: str, said: list[str]) -> None:
        self._ids = ids
        self._window = window
        self._said = said
        self._values = MAX_NODES
        self._room = _ROOM

    def element(self, element: Element) -> dict[str, Any]:
        """A component as the object its model takes. What was left out or is null is not in it,
        except for a field that has to be there."""
        out = {}
        params = _PARAMS[element.type]
        for name, value in element.props.items():
            value = self.value(value, params[name].schema)
            if isinstance(value, str) and name in _ID_FIELDS[element.type]:
                value = self._ids.of(value)
            if value is not None or params[name].required:
                out[name] = value
        return out

    def value(self, value: Any, schema: Any) -> Any:
        self._values -= 1
        self._room -= len(value) if isinstance(value, str) else 8
        if self._values < 0 or self._room < 0:
            raise TooMuch("it holds more than one message can carry.")
        if value is None or isinstance(value, (bool, str)):
            return value
        if is_number(value):
            return value if abs(value) < float("inf") else None
        if isinstance(value, list):
            items = schema.get("items", {}) if isinstance(schema, dict) else {}
            return [self.value(item, items) for item in value if not isinstance(item, Gap) and self._fits(item, items)]
        if isinstance(value, dict):
            return {str(key): self.value(item, {}) for key, item in value.items()}
        return self.element(value) if isinstance(value, Element) and self._fits(value, schema) else None

    def _fits(self, value: Any, schema: Any) -> bool:
        """Whether a component is of a kind that goes here. Anything but a component does."""
        if not isinstance(value, Element):
            return True
        options = schema.get("anyOf", [schema]) if isinstance(schema, dict) else []
        wanted = [name for name in map(ref_name, options) if name]
        if value.type in wanted and value.type in MODELS:
            return True
        self._said.append(f'Window "{self._window}": {_kind(value)} was left out where '
                          f"{' or '.join(wanted) if wanted else 'plain data'} belongs.")
        return False
