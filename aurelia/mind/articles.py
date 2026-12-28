"""Two articles laid side by side: what both say, where their figures differ, what only one of them has, whom each
lets speak, and which is newer. And what an article has to do with the other things one looked at.

No model is needed and nothing is asked of the internet: it works on the text of pages that were read already.
What it finds is taken from the articles word for word, so that nothing is put into anyone's mouth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional, Sequence

_SMALL = frozenset("""the a an of in on at to for from by with and or but is are was were be been being as it its this that these those after over into how why
what who whom when where which while will would could should can may might must has have had having not no nor so than then there here they them their he she his her
him we our us you your i my me also more most less least very much many some any all each every both either neither other another such only just even still yet
about above below under between among through during before since until against within without across around near per via says say said saying told tells tell
new news one two three four five six seven eight nine ten first second last next year years month months week weeks day days time times people person according
mr mrs ms dr prof sir monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october november december
if because although though however meanwhile whether out up down off back again now today yesterday tomorrow do does did done make makes made get gets got""".split())
#: Words in front of a name that are no part of it.
_OPENERS = frozenset("the a an in on at for but and so as if when while after before since with by to from this that these those it he she they we there here now however meanwhile".split())
_SAYS = r"(?:said|says|told|added|warned|argued|explained|wrote|noted|announced|claimed|stated|confirmed|insisted|admitted|acknowledged)"
_VOICE = re.compile(rf"((?:[A-Z][\w'’.-]+ ){{1,3}}[A-Z][\w'’-]+),?(?: [^,.]{{0,60}},)? {_SAYS}\b|\b{_SAYS} ((?:[A-Z][\w'’.-]+ ){{1,3}}[A-Z][\w'’-]+)|\b[Aa]ccording to ((?:[A-Z][\w'’.-]+ ){{1,3}}[A-Z][\w'’-]+)")
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12}
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "dozen": 12, "twenty": 20, "thirty": 30,
          "forty": 40, "fifty": 50, "hundred": 100}
_NO_UNIT = frozenset("and or of in on at to for from by with the a an is are was were has have had who which that as than but per more less about over under after before".split())
_FIGURE = re.compile(r"(?<![\w.:,])(?P<money>[$£€])?(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![:\d]|\.\d)(?:\s?(?P<scale>thousand|million|billion|trillion|bn|mn|tn|[kmb])\b)?(?P<pc>\s?%|\s?per ?cent\b|\s?percent\b)?"
                     r"(?:[ -](?P<unit>(?:[a-z°][a-z°/-]*)(?: [a-z][a-z-]*)?))?")
_WORD_FIGURE = re.compile(r"\b(?P<n>" + "|".join(_WORDS) + r")\b (?P<unit>[a-z][a-z-]*(?: [a-z][a-z-]*)?)", re.IGNORECASE)
_YEAR = re.compile(r"(?:19|20)\d\d")
#: What a count is of, where the word beside it does not say: "killing at least 12", "the toll rose to 15".
_SENSE = (("dead", r"kill\w*|dead|deaths?|died|dies|toll|fatalit\w+"), ("injured", r"injur\w*|wounded|hurt"), ("missing", r"missing|unaccounted"), ("arrested", r"arrest\w*|detain\w*"),
          ("magnitude", r"magnitude"), ("evacuated", r"evacuat\w*|displaced"))
_LABEL = {"dead": "the death toll", "injured": "the injured", "missing": "the missing", "arrested": "the arrests", "magnitude": "the magnitude", "evacuated": "those who had to leave", "money": "the money", "percent": "the share"}
#: Measures that are written without an s.
_MEASURES = frozenset("km kilometres kilometers miles mile metres meters feet ft mph kph knots kg kilograms tonnes tons pounds lbs litres liters gallons hectares acres degrees celsius fahrenheit c f gw mw kw twh gwh "
                      "people men women children students workers soldiers officers passengers residents homes houses buildings vehicles cars flights seats votes jobs cases species countries states cities".split())
_PEOPLE = frozenset("people men women children residents passengers person civilians soldiers officers workers students".split())


def _stem(word: str) -> str:
    return re.sub(r"(?:'s|’s|ies|es|s|ing|ed|ly)$", "", word.lower())[:7]


def sentences_of(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])[\"”’']?\s+(?=[\"“‘']?[A-Z0-9])|\n+", text) if len(s.strip()) > 25]


def names_in(text: str) -> dict[str, int]:
    """Who and what is named, and how often. A word that only ever begins a sentence is no name."""
    found: dict[str, int] = {}
    for sentence in sentences_of(text):
        words = sentence.split()
        run: list[str] = []
        for place, raw in enumerate([*words, ""]):
            word = raw.strip("\"“”‘’'(),;:!?")
            proper = bool(re.fullmatch(r"[A-Z][\w'’-]*\.?|[A-Z]{2,}", word)) and not (place == 0 and word.lower().rstrip(".") in _OPENERS)
            if proper and not (not run and word.lower().rstrip(".") in _SMALL and place == 0):
                run.append(word.rstrip(".") if not re.fullmatch(r"(?:[A-Z]\.)+|Dr\.|Mr\.|Ms\.|St\.", word) else word)
                if raw.rstrip("\"”’')").endswith((",", ";", ":", ".", "!", "?")):
                    proper = False              # the name ends with the clause
                else:
                    continue
            if run:
                first_word = place - len(run) == 0 and not proper or place - len(run) - (1 if proper else 0) <= 0
                name = " ".join(run[-4:]) if not proper else " ".join(run[-4:])
                name = re.sub(r"^(?:The|A|An|In|On|At|But|And|For|As|If|When|While|After|Before|Since|With|By|To|From|This|That|It|He|She|They|We|There|Mr|Mrs|Ms|Dr|Prof|Sir)\.? ", "", name)
                name = re.sub(r"['’]s$", "", name)
                lone_start = first_word and " " not in name
                if len(name) > 2 and name.lower() not in _SMALL and not name.isdigit():
                    found[name] = found.get(name, 0) + (0 if lone_start else 1)
                run = []
    whole = " " + text + " "
    return {name: max(count, len(re.findall(rf"(?<=[a-z,;] ){re.escape(name)}\b", whole))) for name, count in found.items()
            if count or re.search(rf"[a-z,;] {re.escape(name)}\b", whole)}


@dataclass
class Figure:
    said: str                   # as it stood there: "$3.2 billion", "12 people"
    amount: float
    unit: str                   # money, percent, or the stem of the word after it
    about: frozenset            # what the sentence is about, besides the figure
    sentence: str


def _sense(sentence: str, start: int, end: int) -> str:
    """The nearest word that says what is counted, in the same clause."""
    left = max(sentence.rfind(mark, 0, start) for mark in (",", ";", " and ", " but ", " while "))
    right = min((at for mark in (",", ";", " and ", " but ", " while ") if (at := sentence.find(mark, end)) >= 0), default=len(sentence))
    best = ("", 99)
    for name, pattern in _SENSE:
        for found in re.finditer(rf"\b(?:{pattern})\b", sentence, re.IGNORECASE):
            inside = left <= found.start() <= right
            far = min(abs(found.start() - end), abs(found.end() - start)) + (0 if inside else 40)
            if far < best[1] and far < 60:
                best = (name, far)
    return best[0]


def figures_in(text: str) -> list[Figure]:
    """Amounts with what they are of. One that says nothing of what it counts is left out."""
    out: list[Figure] = []
    for sentence in sentences_of(text):
        about = frozenset(_stem(w) for w in re.findall(r"[^\W\d_][\w'’-]{3,}", sentence) if w.lower() not in _SMALL)
        for found in [*_FIGURE.finditer(sentence), *_WORD_FIGURE.finditer(sentence)]:
            got = found.groupdict()
            raw = got["n"].lower()
            amount = float(_WORDS[raw]) if raw in _WORDS else float(raw.replace(",", ""))
            words = (got.get("unit") or "").split()
            scale = got.get("scale")
            if not scale and words and words[0] in ("million", "billion", "trillion", "thousand"):
                scale = words.pop(0)
            amount *= _SCALE.get((scale or "").lower(), 1)
            noun = next((w for w in words[:2] if w in _MEASURES or len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) and w not in _SMALL), "")
            if words and words[0] in _NO_UNIT:
                noun = ""
            sense = _sense(sentence, found.start("n"), found.end("n"))
            if got.get("money"):
                unit, said = "money", f"{got['money']}{got['n']}{' ' + scale if scale else ''}"
            elif got.get("pc") or words[:1] == ["percent"]:
                unit, said = "percent", f"{got['n']}%"
            elif sense and (not noun or noun in _PEOPLE or noun not in _MEASURES):
                unit, said = sense, f"{got['n']}{' ' + scale if scale else ''}"
            elif noun:
                unit, said = _stem(noun), f"{got['n']}{' ' + scale if scale else ''} {noun}"
            else:
                continue
            if _YEAR.fullmatch(got["n"]) and unit not in ("money", "percent") and not scale and not noun:
                continue                # a year is no amount
            out.append(Figure(said[:60], amount, unit, about - {unit, _stem(raw), _stem(noun)}, sentence))
    return out


def voices_in(text: str) -> list[str]:
    """Who is let to speak."""
    out: list[str] = []
    for found in _VOICE.finditer(text):
        name = next(g for g in found.groups() if g)
        name = re.sub(r"^(?:The|But|And|As|Mr|Mrs|Ms|Dr|Prof|Sir|Speaking|Earlier|Later|In|On)\.? ", "", name).strip()
        if len(name.split()) >= 2 and name not in out and name.split()[0].lower() not in _SMALL:
            out.append(name)
    return out[:8]


@dataclass
class Article:
    title: str
    site: str = ""
    at: str = ""                    # 2026-12-28
    by: str = ""
    text: str = ""
    address: str = ""

    @property
    def whole(self) -> str:
        return f"{self.title}. {self.text}"


@dataclass
class Compared:
    one: Article
    two: Article
    alike: int = 0                                                  # 0 to 100: how far they are about the same
    both: list[str] = field(default_factory=list)                   # names in both
    agree: list[tuple[str, str]] = field(default_factory=list)      # what of, the figure both give
    differ: list[tuple[str, str, str]] = field(default_factory=list)   # what of, the one says, the other says
    only_one: list[str] = field(default_factory=list)               # a sentence the other has nothing of
    only_two: list[str] = field(default_factory=list)
    names_one: list[str] = field(default_factory=list)              # named here and not there
    names_two: list[str] = field(default_factory=list)
    voices_one: list[str] = field(default_factory=list)
    voices_two: list[str] = field(default_factory=list)
    newer: str = ""                                                 # in words

    @property
    def same_story(self) -> bool:
        return self.alike >= 30

    def rows(self) -> list[list[str]]:
        """For a table: what, the one, the other. Where they differ comes first."""
        dash = "–"
        rows = [[f"Differs: {what}"[:60], a[:110], b[:110]] for what, a, b in self.differ[:5]]
        rows += [[f"Both: {what}"[:60], value[:110], value[:110]] for what, value in self.agree[:4]]
        if self.both:
            rows.append(["Both name", _list(self.both[:5])[:110], _list(self.both[:5])[:110]])
        if self.names_one or self.names_two:
            rows.append(["Named only here", _list(self.names_one[:4])[:110] or dash, _list(self.names_two[:4])[:110] or dash])
        if self.voices_one or self.voices_two:
            rows.append(["Lets speak", _list(self.voices_one[:3])[:110] or dash, _list(self.voices_two[:3])[:110] or dash])
        for n in range(max(len(self.only_one[:2]), len(self.only_two[:2]))):
            rows.append(["Only here", (self.only_one[n] if n < len(self.only_one) else dash)[:110], (self.only_two[n] if n < len(self.only_two) else dash)[:110]])
        rows.append(["Published", self.one.at or dash, self.two.at or dash])
        if self.one.by or self.two.by:
            rows.append(["By", self.one.by[:110] or dash, self.two.by[:110] or dash])
        return rows

    def words(self) -> str:
        """Said aloud: short, and the difference first."""
        a, b = self.one.site or "The first", self.two.site or "the second"
        if a == b:
            a, b = "The first", "the second"
        if not self.same_story:
            said = f"These are two different stories. {a}: {_short(self.one.title)}. {b[:1].upper() + b[1:]}: {_short(self.two.title)}."
            return said + (f" Both name {_list(self.both[:3])}." if self.both else " They have no name in common.")
        said = f"{a} and {b} write about the same story."
        if self.both:
            said += f" Both name {_list(self.both[:3])}."
        if self.differ:
            what, x, y = self.differ[0]
            said += f" They differ on {plain(what)}: {a} says {x}, {b} says {y}."
            if len(self.differ) > 1:
                said += f" And on {len(self.differ) - 1} more."
        elif self.agree:
            said += f" They agree on {plain(self.agree[0][0])}: {self.agree[0][1]}."
        else:
            said += " I found no figure that they both give."
        for who, voices, other in ((a, self.voices_one, self.voices_two), (b, self.voices_two, self.voices_one)):
            alone = [v for v in voices if v not in other]
            if alone:
                said += f" Only {who} lets {alone[0]} speak."
                break
        if self.newer:
            said += f" {self.newer}"
        return said


def _list(items: Sequence[str]) -> str:
    items = list(items)
    return ", ".join(items[:-1]) + (" and " if len(items) > 1 else "") + items[-1] if items else ""


def _short(title: str) -> str:
    return re.split(r" [|–—] ", title)[0].strip().rstrip(".")[:120]


def _day(text: str) -> Optional[date]:
    found = re.match(r"(\d{4})-(\d\d)-(\d\d)", text or "")
    try:
        return date(int(found[1]), int(found[2]), int(found[3])) if found else None
    except ValueError:
        return None


def _what_of(one: Figure, two: Figure) -> str:
    """A few words for what a figure counts: what it is of, and what both sentences have in common."""
    shared = one.about & two.about
    words = [w for w in re.findall(r"[^\W\d_][\w'’-]{3,}", one.sentence) if _stem(w) in shared and w.lower() not in _SMALL and w.lower() not in _SCALE]
    told = list(dict.fromkeys(w if w[0].isupper() else w.lower() for w in words))[:2]
    unit = _LABEL.get(one.unit) or next((w for w in one.said.split()[1:] if _stem(w) == one.unit), one.unit)
    return f"{unit} ({', '.join(told)})" if told and one.unit not in ("dead", "injured", "missing", "magnitude") else unit


def plain(what: str) -> str:
    return re.sub(r" \(.*\)$", "", what)


def _close(a: float, b: float) -> bool:
    return a == b or abs(a - b) <= 0.005 * max(abs(a), abs(b))


def compare(one: Article, two: Article) -> Compared:
    out = Compared(one, two)
    names = [names_in(f"{_short(a.title)}. {a.text}") for a in (one, two)]
    lower = [{n.lower(): n for n in found} for found in names]
    texts = [a.whole.lower() for a in (one, two)]
    in_both = [n for n in names[0] if n.lower() in lower[1] or len(n) > 4 and re.search(rf"\b{re.escape(n.lower())}\b", texts[1])]
    in_both += [n for n in names[1] if n not in in_both and n.lower() not in lower[0] and len(n) > 4 and re.search(rf"\b{re.escape(n.lower())}\b", texts[0])]
    # A surname stands for the whole name, where both are there.
    in_both = [n for n in in_both if not any(n != m and re.search(rf"\b{re.escape(n)}\b", m) for m in in_both)]
    weight = lambda n: (names[0].get(n, 0) + names[1].get(n, 0)) * (2 if " " in n else 1)      # noqa: E731
    out.both = sorted(in_both, key=lambda n: -weight(n))[:8]
    shared = {n.lower() for n in in_both}
    for mine, theirs, kept in ((names[0], texts[1], out.names_one), (names[1], texts[0], out.names_two)):
        alone = [n for n in mine if n.lower() not in shared and not re.search(rf"\b{re.escape(n.lower())}\b", theirs) and mine[n] >= 1 and not any(re.search(rf"\b{re.escape(n)}\b", m) for m in in_both)]
        kept.extend(sorted(alone, key=lambda n: -(mine[n] * (2 if " " in n else 1)))[:5])
    title = [{_stem(w) for w in re.findall(r"[^\W\d_][\w'’-]{3,}", _short(a.title)) if w.lower() not in _SMALL} for a in (one, two)]
    heads = len(title[0] & title[1]) / max(1, min(len(title[0]), len(title[1])))
    most = max(1, min(len(names[0]), len(names[1]), 12))
    out.alike = round(100 * min(1.0, 0.55 * min(1.0, len(in_both) / (0.5 * most)) + 0.45 * min(1.0, heads / 0.5))) if in_both or heads else 0
    if len(in_both) < 2 and heads < 0.34:
        out.alike = min(out.alike, 25)
    # -- figures
    theirs = figures_in(two.whole)
    taken: set[int] = set()
    seen: set[tuple] = set()
    for mine in figures_in(one.whole):
        least = 2 if mine.unit in ("money", "percent") else 0 if mine.unit in _LABEL else 1
        fits = [(len(mine.about & f.about), -n, n) for n, f in enumerate(theirs) if n not in taken and f.unit == mine.unit and len(mine.about & f.about) >= least]
        if not fits:
            continue
        exact = [n for _, _, n in fits if _close(theirs[n].amount, mine.amount)]
        n = exact[0] if exact else max(fits)[2]
        if not exact and max(fits)[0] < (3 if mine.unit in ("money", "percent") else least):
            continue                    # too little in common to say that both count the same thing
        other = theirs[n]
        taken.add(n)
        what = _what_of(mine, other)
        if (what, mine.unit) in seen:
            continue
        seen.add((what, mine.unit))
        if exact:
            out.agree.append((what, mine.said))
        else:
            out.differ.append((what, mine.said, other.said))
    # -- what only one of them has
    for mine, theirs_text, kept in ((one, texts[1], out.only_one), (two, texts[0], out.only_two)):
        their_stems = {_stem(w) for w in re.findall(r"[^\W\d_][\w'’-]{3,}", theirs_text)}
        ranked = []
        for place, sentence in enumerate(sentences_of(mine.text)):
            if not 50 <= len(sentence) <= 260 or sentence.count('"') + sentence.count("“") > 0 and len(sentence) < 70:
                continue
            words = {_stem(w) for w in re.findall(r"[^\W\d_][\w'’-]{3,}", sentence) if w.lower() not in _SMALL}
            new = words - their_stems
            if len(new) >= 3 and len(new) >= 0.45 * len(words):
                ranked.append((-len(new) / max(4, len(words)) - (0.15 if re.search(r"\d", sentence) else 0), place, sentence))
        kept.extend(s for _, _, s in sorted(ranked)[:2])
    voices = [voices_in(a.text) for a in (one, two)]
    out.voices_one, out.voices_two = voices
    days = (_day(one.at), _day(two.at))
    if all(days) and days[0] != days[1]:
        apart = abs((days[0] - days[1]).days)
        late = (one.site or "The first") if days[0] > days[1] else (two.site or "The second")
        out.newer = f"{late}'s is {'a day' if apart == 1 else f'{apart} days'} newer."
    return out


def relate(article: Article, threads: Iterable[tuple[str, Iterable[str]]], looked_at: Iterable[str] = ()) -> list[str]:
    """What an article has to do with what else was read, planned or looked at. ``threads`` are a name and the names in it."""
    text, out = article.whole, []
    for name, known in threads:
        both = [n for n in known if len(n) > 3 and re.search(rf"\b{re.escape(n)}\b", text)]
        if len(both) > 1 or both and (both[0] in article.title or len(both[0]) > 7):
            out.append(f"{name}: both name {_list(both[:3])}")
    low = text.lower()
    for thing in looked_at:
        word = thing.lower().split(" or ")[0].strip()
        if len(word) > 3 and re.search(rf"\b{re.escape(word)}s?\b", low) and not any(word in line.lower() for line in out):
            out.append(f"You looked at {'an' if word[0] in 'aeiou' else 'a'} {word}: this is about one")
    return out[:5]


def spoken(text: str, most: int = 300) -> list[str]:
    """In pieces short enough to be said in one breath, cut between sentences."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?]) ", text):
        if out and len(out[-1]) + len(sentence) < most:
            out[-1] += " " + sentence
        else:
            out.append(sentence[:most])
    return out
