"""Scene v1: the typed messages a provider and the HUD exchange about a storyline.

The JSON Schemas in ``wire/scene/v1/schemas`` are the contract; these models are the same contract
for Python, and ``accept`` adds the rules a schema cannot state (unique ids, traces as long as
their axis, links that point somewhere). Every message is data. Nothing in one is run, loaded
from an address, or allowed to say how it is drawn.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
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
    "chart_diff", "split_diff", "entity_card", "timeline", "map_pin", "image_canvas", "action_deck"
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


class MapPin(_Model):
    region: Line = ""
    pins: list[Pin] = Field(min_length=1, max_length=40)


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


PAYLOADS: dict[str, type[_Model]] = {
    "chart_diff": ChartDiff,
    "split_diff": SplitDiff,
    "entity_card": EntityCard,
    "timeline": Timeline,
    "map_pin": MapPin,
    "image_canvas": ImageCanvas,
    "action_deck": ActionDeck,
}


# ---------------------------------------------------------------------------------------------
# Messages.


class WindowSpec(_Model):
    id: Id
    component: ComponentType
    title: Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=_PRINTABLE)]
    slot: Slot = "float_anchor"
    severity: Severity = "info"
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


class UserAction(_Model):
    type: Literal["USER_ACTION"] = "USER_ACTION"
    storyline_id: Id
    source_window: Id
    action_id: Id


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


def window_keys(window: WindowSpec) -> list[str]:
    """The elements of a window that a link, a focus or a beat can name, in display order."""
    data = window.data()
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


def _first_error(error: ValidationError) -> str:
    first = error.errors(include_url=False, include_input=False)[0]
    where = ".".join(str(part) for part in first["loc"] if part not in PAYLOADS and not str(part).isupper())
    return f"{where}: {first['msg']}" if where else first["msg"]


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
