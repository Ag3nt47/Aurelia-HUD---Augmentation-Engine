"""Aurelia's own components, as a library OpenUI Lang programs can use.

The windows and everything in them come from the models in ``aurelia.spatial.schema``: a new
field, limit or allowed word there is one here as well, in the checks and in the prompt. Only the
sentences that say what a component is for are written by hand.

The arguments of a component are the fields of its model in the same order, with one change: the
language wants every argument that can be left out to come last.
"""

from __future__ import annotations

import types
from typing import Any, Iterator, Mapping, Sequence, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from ..spatial import schema as scene
from .catalog import Library
from .prompt import ToolSpec, schema_text, system_prompt

#: The language keeps the word ``Action`` for itself.
_RENAMED = {"Action": "DeckAction"}

#: The payload model behind each component that can be the body of a window, and its wire name.
BODIES: dict[str, str] = {model.__name__: kind for kind, model in scene.PAYLOADS.items()}


def _parts_of(model: type[BaseModel]) -> Iterator[type[BaseModel]]:
    """The models a model's fields are made of."""
    waiting = [field.annotation for field in model.model_fields.values()]
    while waiting:
        kind = waiting.pop(0)
        if isinstance(kind, type) and issubclass(kind, BaseModel):
            yield kind
        elif get_origin(kind) in (Union, types.UnionType, list):
            waiting += get_args(kind)
        elif hasattr(kind, "__metadata__"):
            waiting.append(kind.__origin__)


def _models() -> dict[str, type[BaseModel]]:
    found: dict[str, type[BaseModel]] = {name: scene.PAYLOADS[kind] for name, kind in BODIES.items()}
    waiting = list(found.values())
    while waiting:
        for part in _parts_of(waiting.pop(0)):
            name = _RENAMED.get(part.__name__, part.__name__)
            if found.setdefault(name, part) is not part:
                raise ValueError(f"Two models are both called {name}.")
            if part not in waiting:
                waiting.append(part)
    return found


#: Every component that becomes part of a payload, by name: the bodies, then what goes in them.
MODELS: dict[str, type[BaseModel]] = _models()

#: The components around the windows, with the message field each argument fills.
FRAME: dict[str, dict[str, tuple[type[BaseModel], str]]] = {
    "Scene": {"title": (scene.SceneSpawn, "title"), "windows": (scene.SceneSpawn, "windows"),
              "links": (scene.SceneSpawn, "links"), "beats": (scene.Briefing, "beats"),
              "hypothesis": (scene.SceneSpawn, "hypothesis")},
    "Window": {"id": (scene.WindowSpec, "id"), "title": (scene.WindowSpec, "title"), "body": (scene.WindowSpec, "payload"),
               "slot": (scene.WindowSpec, "slot"), "severity": (scene.WindowSpec, "severity")},
    "Link": {name: (scene.WindowLink, name) for name in scene.WindowLink.model_fields},
    "Beat": {name: (scene.Beat, name) for name in ("say", "window", "focus_key")},
}
_FRAME_REQUIRED = {"Scene": ("title", "windows")}

DESCRIPTIONS: dict[str, str] = {
    "Scene": "The whole answer: a few windows that explain one thing together. hypothesis is one line shown while the windows arrive.",
    "Window": "One floating window. id is a short name such as latency, which links and beats use.",
    "Link": "A line between an element of one window and an element of another. A key names a row, point, card or field by its "
            "own id or key, else by its label or first cell; \"*\" is the whole window. relation is one word in capitals such as CAUSED.",
    "Beat": "One sentence that is read aloud, in order, while the window and element it names light up.",
    "ChartDiff": "Two lines on one axis: what was expected or came before, and what is now. Both traces need one value for each label of x_axis.",
    "SplitDiff": "Two versions or states side by side, a row for each thing compared.",
    "EntityCard": "One person, service, host, file, vulnerability or other thing, with its facts.",
    "Timeline": "What happened, in order.",
    "MapPin": "Places on a map, with a route between any two pins that belong together. A route's label is best the distance.",
    "ImageCanvas": "A picture with marked regions. Leave image null unless you were given its data URL. x, y, w and h of a region are fractions from 0 to 1.",
    "ActionDeck": "Buttons the person can answer with. The one asked is told which was pressed; nothing runs by itself.",
    "Chart": "Lines, areas, bars or points. With categories, every series gives values, one for each category. Without them, it gives points.",
    "Table": "Rows and columns. Every row needs one cell for each column. row_keys names the rows for links; otherwise the first cell does.",
    "Stats": "A few key figures.",
    "Steps": "A checklist or a run: what is done, under way or failed.",
    "Kanban": "A board of cards in columns.",
    "Tree": "A hierarchy or a team of agents. Every node names its parent; the top one has none.",
    "Matrix": "A grid of results: every row needs one cell for each column.",
    "Poll": "A question to choose an answer to.",
    "Form": "Fields for the person to fill in. Never ask for a password, key or other secret.",
    "Diff": "Changes to accept or reject one by one. Every change needs a before or an after.",
    "Approval": "Asks the person to allow one risky action before anyone does it.",
    "Schedule": "Work over days. Dates are written YYYY-MM-DD.",
    "Trace": "One line of a ChartDiff. null is a gap.",
    "SplitRow": "One row of a SplitDiff.",
    "EntityField": "One fact of an EntityCard.",
    "TimelineEvent": "One event of a Timeline. ts is the time as it should read.",
    "Pin": "One place on a MapPin.",
    "Route": "A line between two pins of a MapPin, by their ids.",
    "Region": "One marked part of an ImageCanvas.",
    "DeckAction": "One button of an ActionDeck.",
    "ChartSeries": "One series of a Chart: values with categories, or points as [x, y] pairs without.",
    "Stat": "One figure of Stats.",
    "Step": "One step of Steps. command and output are shown as text and never run.",
    "BoardColumn": "One column of a Kanban.",
    "BoardCard": "One card of a BoardColumn.",
    "TreeNode": "One node of a Tree.",
    "MatrixRow": "One row of a Matrix. A cell is a state such as \"pass\", or a MatrixCell.",
    "MatrixCell": "A cell of a Matrix that says a little more than its state.",
    "PollOption": "One answer of a Poll.",
    "FormField": "One field of a Form. options is for a select only, which needs at least two.",
    "Change": "One change of a Diff.",
    "ScheduleItem": "One bar of a Schedule, or a point in time when milestone is true.",
}

_NOTES = {
    "Scene": ["- Write root first, then each window, then what is inside it.",
              "- One to four windows are easy to take in. Say what matters in the first one.",
              "- Show only what you were given or know. Never make up numbers, names or events.",
              "- An id is letters, digits, and . _ : - without spaces. Ids are unique within their window."],
    "Inside a window": ["- Use these components, never plain objects, where one is asked for.",
                        "- Labels, names and titles are one line of at most 120 characters."],
}

EXAMPLE = """\
root = Scene("Why checkout got slow", [latency, deploy, next], [cause], [b1, b2], "The 14:05 deploy looks like the cause.")
latency = Window("latency", "Checkout latency", chart, "primary_left", "critical")
chart = ChartDiff(["14:00", "14:05", "14:10"], usual, today, "ms", 400)
usual = Trace("Last week", [180, 190, 185])
today = Trace("Today", [185, 620, 710])
deploy = Window("deploy", "What changed", Timeline([release]), "secondary_right")
release = TimelineEvent("v212", "14:05", "Release 2.12 went out", null, "warning")
next = Window("next", "What now?", ActionDeck([DeckAction("rollback", "Roll back 2.12", "danger"), DeckAction("wait", "Keep watching")]))
cause = Link("deploy", "v212", "latency", "14:05", "CAUSED")
b1 = Beat("Checkout got three times slower at five past two.", "latency", "14:05")
b2 = Beat("Release 2.12 went out in the same minute.", "deploy", "v212")"""


def _plain(body: Any) -> Any:
    """A field's schema as the language states types: no null for what can simply be left out,
    one word for a number, and components by the names they have here."""
    if isinstance(body, list):
        return [_plain(item) for item in body]
    if not isinstance(body, dict):
        return body
    body = {key: _plain(value) for key, value in body.items() if key not in ("title", "description")}
    if "$ref" in body:
        name = body["$ref"].rsplit("/", 1)[-1]
        body["$ref"] = f"#/$defs/{_RENAMED.get(name, name)}"
    options = body.pop("anyOf", None)
    if options is None:
        return body
    kinds = ["number" if option.get("type") == "integer" else option.get("type") for option in options]
    if all(isinstance(kind, str) and "enum" not in option for kind, option in zip(kinds, options)):
        if set(kinds) <= {"string", "number", "boolean", "null"}:
            names = list(dict.fromkeys(kinds))
            limits = [option for option in options if option.get("type") != "null"]
            # A single type keeps its limits; what several types share says nothing about one of them.
            body = {**limits[0], **body} if len(limits) == 1 else body
            return {**body, "type": names[0] if len(names) == 1 else names}
    return {**body, "anyOf": options}


def _optional(body: dict[str, Any]) -> dict[str, Any]:
    """The schema of a field that can be left out. Null means just that, so it is no type of its
    own, and a default is only worth telling when it says something."""
    options = [option for option in body.get("anyOf", ()) if option.get("type") != "null"]
    if options:
        body = {**body, "anyOf": options} if len(options) > 1 else {**options[0], **{k: v for k, v in body.items() if k != "anyOf"}}
    if isinstance(body.get("type"), list):
        kinds = [kind for kind in body["type"] if kind != "null"]
        body = {**body, "type": kinds if len(kinds) > 1 else kinds[0]}
    if body.get("default", "") in (None, "", False, []):
        body = {key: value for key, value in body.items() if key != "default"}
    return body


def _document() -> dict[str, Any]:
    """OpenUI's LibrarySpec for Aurelia, which is all a ``Library`` needs."""
    holders = {model for fields in FRAME.values() for model, _ in fields.values()}
    schemas = models_json_schema([(model, "validation") for model in {*MODELS.values(), *holders}])[1]["$defs"]

    def fields_of(model: type[BaseModel]) -> tuple[dict[str, Any], list[str]]:
        body = schemas[model.__name__]
        return {name: _plain(value) for name, value in body["properties"].items()}, body.get("required", [])

    defs: dict[str, Any] = {}
    for name, fields in FRAME.items():
        props, required = {}, []
        for arg, (model, field) in fields.items():
            props[arg] = fields_of(model)[0][field]
            if field in fields_of(model)[1] or arg in _FRAME_REQUIRED.get(name, ()):
                required.append(arg)
        defs[name] = {"properties": props, "required": required}
    for kind, item in (("windows", "Window"), ("links", "Link"), ("beats", "Beat")):
        defs["Scene"]["properties"][kind] = {**defs["Scene"]["properties"][kind], "items": {"$ref": f"#/$defs/{item}"}}
    defs["Window"]["properties"]["body"] = {"$ref": "#/$defs/Body"}
    for name, model in MODELS.items():
        props, required = fields_of(model)
        defs[name] = {"properties": props, "required": list(required)}

    components = {}
    for name, body in defs.items():
        required = body["required"]
        props = {**{arg: body["properties"][arg] for arg in body["properties"] if arg in required},
                 **{arg: _optional(value) for arg, value in body["properties"].items() if arg not in required}}
        defs[name] = {"type": "object", "properties": props, "required": required}
        limits = _limits(props)
        components[name] = {"signature": f"{name}({', '.join(_argument(arg, value, arg in required) for arg, value in props.items())})",
                            "description": DESCRIPTIONS[name] + (f" At most: {limits}." if limits else "")}
    defs["Body"] = {"anyOf": [{"$ref": f"#/$defs/{name}"} for name in BODIES]}
    inside = [name for name in MODELS if name not in BODIES]
    groups = [("Scene", list(FRAME)), ("What a window shows (the body)", list(BODIES)), ("Inside a window", inside)]
    return {
        "root": "Scene",
        "components": components,
        "componentGroups": [{"name": name, "components": members, "notes": _NOTES.get(name, [])} for name, members in groups],
        "schema": {"$defs": defs, "properties": {name: {"$ref": f"#/$defs/{name}"} for name in components}},
    }


def _argument(name: str, body: dict[str, Any], required: bool) -> str:
    default = "" if required or "default" not in body else f" = {schema_text({'const': body['default']})}"
    return f"{name}{'' if required else '?'}: {schema_text(body)}{default}"


def _limits(props: Mapping[str, Any]) -> str:
    """The limits a model is likely to run into: how long a list, or a short text, may be."""
    said = []
    for name, body in props.items():
        if body.get("maxItems"):
            said.append(f"{name} {body['maxItems']} items")
        elif body.get("maxLength", 1_000) <= 120:
            said.append(f"{name} {body['maxLength']} characters")
    return ", ".join(said)


LIBRARY = Library(_document())


def scene_prompt(tools: Sequence[ToolSpec] = (), *, edit: bool = False, instructions: str = "") -> str:
    """The system prompt for a model that answers with a scene.

    ``tools`` describes what a program may query, by name or as OpenUI's ToolSpec. ``edit`` is
    for changing a scene that is already open: the model then answers with the statements that
    change, for ``merge_statements``.
    """
    return system_prompt(LIBRARY, tools=tools, edit=edit, read_only=True, examples=[EXAMPLE], instructions=instructions)
