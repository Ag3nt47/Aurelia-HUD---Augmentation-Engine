"""Sums on what is under the reticle: a share of an amount, a total, a bill split, one unit in another, the days
until a date, and plain arithmetic. Worked out here, exactly, with or without a model: a model guesses at figures.

Nothing here knows today's exchange rates, so one currency is never turned into another.
"""

from __future__ import annotations

import ast
import operator
import re
from datetime import datetime, timedelta
from typing import Optional

from .understanding import MONEY

_N = r"\d[\d,]*(?:\.\d+)?"
_IT = r"(?:this|that|it|these|those|them|the (?:price|amount|total|sum|budget|bill|cost|fare|figure|number))"
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a": 1, "an": 1, "one": 1, "half": 0.5}

_SHARE = re.compile(rf"(?:what(?:'s| is)|how much is|give me|work out|calculate)?\s*({_N})\s?(?:%|percent|per cent)\s+(?:of|on)\s+(?:({_N})|{_IT})\??$", re.I)
_TIP = re.compile(rf"(?:what(?:'s| is)|how much is|add|plus|with|include|including|and)?\s*(?:an? )?({_N})\s?(?:%|percent|per cent)\s+(tip|tax|vat|service|gratuity|interest|more|extra|on top)(?:\s+(?:on|to|for)\s+{_IT})?\??$", re.I)
_OFF = re.compile(rf"(?:what(?:'s| is)|how much is|take|less|minus)?\s*(?:{_IT}\s+)?(?:with |at |less |minus |after )?({_N})\s?(?:%|percent|per cent)\s+(?:off|less|discount|cheaper)(?:\s+(?:of|on|from)\s+{_IT})?\??$", re.I)
_TOTAL = re.compile(rf"(?:add|sum|total) (?:{_IT}|it all|all of (?:it|them|these))(?: up)?|add up {_IT}|(?:what(?:'s| is|'s| does) )?(?:the |that |it |this )?(?:total|sum|come to|add up to)(?: of {_IT})?(?: (?:here|in all|altogether))?|"
                    rf"how much (?:is|are) (?:{_IT}|all (?:of )?(?:this|that|these)) (?:in all|altogether|in total|together)|how much (?:in all|altogether|in total)", re.I)
_SPLIT = re.compile(rf"(?:split|divide|share) (?:{_IT} )?(?:by|between|among|amongst|into|across|over|in) (\d+|{'|'.join(_COUNT)})(?: (?:of us|people|persons|ways|parts|friends))?|(?:what(?:'s| is)|how much is) {_IT} (?:each|per person|a head)(?: for (\d+))?", re.I)
_PLAIN = re.compile(r"(?:what(?:'s| is)|how much is|calculate|compute|work out)?\s*([-+*/x×÷^().\d\s,]*\d[-+*/x×÷^().\d\s,]*)\s*(?:=\s*)?\??$", re.I)
_UNTIL = re.compile(rf"how (?:long|many (?:days|weeks|nights|hours|sleeps)|far (?:off|away)|soon)(?: (?:is it|is that|are there|do i have|is left|have we got))?(?: (until|till|to|before|since|from|ago was|is|was))? ?(?:{_IT}|then|the date)?\??$|when is (?:this|that)\??$|how long ago (?:was|is) (?:this|that|it)\??$", re.I)

#: name -> (what it measures, how many of the first unit in the table one of it is)
_UNITS: dict[str, tuple[str, float]] = {}
for _kind, _table in {"length": {"mm millimetre millimeter millimetres millimeters": 0.001, "cm centimetre centimeter centimetres centimeters": 0.01,
                                 "m metre meter metres meters": 1.0, "km kilometre kilometer kilometres kilometers": 1000.0, "inch inches": 0.0254,
                                 "ft foot feet": 0.3048, "yd yard yards": 0.9144, "mi mile miles": 1609.344, "nmi nautical-mile nautical-miles": 1852.0},
                      "weight": {"mg": 1e-6, "g gram grams gramme grammes": 0.001, "kg kilo kilos kilogram kilograms": 1.0, "t tonne tonnes": 1000.0,
                                 "oz ounce ounces": 0.028349523125, "lb lbs pound pounds": 0.45359237, "st stone stones": 6.35029318},
                      "volume": {"ml millilitre milliliter millilitres milliliters": 0.001, "cl": 0.01, "l litre liter litres liters": 1.0,
                                 "gal gallon gallons": 3.785411784, "pt pint pints": 0.473176473, "cup cups": 0.2365882365},
                      "speed": {"m/s": 1.0, "km/h kph kmh": 1 / 3.6, "mph": 0.44704, "kn knot knots": 1852 / 3600},
                      "heat": {"c celsius centigrade °c": 1.0, "f fahrenheit °f": 1.0, "k kelvin": 1.0}}.items():
    for _names, _factor in _table.items():
        for _name in _names.split():
            _UNITS[_name.replace("-", " ")] = (_kind, _factor, _names.split()[0])
_UNIT = "|".join(sorted((re.escape(name) for name in _UNITS), key=len, reverse=True))
_SHORT = {"m", "t", "l", "g", "k", "c", "f", "st", "pt", "cl", "mg", "cup"}       # too short to be taken for a unit after "in"
_QUANTITY = re.compile(rf"(?<![\w$€£¥₹.,])(-?{_N})\s?(?:°\s?|degrees? )?({_UNIT})(?![\w/])", re.I)
_CONVERT = re.compile(rf"(?:convert|change|turn|what(?:'s| is)|how (?:much|many|far|long|heavy|hot|cold|fast|tall|big) is|and)?\s*(?:(-?{_N})\s?(?:°\s?|degrees? )?({_UNIT})|{_IT})?\s*"
                      rf"(?:in|to|into|as)\s+(?:degrees? )?({_UNIT})\??$", re.I)

_SAYINGS = {"9/11", "24/7", "50/50", "20/20", "7/7", "4/20", "3/11", "365/24/7", "24/7/365"}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def number(text: str) -> float:
    return float(text.replace(",", ""))


def plain(value: float, places: int = 2) -> str:
    """A figure as one writes it: 1,200 and 8.05, never 8.0500000001."""
    if abs(value) >= 1e15 or value != value:
        return "too large to write"
    shown = f"{value:,.{places}f}"
    return shown.rstrip("0").rstrip(".") if "." in shown else shown


def money(text: str) -> list[tuple[float, str, bool]]:
    """The amounts in a text: how much, in what, and whether the sign stands in front."""
    out = []
    for found in MONEY.finditer(text or ""):
        said = found.group().strip()
        figure = re.search(_N, said)
        if not figure:
            continue
        value = number(figure.group())
        tail = said[figure.end():].strip().lower()
        scale = next((times for word, times in (("billion", 1e9), ("bn", 1e9), ("million", 1e6), ("m", 1e6), ("k", 1e3)) if re.match(rf"{word}\b", tail)), 1)
        sign = said[:figure.start()].strip()
        after = "" if sign else re.sub(r"^(?:billion|bn|million|m|k)\b\s*", "", said[figure.end():].strip(), flags=re.I)
        out.append((value * scale, sign or after, bool(sign) and not sign.isalpha()))
    return out


def _money_said(value: float, unit: str, front: bool) -> str:
    figure = plain(value)
    if "." in figure and len(figure.split(".")[1]) == 1:
        figure += "0"                   # $7.5 is written $7.50
    return f"{unit}{figure}" if front else f"{unit} {figure}".strip() if unit.isupper() else f"{figure} {unit}".strip()


def _the_amount(thing: str, sentence: str, box: str) -> tuple[Optional[tuple[float, str, bool]], str]:
    """The amount that "this" means: the one under the reticle, or the only one on its line, or the only one in its box."""
    for text in (thing, sentence, box):
        found = money(text)
        if len(found) == 1 or found and text is thing:
            return found[0], ""
        if len(found) > 1:
            listed = ", ".join(_money_said(*one) for one in found[:5])
            return None, f"There are {len(found)} amounts here: {listed}. Rest on the one you mean."
    bare = re.fullmatch(rf"\s*({_N})\s*", thing or "")
    if bare:
        return (number(bare.group(1)), "", False), ""
    return None, "I see no amount there. Rest the reticle on the figure and ask again."


def _work_out(text: str) -> Optional[float]:
    """Plain arithmetic, and nothing but: figures, brackets, and the four signs and powers."""
    if text.strip() in _SAYINGS or re.fullmatch(r"\s*\d{3,}-\d{3,}\s*", text):
        return None                     # "what is 9/11" asks about a day, and 1914-1918 are years
    text = text.replace(",", "").replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**")
    if not re.search(r"\d\s*(?:[-+*/]|\*\*)\s*[\d(.-]", text) or len(text) > 120:
        return None

    def value(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = value(node.left), value(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 64 or abs(left) > 1e9):
                raise ValueError("too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](value(node.operand))
        raise ValueError("not a sum")
    try:
        return value(ast.parse(text.strip(), mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return None


def _turn(value: float, source: str, target: str) -> Optional[tuple[float, str, str]]:
    a, b = _UNITS.get(source.lower()), _UNITS.get(target.lower())
    if not a or not b or a[0] != b[0]:
        return None
    if a[0] == "heat":
        kelvin = {"c": value + 273.15, "f": (value - 32) * 5 / 9 + 273.15, "k": value}[a[2]]
        out = {"c": kelvin - 273.15, "f": (kelvin - 273.15) * 9 / 5 + 32, "k": kelvin}[b[2]]
        names = {"c": "°C", "f": "°F", "k": "K"}
        return out, names[a[2]], names[b[2]]
    return value * a[1] / b[1], a[2], b[2]


def _apart(when: datetime, now: datetime, timed: bool) -> str:
    day = f"{when:%A} {when.day} {when:%B}" + (f" {when.year}" if when.year != now.year else "")
    days = (when.date() - now.date()).days
    if days == 0:
        if not timed:
            return f"That is today, {day}."
        minutes = round((when - now).total_seconds() / 60)
        span = f"{abs(minutes) // 60} h {abs(minutes) % 60} min" if abs(minutes) >= 60 else f"{abs(minutes)} minutes"
        return f"That is in {span}, at {when:%H:%M} today." if minutes >= 0 else f"That was {span} ago, at {when:%H:%M} today."
    count = abs(days)
    span = "1 day" if count == 1 else f"{count} days"
    if count >= 14:
        weeks, rest = divmod(count, 7)
        span += f" ({weeks} weeks{f' and {rest} day' + ('s' if rest != 1 else '') if rest else ''})"
    return f"That is in {span}, on {day}." if days > 0 else f"That was {span} ago, on {day}."


def answer(text: str, thing: str = "", sentence: str = "", box: str = "", now: Optional[datetime] = None) -> Optional[list[str]]:
    """What to say to a question that is a sum, or None when it is no sum."""
    asked = " ".join(text.strip().split()).rstrip(". !")
    if not asked or len(asked) > 160:
        return None
    if found := _SHARE.fullmatch(asked):
        share = number(found.group(1))
        if found.group(2):
            return [f"{plain(share)}% of {plain(number(found.group(2)))} is {plain(share / 100 * number(found.group(2)))}."]
        amount, trouble = _the_amount(thing, sentence, box)
        return [trouble] if amount is None else [f"{plain(share)}% of {_money_said(*amount)} is {_money_said(share / 100 * amount[0], *amount[1:])}."]
    if (found := _TIP.fullmatch(asked)) or (off := _OFF.fullmatch(asked)):
        share = number((found or off).group(1))
        amount, trouble = _the_amount(thing, sentence, box)
        if amount is None:
            return [trouble]
        part = share / 100 * amount[0]
        if found:
            what = {"vat": "VAT", "extra": "more", "on top": "more"}.get(found.group(2).lower(), found.group(2).lower())
            return [f"{plain(share)}% {what} on {_money_said(*amount)} is {_money_said(part, *amount[1:])}, which makes {_money_said(amount[0] + part, *amount[1:])}."]
        return [f"{plain(share)}% off {_money_said(*amount)} takes {_money_said(part, *amount[1:])} away and leaves {_money_said(amount[0] - part, *amount[1:])}."]
    if found := _SPLIT.fullmatch(asked):
        by = found.group(1) or found.group(2)
        if by is None:
            return ["Between how many? Say split it by four, for one."]
        parts = float(_COUNT.get(by.lower(), 0) or by)
        amount, trouble = _the_amount(thing, sentence, box)
        if amount is None:
            return [trouble]
        return ["I cannot split by nothing."] if parts <= 0 else [f"{_money_said(*amount)} between {plain(parts)} is {_money_said(amount[0] / parts, *amount[1:])} each."]
    if _TOTAL.fullmatch(asked):
        found = money(box) or money(sentence)
        if len(found) < 2:
            if re.fullmatch(r"sum (?:(?:it|this|that)(?: all)? )?up[?.!\s]*", asked, re.IGNORECASE):
                return None                 # with nothing to add up, "sum it up" asks for the short of it
            return ["I see fewer than two amounts here to add up. Rest the reticle in the list or the paragraph that holds them."]
        kinds: dict[tuple[str, bool], list[float]] = {}
        for value, unit, front in found:
            kinds.setdefault((unit, front), []).append(value)
        sums = [f"{_money_said(sum(values), unit, front)} from {len(values)} amount{'s' if len(values) != 1 else ''}" for (unit, front), values in kinds.items()]
        if len(kinds) == 1:
            (unit, front), values = next(iter(kinds.items()))
            return [f"{len(values)} amounts here add up to {_money_said(sum(values), unit, front)}: {' + '.join(_money_said(v, unit, front) for v in values[:8])}{' and more' if len(values) > 8 else ''}."]
        return [f"They are in {len(kinds)} currencies, which I do not add to one another: {'; '.join(sums)}."]
    if found := _CONVERT.fullmatch(asked):
        target = found.group(3)
        given = (found.group(1), found.group(2)) if found.group(1) else None
        if given is None:
            if target.lower() in _SHORT and not re.search(rf"\b{_IT}\b", asked, re.I):
                return None                 # "what is in it", "put it in a cup"
            near = next((q for src in (thing, sentence, box) for q in _QUANTITY.finditer(src or "") if _turn(number(q.group(1)), q.group(2), target)), None)
            if near is None:
                has = next((q for src in (thing, sentence, box) for q in _QUANTITY.finditer(src or "")), None)
                if has is None:
                    return None if not re.search(rf"\b{_IT}\b", asked, re.I) else ["I see no measure there. Rest the reticle on the figure with its unit and ask again."]
                return [f"{has.group().strip()} is a {_UNITS[has.group(2).lower()][0]}, and {target} measures {_UNITS[target.lower()][0]}: one cannot be turned into the other."]
            given = (near.group(1), near.group(2))
        turned = _turn(number(given[0]), given[1], target)
        if turned is None:
            return [f"{given[1]} measures {_UNITS[given[1].lower()][0]} and {target} measures {_UNITS[target.lower()][0]}: one cannot be turned into the other."]
        value, source, to = turned
        tight = to.startswith("°") or source.startswith("°")
        return [f"{plain(number(given[0]))}{'' if tight else ' '}{source} is {plain(value, 1 if tight or abs(value) >= 100 else 2)}{'' if tight else ' '}{to}."]
    if _UNTIL.fullmatch(asked):
        from .agenda import read_when
        now = now or datetime.now()
        for source in (thing, sentence):
            try:
                when = read_when(source or "", now)
            except (TypeError, ValueError):
                when = None
            if when:
                at = when[0].replace(tzinfo=None) if now.tzinfo is None else when[0]
                return [_apart(at, now, when[1])]
        return ["I see no date there. Rest the reticle on the date and ask again."]
    if (found := _PLAIN.fullmatch(asked)) and (value := _work_out(found.group(1))) is not None:
        return [f"{found.group(1).strip().rstrip('=').strip()} = {plain(value, 6 if abs(value) < 1 else 4)}."]
    return None


# -- timers -------------------------------------------------------------------------------------------
_SPAN = re.compile(rf"({_N}|an?|one|two|three|four|five|six|seven|eight|nine|ten|half an?|a quarter of an?|a couple of|a few)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", re.I)


def span(text: str) -> Optional[timedelta]:
    """"an hour and 20 minutes", "90 seconds", "half an hour": how long that is."""
    seconds = 0.0
    for count, unit in _SPAN.findall(text or ""):
        count = count.lower()
        much = {"half a": 0.5, "half an": 0.5, "a quarter of a": 0.25, "a quarter of an": 0.25, "a couple of": 2, "a few": 3}.get(count) or _COUNT.get(count) or number(count)
        seconds += much * (3600 if unit[0].lower() == "h" else 60 if unit[0].lower() == "m" else 1)
    return timedelta(seconds=seconds) if 0 < seconds <= 24 * 3600 else None


def span_said(left: timedelta) -> str:
    seconds = max(0, round(left.total_seconds()))
    hours, minutes, rest = seconds // 3600, seconds % 3600 // 60, seconds % 60
    parts = [f"{hours} hour{'s' if hours != 1 else ''}" if hours else "", f"{minutes} minute{'s' if minutes != 1 else ''}" if minutes else "",
             f"{rest} second{'s' if rest != 1 else ''}" if rest and not hours and minutes < 5 else ""]
    return " and ".join(p for p in parts if p) or "no time"
