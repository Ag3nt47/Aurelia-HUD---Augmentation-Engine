"""What a piece of screen says, worked out on this computer in under a millisecond or two.

No model is needed. It finds who and what is named, and the facts stated about them: a budget and
its amount, a release and its date, an owner and a name. These are what the braid ties together,
and what tells Aurelia that two things on two screens are about the same subject. A model, when
there is one, builds on this rather than starting from pixels.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Optional

from ..sense.watch import Focus

_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_MONTHS = "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
#: Three letters that stand for a currency, as they are written: in capitals, or "try" and "cad" would be money too.
_CODES = "USD|EUR|GBP|JPY|CHF|NOK|SEK|DKK|CAD|AUD|NZD|INR|CNY|RMB|KRW|MXN|BRL|PLN|CZK|HUF|TRY|ZAR|SGD|HKD|ILS|AED|SAR|THB"
MONEY = re.compile(rf"(?:[$€£¥₹₩₽₺₪฿]|\b(?-i:{_CODES})\s?)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|bn|million|billion)\b)?"
                   rf"|\b\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|bn|million|billion))?\s?(?:dollars|euros?|pounds|yen|kroner|kronor|krone|krona|kr|francs|rupees|pesos|yuan|zloty|rand|lira|dirhams|bucks|(?-i:{_CODES}))\b", re.IGNORECASE)
DATE = re.compile(rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|(?:{_MONTHS})\.? \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?|\d{{1,2}} (?:{_MONTHS})(?: \d{{4}})?|"
                  rf"(?:next |this |last )?(?:{_DAYS})|today|tomorrow|yesterday|Q[1-4](?: \d{{4}})?)\b", re.IGNORECASE)
PERCENT = re.compile(r"\b\d+(?:\.\d+)?\s?%")
MEASURE = re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?(?:ms|sec(?:onds?)?|min(?:utes?)?|hours?|days?|weeks?|months?|years?|kb|mb|gb|tb|fps|hz|khz|mhz|ghz|km|kg|px|users?|people|items?|tasks?|issues?|bugs?|tests?)\b", re.IGNORECASE)
VERSION = re.compile(r"\bv?\d+\.\d+(?:\.\d+)+\b|\bv\d+(?:\.\d+)?\b")
URL = re.compile(r"\bhttps?://[^\s<>\"')]+|\bwww\.[^\s<>\"')]+", re.IGNORECASE)
FILE = re.compile(r"\b[\w-]+\.(?:py|js|ts|tsx|cs|cpp|c|h|java|rs|go|md|txt|docx?|xlsx?|pptx?|pdf|csv|json|ya?ml|toml|html|css|png|jpe?g|svg|mp4|zip|log|ini|sh|ps1)\b", re.IGNORECASE)
_FIELD = re.compile(r"^\s*(?:[-*•]\s*)?([A-Za-z][\w /&'()-]{1,32}?)\s*(?::|=|\s-\s)\s*(\S.{0,118}?)\s*$")
_VERB = re.compile(r"\b(?:is|are|was|were|will|has|have|had|moves?|moved|can|must|should|needs?|said|set)\b", re.IGNORECASE)
_MONTH = re.compile(rf"(?:{_MONTHS}|{_DAYS})", re.IGNORECASE)
_NAME = re.compile(r"\b[A-Z][a-z]{2,}(?:[ -][A-Z][a-z]+){0,2}\b|\b[A-Z]{2,}[-_]?\d+\b|\b[A-Z][a-z]+[A-Z]\w+\b|\b[A-Z]{3,8}\b")
_COMMON = set("""the this that these those there here when where what which who why how and but for nor yet with from into onto over under about after before
    then than they them their your yours our ours his her its you she not now new open save file edit view help home menu tools search settings window tab
    page back next done cancel close yes editor browser desktop folder notepad are was were will would can could should may might must has have had does did let please thank thanks hello dear
    note notes section chapter table figure total all any each some more most other first last one two three also however because while since until
    see use using used add delete remove copy paste cut undo redo print format insert select untitled document text line word true false none null
    budget owner reviewer status date name title author subject priority deadline price cost amount summary description version""".split())


@dataclass(frozen=True)
class Fact:
    """Something stated: ``about`` has a ``key`` whose value is ``value``."""

    about: str
    key: str
    value: str
    kind: str = "text"           # money, date, percent, measure, version, text
    text: str = ""               # the sentence it was read in

    @property
    def slot(self) -> tuple[str, str]:
        return self.about.lower(), self.key.lower()

    def same_value(self, other: "Fact") -> bool:
        return _plain(self.value) == _plain(other.value)


def _plain(value: str) -> str:
    return re.sub(r"[\s,]+", "", value).strip(".;").casefold()


def _sentences(text: str) -> list[str]:
    parts = []
    for line in text.splitlines():
        parts += re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", line)
    return [" ".join(part.split()) for part in parts if part.strip()]


def names(text: str) -> list[str]:
    """Who and what is named, the most mentioned first. A capital letter that is only there
    because a sentence starts does not make a name, unless the word is named elsewhere too."""
    firm, weak = Counter(), Counter()
    for sentence in _sentences(text):
        for found in _NAME.finditer(sentence):
            words = found.group()
            start = found.start()
            first, _, rest = words.partition(" ")
            if first.lower() in _COMMON:  # "The Falcon", "New Jersey" loses little
                words, start = rest, start + len(first) + 1
            if not words or words.lower() in _COMMON or DATE.fullmatch(words) or _MONTH.fullmatch(words) or len(words) < 3:
                continue
            plain = re.fullmatch(r"[A-Z][a-z]+", words)
            (weak if plain and start == 0 else firm)[words] += 1
    for word, count in weak.items():
        if word in firm:
            firm[word] += count
    return [name for name, _ in firm.most_common(24)]


#: A time of the day, and what happens then: "departure at 06:00" and "leaves at 7:30 am" are both when it departs.
CLOCK = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?: ?[ap]\.?m\b\.?)?|\b1?\d ?[ap]\.?m\b\.?", re.IGNORECASE)
_AT = (("departure", r"depart|leav(?:e|es|ing)\b|set(?:s|ting)? off|takes? off|sails"), ("arrival", r"arriv|reach|gets? (?:in|there)|lands?\b"), ("briefing", r"briefing"), ("meeting", r"\bmeet"),
       ("dinner", r"\bdinner"), ("check-in", r"check[- ]?in"), ("deadline", r"deadline|\bdue\b|no later than"), ("start", r"\bstart|\bbegin|\bopens?\b|kick-?off"), ("end", r"\bends?\b|\bcloses?\b|finish"))


HAPPENS = frozenset(key for key, _ in _AT)


def _clock(said: str) -> str:
    """7:30 pm and 19:30 are one time."""
    found = re.match(r"(\d{1,2})(?::(\d\d))?\s*([ap])?", said.strip(), re.IGNORECASE)
    hour = int(found[1]) % 12 + (12 if found[3].lower() == "p" else 0) if found[3] else int(found[1])
    return f"{hour:02}:{found[2] or '00'}"


def _value_of(text: str) -> tuple[str, str]:
    """The telling part of a value and what kind it is."""
    for kind, pattern in (("money", MONEY), ("percent", PERCENT), ("date", DATE), ("version", VERSION), ("time", CLOCK), ("measure", MEASURE)):
        found = pattern.search(text)
        if found and kind == "time":
            return _clock(found.group()), kind
        if found:
            return found.group().strip(), kind
    return text.strip(" ."), "text"


#: The head of a mail says who wrote it, not something about them that another mail could contradict.
_MAIL_HEAD = frozenset(("from", "to", "cc", "bcc", "reply-to", "sent", "received", "subject", "re", "fw", "fwd"))
_IS_MAIL = re.compile(r"^\s*(?:from|to|subject)\s*:.*\n\s*(?:from|to|cc|sent|date|subject)\s*:", re.IGNORECASE | re.MULTILINE)


def facts(text: str, subject: str = "") -> list[Fact]:
    """What is stated. ``subject`` is what the text as a whole is about, for facts that name nothing."""
    out: dict[tuple, Fact] = {}

    def add(fact: Fact) -> None:
        out.setdefault((*fact.slot, fact.kind), fact)

    skipped = _MAIL_HEAD | {"date"} if _IS_MAIL.search(text) else _MAIL_HEAD
    for sentence in _sentences(text):
        sentence = " ".join(URL.sub(" ", sentence).split())     # an address states nothing, but what stands beside it may
        if not sentence or len(sentence) > 400:
            continue
        spoken = _FIELD.match(sentence)
        if spoken and len(spoken.group(2).split()) > 3 and _VERB.search(spoken.group(2)):
            sentence = spoken.group(2)  # "Sam: the release is set for Monday" is Sam speaking, not a field
        # "Owner: Priya. Reviewer: Sam." is two; so is "Owner: Priya, Reviewer: Sam".
        stated = False
        for piece in re.split(r"[;|]|(?<=\w),\s+(?=[A-Z][\w ]{1,20}:)", sentence):
            field = _FIELD.match(piece)
            if field and re.search(r"\d$", field.group(1)) and re.match(r"\d\d\b", field.group(2)):
                field = None                    # "at 7:30" is a time, and no field called "at 7"
            if field and len(field.group(1).split()) <= 4 and "://" not in piece:
                if field.group(1).strip().lower() in skipped:
                    stated = True
                    continue
                value, kind = _value_of(field.group(2))
                add(Fact(subject, field.group(1).strip().lower(), value, kind, sentence))
                stated = True
        if stated:
            continue
        who = names(f". {sentence}") or [w for w in re.findall(r"\b[A-Z][a-z]{2,}\b", sentence) if w.lower() not in _COMMON and not _MONTH.fullmatch(w)]
        if who:
            for kind, pattern in (("date", DATE), ("money", MONEY), ("percent", PERCENT), ("version", VERSION), ("measure", MEASURE)):
                found = pattern.search(sentence)
                if found and found.group() not in who:
                    add(Fact(who[0], _what_kind_of(kind, sentence), found.group(), kind, sentence))
        if (at := CLOCK.search(sentence)) and (what := min(((m.start(), key) for key, said in _AT if (m := re.search(said, sentence, re.IGNORECASE))), default=None)):
            add(Fact(who[0] if who else subject, what[1], _clock(at.group()), "time", sentence))
    return list(out.values())[:60]


def _what_kind_of(kind: str, sentence: str) -> str:
    """A date in "the release moves to Friday" is the release date; without such a word, a date."""
    for word in ("release", "launch", "deadline", "due", "meeting", "delivery", "budget", "cost", "price", "revenue", "salary", "latency", "coverage", "progress", "version", "fee"):
        if re.search(rf"\b{word}", sentence, re.IGNORECASE):
            return "deadline" if word == "due" else word
    return kind


@dataclass(frozen=True)
class Attention:
    """What the person is looking at, in words."""

    subject: str                 # the document, page or window
    app: str
    thing: str                   # the exact thing under the reticle
    kind: str
    sentence: str                # what is around it
    text: str                    # as much of the text there as the app gives
    path: tuple[str, ...] = ()

    def line(self) -> str:
        """One line for a model or a caption."""
        where = f" in {self.subject}" if self.subject else ""
        app = f" ({self.app})" if self.app and self.app.lower() not in self.subject.lower() else ""
        around = f", in “{self.sentence[:200]}”" if self.sentence and self.sentence != self.thing else ""
        return f"{KIND_WORDS.get(self.kind, 'the')} “{self.thing[:120]}”{around}{where}{app}" if self.thing else f"{self.subject}{app}"


KIND_WORDS = {"word": "the word", "line": "the line", "link": "the link", "control": "the control", "field": "the field", "image": "the picture",
              "shape": "a shape", "panel": "the area", "window": "the window", "text": "the text"}
_TAIL = re.compile(r"\s+[-–—|·]\s+[^-–—|·]{2,40}$")


def subject_of(title: str, app: str = "") -> str:
    """The document or page in a window's title: "*notes.txt (/tmp) - gedit" is notes.txt."""
    name = re.sub(r"^[*●•]\s*|^\(\d+\)\s*", "", title.strip())
    shorter = _TAIL.sub("", name)
    if shorter and (app and app.lower() in name[len(shorter):].lower() or re.search(r"chrome|firefox|edge|safari|brave|opera|studio|word|excel|powerpoint|notepad|mozilla|office|writer|calc|impress|acrobat|reader|paint|photos|player|viewer|editor", name[len(shorter):], re.IGNORECASE)):
        name = shorter
    name = re.sub(r"\s*\((?:[A-Za-z]:\\|/|~)[^)]*\)\s*$", "", name)
    return re.sub(r"\s*\(\d+\)$", "", name.strip())[:120]  # "Inbox (3)" is the inbox, however much is in it


#: The desktop's own places: they are gone past on the way to something, and tell no story.
_SHELL = {"taskbar", "program manager", "desktop", "start", "search", "system tray overflow window", "untitled", "new tab", "jump list", "task switching", "task view"}


def tells_nothing(subject: str) -> bool:
    """A taskbar with its clock, or a page that has only its address yet."""
    return subject.strip().casefold() in _SHELL or bool(re.match(r"(?:https?://|about:|[\w-]+(?:\.[\w-]+)+/)\S*$", subject.strip()))


def attend(focus: Focus) -> Optional[Attention]:
    """What the reticle is on, or None when it is on nothing or on something private."""
    target = focus.target
    if target is None or target.private or any(rung.private for rung in focus.rungs):
        return None
    texts = [rung.text for rung in focus.rungs if rung.text] + [target.text]
    # Words read off the picture bring one line each; an app's own text brings the page.
    longest = max(texts, key=len, default="")
    thing = target.label or (target.text[:80] if target.kind != "window" else "")
    return Attention(subject_of(target.window or (target.label if target.kind == "window" else ""), target.app), target.app, "" if target.kind == "window" else thing,
                     target.kind, target.text if target.kind in ("word", "link", "line") else "", longest, target.path)
