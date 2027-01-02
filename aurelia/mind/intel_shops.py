"""The sign of a shop, a stall, a restaurant, a hotel, a bank or a museum, in any language: what it says, what sort of place it is, what is
sold there, and where that one place is, with its website, its telephone and its hours.

A wrong shop is worse than none. Of a sign that says only "bubble tea" it is told what that is, and no shop is looked for: there are ten
thousand. A name has to be the same name, and not one that is like it, the sort of place has to be the same, and it has to be near where the
video is. When several are left and they are not one chain, none of them is taken.
"""

from __future__ import annotations

import logging
import math
import re
import threading
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Optional
from urllib.parse import urlsplit

from . import places, premises, tongues
from .intel import Finding, Piece, Tools

log = logging.getLogger("aurelia.mind")

WIKIDATA = "https://www.wikidata.org/w/api.php"
NEAR_KM = 12.0                  # so far around where the video is, a place of that name may be it
APART_KM = 0.25                 # nearer together than this, two entries of the map are one place
ASKED = 3                       # names of one sign that are looked for: each costs a second of the map's time
READ, SURE = 0.7, 0.82          # read worse than the first nothing is looked for by it; worse than the second it is marked as doubtful


class Sort(NamedTuple):
    """A sort of place: what one gets there, what the map files it under, and what an encyclopedia calls one."""

    there: str
    kinds: frozenset[str]
    firm: str


_EAT = frozenset("restaurant café cafe fast_food fast food bar pub beer garden food_court bakery ice cream parlour confectionery biergarten deli pastry".split()) | {"fast food", "beer garden", "ice cream parlour", "food court"}
_SLEEP = frozenset(("hotel", "hostel", "guest house", "motel", "apartment", "chalet", "resort"))
_DOCTOR = frozenset(("doctors", "clinic", "dentist", "hospital", "healthcare", "centre", "physiotherapist"))
_FOOD = frozenset(("supermarket", "corner shop", "greengrocer", "butcher", "deli", "seafood", "general", "food", "farm", "bakery", "confectionery", "alcohol", "beverages", "tea", "cheese", "kiosk", "wine"))
_CLOTHES = frozenset(("clothes shop", "shoe shop", "boutique", "fashion", "tailor", "bag", "fashion accessories", "sports"))


def _sort(there: str, kinds: Any, firm: str) -> Sort:
    return Sort(there, frozenset(kinds), firm)


#: By what the lists of words call it in English.
SORTS: dict[str, Sort] = {
    **dict.fromkeys(("Restaurant", "Tavern", "Bar with small dishes", "Brasserie", "Pizza place", "Kebab"), _sort("Meals, eaten there", _EAT, r"restaurant|eatery|chain|tavern|pizzeria")),
    **dict.fromkeys(("Café", "Tea house", "Tea shop"), _sort("Coffee, tea and cakes", _EAT | {"tea", "coffee"}, r"caf[eé]|coffee|tea|chain")),
    **dict.fromkeys(("Bar", "Wine bar", "Beer house"), _sort("Drinks, mostly in the evening", _EAT | {"night club"}, r"\bbar\b|pub|brewery")),
    **dict.fromkeys(("Bakery", "Pastry shop", "Bakery and pastry shop"), _sort("Bread and cakes", _EAT | _FOOD, r"bakery|patisserie|confection|chain")),
    **dict.fromkeys(("Hotel", "Guest house", "Rooms to let"), _sort("Rooms for the night", _SLEEP, r"hotel|hostel|inn\b|resort|lodging")),
    "Pharmacy": _sort("Medicine, with and without a prescription", ("pharmacy", "chemist", "cosmetics", "medical supply", "herbalist"), r"pharmac|drug ?store|chemist|chain"),
    **dict.fromkeys(("Clinic", "Doctor", "Dentist", "Hospital"), _sort("Medical care", _DOCTOR, r"hospital|clinic|medical|dental")),
    "Vet": _sort("Medical care for animals", ("veterinary",), r"veterinary|animal hospital"),
    "Bank": _sort("A bank's branch", ("bank", "cash machine"), r"bank|financial"),
    "Cash machine": _sort("Money with a card", ("cash machine", "bank"), r"bank"),
    "Currency exchange": _sort("Money of other countries", ("bureau de change", "money transfer", "bank"), r"exchange|currency"),
    "Post office": _sort("Letters and parcels", ("post office",), r"post(al)?\b"),
    "Police": _sort("A police station", ("police",), r"police"),
    "Petrol station": _sort("Fuel", ("petrol station", "convenience"), r"petrol|oil|fuel|gas(oline)? station|energy"),
    **dict.fromkeys(("Supermarket", "Convenience store", "Grocer", "Grocery", "Food shop", "Off-licence"), _sort("Food and things for the house", _FOOD, r"supermarket|convenience|grocery|retail|chain")),
    **dict.fromkeys(("Butcher", "Butcher and cold cuts"), _sort("Meat and sausage", _FOOD, r"butcher|meat")),
    "Greengrocer": _sort("Fruit and vegetables", _FOOD, r"fruit|vegetable|grocer"), "Fish shop": _sort("Fish and shellfish", _FOOD, r"fish"),
    **dict.fromkeys(("Department store", "Shopping centre"), _sort("Many shops or departments under one roof", ("mall", "department store", "commercial", "retail"), r"department store|shopping|mall|retail")),
    **dict.fromkeys(("Bookshop", "Library"), _sort("Books", ("bookshop", "library", "stationery"), r"book|library|publish")),
    "Stationery": _sort("Pens, paper and school things", ("stationery", "bookshop"), r"stationer|book"),
    **dict.fromkeys(("Clothes shop", "Clothes", "Shoe shop"), _sort("Clothes or shoes", _CLOTHES, r"cloth|fashion|shoe|apparel|retail")),
    "Jeweller": _sort("Gold, silver and stones", ("jeweller", "gold buyer"), r"jewel"),
    **dict.fromkeys(("Watches", "Watchmaker"), _sort("Watches", ("watches", "jeweller"), r"watch")),
    "Optician": _sort("Glasses", ("optician",), r"optic|eyewear"),
    "Florist": _sort("Flowers", ("florist", "garden centre"), r"florist|flower"),
    **dict.fromkeys(("Hair salon", "Hairdresser", "Men's hairdresser", "Beauty salon", "Nail studio"), _sort("Hair and looks", ("hairdresser", "beauty", "cosmetics"), r"hair|beauty|salon")),
    "Massage": _sort("Massage of the feet or the back", ("massage", "beauty", "spa"), r"massage|spa"),
    **dict.fromkeys(("Laundry", "Dry cleaner"), _sort("Clothes are washed here", ("laundry", "dry cleaning"), r"laundr|clean")),
    **dict.fromkeys(("Hardware shop",), _sort("Tools, screws and paint", ("hardware", "doityourself", "trade"), r"hardware|home improvement")),
    **dict.fromkeys(("Electrical shop", "Phones"), _sort("Telephones and electrical things", ("electronics", "mobile phone", "computer", "appliance", "telecommunication"), r"electronic|phone|telecom|retail")),
    **dict.fromkeys(("Car repairs", "Motorcycle shop", "Car wash", "Car hire", "Bicycle hire"), _sort("Vehicles are seen to here", ("car repair", "car", "motorcycle", "motorcycle repair", "car wash", "car rental", "bicycle rental", "bicycle", "tyres", "car parts"), r"car|auto|motorcycle|bicycle|tyre|tire")),
    "Estate agent": _sort("Houses and flats, to buy or to rent", ("estate agent",), r"real estate|property"),
    "Travel agency": _sort("Journeys and tickets", ("travel agency", "travel agent"), r"travel|tour"),
    "Lottery tickets": _sort("Tickets of the state's lottery", ("lottery",), r"lottery"), "Lottery": _sort("Tickets of the state's lottery", ("lottery",), r"lottery"),
    "Museum": _sort("Collections, open to visitors", ("museum", "gallery"), r"museum"), "Art museum": _sort("Pictures and sculpture", ("museum", "gallery", "arts centre"), r"museum|gallery"),
    "Art gallery": _sort("Pictures and sculpture", ("gallery", "museum", "art"), r"gallery|museum"),
    **dict.fromkeys(("Theatre", "Cinema"), _sort("Plays or films", ("theatre", "cinema", "arts centre"), r"theat|cinema|film|opera")),
    **dict.fromkeys(("Temple", "Shrine", "Church", "Cathedral", "Mosque"), _sort("A place of worship", ("place of worship", "church", "temple", "cathedral", "mosque", "shrine", "monastery"), r"temple|shrine|church|cathedral|mosque")),
    **dict.fromkeys(("School", "University", "Kindergarten", "Driving school", "Cram school"), _sort("Lessons", ("school", "university", "college", "kindergarten", "driving school", "language school", "prep school", "childcare"), r"school|universit|college")),
    "Town hall": _sort("The offices of the town", ("town hall", "government", "public building"), r"government|town|city hall"),
    "Karaoke": _sort("Rooms to sing in", ("karaoke box", "karaoke", "bar", "night club"), r"karaoke"),
    "Market": _sort("Stalls with food and goods", ("marketplace", "market", "mall"), r"market"),
    "Night market": _sort("Stalls with street food and games, open from the evening on", ("marketplace", "market", "sight"), r"market"),
    "Pawnshop": _sort("Money lent on things of value", ("pawnbroker",), r"pawn"), "Pet shop": _sort("Animals, and what they need", ("pet", "pet grooming"), r"\bpet"),
    "Betel nuts": _sort("Areca nut in a leaf with lime, chewed to stay awake", ("kiosk", "betel nut", "corner shop"), r"betel"),
}
#: Words of an English sign, or one in Latin letters that the lists of words leave out because it is the same in English.
_SAME = {"hotel": "Hotel", "motel": "Hotel", "hostel": "Hotel", "inn": "Hotel", "restaurant": "Restaurant", "diner": "Restaurant", "bistro": "Restaurant", "grill": "Restaurant", "pizzeria": "Restaurant", "trattoria": "Restaurant", "osteria": "Restaurant",
         "cafe": "Café", "coffee": "Café", "bar": "Bar", "pub": "Bar", "brewery": "Bar", "bakery": "Bakery", "pharmacy": "Pharmacy", "drugstore": "Pharmacy", "drugs": "Pharmacy", "chemist": "Pharmacy", "apotheke": "Pharmacy",
         "bank": "Bank", "supermarket": "Supermarket", "grocery": "Grocery", "deli": "Grocery", "butcher": "Butcher", "bookshop": "Bookshop", "books": "Bookshop", "bookstore": "Bookshop", "library": "Library", "museum": "Museum", "gallery": "Art gallery",
         "theatre": "Theatre", "theater": "Theatre", "cinema": "Cinema", "optician": "Optician", "jewellers": "Jeweller", "jewelers": "Jeweller", "florist": "Florist", "barber": "Hair salon", "barbers": "Hair salon", "salon": "Hair salon", "laundry": "Laundry",
         "hospital": "Hospital", "clinic": "Clinic", "dentist": "Dentist", "dental": "Dentist", "church": "Church", "temple": "Temple", "school": "School", "university": "University", "college": "School", "massage": "Massage", "market": "Market", "mall": "Shopping centre",
         "karaoke": "Karaoke"}
#: What is sold, where the sign says it in English or in a word that is the same there.
_SOLD = {"bubble tea": "Bubble tea", "boba": "Bubble tea", "boba tea": "Bubble tea", "fried chicken": "Fried chicken", "takoyaki": "Octopus balls", "donut": "Doughnuts", "doughnut": "Doughnuts", "pizza": "Pizza", "burger": "Hamburgers", "hamburger": "Hamburgers", "hot dog": "Sausage",
         "kebab": "Shawarma", "doner": "Shawarma", "doner kebab": "Shawarma", "döner": "Shawarma", "döner kebap": "Shawarma", "shawarma": "Shawarma", "falafel": "Falafel", "sushi": "Sushi", "ramen": "Ramen", "dumpling": "Dumplings", "gyoza": "Dumplings", "noodle": "Noodles", "pho": "Rice noodle soup", "banh mi": "Filled baguette",
         "fish and chips": "Fish and chips", "fish & chips": "Fish and chips", "ice cream": "Ice cream", "gelato": "Ice cream", "waffle": "Waffles", "crepe": "Crêpes", "crêpe": "Crêpes", "pancake": "Pancakes", "churro": "Churros", "taco": "Tacos", "burrito": "Burritos", "curry": "Curry", "barbecue": "Grilled meat", "bbq": "Grilled meat",
         "sandwich": "Sandwiches", "fresh juice": "Fruit juice", "juice": "Fruit juice", "smoothie": "Smoothies", "lemonade": "Lemonade", "popcorn": "Popcorn", "candy floss": "Candy floss", "cotton candy": "Candy floss", "seafood": "Seafood", "steak": "Steak", "snack": "Snacks", "street food": "Snacks", "breakfast": "Breakfast",
         "bratwurst": "Grilled sausage", "currywurst": "Sausage in curry sauce", "milk tea": "Milk tea", "hot pot": "Hotpot", "hotpot": "Hotpot", "stinky tofu": "Stinky tofu", "kimchi": "Pickled cabbage", "pad thai": "Fried noodles", "samosa": "Samosas", "empanada": "Empanadas", "arepa": "Arepas", "paella": "Paella", "tapas": "Small dishes"}
_ABOUT = {"Fish and chips": "Fish in batter with thick chips, both fried", "Churros": "Sticks of fried dough, rolled in sugar or dipped in chocolate", "Tacos": "Small maize flatbreads with meat, onion and coriander", "Burritos": "A wheat flatbread rolled around meat, beans and rice",
          "Samosas": "Fried pastry parcels with potato, peas and spices", "Empanadas": "Pastry parcels with meat or cheese", "Arepas": "Thick maize flatbreads, split and filled", "Paella": "Rice cooked in a wide pan with saffron and seafood or chicken"}
#: Of a firm's name, and no name by themselves.
_LEGAL = frozenset("gmbh ag kg ohg ltd limited plc inc llc corp co company sa srl sl sas sarl spa bv nv ab oy as aps sro kft zrt doo ooo the der die das le la les il el los las o a os do da de del di du dos das das und and y e et i &".split())
#: How a branch is told apart behind the name of a chain: 某某牛肉麵 台北站前店.
_BRANCH = re.compile(r"[^\d\W]{0,8}(?:店|分店|總店|門市|分行|支店|本店|分館)")
_LIVES = frozenset(("amenity", "shop", "tourism", "leisure", "office", "craft", "healthcare", "historic", "building", "club", "man_made"))


@dataclass
class Line:
    """One line of a sign, and what it is made of."""

    text: str
    english: str = ""
    exact: bool = False
    sold: Optional[tongues.Word] = None         # what is to be had there
    sort: str = ""                              # a key of SORTS
    name: str = ""                              # the part that says whose it is
    called: str = ""                            # the same in English
    says: bool = False                          # a sentence for whoever reads it: "No parking"
    price: bool = False


@dataclass
class There:
    """What the map knows of a name."""

    one: Optional[premises.Premises] = None
    chain: bool = False
    near_km: float = -1.0                       # how far from where the video is, when that is known well enough to say
    many: int = 0                               # so many of that name, and nothing says which
    english: str = ""                           # its name in English, as the map has it
    branches: list[premises.Premises] = field(default_factory=list)


_lock = threading.Lock()
_known: dict[tuple, There] = {}


def _dish(english: str) -> Optional[tongues.Word]:
    """What a dish of that English name is."""
    return next((word for word in tongues.words().values() if word.sort == tongues.DISH and word.english == english), None) or (tongues.Word(english, _ABOUT.get(english, ""), tongues.DISH) if english in _SOLD.values() else None)


def _in_english(text: str) -> tuple[Optional[tongues.Word], str]:
    """What an English sign sells, and what sort of place it says it is."""
    said = re.sub(r"[^\w&' ]+", " ", tongues.plain(text)).strip()
    said = re.sub(r"^(?:fresh|hot|homemade|home-made|best|the best|original|authentic|real|delicious|tasty)\s+", "", " ".join(said.split()))
    for form in (said, re.sub(r"(?<=[a-z])e?s$", "", said), re.sub(r"s$", "", said)):
        if form in _SOLD:
            return _dish(_SOLD[form]), ""
    sorts = [_SAME[word] for word in tongues.bare(said).split() if word in _SAME]
    return None, sorts[-1] if sorts else ""


def read_line(text: str, piece: Piece, tools: Tools) -> Line:
    """What one line says, by the lists of words, and by the translator where they know nothing."""
    line = Line(" ".join(text.split()))
    if not re.search(r"[^\W\d]", line.text):
        return line
    line.sold, line.sort = _in_english(line.text)
    if line.sold is not None:
        return line
    if cost := tongues.priced(line.text, piece.country) or tongues.priced(re.sub(r"\s", "", line.text), piece.country):
        line.english, line.exact, line.price = cost, True, True
        return line
    word = tongues.words().get(tongues.one_way(tongues.plain(line.text))) or tongues.words().get(tongues.bare(line.text))
    apart = tongues.taken_apart(line.text) or tongues.cut_off(line.text)
    if word is not None:
        line.english, line.exact = word.english[:1].upper() + word.english[1:], True
        line.sold, line.says = word if word.sort == tongues.DISH else None, word.sort == tongues.SAY
        line.sort = word.english if word.english in SORTS else line.sort
        return line
    if apart is not None:
        line.english, line.exact, line.name, line.called = apart.english, True, apart.name, apart.called
        if apart.word is not None and apart.word.sort == tongues.DISH:
            line.sold = apart.word
        elif apart.word is not None:
            line.sort = apart.word.english if apart.word.english in SORTS else line.sort
        return line
    if tools.translator is not None and (said := tools.translator.english(line.text, piece.country, read=piece.score or 1.0)) is not None:
        line.english, line.exact = said.english, said.exact
        head, _, rest = said.english.partition(": ")
        if said.exact:
            line.sold, line.sort = _dish(head) if not line.sort else None, head if head in SORTS else line.sort
            line.says = not (line.sold or line.sort) and not rest
            line.name = rest
    elif found := tongues.by_table(line.text, piece.country):
        # Without a translator at hand the table alone still tells a pharmacy.
        if tongues.tongue(line.text, piece.country):
            head, _, rest = found.partition(": ")
            line.english, line.exact, line.name = found, True, rest
            line.sold, line.sort = _dish(head) if not line.sort else None, head if head in SORTS else line.sort
            line.says = not (line.sold or line.sort or rest)
    return line


# -- is it that place?
def _flat(text: str) -> str:
    return tongues.one_way(re.sub(r"[\W_]+", "", tongues.bare(text)))


def _generic(word: str) -> bool:
    return word in _LEGAL or word in premises._ANYBODYS or word in _SAME or word in _SOLD or word in tongues.table()


def same_name(sign: str, theirs: str, town: str = "") -> bool:
    """Whether the sign and the map mean one place. "Coral" is the "Cervejaria Coral", and a branch is its chain. "Hotel Mar" is not
    "Hotel Marina", "Old Crown" is not "The Crown", and 好味牛肉麵 is not 真好味牛肉麵."""
    a, b = _flat(sign), _flat(theirs)
    if not a or not b:
        return False
    if a == b:
        return True
    if tongues._GAPLESS.search(a) or tongues._GAPLESS.search(b):
        short, long = sorted((a, b), key=len)
        return len(short) >= 3 and long.startswith(short) and bool(_BRANCH.fullmatch(long[len(short):]))
    towns = set(tongues.bare(town).split())
    parts = [[word for word in re.findall(r"[^\W_]+", tongues.bare(re.sub(r"['’]s\b", "s", text))) if word not in towns] for text in (sign, theirs)]
    own = [[word for word in words if not _generic(word)] for words in parts]
    return bool(own[0]) and own[0] == own[1] and sum(map(len, own[0])) >= 4


def same_sort(sort: str, kind: str, name: str = "") -> bool:
    """A sign that says pharmacy is no café of that name. Where one of both is not known, the other does not speak against it.
    ``name``: as the map has it, which may say as well what it is."""
    if not sort or sort not in SORTS:
        return True
    if kind and kind not in ("commercial", "retail", "public", "shop", "attraction", "sight", "company", "variety store"):
        return kind in SORTS[sort].kinds
    theirs = _in_english(name)[1]
    return not theirs or SORTS[theirs] == SORTS[sort]


def _km(a: tuple[float, float], lat: float, lon: float) -> float:
    return 111.2 * math.hypot(a[0] - lat, (a[1] - lon) * math.cos(math.radians(a[0])))


def _host(site: str) -> str:
    return re.sub(r"^www\.", "", (urlsplit(site if "//" in site else f"//{site}").hostname or "").lower())


def _web_address(site: str) -> str:
    """Of what somebody wrote on the map: a plain address of a page, or nothing."""
    site = site.split(";")[0].strip()
    if not re.fullmatch(r"(?:https?://)?[\w.-]+\.[a-z]{2,}(?::\d+)?(?:[/?#]\S*)?", site, re.IGNORECASE) or len(site) > 300:
        return ""
    return re.sub(r"^(?:https?://)?", "https://", site, flags=re.IGNORECASE)


def on_the_map(name: str, sort: str, piece: Piece, tools: Tools) -> There:
    """The place of this name near where the video is, or the only one in the country. Asked once for each name."""
    web, near, close = tools.web, piece.spot, piece.spot is not None
    if web is None:
        return There()
    if near is None and piece.town and (town := places.look_up(f"{piece.town}, {places.country_name(piece.country)}" if piece.country else piece.town)) is not None:
        near = (town.lat, town.lon)
    if near is None and not piece.country:
        return There()                          # somewhere in the world is one of every name
    key = (_flat(name), sort, piece.country, (round(near[0], 2), round(near[1], 2)) if near else None)
    with _lock:
        if key in _known:
            return _known[key]
    asked = {"q": name, "format": "jsonv2", "limit": 20, "addressdetails": 1, "extratags": 1, "namedetails": 1, "dedupe": 1}
    if near is not None:
        span = NEAR_KM / 111.0
        wide = span / max(0.2, abs(math.cos(math.radians(near[0]))))
        asked |= {"limit": 40, "viewbox": f"{near[1] - wide:.4f},{near[0] + span:.4f},{near[1] + wide:.4f},{near[0] - span:.4f}", "bounded": 1}
    if piece.country:
        asked["countrycodes"] = piece.country.lower()
    try:
        said = web(premises.SEARCH, asked, pause=1.1)
    except (OSError, ValueError) as error:
        log.info("The map was not reached: %s", error)
        return There()
    found: list[tuple[premises.Premises, str]] = []
    for one in said if isinstance(said, list) else []:
        if not isinstance(one, dict) or one.get("category", "amenity") not in _LIVES:
            continue                            # a street or a village of that name
        names = {str(what): str(called) for what, called in (one.get("namedetails") or {}).items() if called and re.fullmatch(r"(?:\w+_)?name(?::[a-z]{2}(?:[-_]\w+)?)?|brand(?::\w+)?|operator", str(what))} | {"name": str(one.get("name") or "")}
        mine = next((called for called in names.values() if same_name(name, called, piece.town)), None)
        try:
            place = premises._read({**one, "name": mine}, mine) if mine else None
        except (KeyError, ValueError, TypeError):
            continue
        if place is None or place.street or not same_sort(sort, place.kind, names["name"]) or near is not None and _km(near, place.lat, place.lon) > 1.5 * NEAR_KM:
            continue
        place.name = names["name"] or str(mine)
        found.append((place, names.get("name:en", "")))
    there = _which(found, near, close)
    with _lock:
        if len(_known) > 300:
            _known.clear()
        _known[key] = there
    return there


def _which(found: list[tuple[premises.Premises, str]], near: Optional[tuple[float, float]], close: bool) -> There:
    if near is not None:
        found = sorted(found, key=lambda one: _km(near, one[0].lat, one[0].lon))
    several: list[tuple[premises.Premises, str]] = []
    for one in found:
        if all(_km((one[0].lat, one[0].lon), other.lat, other.lon) > APART_KM for other, _ in several):
            several.append(one)
    if not several:
        return There()
    first, english = several[0]
    far = _km(near, first.lat, first.lon) if near is not None and close else -1.0
    if len(several) == 1:
        return There(first, near_km=far, many=1, english=english)
    hosts, brands = {_host(_web_address(one.site)) for one, _ in several} - {""}, {one.more.get("Brand", "").lower() for one, _ in several} - {""}
    told = sum(bool(_web_address(one.site) or one.more.get("Brand")) for one, _ in several)
    if told >= 2 and told * 2 >= len(several) and (len(hosts) == 1 or len(brands) == 1 and len(hosts) < 2):
        # One firm with several shops. Its page is that of the firm, and the nearest is told only where the picture's place is known.
        return There(first, True, far, len(several), english, [one for one, _ in several])
    return There(many=len(several))


def known_firm(name: str, sort: str, piece: Piece, tools: Tools) -> Optional[tuple[str, str, str]]:
    """A museum, a bank or a chain that the encyclopedia's table of facts has under that very name: its page, what it is, and its address there.
    Only where the sign says what sort of place it is, and only one that is of that sort."""
    web = tools.web
    if sort not in SORTS or web is None:
        return None
    spoken = tongues.tongue(name, piece.country) or "en"
    try:
        said = web(WIKIDATA, {"action": "wbsearchentities", "search": name, "language": spoken, "uselang": "en", "type": "item", "limit": 15, "format": "json"}, pause=0.1)
        fits = [one for one in (said.get("search") or [])[:7] if re.search(SORTS[sort].firm, str(one.get("description", "")), re.IGNORECASE)
                and any(_flat(name) == _flat(str(called)) for called in (one.get("label", ""), (one.get("match") or {}).get("text", "")))][:4]
        if not fits:
            return None
        claims = web(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(str(one["id"]) for one in fits), "props": "claims", "format": "json"}, pause=0.1)["entities"]
        of = lambda one, prop: [value for claim in claims.get(one["id"], {}).get("claims", {}).get(prop, []) if (value := ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value"))]      # noqa: E731
        lands = {land["id"] for one in fits for land in of(one, "P17") if isinstance(land, dict) and "id" in land}
        labels = web(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(sorted(lands)), "props": "labels", "languages": "en", "format": "json"}, pause=0.1)["entities"] if lands and piece.country else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("The table of facts did not answer: %s", error)
        return None
    here = re.sub(r"^the ", "", places.country_name(piece.country).lower()) if piece.country else ""
    called = lambda land: str(((labels.get(land, {}).get("labels") or {}).get("en") or {}).get("value", "")).lower()       # noqa: E731
    good = [one for one in fits if here and any(called(land["id"]) == here for land in of(one, "P17") if isinstance(land, dict) and "id" in land)]
    if not good and not here and len(fits) == 1:
        good = fits
    if len(good) != 1:
        return None
    site = next((_web_address(str(value)) for value in of(good[0], "P856")), "")
    return site, str(good[0].get("description", ""))[:160], f"https://www.wikidata.org/wiki/{good[0]['id']}"


# -- what is told
def _names(piece: Piece, lines: list[Line]) -> list[tuple[str, str]]:
    """What may be looked for, and the sort of place it says it is. Nothing where the sign names a dish, a sort of shop, or what the page's title says."""
    sort = next((line.sort for line in lines if line.sort), "")
    titled = set(re.findall(r"\w+", piece.title.lower()))
    out: list[tuple[str, str]] = []

    def add(text: str, of: str) -> None:
        text = text.title() if text.isupper() else text
        letters = re.findall(r"\w{3,}", text.lower())
        if len(re.sub(r"[\W\d]", "", text)) < 3 or not premises.says_whose(text) or letters and all(word in titled for word in letters) or _flat(text) == _flat(piece.town):
            return
        if all(_flat(text) != _flat(other) for other, _ in out):
            out.append((text, of))
    open_ = [line for line in lines if not line.price and not line.says and re.search(r"[^\W\d]", line.text)]
    if len(open_) > 1 and not any(line.sold for line in open_):
        add(" ".join(line.text for line in open_), sort)
    for line in open_:
        if line.sold is not None and not line.name:
            continue
        if line.exact and not line.name and not line.sort:
            continue
        if line.name or not tongues.script(line.text) or line.sort or not line.english:
            add(line.text, line.sort or sort)
    return out[:ASKED]


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if piece.plate or piece.on or not re.search(r"[^\W\d]", piece.text):
        return None                             # what stands on a vehicle is its owner's or an advertisement, and its shop is elsewhere
    texts = [text for text in (piece.lines or (piece.text,)) if text.strip()]
    lines = [read_line(text, piece, tools) for text in texts]
    if len(lines) > 1 and not any(line.sold or line.sort or line.exact for line in lines):
        whole = read_line(piece.text, piece, tools)        # one word over two lines
        lines = [whole] if whole.sold or whole.sort or whole.exact else lines
    sold = next((line for line in lines if line.sold is not None), None)
    sort = next((line.sort for line in lines if line.sort), "")
    there, firm, name = There(), None, ""
    if tools.web is not None and tools.online and piece.score >= READ:
        for name, of in _names(piece, lines):
            there = on_the_map(name, of, piece, tools)
            if there.one is not None:
                break
            if there.many == 0 and of and (firm := known_firm(name, of, piece, tools)) is not None:
                break
            if there.many > 1:
                break
    if there.one is not None:
        return _the_place(piece, lines, there, sort, sold)
    return _the_sign(piece, lines, sort, sold, firm, there, name)


def _english(lines: list[Line], own: str = "") -> str:
    """The whole sign in English, line by line; where nothing was translated, nothing."""
    if not any(line.english for line in lines):
        return own
    parts = [line.english if line.english else line.text for line in lines]
    for n, line in enumerate(lines):
        if line.called and line.called.lower() not in parts[n].lower():
            parts[n] = f"{line.called} {parts[n][:1].lower()}{parts[n][1:]}"
    said = " · ".join(dict.fromkeys(parts))
    return f"{own} ({said})" if own and tongues.bare(own) not in tongues.bare(said) else said


def _the_place(piece: Piece, lines: list[Line], there: There, sort: str, sold: Optional[Line]) -> Finding:
    """One that the map has."""
    one = there.one
    assert one is not None
    kind = " · ".join(filter(None, (one.kind, one.serves))) or sort.lower()
    site = _web_address(one.site)
    found = Finding(kind.split(" · ")[0].capitalize() if kind else "Shop", one.name, _english(lines, there.english if _flat(there.english) != _flat(one.name) else ""), sure=piece.score >= SURE, sources=["OpenStreetMap"])
    where = ", ".join(filter(None, (one.address, one.town)))
    if there.chain:
        found.site = f"https://{_host(site)}/" if site else ""
        found.rows["It is"] = f"a chain: {kind}" if kind else "a chain"
        if there.near_km >= 0:                  # where the video is, is known: so the nearest can be told
            found.rows["Nearest branch"] = where or f"{there.near_km:.1f} km from there"
        else:
            found.rows["Branches"] = f"{there.many} in {piece.town or places.country_name(piece.country)}"
            one = None
    else:
        found.site = site
        if kind:
            found.rows["It is"] = kind
        if where:
            found.rows["Address"] = where
    if one is not None:
        for label, value in (("Open", one.hours if len(one.hours) <= 60 else ""), ("Phone", one.phone[:40])):
            if value and len(found.rows) < 4:
                found.rows[label] = value
        found.spots = [{"lat": one.lat, "lon": one.lon, "label": one.name}]
        found.links.append(("On the map", f"https://www.openstreetmap.org/?mlat={one.lat:.6f}&mlon={one.lon:.6f}#map=18/{one.lat:.6f}/{one.lon:.6f}"))
    else:
        found.spots = [{"lat": branch.lat, "lon": branch.lon, "label": branch.name} for branch in there.branches[:8]]
    if found.site:
        found.links.insert(0, ("Website", found.site))
    if sold is not None and sold.sold is not None and sold.sold.about:
        found.line = f"{sold.sold.english}: {sold.sold.about[:1].lower()}{sold.sold.about[1:]}."
    elif sort in SORTS:
        found.line = f"{SORTS[sort].there}."
    return found


def _the_sign(piece: Piece, lines: list[Line], sort: str, sold: Optional[Line], firm: Optional[tuple[str, str, str]], there: There, name: str) -> Optional[Finding]:
    """One the map does not have, or that says only what is sold: what the sign itself tells, and no other shop in its place."""
    whose = next((line for line in lines if line.name), None)
    english = _english(lines)
    sure = piece.score >= SURE and all(line.exact or not line.english for line in lines)
    if firm is not None:
        site, about, page = firm
        return Finding(sort or "Shop", name, english, {"It is": about}, f"{about[:1].upper()}{about[1:]}.", site, [*([("Website", site)] if site else []), ("Facts", page)], sources=["Wikidata"], sure=piece.score >= SURE)
    if sold is not None and sold.sold is not None:
        found = Finding("Food and drink", whose.name if whose else re.sub(r"^[\W\da-zA-Z]+(?=[\u3040-\u9fff])", "", sold.text), english, {"Sold here": sold.sold.english}, sure=sure, sources=["Her own list of words"])
        found.line = f"{sold.sold.about}." if sold.sold.about else ""
    elif sort in SORTS:
        found = Finding(sort, whose.name if whose and whose.name else piece.text[:60], english, {"Here is": SORTS[sort].there}, sure=sure, sources=["Her own list of words"])
    elif any(line.price for line in lines) and all(line.price or line.exact for line in lines):
        return Finding("Price", piece.text[:60], english, sure=sure, sources=["Her own list of words"])
    elif english:
        says = all(line.says or not line.english for line in lines)
        return Finding("Public sign" if says else "Sign", piece.text[:60], english, sure=sure, sources=["Her own list of words"] if sure else ["Translated on this computer"])
    else:
        return None
    if whose and whose.called:
        found.rows["Name"] = whose.called
    prices = [line.english for line in lines if line.price]
    if prices:
        found.rows["Price"] = "; ".join(prices)[:80]
    if there.many > 1:
        found.rows["On the map"] = f"{there.many} of that name about there: which one, the sign does not say"
    return found
