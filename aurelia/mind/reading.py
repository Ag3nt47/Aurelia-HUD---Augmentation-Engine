"""Reading a box of text as a whole, and one word of it in the light of the rest.

The pointer is in a paragraph, a card, a dialog or a note: all of it is read, and what it comes to is kept:
what it says, who and what it names, its places, days and amounts, and what it asks for. The pointer is on a
word: that word is told by what the box says of it. Nothing here needs a model, and nothing is guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Iterable, Optional

from ..sense.snap import Target
from . import places
from .agenda import DAYS, local_now, read_when
from .understanding import DATE, MEASURE, MONEY, PERCENT, URL, VERSION, _sentences, _what_kind_of, names

Row = tuple[str, str, str]
LEAST = 40                      # shorter than this, a text is a label and no box to read
PER_MINUTE = 230                # words a person reads
_WORDS = re.compile(r"[^\W\d_][\w'’-]*|\d[\d.,:/-]*\w*")
_ASKS = re.compile(r"\b(?:please|could you|can you|would you|need(?:s)? to|must|have to|has to|should|let me know|reply|respond|confirm|rsvp|send|submit|sign|review|"
                   r"approve|by (?:mon|tues|wednes|thurs|fri|satur|sun)day|by (?:tomorrow|tonight|noon|eod|end of)|due|deadline|asap|urgent|remember to|don['’]t forget)\b", re.IGNORECASE)
_EMPTY = frozenset("""a an the and or but if so of in on at to for from by with as is are was were be been it its this that these those i you he she we they
    them his her our your my me us do does did not no yes will would can could should may might have has had there here then than too very just also
    more most some any all each which who whom what when where why how about into over under up down out off again new one two get got make made""".split())


@dataclass(frozen=True)
class Reading:
    """What a box of text comes to."""

    words: int
    gist: str = ""                          # the sentence that says most of it
    topics: tuple[str, ...] = ()            # who and what it names, the most named first
    places: tuple[str, ...] = ()
    days: tuple[str, ...] = ()
    amounts: tuple[str, ...] = ()
    asks: tuple[str, ...] = ()              # what it wants of the reader
    links: tuple[str, ...] = ()
    sentences: tuple[str, ...] = ()

    @property
    def minutes(self) -> float:
        return self.words / PER_MINUTE

    @property
    def length(self) -> str:
        time = "a few seconds" if self.minutes < 0.25 else "half a minute" if self.minutes < 0.75 else "a minute" if self.minutes < 1.5 else f"{round(self.minutes)} minutes"
        return f"{self.words} words, {time} to read"


def _weights(sentences: Iterable[str]) -> dict[str, int]:
    count: dict[str, int] = {}
    for sentence in sentences:
        for word in {w.casefold() for w in _WORDS.findall(sentence)}:
            if word not in _EMPTY and len(word) > 2:
                count[word] = count.get(word, 0) + 1
    return count


def _gist(sentences: list[str]) -> str:
    """The sentence that carries most of what the others are about. The first one wins a draw: a text mostly opens with its point."""
    whole = [s for s in sentences if len(s.split()) >= 4 and not URL.fullmatch(s)]
    if not whole:
        return sentences[0] if sentences else ""
    weight = _weights(whole)
    best, best_score = whole[0], -1.0
    for number, sentence in enumerate(whole[:40]):
        said = {w.casefold() for w in _WORDS.findall(sentence)}
        score = sum(weight.get(w, 0) for w in said) / (len(said) + 6) ** 0.5
        score *= 1.25 if number == 0 else 1.0
        score *= 1.15 if _ASKS.search(sentence) or MONEY.search(sentence) or DATE.search(sentence) else 1.0
        score *= 0.6 if re.match(r"(?:hi|hello|hey|dear|thanks|thank you|regards|best|cheers|from|to|subject|sent)\b", sentence, re.IGNORECASE) else 1.0
        if score > best_score:
            best, best_score = sentence, score
    return best


def _day(found: datetime, timed: bool, now: datetime) -> str:
    gap = (found.date() - now.date()).days
    near = "today" if gap == 0 else "tomorrow" if gap == 1 else "yesterday" if gap == -1 else f"in {gap} days" if 1 < gap < 60 else f"{-gap} days ago" if -60 < gap < -1 else ""
    day = f"{DAYS[found.weekday()].capitalize()} {found.day} {found:%B}" + (f" {found.year}" if found.year != now.year else "")
    return day + (f" at {found:%H:%M}" if timed else "") + (f", {near}" if near else "")


def _unique(items: Iterable[str], most: int) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item for item in items if item))[:most]


@lru_cache(maxsize=96)
def _read(text: str, day: str) -> Reading:
    now = local_now()
    sentences = _sentences(text)
    words = len(_WORDS.findall(text))
    if not sentences:
        return Reading(words)
    days = []
    for sentence in sentences[:60]:
        when = read_when(sentence, now) if DATE.search(sentence) or re.search(r"\b(?:tomorrow|today|tonight|next week|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", sentence, re.IGNORECASE) else None
        if when:
            days.append(_day(when[0], when[1], now))
    amounts = [f"{found.group().strip()}" + (f" ({kind})" if (kind := _what_kind_of("", sentence)) else "") for sentence in sentences[:60] for found in MONEY.finditer(sentence)]
    amounts += [found.group().strip() for sentence in sentences[:60] for found in PERCENT.finditer(sentence)]
    where = _unique((place.said or place.name for place in places.find(text, 6)), 5)
    who = tuple(name for name in names(text) if name not in where and not any(name in place.split() or place in name.split() for place in where))[:5]
    return Reading(words, _gist(sentences), who, where, _unique(days, 4), _unique(amounts, 4),
                   _unique((s for s in sentences if _ASKS.search(s) and len(s) < 240), 2), _unique((u.rstrip(".,;") for u in URL.findall(text)), 3), tuple(sentences[:80]))


def read(text: str) -> Reading:
    """All of a box, read once: the same text on the same day is not read again."""
    return _read(" ".join(text.split(" ")).strip()[:8000], f"{local_now():%Y-%m-%d}")


def worth_reading(text: str) -> bool:
    return len(text.strip()) >= LEAST and len(_WORDS.findall(text)) >= 7


def box_of(target: Optional[Target], rungs: Iterable[Target] = ()) -> Optional[Target]:
    """The box of text the pointer is in: the smallest thing around what it is on that holds more than a line of it.
    A whole window's worth of text is the page and no box, unless nothing smaller is there."""
    if target is None or target.private:
        return None
    line = target.text if target.kind in ("word", "link", "line") else ""
    around = sorted((r for r in (target, *rungs) if r.text and not r.private and (r.kind != "window" or r.extra.get("box"))), key=lambda r: r.area)
    # A paragraph the app itself names is the box even where the word's line is all of it: a page gives a paragraph as one line.
    holding = [r for r in around if worth_reading(r.text) and (len(r.text) > len(line) + 12 or r.kind == "text" and r is not target and len(r.text) >= len(line))
               and r.area >= target.area and (r is target or r.kind not in ("word", "link"))]
    if not holding:
        return target if target.kind in ("line", "text", "field", "panel") and worth_reading(target.text) else None
    return next((r for r in holding if r.kind == "text"), holding[0])


def rows_of(reading: Reading, whole: bool = True) -> tuple[Row, ...]:
    """A box of text as the rows of a card: the most telling first, and no row for what it has not got."""
    rows: list[Row] = []
    if reading.gist:
        rows.append(("Says", reading.gist[:260], ""))
    if reading.asks and reading.asks[0] != reading.gist:
        rows.append(("Asks", reading.asks[0][:200], "change"))
    if reading.days:
        rows.append(("When", "; ".join(reading.days[:3]), ""))
    if reading.places:
        rows.append(("Where", ", ".join(reading.places[:4]), ""))
    if reading.amounts:
        rows.append(("Amounts", ", ".join(reading.amounts[:3]), ""))
    if reading.topics:
        rows.append(("Names", ", ".join(reading.topics[:4]), ""))
    if whole and reading.words >= 25:
        rows.append(("Length", reading.length, ""))
    return tuple(rows)


def _what_is(word: str, sentence: str, text: str, now: datetime) -> str:
    """What kind of thing a word is, as far as the text and what she knows can tell."""
    bare = word.strip(" .,:;!?()[]{}\"'“”‘’")
    if not bare:
        return ""
    around = sentence or text
    if MONEY.fullmatch(bare) or re.fullmatch(r"[$€£¥]?\d[\d,.]*[kKmM]?", bare) and MONEY.search(around) and bare in "".join(MONEY.findall(around)):
        return f"an amount of money, the {kind}" if (kind := _what_kind_of("", around)) else "an amount of money"
    if PERCENT.fullmatch(bare):
        return "a share in percent"
    if URL.fullmatch(bare):
        return "a web address"
    if re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", bare):
        return "a mail address"
    if VERSION.fullmatch(bare):
        return "a version number"
    spot = around.find(bare)
    for found in DATE.finditer(around):
        if spot >= 0 and found.start() <= spot < found.end() or found.group().casefold() == bare.casefold():
            when = read_when(found.group(), now)
            return f"part of a date: {_day(when[0], False, now)}" if when and found.group().casefold() != bare.casefold() else f"a date: {_day(when[0], False, now)}" if when else "a date"
    if re.fullmatch(r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|today|tonight", bare, re.IGNORECASE):
        when = read_when(bare, now)
        return f"a day: {_day(when[0], False, now)}" if when else "a day"
    if re.fullmatch(r"\d{1,2}[:.]\d{2}(?:\s?[ap]m)?|\d{1,2}\s?[ap]m", bare, re.IGNORECASE):
        return "a time of day"
    for found in MEASURE.finditer(around):
        if bare in found.group().split() or found.group() == bare:
            return f"a measure: {found.group()}"
    for place in places.find(around, 6, around=text):
        said = place.said or place.name
        if bare.casefold() in (said.casefold(), place.name.casefold()) or bare.casefold() in said.casefold().split():
            land = places.country_name(place.country) if place.country else ""
            return f"a place: {place.name}" + (f", {land}" if land and land != place.name else "")
    if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", bare):
        return "a number"
    named = names(text)
    if any(bare == name or bare in name.split() for name in named):
        return "a name"
    return ""


def word_rows(word: str, sentence: str, text: str, now: Optional[datetime] = None) -> tuple[Row, ...]:
    """One word, by what the box around it says: what it is, how often it comes, and what else is said of it there."""
    bare = word.strip(" .,:;!?()[]{}\"'“”‘’")
    if not bare or not text:
        return ()
    rows: list[Row] = []
    if what := _what_is(bare, sentence, text, now or local_now()):
        rows.append(("Is", what, ""))
    pattern = re.compile(rf"(?<!\w){re.escape(bare)}(?!\w)", re.IGNORECASE)
    times = len(pattern.findall(text))
    here = " ".join(sentence.split()).casefold()
    others = [s for s in _sentences(text) if pattern.search(s) and s.casefold() != here and s.casefold() not in here and here not in s.casefold()]
    if times > 1 and bare.casefold() not in _EMPTY:
        rows.append(("Here", f"{times} times in this text", ""))
        if others:
            rows.append(("Also", others[0][:200], ""))
    return tuple(rows)


def answer(question: str, text: str) -> str:
    """The sentence of a box that answers a question about it, or nothing when no sentence does. Words are matched, not meant."""
    asked = {w.casefold() for w in _WORDS.findall(question)} - _EMPTY - {"say", "says", "said", "tell", "text", "box", "paragraph", "mail", "note", "page", "mention", "mentions"}
    if not asked:
        return ""
    wants = "when" if re.search(r"\bwhen\b|what (?:day|date|time)\b", question, re.IGNORECASE) else "much" if re.search(r"how much|\bcost|\bprice|\bbudget", question, re.IGNORECASE) else \
        "where" if re.search(r"\bwhere\b", question, re.IGNORECASE) else "who" if re.search(r"\bwho\b", question, re.IGNORECASE) else ""
    best, best_score = "", 0.0
    for sentence in _sentences(text)[:120]:
        said = {w.casefold() for w in _WORDS.findall(sentence)}
        stems = sum(1 for a in asked if a in said or len(a) > 4 and any(s.startswith(a[:5]) for s in said))
        score = stems / (len(asked) ** 0.5)
        if wants == "when" and (DATE.search(sentence) or read_when(sentence)):
            score += 0.9
        if wants == "much" and (MONEY.search(sentence) or PERCENT.search(sentence)):
            score += 0.9
        if wants == "where" and places.find(sentence, 1, around=text):
            score += 0.9
        if wants == "who" and names(f". {sentence}"):
            score += 0.5
        if score > best_score:
            best, best_score = sentence, score
    return best if best_score >= (1.0 if wants else 0.7) else ""


def _q(text: str, most: int = 400) -> str:
    """A string as OpenUI Lang writes one."""
    import json
    return json.dumps(" ".join(str(text).split())[:most], ensure_ascii=False)


def card_of(text: str, subject: str = "") -> str:
    """The text laid out as a card, written in OpenUI Lang: what it says and asks, its days in order, its places on a map,
    and what could be done next. Composed by rule, with no model; a model may change it afterwards where it stands.
    Empty when there is too little to lay out."""
    from .places import find
    if not worth_reading(text):
        return ""
    reading = read(text)
    lines = []
    fields = [("says", "Says", reading.gist), *(("asks", "Asks", ask) for ask in reading.asks[:1]), ("amounts", "Amounts", ", ".join(reading.amounts[:4])),
              ("names", "Names", ", ".join(reading.topics[:5])), ("length", "Length", reading.length)]
    fields = [(key, label, value) for key, label, value in fields if value]
    for key, label, value in fields:
        lines.append(f"f_{key} = EntityField({_q(key)}, {_q(label)}, {_q(value)})")
    windows = ["text"]
    lines.insert(0, f"text = Window(\"text\", {_q(subject or 'This text', 80)}, EntityCard(\"file\", {_q(reading.gist or subject or 'This text', 160)}, {_q(reading.length)}, [{', '.join(f'f_{key}' for key, _, _ in fields)}]), \"primary_left\")")
    days = []
    for index, day in enumerate(reading.days[:6]):
        short = day.split(",")[0]
        # The sentence that names the day: by its number and month, as the text has them.
        about = next((s for s in reading.sentences if all(part.lower() in s.lower() for part in short.split()[1:3])), "") if len(short.split()) >= 3 else ""
        days.append(f"d{index}")
        lines.append(f"d{index} = TimelineEvent(\"d{index}\", {_q(short, 40)}, {_q(about or day, 200)})")
    if days:
        windows.append("when")
        lines.append(f"when = Window(\"when\", \"When\", Timeline([{', '.join(days)}]), \"bottom_strip\")")
    spots = [place for place in find(text, 6) if place.lat or place.lon]
    if spots:
        for index, place in enumerate(spots):
            lines.append(f"p{index} = Pin(\"p{index}\", {_q(place.said or place.name, 60)}, {place.lat:.4f}, {place.lon:.4f})")
        routes = [f"Route(\"p{index}\", \"p{index + 1}\")" for index in range(len(spots) - 1)] if 2 <= len(spots) <= 4 else []
        windows.append("where")
        lines.append(f"where = Window(\"where\", \"Where\", MapPin([{', '.join(f'p{index}' for index in range(len(spots)))}], null, [{', '.join(routes)}]), \"secondary_right\")")
    steps = [f"DeckAction({_q('remind:' + ask, 200)}, \"Put it on my schedule\", \"primary\")" for ask in reading.asks[:1] if reading.days]
    greeted = {found[1].lower() for found in re.finditer(r"\b(?:hi|hello|hey|dear|thanks|regards),? +(\w+)", text, re.IGNORECASE)}      # whom it is written to is no topic
    steps += [f"DeckAction({_q('look_up:' + topic, 90)}, {_q('Look up ' + topic, 48)})" for topic in [t for t in reading.topics if t.lower() not in greeted][:2]]
    if steps:
        windows.append("next")
        lines.append(f"next = Window(\"next\", \"What now?\", ActionDeck([{', '.join(steps)}]))")
    return "\n".join([f"root = Scene({_q(subject or 'What this says', 80)}, [{', '.join(windows)}], [], [], {_q(reading.gist, 200)})", *lines])
