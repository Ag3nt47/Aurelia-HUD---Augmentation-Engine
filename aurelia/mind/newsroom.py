"""A story in depth: what other outlets write about it, what happened when and where, what only one of them says, and what
may come next.

It begins with whatever article or topic is at hand and knows of none beforehand. The names in it are looked for in the
latest reports of a dozen outlets, the best of those are read in full, and their dated sentences become one order of events.

What may come next is told apart from what is known, every time. There are three kinds: what somebody has announced,
what somebody expects and is named with it, and what follows if things go on as they did. The last is hers, and is called
an estimate. No sentence is made up: each happening and each outlook has the words it rests on and who wrote them.
"""

from __future__ import annotations

import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import get_close_matches
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from functools import lru_cache
from typing import Callable, Iterable, Optional, Sequence

from .articles import _BOILER, Article, _day, _list, _short, figures_in, names_in, sentences_of, site_name
from .pages import read_page
from .places import Place, _named, _place, _table, country_name, find
from .places import plain as plain_name

log = logging.getLogger("aurelia.mind")
FEEDS = {"BBC": "https://feeds.bbci.co.uk/news/world/rss.xml", "The Guardian": "https://www.theguardian.com/world/rss", "NPR": "https://feeds.npr.org/1004/rss.xml",
         "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml", "DW": "https://rss.dw.com/rdf/rss-en-all", "France 24": "https://www.france24.com/en/rss", "Sky News": "https://feeds.skynews.com/feeds/rss/world.xml",
         "ABC Australia": "https://www.abc.net.au/news/feed/51120/rss.xml", "CBC": "https://www.cbc.ca/webfeed/rss/rss-world", "BBC Business": "https://feeds.bbci.co.uk/news/business/rss.xml",
         "BBC Science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "Guardian Technology": "https://www.theguardian.com/technology/rss", "NPR News": "https://feeds.npr.org/1001/rss.xml"}
_OUTLET = re.compile(r" (?:Business|Science|Technology|News)$")
KEEP_S = 600.0                  # a feed is asked again after so long
MOST = 6                        # so many reports are read in full

#: What kind of thing happened. The first that fits. Any story is made of these: a war, a strike, a trial or a storm.
KINDS = (
    ("Movement", r"advanc(?:e|es|ed|ing)|captur(?:e|es|ed|ing)|seiz(?:e|es|ed|ing)|recaptur\w+|retak\w+|retook|liberat\w+|withdr[ae]w\w*|withdrawn|retreat\w*|pull(?:ed|ing) (?:back|out)|cross(?:ed|ing) (?:the border|into)|deploy(?:s|ed|ing|ment)?|"
                 r"redeploy\w*|push(?:ed|ing)? (?:into|towards?|back|west|east|north|south)|enter(?:ed|ing) (?:the )?[A-Z]|(?:took|taken|take|taking|lost|gain(?:ed|ing)?) (?:full )?control|encircl\w+|reinforc\w+|mobili[sz]\w+|gained ground|surrounded|foothold"),
    ("Attack", r"(?:air ?|drone |missile )?str(?:ikes?|uck)(?! (?:a )?(?:deal|agreement|balance))|shell(?:ed|ing)|bomb(?:ed|ing|ardment|s)?|attack(?:s|ed|ing)?|shot down|intercept\w+|explosions?|missiles?|drones?|raid(?:s|ed)?|gunfire|shooting|killed"),
    ("Talks", r"talks|negotiat\w+|ceasefire|cease-fire|truce|summit|met with|meeting|mediat\w+|peace (?:plan|deal|proposal)|diplomats?|envoys?|agree(?:d|ment)|deal|treaty"),
    ("Decision", r"vot(?:e|ed|es|ing)|approv\w+|ban(?:s|ned)?|sanction\w*|rul(?:ed|ing)|sentenced|convicted|charged|elected|law|decree|appoint\w+|resign\w+|sacked|announced|signed|launch(?:ed|es)?|tariffs?"),
    ("Nature", r"earthquake|quake|flood\w*|storm|hurricane|typhoon|cyclone|wildfires?|eruption|landslides?|drought|heatwave|aftershocks?"),
    ("Protest", r"protest\w*|rall(?:y|ied|ies)|demonstrat\w+|walkout|on strike|riot\w*"),
    ("Figures", r"(?:rose|risen|fell|fallen|climbed|dropped|jumped|plunged|slipped|surged|grew|shrank) (?:by |to |from )?[\d$€£]"),
)
_KINDS = tuple((name, re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE)) for name, pattern in KINDS)
_MONTHS = {m: n for n, m in enumerate("january february march april may june july august september october november december".split(), 1)}
_MONTHS |= {m[:3]: n for m, n in _MONTHS.items()} | {"sept": 9}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE = re.compile(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({_MONTH})\.?|({_MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?)(?:,? (\d{{4}}))?\b(?!\s?(?:percent|%))", re.IGNORECASE)
_WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
_WEEKDAY = re.compile(rf"\b(next |last |this |coming )?({'|'.join(_WEEK)})\b", re.IGNORECASE)
_NEAR = ((re.compile(r"\b(?:today|this morning|this afternoon|this evening|tonight|earlier today)\b", re.IGNORECASE), 0), (re.compile(r"\byesterday\b", re.IGNORECASE), -1), (re.compile(r"\btomorrow\b", re.IGNORECASE), 1))
_AHEAD = re.compile(r"\b(?:will|(?:is|are) (?:due|set|scheduled|expected|likely|planning|poised|preparing) to|plans? to|(?:is|are) to (?:meet|vote|hold|begin|start|open|visit|decide|resume)|would|due (?:on|in|to)|scheduled for|expected (?:on|in)|"
                    r"could|may|might|ahead of|next (?:week|month|year)|in the coming (?:days|weeks|months)|by the end of)\b", re.IGNORECASE)
_HEDGED = re.compile(r"\b(?:could|may|might|would|possibl[ey]|unless|if|risk|fears?|hopes?|unclear)\b", re.IGNORECASE)
_EXPECTS = re.compile(r"\b(?:expects?|expected|warn(?:s|ed|ing)?|predict(?:s|ed)?|forecast(?:s|ed)?|analysts?|experts?|economists?|estimates?|believes?|likely|fears?)\b", re.IGNORECASE)
_CAPTION = re.compile(r"\((?:[^()]{0,40}[:/] ?)?[^()]{2,40}(?:/[^()]{2,30})?\)\W*$|^(?:photos?|images?|pictures?|video|footage|satellite images)\b", re.IGNORECASE)
_FORESEES = re.compile(r"\b(?:expects?|predict(?:s|ed)?|forecast(?:s|ed)?|warn(?:s|ed) (?:of|that))\b", re.IGNORECASE)
_TRUCE = re.compile(r"\b(?:truce|cease-?fire|pause in (?:the )?fighting|armistice)\b", re.IGNORECASE)
_PAST = re.compile(r"\bwould have\b|\bcould have\b|\bmay have\b|\bmight have\b|\bwas due to\b|\bhad been due\b|\bwere due to\b")


@dataclass
class Report:
    """What one outlet wrote."""

    outlet: str
    article: Article
    whole: bool = False             # read in full, and not only the lines of the feed

    @property
    def day(self) -> Optional[date]:
        return _day(self.article.at)


@dataclass
class Happening:
    day: date
    kind: str
    said: str                       # the sentence
    outlets: list[str]
    places: list[Place] = field(default_factory=list)
    dated: bool = True              # the sentence gives the day; otherwise it is the day of the report
    names: frozenset = frozenset()


@dataclass
class Outlook:
    """What may come, and what that rests on."""

    what: str
    kind: str                       # announced, expected, estimate
    chance: str                     # likely, possible, open
    rests: str
    outlets: list[str] = field(default_factory=list)
    day: Optional[date] = None


@dataclass
class Briefing:
    topic: str
    names: list[str]
    reports: list[Report] = field(default_factory=list)
    happenings: list[Happening] = field(default_factory=list)
    agree: list[tuple[str, str, list[str]]] = field(default_factory=list)      # what of, the figure, who gives it
    differ: list[tuple[str, dict[str, str]]] = field(default_factory=list)     # what of, who says what
    alone: list[tuple[str, str]] = field(default_factory=list)                 # an outlet, and what only it has
    outlook: list[Outlook] = field(default_factory=list)
    ties: list[str] = field(default_factory=list)                              # what it has to do with what the person read or planned

    @property
    def outlets(self) -> list[str]:
        return list(dict.fromkeys(r.outlet for r in self.reports))


# -- finding the reports
def names_of(topic: str) -> list[str]:
    """What to look for, from a few words of the person's: "the war in Ukraine" is about Ukraine, and the war ranks the reports."""
    out: list[str] = []
    for part in re.split(r"\s*(?:,| and )\s*", topic):
        part = re.sub(r"^(?:the|a|an|this|that)\s+", "", part.strip(" .?!"), flags=re.IGNORECASE)
        proper = re.findall(r"\b[A-Z][\w'’-]+(?: [A-Z][\w'’-]+)*", part)
        if not proper:                          # typed without capitals: a place is still a name
            from .places import _country_names, look_up
            proper = [w.capitalize() for w in part.split() if len(w) > 3 and (_country_names().fullmatch(w.capitalize()) or look_up(w.capitalize()) is not None)]
        out += [name for name in proper or ([part] if part else []) if name not in out]
    return out


def topic_of(article: Article) -> list[str]:
    """The names a story turns on, the weightiest first."""
    found = names_in(f"{_short(article.title)}. {article.text[:6000]}")
    title = article.title.lower()
    sites = {w.lower() for w in article.site.split()}
    ranked = sorted(found, key=lambda n: -(found[n] * (1.5 if " " in n else 1) + (4 if n.lower() in title else 0)))
    kept: list[str] = []
    for name in ranked:
        if len(name) < 3 or name.lower() in sites or name.lower() in _WEEK or name.lower() in _MONTHS or any(name in k or k in name for k in kept):
            continue
        kept.append(name)
    return kept[:8]


def _stems(text: str) -> set[str]:
    return {w.lower()[:6] for w in re.findall(r"[^\W\d_][\w'’-]{3,}", text)}


def read_feed(outlet: str, body: bytes) -> list[Report]:
    if b"<!DOCTYPE" in body[:2000] or b"<!ENTITY" in body[:4000]:
        return []
    out = []
    for item in ET.fromstring(body).iter():
        if item.tag.rsplit("}", 1)[-1] != "item":
            continue
        got = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in item}
        when = got.get("pubDate") or got.get("date") or ""
        try:
            at = parsedate_to_datetime(when).date().isoformat() if not re.match(r"\d{4}-", when) else when[:10]
        except (ValueError, TypeError):
            at = ""
        text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(got.get("description", ""))))
        if got.get("title") and got.get("link", "").startswith("https://"):
            out.append(Report(_OUTLET.sub("", outlet).replace("Guardian", "The Guardian") if outlet not in ("Sky News", "The Guardian") else outlet,
                              Article(html.unescape(got["title"]), outlet, at, "", " ".join(text.split())[:900], got["link"])))
    return out


class Newsroom:
    """``raw`` gets an address, as the lookup does. Feeds are kept for some minutes."""

    def __init__(self, raw: Callable[..., bytes], feeds: Optional[dict[str, str]] = None) -> None:
        self._raw, self.feeds = raw, FEEDS if feeds is None else feeds
        self._kept: dict[str, tuple[float, list[Report]]] = {}

    def latest(self) -> list[Report]:
        """Everything the outlets have on their front pages now."""
        def one(name: str) -> list[Report]:
            at, held = self._kept.get(name, (-1e9, []))
            if time.monotonic() - at < KEEP_S:
                return held
            try:
                held = read_feed(name, self._raw(self.feeds[name]))
            except (OSError, ValueError, ET.ParseError) as error:
                log.info("%s was not reached: %s", name, error)
                return held
            self._kept[name] = (time.monotonic(), held)
            return held
        with ThreadPoolExecutor(6) as pool:
            return [r for all_ in pool.map(one, self.feeds) for r in all_]

    def about(self, names: Sequence[str], words: str = "", but: str = "", most: int = MOST) -> list[Report]:
        """The reports on this, the closest first and not all from one outlet, and the best of them read in full."""
        want = _stems(words)
        ranked = []
        for n, report in enumerate(self.latest()):
            if but and report.article.address.split("?")[0] == but.split("?")[0]:
                continue
            text = report.article.whole
            hits = [name for name in names if re.search(rf"\b{re.escape(name)}", text, re.IGNORECASE)]
            first = 2.0 if names and names[0] in hits else 0.0
            score = first + len(hits) + 0.25 * len(want & _stems(report.article.title))
            if score >= (2 if len(names) < 3 else 3.5):           # the country alone is not the story
                ranked.append((-score, n, report))
        picked: list[Report] = []
        for lap in (1, 2, 3):                   # one from each outlet first, then a second
            for _, _, report in sorted(ranked, key=lambda r: r[:2]):
                if report not in picked and sum(p.outlet == report.outlet for p in picked) < lap and not any(p.article.address == report.article.address for p in picked):
                    picked.append(report)
        picked = picked[:2 * most or 12]
        with ThreadPoolExecutor(4) as pool:
            for report, page in zip(picked[:most], pool.map(self._whole, picked[:most])):
                if page is not None:
                    report.article, report.whole = page, True
        return picked

    def _whole(self, report: Report) -> Optional[Article]:
        try:
            page = read_page(report.article.address, self._raw)
        except (OSError, ValueError) as error:
            log.info("A report could not be read: %s", error)
            return None
        if page is None or len(page.text) < 400:
            return None
        return Article(page.title or report.article.title, report.outlet, page.at or report.article.at, page.by, page.text, report.article.address)

    def brief(self, article: Optional[Article], topic: str = "", today: Optional[date] = None) -> Briefing:
        """All of it, from an article or a few words."""
        today = today or datetime.now().date()
        names = topic_of(article) if article is not None else names_of(topic)
        out = Briefing(topic or (_short(article.title) if article else ""), names)
        found = self.about(names, article.title if article else topic, article.address if article else "")
        own = [Report(site_name(article.site) or "This article", article, True)] if article is not None and len(article.text) > 200 else []
        out.reports = own + found
        out.happenings = happenings(out.reports, names, today)
        _figures(out, today)
        out.outlook = outlook(out, today)
        return out


# -- what happened
def day_of(sentence: str, written: date) -> tuple[Optional[date], bool]:
    """The day a sentence speaks of, and whether it is still ahead of the day it was written."""
    if found := _DATE.search(sentence):
        number, month = int(found[1] or found[4]), _MONTHS[(found[2] or found[3]).lower()]
        if (found[2] or found[3]) == "may":     # "may 12" is a guess and no date
            return None, False
        year = int(found[5]) if found[5] else written.year
        try:
            day = date(year, month, number)
        except ValueError:
            return None, False
        if not found[5]:                        # the nearest one: in January, "28 December" is behind
            day = min((d for y in (year - 1, year, year + 1) if (d := _safe(y, month, number)) is not None), key=lambda d: abs((d - written).days))
        return day, day > written
    for pattern, shift in _NEAR:
        if pattern.search(sentence):
            return written + timedelta(days=shift), shift > 0
    found = _WEEKDAY.search(sentence)
    if not found and re.search(r"\b(?:overnight|last night)\b", sentence, re.IGNORECASE):
        return written - timedelta(days=1), False
    if found:
        back = (written.weekday() - _WEEK.index(found[2].lower())) % 7
        ahead = (found[1] or "").strip().lower() in ("next", "coming") or bool(_AHEAD.search(sentence[:found.start()])) and not _PAST.search(sentence)
        if ahead:
            return written + timedelta(days=(7 - back) if back else 7), True
        return written - timedelta(days=back + (7 if (found[1] or "").strip().lower() == "last" and back == 0 else 0)), False
    return None, False


def _safe(year: int, month: int, number: int) -> Optional[date]:
    try:
        return date(year, month, number)
    except ValueError:
        return None


def kind_of(sentence: str) -> str:
    """Whatever comes first in the sentence tells what it is about, as a movement does before the shelling that followed."""
    found = [(m.start(), n, name) for n, (name, pattern) in enumerate(_KINDS) if (m := pattern.search(sentence))]
    return min(found, key=lambda f: (f[1] > 1, f[0]))[2] if found else ""


_TOWARDS = re.compile(r"\b(?:in|at|of|on|near|towards?|to|from|into|outside|around|through|between|and|north|south|east|west|cit(?:y|ies)|towns?|villages?|port|region|province) (?:the )?$", re.IGNORECASE)


def lands_of(reports: Iterable[Report]) -> set[str]:
    """The countries a story takes place in: named outright, or of the towns that are plain to see."""
    seen: Counter = Counter()
    for report in reports:
        for place in find(report.article.whole[:5000], 12):
            seen[place.country] += 1
    return {land for land, n in seen.most_common(3) if n > 1}


def places_in(sentence: str, lands: set[str]) -> list[Place]:
    """The towns of a sentence. In a story about a country, a word with a capital that is a town there, and stands where a place stands, is that town."""
    out = [p for p in find(sentence, 4) if p.name]
    for m in re.finditer(r"\b[A-Z][\w'’-]+(?: [A-Z][\w'’-]+)?\b", sentence):
        if not _TOWARDS.search(sentence[max(0, m.start() - 24):m.start()]) or any(m[0] in (p.name, p.said) for p in out):
            continue
        for said in dict.fromkeys((m[0], m[0].split()[0])):
            place = _town(said, lands)
            if place is not None and place.name not in {p.name for p in out}:
                out.append(place)
                break
    return out[:5]


@lru_cache(maxsize=8)
def _towns(lands: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(name for name, lines in _table().items() if len(name) >= 7 and any(_place(line).country in lands for line in lines))


def _town(said: str, lands: set[str]) -> Optional[Place]:
    found = [p for p in _named(said) if p.country in lands]
    if not found and len(said) >= 7:            # Zaporizhzhia stands as Zaporizhzhya in the table: within one country, nearly the same name is the same town
        near = get_close_matches(plain_name(said), _towns(tuple(sorted(lands))), 1, 0.88)
        found = [p for p in _named(near[0]) if p.country in lands] if near else []
    return replace(max(found, key=lambda p: p.people), said=said) if found else None


def _concerns(names: Sequence[str], sentence: str) -> bool:
    """Names one of them, or the short form of it: the Alliance, of the Northern Alliance."""
    return any(re.search(rf"\b{re.escape(w)}", sentence, re.IGNORECASE) for name in names for w in (name, *(p for p in name.split()[-1:] if len(p) > 5)))


def happenings(reports: Iterable[Report], names: Sequence[str], today: date, back: int = 45) -> list[Happening]:
    """The dated sentences of all reports, in their order. Two outlets on one thing make one entry with both named."""
    out: list[Happening] = []
    reports = list(reports)
    lands = lands_of(reports)
    for report in reports:
        written = report.day or today
        for n, sentence in enumerate(sentences_of(f"{report.article.text}" if report.whole else f"{_short(report.article.title)}. {report.article.text}")):
            if len(sentence) > 340 or _BOILER.search(sentence) or _CAPTION.search(sentence):
                continue
            kind = kind_of(sentence)
            day, ahead = day_of(sentence, written)
            if not kind or ahead or day is None and (n > 1 or _EXPECTS.search(sentence)) or _AHEAD.search(sentence) and day is None:
                continue
            when = day or written
            if not today - timedelta(days=back) <= when <= today + timedelta(days=1):
                continue
            inside = frozenset(names_in(f"So, {sentence}"))
            places = places_in(sentence, lands)
            if not _concerns(names, sentence) and not places:
                continue
            twin = next((h for h in out if h.day == when and h.kind == kind and (len(h.names & inside) >= 2 or {p.name for p in h.places} & {p.name for p in places}) and report.outlet not in h.outlets
                         and len(_stems(h.said) & _stems(sentence)) >= 3), None)
            if twin is not None:
                twin.outlets.append(report.outlet)
                twin.names |= inside
                twin.dated |= day is not None
                continue
            if any(h.said == sentence for h in out):
                continue
            out.append(Happening(when, kind, sentence.strip(), [report.outlet], places, day is not None, inside))
    return sorted(out, key=lambda h: (h.day, -len(h.outlets)))


_AT = re.compile(r"\b(?:in|at|on|near|outside|around) (?:the (?:city|town|village|region|port) of )?([A-Z][\w'’-]{3,})\b(?!,? \d)")


@lru_cache(maxsize=1)
def _COUNTRIES() -> frozenset:
    from .places import _countries
    return frozenset(n.title() for n in _countries().values()) | {w.title() for w in (*_WEEK, *_MONTHS)}


def _figures(out: Briefing, today: date) -> None:
    """Which figures several outlets give, where they differ, and what one alone has."""
    lands = lands_of(out.reports)
    counted: dict[tuple, dict[str, tuple[str, float]]] = {}
    for report in out.reports:
        for sentence in sentences_of(report.article.whole):
            if _CAPTION.search(sentence):
                continue
            day = day_of(sentence, report.day or today)[0] or (report.day or today)
            for spot in {p.said or p.name for p in places_in(sentence, lands) if p.name != country_name(p.country)} | {m[1] for m in _AT.finditer(sentence)} - _COUNTRIES():
                for figure in figures_in(sentence):
                    if figure.unit in ("dead", "injured", "missing", "magnitude"):        # one number of one happening: the same day, the same spot
                        counted.setdefault((figure.unit, spot, day), {}).setdefault(report.outlet, (figure.said, figure.amount))
    for (unit, spot, day), who in sorted(counted.items(), key=lambda c: (-len(c[1]), -c[0][2].toordinal())):
        if len(who) < 2:
            continue
        what = f"{ {'dead': 'the death toll', 'injured': 'the injured', 'missing': 'the missing', 'magnitude': 'the magnitude'}[unit]} in {spot}, {_said(day)}"
        amounts = [amount for _, amount in who.values()]
        if max(amounts) > 6 * max(1.0, min(amounts)):       # the dead of one day and those of a whole war are two numbers, and no difference of opinion
            continue
        if len(set(amounts)) == 1:
            out.agree.append((what, next(iter(who.values()))[0], list(who)))
        else:
            out.differ.append((what, {o: said for o, (said, _) in who.items()}))
    out.agree, out.differ = out.agree[:4], out.differ[:4]
    whole = [r for r in out.reports if r.whole]
    several = {h.said for h in out.happenings if len(h.outlets) > 1}
    if len(whole) > 1:
        for h in reversed(out.happenings):
            if len(h.outlets) == 1 and h.said not in several and h.dated and h.outlets[0] not in {o for o, _ in out.alone}:
                out.alone.append((h.outlets[0], h.said))


# -- what may come
def _who(sentence: str) -> str:
    """Who expects it, as the sentence has it."""
    from .articles import voices_in
    named = voices_in(sentence)
    if named:
        return named[0]
    found = re.search(r"\b((?:[A-Za-z]+ )?(?:analysts?|experts?|economists?|officials?|forecasters?|scientists?|diplomats?|the (?:government|ministry|army|military|bank|agency|police)))\b", sentence, re.IGNORECASE)
    return found[1] if found else ""


def outlook(brief: Briefing, today: date) -> list[Outlook]:
    announced: list[Outlook] = []
    expected: list[Outlook] = []
    for report in brief.reports:
        written = report.day or today
        if (today - written).days > 14:
            continue
        for sentence in sentences_of(report.article.text):
            if not 40 <= len(sentence) <= 300 or not (_AHEAD.search(sentence) or _EXPECTS.search(sentence)) or _PAST.search(sentence) or _BOILER.search(sentence) or sentence.rstrip("\"”’'").endswith("?"):
                continue
            if _CAPTION.search(sentence) or not _concerns(brief.names[:5], sentence) and not kind_of(sentence):
                continue
            day, ahead = day_of(sentence, written)
            same = next((o for o in announced + expected if o.day == day and len(_stems(o.what) & _stems(sentence)) >= 5), None)
            if same is not None:
                if report.outlet not in same.outlets:
                    same.outlets.append(report.outlet)
                    if same.kind == "announced":
                        same.chance = "likely"
                continue
            if ahead and day is not None and day >= today:
                hedged = bool(_HEDGED.search(sentence))
                announced.append(Outlook(sentence, "announced", "possible" if hedged else "likely", f"for {_said(day)}", [report.outlet], day))
            elif (_FORESEES.search(sentence) or _EXPECTS.search(sentence) and _AHEAD.search(sentence)) and _concerns(brief.names[:5], sentence):
                who = _who(sentence)
                expected.append(Outlook(sentence, "expected", "possible" if _HEDGED.search(sentence) else "likely", f"according to {who}" if who else "the report says so", [report.outlet]))
    announced.sort(key=lambda o: (o.day or today, -len(o.outlets)))
    expected.sort(key=lambda o: (-len(o.outlets), o.rests == "the report says so"))
    return announced[:4] + expected[:3] + goes_on(brief, today)[:2]


def _truce(brief: Briefing, today: date) -> Optional[date]:
    """The day a truce is announced for, if one is."""
    days = [day for r in brief.reports for s in sentences_of(r.article.text) if _TRUCE.search(s) and _AHEAD.search(s) for day, ahead in [day_of(s, r.day or today)] if ahead and day and day >= today]
    return min(days) if days else None


def goes_on(brief: Briefing, today: date) -> list[Outlook]:
    """What follows if things go on as they did. It takes three happenings of one kind on two days, from two outlets."""
    out = []
    lately, pause = [h for h in brief.happenings if (today - h.day).days <= 10], _truce(brief, today)
    for kind, _ in Counter(h.kind for h in lately).most_common():
        mine = [h for h in lately if h.kind == kind]
        who, days = {o for h in mine for o in h.outlets}, {h.day for h in mine}
        if kind in ("Decision", "Figures") or len(mine) < 3 or len(who) < 2:
            continue
        if len(days) < 3:                       # many reports of one happening are no row of happenings
            if kind == Counter(h.kind for h in lately).most_common(1)[0][0]:
                out.append(Outlook(f"Whether more follows is open: the reports are about what happened on {_list([_said(d) for d in sorted(days)])}, and one happening is no trend", "estimate", "open", f"{len(mine)} reports from {len(who)} outlets, all of {'one day' if len(days) == 1 else 'two days'}", sorted(who)))
            continue
        spots = Counter(p.said or p.name for h in mine for p in h.places if p.name not in {country_name(p.country)})
        where = [name for name, n in spots.most_common(2) if n > 1] or [name for name, _ in spots.most_common(1)]
        half = [h for h in mine if (today - h.day).days <= 4]
        pace = "more often of late" if len(half) > 0.65 * len(mine) and len(mine) > 4 else "at the same pace" if half else "less often of late"
        word = {"Movement": "More movement", "Attack": "More attacks", "Talks": "More talks", "Nature": "More of the same weather or tremors", "Protest": "More protests"}[kind]
        spoken = f"{word}{f' around {_list(where)}' if where else ''} {f'until the truce announced for {_said(pause)}' if pause and kind in ('Attack', 'Movement') else 'in the days ahead'}"
        chance = "likely" if pace != "less often of late" and len(who) > 2 else "possible"
        out.append(Outlook(spoken, "estimate", chance, f"{len(mine)} reports in {max(2, (today - min(days)).days + 1)} days, {pace}", sorted(who)))
    truce = _truce(brief, today)
    talks, fights = ([h for h in lately if h.kind in kinds] for kinds in (("Talks",), ("Movement", "Attack")))
    if len(talks) >= 2 and len(fights) >= 2:
        rests, who = f"{len(talks)} reports of talks and {len(fights)} of fighting in the last ten days", sorted({o for h in talks + fights for o in h.outlets})
        out.append(Outlook(f"The fighting eases for the truce announced for {_said(truce)}, if both sides keep to it, and goes on after it unless it is made longer" if truce else
                           "Talks and fighting go on side by side until a date for a truce is named", "estimate", "possible", rests, who))
    return out


def _said(day: date) -> str:
    return f"{day.day} {day:%B}"


# -- for the screen and the voice
def pins(brief: Briefing, most: int = 14) -> list[tuple[Place, str, Happening]]:
    """The latest happening at each place: what it is and when. A whole country is no spot, unless there is nothing closer."""
    out: dict[str, tuple[Place, str, Happening]] = {}
    for h in reversed(brief.happenings):
        for place in h.places:
            if place.name and place.name != country_name(place.country) and (place.lat or place.lon) and place.name not in out:
                out[place.name] = (place, f"{place.said or place.name}: {h.kind.lower()}, {h.day.day} {h.day:%b}", h)
    return list(out.values())[:most]


def cut(sentence: str, most: int) -> str:
    """A sentence made to fit, at the end of a word."""
    said = " ".join(sentence.split()).strip("\"“” ")
    return said if len(said) <= most else said[:most - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def report(brief: Briefing, today: Optional[date] = None) -> str:
    """The story written up, to be put into a document: what is reported and by whom, what they differ on, and what may
    come, called what it is. Nothing in it that is not in the reports."""
    today = today or date.today()
    out = [brief.topic or "The story", f"Written up by Aurelia on {today.day} {today:%B %Y}, from the reports of {_list([o for o in brief.outlets if o != 'This article'][:7])}."]
    told = [h for h in brief.happenings if h.said][-4:]
    if told:
        out += ["What happened", *(f"- {h.day.day} {h.day:%B}, {_list(h.outlets[:2])}: {cut(h.said, 190)}" for h in told)]
    if brief.differ:
        out += ["Where they differ", *(f"- On {what}: {_list([f'{o} says {v}' for o, v in list(who.items())[:3]])}." for what, who in brief.differ[:2])]
    if brief.outlook:
        out += ["What may come", *(f"- {'My estimate' if o.kind == 'estimate' else f'{o.kind.capitalize()}, by {_list(o.outlets[:2])}' if o.outlets else o.kind.capitalize()}: {cut(o.what, 190)}" for o in brief.outlook[:3])]
    if brief.ties:
        out += ["What it has to do with us", *(f"- {tie}" for tie in brief.ties[:2])]
    return "\n".join(out) + "\n"


def words(brief: Briefing) -> list[str]:
    """Said aloud: how many wrote about it, the latest, where they differ, and what may come, told apart as such."""
    others = [o for o in brief.outlets if o != "This article"]
    if len(brief.reports) < 2:
        return [f"I found nothing else on {brief.topic or 'this'} in the latest reports of {len(FEEDS)} feeds."]
    said = [f"{len(others)} outlet{'s' if len(others) != 1 else ''} on this: {_list(others[:4])}."]
    last = brief.happenings
    if last:
        newest = max(last, key=lambda h: (h.day, _concerns(brief.names[:3], h.said), h.dated, len(h.outlets), h.kind in ("Movement", "Attack")))
        said.append(f"The latest, {_said(newest.day)}, from {_list(newest.outlets[:2])}: {cut(newest.said, 220)}")
    moves = [p for p in pins(brief) if p[2].kind == "Movement"]
    if moves:
        said.append(f"Movement is reported at {_list([p[0].said or p[0].name for p in moves[:4]])}.")
    if brief.differ:
        what, who = brief.differ[0]
        said.append(f"They differ on {what}: {_list([f'{o} says {v}' for o, v in list(who.items())[:2]])}.")
    mine = next((o for o in brief.outlook if o.kind == "estimate"), None)
    told = next((o for o in brief.outlook if o.kind != "estimate"), None)
    if told is not None:
        said.append(f"{'Announced' if told.kind == 'announced' else 'Expected'}, by {told.outlets[0]}: {cut(told.what, 200)}")
    if mine is not None:
        said.append(f"My estimate, and no more than that: {mine.what[0].lower() + mine.what[1:]}." + (f" {mine.chance.capitalize()}, going by {mine.rests}." if mine.chance != "open" else ""))
    if brief.ties:
        said.append(f"And it touches something of yours: {brief.ties[0]}.")
    return said
