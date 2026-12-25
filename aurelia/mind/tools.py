"""What a brain can ask for, and the checks each request goes through before anything happens."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..control.operator import Operator, Outcome
from ..sense.privacy import redact
from .braid import Braid
from .brain import Call, Result, Tool

log = logging.getLogger("aurelia.mind")


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Look(_Args):
    """See a window as it is now: a picture, and everything in it that has a name. Do this before acting and whenever you are unsure what is on the screen."""
    window: str = Field("", description="Part of a window's title or app name. Empty for the active window, \"screen\" for everything.")


class Click(_Args):
    """Press something. Use its ref when the view lists it; otherwise give a point in the view's picture."""
    view: str = Field(description="The view this is aimed at, such as v3.")
    ref: str = Field("", description="The element, such as e12.")
    x: Optional[float] = Field(None, description="Pixels from the left of the picture.")
    y: Optional[float] = Field(None, description="Pixels from the top of the picture.")
    button: Literal["left", "right", "middle"] = "left"
    count: int = Field(1, ge=1, le=3)
    intent: str = Field(description="In a few words, what this will do.")


class TypeText(_Args):
    """Type into a field (by ref) or where the cursor is. A line break presses Enter."""
    view: str
    text: str = Field(max_length=20000)
    ref: str = ""
    replace: bool = Field(False, description="Replace what the field holds.")
    intent: str = Field(description="In a few words, what this will do.")


class PressKeys(_Args):
    """Press one key or a combination together, such as ["ctrl", "s"]."""
    view: str
    keys: list[str] = Field(min_length=1, max_length=5)
    intent: str = Field(description="In a few words, what this will do.")


class Scroll(_Args):
    """Turn the wheel over a point or an element."""
    view: str
    direction: Literal["up", "down", "left", "right"]
    amount: int = Field(5, ge=1, le=50)
    ref: str = ""
    x: Optional[float] = None
    y: Optional[float] = None


class Drag(_Args):
    """Drag from one point of the picture to another."""
    view: str
    x: float
    y: float
    to_x: float
    to_y: float
    intent: str


class BringForward(_Args):
    """Put a window in front of the others."""
    window: str = Field(min_length=1)


class OpenThing(_Args):
    """Open a web page, a file, a folder or an app by name."""
    what: str = Field(min_length=1, max_length=2000)


class RunCommand(_Args):
    """Run a command in the computer's own shell (Bash, or PowerShell on Windows) and get its output. The folder stays from one command to the next."""
    command: str = Field(min_length=1, max_length=8000)
    folder: str = ""
    timeout: float = Field(60, ge=1, le=600)
    intent: str = Field(description="In a few words, what this will do.")


class ReadFile(_Args):
    """Read a text file."""
    path: str = Field(min_length=1)


class WriteFile(_Args):
    """Write a whole text file. The old one is kept beside it."""
    path: str = Field(min_length=1)
    content: str = Field(max_length=200000)
    intent: str


class PointOut(_Args):
    """Mark something on the person's screen: a ring, a box, a line under it, an arrow to it, with a short note. It fades by itself."""
    view: str
    mark: Literal["circle", "box", "underline", "highlight", "arrow", "note"]
    note: str = Field("", max_length=160)
    ref: str = ""
    x: Optional[float] = None
    y: Optional[float] = None
    width: float = 60
    height: float = 30
    tone: Literal["info", "success", "warning", "critical"] = "info"


class Show(_Args):
    """Open a card on the HUD written in OpenUI Lang: tables, charts, steps, forms, comparisons. Best for anything better seen than heard."""
    title: str = Field(min_length=1, max_length=120)
    ui: str = Field(max_length=60000)


class Weave(_Args):
    """Put something on the live storyboard: an idea, a question, a decision, a step of a plan, or a finding. Thread is the subject it belongs to; use one that exists when it fits."""
    thread: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=300)
    kind: Literal["seen", "said", "did", "idea", "question", "decision", "plan"] = "idea"


class Recall(_Args):
    """Read back what you were asked to remember earlier, and the storyboard in full."""


class Remember(_Args):
    """Keep one fact or preference the person asked you to remember, for later days."""
    text: str = Field(min_length=1, max_length=400)


class AskConsilium(_Args):
    """Take a question to Consilium, the discussion room, where several advisers debate it. The person sees and approves exactly what is shared. The answer comes later."""
    question: str = Field(min_length=1, max_length=2000)
    context: str = Field("", max_length=12000, description="Only what they need to know.")


class Wait(_Args):
    """Wait for something to load."""
    seconds: float = Field(ge=0.1, le=30)


class TaskDone(_Args):
    """Say that a task on the computer is over. For complete, name the proof: a look or command result (such as p7) from after the last change."""
    status: Literal["complete", "partial", "blocked"]
    proof: list[str] = Field(default_factory=list, max_length=20)
    summary: str = Field(min_length=1, max_length=1000)


TOOLS: dict[str, type[_Args]] = {
    "look": Look, "click": Click, "type_text": TypeText, "press_keys": PressKeys, "scroll": Scroll, "drag": Drag, "bring_forward": BringForward,
    "open": OpenThing, "run_command": RunCommand, "read_file": ReadFile, "write_file": WriteFile, "point_out": PointOut, "show": Show, "weave": Weave,
    "remember": Remember, "recall": Recall, "ask_consilium": AskConsilium, "wait": Wait, "task_done": TaskDone}
#: What a small model on a modest computer is given: every kind of ability, in fewer words.
ESSENTIAL = ("look", "click", "type_text", "press_keys", "scroll", "open", "bring_forward", "run_command", "point_out", "show", "weave", "ask_consilium", "task_done")


def _schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    schema.pop("title", None)
    schema.pop("description", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
        if "anyOf" in prop:  # an optional number is a number that may be left out
            prop.update(next(kind for kind in prop.pop("anyOf") if kind.get("type") != "null"))
            prop.pop("default", None)
    return schema


def definitions(names: Optional[tuple[str, ...]] = None) -> list[Tool]:
    return [Tool(name, " ".join((model.__doc__ or "").split()), _schema(model)) for name, model in TOOLS.items() if names is None or name in names]


class Memory:
    """What the person asked Aurelia to keep. A plain file they can open and edit."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def lines(self) -> list[str]:
        try:
            return [line[2:].strip() for line in self.path.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
        except OSError:
            return []

    def add(self, text: str) -> None:
        text = redact(" ".join(text.split()))
        lines = [line for line in self.lines() if line.casefold() != text.casefold()]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("# What you asked Aurelia to remember\n\n" + "".join(f"- {line}\n" for line in [*lines, text][-200:]), encoding="utf-8")


class Hands:
    """Runs one request. ``mark``, ``show`` and ``consult`` are the HUD's own doing."""

    def __init__(self, operator: Operator, braid: Braid, memory: Memory, *, mark: Callable[..., None], show: Callable[[str, str], tuple[bool, str]],
                 consult: Callable[[str, str], tuple[bool, str]], sees: Callable[[], bool] = lambda: True) -> None:
        self.operator, self.braid, self.memory, self._mark, self._open_card, self._consult, self._sees = operator, braid, memory, mark, show, consult, sees
        self.done: Optional[TaskDone] = None

    def run(self, call: Call) -> Result:
        if call.broken:
            return Result(call.id, call.broken, failed=True)
        model = TOOLS.get(call.name)
        if model is None:
            return Result(call.id, f"There is no tool called {call.name}.", failed=True)
        try:
            args = model.model_validate(call.args)
        except ValidationError as error:
            wrong = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in error.errors()[:5])
            return Result(call.id, f"The input does not fit: {wrong}. Received: {json.dumps(call.args, default=str)[:500]}", failed=True)
        said = getattr(self, f"_{call.name}")(args)
        if isinstance(said, Outcome):
            jpeg = said.view.jpeg if said.view and self._sees() else None
            return Result(call.id, said.text, jpeg, failed=not said.ok)
        good, text = said if isinstance(said, tuple) else (True, said)
        return Result(call.id, text, failed=not good)

    def _look(self, a: Look):
        return self.operator.see(a.window)

    def _click(self, a: Click):
        return self.operator.click(a.view, ref=a.ref, x=a.x, y=a.y, button=a.button, count=a.count, intent=a.intent)

    def _type_text(self, a: TypeText):
        return self.operator.type_text(a.view, a.text, ref=a.ref, replace_all=a.replace, intent=a.intent)

    def _press_keys(self, a: PressKeys):
        return self.operator.press(a.view, a.keys, a.intent)

    def _scroll(self, a: Scroll):
        return self.operator.scroll(a.view, a.direction, a.amount, ref=a.ref, x=a.x, y=a.y)

    def _drag(self, a: Drag):
        return self.operator.drag(a.view, a.x, a.y, a.to_x, a.to_y, a.intent)

    def _bring_forward(self, a: BringForward):
        return self.operator.focus(a.window)

    def _open(self, a: OpenThing):
        return self.operator.open(a.what)

    def _run_command(self, a: RunCommand):
        return self.operator.run(a.command, a.folder, a.timeout, a.intent)

    def _read_file(self, a: ReadFile):
        return self.operator.read_file(a.path)

    def _write_file(self, a: WriteFile):
        return self.operator.write_file(a.path, a.content, a.intent)

    def _point_out(self, a: PointOut):
        view = self.operator.views.get(a.view)
        if view is None:
            return False, f"There is no view {a.view}. Look first."
        element = view.elements.get(a.ref.lstrip("@")) if a.ref else None
        if element is not None:
            rect = element.rect
        elif a.x is not None and a.y is not None:
            left, top = view.to_desktop(a.x - a.width / 2, a.y - a.height / 2)
            rect = (left, top, a.width * view.scale, a.height * view.scale)
        else:
            return False, "Say what to mark: a ref from the view, or a point in its picture."
        self._mark(a.mark, rect, a.note, a.tone)
        return "It is on the screen now."

    def _show(self, a: Show):
        return self._open_card(a.title, a.ui)

    def _weave(self, a: Weave):
        crossings = self.braid.add(a.thread, a.text, kind=a.kind)
        return " ".join(["It is on the storyboard.", *(self.braid.say(c) for c in crossings[:4])])

    def _remember(self, a: Remember):
        self.memory.add(a.text)
        return "Remembered."

    def _recall(self, a: Recall):
        kept = self.memory.lines()
        return ("Remembered:\n" + "\n".join(f"- {line}" for line in kept) if kept else "Nothing was kept.") + "\n\nThe storyboard:\n" + self.braid.words(12, 12)

    def _ask_consilium(self, a: AskConsilium):
        return self._consult(a.question, a.context)

    def _wait(self, a: Wait):
        until = time.monotonic() + a.seconds
        while time.monotonic() < until:
            self.operator._check()
            time.sleep(0.1)
        return "Waited. Look again to see where it is."

    def _task_done(self, a: TaskDone):
        good, text = self.operator.finish(a.status, a.proof)
        if good:
            self.done = a
        return good, text
