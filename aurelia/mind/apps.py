"""Small apps made on the fly: a few inputs, formulas over them, and what they come to as figures, a chart, a table or a map.

An app is a description, never a program:

    {"title": "Bill split",
     "inputs": [{"id": "bill", "kind": "number", "value": 80, "unit": "€"}, {"id": "people", "kind": "slider", "min": 1, "max": 12, "value": 4}],
     "values": [{"id": "each", "formula": "bill / people"}],
     "outputs": [{"kind": "figure", "label": "Each", "formula": "each", "unit": "€", "places": 2}]}

``read`` checks it and is forgiving about how it is written; ``Running`` holds what the inputs stand at and works out
the outputs, each as the payload of a card the HUD can draw already (``spatial.schema``). Formulas are read by
``formula.py``. Nothing here touches the screen, the disk or the network, and what a run may cost is bounded.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Mapping, Optional

from ..sense.privacy import redact
from ..spatial.schema import SECRET_FIELD
from .formula import CONSTANTS, FUNCTIONS, Formula, FormulaError, Steps, Value, read as read_formula, said

INPUTS, VALUES, OUTPUTS, SERIES, POINTS, ROWS, COLUMNS, PINS, OPTIONS = 12, 24, 16, 4, 120, 60, 8, 12, 60
SIZE = 24_000               # characters the whole description may have
STEPS = 40_000              # parts of formulas worked out for one change of an input: some 20 ms at the very most

KINDS = {"slider": "slider", "range": "slider", "number": "number", "numeric": "number", "integer": "number", "int": "number", "float": "number", "amount": "number",
         "choice": "choice", "select": "choice", "dropdown": "choice", "options": "choice", "radio": "choice", "enum": "choice",
         "switch": "switch", "toggle": "switch", "checkbox": "switch", "bool": "switch", "boolean": "switch", "text": "text", "string": "text", "textfield": "text"}
SHOWS = {"figure": "figure", "figures": "figure", "number": "figure", "metric": "figure", "stat": "figure", "value": "figure", "result": "figure", "text": "figure",
         "chart": "chart", "graph": "chart", "plot": "chart", "line": "chart", "bar": "chart", "table": "table", "map": "map", "map_points": "map", "points": "map"}


class AppError(ValueError):
    """Why a description is no app, in a sentence for whoever wrote it."""


# -- the functions an app has besides plain sums ------------------------------------------------------------------
@lru_cache(maxsize=256)
def _place(name: str) -> Any:
    from .places import look_up
    found = look_up(name.strip()) if name.strip() else None
    if found is None:
        raise FormulaError(f"I know no place called “{name.strip()[:40]}”." if name.strip() else "A place is missing.")
    return found


def _named(name: Value) -> Any:
    if not isinstance(name, str):
        raise FormulaError("A place is asked for by its name.")
    return _place(name)


def _distance(a: Value, b: Value) -> float:
    from .places import distance_km
    return distance_km(_named(a), _named(b))


def _convert(value: Value, source: Value, target: Value) -> float:
    from .sums import _turn
    turned = _turn(float(value), str(source), str(target)) if not isinstance(value, str) else None
    if turned is None:
        raise FormulaError(f"{source} cannot be turned into {target}.")
    return turned[0]


def _note(hertz: Value) -> str:
    """The nearest note of a piano tuned to 440 Hz, and how far off it is in hundredths of a semitone."""
    if isinstance(hertz, str) or hertz <= 0:
        raise FormulaError("A note needs a frequency above zero.")
    exact = 69 + 12 * math.log2(hertz / 440)
    near = round(exact)
    off = round((exact - near) * 100)
    return f"{'C C♯ D D♯ E F F♯ G G♯ A A♯ B'.split()[near % 12]}{near // 12 - 1}" + (f" {off:+d} cents" if off else "")


MORE = {"distance": _distance, "lat": lambda name: _named(name).lat, "lon": lambda name: _named(name).lon, "place": lambda name: _named(name).name,
        "country": lambda name: _named(name).full.split(", ")[-1], "convert": _convert, "note": _note}
RESERVED = {"if", "text", "and", "or", "not", *CONSTANTS, *FUNCTIONS, *MORE}


# -- the parts of an app -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Input:
    id: str
    label: str
    kind: str
    value: Value
    least: Optional[float] = None
    most: Optional[float] = None
    step: Optional[float] = None
    unit: str = ""
    options: tuple[tuple[str, Value], ...] = ()
    log: bool = False                   # a slider on which twice as much is always the same way along, as for a frequency

    def along(self, value: float) -> float:
        """Where on a slider a value stands, from 0 to 1."""
        if self.log:
            return math.log(max(value, self.least) / self.least) / math.log(self.most / self.least)
        return (value - self.least) / (self.most - self.least)

    def at(self, along: float) -> float:
        """The value at a place on a slider."""
        along = max(0.0, min(1.0, along))
        return self.fit(self.least * (self.most / self.least) ** along if self.log else self.least + along * (self.most - self.least))

    def fit(self, value: Any) -> Value:
        """What is given, as this input can hold it. Raises ``FormulaError`` when it cannot."""
        if self.kind == "switch":
            return value.strip().lower() in ("on", "yes", "true", "1") if isinstance(value, str) else bool(value)
        if self.kind == "text":
            return redact(" ".join(str(value).split()))[:80]
        if self.kind == "choice":
            for name, stands in self.options:
                if value == stands and isinstance(value, str) == isinstance(stands, str) or isinstance(value, str) and value.strip().casefold() == name.casefold():
                    return stands
            raise FormulaError(f"{self.label} can be {', '.join(name for name, _ in self.options[:8])}.")
        try:
            figure = float(value.replace(",", "") if isinstance(value, str) else value)
        except (TypeError, ValueError):
            raise FormulaError(f"{self.label} needs a figure.") from None
        if not math.isfinite(figure) or abs(figure) > 1e15:
            raise FormulaError(f"{self.label} needs a figure.")
        if self.log:
            figure = float(f"{figure:.4g}")
        elif self.kind == "slider":
            figure = self.least + round((figure - self.least) / self.step) * self.step
            figure = float(f"{figure:.10g}")
        return max(self.least if self.least is not None else -math.inf, min(self.most if self.most is not None else math.inf, figure))

    def said(self, value: Value) -> str:
        if self.kind == "choice":
            return next((name for name, stands in self.options if stands == value), said(value))
        if self.kind == "switch":
            return "on" if value else "off"
        return money(value, self.unit) if isinstance(value, float) else str(value)


@dataclass(frozen=True)
class Words:
    """A text of the app that may be worked out: plain words, or a formula after "="."""
    plain: str = ""
    formula: Optional[Formula] = None

    def work(self, run: "_Run", most: int = 60) -> str:
        return (run.text(self.formula) if self.formula else self.plain)[:most]


@dataclass(frozen=True)
class Figure:
    label: str
    formula: Formula
    unit: Words = Words()
    places: Optional[int] = None
    note: Words = Words()


@dataclass(frozen=True)
class Chart:
    title: str
    style: str
    over: str                           # the name that runs along the axis; "" for bars that each have their own formula
    start: Optional[Formula]
    end: Optional[Formula]
    points: int
    series: tuple[tuple[str, Formula], ...]
    x_label: str = ""
    y_label: str = ""
    unit: Words = Words()


@dataclass(frozen=True)
class Table:
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Words, ...], ...]         # as given, or one row that is worked out for each step of ``over``
    over: str = ""
    start: Optional[Formula] = None
    end: Optional[Formula] = None
    places: Optional[int] = None


@dataclass(frozen=True)
class Map:
    title: str
    pins: tuple[tuple[Words, Optional[Words], Optional[Formula], Optional[Formula]], ...]     # label, place, lat, lon
    routes: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class App:
    title: str
    inputs: tuple[Input, ...]
    values: tuple[tuple[str, Formula], ...]
    outputs: tuple[Any, ...]
    note: str = ""


@dataclass(frozen=True)
class Shown:
    """One output, worked out: the payload of ``component``, or what stopped it."""
    component: str              # stats, chart, table or map_pin
    title: str
    payload: Optional[dict] = None
    trouble: str = ""


# -- reading a description ---------------------------------------------------------------------------------------------
def _line(value: Any, most: int) -> str:
    return redact(" ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(value)).split()))[:most].strip() if value not in (None, True, False) else ""


def _first(given: Mapping[str, Any], *names: str) -> Any:
    return next((given[name] for name in names if given.get(name) is not None), None)


def _name(value: Any, fallback: Any) -> str:
    name = re.sub(r"\W+", "_", _line(value, 40) or _line(fallback, 40), flags=re.ASCII).strip("_")
    return f"v_{name}" if name[:1].isdigit() else name


def _list(given: Any, what: str, most: int) -> list:
    if given is None:
        return []
    if isinstance(given, Mapping):                      # {"rate": {...}} for [{"id": "rate", ...}]
        given = [{"id": name, **(one if isinstance(one, Mapping) else {"formula": one})} for name, one in given.items()]
    if not isinstance(given, (list, tuple)):
        raise AppError(f"{what} is a list.")
    if len(given) > most:
        raise AppError(f"An app has at most {most} {what}; this has {len(given)}.")
    return list(given)


def _number(value: Any, what: str) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        figure = float(value.replace(",", "") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        raise AppError(f"{what} needs a figure, not {str(value)[:30]!r}.") from None
    if not math.isfinite(figure) or abs(figure) > 1e15:
        raise AppError(f"{what} is too large.")
    return figure


def _input(given: Any) -> Input:
    if not isinstance(given, Mapping):
        raise AppError("Each input is an object with an id, a label and a kind.")
    label = _line(_first(given, "label", "name", "title", "id"), 48)
    name = _name(_first(given, "id", "name"), label)
    if not name or not label:
        raise AppError("An input needs an id and a label.")
    options = _first(given, "options", "choices", "values")
    told = str(_first(given, "kind", "type") or ("choice" if options else "slider" if given.get("max") is not None else "switch" if isinstance(given.get("value"), bool) else "text" if isinstance(given.get("value"), str) else "number"))
    kind = KINDS.get(told.strip().lower())
    if kind is None:
        raise AppError(f"“{told[:20]}” is no kind of input. There are slider, number, choice, switch and text.")
    if SECRET_FIELD.search(f"{name} {label}"):
        raise AppError("An app must not ask for a password, a key or another secret.")
    where, value = f"The input “{label}”", _first(given, "value", "default", "initial", "start")
    unit = _line(given.get("unit"), 10)
    if kind == "choice":
        pairs: list[tuple[str, Value]] = []
        for one in _list(list(options.items()) if isinstance(options, Mapping) else options, "options", OPTIONS):
            shown, stands = (one.get("label", one.get("name", one.get("value"))), one.get("value", one.get("label"))) if isinstance(one, Mapping) else one if isinstance(one, (tuple, list)) and len(one) == 2 else (one, one)
            stands = stands if isinstance(stands, bool) else float(stands) if isinstance(stands, (int, float)) and math.isfinite(stands) else _line(stands, 60)
            pairs.append((_line(said(shown) if isinstance(shown, (int, float)) else shown, 40), stands))
        if len(pairs) < 2 or any(not shown for shown, _ in pairs):
            raise AppError(f"{where} is a choice, so it needs two options or more.")
        made = Input(name, label, kind, pairs[0][1], unit=unit, options=tuple(pairs))
    elif kind in ("slider", "number"):
        least, most, step = _number(_first(given, "min", "from"), where), _number(_first(given, "max", "to"), where), _number(given.get("step"), where)
        if kind == "slider":
            least = 0.0 if least is None else least
            most = max(100.0, least + 100) if most is None else most
        if least is not None and most is not None and not least < most:
            raise AppError(f"{where} needs a min below its max.")
        if kind == "slider":
            if step is None:
                step = 10.0 ** math.floor(math.log10((most - least) / 50))
                step = 1.0 if step < 1 and most - least >= 5 and all(float(v).is_integer() for v in (least, most, _number(value, where) or 0)) else step
            if step <= 0:
                raise AppError(f"{where} needs a step above zero.")
            step = min(step, most - least)
        log = kind == "slider" and str(given.get("scale", "")).lower().startswith("log")
        if log and least <= 0:
            raise AppError(f"{where} is logarithmic, so its min is above zero.")
        made = Input(name, label, kind, least if least is not None else 0.0, least, most, step, unit, log=log)
    else:
        made = Input(name, label, kind, False if kind == "switch" else "", unit=unit)
    if value is not None:
        try:
            made = Input(**{**made.__dict__, "value": made.fit(value)})
        except FormulaError as error:
            raise AppError(str(error)) from None
    return made


class _Writer:
    """Reads the formulas of a description, and knows which names each may use."""

    def __init__(self) -> None:
        self.names: set[str] = set()

    def formula(self, given: Any, where: str, *also: str) -> Formula:
        try:
            made = read_formula(given)
        except FormulaError as error:
            raise AppError(f"The formula of {where} cannot be read: {error}") from None
        if strange := sorted(made.names - self.names - set(also)):
            raise AppError(f"The formula of {where} uses “{strange[0]}”, which is no input and no value before it. There are: {', '.join(sorted(self.names | set(also))) or 'none'}.")
        if strange := sorted(made.calls - set(FUNCTIONS) - set(MORE) - {"if", "text"}):
            raise AppError(f"The formula of {where} calls “{strange[0]}”. There are: {', '.join(sorted({'if', 'text', *FUNCTIONS, *MORE}))}.")
        return made

    def words(self, given: Any, where: str, *also: str, most: int = 120) -> Words:
        """Plain words; a formula only after "=", so that no sentence is taken for a sum."""
        if isinstance(given, str) and given.strip().startswith("="):
            return Words(formula=self.formula(given, where, *also))
        return Words(said(float(given)) if isinstance(given, (int, float)) and not isinstance(given, bool) else _line(given, most))

    def new(self, name: str, what: str) -> str:
        if name.lower() in RESERVED:
            raise AppError(f"“{name}” is a word of the formulas, so {what} needs another id.")
        if name in self.names:
            raise AppError(f"Two parts of the app are called “{name}”.")
        self.names.add(name)
        return name

    def span(self, given: Any, where: str, fallback: str) -> tuple[str, Formula, Formula, Mapping]:
        given = given if isinstance(given, Mapping) else {}
        over = _name(_first(given, "name", "id", "over", "variable"), fallback)
        if over.lower() in RESERVED or over in self.names:
            raise AppError(f"What runs along {where} needs a name of its own; “{over}” is taken.")
        start, end = _first(given, "from", "min", "start"), _first(given, "to", "max", "end")
        if end is None:
            raise AppError(f"{where} needs from where to where “{over}” runs: {{\"from\": 0, \"to\": 10}}.")
        return over, self.formula(0 if start is None else start, where), self.formula(end, where), given


def _places(given: Any) -> Optional[int]:
    return int(max(0, min(6, given))) if isinstance(given, (int, float)) and not isinstance(given, bool) and math.isfinite(given) else None


def _output(given: Any, write: _Writer, nth: int) -> Any:
    if not isinstance(given, Mapping):
        raise AppError("Each output is an object with a kind.")
    told = str(_first(given, "kind", "type") or ("chart" if given.get("series") else "table" if given.get("columns") else "map" if given.get("points") else "figure")).strip().lower()
    kind = SHOWS.get(told)
    if kind is None:
        raise AppError(f"“{told[:20]}” is no kind of output. There are figure, chart, table and map.")
    title = _line(_first(given, "label", "title", "name"), 60)
    where = f"the output “{title}”" if title else f"output {nth}"
    if kind == "figure":
        return Figure(title or f"Result {nth}", write.formula(_first(given, "formula", "value", "expression"), where), write.words(given.get("unit"), where, most=12),
                      _places(_first(given, "places", "decimals")), write.words(given.get("note"), where))
    if kind == "chart":
        style = str(given.get("style") or (told if told in ("line", "bar") else "line")).lower()
        if style not in ("line", "area", "bar", "scatter"):
            raise AppError(f"A chart is a line, an area, a bar or a scatter chart, not “{style[:20]}”.")
        raw = _list(given.get("series") or ([{"label": title or "Value", "formula": given["formula"]}] if given.get("formula") else None), "series" if style != "bar" else "bars", SERIES if style != "bar" else ROWS)
        if not raw:
            raise AppError(f"{where.capitalize()} needs at least one series with a formula.")
        if style == "bar" and not given.get("x"):
            bars = tuple((_line(_first(one, "label", "name", "id"), 40) or f"{n}", write.formula(one.get("formula"), where)) for n, one in enumerate(raw, 1) if isinstance(one, Mapping))
            return Chart(title, style, "", None, None, 0, bars, unit=write.words(given.get("unit"), where, most=12))
        if len(raw) > SERIES:
            raise AppError(f"A chart has at most {SERIES} series.")
        over, start, end, x = write.span(given.get("x"), where, "x")
        series = tuple((_line(_first(one, "label", "name", "id"), 40) or f"{n}", write.formula(one.get("formula"), where, over)) for n, one in enumerate(raw, 1) if isinstance(one, Mapping))
        points = _number(_first(given, "points", "samples") if not x.get("points") else x["points"], where)
        return Chart(title, style, over, start, end, int(max(2, min(POINTS if style != "bar" else ROWS, points or (60 if style != "bar" else 12)))), series,
                     _line(x.get("label"), 60), _line(given.get("y_label"), 60), write.words(given.get("unit"), where, most=12))
    if kind == "table":
        columns = tuple(_line(one.get("label", one.get("name")) if isinstance(one, Mapping) else one, 40) or " " for one in _list(given.get("columns"), "columns", COLUMNS))
        if not columns or " " in columns:
            raise AppError(f"{where.capitalize()} needs a name for each of its columns.")
        each = given.get("each")
        rows = _list(given.get("rows"), "rows", ROWS) if not each else [given.get("row") or (given.get("rows") or [None])[0]]
        over, start, end = "", None, None
        if each:
            over, start, end, _ = write.span(each, where, "n")
        read = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) != len(columns):
                raise AppError(f"Each row of {where} needs {len(columns)} cells, one for each column.")
            read.append(tuple(write.words(cell, where, *([over] if over else [])) for cell in row))
        if not read:
            raise AppError(f"{where.capitalize()} has no rows.")
        return Table(title, columns, tuple(read), over, start, end, _places(_first(given, "places", "decimals")))
    pins = []
    for one in _list(_first(given, "points", "pins", "places"), "points", PINS):
        one = one if isinstance(one, Mapping) else {"place": one}
        place = _first(one, "place", "name")
        place = f"={place}" if isinstance(place, str) and place.strip() in write.names else place      # the id of an input that holds a place
        lat, lon = _first(one, "lat", "latitude"), _first(one, "lon", "lng", "longitude")
        if place is None and (lat is None or lon is None):
            raise AppError(f"A point of {where} needs a place, or a lat and a lon.")
        pins.append((write.words(one.get("label"), where), write.words(place, where) if lat is None or lon is None else None,
                     write.formula(lat, where) if lat is not None and lon is not None else None, write.formula(lon, where) if lat is not None and lon is not None else None))
    if not pins:
        raise AppError(f"{where.capitalize()} needs at least one point.")
    routes = given.get("routes", given.get("route"))
    pairs = [(n, n + 1) for n in range(len(pins) - 1)] if routes is True or isinstance(routes, str) else [
        (int(a) - 1, int(b) - 1) for a, b in (pair for pair in (routes or ()) if isinstance(pair, (list, tuple)) and len(pair) == 2) if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    return Map(title, tuple(pins), tuple((a, b) for a, b in pairs if a != b and 0 <= a < len(pins) and 0 <= b < len(pins))[:PINS])


def read(given: Any) -> App:
    """The app a description stands for. Raises ``AppError`` with the first thing that is wrong with it."""
    if isinstance(given, str):
        if len(given) > SIZE:
            raise AppError("The description is too long.")
        try:
            given = json.loads(given)
        except ValueError:
            raise AppError("The description is not valid JSON.") from None
    if not isinstance(given, Mapping):
        raise AppError("An app is one JSON object with a title, inputs and outputs.")
    try:
        if len(json.dumps(given, default=str)) > SIZE:
            raise AppError("The description is too long.")
        title = _line(_first(given, "title", "name"), 80)
        if not title:
            raise AppError("An app needs a title.")
        write = _Writer()
        inputs = [_input(one) for one in _list(given.get("inputs"), "inputs", INPUTS)]
        if not inputs:
            raise AppError("An app needs at least one input and one output.")
        for one in inputs:
            write.new(one.id, f"the input “{one.label}”")
        values = []
        for one in _list(_first(given, "values", "formulas", "steps"), "values", VALUES):
            if not isinstance(one, Mapping):
                raise AppError("Each value is an object with an id and a formula.")
            name = _name(_first(one, "id", "name"), "")
            made = write.formula(_first(one, "formula", "value", "expression"), f"the value “{name}”")
            values.append((write.new(name, "a value"), made))
        outputs = [_output(one, write, n) for n, one in enumerate(_list(given.get("outputs"), "outputs", OUTPUTS), 1)]
    except (RecursionError, OverflowError):
        raise AppError("The description is nested too deep.") from None
    if not outputs:
        raise AppError("An app needs at least one input and one output.")
    if sum(not isinstance(one, Figure) for one in outputs) > 4:
        raise AppError("An app shows at most 4 charts, tables and maps together.")
    return App(title, tuple(inputs), tuple(values), tuple(outputs), _line(given.get("note"), 160))


# -- working it out -------------------------------------------------------------------------------------------------------
def money(value: float, unit: str, places: Optional[int] = None) -> str:
    """A figure with its unit where one writes it: €12.50, 12.5 km."""
    shown = said(value, places)
    if unit in ("€", "$", "£", "¥"):
        return f"-{unit}{shown[1:]}" if shown.startswith("-") else f"{unit}{shown}"
    return f"{shown}{'' if unit in ('%', '°') else ' '}{unit}".strip()


@dataclass
class _Run:
    values: dict[str, Any]
    steps: Steps = field(default_factory=lambda: Steps(STEPS))

    def work(self, formula: Formula, **also: Value) -> Value:
        return formula.work({**self.values, **also} if also else self.values, self.steps, MORE)

    def figure(self, formula: Formula, **also: Value) -> float:
        value = self.work(formula, **also)
        if isinstance(value, str):
            raise FormulaError(f"“{value[:30]}” is no figure.")
        return float(value)

    def text(self, formula: Formula) -> str:
        return said(self.work(formula))


class Running:
    """An app with what its inputs stand at."""

    def __init__(self, app: App, before: Optional["Running"] = None) -> None:
        self.app = app
        self.at: dict[str, Any] = {one.id: one.value for one in app.inputs}
        for one in app.inputs if before is not None else ():        # made anew, it keeps what the person had set
            if one.id in before.at and before.at[one.id] != getattr(before.input(one.id), "value", None):
                self.set(one.id, before.at[one.id])

    def input(self, name: str) -> Optional[Input]:
        return next((one for one in self.app.inputs if one.id == name), None)

    def set(self, name: str, value: Any) -> str:
        """Puts an input to a value it can hold. What is wrong with it, or "". An empty number stays empty until it is filled in."""
        one = self.input(name)
        if one is None:
            return "There is no such input."
        try:
            self.at[name] = one.fit(value)
            return ""
        except FormulaError as error:
            if one.kind == "number":
                self.at[name] = error           # what is built on it says so, rather than going on with an old figure
            return str(error)

    def called(self, words: str) -> Optional[Input]:
        """The input that somebody means by a word or two: "people", "the fuel price"."""
        plain = lambda text: " ".join(re.findall(r"\w+", text.casefold().replace("_", " ")))       # noqa: E731
        said_ = re.sub(r"^(?:(?:the|my) )?(?:number of )?", "", plain(words))
        named = [(one, {plain(one.label), plain(one.id)}) for one in self.app.inputs]
        exact = [one for one, names in named if said_ in names]
        near = exact or [one for one, names in named if said_ and any(set(said_.split()) <= set(name.split()) for name in names)]
        return near[0] if len(near) == 1 or exact else None

    def _all(self) -> _Run:
        run = _Run(dict(self.at))
        for name, formula in self.app.values:
            try:
                run.values[name] = run.work(formula)
            except FormulaError as error:
                run.values[name] = error
        return run

    def results(self) -> list[Shown]:
        """Every output as it stands. All figures come first, together; the rest follow in their order."""
        run, figures, out = self._all(), [], []
        for one in self.app.outputs:
            if isinstance(one, Figure):
                figures.append(self._figure(one, run))
                continue
            what = {Chart: "chart", Table: "table", Map: "map_pin"}[type(one)]
            try:
                out.append(Shown(what, one.title, {Chart: self._chart, Table: self._table, Map: self._map}[type(one)](one, run)))
            except FormulaError as error:
                out.append(Shown(what, one.title, trouble=str(error)))
        return ([Shown("stats", "", {"items": figures})] if figures else []) + out

    @staticmethod
    def _figure(one: Figure, run: _Run) -> dict:
        item: dict[str, Any] = {"label": one.label}
        try:
            value, unit = run.work(one.formula), one.unit.work(run, 12)
            shown = value if isinstance(value, str) else said(value) if isinstance(value, bool) else money(value, unit if unit in ("€", "$", "£", "¥") else "", one.places)
            item |= {"value": shown or "—", "note": one.note.work(run, 120)}
            if unit and not isinstance(value, (str, bool)) and unit not in ("€", "$", "£", "¥"):
                item["unit"] = unit
        except FormulaError as error:
            item |= {"value": "—", "note": str(error)[:120]}
        return item

    @staticmethod
    def _chart(one: Chart, run: _Run) -> dict:
        unit = one.unit.work(run, 12)
        if not one.over:
            names = [name if [n for n, _ in one.series].count(name) == 1 else f"{name} {n}" for n, (name, _) in enumerate(one.series, 1)]
            return {"kind": "bar", "categories": [name[:40] for name in names], "series": [{"name": one.title[:40] or "Value", "values": [_tidy(run.figure(f)) for _, f in one.series]}], "unit": unit}
        start, end = run.figure(one.start), run.figure(one.end)
        if not start < end:
            raise FormulaError("There is nothing to draw between those two.")
        if one.style == "bar":
            first, last = math.ceil(start), math.floor(end)
            stride = max(1, -(-(last - first + 1) // one.points))
            steps = [float(n) for n in range(first, last + 1, stride)]
        else:
            steps = [start + (end - start) * n / (one.points - 1) for n in range(one.points)]
        series = []
        for name, formula in one.series:
            values: list[Optional[float]] = []
            trouble: Optional[FormulaError] = None
            for x in steps:
                try:
                    values.append(_tidy(run.figure(formula, **{one.over: x})))
                except FormulaError as error:
                    if run.steps.left < 0:
                        raise
                    values.append(None)             # a gap, as where 1/x has no value
                    trouble = error
            if all(value is None for value in values):
                raise trouble or FormulaError("There is nothing to draw.")
            series.append({"name": name, "values": values} if one.style == "bar" else {"name": name, "points": [[_tidy(x), y] for x, y in zip(steps, values) if y is not None]})
        found = {"kind": one.style, "series": series, "x_label": one.x_label, "y_label": one.y_label, "unit": unit}
        return found | ({"categories": [said(x) for x in steps]} if one.style == "bar" else {})

    @staticmethod
    def _table(one: Table, run: _Run) -> dict:
        def cell(words: Words, **also: Value) -> Any:
            if words.formula is None:
                return words.plain
            value = run.work(words.formula, **also)
            return value[:200] if isinstance(value, str) else said(value) if isinstance(value, bool) else round(value, 2 if one.places is None else one.places)      # a figure stays one: a column of them is sorted as figures

        if not one.over:
            rows = [[cell(words) for words in row] for row in one.rows]
        else:
            first, last = math.ceil(run.figure(one.start)), math.floor(run.figure(one.end))
            if last < first:
                raise FormulaError("There is nothing to list between those two.")
            rows = [[cell(words, **{one.over: float(n)}) for words in one.rows[0]] for n in range(first, min(last, first + ROWS - 1) + 1)]
        return {"columns": list(one.columns), "rows": rows, "row_keys": [f"r{n}" for n in range(1, len(rows) + 1)]}

    @staticmethod
    def _map(one: Map, run: _Run) -> dict:
        pins = []
        for n, (label, place, lat, lon) in enumerate(one.pins, 1):
            if place is not None:
                found = _place(place.work(run, 80))
                spot, name = (found.lat, found.lon), found.name
            else:
                spot, name = (run.figure(lat), run.figure(lon)), f"Point {n}"
            if not (-90 <= spot[0] <= 90 and -180 <= spot[1] <= 180):
                raise FormulaError(f"{name} is not on the globe.")
            pins.append({"id": f"p{n}", "label": label.work(run) or name[:60], "lat": spot[0], "lon": spot[1]})
        return {"pins": pins, "routes": [{"from_pin": f"p{a + 1}", "to_pin": f"p{b + 1}"} for a, b in one.routes
                                         if (pins[a]["lat"], pins[a]["lon"]) != (pins[b]["lat"], pins[b]["lon"])]}

    def words(self, most: int = 6) -> str:
        """The figures in one line, with what they rest on: for a model, and for her to say."""
        figures = next((one.payload["items"] for one in self.results() if one.component == "stats"), [])
        return "; ".join(f"{item['label']}: {item['value']}{' ' + item['unit'] if item.get('unit') else ''}" + (f" ({item['note']})" if item["value"] == "—" else "") for item in figures[:most])

    def stands_at(self) -> str:
        return ", ".join(f"{one.label} {'not filled in' if isinstance(self.at[one.id], FormulaError) else one.said(self.at[one.id])}" for one in self.app.inputs)

    def troubles(self) -> list[str]:
        """What cannot be worked out as it stands: told to whoever wrote the app."""
        out = []
        for one in self.results():
            if one.trouble:
                out.append(f"{one.title or one.component}: {one.trouble}")
            for item in (one.payload or {}).get("items", ()):
                if item["value"] == "—":
                    out.append(f"{item['label']}: {item['note']}")
        return out


def _tidy(value: float) -> float:
    """A figure short enough to be a point's name on an axis."""
    return float(f"{value:.7g}")
