"""Lays out a case from what was read: who was where and when, in one timeline, and what does not fit together.

For made-up cases, games, one's own notes and published reports. It checks statements against records and against
each other: two times for one thing, one person in two places, a way that cannot be covered in the time. It never
names a culprit and never says who a person in a picture is. What does not fit is where to look next, and no proof.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

_TIME = re.compile(r"(?<![\d:.])([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)(?:\s?([ap])\.?m\.?)?|(?<![\d:.])(1[0-2]|0?[1-9])\s?([ap])\.?m\.?\b", re.IGNORECASE)
_NO_PERSON = re.compile(r"\b(?:Museum|Street|Road|Lane|Avenue|Square|Caf[eé]|Hotel|Station|Terminal|Bank|Park|Harbou?r|Gallery|Log|Report|Case|File|Statement|Police|Room|Hall|Door|Gate|Bridge|Ferry|Airport|Office|Shop|Store|"
                        r"Market|Library|School|Church|Bar|Restaurant|City|Town|Island|Lake|River|North|South|East|West|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May|June|July|"
                        r"August|September|October|November|December|Badge|Camera|Exhibit|Night|Day|Incident|Witness|Evidence|Note|Notes|Receipt|Taxi|Timeline)\b")
_PERSON = re.compile(r"\b((?:Dr|Mr|Mrs|Ms|Prof|Officer|Inspector|Detective|Sergeant)\.? )?([A-Z][a-z'’-]+(?: [A-Z][a-z'’-]+){1,2})\b")
_SPEAKER = re.compile(r"^(?:witness |written |signed )?statement (?:of|by|from) (.+?)[:.,]?$|^(.+?) (?:says|said|states|stated|told (?:us|police|the police|officers))\b|^interview with (.+?)[:.,]?$", re.IGNORECASE)
_RECORD = re.compile(r"\b(?:log|record|cctv|camera|badge|receipt|ticket|timestamp|register|ledger|sensor|alarm system|system|file data|metadata|exif|printout)\b", re.IGNORECASE)
_PAPER = re.compile(r"\W*(?:the )?(?:(?:door|gate|badge|cctv|camera|entry|access|visitor|phone|call|key|alarm|till|parking) )?(?:log|logs|record|records|register|ledger|printout|receipts?|footage)\b", re.IGNORECASE)
_PLACE = re.compile(r"\b(?:at|in|into|from|to|near|outside|inside|through|behind|reached|entered|left|by|on|of) ((?:the|a|an|my|her|his|their) (?:[a-z][a-z'’-]+ ){0,2}[a-z][a-z'’-]+|[A-Z][\w'’-]+(?: [A-Z][\w'’-]+){0,3})")
_NOT_A_PLACE = frozenset("time moment evening night morning afternoon day week way end start same latest earliest police officer officers phone call question car van bike taxi bus train ferry badge key keys bag "
                         "alarm painting trophy necklace watch ring money statement report log record others rest".split())
_ACTS = (("left", r"left|leave|leaving|went out|walked out|badge(?:d)? out|\bout\b|exit(?:ed)?|departed|drove off|drove away"), ("arrived", r"arrived|arrive|got (?:there|in|to)|reached|came (?:in|back|home)|entered|enter|badge(?:d)? in|\bin\b(?=[\s.]*$)|returned"),
         ("saw", r"saw|seen|noticed|spotted|watched"), ("called", r"called|phoned|rang|texted|messaged"), ("paid", r"paid|bought|ordered|receipt"), ("locked", r"locked|closed|shut|armed"), ("opened", r"opened|unlocked|disarmed"),
         ("alarm", r"alarm|triggered|went off|set off"), ("parked", r"parked|pulled up"))
_WINDOW = re.compile(r"between (\S+(?: ?[ap]\.?m\.?)?) and (\S+(?: ?[ap]\.?m\.?)?)", re.IGNORECASE)
_INCIDENT = re.compile(r"\b(?:stolen|taken|missing|gone|broken|smashed|forced|theft|burglary|break-in|robbery|disappeared|removed|vandali[sz]ed|damaged)\b", re.IGNORECASE)
_WAY = re.compile(r"(?:(\d+(?:\.\d+)?) ?(km|kilometres|kilometers|miles|minutes|min)\b[^.]{0,24}?\bfrom (.+?) to (.+?)(?=[.,;]|$| (?:by|on|in)\b)|(.+?) (?:is|lies) (?:about |around |roughly )?(\d+(?:\.\d+)?) ?(km|kilometres|kilometers|miles|minutes|min)\b[^.]{0,24}?\bfrom (.+?)(?=[.,;]|$| (?:by|on)\b))", re.IGNORECASE)


def minutes(text: str) -> Optional[int]:
    """A time of day in minutes after midnight."""
    found = _TIME.search(text)
    if not found:
        return None
    if found[1] is not None:
        hour, minute, half = int(found[1]), int(found[2]), (found[3] or "").lower()
    else:
        hour, minute, half = int(found[4]), 0, found[5].lower()
    if half == "p" and hour < 12:
        hour += 12
    if half == "a" and hour == 12:
        hour = 0
    return hour * 60 + minute


def clock(at: int) -> str:
    return f"{at // 60 % 24:02}:{at % 60:02}"


_ENDS = frozenset("at by in on and or to from when until before after all for with but then as that which who was is were had has of into near since during while again later about around".split())


def _plain(place: str) -> str:
    words = re.sub(r"^(?:the|a|an|my|her|his|their) ", "", place.strip().lower()).split()
    for n, word in enumerate(words):
        if word in _ENDS:
            words = words[:n]
            break
    return " ".join(words)


@dataclass
class Event:
    who: str
    at: int
    where: str
    act: str
    said: str                   # the sentence it comes from
    source: str
    record: bool = False        # from a log or a receipt, and not from somebody's memory
    own: bool = False           # the person's own account


@dataclass
class Clash:
    kind: str                   # times, places, way
    text: str
    who: str = ""


@dataclass
class Case:
    events: list[Event] = field(default_factory=list)
    clashes: list[Clash] = field(default_factory=list)
    window: Optional[tuple[int, int]] = None
    during: list[tuple[str, str]] = field(default_factory=list)    # each person, and what places them within the window
    there: list[str] = field(default_factory=list)                 # whom a record has on the spot within it
    people: list[str] = field(default_factory=list)

    def timeline(self) -> list[dict]:
        return [{"id": f"e{n}", "ts": clock(e.at), "label": f"{e.who}: {e.said}"[:160] if e.who and e.who not in e.said else e.said[:160], "severity": "warning" if any(c.who == e.who and c.who for c in self.clashes) else "info"}
                for n, e in enumerate(self.events[:40])]

    def words(self) -> list[str]:
        """Said aloud. What does not fit comes first, and what that is worth comes last."""
        if not self.events:
            return ["I have read nothing yet with a time in it that I could lay out. Rest on the statements and the records first."]
        count = len(self.clashes)
        said = [f"I have {len(self.events)} moments from {len({e.source for e in self.events})} sources, in one timeline." + (f" {'One thing does' if count == 1 else f'{count} things do'} not fit." if count else " Nothing in them contradicts anything else.")]
        said += [c.text for c in self.clashes[:3]]
        if self.window and self.during:
            loose, own = [who for who, what in self.during if what == "nothing places them"], [who for who, what in self.during if what.startswith("only")]
            between = f"Between {clock(self.window[0])} and {clock(self.window[1])}"
            if self.there:
                said.append(f"{between}, the records have {_and(self.there[:3], 'and')} on the spot. That alone is no proof of anything.")
                between = "In that time"
            if loose:
                said.append(f"{between}, nothing I have read places {_and(loose[:3])}.")
            if own:
                said.append(f"{between if not loose else 'In that time'}, I have only {_and(own[:3], 'and')}'s own word for where they were.")
            self.clashes and said.append("That is where I would look next.")
            return said
        if count or self.window:
            said.append("That is where I would look next. By itself it proves nothing.")
        return said


def _and(items: list[str], word: str = "or") -> str:
    return ", ".join(items[:-1]) + (f" {word} " if len(items) > 1 else "") + items[-1] if items else ""


def _the(source: str) -> str:
    return source if re.match(r"(?:the|a|an) ", source, re.IGNORECASE) else f"The {source[:1].lower() + source[1:]}"


def _whose(event: "Event") -> str:
    return "their own account" if event.own else _the(event.source)[:1].lower() + _the(event.source)[1:]


def _people(texts: Iterable[str]) -> list[str]:
    seen: dict[str, int] = {}
    for text in texts:
        for found in _PERSON.finditer(text):
            name = found[2]
            if _NO_PERSON.search(name) or name.split()[0] in ("The", "A", "An", "On", "At", "In", "From", "When", "After", "Before", "Then", "She", "He", "They", "We", "It", "Statement", "Interview", "I"):
                continue
            seen[name] = seen.get(name, 0) + 1
    return [name for name, _ in sorted(seen.items(), key=lambda item: -item[1])][:12]


def _act(sentence: str) -> str:
    return next((name for name, pattern in _ACTS if re.search(rf"(?:{pattern})", sentence, re.IGNORECASE)), "")


def events_in(text: str, source: str, people: list[str], places: list[str]) -> list[Event]:
    out: list[Event] = []
    speaker, record, site = "", bool(_RECORD.search(source)), ""
    for line in (l.strip() for l in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z\"“\d])", text) if l.strip()):
        head = _SPEAKER.match(line)
        if head:
            named = next((p for p in people if p in line), "")
            if named:
                speaker, record = named, bool(_RECORD.search(source))
        elif _PAPER.match(line) and not _TIME.search(line):        # "Door log of the museum": a record, and what it records happened there
            speaker, record = "", True
            site = next((p for p in places if re.search(rf"\b{re.escape(p)}\b", line.lower())), site)
        elif re.fullmatch(r"[^.!?]{3,60}:?", line) and not _TIME.search(line) and (named := next((p for p in people if p in line), "")):       # a heading with a name: whose words follow
            speaker = named
        at = minutes(line)
        if at is None:
            continue
        named = [p for p in people if p in line or re.search(rf"\b{re.escape(p.split()[-1])}\b", line)]
        own = bool(speaker) and re.search(r"\b(?:I|my|me|we)\b", line) is not None
        who = named[0] if named else speaker if own else ""
        if own and speaker and named and re.match(r"\s*(?:I|We)\b", line):
            who = speaker                   # "I saw Jonas Reed at 21:55" is about where I was
        where = ""
        for found in _PLACE.finditer(line):
            place = _plain(found[1])
            if not place or place.split()[-1] in _NOT_A_PLACE or any(place == p.lower() or place in p.lower() for p in people) or _TIME.search(place):
                continue
            where = place
            break
        if not where:
            low = line.lower()
            where = next((p for p in places if re.search(rf"\b{re.escape(p)}\b", low)), "") or (site if record else "")
        if not who and not where and not _act(line):
            continue
        out.append(Event(who, at, where, _act(line), line[:200], source, record or bool(_RECORD.search(line)), own and who == speaker))
    return out


def ways_in(text: str) -> dict[frozenset, float]:
    """How long it takes from one place to another, in minutes, where a text says so."""
    out: dict[frozenset, float] = {}
    for sentence in re.split(r"\n+|(?<=[.!?])\s+", text):
        for found in _WAY.finditer(sentence):
            if found[1]:
                amount, unit, a, b = float(found[1]), found[2].lower(), found[3], found[4]
            else:
                a, amount, unit, b = found[5], float(found[6]), found[7].lower(), found[8]
            a, b = (_plain(re.sub(r"^.*\b(?:from|and|but|that)\s+", "", x)) for x in (a, b))
            took = amount if unit.startswith("min") else amount * (1.609 if unit == "miles" else 1) * 1.5      # in town, by car: forty kilometres an hour
            if a and b and a != b:
                out[frozenset((a, b))] = took
    return out


_HEADING = re.compile(r"\s*\b((?:witness |written |signed )?statement (?:of|by|from) [A-Z][\w'-]+(?: [A-Z][\w'-]+){0,2}(?:, [a-z][\w -]{0,30})?|interview with [A-Z][\w'-]+(?: [A-Z][\w'-]+){0,2})[.:]\s+(?=[A-Z])", re.IGNORECASE)
_ENTRY = re.compile(r"(?<=[.;])\s+(?=\d{1,2}[:.]\d{2}\s+\S)")


def _lines(text: str) -> str:
    """Papers as they come off a screen, where a paragraph is one line: who speaks gets a line of their own again,
    and so does each entry of a register."""
    text = _HEADING.sub(lambda found: f"\n{found[1]}\n", text)
    return _ENTRY.sub("\n", text)


def _one_matter(sources: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Only the papers of one matter. Whatever else was read today, the news and a mail, has times and names in it too,
    and none of it belongs here: kept is what shares a person or a place with the paper that tells of the incident,
    or else with the one read last, and what shares one with those."""
    if len(sources) < 2:
        return sources
    marks = []
    for _, text in sources:
        places = {_plain(found[1]) for found in _PLACE.finditer(text)}
        marks.append({*_people([text]), *(p for p in places if p and len(p) > 3 and p.split()[-1] not in _NOT_A_PLACE)})
    core = next((n for n, (_, text) in enumerate(sources) if _WINDOW.search(text) and _INCIDENT.search(text)), len(sources) - 1)
    kept, grown = {core}, True
    while grown:
        grown = False
        for n in range(len(sources)):
            if n not in kept and any(marks[n] & marks[k] for k in kept):
                kept.add(n)
                grown = True
    return [sources[n] for n in sorted(kept)]


def build(sources: Iterable[tuple[str, str]]) -> Case:
    """``sources`` are a name and its text, in the order they were read."""
    sources = _one_matter([(re.split(r"\s+[-–—|]\s+", name)[0] or name, _lines(text)) for name, text in sources if text and _TIME.search(text)])     # "Door log - Harbour Museum": the paper, not the site
    case = Case(people=_people(text for _, text in sources))
    places: list[str] = []
    for _, text in sources:
        for found in _PLACE.finditer(text):
            place = _plain(found[1])
            if place and place.split()[-1] not in _NOT_A_PLACE and place not in places and not any(place in p.lower() for p in case.people) and not _TIME.search(place) and len(place) > 3:
                places.append(place)
    places.sort(key=len, reverse=True)
    ways: dict[frozenset, float] = {}
    for name, text in sources:
        case.events += events_in(text, name, case.people, places)
        ways.update(ways_in(text))
        found = _WINDOW.search(text)
        if found and _INCIDENT.search(text) and case.window is None:
            a, b = minutes(found[1]), minutes(found[2])
            if a is not None and b is not None and a < b:
                case.window = (a, b)
    seen: set[tuple] = set()
    case.events = [e for e in sorted(case.events, key=lambda e: e.at) if not ((e.who, e.at, e.where, e.source) in seen or seen.add((e.who, e.at, e.where, e.source)))]
    told: set[tuple] = set()
    for i, one in enumerate(case.events):
        for two in case.events[i + 1:]:
            if not one.who or one.who != two.who or one.source == two.source and one.record == two.record:
                continue
            apart = two.at - one.at
            first, second = (one, two) if not one.record or two.record else (two, one)        # the statement first, the record second
            if one.act and one.act == two.act and one.act in ("left", "arrived", "locked", "opened", "paid", "called") and one.record != two.record:
                same = [e for e in case.events if e.who == one.who and e.act == one.act and e.record == second.record]
                nearest = min(same, key=lambda e: abs(e.at - first.at))
                key = ("times", one.who, one.act)
                if abs(nearest.at - first.at) > 5 and key not in told:
                    told.add(key)
                    case.clashes.append(Clash("times", f"{one.who} {first.act} at {clock(first.at)}, by {_whose(first)}. {_the(nearest.source)} says {clock(nearest.at)}.", one.who))
                elif first.act == "left" and first.own and key not in told:
                    back = [e for e in case.events if e.who == one.who and e.record and e.at > first.at + 5]
                    if back:
                        told.add(key)
                        case.clashes.append(Clash("back", f"{one.who} left at {clock(first.at)}, by {_whose(first)}. {_the(back[0].source)} has {one.who.split()[0]} again at {_and([clock(e.at) for e in back[:3]], 'and')}.", one.who))
                continue
            if one.where and two.where and one.where != two.where and one.where not in two.where and two.where not in one.where:
                need = ways.get(frozenset((one.where, two.where)))
                if need is None:
                    need = next((took for pair, took in ways.items() if all(any(p in w or w in p for w in (one.where, two.where)) for p in pair)), None)
                if need is not None and apart < need - 1 or need is None and apart <= 3:
                    key = ("places", one.who, frozenset((one.where, two.where)))
                    if key not in told:
                        told.add(key)
                        how = f"That is {apart} minute{'s' if apart != 1 else ''} for a way of about {need:.0f} minutes." if need is not None else "Nobody is in two places at once."
                        case.clashes.append(Clash("places", f"{one.who} is at the {one.where} at {clock(one.at)}, by {_whose(one)}, and at the {two.where} at {clock(two.at)}, by {_whose(two)}. {how}", one.who))
    if case.window:
        a, b = case.window
        for who in case.people:
            mine = [e for e in case.events if e.who == who and a <= e.at <= b]
            by_record = [e for e in mine if e.record or not e.own]
            kept = [e for e in case.events if e.who == who and e.record and e.act in ("arrived", "left")]
            came = next((e for e in reversed(kept) if e.act == "arrived" and e.at <= b), None)
            went = next((e for e in kept if came is not None and e.act == "left" and e.at > came.at), None)
            if came is not None and went is not None and went.at >= a and came.where:      # in before it ended and out after it began
                case.during.append((who, f"inside the {came.where} from {clock(came.at)} to {clock(went.at)}, by {came.source}"))
                case.there.append(who)
            elif by_record:
                if by_record[0].record:
                    case.there.append(who)
                e = by_record[0]
                case.during.append((who, f"{clock(e.at)}{' at the ' + e.where if e.where else ''}, by {e.source}"))
            elif mine:
                e = mine[0]
                case.during.append((who, f"only their own word: {clock(e.at)}{' at the ' + e.where if e.where else ''}"))
            else:
                case.during.append((who, "nothing places them"))
    return case
