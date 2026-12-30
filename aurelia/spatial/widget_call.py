"""One window by one call: {"action": "spawn_widget", "type": "metric_card", "title": "Build", "data": {"value": 42}, "position": "top_right", "ttl_seconds": 30}.

A model sends it as a tool, and an app on this computer sends it over the scene bus, where it is turned into the
same scene messages as ever (``schema``) and goes through the same checks. So a call can show nothing that a scene
could not. It is forgiving about how things are written, and what it cannot make sense of it says in a sentence.

    spawn_widget   opens a window, or replaces the one of that title
    update         new data for one that is up; a single figure keeps its unit and its label
    pin            it stays until it is dismissed ({"pinned": false} in data lets go of it again)
    resize         larger or smaller: {"size": "large"} or {"scale": 1.5} in data (the HUD's own windows only)
    dismiss        it goes
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from ..sense.privacy import redact
from .schema import MAX_NUMBER, SceneSpawn, SceneError, accept, to_wire

ACTIONS = {"spawn_widget": "spawn_widget", "spawn": "spawn_widget", "open": "spawn_widget", "show": "spawn_widget", "create": "spawn_widget", "add": "spawn_widget",
           "update": "update", "update_widget": "update", "change": "update", "refresh": "update", "pin": "pin", "pin_widget": "pin", "keep": "pin", "unpin": "unpin", "unpin_widget": "unpin",
           "resize": "resize", "resize_widget": "resize", "scale": "resize", "dismiss": "dismiss", "dismiss_widget": "dismiss", "close": "dismiss", "remove": "dismiss", "hide": "dismiss"}
#: What a type may be called -> what it is here. A type is also the id of its window.
TYPES = {"metric_card": "metric_card", "metric": "metric_card", "metrics": "metric_card", "stat": "metric_card", "stats": "metric_card", "kpi": "metric_card", "gauge": "metric_card", "number": "metric_card", "progress": "metric_card",
         "code_diff": "code_diff", "diff": "code_diff", "patch": "code_diff", "chart": "chart", "line_chart": "chart", "bar_chart": "chart", "area_chart": "chart", "scatter": "chart", "graph": "chart", "plot": "chart", "sparkline": "chart",
         "alert": "alert", "warning": "alert", "notice": "alert", "notification": "alert", "error": "alert", "text": "text", "note": "text", "message": "text", "summary": "text", "markdown": "text",
         "table": "table", "list": "list", "checklist": "steps", "steps": "steps", "todo": "steps", "facts": "facts", "entity_card": "facts", "key_value": "facts", "card": "facts", "info": "facts",
         "timeline": "timeline", "events": "timeline", "map": "map", "map_pin": "map"}
#: Those that go by their contract's own payload, unchanged.
PLAIN = ("chart_diff", "split_diff", "kanban", "tree", "matrix", "poll", "form", "schedule", "action_deck", "image_canvas")
#: Those that show a value beside its name.
NAMED = ("metric_card", "facts", "table", "alert", "text")
COMPONENT = {"metric_card": "stats", "code_diff": "diff", "chart": "chart", "alert": "table", "text": "table", "table": "table", "list": "table", "steps": "steps", "facts": "entity_card", "timeline": "timeline", "map": "map_pin", **{name: name for name in PLAIN}}
#: Left: how things stand around the work. Right: what is being looked into.
LEFT = ("metric_card", "alert", "text", "list", "steps", "schedule")
SEVERITY = {"critical": "critical", "error": "critical", "danger": "critical", "high": "critical", "severe": "critical", "bad": "critical", "warning": "warning", "warn": "warning", "medium": "warning",
            "info": "info", "low": "info", "success": "info", "ok": "info", "good": "info", "neutral": "neutral", "none": "neutral"}
SIZES = {"small": 0.7, "smaller": 0.7, "compact": 0.7, "medium": 1.0, "normal": 1.0, "default": 1.0, "large": 1.5, "larger": 1.5, "big": 1.5, "bigger": 1.5, "tall": 1.5, "huge": 2.0, "full": 2.0}
FIELDS = {"action", "type", "title", "data", "position", "ttl_seconds", "id"}
SHORTEST, LONGEST, USUAL = 5, 86_400, 30


class CallError(ValueError):
    """What is wrong with a call, in a sentence for whoever sent it."""


@dataclass(frozen=True)
class Call:
    action: str
    type: str = ""              # "" when the call does not say, as a pin need not
    title: str = ""
    data: Any = None
    side: str = ""              # left or right, when it was asked for
    ttl: Optional[int] = USUAL  # None: until it is dismissed
    timed: bool = False         # the call itself says how long
    name: str = ""              # an id of the sender's own; without one a window goes by its title


def is_call(message: Any) -> bool:
    """Whether a message is meant as one of these: it has an action and is no message of the scene contract."""
    return isinstance(message, Mapping) and isinstance(message.get("action"), str) and "storyline_id" not in message


def line(value: Any, most: int = 160) -> str:
    """One line of plain text. What looks like a password or a key is blacked out, whoever sent it."""
    return redact(" ".join(re.sub(r"[\x00-\x1f\x7f]", " ", "" if value is None else str(value)[:20_000]).split()))[:most].strip()


def _word(value: Any) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", line(value, 40)).lower().replace("-", "_").replace(" ", "_")


def _in_words(do: Callable) -> Callable:
    """Whatever the data does to the reading of it, the sender is told in a sentence: nothing else may come out of here."""
    @functools.wraps(do)
    def run(*given: Any, **more: Any) -> Any:
        try:
            return do(*given, **more)
        except (CallError, SceneError):
            raise
        except (TypeError, ValueError, OverflowError, AttributeError, LookupError, RecursionError) as error:
            raise CallError("The data does not fit this type of widget.") from error
    return run


# -- what is not to be seen --------------------------------------------------------------------------------------------
HIDDEN = "[redacted]"
_SECRET = re.compile(r"(?!(?:reset|change|forgot|forgotten|update|rotate|wrong|weak|last|check|add|remove)\b|.*\bper\b)(?:.{0,60} )?"
                     r"(?:pass ?(?:word|phrase|code)|passwd|pwd|pin(?: code)?|secret|(?:api|access|private|secret) ?key|token|credentials?|cvv|cvc)(?: (?:for|of|to) .{0,60}| \(.{0,60}\))?", re.IGNORECASE)
_NAMES = ("label", "name", "title", "key", "field")


def _secret(name: Any) -> bool:
    """Whether what goes by this name is a password or the like: "password", "wifi_password", "API key"."""
    return isinstance(name, str) and len(name) <= 160 and _SECRET.fullmatch(re.sub(r"[\s_.:-]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)).strip()) is not None


def _hide(value: Any) -> Any:
    return value if value is None or value == "" or isinstance(value, bool) else HIDDEN


def _covered(value: Any, texts: bool = False, hidden: frozenset = frozenset()) -> Any:
    """The data with every value blacked out whose name, label, column or cell before it says that it is a secret. ``texts``: the
    texts themselves too, where they look like one. ``hidden``: the columns of rows that are."""
    if isinstance(value, str):
        return redact(value) if texts and not (value.startswith("data:image/") and " " not in value) else value
    if isinstance(value, Mapping):
        named, columns, out = any(_secret(value.get(name)) for name in _NAMES), value.get("columns") or value.get("headers"), {}
        columns = columns if isinstance(columns, (list, tuple)) else ()
        for name, one in value.items():
            if _secret(name) or named and name in ("value", "number", "current", "left", "right"):
                out[name] = _hide(one)
            elif name in ("rows", "items", "data"):
                out[name] = _covered(one, texts, frozenset(n for n, column in enumerate(columns) if _secret(column) or isinstance(column, Mapping) and any(_secret(column.get(called)) for called in _NAMES)))
            else:
                out[name] = one if name == "id" else _covered(one, texts)
        return out
    if isinstance(value, (list, tuple)):
        return [[_hide(cell) if n in hidden or n and _secret(row[n - 1]) else _covered(cell, texts) for n, cell in enumerate(row)] if isinstance(row, (list, tuple)) else _covered(row, texts) for row in value]
    return value


@_in_words
def read(raw: Any) -> Call:
    """The call that was meant. Raises ``CallError``."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise CallError("The call is not valid JSON.") from None
    if not isinstance(raw, Mapping):
        raise CallError("A call is one JSON object with an action, a type, a title and data.")
    raw = {_word(name): value for name, value in raw.items()}
    action = ACTIONS.get(_word(raw.get("action") or "spawn_widget"))
    if action is None:
        raise CallError(f"“{line(raw.get('action'), 30)}” is no action. There are spawn_widget, update, pin, resize and dismiss.")
    data = raw.get("data", raw.get("content", raw.get("payload")))
    if isinstance(data, str) and data.strip()[:1] in "{[":
        try:
            data = json.loads(data)
        except ValueError:
            pass                    # a text that begins with a bracket
    more = {name: value for name, value in raw.items() if name not in FIELDS | {"content", "payload", "ttl", "duration", "seconds", "kind", "widget", "slot", "name", "pinned"}}
    if more:                        # {"value": 42} beside the title instead of inside data
        data = {**more, **data} if isinstance(data, Mapping) else more if data is None else data
    told = _word(raw.get("type") or raw.get("kind") or raw.get("widget") or "")
    kind = TYPES.get(told) or (told if told in PLAIN else "")
    if told and not kind:
        raise CallError(f"“{told[:30]}” is no type of widget. There are {', '.join(dict.fromkeys([*TYPES.values(), *PLAIN]))}.")
    if kind == "chart" and isinstance(data, Mapping) and "kind" not in data and told.split("_")[0] in ("line", "bar", "area", "scatter"):
        data = {**data, "kind": told.split("_")[0]}
    if kind == "alert" and told in ("error", "warning") and isinstance(data, Mapping) and not data.get("severity"):
        data = {**data, "severity": told}
    side = next((side for side in ("left", "right") if side in _word(raw.get("position") or raw.get("slot") or "")), "")
    ttl, timed = _seconds(raw.get("ttl_seconds", raw.get("ttl", raw.get("duration", raw.get("seconds", "")))))
    pinned = raw.get("pinned", data.get("pinned") if isinstance(data, Mapping) else None)
    if action == "pin" and pinned is False:
        action = "unpin"
    if action == "spawn_widget" and pinned is True:
        ttl, timed = None, True
    title = line(raw.get("title") or (data.get("title") if isinstance(data, Mapping) else ""), 120)
    return Call(action, kind, title, data, side, ttl, timed, line(raw.get("id") or raw.get("name"), 60))


def _seconds(value: Any) -> tuple[Optional[int], bool]:
    if value == "":
        return USUAL, False
    if value is None or isinstance(value, str) and value.strip().lower() in ("never", "none", "forever", "pinned", "permanent", "infinite"):
        return None, True
    found = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(ms|s|secs?|seconds?|m|mins?|minutes?|h|hours?)?\s*", str(value)) if not isinstance(value, bool) else None
    if found is None:
        raise CallError(f"ttl_seconds is a number of seconds, not {line(value, 30)!r}.")
    seconds = float(found[1]) * {"ms": 0.001, "m": 60, "h": 3600}.get(found[2] if found[2] == "ms" else (found[2] or "s")[0], 1)
    return (None, True) if seconds <= 0 else (int(max(SHORTEST, min(LONGEST, seconds))), True)


def slug(call: Call) -> str:
    """What a window goes by: the sender's own id for it, or its title."""
    told = call.name or call.title
    if not told:
        raise CallError("Which one? A widget goes by its title.")
    plain = re.sub(r"[^a-z0-9]+", "-", told.lower()).strip("-")
    return plain if plain and len(plain) <= 24 else f"{plain[:16]}-{hashlib.sha256(told.lower().encode()).hexdigest()[:7]}".strip("-")


# -- data as a payload -------------------------------------------------------------------------------------------------
def _figure(value: Any) -> Any:
    """A number as it is, and one that was written as a text as the number it stands for; anything else as a line of text."""
    if isinstance(value, bool) or value is None:
        return {True: "yes", False: "no", None: "—"}[value]
    if isinstance(value, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value):
        value = float(value) if "." in value else int(value)
    if isinstance(value, (int, float)):
        return value if abs(value) <= MAX_NUMBER else "too large"         # compared as it is: a whole number may be larger than any float
    return line(value, 160) or "—"


def _number(value: Any) -> Optional[float]:
    value = _figure(value)
    return value if isinstance(value, (int, float)) else None


def _rows(data: Any) -> list:
    if isinstance(data, Mapping):
        return [{"label": name, "value": value} for name, value in data.items()]
    return list(data) if isinstance(data, (list, tuple)) else [data]


def _stat(one: Any, label: str) -> dict:
    one = one if isinstance(one, Mapping) else {"value": one}
    shown = one.get("value", one.get("number", one.get("current", one.get("text"))))
    if shown is None:
        raise CallError("A metric_card needs a value in its data.")
    item: dict[str, Any] = {"label": line(one.get("label") or one.get("name") or label, 60) or "Value", "value": _figure(shown)}
    if unit := line(one.get("unit"), 12):
        item["unit"] = unit
    share = _number(one.get("percent", one.get("progress")))
    if share is None and unit == "%":
        share = _number(shown)
    if share is not None and "percent" not in one and "progress" in one and 0 <= share <= 1:
        share *= 100
    if share is not None:
        item["percent"] = round(max(0.0, min(100.0, share)), 1)
    state = _word(one.get("state") or one.get("status") or "")
    if state := {"ok": "ok", "good": "ok", "up": "ok", "success": "ok", "warn": "warn", "warning": "warn", "bad": "bad", "error": "bad", "critical": "bad", "down": "bad", "failed": "bad"}.get(state):
        item["state"] = state
    change = one.get("note") or one.get("delta") or one.get("change") or one.get("trend") or one.get("subtitle")
    if change is not None and line(change):
        item["note"] = line(f"{change:+g}" if isinstance(change, (int, float)) and not isinstance(change, bool) else change, 120)
    return item


def _hunks(patch: str) -> list[dict]:
    """The changes of a unified diff, each as what was and what is."""
    out, head, before, after, name = [], "", [], [], ""

    def close() -> None:
        if before or after:
            out.append({"heading": line(" ".join(part for part in (name, head) if part), 120), "before": "\n".join(before), "after": "\n".join(after)})
    for row in patch.splitlines():
        if row.startswith(("--- ", "diff --git", "index ", "new file", "deleted file", "similarity ", "rename ")):
            if row.startswith(("diff --git", "--- ")):
                close()
                head, before, after = "", [], []
            continue
        if row.startswith("+++ "):
            name = re.sub(r"^[ab]/", "", row[4:].split("\t")[0].strip())
            name = "" if name == "/dev/null" else name
        elif row.startswith("@@"):
            close()
            head, before, after = re.sub(r"^@@.*?@@\s*", "", row), [], []
        elif row.startswith("-"):
            before.append(row[1:])
        elif row.startswith("+"):
            after.append(row[1:])
        elif not row.startswith("\\"):
            before.append(row[1:])
            after.append(row[1:])
    close()
    return out


def _block(value: Any, most: int = 8000) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", redact(str("" if value is None else value)[:200_000].replace("\r\n", "\n")))
    return text if len(text) <= most else text[:most - 20].rstrip() + "\n… cut off here"


def _diff(data: Any) -> dict:
    subject = ""
    if isinstance(data, str):
        changes = _hunks(data)
    elif isinstance(data, Mapping):
        subject = line(data.get("file") or data.get("path") or data.get("subject"), 160)
        patch = data.get("diff") or data.get("patch")
        given = data.get("changes") or data.get("hunks")
        if isinstance(patch, str):
            changes = _hunks(patch)
        elif isinstance(given, (list, tuple)):
            changes = [{"heading": line(one.get("heading") or one.get("file") or one.get("label"), 120), "before": _pick(one, "before", "old", "removed", "from"), "after": _pick(one, "after", "new", "added", "to")} for one in given if isinstance(one, Mapping)]
        else:
            changes = [{"heading": "", "before": _pick(data, "before", "old", "removed", "from"), "after": _pick(data, "after", "new", "added", "to")}]
    else:
        changes = []
    given = any(str(one["before"] or "").strip() or str(one["after"] or "").strip() for one in changes)
    changes = [one for one in map(_apart, changes) if one["before"].strip() or one["after"].strip()]
    if given and not changes:
        raise CallError("Before and after are the same.")
    if not changes:
        raise CallError("A code_diff needs before and after in its data, or a unified diff.")
    kept = [{"id": f"h{n}", "heading": one["heading"] or f"Change {n}", "before": _block(one["before"]), "after": _block(one["after"])} for n, one in enumerate(changes[:40], 1)]
    return {"subject": subject or (f"The first 40 of {len(changes)} changes" if len(changes) > 40 else ""), "changes": kept}


def _apart(change: dict) -> dict:
    """The change without the lines around it that stay as they are: those would stand there as gone and come again."""
    before, after = str(change["before"]).splitlines(), str(change["after"]).splitlines()
    while before and after and before[0] == after[0]:
        del before[0], after[0]
    while before and after and before[-1] == after[-1]:
        del before[-1], after[-1]
    return {**change, "before": "\n".join(before), "after": "\n".join(after)}


def _pick(data: Mapping[str, Any], *names: str) -> Any:
    value = next((data[name] for name in names if data.get(name) is not None), "")
    return "\n".join(str(one) for one in value) if isinstance(value, (list, tuple)) else value


def _chart(data: Any, title: str) -> dict:
    data = {"values": data} if isinstance(data, (list, tuple)) else data
    if not isinstance(data, Mapping):
        raise CallError("A chart needs series or values in its data.")
    kind = _word(data.get("kind") or data.get("style") or "")
    names = data.get("categories") or data.get("labels") or data.get("x")
    given = data.get("series") or data.get("datasets")
    if given is None:
        one = data.get("values") or data.get("points") or data.get("y") or data.get("data")
        if one is None:             # {"Mon": 3, "Tue": 5}
            pairs = {name: value for name, value in data.items() if _number(value) is not None}
            names, one = list(pairs), list(pairs.values())
        given = [{"name": title or "Value", "values": one}]
    elif isinstance(given, Mapping):
        given = [{"name": name, "values": values} for name, values in given.items()]
    if not isinstance(given, (list, tuple)):
        raise CallError("The series of a chart are a list.")
    series, longest = [], 0
    for n, one in enumerate(given[:8], 1):
        one = one if isinstance(one, Mapping) else {"values": one}
        values = next((one[name] for name in ("values", "points", "data", "y") if isinstance(one.get(name), (list, tuple))), None)
        if not values:
            continue
        values = list(values)[-500:]
        name = line(one.get("name") or one.get("label"), 40) or (line(title, 40) if len(given) == 1 else f"Series {n}")
        pairs = []
        for value in values:
            pair = (value.get("x"), value.get("y", value.get("value"))) if isinstance(value, Mapping) else tuple(value) if isinstance(value, (list, tuple)) and len(value) == 2 else None
            pairs.append(pair)
        if all(pair is not None for pair in pairs):
            if all(_number(x) is not None for x, _ in pairs) and not names:
                series.append({"name": name, "points": [[_number(x), _number(y)] for x, y in pairs if _number(y) is not None]})
                continue
            names, values = names or [x for x, _ in pairs], [y for _, y in pairs]
        series.append({"name": name, "values": [_number(value) if not isinstance(value, (Mapping, list, tuple)) else None for value in values]})
        longest = max(longest, len(values))
    if not series:
        raise CallError("A chart needs series or values in its data.")
    payload: dict[str, Any] = {"kind": kind if kind in ("line", "area", "bar", "scatter") else "line"}
    if longest:
        if any("points" in one for one in series):
            raise CallError("Some series of the chart are pairs and some are plain values. Write them all one way.")
        named = [line(name, 40) for name in names][-500:] if isinstance(names, (list, tuple)) else []
        payload["categories"] = (named + [str(n) for n in range(len(named) + 1, longest + 1)])[:longest]
        for one in series:
            one["values"] = one["values"] + [None] * (longest - len(one["values"]))
        if all(all(value is None for value in one["values"]) for one in series):
            raise CallError("The chart has no figures in it.")
        series = [one for one in series if any(value is not None for value in one["values"])]
    elif payload["kind"] == "bar":
        payload["categories"] = [line(x, 40) for x, _ in series[0]["points"]]
        series = [{"name": series[0]["name"], "values": [y for _, y in series[0]["points"]]}]
    payload["series"] = series
    for name, others in (("x_label", ("xlabel",)), ("y_label", ("ylabel",))):
        if told := line(next((data[n] for n in (name, *others) if data.get(n)), ""), 60):
            payload[name] = told
    if unit := line(data.get("unit"), 12):
        payload["unit"] = unit
    return payload


def _sentences(data: Any, title: str) -> list[str]:
    """A text in pieces a table's cell can hold, broken between words."""
    if isinstance(data, Mapping):
        text = next((data[name] for name in ("message", "text", "body", "content", "description", "summary", "reason") if data.get(name)), "")
        text = "\n".join(map(str, text)) if isinstance(text, (list, tuple)) else str(text)
        rest = [f"{line(name, 40)}: {line(value, 150)}" for name, value in data.items() if name not in ("message", "text", "body", "content", "description", "summary", "reason", "severity", "level", "title", "pinned") and not isinstance(value, (Mapping, list, tuple)) and value is not None]
    else:
        text, rest = "\n".join(map(str, data)) if isinstance(data, (list, tuple)) else str(data or ""), []
    out = []
    for paragraph in [*text.split("\n"), *rest]:
        paragraph = line(paragraph, 6000)
        while paragraph:
            cut = len(paragraph) if len(paragraph) <= 120 else paragraph.rfind(" ", 0, 120)
            cut = cut if cut > 0 else 120
            out.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
    return out[:60] or [title or "—"]


def _table(data: Any) -> dict:
    data = data if isinstance(data, Mapping) else {"rows": data}
    rows = data.get("rows") or data.get("items") or data.get("data")
    columns = data.get("columns") or data.get("headers")
    if rows is not None and not isinstance(rows, (Mapping, list, tuple)):
        rows = [[rows]]                 # a single figure or text
    if columns is not None and not isinstance(columns, (list, tuple)):
        raise CallError("The columns of a table are a list.")
    if rows is None and not columns:
        rows = [[name, value] for name, value in data.items() if not isinstance(value, (Mapping, list, tuple))]
    rows = list(rows or [])[:300] if not isinstance(rows, Mapping) else [[name, value] for name, value in rows.items()][:300]
    if rows and all(isinstance(row, Mapping) for row in rows):
        columns = columns or list(dict.fromkeys(name for row in rows for name in row))
        rows = [[row.get(name) for name in columns] for row in rows]
    rows = [list(row) if isinstance(row, (list, tuple)) else [row] for row in rows]
    wide = max([len(row) for row in rows] + [len(columns or [])])
    if not wide:
        raise CallError("A table needs rows in its data.")
    if wide > 12:
        raise CallError("A table has at most 12 columns.")
    named = [line(one.get("label", one.get("name")) if isinstance(one, Mapping) else one, 60) for one in columns or []]
    named = [name or f"{n}" for n, name in enumerate(named + [""] * (wide - len(named)), 1)]
    return {"columns": named, "rows": [[_figure(cell) if cell is not None else "" for cell in row + [None] * (wide - len(row))] for row in rows],
            "row_keys": [f"r{n}" for n in range(1, len(rows) + 1)]}


def _payload(kind: str, data: Any, title: str) -> dict:
    if kind == "metric_card":
        if data == "" or data == {}:
            raise CallError("A metric_card needs a value in its data.")
        if isinstance(data, Mapping):
            many = data.get("items") or data.get("metrics") or data.get("stats")
            if many is None and not {"value", "number", "current", "text"} & set(data):
                many = {name: value for name, value in data.items() if name not in ("source", "severity", "pinned", "title")}
            return {"items": [_stat(one, title) for one in _rows(many)[:24]]} if many else {"items": [_stat(data, title)]}
        many = _rows(data)
        return {"items": [_stat(one, title if len(many) == 1 else f"{n}") for n, one in enumerate(many[:24], 1)]}
    if kind == "code_diff":
        return _diff(data)
    if kind == "chart":
        return _chart(data, title)
    if kind in ("alert", "text", "list"):
        rows = _sentences(data, title) if kind != "list" else [line(one.get("label", one.get("title", one.get("text", one.get("value")))) if isinstance(one, Mapping) else one, 200) or "—" for one in _rows(data.get("items", data.get("rows", data)) if isinstance(data, Mapping) else data)][:300]
        return {"columns": [{"alert": "What it is", "text": "It says", "list": "One by one"}[kind]], "rows": [[row] for row in rows], "row_keys": [f"r{n}" for n in range(1, len(rows) + 1)]}
    if kind == "table":
        return _table(data)
    if kind == "steps":
        steps = _rows(data.get("steps", data.get("items", data)) if isinstance(data, Mapping) else data)[:60]
        states = {"done": "done", "complete": "done", "completed": "done", "true": "done", "yes": "done", "doing": "doing", "running": "doing", "in_progress": "doing", "active": "doing", "failed": "failed", "error": "failed", "skipped": "skipped"}
        read_ = [one if isinstance(one, Mapping) else {"title": one} for one in steps if one is not None]
        if not read_:
            raise CallError("Steps need a list in their data.")
        return {"steps": [{"id": f"s{n}", "title": line(one.get("title") or one.get("label") or one.get("text") or one.get("name"), 160) or f"Step {n}",
                           "state": states.get(_word(one.get("state", one.get("status", one.get("done", one.get("value", ""))))), "todo")} for n, one in enumerate(read_, 1)]}
    if kind == "facts":
        data = data if isinstance(data, Mapping) else {"What": data}
        fields = data.get("fields") if isinstance(data.get("fields"), (Mapping, list, tuple)) else {name: value for name, value in data.items() if name not in ("name", "subtitle", "tags", "kind", "title", "severity", "pinned")}
        rows = [(line(one.get("label") or one.get("key"), 60), one.get("value")) if isinstance(one, Mapping) else ("", one) for one in _rows(fields)][:24]
        return {"kind": "generic", "name": line(data.get("name") or title, 160) or "—", "subtitle": line(data.get("subtitle"), 160),
                "fields": [{"key": f"f{n}", "label": label or f"{n}", "value": _figure(value if not isinstance(value, (Mapping, list, tuple)) else ", ".join(map(str, value)))} for n, (label, value) in enumerate(rows, 1)]}
    if kind == "timeline":
        events = [one for one in _rows(data.get("events", data) if isinstance(data, Mapping) else data) if isinstance(one, Mapping)][:60]
        if not events:
            raise CallError("A timeline needs events in its data, each with a time and a label.")
        return {"events": [{"id": f"e{n}", "ts": line(one.get("ts") or one.get("time") or one.get("at") or one.get("date") or (one.get("label") if "value" in one else ""), 40) or "—",
                            "label": line(one.get("value") if "value" in one and "text" not in one else one.get("label") or one.get("text") or one.get("title") or one.get("event"), 160) or "—"} for n, one in enumerate(events, 1)]}
    if kind == "map":
        points = _rows(data.get("pins") or data.get("points") or data.get("places") or [data]) if isinstance(data, Mapping) else _rows(data)
        pins = []
        for n, one in enumerate(points[:40], 1):
            one = one if isinstance(one, Mapping) else {}
            lat, lon = _number(one.get("lat", one.get("latitude"))), _number(one.get("lon", one.get("lng", one.get("longitude"))))
            if lat is None or lon is None:
                raise CallError("Each point of a map needs a lat and a lon.")
            pins.append({"id": f"p{n}", "label": line(one.get("label") or one.get("name"), 160) or (title or f"Point {n}"), "lat": lat, "lon": lon})
        return {"pins": pins, "routes": [{"from_pin": f"p{n}", "to_pin": f"p{n + 1}"} for n in range(1, len(pins))] if isinstance(data, Mapping) and data.get("route", data.get("routes")) else []}
    if not isinstance(data, Mapping):
        raise CallError(f"A {kind} needs its data as an object.")
    return {name: value for name, value in data.items() if name not in ("severity", "pinned")}


def _changed(before: dict, data: Any, title: str) -> dict:
    """A metric_card with new figures: those that are named change, and one that is not named is the first. Unit and note stay."""
    items = [dict(item) for item in before["items"]]
    given = _rows(data.get("items") or data.get("metrics") or ({k: v for k, v in data.items() if k not in ("severity", "pinned")} if not {"value", "number", "current", "text"} & set(data) else [data])) if isinstance(data, Mapping) else _rows(data)
    for n, one in enumerate(given[:24]):
        fresh = _stat(one, "")
        named = line(one.get("label") or one.get("name"), 60).casefold() if isinstance(one, Mapping) else ""
        at = next((k for k, item in enumerate(items) if item["label"].casefold() == named), None) if named else n if n < len(items) else None
        if at is None:
            items.append(fresh)
            continue
        kept = {name: value for name, value in items[at].items() if name in ("label", "unit")}
        if (kept.get("unit") == "%" or "percent" in items[at]) and "percent" not in fresh and kept.get("unit") == "%" and isinstance(fresh["value"], (int, float)):
            fresh["percent"] = max(0.0, min(100.0, float(fresh["value"])))
        items[at] = {**fresh, **{name: value for name, value in kept.items() if name == "label" or name not in fresh}}
    return {"items": items[:24]}


# -- a call as a scene message ------------------------------------------------------------------------------------------------
@_in_words
def size_of(call: Call) -> float:
    """So many times as tall as it is by itself."""
    data = call.data if isinstance(call.data, Mapping) else {"size": call.data}
    told = next((data[name] for name in ("size", "scale", "factor", "height") if data.get(name) is not None), None)
    if isinstance(told, str) and _word(told) in SIZES:
        return SIZES[_word(told)]
    figure = _number(told) if told is not None else None
    if figure is None or figure <= 0:
        raise CallError("Resize takes a size in its data: small, medium, large, or a scale such as 1.5.")
    return max(0.5, min(2.5, figure / 200 if figure > 10 else figure))       # more than ten is meant as pixels


@_in_words
def message(call: Call, storyline_id: str, standing: Optional[SceneSpawn] = None) -> dict:
    """The scene message that does what the call asks. ``standing`` is its scene as it is up now, if it is.
    Raises ``CallError``, and ``SceneError`` when the contract refuses what the data holds."""
    if call.action != "spawn_widget" and standing is None:
        raise CallError(f"There is no widget {f'“{call.title or call.name}”' if call.title or call.name else 'like that'} up.")
    if call.action == "dismiss":
        return {"type": "SCENE_RESOLVE", "storyline_id": storyline_id, "collapse_mode": "dismiss", "resolved_by": "agent"}
    if call.action in ("pin", "unpin"):
        # Nothing but its time changes: the windows of the scene that is up are kept.
        return {"type": "SCENE_SPAWN", "storyline_id": storyline_id, "ttl_seconds": None if call.action == "pin" else call.ttl or USUAL}
    if call.action == "resize":
        raise CallError("Only the person or Aurelia herself changes the size of a window.")
    window = standing.windows[0] if standing is not None and standing.windows else None
    kind = call.type or (window.id if window is not None and window.id in COMPONENT else "")
    if not kind:
        raise CallError("Which type? There are metric_card, code_diff, chart, alert, text, table, list, steps, facts, timeline and map.")
    if window is not None and window.id != kind:
        raise CallError(f"“{window.title}” is a {window.id}. Dismiss it first, or give the {kind} another title.")
    data = _covered(call.data, texts=kind in PLAIN) if kind in (*PLAIN, *NAMED) else call.data
    if data is None and call.action == "update":
        raise CallError("An update needs data.")
    if kind == "metric_card" and window is not None and call.action == "update":
        payload = _changed(window.payload, data, call.title)
    else:
        payload = _payload(kind, data if data is not None else "", call.title)
    if kind in NAMED:
        payload = _covered(payload)         # again: a figure takes its name from the title, or from what was up before
    told = _word(data.get("severity") or data.get("level") or "") if isinstance(data, Mapping) else ""
    severity = SEVERITY.get(told) or ("warning" if kind == "alert" and window is None else window.severity if window is not None else "info")
    side = call.side or ({"primary_left": "left", "secondary_right": "right"}.get(window.slot, "") if window is not None else "") or ("left" if kind in LEFT else "right")
    title = call.title or (window.title if window is not None else "") or call.name
    if window is not None and title.casefold() == window.title.casefold():
        title = window.title
    if not title:
        raise CallError("A widget needs a title.")
    made = {"type": "SCENE_SPAWN", "storyline_id": storyline_id, "title": title, "ttl_seconds": call.ttl if call.timed or standing is None else standing.ttl_seconds,
            "windows": [{"id": kind, "component": COMPONENT[kind], "title": title, "severity": severity, "slot": "primary_left" if side == "left" else "secondary_right", "payload": payload}]}
    return to_wire(accept(made).message)


@_in_words
def from_outside(raw: Any, client: str, standing: Any = lambda storyline_id: None) -> dict:
    """A call that an app sent over the bus, as the scene message it stands for. Its windows are named after the app, so no
    app can touch another's; ``standing`` gives the scene of a storyline that is open."""
    call = read(raw)
    if isinstance(call.data, Mapping) and call.data.get("source") and "value" not in call.data:
        raise CallError("What an app outside shows it measures itself: send the value, and update it.")
    storyline_id = f"widget.{client[:30]}.{slug(call)}"
    return message(call, storyline_id, standing(storyline_id))


__all__ = ["Call", "CallError", "SceneError", "from_outside", "is_call", "message", "read", "size_of", "slug"]
