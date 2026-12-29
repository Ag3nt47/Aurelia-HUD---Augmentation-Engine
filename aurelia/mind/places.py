"""Places named in what the person reads, and what lies between them.

Worked out on this computer from a list of 69,000 towns and cities, so a mail that says "the offsite is in
Lisbon" can bring up a map without a word of it leaving the computer. A name alone is not a place:
Austin may be a colleague, Reading is what one does with a book, and Nice is an opinion. A name
counts when the words around it say so ("in Austin", "Reading, UK", "Venue: Nice") or when it is a
large city that is nothing else.
"""

from __future__ import annotations

import gzip
import math
import re
import threading
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

DATA = Path(__file__).resolve().parents[1] / "data"
#: What some cities are called in English, or by the people there, where the list has the other name.
_ALSO = {"izium": "izyum", "huliaipole": "hulyaypole", "zaporizhzhia": "zaporizhzhya", "zaporizhia": "zaporizhzhya", "zaporozhye": "zaporizhzhya", "mykolaiv": "mykolayiv", "sloviansk": "slovyansk", "kostiantynivka": "kostyantynivka", "kupiansk": "kupyansk", "kryvyi rih": "kryvyy rih",
         "kharkov": "kharkiv", "odessa ukraine": "odesa", "cologne": "köln", "kiev": "kyiv", "seville": "sevilla", "ghent": "gent", "bruges": "brugge", "new york": "new york city", "nyc": "new york city",
         "washington dc": "washington", "marrakech": "marrakesh", "bangalore": "bengaluru", "saigon": "ho chi minh city", "frankfurt": "frankfurt am main",
         "lisboa": "lisbon", "munchen": "munich", "roma": "rome", "milano": "milan", "firenze": "florence", "napoli": "naples", "venezia": "venice", "wien": "vienna",
         "praha": "prague", "warszawa": "warsaw", "kobenhavn": "copenhagen", "bombay": "mumbai", "calcutta": "kolkata", "madras": "chennai", "peking": "beijing",
         "geneve": "geneva", "genf": "geneva", "bruxelles": "brussels", "brussel": "brussels", "den haag": "the hague", "antwerpen": "antwerp", "lissabon": "lisbon", "lisbonne": "lisbon",
         "mailand": "milan", "londres": "london", "nueva york": "new york city", "ciudad de mexico": "mexico city", "torino": "turin", "genova": "genoa", "goteborg": "gothenburg",
         "bucuresti": "bucharest", "beograd": "belgrade", "moskva": "moscow", "moskau": "moscow", "warschau": "warsaw", "varsovie": "warsaw", "athen": "athens", "kairo": "cairo",
         "singapur": "singapore", "tokio": "tokyo", "nurnberg": "nuremberg", "hannover": "hanover"}
#: What airports are called when the word "airport" is left out.
_AIRPORTS = {"heathrow": "LHR", "gatwick": "LGW", "stansted": "STN", "luton airport": "LTN", "schiphol": "AMS", "charles de gaulle": "CDG", "roissy": "CDG", "orly": "ORY", "la guardia": "LGA",
             "laguardia": "LGA", "o'hare": "ORD", "ohare": "ORD", "dulles": "IAD", "newark liberty": "EWR", "narita": "NRT", "haneda": "HND", "changi": "SIN", "incheon": "ICN",
             "barajas": "MAD", "el prat": "BCN", "fiumicino": "FCO", "malpensa": "MXP", "gardermoen": "OSL", "arlanda": "ARN", "sea-tac": "SEA", "ben gurion": "TLV", "pearson": "YYZ"}
_ENGLISH = {"Köln": "Cologne", "Sevilla": "Seville", "Gent": "Ghent", "Brugge": "Bruges", "Frankfurt am Main": "Frankfurt", "New York City": "New York"}
_COUNTRIES = {"uk": "GB", "u.k": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "great britain": "GB", "usa": "US", "us": "US", "u.s": "US", "u.s.a": "US", "america": "US",
              "holland": "NL", "the netherlands": "NL", "czech republic": "CZ", "uae": "AE", "south korea": "KR", "russia": "RU", "turkey": "TR", "vietnam": "VN"}
_STATES = dict(pair.split(":") for pair in """alabama:AL alaska:AK arizona:AZ arkansas:AR california:CA colorado:CO connecticut:CT delaware:DE florida:FL georgia:GA hawaii:HI idaho:ID
    illinois:IL indiana:IN iowa:IA kansas:KS kentucky:KY louisiana:LA maine:ME maryland:MD massachusetts:MA michigan:MI minnesota:MN mississippi:MS missouri:MO montana:MT nebraska:NE
    nevada:NV ohio:OH oklahoma:OK oregon:OR pennsylvania:PA tennessee:TN texas:TX utah:UT vermont:VT virginia:VA washington:WA wisconsin:WI wyoming:WY""".split())
_STATES |= {"new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND", "rhode island": "RI",
            "south carolina": "SC", "south dakota": "SD", "west virginia": "WV"}
_STATE_CODES = frozenset(_STATES.values()) | {"DC"}
#: Cities whose names are more often something else: people, and plain words.
_DOUBTFUL = frozenset("""austin charlotte florence chelsea madison lincoln jackson victoria sofia nancy nice reading bath mobile orange split hull cork buffalo phoenix columbia
    santiago george troy salem regina aurora dallas kent mercy normal surprise independence enterprise opportunity best male rugby hamilton alexandria georgia adelaide darwin paris
    london sydney diego jordan savannah carolina milan medina kobe rosario gary irving arlington houston denver laurel eugene cary henderson marion santana carmen valencia leon lima same of man wells
    deal battle ware rye cannes angel falcon atlas apollo mercury delta omega sun moon star bar bay eden hope union liberty central eagle phoenix pearl ford lens tours vienna
    vera angela carson clinton washington marshall warren wayne bristol sale street march media van ho along un bo bra grand era aba ada ali ana ina iba ora ma may june
    bend boulder racine corona olympia concord mesa troy waterloo brest stains batman nelson napier hastings palmerston russell lawrence tyler grace benton antony berkeley oxford cambridge
    tripoli lyon manila orlando sandy melbourne laval barking mission page logan chandler gilbert mason parker taylor spring summit plant""".split())
_BIG = 1_000_000
_BEFORE = re.compile(r"\b(?:in|near|around|via|visit(?:s|ing|ed)?|arriv(?:e|es|ing) (?:in|at)|fl(?:y|ies|ying|ight|ights) (?:to|from|into)|(?:trip|visit|journey|move|transfer|relocation) to|travel(?:s|ling|ing)? (?:to|from)|drive (?:to|from)|"
                     r"train (?:to|from)|mov(?:es|ing) to|(?:go|goes|going|went|head|heads|heading|headed|continue|continues|continuing) (?:on )?(?:to|for)|on to|onwards? to|à|nach|aus|en|em|vers|hacia|desde|depuis|based in|office in|offsite in|land(?:s|ing)? in|depart(?:s|ing)? from|back (?:in|to|from))\s+$", re.IGNORECASE)
_WEAK_BEFORE = re.compile(r"\b(?:at|to|from|for|through|between|and|or)\s+$|(?:→|->|–)\s*$", re.IGNORECASE)
#: What may stand between a place and the next one: "from Las Vegas to Denver", "in Oslo, Bergen and Tromsø".
_ON_FROM = re.compile(r"(?:\s*,)?\s*(?:to|and|or|then|and then|via|→|->|–|-|/|,)\s*")
#: A flight's own words, before a code of three letters.
_FLIGHT = re.compile(r"\b(?:fl(?:y|ies|ying|ight|ights)(?: \w+)? (?:to|from|into|out of)|flight|via|(?:land|arriv|depart)(?:s|e|es|ing)?(?: (?:at|in|from))?|airport|terminal|layover (?:in|at)|"
                     r"connect(?:s|ing)? (?:in|at|through)|pick(?:ed)?(?: \w+)? up (?:at|from)|from)\s*[:(]?\s*$", re.IGNORECASE)
#: Things a city is only the name of.
_NAMESAKE = re.compile(r"\s+(?:project|release|launch|build|sprint|version|repo|repository|branch|server|milestone|codebase|theme|edition|protocol|agreement|treaty)\b")
_LABEL = re.compile(r"\b(?:location|venue|cabin|camp|lodge|hostel|apartment|accommodation|stay|where|city|address|destination|place|airport|hotel|office|headquarters|from|to)\s*[:=]\s*$", re.IGNORECASE)
_PERSONAL = re.compile(r"\b(?:from|to)\s*[:=]\s*$", re.IGNORECASE)   # the head of a mail names people
_AFTER = re.compile(r"\s*(?:,|\()\s*([A-Za-z][A-Za-z.]*(?: [A-Z][a-z]+){0,2})")
_WORD = re.compile(r"[^\W\d_][\w'’.]*(?:-[^\W\d_][\w'’]*)*")
_SMALL = {"de", "da", "do", "del", "della", "di", "la", "le", "el", "of", "the", "am", "an", "der", "den", "upon", "sur", "in", "on", "al", "y"}
_TO_CITY = re.compile(r"\.?[\s,]+(?:(?:Suite|Floor|Apt|Unit|Room|#)[ .]?[\w-]+[\s,]+)?(?:[\w-]+,\s*)?")   # what may stand between a street and its city
_POINT = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{3,8})\s*[,;/]\s*(-?\d{1,3}\.\d{3,8})(?![\d.])")
_STREET = re.compile(r"\b(\d{1,5}[A-Za-z]?(?:-\d+)? (?:[A-Z0-9][\w'’.-]* ){1,4}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Way|Court|Ct|Place|Pl|Square|Sq|Parkway|Pkwy|Highway|Hwy|Terrace|Close|Crescent))\b\.?")


@dataclass(frozen=True)
class Place:
    name: str
    country: str = ""            # two letters
    state: str = ""
    lat: float = 0.0
    lon: float = 0.0
    people: int = 0
    zone: str = ""
    street: str = ""             # an address in it; the position is then the city's, not the house's
    exact: bool = False          # the position is of the very spot
    said: str = field(default="", compare=False)    # as the text has it: "München", "LHR"

    @property
    def short(self) -> str:
        """What fits beside a pin: an airport's code, else the name."""
        code = re.search(r"\(([A-Z]{3})\)$", self.name)
        return code.group(1) if code else self.name

    def named_in(self, words: str) -> bool:
        return bool(self.name) and (self.said or self.name) in words

    @property
    def key(self) -> str:
        return f"{self.name}|{self.country}|{self.state}".casefold()

    @property
    def where(self) -> str:
        """"Portugal", or "Texas, United States"."""
        state = next((name.title() for name, code in _STATES.items() if code == self.state), "") if self.state else ""
        return ", ".join(part for part in (state, country_name(self.country)) if part)

    @property
    def full(self) -> str:
        return ", ".join(part for part in (self.street, self.name, self.where) if part)

    def clock(self, now: Optional[datetime] = None) -> Optional[datetime]:
        """What time it is there."""
        if not self.zone:
            return None
        try:
            from zoneinfo import ZoneInfo
            return (now or datetime.now().astimezone()).astimezone(ZoneInfo(self.zone))
        except Exception:  # no time zone data on this computer
            return None


def plain(name: str) -> str:
    """Without accents, capitals and dots: "Zürich" is "zurich"."""
    flat = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).casefold()
    return flat.replace("ł", "l").replace("ø", "o").replace("ß", "ss").replace("’", "'").replace(".", "").strip()


@lru_cache(maxsize=1)
def _countries() -> dict[str, str]:
    with gzip.open(DATA / "countries.tsv.gz", "rt", encoding="utf-8") as lines:
        return dict(line.rstrip("\n").split("\t") for line in lines)


def country_name(code: str) -> str:
    return _countries().get(code, code)


@lru_cache(maxsize=256)
def heart_of(country: str) -> Optional["Place"]:
    """The largest city of a country, to show the country on a map by."""
    code = next((c for c, name in _countries().items() if name.lower() == country.lower()), "") or _COUNTRIES.get(country.lower(), "")
    lines = [line for held in _table().values() for line in held if line.split("\t", 2)[1] == code] if code else []
    return _place(max(lines, key=lambda line: int(line.split("\t")[5]))) if lines else None


_loading = threading.Lock()


@lru_cache(maxsize=1)
def _load() -> dict[str, tuple[str, ...]]:
    """Each name with the lines of the cities that have it, the largest first. The lines stay text
    until one is wanted, which keeps the whole list to a few megabytes."""
    out: dict[str, tuple[str, ...]] = {}
    with gzip.open(DATA / "cities.tsv.gz", "rt", encoding="utf-8") as lines:
        for line in lines:
            line = line.rstrip("\n")
            name = plain(line[:line.index("\t")])
            out[name] = (*out.get(name, ()), line)
    return out


def _table() -> dict[str, tuple[str, ...]]:
    with _loading:  # asked for by two threads at once, it is still read once
        return _load()


def _place(line: str) -> Place:
    name, country, state, lat, lon, people, zone = line.split("\t")
    name = _ENGLISH.get(name, name)
    return Place(name, country, state, float(lat), float(lon), int(people), zone)


def _named(name: str) -> list[Place]:
    key = plain(name)
    return [_place(line) for line in _table().get(plain(_ALSO[key]) if key in _ALSO else key, ())]


@lru_cache(maxsize=256)
def heard_as(name: str) -> Optional[Place]:
    """A large town whose name sounds like this: for a name that was heard a little wrong ("Kiv" for Kyiv). Only where the
    name itself is nobody's, and only towns of 300,000 people and more."""
    from difflib import SequenceMatcher
    key = plain(name)
    if len(key) < 3 or _named(name):
        return None
    best: tuple[float, int, Optional[Place]] = (0.0, 0, None)
    for other, lines in _table().items():
        if other[:1] != key[:1] or abs(len(other) - len(key)) > 2:
            continue
        like = SequenceMatcher(None, key, other).ratio()
        if like >= 0.8:
            place = _place(lines[0])
            if place.people >= 300_000 and (like, place.people) > best[:2]:
                best = (like, place.people, place)
    for other in _ALSO:                         # and the other ways a town is written: "Zaporizhia" for Zaporizhzhya
        if other[:1] == key[:1] and abs(len(other) - len(key)) <= 2 and (like := SequenceMatcher(None, key, other).ratio()) >= 0.8:
            place = next(iter(_named(other)), None)
            if place is not None and place.people >= 300_000 and (like, place.people) > best[:2]:
                best = (like, place.people, place)
    return best[2]


@lru_cache(maxsize=1)
def _airports() -> dict[str, Place]:
    out = {}
    with gzip.open(DATA / "airports.tsv.gz", "rt", encoding="utf-8") as lines:
        for line in lines:
            code, name, _, country, state, lat, lon, zone = line.rstrip("\n").split("\t")
            out[code] = Place(f"{_short(name)} ({code})", country, state, float(lat), float(lon), 0, zone, exact=True)
    return out


@lru_cache(maxsize=1)
def _sights() -> tuple[dict[str, Place], re.Pattern]:
    """Parks, mountains and landmarks: no city, and still where one goes."""
    out: dict[str, Place] = {}
    for line in (DATA / "sights.tsv").read_text(encoding="utf-8").splitlines():
        name, country, lat, lon, zone, also = line.split("\t")
        for form in (name, *filter(None, also.split("|"))):
            out[form] = Place(name, country, "", float(lat), float(lon), 0, zone, exact=True)
    return out, re.compile(rf"(?<!\w)(?:{'|'.join(re.escape(form) for form in sorted(out, key=len, reverse=True))})(?!\w)")


def sights() -> list[Place]:
    """The places one goes to see, each once."""
    seen: dict[str, Place] = {}
    for place in _sights()[0].values():
        seen.setdefault(place.name, place)
    return list(seen.values())


def _short(name: str) -> str:
    """"John F Kennedy International Airport" is "John F Kennedy Airport"."""
    name = re.sub(r"\s+(?:International|Intercontinental|National|Regional)(?=\s)", "", name)
    return name if "Airport" in name else f"{name} Airport"


@lru_cache(maxsize=1)
def _airport_names() -> dict[str, str]:
    """An airport by its whole name, and by its city where the city has just one."""
    out, by_city = {}, {}
    with gzip.open(DATA / "airports.tsv.gz", "rt", encoding="utf-8") as lines:
        for line in lines:
            code, name, city, *_ = line.split("\t")
            for form in (name, _short(name)):
                out[plain(form)] = code
            by_city.setdefault(plain(city), []).append(code)
    for city, codes in by_city.items():
        if len(codes) == 1:
            out.setdefault(f"{city} airport", codes[0])
    return out


def _airport(text: str, start: int, end: int, after_place: bool) -> Optional[Place]:
    """An airport by its code, where a flight is spoken of, or by its name."""
    name = text[start:end]
    if re.fullmatch(r"[A-Z]{3}", name):
        found = _airports().get(name)
        if not found:
            return None
        onward = re.match(r"\s*(?:to|→|->|–|-|/)\s*([A-Z]{3})\b", text[end:end + 12])
        by_flight = _FLIGHT.search(text[max(0, start - 32):start].rsplit("\n", 1)[-1])
        if after_place or re.match(r"\s+[Aa]irport\b", text[end:end + 10]) or onward and onward.group(1) in _airports() or by_flight and not by_flight.group().lower().startswith("from"):
            return found
        return None
    low = plain(name)
    code = _AIRPORTS.get(low) or (_airport_names().get(low) if low.endswith("airport") else None)
    return _airports().get(code) if code else None


@lru_cache(maxsize=1)
def _country_names() -> re.Pattern:
    """Countries by names that are nothing else."""
    names = {name for name in _countries().values() if name not in ("Georgia", "Jordan", "Chad", "Turkey", "Guinea", "Reunion")} | {"England", "Scotland", "Wales", "South Korea", "Vietnam"}
    return re.compile(rf"\b(?:{'|'.join(re.escape(name) for name in sorted(names, key=len, reverse=True))})\b")


def _region(text: str) -> Optional[tuple[str, str]]:
    """A country or US state written after a city, as (country, state)."""
    words = text.strip()
    for end in range(len(words.split()), 0, -1):
        part = " ".join(words.split()[:end]).rstrip(".")
        low = part.casefold()
        if low in _STATES:
            return "US", _STATES[low]
        if part in _STATE_CODES:
            return "US", part
        if low in _COUNTRIES and (len(low) > 2 or part.isupper()):
            return _COUNTRIES[low], ""
        code = next((code for code, name in _countries().items() if name.casefold() == low), None)
        if code:
            return code, ""
    return None


def look_up(name: str) -> Optional[Place]:
    """The place a person or a model names outright: "Lisbon", "Paris, TX", "38.72, -9.14"."""
    point = _POINT.search(name)
    if point:
        return _at(point)
    head, _, tail = name.partition(",")
    street = _STREET.search(name)
    if street:
        inside = next(iter(find(name)), None)
        return inside
    code = head.strip()
    flown = _airports().get(code) if re.fullmatch(r"[A-Z]{3}", code) else None
    flown = flown or _airports().get(_AIRPORTS.get(plain(head)) or _airport_names().get(plain(head), ""))
    if flown:
        return flown
    sight = next((place for form, place in _sights()[0].items() if plain(form) == plain(head)), None)
    if sight:
        return sight
    found = _named(head)
    region = _region(tail) if tail.strip() else None
    if region:
        found = [p for p in found if p.country == region[0] and (not region[1] or p.state == region[1])]
    return found[0] if found else None


def ends_of(text: str) -> list[Place]:
    """The stops of a way that was asked for: "from JFK to Heathrow", "between Oslo and Bergen via Voss"."""
    named = [look_up(part) or heard_as(part.strip(" .?!")) for part in re.split(r"\s+(?:to|and|via|from|then)\s+|\s*(?:→|->)\s*", re.sub(r"^\s*(?:from|between)\s+", "", text, flags=re.IGNORECASE)) if part.strip()]
    if any(p is None for p in named):
        return []
    if re.search(r"\bto\b.*\bvia\b", text, re.IGNORECASE) and len(named) > 2:   # the end was said before what lies between
        named = [named[0], *named[2:], named[1]]
    return named


def _at(point: re.Match) -> Optional[Place]:
    lat, lon = float(point.group(1)), float(point.group(2))
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    return Place(f"{lat:.4f}, {lon:.4f}", lat=lat, lon=lon, exact=True)


def streets_in(text: str) -> list[tuple[int, int]]:
    """Where in a text its street addresses stand."""
    return [found.span() for found in _STREET.finditer(text)]


@lru_cache(maxsize=64)
def nearest(lat: float, lon: float) -> Optional[Place]:
    """The city a point is in or closest to: the great one within 15 km rather than its nearest district."""
    thin, best, least, great, most = math.cos(math.radians(lat)), None, 1e9, None, 500_000
    for lines in _table().values():
        for line in lines:
            _, _, _, a, b, people, _ = line.split("\t")
            wide = abs(float(b) - lon)
            d = (float(a) - lat) ** 2 + (min(wide, 360 - wide) * thin) ** 2
            if d < least:
                best, least = line, d
            if d < 0.0182 and int(people) >= most:      # 15 km, in squared degrees
                great, most = line, int(people)
    found = great or best
    return _place(found) if found else None


def find(text: str, most: int = 8, around: str = "") -> list[Place]:
    """The places a text names, in the order they appear. ``around`` is what it was taken from: a small town counts where its country is named."""
    text = text[:20000]
    out: dict[str, Place] = {}
    for point in _POINT.finditer(text):
        place = _at(point)
        if place:
            out.setdefault(place.key, place)
    sights = [(found.start(), found.end(), found.group()) for found in _sights()[1].finditer(text)]
    for n, (start, end, name) in enumerate(sights):         # "Machu Picchu, Peru": the country says where the sight is, and is no town of that name
        beyond = _AFTER.match(text, end)
        if beyond and _region(beyond.group(1)):
            sights[n] = (start, beyond.end(), name)
    for start, end, name in sights:
        place = replace(_sights()[0][name], said=name)
        if not _PERSONAL.search(text[max(0, start - 32):start]):
            out.setdefault(place.key, place)
    streets = sights + [(found.start(), found.end(), " ".join(found.group(1).split())) for found in _STREET.finditer(text)]
    words = list(_WORD.finditer(text))
    lands = {code for name in _country_names().findall(f"{text} {around[:20000]}") for code in [_region(name)] if code}
    index, last_end = 0, -1     # where the last place ended, when the words around it said it was one
    while index < len(words) and len(out) < most:
        word = words[index]
        if not word.group()[0].isupper() or any(start <= word.start() < end for start, end, _ in streets):
            index += 1
            continue
        step = 1
        for length in (5, 4, 3, 2, 1):
            run = words[index:index + length]
            if len(run) < length or not run[-1].group()[0].isupper() or any(not w.group()[0].isupper() and w.group() not in _SMALL for w in run):
                continue
            if any(text[a.end():b.start()].strip(" \t-") for a, b in zip(run, run[1:])):
                continue
            near = next((street for start, end, street in reversed(streets) if run[0].start() >= end and _TO_CITY.fullmatch(text, end, run[0].start())), "")
            start, end = run[0].start(), run[-1].end()
            onward = last_end >= 0 and start > last_end and bool(_ON_FROM.fullmatch(text, last_end, start))
            # A town counts where its country is named, or where a place in that country was named just before:
            # "We fly to Oslo and go on to Tromso".
            place = _airport(text, start, end, onward) or _judge(text, start, end, bool(near), onward, frozenset(code for code, _ in lands) | {p.country for p in out.values()})
            if place is not None:
                place = replace(place, said=text[start:end].rstrip("."))
                last_end = end
                beyond = _AFTER.match(text, end)
                if beyond and _region(beyond.group(1)):
                    last_end = beyond.end()
                if place.key not in out or near:
                    out[place.key] = replace(place, street=near) if near else place
                step = length
                break
        index += step
    return list(out.values())[:most]


def _judge(text: str, start: int, end: int, after_street: bool = False, onward: bool = False, lands: frozenset = frozenset()) -> Optional[Place]:
    name = text[start:end].rstrip(".")
    found = _named(name)
    if not found:
        return None
    before = text[max(0, start - 32):start].rsplit("\n", 1)[-1]
    after = _AFTER.match(text, end)
    region = _region(after.group(1)) if after else None
    if region:
        fits = [p for p in found if p.country == region[0] and (not region[1] or p.state == region[1])]
        if fits:
            return fits[0]
    best, low = found[0], plain(name)
    several = " " in name.strip()
    if after_street or _LABEL.search(before) and not _PERSONAL.search(before):
        return best
    if _NAMESAKE.match(text, end):
        return None
    if _BEFORE.search(before) or onward:
        here = next((p for p in found if p.country in lands), None)      # "the cabin is in Tromsø", in a mail about Norway
        if here is not None and here.people * 8 > best.people:
            return here
        # A word with such letters in it is hardly an everyday one: Tromsø, Córdoba.
        return best if best.people >= (5_000 if name != low and not name.isascii() else 30_000 if several else 100_000) else None
    if low in _DOUBTFUL or _PERSONAL.search(before) or name.isupper():
        return None
    if _WEAK_BEFORE.search(before):
        return best if best.people >= 200_000 else None
    follows = text[end:end + 2]
    if best.people >= _BIG and not follows.startswith(("'s", "’s")):
        return best
    return best if several and best.people >= 400_000 else None


# -- between two places -------------------------------------------------------------------------------
def distance_km(a: Place, b: Place) -> float:
    lat1, lat2, wide = math.radians(a.lat), math.radians(b.lat), math.radians(b.lon - a.lon)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(wide / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def bearing(a: Place, b: Place) -> float:
    """The way from one to the other, in degrees from north."""
    lat1, lat2, wide = math.radians(a.lat), math.radians(b.lat), math.radians(b.lon - a.lon)
    return math.degrees(math.atan2(math.sin(wide) * math.cos(lat2), math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(wide))) % 360


def heading(a: Place, b: Place) -> str:
    return ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[round(bearing(a, b) / 45) % 8]


def far(km: float) -> str:
    """A distance as one says it."""
    return f"{km:,.0f} km" if km >= 100 else f"{km:.0f} km" if km >= 10 else f"{km:.1f} km"


def hours_apart(a: Place, b: Place, now: Optional[datetime] = None) -> Optional[float]:
    here, there = a.clock(now), b.clock(now)
    return None if here is None or there is None else (there.utcoffset() - here.utcoffset()).total_seconds() / 3600


def arc(a: tuple[float, float], b: tuple[float, float], steps: int = 32) -> list[tuple[float, float]]:
    """The shortest way over the globe, as (lat, lon) points."""
    lat1, lon1, lat2, lon2 = (math.radians(v) for v in (*a, *b))
    d = 2 * math.asin(min(1.0, math.sqrt(math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)))
    if d < 1e-6 or abs(d - math.pi) < 1e-6:
        return [a, b]
    out = []
    for step in range(steps + 1):
        f = step / steps
        p, q = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
        x = p * math.cos(lat1) * math.cos(lon1) + q * math.cos(lat2) * math.cos(lon2)
        y = p * math.cos(lat1) * math.sin(lon1) + q * math.cos(lat2) * math.sin(lon2)
        z = p * math.sin(lat1) + q * math.sin(lat2)
        out.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
    return out


@dataclass(frozen=True)
class Sighting:
    """Where a place was read: the document or page, and the sentence."""

    place: Place
    subject: str
    sentence: str = ""


class Atlas:
    """The places that came up so far, and where. ``home`` is where the person is, once told."""

    def __init__(self) -> None:
        self.home: Optional[Place] = None
        self.seen: dict[str, list[Sighting]] = {}

    def add(self, subject: str, text: str) -> list[Sighting]:
        out = []
        for place in find(text):
            sentence = next((" ".join(line.split()) for line in re.split(r"(?<=[.!?])\s+|\n", text) if place.named_in(line) or place.street and place.street in line), "")
            sighting = Sighting(place, subject, sentence[:200])
            known = self.seen.setdefault(place.key, [])
            if not any(s.subject == subject for s in known):
                known.append(sighting)
                del known[:-8]
            out.append(sighting)
        while len(self.seen) > 60:
            del self.seen[next(iter(self.seen))]
        return out

    def seen_in(self, subject: str, words: str) -> list[Sighting]:
        """The places of a text that these words of it name."""
        return [s for sightings in self.seen.values() for s in sightings if s.subject == subject and s.place.named_in(words)]

    def others(self, place: Place, subject: str, related: Iterable[str] = ()) -> list[Sighting]:
        """Other places worth showing with this one: from the same text, then from texts it is tied to."""
        related = set(related)
        found = [s for sightings in self.seen.values() for s in sightings if s.place.key != place.key and (s.subject == subject or s.subject in related)]
        found.sort(key=lambda s: s.subject != subject)
        unique = {s.place.key: s for s in reversed(found)}
        return list(reversed(unique.values()))[:5]
