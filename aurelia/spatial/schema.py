"""Scene v1: the typed messages a provider and the HUD exchange about a storyline.

The JSON Schemas in ``wire/scene/v1/schemas`` are the contract; these models are the same contract
for Python, and ``accept`` adds the rules a schema cannot state (unique ids, traces as long as
their axis, links that point somewhere). Every message is data. Nothing in one is run, loaded
from an address, or allowed to say how it is drawn.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

PROTOCOL = "aurelia.scene/1"
#: The largest frame either side sends or reads. An embedded image is the only large part.
MAX_MESSAGE_BYTES = 4 * 1024 * 1024
WHOLE_WINDOW = "*"

_PRINTABLE = r"^[^\u0000-\u001f\u007f]+$"
_PRINTABLE_OR_EMPTY = r"^[^\u0000-\u001f\u007f]*$"

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]
Key = Annotated[str, StringConstraints(min_length=1, max_length=96, pattern=_PRINTABLE)]
Line = Annotated[str, StringConstraints(max_length=160, pattern=_PRINTABLE_OR_EMPTY)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=160, pattern=_PRINTABLE)]
Unit = Annotated[str, StringConstraints(max_length=12, pattern=_PRINTABLE_OR_EMPTY)]
Severity = Literal["neutral", "info", "warning", "critical"]
Cell = Union[Annotated[str, StringConstraints(max_length=160, pattern=_PRINTABLE_OR_EMPTY)], int, float, None]
Number = Union[int, float]

ComponentType = Literal[
    "chart_diff", "split_diff", "entity_card", "timeline", "map_pin", "image_canvas", "action_deck",
    # The cards: one component for each kind of card Consilium's AIs can draw (see cards.py).
    "chart", "table", "stats", "steps", "kanban", "tree", "matrix", "poll", "form", "diff", "approval", "schedule",
]
Slot = Literal["primary_left", "secondary_right", "bottom_strip", "float_anchor"]
Phase = Literal["TRIAGE", "CHAIN", "COMPARE"]


class _Model(BaseModel):
    # Unknown fields are refused, as the Wire Bus contracts do: a field this version does not
    # define is negotiated in a new version, never guessed at.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


# ---------------------------------------------------------------------------------------------
# Component payloads.


class Trace(_Model):
    label: Label
    values: list[Optional[Number]] = Field(min_length=2, max_length=240)
    style: Optional[Literal["solid", "ghost", "dashed"]] = None


class ChartDiff(_Model):
    x_axis: list[Key] = Field(min_length=2, max_length=240)
    unit: Unit = ""
    baseline: Trace
    current: Trace
    threshold: Optional[Number] = None


class SplitRow(_Model):
    key: Key
    label: Label
    left: Cell = None
    right: Cell = None
    change: Optional[Literal["same", "changed", "added", "removed"]] = None


class SplitDiff(_Model):
    left_label: Label
    right_label: Label
    unit: Unit = ""
    rows: list[SplitRow] = Field(min_length=1, max_length=60)


class EntityField(_Model):
    key: Key
    label: Label
    value: Cell


class EntityCard(_Model):
    kind: Literal["contact", "cve", "ticker", "file", "host", "service", "commit", "generic"]
    name: Label
    subtitle: Line = ""
    fields: list[EntityField] = Field(default_factory=list, max_length=24)
    tags: list[Annotated[str, StringConstraints(min_length=1, max_length=32, pattern=_PRINTABLE)]] = Field(
        default_factory=list, max_length=8
    )


class TimelineEvent(_Model):
    id: Key
    ts: Annotated[str, StringConstraints(min_length=1, max_length=40, pattern=_PRINTABLE)]
    label: Label
    entity_ref: Optional[Key] = None
    severity: Optional[Severity] = None


class Timeline(_Model):
    events: list[TimelineEvent] = Field(min_length=1, max_length=60)


class Pin(_Model):
    id: Key
    label: Label
    lat: Number = Field(ge=-90, le=90)
    lon: Number = Field(ge=-180, le=180)
    radius_km: Optional[Number] = Field(default=None, gt=0, le=20000)
    severity: Optional[Severity] = None


class Route(_Model):
    from_pin: Key
    to_pin: Key
    label: Annotated[str, StringConstraints(max_length=40, pattern=_PRINTABLE_OR_EMPTY)] = ""


class MapPin(_Model):
    region: Line = ""
    pins: list[Pin] = Field(min_length=1, max_length=40)
    #: Lines between pins, drawn the shortest way over the globe.
    routes: list[Route] = Field(default_factory=list, max_length=40)

    def rules(self) -> Optional[str]:
        known = {pin.id for pin in self.pins}
        for route in self.routes:
            if route.from_pin == route.to_pin or not {route.from_pin, route.to_pin} <= known:
                return f"a route from \"{route.from_pin}\" to \"{route.to_pin}\" needs two pins of this map."
        return None


class Region(_Model):
    id: Key
    label: Label
    x: Number = Field(ge=0, le=1)
    y: Number = Field(ge=0, le=1)
    w: Number = Field(gt=0, le=1)
    h: Number = Field(gt=0, le=1)
    severity: Optional[Severity] = None


class ImageCanvas(_Model):
    image: Optional[
        Annotated[
            str,
            StringConstraints(
                max_length=2_800_000, pattern=r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$"
            ),
        ]
    ] = None
    alt: Label
    caption: Line = ""
    regions: list[Region] = Field(default_factory=list, max_length=24)


class Action(_Model):
    id: Id
    label: Annotated[str, StringConstraints(min_length=1, max_length=48, pattern=_PRINTABLE)]
    style: Optional[Literal["default", "primary", "danger"]] = None


class ActionDeck(_Model):
    prompt: Line = ""
    actions: list[Action] = Field(min_length=1, max_length=6)


# ---------------------------------------------------------------------------------------------
# The cards. Each payload is the ``data`` of the Consilium card of the same kind, written the way
# an AI writes it there: the same field names, the same words, the same limits. What differs is
# that nothing is tidied here. A card that breaks a limit is refused, not cut to fit.

#: Text that may run over several lines (a command, its output, the two sides of a change).
#: A line break and a tab are kept; every other control character refuses the message.
_BLOCK = r"^[^\u0000-\u0008\u000b-\u001f\u007f]*$"
#: A card's numbers are finite and small enough to draw. Consilium only asks that they are finite.
MAX_NUMBER = 10 ** 18
Num = Union[
    Annotated[int, Field(ge=-MAX_NUMBER, le=MAX_NUMBER)],
    Annotated[float, Field(ge=-MAX_NUMBER, le=MAX_NUMBER, allow_inf_nan=False)],
]


def _words(limit: int, least: int = 0) -> Any:
    """One line of plain text of at most ``limit`` characters; ``least=1`` means it must say something."""
    return Annotated[str, StringConstraints(min_length=least, max_length=limit, pattern=_PRINTABLE if least else _PRINTABLE_OR_EMPTY)]


def _block(limit: int) -> Any:
    return Annotated[str, StringConstraints(max_length=limit, pattern=_BLOCK)]


Name40, Name60 = _words(40, 1), _words(60, 1)
Label120, Label240, Label300 = _words(120, 1), _words(240, 1), _words(300, 1)
Line30, Line40, Line60, Line80, Line120, Line200, Line240, Line300, Line400 = (
    _words(30), _words(40), _words(60), _words(80), _words(120), _words(200), _words(240), _words(300), _words(400))
NodeStatus = Literal["queued", "running", "paused", "blocked", "failed", "done"]


class ChartSeries(_Model):
    name: Name40
    #: With ``categories``: one value for each, ``null`` for a gap.
    values: Optional[list[Optional[Num]]] = Field(default=None, min_length=1, max_length=500)
    #: Without ``categories``: ``[x, y]`` pairs.
    points: Optional[list[Annotated[list[Num], Field(min_length=2, max_length=2)]]] = Field(default=None, min_length=1, max_length=500)


class Chart(_Model):
    kind: Literal["line", "area", "bar", "scatter"]
    categories: Optional[list[Line40]] = Field(default=None, min_length=1, max_length=500)
    series: list[ChartSeries] = Field(min_length=1, max_length=8)
    x_label: Line60 = ""
    y_label: Line60 = ""
    unit: Unit = ""

    def rules(self) -> Optional[str]:
        if self.kind == "bar" and self.categories is None:
            return "a bar chart needs categories."
        for series in self.series:
            if self.categories is not None:
                if series.points is not None or series.values is None or len(series.values) != len(self.categories):
                    return f"series \"{series.name}\" needs one value for each of the {len(self.categories)} categories, in `values`."
                if all(value is None for value in series.values):
                    return f"series \"{series.name}\" has no values."
            elif series.values is not None or series.points is None:
                return f"series \"{series.name}\" needs `points`, each [x, y], since the chart has no categories."
        return None


TableCell = Union[Line200, Num]


class Table(_Model):
    columns: list[Name60] = Field(min_length=1, max_length=12)
    rows: list[Annotated[list[TableCell], Field(min_length=1, max_length=12)]] = Field(max_length=300)
    caption: Line240 = ""
    #: A key for each row, in order. Without it a row's key is its first cell.
    row_keys: Optional[list[Key]] = Field(default=None, max_length=300)

    def rules(self) -> Optional[str]:
        if any(len(row) != len(self.columns) for row in self.rows):
            return f"each row needs one cell for each of the {len(self.columns)} columns."
        if self.row_keys is not None and len(self.row_keys) != len(self.rows):
            return f"`row_keys` needs one key for each of the {len(self.rows)} rows."
        return None


class Stat(_Model):
    label: Name60
    value: Union[_words(200, 1), Num]
    unit: Unit = ""
    percent: Optional[Union[Annotated[int, Field(ge=0, le=100)], Annotated[float, Field(ge=0, le=100)]]] = None
    state: Literal["ok", "warn", "bad", "none"] = "none"
    note: Line120 = ""


class Stats(_Model):
    items: list[Stat] = Field(min_length=1, max_length=24)


class Step(_Model):
    id: Id
    title: Label
    state: Literal["done", "doing", "todo", "failed", "skipped"] = "todo"
    #: What ran and what it printed, as text to read. Nothing here is run.
    command: _block(2000) = ""
    output: _block(4000) = ""
    seconds: Optional[Num] = None


class Steps(_Model):
    steps: list[Step] = Field(min_length=1, max_length=60)


class BoardCard(_Model):
    id: Id
    title: Label
    owner: Line60 = ""
    note: Line200 = ""
    tag: Line30 = ""


class BoardColumn(_Model):
    id: Id
    title: Name60
    cards: list[BoardCard] = Field(default_factory=list, max_length=120)


class Kanban(_Model):
    columns: list[BoardColumn] = Field(min_length=1, max_length=8)

    def rules(self) -> Optional[str]:
        names = [column.id for column in self.columns]
        if len(set(names)) != len(names):
            return "two columns share an id."
        if sum(len(column.cards) for column in self.columns) > 120:
            return "a board holds at most 120 cards."
        return None


class TreeNode(_Model):
    id: Id
    label: Label
    parent: Optional[Id] = None
    owner: Line60 = ""
    status: NodeStatus = "queued"
    note: Line240 = ""


class Tree(_Model):
    nodes: list[TreeNode] = Field(min_length=1, max_length=200)

    def rules(self) -> Optional[str]:
        parent = {node.id: node.parent for node in self.nodes}
        for node in self.nodes:
            if node.parent is not None and node.parent not in parent:
                return f"node \"{node.id}\" names a parent that is not in the tree."
            walked, at = {node.id}, node.parent
            while at is not None:
                if at in walked:
                    return f"node \"{node.id}\" is inside a loop of parents."
                walked.add(at)
                at = parent[at]
        return None

    def ordered(self) -> list[tuple[TreeNode, int]]:
        """Every node with its depth, each parent followed by its children, as the tree is read."""
        out: list[tuple[TreeNode, int]] = []
        children: dict[Optional[str], list[TreeNode]] = {}
        for node in self.nodes:
            children.setdefault(node.parent, []).append(node)
        stack = [(node, 0) for node in reversed(children.get(None, []))]
        while stack:
            node, depth = stack.pop()
            out.append((node, depth))
            stack.extend((child, depth + 1) for child in reversed(children.get(node.id, [])))
        return out


CellState = Literal["pass", "fail", "warn", "skip", "running", "none"]


class MatrixCell(_Model):
    state: CellState
    text: Line80 = ""


class MatrixRow(_Model):
    label: Label120
    #: A cell is its state as a word, or ``{"state", "text"}`` to say a little more.
    cells: list[Union[CellState, MatrixCell]] = Field(min_length=1, max_length=16)


class Matrix(_Model):
    columns: list[Name60] = Field(min_length=1, max_length=16)
    rows: list[MatrixRow] = Field(min_length=1, max_length=100)

    def rules(self) -> Optional[str]:
        if any(len(row.cells) != len(self.columns) for row in self.rows):
            return f"each row needs one cell for each of the {len(self.columns)} columns."
        return None


class PollOption(_Model):
    id: Id
    label: Label
    note: Line200 = ""


class Poll(_Model):
    question: Label300
    multiple: bool = False
    options: list[PollOption] = Field(min_length=1, max_length=12)


#: Consilium's own rule, word for word (``SECRET`` in its genui.mjs): what a person types into a
#: form is reported to the app that asked as ordinary text, which is no place for a secret.
SECRET_FIELD = re.compile(r"pass(word|phrase|code)|secret|api[ _-]?key|token|credential|\bpin\b|ssn|card number", re.IGNORECASE | re.ASCII)


class FormField(_Model):
    id: Id
    label: Label120
    kind: Literal["text", "textarea", "number", "select", "checkbox"] = "text"
    options: list[Name60] = Field(default_factory=list, max_length=30)
    #: What the field starts with: text, a number, or true or false for a checkbox.
    value: Optional[Union[bool, Num, _block(2000)]] = None
    placeholder: Line120 = ""
    required: bool = False

    def problem(self) -> Optional[str]:
        if SECRET_FIELD.search(f"{self.id} {self.label}"):
            return "a form must not ask for a password, key or other secret."
        value = self.value
        if self.kind == "select":
            if len(self.options) < 2:
                return f"field \"{self.id}\" needs 2 to 30 options."
            if value is not None and value not in self.options:
                return f"field \"{self.id}\" starts with a value that is not one of its options."
            return None
        if self.options:
            return f"field \"{self.id}\" has options, which only a select takes."
        if value is None:
            return None
        if self.kind == "checkbox":
            return None if isinstance(value, bool) else f"field \"{self.id}\" is a checkbox, so its value is true or false."
        if self.kind == "number":
            ok = value == "" or (isinstance(value, (int, float)) and not isinstance(value, bool))
            return None if ok else f"field \"{self.id}\" is a number, so its value is a number."
        if not isinstance(value, str):
            return f"field \"{self.id}\" needs its value as text."
        if self.kind == "text" and (len(value) > 300 or "\n" in value or "\t" in value):
            return f"field \"{self.id}\" is one line of text, so its value is one line of at most 300 characters."
        return None


class Form(_Model):
    intro: Line300 = ""
    #: What the button says: "Send" when left out.
    submit_label: Line40 = ""
    fields: list[FormField] = Field(min_length=1, max_length=16)

    def rules(self) -> Optional[str]:
        return next((problem for problem in (item.problem() for item in self.fields) if problem), None)


class Change(_Model):
    id: Id
    heading: Line120 = ""
    before: _block(8000) = ""
    after: _block(8000) = ""
    note: Line240 = ""


class Diff(_Model):
    subject: Line = ""
    changes: list[Change] = Field(min_length=1, max_length=40)

    def rules(self) -> Optional[str]:
        empty = next((change for change in self.changes if not change.before and not change.after), None)
        return f"change \"{empty.id}\" has neither a before nor an after." if empty else None


#: The three answers an approval card offers. They are fixed, so a provider cannot word a choice.
APPROVAL_CHOICES = ("approve_once", "approve_session", "reject")


class Approval(_Model):
    action: Label300
    risk: Literal["low", "medium", "high"]
    #: What the provider says it would run, shown as text. The HUD runs nothing.
    command: _block(4000) = ""
    details: list[Label240] = Field(default_factory=list, max_length=8)
    blast_radius: Line400 = ""
    rollback: Line400 = ""


Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


def day(value: str) -> Optional[date]:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


class ScheduleItem(_Model):
    id: Id
    label: Label120
    start: Day
    #: The last day. The same day as ``start`` when left out.
    end: Optional[Day] = None
    owner: Line60 = ""
    status: NodeStatus = "queued"
    milestone: bool = False


class Schedule(_Model):
    items: list[ScheduleItem] = Field(min_length=1, max_length=60)

    def rules(self) -> Optional[str]:
        for item in self.items:
            first, last = day(item.start), day(item.end or item.start)
            if first is None or last is None or last < first:
                return f"item \"{item.id}\" needs start and end dates that are on the calendar, written YYYY-MM-DD, the end not before the start."
        return None


PAYLOADS: dict[str, type[_Model]] = {
    "chart_diff": ChartDiff,
    "split_diff": SplitDiff,
    "entity_card": EntityCard,
    "timeline": Timeline,
    "map_pin": MapPin,
    "image_canvas": ImageCanvas,
    "action_deck": ActionDeck,
    "chart": Chart,
    "table": Table,
    "stats": Stats,
    "steps": Steps,
    "kanban": Kanban,
    "tree": Tree,
    "matrix": Matrix,
    "poll": Poll,
    "form": Form,
    "diff": Diff,
    "approval": Approval,
    "schedule": Schedule,
}


# ---------------------------------------------------------------------------------------------
# Messages.


class WindowSpec(_Model):
    id: Id
    component: ComponentType
    title: Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=_PRINTABLE)]
    slot: Slot = "float_anchor"
    severity: Severity = "info"
    #: Which version of the window this is, when its provider counts them. An answer given in
    #: the window carries the number back, so it is tied to exactly what the person saw.
    version: Optional[int] = Field(default=None, ge=1, le=1_000_000)
    payload: dict[str, Any]

    def data(self) -> _Model:
        """The payload as its component's own model. ``accept`` has already checked it."""
        return PAYLOADS[self.component].model_validate(self.payload)


class WindowLink(_Model):
    from_window: Id
    from_key: Key
    to_window: Id
    to_key: Key
    relation: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,31}$")] = "CORRELATED"


class Anchor(_Model):
    mode: Literal["cursor_or_reticle", "cursor", "reticle", "screen", "edge_dock"]
    screen_coords: Optional[list[Number]] = Field(default=None, min_length=2, max_length=2)


class Beat(_Model):
    id: Id
    say: Annotated[str, StringConstraints(min_length=1, max_length=400, pattern=_PRINTABLE)]
    window: Optional[Id] = None
    focus_key: Optional[Key] = None
    hold_ms: Optional[int] = Field(default=None, ge=800, le=20000)


class Source(_Model):
    label: Label
    at: Optional[str] = None


class Briefing(_Model):
    headline: Line = ""
    voice: Literal["auto", "off"] = "auto"
    beats: list[Beat] = Field(default_factory=list, max_length=24)
    sources: list[Source] = Field(default_factory=list, max_length=8)


class SceneSpawn(_Model):
    type: Literal["SCENE_SPAWN"] = "SCENE_SPAWN"
    storyline_id: Id
    phase: Phase = "CHAIN"
    ttl_seconds: Optional[int] = Field(default=300, ge=5, le=86400)
    title: Line = ""
    hypothesis: Annotated[str, StringConstraints(max_length=240, pattern=_PRINTABLE_OR_EMPTY)] = ""
    anchor: Optional[Anchor] = None
    windows: list[WindowSpec] = Field(default_factory=list, max_length=12)
    links: list[WindowLink] = Field(default_factory=list, max_length=64)
    briefing: Optional[Briefing] = None
    #: Which app opened the storyline. The bus writes it; whatever a provider puts here is replaced.
    provider: Optional[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,63}$")]] = None

    def window(self, window_id: str) -> Optional[WindowSpec]:
        return next((window for window in self.windows if window.id == window_id), None)


class SyncFocus(_Model):
    type: Literal["SYNC_FOCUS"] = "SYNC_FOCUS"
    storyline_id: Id
    source_window: Id
    focus_key: Key
    active: bool = True
    lock: bool = False


class SceneResolve(_Model):
    type: Literal["SCENE_RESOLVE"] = "SCENE_RESOLVE"
    storyline_id: Id
    summary_badge: Line = ""
    collapse_mode: Literal["retract_to_pill", "dismiss"] = "retract_to_pill"
    resolved_by: Optional[Literal["agent", "user", "ttl"]] = None


#: What an answer may carry beside its name: a few named values, each one a word, a number, a yes
#: or no, a list of ids (the options voted for, the changes accepted) or one level of named
#: values (what was typed into each field of a form). It is data about a choice, never a command.
ActionScalar = Union[bool, Num, _block(2000)]
ActionValue = Union[
    ActionScalar,
    Annotated[list[Id], Field(max_length=64)],
    Annotated[dict[Id, ActionScalar], Field(max_length=32)],
]
#: The whole payload as compact JSON, counted the way Consilium counts its own action payloads.
MAX_ACTION_PAYLOAD_CHARS = 4000


def payload_chars(payload: dict[str, Any]) -> int:
    text = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return len(text.encode("utf-16-le")) // 2


class UserAction(_Model):
    type: Literal["USER_ACTION"] = "USER_ACTION"
    storyline_id: Id
    source_window: Id
    action_id: Id
    #: The window's ``version`` when the person answered, if it had one.
    version: Optional[int] = Field(default=None, ge=1, le=1_000_000)
    payload: Optional[dict[Id, ActionValue]] = Field(default=None, max_length=8)


class WindowClosed(_Model):
    type: Literal["WINDOW_CLOSED"] = "WINDOW_CLOSED"
    storyline_id: Id
    window_id: Id
    reason: Optional[Literal["user", "ttl", "resolved"]] = None


SceneMessage = Annotated[
    Union[SceneSpawn, SyncFocus, SceneResolve, UserAction, WindowClosed], Field(discriminator="type")
]
_MESSAGE = TypeAdapter(SceneMessage)

#: Which side may send which message. The bus refuses the rest.
PROVIDER_SENDS = frozenset({"SCENE_SPAWN", "SYNC_FOCUS", "SCENE_RESOLVE"})
HUD_SENDS = frozenset({"SYNC_FOCUS", "SCENE_RESOLVE", "USER_ACTION", "WINDOW_CLOSED"})


class SceneError(ValueError):
    """A message that is refused, with a sentence a person can read."""


@dataclass(frozen=True)
class Accepted:
    """A message that passed every rule, and what was dropped from it on the way."""

    message: Union[SceneSpawn, SyncFocus, SceneResolve, UserAction, WindowClosed]
    dropped: tuple[str, ...] = field(default_factory=tuple)

    def wire(self) -> dict[str, Any]:
        return to_wire(self.message)


def to_wire(message: BaseModel) -> dict[str, Any]:
    """The message as it travels: plain JSON types, absent options left out."""
    wire = message.model_dump(mode="json", exclude_none=True)
    if isinstance(message, SceneSpawn) and message.ttl_seconds is None:
        # No expiry is a statement, not an absence: left out, it would read as the default.
        wire["ttl_seconds"] = None
    return wire


def number_key(value: Union[int, float]) -> str:
    """A number as a key: written the way JavaScript's ``String()`` writes it (``2``, ``2.5``,
    ``1e-7``), so a provider in any language names a chart's point the same way."""
    if value == 0:
        return "0"
    if isinstance(value, int) and abs(value) <= 2 ** 53:
        return str(value)
    # The shortest digits that still say this number, then JavaScript's rules for where the point goes.
    sign, digits, exponent = Decimal(repr(float(value))).normalize().as_tuple()
    text = "".join(str(digit) for digit in digits)
    point = len(text) + exponent  # where the decimal point falls, counted from the first digit
    if len(text) <= point <= 21:
        body = text + "0" * (point - len(text))
    elif 0 < point <= 21:
        body = text[:point] + "." + text[point:]
    elif -6 < point <= 0:
        body = "0." + "0" * -point + text
    else:
        body = text[0] + ("." + text[1:] if len(text) > 1 else "") + f"e{'+' if point > 0 else '-'}{abs(point - 1)}"
    return ("-" if sign else "") + body


def label_keys(labels: list[Any]) -> list[Optional[str]]:
    """The key each label gives its element, where a key is read off what is shown (a chart's
    category, a table's first cell, a number's or a row's label) and is not an id of its own.

    A label that is empty, is ``*``, is longer than a key may be, or was already used names
    nothing: the first to carry a label keeps the key, and the rest can still be read, only
    not pointed at.
    """
    seen: set[str] = set()
    out: list[Optional[str]] = []
    for label in labels:
        key = number_key(label) if isinstance(label, (int, float)) else label
        if not key or key == WHOLE_WINDOW or len(key) > 96 or key in seen:
            out.append(None)
            continue
        seen.add(key)
        out.append(key)
    return out


def chart_keys(chart: Chart) -> list[str]:
    """A chart's keys: its categories, or without them every x a point sits at, smallest first."""
    if chart.categories is not None:
        return [key for key in label_keys(list(chart.categories)) if key is not None]
    return [number_key(x) for x in sorted({point[0] for series in chart.series for point in series.points or []})]


def table_keys(table: Table) -> list[Optional[str]]:
    """One entry for each row of a table: its key, or None for a row that has none."""
    if table.row_keys is not None:
        return list(table.row_keys)
    return label_keys([row[0] for row in table.rows])


def window_keys(window: WindowSpec) -> list[str]:
    """The elements of a window that a link, a focus or a beat can name, in display order."""
    data = window.data()
    if isinstance(data, Chart):
        return chart_keys(data)
    if isinstance(data, Table):
        return [key for key in table_keys(data) if key is not None]
    if isinstance(data, Stats):
        return [key for key in label_keys([item.label for item in data.items]) if key is not None]
    if isinstance(data, Steps):
        return [step.id for step in data.steps]
    if isinstance(data, Kanban):
        return [card.id for column in data.columns for card in column.cards]
    if isinstance(data, Tree):
        return [node.id for node, _depth in data.ordered()]
    if isinstance(data, Matrix):
        return [key for key in label_keys([row.label for row in data.rows]) if key is not None]
    if isinstance(data, Poll):
        return [option.id for option in data.options]
    if isinstance(data, Form):
        return [item.id for item in data.fields]
    if isinstance(data, Diff):
        return [change.id for change in data.changes]
    if isinstance(data, Approval):
        return list(APPROVAL_CHOICES)
    if isinstance(data, Schedule):
        return [item.id for item in data.items]
    if isinstance(data, ChartDiff):
        return list(data.x_axis)
    if isinstance(data, SplitDiff):
        return [row.key for row in data.rows]
    if isinstance(data, EntityCard):
        return [item.key for item in data.fields]
    if isinstance(data, Timeline):
        return [event.id for event in data.events]
    if isinstance(data, MapPin):
        return [pin.id for pin in data.pins]
    if isinstance(data, ImageCanvas):
        return [region.id for region in data.regions]
    if isinstance(data, ActionDeck):
        return [action.id for action in data.actions]
    return []


def _is_branch(part: Any) -> bool:
    """Whether a step in an error's path names one of the things a value may be (a number, a
    line of text, a list) and not a field. Fields are plain lower-case names."""
    return isinstance(part, str) and (part in ("int", "float", "bool", "str") or "[" in part or "-" in part or part[:1].isupper())


def _first_error(error: ValidationError) -> str:
    errors = error.errors(include_url=False, include_input=False)
    first = errors[0]
    message = first["msg"]
    branch = next((index for index, part in enumerate(first["loc"]) if _is_branch(part) and part not in PAYLOADS and not part.isupper()), None)
    if branch is not None:
        # A value that may be one of several things fails once for each of them. The one worth
        # reading is the one that is not simply "the wrong kind"; failing that, say just that.
        stem = first["loc"][:branch]
        told = next((one for one in errors if one["loc"][:branch] == stem and not one["type"].endswith("_type")
                     and one["type"] != "literal_error"), None)
        first = told or {"loc": stem, "msg": "this is not a kind of value that goes here"}
        message = first["msg"]
    where = ".".join(str(part) for part in first["loc"] if part not in PAYLOADS and not str(part).isupper() and not _is_branch(part))
    return f"{where}: {message}" if where else message


def _accept_spawn(scene: SceneSpawn) -> Accepted:
    keys: dict[str, set[str]] = {}
    for window in scene.windows:
        if window.id in keys:
            raise SceneError(f"Two windows are both called \"{window.id}\".")
        try:
            data = window.data()
        except ValidationError as error:
            raise SceneError(f"Window \"{window.id}\": {_first_error(error)}") from None
        if isinstance(data, ChartDiff):
            for trace in (data.baseline, data.current):
                if len(trace.values) != len(data.x_axis):
                    raise SceneError(
                        f"Window \"{window.id}\": trace \"{trace.label}\" needs one value for each of the "
                        f"{len(data.x_axis)} labels on its axis."
                    )
        problem = data.rules() if hasattr(data, "rules") else None
        if problem:
            raise SceneError(f"Window \"{window.id}\": {problem}")
        named = window_keys(window)
        if len(set(named)) != len(named):
            raise SceneError(f"Window \"{window.id}\" uses the same key twice.")
        if WHOLE_WINDOW in named:
            raise SceneError(f"Window \"{window.id}\" uses \"*\" as a key; that names the whole window.")
        keys[window.id] = set(named)
    if not scene.windows and not scene.hypothesis:
        raise SceneError("A scene needs at least one window, or a hypothesis to show while it is being built.")

    def has(window_id: Optional[str], key: Optional[str]) -> bool:
        return window_id in keys and (key == WHOLE_WINDOW or key in keys[window_id])

    dropped: list[str] = []
    links = []
    for link in scene.links:
        if link.from_window == link.to_window:
            dropped.append(f"A link inside the one window \"{link.from_window}\".")
        elif not has(link.from_window, link.from_key):
            dropped.append(f"A link from \"{link.from_key}\" in \"{link.from_window}\", which is not there.")
        elif not has(link.to_window, link.to_key):
            dropped.append(f"A link to \"{link.to_key}\" in \"{link.to_window}\", which is not there.")
        else:
            links.append(link)

    briefing = scene.briefing
    if briefing:
        beat_ids = [beat.id for beat in briefing.beats]
        if len(set(beat_ids)) != len(beat_ids):
            raise SceneError("Two beats of the briefing share an id.")
        beats = []
        for beat in briefing.beats:
            if beat.window is not None and beat.window not in keys:
                dropped.append(f"Beat \"{beat.id}\" pointed at the window \"{beat.window}\", which is not there.")
                beat = beat.model_copy(update={"window": None, "focus_key": None})
            elif beat.focus_key is not None and not has(beat.window, beat.focus_key):
                dropped.append(f"Beat \"{beat.id}\" pointed at \"{beat.focus_key}\", which is not there.")
                beat = beat.model_copy(update={"focus_key": None})
            beats.append(beat)
        briefing = briefing.model_copy(update={"beats": beats})
    return Accepted(scene.model_copy(update={"links": links, "briefing": briefing}), tuple(dropped))


def merge_spawn(open_scene: SceneSpawn, update: SceneSpawn) -> SceneSpawn:
    """A second SCENE_SPAWN for a storyline that is already open adds to it.

    A window with a known id is replaced where it stands and a new one is added after the rest;
    links are added; the phase, the expiry and any new title, hypothesis, anchor or briefing take
    over. That is how a storyline goes from a hypothesis to a chain of windows to a comparison
    without closing what the person is already reading.
    """
    replaced: dict[str, WindowSpec] = {}
    for window in update.windows:
        # Checked here because replacing by id would otherwise quietly keep only the last one.
        if window.id in replaced:
            raise SceneError(f"Two windows are both called \"{window.id}\".")
        replaced[window.id] = window
    windows = [replaced.pop(window.id, window) for window in open_scene.windows] + list(replaced.values())
    if len(windows) > 12:
        raise SceneError("A storyline holds at most 12 windows.")
    links = list(open_scene.links)
    links += [link for link in update.links if link not in links]
    return update.model_copy(update={
        "title": update.title or open_scene.title,
        "hypothesis": update.hypothesis or open_scene.hypothesis,
        "anchor": update.anchor or open_scene.anchor,
        "windows": windows,
        "links": links[-64:],
        "briefing": update.briefing or open_scene.briefing,
        "provider": update.provider or open_scene.provider,
    })


def accept(raw: Any, onto: Optional[SceneSpawn] = None) -> Accepted:
    """Checks one message. Raises ``SceneError`` when it is refused.

    ``raw`` is the decoded JSON object, or its text. What comes back holds only what the contract
    defines; a link or a beat that points at nothing is dropped and listed, and the rest is kept.
    ``onto`` is the storyline as it stands when a SCENE_SPAWN continues one: the result is then
    the whole storyline, so a new link may point at a window that was opened earlier.
    """
    if isinstance(raw, (str, bytes, bytearray)):
        if len(raw) > MAX_MESSAGE_BYTES:
            raise SceneError("The message is larger than 4 MiB.")
        try:
            raw = json.loads(raw)
        except ValueError:
            raise SceneError("The message is not valid JSON.") from None
    if not isinstance(raw, dict):
        raise SceneError("The message is not one JSON object.")
    try:
        message = _MESSAGE.validate_python(raw)
    except ValidationError as error:
        raise SceneError(_first_error(error)) from None
    if isinstance(message, SceneSpawn):
        if onto is not None and onto.storyline_id == message.storyline_id:
            message = merge_spawn(onto, message)
        return _accept_spawn(message)
    if isinstance(message, UserAction) and message.payload is not None:
        if payload_chars(message.model_dump(mode="json")["payload"]) > MAX_ACTION_PAYLOAD_CHARS:
            raise SceneError(f"An action's payload is at most {MAX_ACTION_PAYLOAD_CHARS} characters of JSON.")
    return Accepted(message)


def focus_targets(scene: SceneSpawn, window_id: str, key: str) -> list[tuple[str, str, str]]:
    """Where a focus on ``key`` in ``window_id`` is echoed: ``(window, key, relation)``.

    A link is followed in both directions. A sibling window that has the very same key is a
    match too (two charts on one time axis), with the relation ``SAME_KEY``.
    """
    found: dict[tuple[str, str], str] = {}
    for link in scene.links:
        if (link.from_window, link.from_key) == (window_id, key):
            found.setdefault((link.to_window, link.to_key), link.relation)
        elif (link.to_window, link.to_key) == (window_id, key):
            found.setdefault((link.from_window, link.from_key), link.relation)
    if key != WHOLE_WINDOW:
        for window in scene.windows:
            if window.id != window_id and key in window_keys(window):
                found.setdefault((window.id, key), "SAME_KEY")
    return [(target, target_key, relation) for (target, target_key), relation in found.items()]
