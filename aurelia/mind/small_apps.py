"""The small apps she has ready, and the words that ask for them: "make me a trip calculator from Lisbon to Porto",
"a loan calculator for 200,000 at 4% over 25 years", "a frequency slider", "a unit converter for weight", "a bill splitter".

Each is written as a model would write one (``apps.py``), so they show what an app can be, and need no model.
Nothing here knows today's prices or rates: what is typed in at first is a round figure to be changed, and says so.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .sums import _COUNT, _UNITS, number

_SIGN = {"€": "€", "$": "$", "£": "£", "¥": "¥"}
MONEY = {"id": "currency", "label": "Currency", "kind": "choice", "options": list(_SIGN), "value": "€"}


def trip(start: str = "", end: str = "", people: int = 2) -> dict:
    return {
        "title": "Trip cost", "note": "The road is guessed from the straight line, and prices are round figures: put in your own.",
        "inputs": [
            {"id": "from", "label": "From", "kind": "text", "value": start},
            {"id": "to", "label": "To", "kind": "text", "value": end},
            {"id": "people", "label": "People", "kind": "slider", "min": 1, "max": 9, "step": 1, "value": people},
            {"id": "nights", "label": "Nights", "kind": "slider", "min": 0, "max": 21, "step": 1, "value": 2},
            {"id": "use", "label": "Fuel per 100 km", "kind": "slider", "min": 3, "max": 16, "step": 0.5, "value": 6.5, "unit": "l"},
            {"id": "back", "label": "There and back", "kind": "switch", "value": True},
            {"id": "fuel", "label": "Fuel, a litre", "kind": "number", "min": 0, "max": 100000, "value": 1.7},
            {"id": "tolls", "label": "Tolls, one way", "kind": "number", "min": 0, "max": 1e9, "value": 0},
            {"id": "room", "label": "Room for two, a night", "kind": "number", "min": 0, "max": 1e9, "value": 90},
            {"id": "food", "label": "Food, a person a day", "kind": "number", "min": 0, "max": 1e9, "value": 30}, MONEY],
        "values": [
            {"id": "line", "formula": "distance(from, to)"}, {"id": "road", "formula": "line * if(line < 30, 1.4, 1.2)"},     # what roads usually are longer
            {"id": "ways", "formula": "if(back, 2, 1)"}, {"id": "rooms", "formula": "ceil(people / 2)"},
            {"id": "driving", "formula": "road * ways / 100 * use * fuel"}, {"id": "toll", "formula": "tolls * ways"},
            {"id": "sleeping", "formula": "nights * rooms * room"}, {"id": "eating", "formula": "(nights + 1) * people * food"},
            {"id": "total", "formula": "driving + toll + sleeping + eating"}],
        "outputs": [
            {"kind": "figure", "label": "In all", "formula": "total", "unit": "=currency", "places": 0},
            {"kind": "figure", "label": "Each", "formula": "total / people", "unit": "=currency", "places": 0},
            {"kind": "figure", "label": "By road, one way", "formula": "road", "unit": "km", "places": 0, "note": "=\"about; \" & text(line, 0) & \" km in a straight line\""},
            {"kind": "figure", "label": "Driving, one way", "formula": "floor(road / 85) & \" h \" & text(floor(road / 85 % 1 * 60), 0) & \" min\"", "note": "about, at 85 km/h with stops left out"},
            {"kind": "map", "label": "The way", "points": ["from", "to"], "routes": True},
            {"kind": "chart", "label": "What it goes on", "style": "bar", "unit": "=currency", "series": [
                {"label": "Fuel", "formula": "driving"}, {"label": "Tolls", "formula": "toll"}, {"label": "Rooms", "formula": "sleeping"}, {"label": "Food", "formula": "eating"}]}]}


def frequency(hertz: float = 440.0) -> dict:
    return {
        "title": "Frequency", "note": "Drawn, not played.",
        "inputs": [
            {"id": "hz", "label": "Frequency", "kind": "slider", "scale": "log", "min": 20, "max": 20000, "value": hertz, "unit": "Hz"},
            {"id": "loud", "label": "Loudness", "kind": "slider", "min": 0, "max": 1, "step": 0.05, "value": 0.8},
            {"id": "shape", "label": "Shape", "kind": "choice", "options": ["sine", "square", "triangle", "saw"], "value": "sine"},
            {"id": "span", "label": "Shown", "kind": "slider", "min": 1, "max": 50, "step": 1, "value": 10, "unit": "ms"}],
        "outputs": [
            {"kind": "figure", "label": "Nearest note", "formula": "note(hz)"},
            {"kind": "figure", "label": "One wave lasts", "formula": "1000 / hz", "unit": "ms", "places": 3},
            {"kind": "figure", "label": "Its length in air", "formula": "343 / hz", "unit": "m", "places": 2},
            {"kind": "chart", "label": "Wave", "points": 120, "x": {"name": "ms", "from": 0, "to": "min(span, 8000 / hz)", "label": "milliseconds"},       # never more waves than the points can draw
             "series": [{"label": "Wave", "formula": "loud * if(shape == \"sine\", sin(2 * pi * hz * ms / 1000), if(shape == \"square\", if(hz * ms / 1000 % 1 < 0.5, 1, -1), "
                                                     "if(shape == \"saw\", 2 * (hz * ms / 1000 % 1) - 1, 1 - 4 * abs((hz * ms / 1000 + 0.75) % 1 - 0.5))))"}]}]}


_SHOWN = {"length": ("mm", "cm", "m", "km", "inch", "ft", "yd", "mi"), "weight": ("g", "kg", "t", "oz", "lb", "st"), "volume": ("ml", "cl", "l", "cup", "pt", "gal"),
          "speed": ("m/s", "km/h", "mph", "kn"), "heat": ("c", "f", "k")}
_WRITTEN = {"c": "°C", "f": "°F", "k": "K"}
_ALSO = {"temperature": "heat", "mass": "weight", "distance": "length", "distances": "length", "height": "length", "weights": "weight", "lengths": "length", "temperatures": "heat", "speeds": "speed", "volumes": "volume"}


def units(kind: str = "length", amount: float = 1.0, source: str = "", target: str = "") -> dict:
    """``source`` and ``target`` as anyone writes a unit; they settle what kind it is."""
    known = [_UNITS[u.lower()] for u in (source, target) if u and u.lower() in _UNITS]
    kind = known[0][0] if known else kind
    names = _SHOWN[kind]
    settled = [u for u in (_UNITS[x.lower()][2] if x and x.lower() in _UNITS else "" for x in (source, target))]
    first = settled[0] if settled[0] in names else next(n for n in (("km", "kg", "l", "km/h", "c") + names) if n in names and n != settled[1])
    second = settled[1] if settled[1] in names and settled[1] != first else next(n for n in (("mi", "lb", "gal", "mph", "f", "km", "kg") + names) if n in names and n != first)
    options = [{"label": _WRITTEN.get(name, name), "value": name} for name in names]
    return {
        "title": {"heat": "Temperature"}.get(kind, kind.capitalize()) + " converter",
        "inputs": [{"id": "amount", "label": "Amount", "kind": "number", "value": amount}, {"id": "source", "label": "From", "kind": "choice", "options": options, "value": first},
                   {"id": "target", "label": "To", "kind": "choice", "options": options, "value": second}],
        "outputs": [
            {"kind": "figure", "label": "Comes to", "formula": "convert(amount, source, target)", "unit": "=" + _spell("target", names), "places": 4 if kind != "heat" else 1},
            {"kind": "table", "label": "In the others", "columns": ["Unit", "Amount"], "places": 4 if kind != "heat" else 1,
             "rows": [[_WRITTEN.get(name, name), f"=convert(amount, source, \"{name}\")"] for name in names]}]}


def _spell(which: str, names: tuple[str, ...]) -> str:
    if "c" not in names:
        return which
    return f"if({which} == \"c\", \"°C\", if({which} == \"f\", \"°F\", \"K\"))"


def loan(amount: float = 200_000, rate: float = 4.0, years: float = 25, sign: str = "€") -> dict:
    return {
        "title": "Loan", "note": "The same sum every month, the rate fixed, no fees.",
        "inputs": [{"id": "amount", "label": "Borrowed", "kind": "number", "min": 0, "max": 1e12, "value": amount},
                   {"id": "rate", "label": "Rate a year", "kind": "slider", "min": 0, "max": max(15, min(100, rate)), "step": 0.05, "value": rate, "unit": "%"},
                   {"id": "years", "label": "Years", "kind": "slider", "min": 1, "max": 40, "step": 1, "value": years}, {**MONEY, "value": sign if sign in _SIGN else "€"}],
        "values": [{"id": "month", "formula": "rate / 1200"}, {"id": "months", "formula": "years * 12"},
                   {"id": "pay", "formula": "if(month == 0, amount / months, amount * month / (1 - (1 + month) ^ -months))"}],
        "outputs": [
            {"kind": "figure", "label": "Every month", "formula": "pay", "unit": "=currency", "places": 2},
            {"kind": "figure", "label": "Paid back in all", "formula": "pay * months", "unit": "=currency", "places": 0},
            {"kind": "figure", "label": "Of that, interest", "formula": "pay * months - amount", "unit": "=currency", "places": 0},
            {"kind": "chart", "label": "Still owed", "style": "area", "points": 41, "x": {"name": "year", "from": 0, "to": "years", "label": "years"}, "unit": "=currency",
             "series": [{"label": "Still owed", "formula": "round(max(0, if(month == 0, amount * (1 - year / years), amount * (1 + month) ^ (12 * year) - pay * ((1 + month) ^ (12 * year) - 1) / month)), 2)"}]}]}


def split(bill: float = 80, people: int = 4, tip: float = 10, sign: str = "€") -> dict:
    return {
        "title": "Bill split",
        "inputs": [{"id": "bill", "label": "Bill", "kind": "number", "min": 0, "max": 1e12, "value": bill}, {"id": "people", "label": "People", "kind": "slider", "min": 1, "max": max(12, min(100, people)), "step": 1, "value": people},
                   {"id": "tip", "label": "Tip", "kind": "slider", "min": 0, "max": max(30, min(100, tip)), "step": 1, "value": tip, "unit": "%"},
                   {"id": "whole", "label": "Round each up", "kind": "switch", "value": False}, {**MONEY, "value": sign if sign in _SIGN else "€"}],
        "values": [{"id": "all", "formula": "bill * (1 + tip / 100)"}, {"id": "each", "formula": "if(whole, ceil(all / people - 0.000001), all / people)"}],
        "outputs": [{"kind": "figure", "label": "Each", "formula": "each", "unit": "=currency", "places": 2},
                    {"kind": "figure", "label": "In all", "formula": "each * people", "unit": "=currency", "places": 2},
                    {"kind": "figure", "label": "Of that, tip", "formula": "each * people - bill", "unit": "=currency", "places": 2}]}


READY = {"trip": trip, "frequency": frequency, "units": units, "loan": loan, "split": split}

# -- the words that ask for one -------------------------------------------------------------------------------------------
_TOOL = r"(?:calculator|calc|app|tool|planner|estimator|widget|card)"
#: Without "open": that starts the program of that name.
_ASK = r"(?:(?:make|build|give|show|get|bring|pull|put|start|create|spin|whip)(?: me| us)?(?: up)? |i (?:need|want) |let me (?:have|see) )?(?:an? |the |my |that |your )?(?:small |little |quick |simple |new )?"
_TRIP = re.compile(rf"{_ASK}(?:road ?trip|trip|travel|journey|travel cost|driving cost|fuel cost)(?: costs?)? {_TOOL}\b(.*)", re.IGNORECASE)
_WAVE = re.compile(rf"{_ASK}(?:(?:frequency|wave ?form|sound ?wave|sine wave|tone|pitch|oscillator)(?: (?:and|or|/) ?(?:frequency|wave ?form))?|frequency/waveform)(?: (?:slider|visuali[sz]er|{_TOOL}))\b(.*)", re.IGNORECASE)
_UNIT = re.compile(rf"{_ASK}(?:(unit|units|length|distance|weight|mass|volume|speed|temperature|height) (?:converter|conversion (?:calculator|tool|app|table)|calculator)|converter)\b(.*)", re.IGNORECASE)
_LOAN = re.compile(rf"{_ASK}(?:loan|mortgage|credit|car loan|home loan|instal?lment|repayment) {_TOOL}\b(.*)", re.IGNORECASE)
_SPLIT = re.compile(rf"{_ASK}(?:(?:bill|check|tab|cost|tip|dinner)?[ -]?(?:split(?:ter|ting)?|splitter)(?: (?:the )?(?:bill|check|tab))?(?: {_TOOL})?|(?:tip|gratuity) {_TOOL})\b(.*)", re.IGNORECASE)
_N = r"(\d[\d,]*(?:\.\d+)?)"


def _money_in(text: str) -> tuple[Optional[float], str]:
    found = re.search(rf"([€$£¥])?\s?{_N}\s?(k|m|thousand|million)?\b(?!\s?(?:%|per ?cent|years?|yrs?|months?|people|persons?|of us|ways|hz|hertz|khz))\s?([€$£¥])?", text, re.IGNORECASE)
    if not found:
        return None, ""
    return number(found[2]) * {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get((found[3] or "").lower(), 1), found[1] or found[4] or ""


def _with(pattern: str, text: str) -> Optional[float]:
    found = re.search(pattern, text, re.IGNORECASE)
    return number(found[1]) if found else None


def _shares(text: str) -> tuple[str, Optional[float]]:
    """How many people, and the rest of the text without that figure, so it is not taken for the amount."""
    counts, heads = "|".join(name for name in _COUNT if len(name) > 2 and name != "half") + r"|\d{1,3}", r"(?:of us|people|persons|ways|friends)"
    for pattern in (rf"(?:(?:between|among|amongst|by|for|with) )?({counts}) {heads}\b", rf"(?:between|among|amongst|by) ({counts})\b", rf"for ({counts})$"):
        if found := re.search(pattern, text, re.IGNORECASE):
            told = found[1].lower()
            return f"{text[:found.start()].rstrip()} {text[found.end():].lstrip()}".strip(), float(_COUNT.get(told) or number(told))
    return text, None


def asked(text: str) -> Optional[dict[str, Any]]:
    """The description of the ready app that these words ask for, with what they already say put in. None when they ask for none."""
    said = re.sub(r"[\s.!?]+$", "", " ".join(text.split()))
    if len(said) > 160:
        return None
    if found := _TRIP.fullmatch(said):
        rest, people = _shares(found[1])
        ways = re.search(r"\bfrom (.{2,50}?) to (.{2,50}?)$|\bto (.{2,50}?) from (.{2,50}?)$|\bbetween (.{2,50}?) and (.{2,50}?)$|\bto (.{2,50}?)$", rest.strip(" ,"), re.IGNORECASE)
        start, end = ("", "") if not ways else (ways[1], ways[2]) if ways[1] else (ways[4], ways[3]) if ways[3] else (ways[5], ways[6]) if ways[5] else ("", ways[7])
        if rest.strip(" ,") and not ways:
            return None                             # more was said than this app can hold: that is for a model
        return trip(*(_title(place) for place in (start, end)), people=int(max(1, min(9, people or 2))))
    if found := _WAVE.fullmatch(said):
        hertz = re.search(rf"{_N}\s?(k)?(?:hz|hertz)?", found[1], re.IGNORECASE)
        return frequency(number(hertz[1]) * (1000 if hertz[2] else 1) if hertz else 440.0) if hertz or not found[1].strip() else None
    if found := _UNIT.fullmatch(said):
        kind, rest = (found[1] or "").lower(), found[2].strip()
        if about := re.fullmatch(r"for (\w+)", rest, re.IGNORECASE):
            kind, rest = about[1].lower(), ""
        kind = _ALSO.get(kind, kind)
        pair = re.fullmatch(rf"(?:(?:for|from) )?{_N}? ?([\w/°]+) (?:to|into|in|and) ([\w/°]+)", rest, re.IGNORECASE)
        if pair:
            a, b = (_UNITS.get(unit.lower()) for unit in (pair[2], pair[3]))
            return units(amount=number(pair[1]) if pair[1] else 1.0, source=pair[2], target=pair[3]) if a and b and a[0] == b[0] else None
        return units(kind if kind in _SHOWN else "length") if not rest and (kind in _SHOWN or kind in ("unit", "units", "")) else None
    if found := _LOAN.fullmatch(said):
        rate, years = _with(rf"{_N}\s?(?:%|per ?cent)", found[1]), _with(rf"{_N}[ -]?(?:years?|yrs?)", found[1])
        amount, sign = _money_in(found[1])
        return loan(amount if amount is not None else 200_000, min(100, rate) if rate is not None else 4.0, max(1, min(40, years or 25)), sign or "€")
    if found := _SPLIT.fullmatch(said):
        rest, people = _shares(found[1])
        tip = _with(rf"{_N}\s?(?:%|per ?cent)", rest)
        amount, sign = _money_in(rest)
        if amount is None and people is None and found[1].strip():
            return None
        if not re.search(r"calc|app|tool|widget|card|splitter|splitting", said, re.IGNORECASE):
            return None                             # "split the bill" is a sum on what is under the reticle, which she does already
        return split(amount if amount is not None else 80, int(max(1, min(100, people or 4))), min(100, tip) if tip is not None else 10, sign or "€")
    return None


def _title(place: str) -> str:
    place = re.sub(r"^(?:the |my )", "", place.strip(" .,"), flags=re.IGNORECASE)
    return " ".join(word if any(c.isupper() for c in word) else word.capitalize() for word in place.split())
