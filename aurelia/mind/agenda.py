"""What is coming up: the person's calendar, what they told Aurelia, and what they read about.

A calendar is any iCalendar file or address (Google, Outlook and Apple all give one). It is only ever
read. Dates found in a mail or a page are kept apart from it, marked with where they were read, since
a mail that says "due Friday" is a claim, not an appointment.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time as clock, timedelta
from pathlib import Path
from typing import Iterable, Optional

from .. import quiet
from ..sense.privacy import redact
from .fetch import may_ask

log = logging.getLogger("aurelia.mind")
SOON = timedelta(minutes=15)
REFRESH_S = 900.0
MOST_BYTES = 8_000_000
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATES = (
    ("iso", re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")),
    ("month_day", re.compile(rf"\b{_MONTH}\.? (\d{{1,2}})(?:st|nd|rd|th)?(?:,? (\d{{4}}))?\b", re.IGNORECASE)),
    ("day_month", re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {_MONTH}(?:,? (\d{{4}}))?\b", re.IGNORECASE)),
    ("weekday", re.compile(rf"\b(next |this )?({'|'.join(DAYS)})\b", re.IGNORECASE)),
    ("near", re.compile(r"\b(today|tonight|tomorrow)\b", re.IGNORECASE)),
    ("within", re.compile(r"\bin (\d{1,3}|an?|half an) (minutes?|mins?|hours?|days?|weeks?)\b", re.IGNORECASE)),
)
_TIMES = (
    re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s?(am|pm|a\.m\.|p\.m\.)(?![a-z])", re.IGNORECASE),
    re.compile(r"\b([01]?\d|2[0-3])[:h]([0-5]\d)\b"),
    re.compile(r"\b(?:at) (\d{1,2})\b(?![:.%\d])", re.IGNORECASE),
    re.compile(r"\b(noon|midday|midnight)\b", re.IGNORECASE),
)
#: "from 6 to 11 January", "6-11 January 2027", "January 6 to 11": from the first day to the last.
_SPAN = re.compile(rf"\b(?:from )?(?:(?P<a>\d{{1,2}})(?:st|nd|rd|th)?(?: {_MONTH.replace('(', '(?P<early>', 1)})?\s?(?:to|until|till|through|-|–)\s?(?P<b>\d{{1,2}})(?:st|nd|rd|th)? {_MONTH.replace('(', '(?P<month>', 1)}|{_MONTH.replace('(', '(?P<month2>', 1)} (?P<c>\d{{1,2}})(?:st|nd|rd|th)?\s?(?:to|until|till|through|-|–)\s?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?)(?:,? (?P<year>\d{{4}}))?\b", re.IGNORECASE)
_GLUE = re.compile(r"\s*(?:\b(?:is |are )?(?:due|by|on|at|for|before|until|starts?|starting|from|the)\b[\s,:]*)+$", re.IGNORECASE)
#: What makes a dated sentence something to turn up for, or to hand in.
_MATTERS = re.compile(r"\b(meeting|meet|call|flight|train|dinner|lunch|breakfast|interview|appointment|exam|test|quiz|class|lecture|seminar|review|demo|launch|release|deadline|due|submit|submission|hand in|"
                      r"homework|assignment|essay|coursework|presentation|workshop|conference|offsite|party|wedding|visit|pick ?up|delivery|payment|rent|invoice|standup|sync|kick-?off|webinar|reservation|booking|check-?in|hotel|hostel|camp|cabin|lodge|hut|lodge|tour|safari|holiday|vacation|festival|concert|course)\b", re.IGNORECASE)
_DUE = re.compile(r"\b(due|deadline|submit|submission|hand in|homework|assignment|essay|coursework|payment|rent|invoice|by (?:%s|tomorrow|tonight))\b" % "|".join(DAYS), re.IGNORECASE)


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime                 # with a time zone; at midnight for a whole day
    end: Optional[datetime] = None
    all_day: bool = False
    where: str = ""
    link: str = ""
    source: str = "calendar"        # calendar, said, seen
    origin: str = ""                # the document it was read in
    due: bool = False               # something to finish rather than to attend
    done: bool = False

    def until(self, now: datetime) -> timedelta:
        return self.start - now

    def over(self, now: datetime) -> bool:
        if self.all_day:
            return self.start.date() < now.date() and (self.end is None or self.end <= now)
        return (self.end or self.start + timedelta(minutes=30)) <= now

    def when(self, now: datetime) -> str:
        """As one says it: "today at 15:00", "on Friday", "on 14 January"."""
        day, today = self.start.date(), now.date()
        gap = (day - today).days
        if self.all_day and self.end and self.end.date() > day + timedelta(days=1):
            last = self.end.date()
            return f"from {day.day}{'' if last.month == day.month else f' {day:%B}'} to {last.day} {last:%B}"
        name = "today" if gap == 0 else "tomorrow" if gap == 1 else "yesterday" if gap == -1 else f"on {DAYS[day.weekday()].capitalize()}" if 1 < gap < 7 else f"on {day.day} {day:%B}"
        return name if self.all_day else f"{name} at {self.start:%H:%M}"


def local_now() -> datetime:
    return datetime.now().astimezone()


def _on(day: date, at: clock) -> datetime:
    """That time on that day on this computer's clock, also across a change to summer time."""
    return datetime.combine(day, at).astimezone()


def read_when(text: str, now: Optional[datetime] = None) -> Optional[tuple[datetime, bool, list[tuple[int, int]]]]:
    """The moment a sentence names, whether it gave a time of day, and where in it that stood."""
    now = now or local_now()
    day, spots, exact = None, [], None
    for kind, pattern in _DATES:
        found = pattern.search(text)
        if not found:
            continue
        try:
            if kind == "iso":
                day = date(int(found[1]), int(found[2]), int(found[3]))
            elif kind in ("month_day", "day_month"):
                month, number, year = (found[1], found[2], found[3]) if kind == "month_day" else (found[2], found[1], found[3])
                day = date(int(year or now.year), MONTHS.index(month[:3].lower()) + 1, int(number))
                if not year and (now.date() - day).days > 90:  # "14 January" said in December is the next one
                    day = day.replace(year=now.year + 1)
            elif kind == "weekday":
                ahead = (DAYS.index(found[2].lower()) - now.weekday()) % 7
                if (found[1] or "").strip().lower() == "next":
                    ahead += 7 if ahead < 7 - now.weekday() and ahead else 0
                    ahead = ahead or 7
                later = re.match(r"\s*next week\b", text[found.end():], re.IGNORECASE)
                if later:
                    spots.append((found.end(), found.end() + later.end()))
                    ahead += 7 if ahead < 7 - now.weekday() else 0
                day = now.date() + timedelta(days=ahead)
            elif kind == "near":
                day = now.date() + timedelta(days=1 if found[1].lower() == "tomorrow" else 0)
            else:
                count = {"a": 1, "an": 1, "half an": 0.5}.get(found[1].lower()) or float(found[1])
                unit = found[2].lower()
                step = timedelta(minutes=count) if unit.startswith("min") else timedelta(hours=count) if unit.startswith("hour") else timedelta(days=count * (7 if unit.startswith("week") else 1))
                if step < timedelta(days=1):
                    exact = now + step
                day = (now + step).date()
        except ValueError:
            continue
        spots.append(found.span())
        break
    if exact is not None:
        return exact, True, spots
    at = None
    from .places import streets_in
    houses = streets_in(text)       # "at 1 Macquarie Street" is no time of day
    for number, pattern in enumerate(_TIMES):
        found = next((f for f in pattern.finditer(text) if not any(a < f.end() and f.start() < b for a, b in houses)), None)
        if not found or any(a < found.end() and found.start() < b for a, b in spots):
            continue
        if number == 3:
            at = clock(0) if found[1].lower() == "midnight" else clock(12)
        else:
            hour, minute = int(found[1]), int(found[2] or 0) if number < 2 else 0
            if number == 0:
                if not 1 <= hour <= 12:
                    continue
                hour = hour % 12 + (12 if found[3].lower().startswith("p") else 0)
            elif number == 2:
                if hour > 23 or hour == 0:
                    continue
                hour += 12 if hour < 8 else 0  # "at 5" is in the afternoon
            at = clock(hour, minute)
        spots.append(found.span())
        break
    if day is None and at is None:
        return None
    if day is None:
        day = now.date() + timedelta(days=1 if _on(now.date(), at) < now else 0)
    return (_on(day, at), True, spots) if at is not None else (_on(day, clock(0)), False, spots)


def read_span(text: str, now: Optional[datetime] = None) -> Optional[tuple[datetime, datetime, tuple[int, int]]]:
    """The first and the last day of what goes on for several, and where in the text that stood."""
    now, found = now or local_now(), _SPAN.search(text)
    if not found:
        return None
    try:
        month = lambda name: MONTHS.index(name[:3].lower()) + 1
        last_month = month(found["month"] or found["month2"])
        first_month = month(found["early"]) if found["early"] else last_month
        year = int(found["year"] or now.year)
        last = date(year, last_month, int(found["b"] or found["d"]))
        if not found["year"] and (now.date() - last).days > 90:
            last = last.replace(year=year + 1)
        first = date(last.year - (first_month > last_month), first_month, int(found["a"] or found["c"]))
    except ValueError:
        return None
    return (_on(first, clock(0)), _on(last, clock(0)), found.span()) if timedelta(0) < last - first < timedelta(days=120) else None


def _title(text: str, spots: list[tuple[int, int]]) -> str:
    """What is left of a sentence without its date."""
    for start, end in sorted(spots, reverse=True):
        head, tail = _GLUE.sub("", text[:start]), text[end:]
        text = f"{head.rstrip(' ,')} {tail.lstrip(' ,')}"
    text = _GLUE.sub("", " ".join(text.split()))
    return re.sub(r"^(?:and|so|then|also|please|remember|a reminder that|the|our|your|my)\s+", "", text, flags=re.IGNORECASE).strip(" .,:;!?-–")[:100]


_DAY_SAID = re.compile(r"\b(?:today|tonight|this (?:morning|afternoon|evening)|now|in (?:an?|\d+|half an?) (?:hours?|minutes?))\b", re.IGNORECASE)
_OTHER_DAY = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)? (?:of )?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d{1,2}\b|\b(?:in|by|until|from) (?:january|february|march|april|may|june|july|august|september|october|november|december)\b", re.IGNORECASE)


def read_events(text: str, origin: str = "", now: Optional[datetime] = None, *, source: str = "seen") -> list[Event]:
    """What a text says is coming up. Only sentences that name an occasion or something due count."""
    now = now or local_now()
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])|\n", text[:20000]):
        sentence = " ".join(sentence.split())
        if not 6 <= len(sentence) <= 300 or not _MATTERS.search(sentence):
            continue
        span = read_span(sentence, now)
        found = (span[0], False, [span[2]]) if span else read_when(sentence, now)
        if found is None:
            continue
        start, timed, spots = found
        if start < (now if timed else _on(now.date(), clock(0))) or start > now + timedelta(days=400):
            continue
        if timed and not span and start.date() == now.date() and not _DAY_SAID.search(sentence) and _OTHER_DAY.search(text):
            continue                            # a time with no day, in a text about other days: "the train leaves at 07:45" is no appointment today
        made = make_event(sentence, start, timed, spots, origin, source, text)
        if made and span:
            made = replace(made, end=span[1])
        if made and not any(made.id == other.id for other in out):
            out.append(made)
    return out[:12]


def make_event(sentence: str, start: datetime, timed: bool, spots: list[tuple[int, int]], origin: str = "", source: str = "said", around: str = "") -> Optional[Event]:
    from .places import find
    place = next(iter(find(sentence, 1, around)), None)
    title = redact(_title(sentence, spots))
    if place:   # where it is has a line of its own
        title = re.sub(rf"(?:\s*:|\s+(?:(?:is|are|will be)\s+)?(?:in|at|near))\s+(?:the )?{re.escape(place.said or place.name)}(?!\w).*$", "", title) or title
    title = re.sub(r"\s+(?:is|are|will be|was|to|of|moves?|moved|happens|starts|begins|opens|takes place|is set|set)(?: to)?$", "", title)
    if len(title) < 3:
        return None
    return Event(f"{source}-{start:%Y%m%d%H%M}-{re.sub(r'[^a-z0-9]+', '-', title.lower())[:40]}", title[0].upper() + title[1:], start, all_day=not timed,
                 where=place.full if place else "", source=source, origin=origin, due=bool(_DUE.search(sentence)))


class Agenda:
    """Everything coming up. Safe to use from any thread; reading a calendar happens on its own."""

    def __init__(self, folder: Optional[Path] = None, calendars: Iterable[str] = (), *, clock_now=local_now) -> None:
        self._now, self._lock = clock_now, threading.RLock()
        self.path = folder / "agenda.json" if folder else None
        self.calendars = _kept_calendars(folder, [str(c) for c in calendars])
        self.trouble = ""
        self._mine: dict[str, Event] = {}
        self._calendar: list[Event] = []
        self._seen: dict[str, Event] = {}
        self._told: set[tuple[str, str]] = set()
        self._read_at = -1e9
        self._reading = False
        self._load()

    # -- filling ----------------------------------------------------------------------------------------
    def note(self, text: str) -> Optional[Event]:
        """Something the person said: "maths homework due Friday", "call Sam at 3pm tomorrow"."""
        span = read_span(text, self._now())
        found = (span[0], False, [span[2]]) if span else read_when(text, self._now())
        event = make_event(text, *found) if found else None
        if event and span:
            event = replace(event, end=span[1])
        if event:
            self.add(event)
        return event

    def add(self, event: Event) -> None:
        with self._lock:
            self._mine[event.id] = event
            self._save()

    def see(self, text: str, origin: str) -> list[Event]:
        """Something the person read. Gives back what was not known yet."""
        fresh = []
        with self._lock:
            for event in read_events(text, origin, self._now()):
                if event.id not in self._seen and not any(_alike(event, other) for other in self._everything()):
                    self._seen[event.id] = event
                    fresh.append(event)
            while len(self._seen) > 60:
                del self._seen[next(iter(self._seen))]
        return fresh

    def finish(self, words: str) -> Optional[Event]:
        """Marks as done what these words name."""
        wanted = set(re.findall(r"\w{3,}", words.lower())) - {"the", "with", "done", "finished", "my"}
        with self._lock:
            best = max((e for e in self.coming(days=60)), key=lambda e: len(wanted & set(re.findall(r"\w{3,}", e.title.lower()))), default=None)
            if best is None or not wanted & set(re.findall(r"\w{3,}", best.title.lower())):
                return None
            best = self._mine[best.id] = replace(best, done=True)
            self._save()
            return best

    # -- telling -----------------------------------------------------------------------------------------
    def _everything(self) -> list[Event]:
        known = {**{e.id: e for e in self._calendar}, **self._seen, **self._mine}
        return [event for event in known.values() if not event.done]

    def coming(self, days: float = 7, now: Optional[datetime] = None) -> list[Event]:
        now = now or self._now()
        with self._lock:
            return sorted((e for e in self._everything() if not e.over(now) and e.start <= now + timedelta(days=days)), key=lambda e: (e.start, e.title))

    def next(self, now: Optional[datetime] = None) -> Optional[Event]:
        """The next thing with a time of day, else the next thing due."""
        coming = self.coming(14, now)
        now = now or self._now()
        return next((e for e in coming if not e.all_day and e.start >= now), coming[0] if coming else None)

    def clashes(self, event: Event) -> list[Event]:
        """What is on at the same time."""
        if event.all_day:
            return []
        end = event.end or event.start + timedelta(minutes=30)
        with self._lock:
            return [o for o in self._everything() if o.id != event.id and not o.all_day and not _alike(o, event)
                    and o.start < end and event.start < (o.end or o.start + timedelta(minutes=30))]

    def too_far(self, event: Event) -> Optional[tuple[Event, float, float]]:
        """Another one that leaves no time to get there and back: which, the hours the way takes, and the hours there are.
        The way is by air, rail or road as the distance asks for."""
        here = _place_of(event)
        if event.all_day or here is None:
            return None
        from .trip import leg_between
        with self._lock:
            near = [o for o in self._everything() if o.id != event.id and not o.all_day and not _alike(o, event) and abs(o.start - event.start) < timedelta(hours=30)]
        worst = None
        for other in near:
            there = _place_of(other)
            if there is None or (there.lat, there.lon) == (here.lat, here.lon):
                continue
            first, then = sorted((event, other), key=lambda e: e.start)
            free = (then.start - (first.end or first.start + timedelta(minutes=30))).total_seconds() / 3600
            takes = leg_between(here, there).hours
            if takes >= 1 and free < takes and (worst is None or takes - free > worst[1] - worst[2]):
                worst = (other, takes, max(0.0, free))
        return worst

    def due(self) -> list[tuple[Event, str]]:
        """What to speak up about now, once each: ``soon`` a quarter of an hour ahead, ``today`` on
        the morning of something due."""
        now, out = self._now(), []
        with self._lock:
            for event in self._everything():
                left = event.until(now)
                stage = ""
                if not event.all_day and timedelta(0) <= left <= SOON:
                    stage = "soon"
                elif event.due and event.source != "seen" and event.start.date() == now.date() and now.hour >= 7 and left > SOON * -96:
                    stage = "today"
                if stage and (event.id, stage) not in self._told:
                    self._told.add((event.id, stage))
                    out.append((event, stage))
        return out

    def told(self, event: Event, stage: str, mark: bool = False) -> bool:
        """Whether ``due`` gave this out already. ``mark``: somebody else has said it now, so it will not."""
        with self._lock:
            was = (event.id, stage) in self._told
            if mark:
                self._told.add((event.id, stage))
            return was

    def words(self, days: float = 7) -> str:
        """For a model."""
        now = self._now()
        lines = [f"{e.start:%a %d %b}{'' if e.all_day else f' {e.start:%H:%M}'} {e.title}{f' ({e.where})' if e.where else ''}"
                 + ({"seen": f" [only read in {e.origin}]", "said": " [they told you]"}.get(e.source, "")) for e in self.coming(days, now)[:20]]
        return "\n".join(lines) or "Nothing is coming up that you know of."

    # -- the calendar -------------------------------------------------------------------------------------
    def refresh(self, force: bool = False) -> None:
        """Reads the calendars again now and then, on a thread of its own."""
        if not self.calendars or self._reading or not force and time.monotonic() - self._read_at < REFRESH_S:
            return
        self._reading, self._read_at = True, time.monotonic()
        quiet.start(threading.Thread(target=self._read, name="aurelia-agenda", daemon=True))

    def _read(self) -> None:
        found, trouble = [], ""
        try:
            for source in self.calendars:
                try:
                    found += read_calendar(_fetch(source), self._now())
                except Exception as error:
                    # The address of a calendar is its key: it is never written down or shown.
                    trouble = f"A calendar could not be read ({type(error).__name__})."
                    log.warning("%s", trouble)
        finally:
            with self._lock:
                self.trouble = trouble
                if found or not trouble:
                    self._calendar = found
            self._reading = False

    # -- keeping -------------------------------------------------------------------------------------------
    def _save(self) -> None:
        if not self.path:
            return
        now = self._now()
        kept = [asdict(e) | {"start": e.start.isoformat(), "end": e.end.isoformat() if e.end else None} for e in self._mine.values() if not e.over(now - timedelta(days=2))]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".new")
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
            json.dump(kept, out, ensure_ascii=False, indent=1)
        os.replace(draft, self.path)

    def _load(self) -> None:
        try:
            for raw in json.loads(self.path.read_text(encoding="utf-8")) if self.path else []:
                raw["start"], raw["end"] = datetime.fromisoformat(raw["start"]), datetime.fromisoformat(raw["end"]) if raw["end"] else None
                event = Event(**raw)
                self._mine[event.id] = event
        except (OSError, ValueError, KeyError, TypeError):
            self._mine = {}


def _kept_calendars(folder: Optional[Path], given: list[str]) -> list[str]:
    """Those named now and those named before, a line each in a file only this person can read: the
    private address of a calendar is all it takes to read it."""
    if folder is None:
        return given
    path = folder / "calendars.txt"
    try:
        before = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    except OSError:
        before = []
    whole = list(dict.fromkeys([*before, *(c if "://" in c else str(Path(c).expanduser().absolute()) for c in given)]))
    if whole != before:
        folder.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
            out.write("# The calendars Aurelia reads, one a line\n" + "".join(f"{c}\n" for c in whole))
    return whole


def _place_of(event: Event):
    """Where it is, as far as its place or its title says."""
    from .places import find
    return next((p for text in (event.where, event.title) if text for p in find(text)[:1]), None)


def _alike(a: Event, b: Event) -> bool:
    """Whether two entries are the same occasion, noted twice."""
    if a.start.date() != b.start.date() or not (a.all_day or b.all_day) and abs(a.start - b.start) > timedelta(minutes=5):
        return False
    mine, theirs = (set(re.findall(r"\w{4,}", e.title.lower())) for e in (a, b))
    return bool(mine & theirs) and len(mine & theirs) * 2 >= min(len(mine), len(theirs))


def _fetch(source: str) -> bytes:
    if re.match(r"(?:https|webcal)://", source, re.IGNORECASE):
        import httpx
        may_ask()
        with httpx.stream("GET", re.sub(r"^webcal", "https", source, flags=re.IGNORECASE), timeout=20, follow_redirects=True) as reply:
            reply.raise_for_status()
            whole = b""
            for piece in reply.iter_bytes():
                may_ask()
                whole += piece
                if len(whole) > MOST_BYTES:
                    raise ValueError("too large")
            return whole
    path = Path(source).expanduser()
    if path.stat().st_size > MOST_BYTES:
        raise ValueError("too large")
    return path.read_bytes()


def read_calendar(raw: bytes, now: datetime, days: int = 60) -> list[Event]:
    """The next weeks of an iCalendar file, with everything that repeats written out."""
    import icalendar
    import recurring_ical_events
    whole = icalendar.Calendar.from_ical(raw)
    out = []
    for found in recurring_ical_events.of(whole).between(now - timedelta(days=1), now + timedelta(days=days)):
        if str(found.get("STATUS", "")).upper() == "CANCELLED":
            continue
        start = found["DTSTART"].dt
        end = found["DTEND"].dt if "DTEND" in found else None
        whole_day = not isinstance(start, datetime)
        moment = lambda value: _on(value, clock(0)) if not isinstance(value, datetime) else value.astimezone()
        title = " ".join(str(found.get("SUMMARY", "Busy")).split())[:120]
        where = " ".join(str(found.get("LOCATION", "")).split())[:200]
        links = re.findall(r"https://[^\s<>\"']+", f"{found.get('URL', '')} {where} {found.get('DESCRIPTION', '')}")
        out.append(Event(f"cal-{str(found.get('UID', title))[:60]}-{moment(start):%Y%m%d%H%M}", title, moment(start), moment(end) if end is not None else None, whole_day,
                         "" if where.startswith("http") else where, links[0][:500] if links else "", due=bool(_DUE.search(title))))
        if len(out) >= 400:
            break
    return out
