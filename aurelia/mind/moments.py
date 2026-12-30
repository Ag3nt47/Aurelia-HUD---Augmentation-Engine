"""Which stretch of the past is meant: "on Tuesday", "this morning", "yesterday afternoon", "last week", "before lunch".

Always looks back. A day of the week is the last one there was, and never today: today is called today. Worked out in the
computer's own time, so a day has as many hours as it had.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "couple of": 2, "a couple of": 2, "few": 3, "a few": 3}
#: The parts of a day, in hours from its midnight. Late at night still belongs to the evening before.
_PARTS = {"morning": (5, 12), "lunchtime": (12, 14), "lunch": (12, 14), "noon": (11.5, 13), "midday": (11.5, 13), "afternoon": (12, 18), "evening": (17, 24), "tonight": (17, 28), "night": (19, 28)}

_N = r"(?:\d{1,3}|a couple of|a few|couple of|few|" + "|".join(k for k in _NUMBERS if " " not in k and k != "few") + ")"
_PART = "|".join(part for part in _PARTS if part != "tonight")
_DAY = "|".join(_DAYS)
_MONTH = "|".join(f"{m[:3]}(?:{m[3:]})?" if len(m) > 3 else m for m in _MONTHS)
_UNIT = r"minutes?|mins?|hours?|days?|weeks?|months?"
_CLOCK = r"(?P<{0}h>\d{{1,2}})(?::(?P<{0}m>\d\d))?\s?(?P<{0}p>am|pm|a\.m\.|p\.m\.|o['’]?clock)?"

#: Each kind of time word. The first that fits anywhere in the sentence is what is meant; the longer ones come first.
_WAYS = tuple((name, re.compile(rf"(?<![\w-])(?:{pattern})(?![\w-])", re.IGNORECASE)) for name, pattern in (
    ("lasting", rf"(?:in |over |during |within |from )?(?:the |my )?(?:last|past|previous) (?:(?P<n>{_N}) )?(?P<unit>minutes?|mins?|hours?|days)|(?:in |over |during |within )?(?:the |my )?(?:last|past|previous) (?P<n2>{_N}) (?P<unit2>weeks?|months?)"),
    ("ago", rf"(?:about |around |some |from )?(?P<n>{_N}) (?P<unit>{_UNIT}) (?:ago|back|earlier)"),
    ("half", r"(?:about |around |from )?half an hour ago|(?:in )?the last half(?: an)? hour"),
    ("between", rf"(?:between|from) {_CLOCK.format('a')} (?:and|to|until|till) {_CLOCK.format('b')}"),
    ("lastnight", r"(?:from |during )?last night"),
    ("dayafter", rf"(?:from |on )?the day before yesterday(?:(?: in the| at)? (?P<part>{_PART}))?"),
    ("yesterday", rf"(?:from |since )?yesterday(?:(?:'s)?(?: in the| at)? (?P<part>{_PART}))?"),
    ("today", rf"(?:from |on )?(?:earlier |late |later )?(?:today|this day)(?:(?:'s)?(?: in the| at)? (?P<part>{_PART}))?|earlier on|just now|(?:from )?(?:earlier |late )?this (?P<part2>{_PART})|(?:from )?tonight"),
    ("weekend", r"(?:from |on |over |at )?(?:the |last |this |this past )?weekend"),
    ("week", r"(?:from |in |during |earlier |sometime )?(?P<which>this|last|the last|past|previous) (?P<unit>week|month)"),
    ("otherday", r"(?:from )?the other day"),
    ("weekday", rf"(?P<since>since )?(?:from |on |back on |earlier on )?(?:(?P<which>last|this|this past|the past) )?(?P<day>{_DAY})(?: (?P<week>last week))?(?:(?:'s)?(?: in the| at)? (?P<part>{_PART}))?"),
    ("isoday", r"(?:from |on )?(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)"),
    ("date", rf"(?:from |on )?(?:the )?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<mon>{_MONTH})(?:,? (?P<y>20\d\d))?|(?:from |on )?(?P<mon2>{_MONTH}) (?:the )?(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?:,? (?P<y2>20\d\d))?|(?:from |on )the (?P<d3>\d{{1,2}})(?:st|nd|rd|th)"),
))
_LUNCH = re.compile(r"(?<![\w-])(?P<side>before|after|over|during|at|around) (?:lunch(?:time)?|noon|midday)(?![\w-])", re.IGNORECASE)
_AT = re.compile(rf"(?<![\w-])(?P<how>at|around|about|before|after|since) {_CLOCK.format('')}(?![\w:%-]|\.\d)", re.IGNORECASE)
#: Whether a sentence holds a time word at all. For the patterns of orders.
WORDS = (rf"(?:yesterday|today|tonight|last night|just now|earlier|this (?:{_PART})|(?:last|this|past) (?:week|month|weekend)|(?:on |last |since |from )(?:{_DAY})|(?:before|after|over|during) lunch|the other day|"
         rf"{_N} (?:{_UNIT}) ago|half an hour ago|(?:last|past) (?:{_N} )?(?:{_UNIT})|the weekend|on the \d{{1,2}}(?:st|nd|rd|th)|(?:around|at) \d{{1,2}}(?::\d\d| ?[ap]m| o['’]?clock))")


@dataclass(frozen=True)
class Stretch:
    since: datetime
    until: datetime
    words: str                          # as a person would say it: "on Tuesday", "yesterday afternoon"

    def spans(self) -> tuple[float, float]:
        return self.since.timestamp(), self.until.timestamp()


def _at(day: date, hours: float) -> datetime:
    return datetime.combine(day, time()) + timedelta(hours=hours)


def _count(text: Optional[str]) -> int:
    text = (text or "a").lower()
    return int(text) if text.isdigit() else _NUMBERS.get(text, 1)


def _hour(found: re.Match, to: str, now: datetime, before: Optional[int] = None) -> Optional[tuple[int, int]]:
    """The hour said. Without am or pm: the working day's, so 3 is the afternoon and 9 the morning."""
    hour, minute, half = int(found[f"{to}h"]), int(found[f"{to}m"] or 0), (found[f"{to}p"] or "").lower().replace(".", "")
    if hour > 23 or minute > 59:
        return None
    if half == "pm" and hour < 12:
        hour += 12
    elif half == "am" and hour == 12:
        hour = 0
    elif half not in ("am", "pm") and hour < 7 and found[f"{to}m"] is None:
        hour += 12
    if before is not None and hour < before <= 12 and half not in ("am", "pm"):
        hour += 12
    return hour, minute


def _part(day: date, part: Optional[str]) -> tuple[datetime, datetime]:
    begins, ends = _PARTS.get((part or "").lower(), (0, 24))
    return _at(day, begins), _at(day, ends)


def _found(kind: str, m: re.Match, now: datetime) -> Optional[tuple[datetime, datetime, Optional[date], str]]:
    """Since, until, the one day it is about (for "before lunch" and "at 3"), and how to say it."""
    today, said = now.date(), re.sub(r"^(?:from|over|during|within|in) (?=\w)", "", " ".join(m.group().lower().split()))
    given = m.groupdict()
    if kind == "lasting":
        n, unit = _count(given["n"] or given["n2"]), (given["unit"] or given["unit2"]).lower()
        size = {"m": timedelta(minutes=n), "h": timedelta(hours=n), "d": timedelta(days=n), "w": timedelta(weeks=n)}["w" if unit.startswith("w") else unit[0]] if not unit.startswith("mo") else timedelta(days=30 * n)
        return now - size, now, None, f"in {said}" if said.startswith(("the", "last", "past", "previous")) else said
    if kind == "half":
        return (now - timedelta(minutes=30), now, None, "in the last half hour") if "last" in said else (now - timedelta(minutes=50), now - timedelta(minutes=15), None, said)
    if kind == "ago":
        n, unit = _count(given["n"]), given["unit"].lower()
        if unit.startswith("mi"):
            at, slack = now - timedelta(minutes=n), timedelta(minutes=max(4, n * 0.5))
        elif unit.startswith("h"):
            at, slack = now - timedelta(hours=n), timedelta(minutes=max(35, n * 15))
        elif unit.startswith("d"):
            day = today - timedelta(days=n)
            return _at(day, 0), _at(day, 24), day, said
        else:
            middle, width = today - (timedelta(weeks=n) if unit.startswith("w") else timedelta(days=30 * n)), (3 if unit.startswith("w") else 15)
            return _at(middle - timedelta(days=width), 0), _at(middle + timedelta(days=width), 24), None, said
        return at - slack, min(now, at + slack), None, said
    if kind == "between":
        one = _hour(m, "a", now)
        two = _hour(m, "b", now, one[0] if one else None)
        if one is None or two is None or two <= one:
            return None
        return _at(today, one[0] + one[1] / 60), _at(today, two[0] + two[1] / 60), today, said
    if kind == "lastnight":
        day = today - timedelta(days=1)
        return _at(day, 18), _at(day, 28), None, "last night"
    if kind in ("yesterday", "dayafter"):
        day = today - timedelta(days=1 if kind == "yesterday" else 2)
        since, until = _part(day, given["part"])
        return since, now if said.startswith("since") else until, None if said.startswith("since") else day, said
    if kind == "today":
        if said == "just now":
            return now - timedelta(minutes=20), now, None, said
        part = given["part"] or given["part2"] or ("tonight" if said.endswith("tonight") else None)
        if now.hour < 5 and part in ("evening", "tonight", "night"):       # past midnight it is still that evening
            today -= timedelta(days=1)
        since, until = _part(today, part)
        return since, min(until, now), today, said
    if kind == "weekend":
        back = (today.weekday() - 5) % 7 or (0 if "last" not in said else 7)
        if today.weekday() == 6 and "last" in said:
            back += 7
        first = today - timedelta(days=back)
        return _at(first, 0), min(now, _at(first + timedelta(days=2), 0)), None, "over the weekend" if "last" not in said else "last weekend"
    if kind == "week":
        this, week = given["which"].lower() == "this", given["unit"].lower() == "week"
        first = today - timedelta(days=today.weekday()) if week else today.replace(day=1)
        if this:
            return _at(first, 0), now, None, said
        before = first - timedelta(days=7) if week else (first - timedelta(days=1)).replace(day=1)
        return _at(before, 0), _at(first, 0), None, f"last {given['unit'].lower()}"
    if kind == "otherday":
        return _at(today - timedelta(days=7), 0), _at(today - timedelta(days=1), 0), None, said
    if kind == "weekday":
        name = given["day"].lower()
        day = today - timedelta(days=(today.weekday() - _DAYS.index(name)) % 7 or 7)
        if given["week"]:                       # "Tuesday last week" is in the week before this one
            day = today - timedelta(days=today.weekday() + 7 - _DAYS.index(name))
        elif (given["which"] or "").lower() == "this" and _DAYS.index(name) == today.weekday():
            day = today
        since, until = _part(day, given["part"])
        if given["since"]:
            return since, now, None, f"since {name.title()}"
        return since, until, day, f"on {name.title()}" + (f" {given['part'].lower()}" if given["part"] else "") + (" last week" if given["week"] else "")
    try:
        if kind == "isoday":
            day = date(int(given["y"]), int(given["m"]), int(given["d"]))
        else:
            number = int(given["d"] or given["d2"] or given["d3"])
            month = given["mon"] or given["mon2"]
            year = given["y"] or given["y2"]
            if month:
                day = date(int(year or today.year), next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(month.lower()[:3])), number)
                if not year and day > today:
                    day = day.replace(year=today.year - 1)
            else:
                day = today.replace(day=number)
                if day > today:
                    day = (today.replace(day=1) - timedelta(days=1)).replace(day=number)
    except ValueError:                          # the 31st of a month that has none
        return None
    return _at(day, 0), _at(day, 24), day, f"on {day.day} {day:%B}"


def read(text: str, now: Optional[datetime] = None) -> tuple[Optional[Stretch], str]:
    """The stretch of time in a sentence, and the sentence without its time words. None where there is none, or where it
    lies ahead; the words then stay."""
    now = now or datetime.now()
    found, spots, day = None, [], None
    for kind, pattern in _WAYS:
        if (m := pattern.search(text)) and (found := _found(kind, m, now)) is not None:
            spots.append(m.span())
            day = found[2]
            break
    since, until, words = (found[0], found[1], found[3]) if found else (None, None, "")
    if found is None or day is not None:        # "before lunch" and "at 3" are said of a day, or of today
        on = day or now.date()
        if m := _LUNCH.search(text):
            side = m["side"].lower()
            since, until = (_at(on, 5), _at(on, 12.75)) if side == "before" else (_at(on, 12.75), _at(on, 18)) if side == "after" else (_at(on, 11.75), _at(on, 14))
        elif (m := _AT.search(text)) and (hour := _hour(m, "", now)) is not None and not (spots and spots[0][0] <= m.start() < spots[0][1]):
            at, how = _at(on, hour[0] + hour[1] / 60), m["how"].lower()
            if found is None and at > now and how != "before":  # "at 6" said at four in the afternoon was yesterday's
                at -= timedelta(days=1)
            since, until = {"before": (_at(at.date(), 0), at), "after": (at, _at(at.date(), 24)), "since": (at, now)}.get(how, (at - timedelta(minutes=45), at + timedelta(minutes=45)))
        if m and since is not None and (hour_or_lunch := " ".join(m.group().lower().split())) and not (spots and spots[0][0] <= m.start() < spots[0][1]):
            spots.append(m.span())
            words = f"{words} {hour_or_lunch}".strip()
    if since is None or since >= now or until <= since:
        return None, text
    left = text
    for begins, ends in sorted(spots, reverse=True):
        left = f"{left[:begins]} {left[ends:]}"
    return Stretch(since, min(until, now), words), re.sub(r"\s+([?.!,])", r"\1", " ".join(left.split())).strip()


def said(at: float, now: Optional[datetime] = None) -> str:
    """When something was, in words: "at 14:12", "yesterday at 9:05", "on Tuesday at 14:12", "on 3 December at 10:00"."""
    now, when = now or datetime.now(), datetime.fromtimestamp(at)
    days, clock = (now.date() - when.date()).days, f"{when.hour}:{when:%M}"
    if days <= 0:
        return f"today at {clock}"
    if days == 1:
        return f"yesterday at {clock}"
    return f"on {when:%A} at {clock}" if days < 7 else f"on {when.day} {when:%B}{f' {when.year}' if when.year != now.year else ''} at {clock}"
