"""Advertisements: a poster, a banner, a firm's name on a vehicle or a wall, in any language.

What is printed for everybody to use comes first: a web address, a telephone number, the day and the town of a concert. Then the
name on it is asked for at Wikidata, and counts only when something of that very name is there which advertises: a firm, a brand, a
performer, a party, an event. A name that is also an ordinary word, a surname or a town needs a second witness: the address printed
beside it, or a branch of that firm near where the picture is. What has no such witness is left out, for a wrong firm is worse than none.

A letter or two may be misread. Then the name has to be the only one that is so near, and bear a second witness as well.
The rest of the text is told in English, where the translator knows it. Nothing here runs on the window's thread.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Optional

from . import places, premises
from .intel import Finding, Piece, Tools
from .lookup import sentences
from .tongues import SPOKEN, bare, ordinary, plain, tongue

WIKIDATA = "https://www.wikidata.org/w/api.php"
log = logging.getLogger("aurelia.mind")

READ_SURELY = 0.9           # a web address read less well than this is shown, and not opened: one letter off it is somebody else's
READ_FAIRLY = 0.75          # a name read less well than this is not asked for
MOST_ASKED = 3              # names of one piece that are asked for
FAMED = 15                  # an encyclopedia in so many languages has it: known far from where it is at home
HERE_KM = 400.0             # a firm that is at home so near to the picture may well advertise there
CARRIES = {"tram", "bus", "train", "truck", "van", "car", "taxi", "boat", "ferry", "ship", "coach", "trailer", "trolleybus", "metro"}
RIDES = {"tram", "bus", "train", "trolleybus", "metro", "coach", "taxi"}        # those that carry other people's posters

#: Endings of web addresses that are no country's. Those of countries count after "www", or where the picture is in that country.
_ENDINGS = ("com", "net", "org", "info", "biz", "shop", "online", "store", "travel", "museum", "app", "tv", "eu")
_ADDRESS = re.compile(r"(?<![@\w.-])(?:https?\s*:\s*/\s*/\s*)?(www\s*[.,:]\s*)?((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\s?\.\s?)+)([a-z]{2,6})(?![\w@])", re.IGNORECASE)
_MAIL = re.compile(r"[\w.+-]+\s?@\s?((?:[a-z0-9-]+\.)+[a-z]{2,6})\b", re.IGNORECASE)
_PHONE = re.compile(r"(?<![\w.,])(\+|00)?\(?\d[\d ()/.-]{6,17}\d(?![\w])")
_CALL = re.compile(r"\b(?:tel|telefon|telefono|telefone|téléphone|phone|call|ring|hotline|infoline|info ?linka|volejte|mobil|fax|whatsapp|llame|appelez)\b|тел|電話|电话|โทร|هاتف|☎|✆", re.IGNORECASE)
_DAY = re.compile(r"(?<!\d)([0-3]?\d)\s?[./-]\s?([01]?\d)\s?[./-]\s?((?:19|20)\d\d)(?!\d)")
_PRICE = re.compile(r"(?:[$€£¥₽₴₩₺₹]\s?\d[\d.,]*|\d[\d ]*(?:[.,]\d+)?\s?(?:[$€£¥₽₴₩₺₹]|Kč|KČ|zł|kr|Ft|lei|лв|руб|грн|EUR|USD|CZK|PLN)(?!\w)|[-–]?\d{1,2}\s?%)")
#: What a poster says and a street sign does not.
_POSTER = re.compile(r"\b(?:sale|sales|offer|new|now|free|buy|win|order|visit us|open day|tickets? (?:at|from)|concert|tour|live|festival|exhibition|premiere|in cinemas|vote|election|"
                     r"sleva|akce|koncert|výstava|volte|volby|nově|zdarma|angebot|rabatt|konzert|ausstellung|wählen|jetzt neu|soldes|promo(?:tion)?|nouveau|exposition|votez|oferta|rebajas|descuento|"
                     r"concierto|exposición|vota|promoção|desconto|show|offerta|sconto|saldi|concerto|mostra|promocja|wystawa|wybory|akció|koncertek|indirim|konser|tarjous|konsertti|rea|erbjudande|"
                     r"скидк[аи]|акция|концерт|выставка|знижк[аи]|виставка)\b|优惠|促销|演唱会|特价|折|セール|新発売|コンサート|할인|콘서트", re.IGNORECASE)
_STAGE = re.compile(r"\b(?:concert|tour|live|festival|koncert|turn[eé]|konzert|tournee|concierto|gira|concerto|konser|konsertti|arena|aréna|hall|club|stadium|stadion|theatre|theater|teatro|divadlo)\b|концерт|演唱会|コンサート|콘서트", re.IGNORECASE)
#: Somebody sells his own car: that number is his, and is not repeated.
_FOR_SALE = re.compile(r"\b(?:for sale|na prodej|prod[aá]m|zu verkaufen|à vendre|se vende|vende-?se|vendesi|te koop|na sprzedaż|eladó|satılık|myydään|till salu|til salgs|til salg)\b|прода[её]тся|продам", re.IGNORECASE)

#: What something is at Wikidata, by its own short description there. First what never advertises: only what stands
#: before "in", "of" and the like counts for that, since a bank may be in a city.
_NONE = re.compile(r"\b(?:surname|family name|given name|disambiguation|wikimedia|scientific article|scholarly article|painting by|village|town|city|municipality|commune|river|asteroid|taxon|species|genus|gene|protein|"
                   r"street|mountain|lake|unicode|letter|patent|family$|category|template|song|single|track|album|episode|chapter|fictional|ship|locomotive|(?<!radio )(?<!television )(?<!tv )station|defunct|former|dissolved|bankrupt)\b", re.IGNORECASE)
_KINDS = (
    ("performer", re.compile(r"\b(?:singer|musician|rapper|band|rock group|musical group|boy group|girl group|pop group|duo|trio|orchestra|choir|pianist|violinist|guitarist|composer|conductor|disc jockey|dj|comedian|dance company|ensemble|cantautor)\b", re.IGNORECASE)),
    ("party", re.compile(r"\b(?:political party|political movement|party in|party of|electoral (?:alliance|coalition))\b", re.IGNORECASE)),
    ("event", re.compile(r"\b(?:festival|trade fair|exhibition|fair in|marathon|championship|conference|film|musical|opera|play by|television series|tv series|ballet)\b", re.IGNORECASE)),
    ("product", re.compile(r"\b(?:brand|trademark|product|beer|soft drink|drink|beverage|mineral water|cigarettes?|chocolate|perfume|medicine|medication|smartphone|software|mobile app|video game|car model|newspaper|magazine|radio station|television channel|tv channel|"
                           r"website|web portal|online service|streaming service|payment (?:card|service))\b", re.IGNORECASE)),
    ("firm", re.compile(r"\b(?:company|corporation|enterprise|business|manufacturer|maker|producer|retailer|chain|operator|provider|carrier|airline|bank|insurer|insurance|brewery|agency|supermarkets?|department store|hotel group|publisher|"
                        r"broadcaster|developer|conglomerate|subsidiary|holding|firm|cooperative|shop|store|restaurants?|carmaker|automaker|utility|dealer|university|college|school|museum|gallery|theatre|charity|foundation|organi[sz]ation|zoo|hospital|pharmacy)\b", re.IGNORECASE)),
)
_SAID = {"firm": "A firm", "product": "A brand", "performer": "A performer", "party": "A political party", "event": "An event"}
#: "Instance of" at Wikidata: what never advertises by itself, whatever its description says: a family or given name, one that leads to several, a category.
_NEVER = {"Q101352", "Q202444", "Q12308941", "Q11879590", "Q3409032", "Q4167410", "Q4167836", "Q13406463", "Q11266439", "Q13442814"}
_PERSON = "Q5"


@dataclass
class Printed:
    """What an advertisement says outright."""

    sites: list[str] = field(default_factory=list)          # "firma.cz"
    phones: list[str] = field(default_factory=list)
    day: Optional[date] = None
    prices: list[str] = field(default_factory=list)
    private: bool = False                                   # somebody's own thing for sale

    @property
    def clue(self) -> bool:
        return bool(self.sites or self.phones or self.day or self.prices)


@dataclass
class Known:
    """Something that advertises, as Wikidata has it."""

    item: str
    name: str
    kind: str
    line: str = ""
    article: str = ""                                       # its page in the English encyclopedia
    sites: list[str] = field(default_factory=list)
    home: Optional[tuple[float, float]] = None
    home_is: str = ""                                       # "Plzeň"
    since: str = ""
    fame: int = 0                                           # encyclopedias that have it
    other: bool = False                                     # the name means something else as well: a word, a surname, a town
    misread: int = 0                                        # so many letters were read differently
    sure: bool = True


def printed(text: str, country: str = "") -> Printed:
    out = Printed(private=bool(_FOR_SALE.search(text)))
    for found in _ADDRESS.finditer(text):
        www, body, ending = found[1], re.sub(r"\s", "", found[2]), found[3].lower()
        if body.replace("I", "").islower():
            body = body.replace("I", "l")           # one capital in an address of small letters is an l: "www.sport-Ijubljana.si"
        body = body.lower()
        label = body.rstrip(".").split(".")[-1]
        known = ending in _ENDINGS or ending.upper() in SPOKEN or ending == "uk"
        # "18.11.2010" and "St.Co" are none, and "Dr.No" is none in Norway's picture either.
        if re.search(r"[a-z]", label) and known and (www or len(label) >= 3 and (ending in _ENDINGS or ending == ("uk" if country == "GB" else country.lower()))):
            site = f"{body}{ending}"
            site = site[4:] if site.startswith("www.") else site
            if site not in out.sites:
                out.sites.append(site)
    for found in _MAIL.finditer(text):
        # Of an address for letters only the house is used. Who stands before the @ may be a person, and a great mail house says nothing.
        house = found[1].lower()
        if not re.match(r"(?:gmail|googlemail|outlook|hotmail|yahoo|icloud|seznam|centrum|gmx|web|mail|post|wp|o2|qq|163)\.", house) and house not in out.sites:
            out.sites.append(house)
    if day := _DAY.search(text):
        first, second, year = int(day[1]), int(day[2]), int(day[3])
        if country == "US" and second <= 31:
            first, second = second, first
        try:
            out.day = date(year, second, first)
        except ValueError:
            pass
    rest = _DAY.sub(" | ", text)
    out.prices = [found[0].strip() for found in _PRICE.finditer(rest)][:3]
    rest = _PRICE.sub(" | ", rest)
    if not out.private:
        for found in _PHONE.finditer(rest):
            digits = re.sub(r"\D", "", found[0])
            if 7 <= len(digits) <= 15 and (found[1] or len(digits) >= 9 and len(set(digits)) > 2 or _CALL.search(rest[:found.start()][-24:])):
                out.phones.append(" ".join(found[0].split()).strip(" -./"))
    return out


def _flat(text: str) -> str:
    return re.sub(r"[\W_]+", "", bare(text))


def _off(a: str, b: str, most: int) -> int:
    """How many letters differ: changed, missing or too many. ``most`` + 1 where it is more than that."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    row = list(range(len(b) + 1))
    for n, letter in enumerate(a, 1):
        before, row[0] = row[0], n
        for m, other in enumerate(b, 1):
            before, row[m] = row[m], min(row[m] + 1, row[m - 1] + 1, before + (letter != other))
        if min(row) > most:
            return most + 1
    return row[-1]


def allowed(name: str) -> int:
    """So many letters of a name may be misread: of a short one none, since a letter off it is another word."""
    size = len(_flat(name))
    return 0 if size < 6 else 1 if size < 9 else 2


def names_in(lines: Iterable[str], country: str = "") -> list[str]:
    """What on it may be a name, the likeliest first: each line without what is a date, a price, an address or a number, and all of it together."""
    clean: list[str] = []
    for line in lines:
        for what in (_MAIL, _ADDRESS, _DAY, _PRICE, _PHONE):
            line = what.sub(" ", line)
        line = " ".join(re.sub(r"[|•·*_\"“”„«»]+", " ", line).split()).strip(" .,:;!?-–—/()")
        if line and re.search(r"[^\W\d_]", line):
            clean.append(line)
    whole = " ".join(clean)
    out: list[str] = []
    for one in ([whole] if 1 < len(clean) <= 3 and len(whole.split()) <= 4 else []) + clean:
        letters = re.sub(r"[\W\d_]+", "", one)
        script = re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", one)
        if len(letters) < (2 if script else 3) or len(one.split()) > 5 or len(one) > 48 or one in out:
            continue
        if not script and re.search(r"(.)\1{3,}", one.lower()) or not premises.says_whose(one):
            continue                            # "Coffee Shop" and "Sale" are on any number of walls
        out.append(one)
    return out


def _words(text: str) -> list[str]:
    return [" ".join(part.split()) for part in text.split("\n") if part.strip()]


# -- what Wikidata knows
def _sort(line: str) -> str:
    """"firm", "product" and so on, or "" for what does not advertise, or does not say."""
    if _NONE.search(re.split(r"\b(?:in|of|by|from|based|located|for|that|owned|headquartered)\b|[,(]", line)[0].strip()):
        return ""
    return next((kind for kind, words in _KINDS if words.search(line)), "")


_kept: "OrderedDict[tuple, tuple[float, Optional[Known]]]" = OrderedDict()
_lock = threading.Lock()
KEEP_S = 6 * 3600.0


def _kind(line: str, claims: dict[str, Any], what: set[str]) -> str:
    if what & _NEVER:
        return ""
    kind = _sort(line)
    if _PERSON in what:
        return kind if kind == "performer" else ""          # other people are nobody's advertisement, and are not looked into
    if kind:
        return kind
    # Without a description that says so: a firm has a seat and a trade, or is listed.
    return "firm" if not line and (claims.get("P452") or claims.get("P414") or claims.get("P1454")) and claims.get("P856") else ""


def _values(claims: dict[str, Any], prop: str) -> list[dict[str, Any]]:
    """The claims that hold: the preferred first, and none that has ended."""
    good = [one for one in claims.get(prop) or [] if isinstance(one, dict) and one.get("rank") != "deprecated" and not (one.get("qualifiers") or {}).get("P582")
            and (one.get("mainsnak") or {}).get("datavalue")]
    return sorted(good, key=lambda one: one.get("rank") != "preferred")


def _value(claim: dict[str, Any]) -> Any:
    return ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")


def _point(value: Any) -> Optional[tuple[float, float]]:
    try:
        lat, lon = float(value["latitude"]), float(value["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def _called(entity: dict[str, Any]) -> list[str]:
    """Every name it goes by."""
    out = [str(one.get("value", "")) for one in (entity.get("labels") or {}).values() if isinstance(one, dict)]
    for many in (entity.get("aliases") or {}).values():
        out += [str(one.get("value", "")) for one in many if isinstance(one, dict)]
    return [one for one in out if one]


def _label(entity: dict[str, Any]) -> str:
    labels = entity.get("labels") or {}
    one = labels.get("en") or labels.get("mul") or next(iter(labels.values()), {})
    return str(one.get("value", "")) if isinstance(one, dict) else ""


def _entities(web: Any, ids: list[str], tongues: str, whole: bool = False) -> dict[str, dict]:
    """Their names, or all that is known of them: of a great firm that is a megabyte."""
    said = web(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(ids), "props": "labels|aliases|descriptions" + "|claims|sitelinks" * whole, "languages": tongues, "format": "json"}, pause=0.1, most=10_000_000)
    return {key: one for key, one in (said.get("entities") or {}).items() if isinstance(one, dict) and "missing" not in one}


def _searched(web: Any, name: str, tongue_: str) -> list[str]:
    """Numbers of what is called so, or begins so."""
    out: list[str] = []
    for one in dict.fromkeys((tongue_ or "en", "en")):
        said = web(WIKIDATA, {"action": "wbsearchentities", "search": name, "language": one, "uselang": "en", "type": "item", "limit": 15, "format": "json"}, pause=0.1)
        rows = [row for row in said.get("search") or [] if isinstance(row, dict) and row.get("id")][:8]
        out += [str(row["id"]) for row in rows]
        if any(_flat(str((row.get("match") or {}).get("text") or row.get("label") or "")) == _flat(name) for row in rows):
            break                               # the same is there in any language
    return list(dict.fromkeys(out))[:12]


def _nearly(web: Any, name: str) -> list[str]:
    """Numbers of what is called nearly so, for a name that was misread by a letter or two."""
    words = [word for word in re.findall(r"[^\W\d_]+", bare(name)) if len(word) >= 2]
    asked = " ".join(f"{word}~{1 if len(word) < 6 else 2}" if len(word) > 3 else f"{word}~1" if len(word) == 3 else word for word in words[:4])
    if not asked:
        return []
    said = web(WIKIDATA, {"action": "query", "list": "search", "srsearch": asked, "srnamespace": 0, "srlimit": 10, "srprop": "", "format": "json"}, pause=0.1)
    return [str(row["title"]) for row in ((said.get("query") or {}).get("search") or []) if re.fullmatch(r"Q\d+", str(row.get("title", "")))]


def _read_entity(number: str, entity: dict[str, Any], name: str, misread: int) -> Optional[Known]:
    claims = entity.get("claims") or {}
    line = _line(entity)
    what = {str(_value(one).get("id")) for one in _values(claims, "P31") if isinstance(_value(one), dict)}
    kind = _kind(line, claims, what)
    if not kind or kind in ("firm", "product") and claims.get("P576") and not _values(claims, "P856"):
        return None                             # closed down: nobody's advertisement now
    known = Known(number, _label(entity) or name, kind, line, str(((entity.get("sitelinks") or {}).get("enwiki") or {}).get("title", "")), misread=misread,
                  fame=sum(key.endswith("wiki") and key != "commonswiki" for key in entity.get("sitelinks") or {}))
    known.sites = [secured for one in _values(claims, "P856") if (secured := _secure(_value(one)))]
    for one in _values(claims, "P159")[:1]:
        for held in (one.get("qualifiers") or {}).get("P625") or []:
            known.home = _point((held.get("datavalue") or {}).get("value"))
        if isinstance(_value(one), dict):
            known.home_is = str(_value(one).get("id", ""))          # its number: the name is asked for once the firm is settled on
    if known.home is None and kind not in ("performer", "product"):
        known.home = next((point for one in _values(claims, "P625") if (point := _point(_value(one)))), None)
    born = next((_value(one) for one in _values(claims, "P571") if isinstance(_value(one), dict)), {})
    known.since = str(born.get("time", ""))[1:5] if str(born.get("time", "")).startswith("+") else ""
    return known


def _secure(address: Any) -> str:
    found = re.match(r"https?://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/[^\s\"'<>]*)?$", str(address or "").strip(), re.IGNORECASE)
    return f"https://{found[1].lower()}{found[2] or ''}" if found else ""


def house(address: str) -> str:
    """"https://www.firma.cz/de" is of the house "firma.cz"."""
    found = re.match(r"(?:https?://)?(?:www\.)?([^/:?#]+)", address.lower())
    return found[1] if found else ""


def same_house(one: str, other: str) -> bool:
    a, b = house(one), house(other)
    return bool(a) and bool(b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return 111.2 * math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians((a[0] + b[0]) / 2)))


def _advertisers(web: Any, those: dict[str, tuple[int, dict]], name: str, languages: str) -> list[Known]:
    """Which of them advertise: by its description first, so that not everything is fetched of a village."""
    likely = [number for number, (_, one) in those.items() if not _line(one) or _sort(_line(one))]
    whole = _entities(web, likely[:4], languages, True) if likely else {}
    return [known for number, one in whole.items() if number in those and (known := _read_entity(number, one, name, those[number][0])) is not None]


def _line(entity: dict[str, Any]) -> str:
    return str(((entity.get("descriptions") or {}).get("en") or {}).get("value", ""))


def _by_name(web: Any, name: str, tongue_: str) -> list[Known]:
    """All that bears the name and advertises. Each knows whether the name means something else as well."""
    languages = "|".join(dict.fromkeys((*filter(None, (tongue_,)), "en", "mul")))
    want = _flat(name)
    entities = _entities(web, ids, languages) if (ids := _searched(web, name, tongue_)) else {}
    exact = {number: one for number, one in entities.items() if want and any(_flat(called) == want for called in _called(one))}
    if exact:
        out = _advertisers(web, {number: (0, one) for number, one in exact.items()}, name, languages)
        for known in out:
            known.other = len(out) < len(exact)
        return out
    most = allowed(name)
    if not most or not (ids := _nearly(web, name)):
        return []
    near: list[tuple[int, str, dict]] = []
    for number, one in _entities(web, ids, languages).items():
        off = min((_off(want, _flat(called), most) for called in _called(one)), default=most + 1)
        if off <= most:
            near.append((off, number, one))
    least = min((off for off, *_ in near), default=0)
    close = [(off, number, one) for off, number, one in near if off == least]
    out = _advertisers(web, {number: (off, one) for off, number, one in close[:4]}, name, languages)
    return out if len(out) == len(close) == 1 else []       # two are as near, or what is nearest is no advertiser: then it is not known which


@dataclass
class _Case:
    """What speaks for a name besides the name."""

    printed: Printed
    stage: bool                                             # a concert or the like: a day, or a hall
    vote: bool
    spot: Optional[tuple[float, float]]
    town: str
    country: str
    poster: bool = False                                    # on a tram or the like, or it says so itself: no owner's name on a van
    branches: dict[str, Optional[premises.Premises]] = field(default_factory=dict)


def _branch(known: Known, case: _Case, web: Any) -> Optional[premises.Premises]:
    """Its own door near the picture: one that has the same website, or the firm written on it as its brand."""
    if known.name not in case.branches:
        found = None
        if case.spot is not None or case.town:
            found = premises.find(known.name, case.spot, case.country, case.town, web)
        case.branches[known.name] = found
    found = case.branches[known.name]
    if found is None or found.street:
        return None
    its = [one for one in found.branches or [found] if any(same_house(one.site, site) for site in known.sites) or _flat(one.more.get("Brand", "-")) == _flat(known.name)]
    if not its or case.spot is None:
        return its[0] if its else None
    return min(its, key=lambda one: _km((one.lat, one.lon), case.spot))


def _witness(known: Known, case: _Case, web: Any) -> bool:
    if any(same_house(one, site) for one in case.printed.sites for site in known.sites):
        return True                             # its own address is printed beside it
    if known.kind == "performer":               # "Smooth" on a poster with a day on it is a word, unless the whole world knows a band of that name
        return case.stage and (not known.other or " " in known.name or known.fame >= FAMED)
    if known.kind == "party":
        return case.vote and known.home is not None and case.spot is not None and _km(known.home, case.spot) < HERE_KM
    if known.kind == "event":
        return case.stage
    return _branch(known, case, web) is not None


def _settled(name: str, those: list[Known], case: _Case, web: Any) -> Optional[Known]:
    """The one of them it is, or nothing."""
    plain_name = len(_flat(name)) >= 5 and not ordinary(name)
    bears = [known for known in those if _witness(known, case, web)]
    if len(bears) == 1:
        bears[0].sure = bears[0].misread == 0
        return bears[0]
    if bears or len(those) != 1:
        return None                             # several, and nothing says which
    known = those[0]
    if known.kind == "performer" and case.poster and " " in known.name and known.fame >= FAMED and not known.other:
        known.sure = False                      # the whole name of somebody the world knows, on a poster whose small print is a smear
        return known
    if known.misread or known.other or not plain_name or known.kind in ("performer", "event"):
        return None                             # a short name, a word, a surname, a slip of the reader: each needs a second witness
    near = known.home is not None and case.spot is not None and _km(known.home, case.spot) < HERE_KM
    if not near and known.fame < FAMED:
        return None                             # a firm of that name somewhere far away, which few know of: it is another one
    known.sure = near or len(re.findall(r"\w+", name)) > 1
    return known


def identify(names: Iterable[str], case: _Case, web: Any, tongue_: str = "") -> Optional[Known]:
    """Whom an advertisement is for, by the names on it. Raises what the net raises."""
    for name in list(names)[:MOST_ASKED]:
        key = (plain(name), case.country, case.town, case.stage, case.vote, case.poster, tuple(case.printed.sites))
        with _lock:
            held = _kept.get(key)
        if held is not None and time.monotonic() - held[0] < KEEP_S:
            if held[1] is not None:
                return held[1]
            continue
        known = _settled(name, _by_name(web, name, tongue_), case, web)
        if known is not None and known.home_is:
            number, known.home_is = known.home_is, ""
            try:
                town = _entities(web, [number], "en", True).get(number) or {}
                known.home_is = _label(town)
                known.home = known.home or next((point for one in _values(town.get("claims") or {}, "P625") if (point := _point(_value(one)))), None)
            except (OSError, ValueError):
                pass
        with _lock:
            _kept[key] = (time.monotonic(), known)
            while len(_kept) > 300:
                _kept.popitem(last=False)
        if known is not None:
            return known
    return None


# -- what is told of it
def _told(known: Known, tools: Tools) -> tuple[str, str, str]:
    """One sentence of public information, the page it is from, and who says so."""
    about = getattr(tools.lookup, "about", None)
    if about is not None and known.article:
        try:
            found = about(known.article, "brand", news=False)
            if found.text and _flat(found.title or "") == _flat(known.article):         # and not the nearest thing the encyclopedia has
                return sentences(found.text, 1, 220), found.page if str(found.page).startswith("https://") else "", "Wikipedia"
        except (OSError, ValueError, AttributeError, TypeError):
            log.info("The encyclopedia had nothing on an advertiser")
    return (f"{known.line[:1].upper()}{known.line[1:]}." if known.line else ""), "", "Wikidata"


def _english(piece: Piece, lines: list[str], known: Optional[Known], tools: Tools) -> tuple[str, bool]:
    """What it says in English besides the name, and whether that is from the table of ordinary signs."""
    say = getattr(tools.translator, "english", None)
    if say is None:
        return "", False
    rest = [line for line in lines if re.search(r"[^\W\d_]{2}", line) and not (known is not None and _off(_flat(line), _flat(known.name), 2) <= 2)
            and not _ADDRESS.search(line)]
    if not rest:
        return "", False
    whole = say(" ".join(rest), piece.country, read=piece.score or 1.0)
    if whole is not None and whole.english:
        return whole.english, bool(whole.exact)
    said = [one for line in rest if len(rest) > 1 and (one := say(line, piece.country, read=piece.score or 1.0)) is not None and one.english]
    return " / ".join(one.english for one in said)[:160], bool(said) and all(one.exact for one in said)


def _when(day: date, today: date) -> str:
    return f"{day.day} {day:%B} {day.year}" + (", past" if day < today else ", today" if day == today else "")


def _venue(lines: list[str], known: Optional[Known], case: _Case, web: Any) -> Optional[premises.Premises]:
    """The hall it takes place in, where one is printed and the map has it near the picture."""
    for line in lines:
        line = _DAY.sub(" ", line)
        if not _STAGE.search(line) or known is not None and _flat(line) == _flat(known.name) or len(line.split()) > 5:
            continue
        name = " ".join(word for word in line.split() if _flat(word) and _flat(word) != _flat(case.town)).strip(" ,-")
        if name and (found := premises.find(name, case.spot, case.country, case.town, web)) is not None and not found.street:
            return found
    return None


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    text = " ".join(piece.text.split())
    if piece.plate or not re.search(r"[^\W\d_]{2}", text):
        return None
    lines = _words("\n".join(piece.lines)) or [text]
    says = printed(text, piece.country)
    if says.private:
        return None                             # somebody sells his own car: neither who nor the number is anybody else's business
    clue = says.clue or bool(_POSTER.search(text))
    carried = piece.on in CARRIES
    web = tools.web if tools.online else None
    case = _Case(says, says.day is not None or bool(_STAGE.search(text)), bool(re.search(r"\b(?:vote|election|volte|volby|volb[aáu]ch|wahl|wählen|votez|vota|wybory)\b", text, re.IGNORECASE)),
                 piece.spot, piece.town, piece.country, clue or piece.on in RIDES and piece.on != "taxi")
    known: Optional[Known] = None
    if web is not None and piece.score >= READ_FAIRLY:
        names = names_in(lines, piece.country)
        # The name in a printed address is spelt as the firm spells it, and is asked for when the lettering gives none.
        names += [site.split(".")[-2] for site in says.sites if len(site.split(".")[-2]) >= 4]
        try:
            known = identify(dict.fromkeys(names), case, web, tongue(text, piece.country))
        except (OSError, ValueError, AttributeError, TypeError, KeyError) as error:
            log.info("Who advertises there was not found out: %s", error)
    if known is not None and not carried and not clue and _stands_there(known, case, web):
        return None                             # the sign over its own door: that is a shop, and the map knows more of it
    english, common = _english(piece, lines, known, tools)
    if known is None:
        # A word or two that stand anywhere are no advertisement, and neither is a word on its own that nobody knows.
        poster = clue and (says.clue or len(text.split()) > 1) or piece.on in RIDES and english and not common and len(text.split()) > 1
        if not poster or not (english or says.sites or says.phones):
            return None
    return _finding(piece, lines, says, known, english, clue, case, tools, web)


def _stands_there(known: Known, case: _Case, web: Any) -> bool:
    return case.spot is not None and known.kind == "firm" and _branch(known, case, web) is not None


def _finding(piece: Piece, lines: list[str], says: Printed, known: Optional[Known], english: str, clue: bool, case: _Case, tools: Tools, web: Any) -> Finding:
    well = piece.score >= READ_SURELY
    bare_mark = known is not None and not clue and not english                     # a name alone on a van: that is whose it is, or whom it advertises
    found = Finding("Firm's name" if bare_mark and known.kind in ("firm", "product") else "Advertisement", known.name if known else " ".join(lines)[:60], english=english)
    found.sure = (known.sure if known else clue) and (known is not None or well)
    rows: dict[str, str] = {}
    if known is not None:
        rows["For"] = known.line[:1].upper() + known.line[1:] if known.line else _SAID[known.kind]
        found.line, page, who = _told(known, tools)
        found.sources += ["Wikidata"] + [who] * (who != "Wikidata")
        # Of several the one of the country the picture is in.
        found.site = next((site for site in known.sites if house(site).endswith("." + piece.country.lower())), "") if piece.country else ""
        found.site = found.site or next(iter(known.sites), "")
        if page:
            found.links.append(("Encyclopedia", page))
    if says.day is not None:
        rows["When"] = _when(says.day, date.today())
    if says.sites:
        its = known is not None and next((one for one in says.sites if any(same_house(one, site) for site in known.sites)), "")
        if its or not found.site and well:
            found.site = f"https://{its or says.sites[0]}"
        rows["Printed"] = (its or says.sites[0]) + ("" if its or well else " (not read surely)")
    if says.phones:
        rows["Phone"] = says.phones[0] + ("" if well else " (not read surely)")
    if says.prices and len(rows) < 3:
        rows["Price"] = says.prices[0]
    _where(found, rows, lines, known, case, web)
    found.rows = dict(list(rows.items())[:4])
    return found


def _where(found: Finding, rows: dict[str, str], lines: list[str], known: Optional[Known], case: _Case, web: Any) -> None:
    """The hall, or the branch near by, or else where the firm is at home, and said so."""
    place = None
    if web is not None:
        place = _venue(lines, known, case, web) if case.stage else None
        if place is None and known is not None and known.kind in ("firm", "product"):
            place = _branch(known, case, web)
    if place is not None:
        said = ", ".join(filter(None, (place.address, place.town)))
        found.spots.append({"lat": place.lat, "lon": place.lon, "label": place.name})
        found.sources.append("OpenStreetMap")
        _first(rows, "Where", f"{place.name}, {said}" if case.stage and said else said or place.name)
        if not found.site and place.site:
            found.site = _secure(place.site)
    elif known is not None and known.home is not None and known.kind != "performer":
        found.spots.append({"lat": known.home[0], "lon": known.home[1], "label": f"{known.name}, head office" if known.kind in ("firm", "product", "party") else known.name})
        _first(rows, "At home in", known.home_is or "see the map")
    elif known is not None and known.home_is and known.kind != "performer":
        _first(rows, "At home in", known.home_is)


def _first(rows: dict[str, str], label: str, value: str) -> None:
    """Right after what it is for: only four are shown, and where it is must be among them."""
    held = dict(rows)
    rows.clear()
    if "For" in held:
        rows["For"] = held.pop("For")
    rows[label] = value
    rows.update(held)
