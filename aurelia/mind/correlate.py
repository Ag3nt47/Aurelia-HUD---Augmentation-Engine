"""What the things read in a video have to do with each other.

``ties`` lays a new finding beside all that came before it and says what joins them, and by what: the same firm, the same address on
the web, one named in what is known of the other, two that stand close together on the map, a telephone number or a flag that fits the
place, a number seen again. It also says where two of them cannot both be right. Two things that are merely alike are not tied: a tie
that means nothing is worse than none.

Number plates, mail addresses, names of accounts and whatever else is kept nowhere are never tied to anything, so that nobody can be
followed from one picture to the next.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, NamedTuple, Optional, Sequence, Union
from urllib.parse import urlsplit

from .deduce import _ENDS
from .intel import Finding
from .places import _countries, country_name, plain
from .premises import _ANYBODYS
from .tongues import ENGLISH, NAMES, SPOKEN, bare, table

MOST = 3                    # ties for one finding: the most telling first
NEAR_M, SAME_M = 250.0, 15.0
LEAST_LETTERS = 4           # shorter names are borne by many


@dataclass(frozen=True)
class Seen:
    """A finding with when and on what it was seen. A bare ``Finding`` does as well: then there is less to say."""

    finding: Finding
    at: float = -1.0        # seconds into the video, as the person would find it there
    on: str = ""            # "tram 7095", "wall"


#: These say what sort of thing it is, and not which one: two of them with one name are no news.
_ANY = frozenset(("A word", "Words", "A letter", "A number", "Sign", "Day of the week", "Month", "Date", "Year", "Years", "Perhaps a year", "Time", "Hours", "Price", "Price of fuel", "Share", "Discount", "Strength", "Two numbers", "Score", "Temperature", "Degrees", "Measure",
                  "Weight", "Weight limit", "Speed", "Speed limit", "Distance", "Size", "Volume", "Clearance", "Tyre size", "Floor", "Countdown", "Letters and figures", "Emergency number", "Road sign", "Country", "Town", "Table", "Seat", "Page", "Room", "Model", "Square code", "House number", "Lane number"))
#: And of these one number is one thing, if it has only one figure.
_ONE_OF_A_KIND = re.compile(r"line|route|race|start number|exit|platform|gate|tail|registration|fleet|vehicle number|locomotive|flight|serial|container|bar code|book number|phone", re.IGNORECASE)
_PRIVATE = re.compile(r"plate\b|mail address|account|owner'?s name", re.IGNORECASE)
_BUILDERS = re.compile(r"builder'?s plate|maker'?s plate|plate of the builder", re.IGNORECASE)
#: Sites that everybody uses: two firms on one of them have nothing to do with each other.
_SHARED = re.compile(r"(?:^|\.)(?:facebook|instagram|youtube|twitter|x|tiktok|linkedin|whatsapp|google|apple|wikipedia|wikidata|openstreetmap|booking|tripadvisor|linktr|bit|t|weixin|qq|weibo|taobao|tmall|amazon|ebay|wordpress|blogspot|wixsite|github)\.(?:com|org|net|cn|ee|ly|co|me|[a-z]{2})$")
_LAND_ROWS = re.compile(r"^(?:country|registered in|flag of|from|nation|state)$", re.IGNORECASE)
_TOWN_ROWS = re.compile(r"^(?:town|city|where)$", re.IGNORECASE)
_FIRM_ROWS = {"operator": "run by", "run by": "run by", "operated by": "run by", "owner": "owned by", "owned by": "owned by", "company": "of the firm", "firm": "of the firm", "airline": "flown by", "maker": "made by", "made by": "made by", "builder": "built by", "built by": "built by", "brand": "of the brand", "sponsor": "paid for by", "belongs to": "part of"}
#: Of one thing there is one only, so that two answers contradict each other.
_ONLY_ONE = ("phone", "open", "country", "founded", "built", "its site", "operator")
_EMPTY = frozenset(("", "unknown", "not known", "-"))


class _Facts(NamedTuple):
    what: str
    name: str                       # as it is told
    key: str                        # to compare by; "" when the name could be anybody's
    words: tuple[str, ...]
    number: str
    host: str
    firms: tuple[tuple[str, str, str], ...]         # to compare by, as told, how
    values: dict[str, str]          # what is known of it, small, by its label
    lands: tuple[tuple[str, str], ...]              # two letters, and by what it is told: "flag", "phone", "address", "money", "place"
    speaks: str                     # a language that few countries speak
    towns: frozenset[str]
    spots: tuple[tuple[float, float], ...]
    private: bool


def _key(name: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", bare(name)))


@lru_cache(maxsize=1)
def _codes() -> dict[str, str]:
    return {plain(name): code for code, name in _countries().items()}


@lru_cache(maxsize=1)
def _ordinary() -> frozenset[str]:
    return frozenset(_key(one) for one in table()) | {_key(one) for one in table().values()} | ENGLISH | _ANYBODYS | {_key(name) for name in _countries().values()} | {_key(name) for name in NAMES.values()}


def _telling(key: str) -> bool:
    """A name by which one thing is known from others: no everyday word, no country, and long enough. Chinese says in two letters what takes six in Latin."""
    letters = re.sub(r"[\d\s]", "", key)
    enough = 2 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", letters) else LEAST_LETTERS
    return len(letters) >= enough and key not in _ordinary() and not all(word in _ordinary() or word.isdigit() or len(word) < 3 for word in key.split())


def _host(site: str) -> str:
    host = (urlsplit(site if "//" in site else f"//{site}").hostname or "").lower().removeprefix("www.") if site else ""
    return "" if "." not in host or _SHARED.search(host) else host


_held: dict[int, tuple[tuple, _Facts]] = {}


def _facts(finding: Finding) -> _Facts:
    """Worked out once for each. A finding may still be filled in later, so what it was made from is compared."""
    stamp = (finding.what, finding.name, finding.english, finding.site, finding.kept, finding.sure, tuple(finding.rows.items()), tuple((one.get("lat"), one.get("lon")) for one in finding.spots))
    known = _held.get(id(finding))
    if known is not None and known[0] == stamp:
        return known[1]
    if len(_held) > 2000:
        _held.clear()
    made = _made(finding)
    _held[id(finding)] = (stamp, made)
    return made


def _made(f: Finding) -> _Facts:
    what, phone = f.what.lower(), "phone" in f.what.lower()
    private = bool(_PRIVATE.search(what) and not _BUILDERS.search(what)) or not f.kept and not phone
    if private:
        return _Facts(f.what, "", "", (), "", "", (), {}, (), "", frozenset(), (), True)
    key = _key(f.name)
    values = {label.lower(): str(value).strip() for label, value in f.rows.items() if str(value).strip().lower() not in _EMPTY}
    lands: list[tuple[str, str]] = []
    for label, value in values.items():
        if _LAND_ROWS.match(label) and f.sure:
            code = _codes().get(plain(value.split(",")[0].removeprefix("the ")))
            if code:
                lands.append((code, "phone" if phone else "flag" if "flag" in what else "place"))
    if "flag" in what and not lands and f.sure:
        code = next((_codes()[plain(one)] for one in (f.name, f.english) if plain(one) in _codes()), "")
        lands += [(code, "flag")] if code else []
    host = _host(f.site)
    end = host.rsplit(".", 1)[-1]
    if host and end in _ENDS and end not in ("co", "io", "ai", "tv", "me"):
        lands.append((_ENDS[end], "address"))
    language = next((code for code, name in NAMES.items() if name == values.get("language")), "")
    spoken = [land for land, tongues in SPOKEN.items() if tongues.split()[0] == language]
    firms = [(_key(value), value, how) for label, how in _FIRM_ROWS.items() if (value := values.get(label)) and _telling(_key(value))]
    towns = {plain(value.split(",")[0]) for label, value in values.items() if _TOWN_ROWS.match(label)}
    if f.what == "Town" and f.sure:
        towns.add(plain(f.name))
    spots = tuple((float(one["lat"]), float(one["lon"])) for one in f.spots if isinstance(one.get("lat"), (int, float)) and isinstance(one.get("lon"), (int, float)))
    number = re.sub(r"[\W_]", "", f.name).upper() if re.search(r"\d", f.name) and f.kept else ""      # somebody's mobile is not followed from sign to sign
    told = "" if phone else f.name                      # the number itself is never said again in another thing's window
    generic = f.what in _ANY and f.what not in ("A word", "Words") or not _telling(key)
    return _Facts(f.what, told, "" if generic else key, tuple(key.split()), number, host, tuple(dict.fromkeys(firms)), values, tuple(dict.fromkeys(lands)), language if 1 <= len(spoken) <= 4 else "", frozenset(towns - {""}), spots if f.what not in ("Town", "Country") else (), False)


def _clock(at: float) -> str:
    return f" at {int(at) // 60}:{int(at) % 60:02}" if at >= 0 else ""


def _the(facts: _Facts) -> str:
    """"the advertisement “Viking Line”": how another thing is spoken of."""
    what = {"A word": "the word", "Words": "the words", "A number": "the number"}.get(facts.what, f"the {facts.what[:1].lower()}{facts.what[1:]}")
    return f"{what} “{facts.name[:32]}”" if facts.name else what


def _seen(facts: _Facts, seen: Seen) -> str:
    return f"{_the(facts)}{f' on the {seen.on}' if seen.on else ''}{_clock(seen.at)}"


def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0]))) * 111_195


_BY = {"flag": "the flag", "phone": "the telephone number", "address": "the web address", "place": "the place"}


def _same_name(a: _Facts, b: _Facts) -> bool:
    """The same name, or the whole of one within the other, word for word: "Viking Line" and "Viking Line Terminal"."""
    if not a.key or not b.key:
        return False
    if a.key == b.key:
        return True
    short, long = sorted((a.words, b.words), key=len)
    return len(short) < len(long) and len("".join(short)) >= 6 and any(long[n:n + len(short)] == short for n in range(len(long) - len(short) + 1))


def _tie(a: _Facts, b: _Facts, seen: Seen) -> Iterable[tuple[int, str, str]]:
    """How telling it is, of what sort, and what is said: of the same sort only one is told."""
    there = _seen(b, seen)
    named = _same_name(a, b)
    alike = named or bool(a.host) and a.host == b.host
    if named and a.key == b.key and a.what == b.what:
        yield 60, "again", f"Seen before{f' on the {seen.on}' if seen.on else ''}{_clock(seen.at)}."
    elif named:
        yield 90, "name", f"Same name as {there}."
    elif alike:
        yield 88, "name", f"Same website as {there}: {a.host}."
    if alike:
        for label in _ONLY_ONE:
            mine, theirs = a.values.get(label, ""), b.values.get(label, "")
            if mine and theirs and a.key == b.key and _differ(label, mine, theirs):
                yield 95, "against", f"It does not agree with {there}: {label} “{mine[:30]}” here, “{theirs[:30]}” there."
                break
    else:
        for key, told, how in a.firms:
            if b.key and key == b.key:
                yield 92, "firm", f"It is {how} {told}, the name on {there}."
            elif any(key == other for other, _, _ in b.firms):
                yield 84, "firm", f"Same firm as {there}: {told}."
        for key, told, how in b.firms:
            if a.key and key == a.key:
                yield 91, "firm", f"{there[:1].upper()}{there[1:]} is {how} it."
    if a.number and a.number == b.number and not alike:
        kind = bool(_ONE_OF_A_KIND.search(a.what)) and a.what == b.what
        long = len(a.number) >= 3 and {a.what, b.what} <= {"A number", "Letters and figures"} | {one for one in (a.what, b.what) if _ONE_OF_A_KIND.search(one)}
        if kind and "phone" in a.what.lower():
            yield 86, "number", f"The same telephone number was seen before{f' on the {seen.on}' if seen.on else ''}{_clock(seen.at)}."
        elif kind:
            yield 70, "number", f"The same {a.what.lower()} was seen{f' on the {seen.on}' if seen.on else ' before'}{_clock(seen.at)}."
        elif long:
            yield 66, "number", f"The same number as {there}."
    if a.spots and b.spots and not alike:
        metres = min(_metres(p, q) for p in a.spots for q in b.spots)
        if metres <= SAME_M:
            yield 72, "map", f"At the same spot on the map as {there}."
        elif metres <= NEAR_M:
            yield 62, "map", f"{round(metres, -1):.0f} m from {there}."
    if ("phone" in a.what.lower()) != ("phone" in b.what.lower()) and not alike and (town := next(iter(a.towns & b.towns), "")):
        yield 80, "town", f"The telephone number is of {town.title()}, and so is {there}." if "phone" in a.what.lower() else f"It is in {town.title()}, where the telephone number seen{_clock(seen.at) or ' before'} is from."
    for land, by in a.lands:
        for other, how in b.lands:
            if by == how or {by, how} == {"address", "place"} or "flag" in (by, how) and "place" in (by, how) and a.what == b.what:
                continue
            if land == other:
                yield 50 + 2 * ("flag" in (by, how)), "land", f"{_BY[by][:1].upper()}{_BY[by][1:]} fits {_BY[how]} seen{_clock(seen.at) or ' before'}: both {country_name(land)}."
    for (facts, other) in ((a, b), (b, a)):
        if facts.speaks and (match := next(((land, by) for land, by in other.lands if by != "place" and SPOKEN.get(land, "").split()[:1] == [facts.speaks]), None)):
            language = NAMES[facts.speaks]
            yield 48, "land", (f"The {language} on it fits {_BY[match[1]]} seen{_clock(seen.at) or ' before'}: {country_name(match[0])}." if facts is a else f"{_BY[match[1]][:1].upper()}{_BY[match[1]][1:]} of {country_name(match[0])} fits the {language} on {there}.")


def _differ(label: str, a: str, b: str) -> bool:
    """Whether two answers cannot both be right. "+43 1 234" and "01 234" can."""
    if label == "phone":
        x, y = (re.sub(r"\D", "", one).lstrip("0") for one in (a, b))
        return len(x) >= 6 and len(y) >= 6 and x[-6:] != y[-6:]
    if label in ("founded", "built"):
        x, y = (re.search(r"\b1\d{3}\b|\b20\d{2}\b", one) for one in (a, b))
        return bool(x and y) and x[0] != y[0]
    x, y = _key(a), _key(b)
    return bool(x and y) and x not in y and y not in x


def _against(a: _Facts, rest: Sequence[tuple[_Facts, Seen]]) -> Optional[str]:
    """A telephone number of another country than the one that all the others tell of, two of them at least, and by different things."""
    if "phone" not in a.what.lower() or not a.lands:
        return None
    others = {(land, by) for facts, _ in rest for land, by in facts.lands if by != "phone"}
    lands = {land for land, _ in others}
    if len(others) >= 2 and len(lands) == 1 and a.lands[0][0] not in lands:
        return f"The number is of {country_name(a.lands[0][0])}, though {' and '.join(sorted(_BY[by] for _, by in others))} seen before say {country_name(next(iter(lands)))}."
    return None


def ties(finding: Finding, earlier: Sequence[Union[Finding, Seen]]) -> list[str]:
    """What joins it to the others, in short sentences, the most telling first. Nothing is the usual answer."""
    mine = _facts(finding)
    if mine.private:
        return []
    rest = [(_facts(one.finding), one) for one in (one if isinstance(one, Seen) else Seen(one) for one in earlier) if one.finding is not finding]
    rest = [(facts, seen) for facts, seen in rest if not facts.private]
    best: dict[str, tuple[int, int, str]] = {}
    for n, (facts, seen) in enumerate(rest):
        for weight, sort, said in _tie(mine, facts, seen):
            if sort not in best or (weight, n) > best[sort][:2]:            # of two alike the later one: the person has just seen it
                best[sort] = (weight, n, said)
    if said := _against(mine, rest):
        best.setdefault("against", (94, 0, said))
    if best.keys() & {"name", "firm"}:
        best.pop("again", None)
    return list(dict.fromkeys(said for _, _, said in sorted(best.values(), key=lambda one: (-one[0], -one[1]))))[:MOST]


__all__ = ["Seen", "ties"]
