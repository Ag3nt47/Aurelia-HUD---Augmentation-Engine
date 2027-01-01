"""What lettering out in the world is: a number plate, a road sign, the name of a street, a sign on a building.

A number plate tells where the car is registered and sometimes in which year. Whose car it is, it does not tell, and
that is never looked up. A road sign tells what it asks of a driver. A name on a building can be looked up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from urllib.parse import quote_plus

import numpy as np

from . import scripts
from .places import Place, country_name, look_up

PLATE, ROAD, STREET, BUILDING = "Number plate", "Road sign", "Street sign", "Sign"

#: What is painted alike in no other country. The first that fits.
_PLATES = tuple((re.compile(pattern), land) for pattern, land in (
    (r"[A-Z]{2}\d{2}[A-Z]{3}", "GB"), (r"\d{4}[BCDFGHJKLMNPRSTVWXYZ]{3}", "ES"), (r"[A-HJ-NP-TV-Z]{2}\d{3}[A-HJ-NP-TV-Z]{2}", "FR|IT"),
    (r"[A-Z]{3}\d[A-Z]\d{2}", "BR"), (r"\d[A-Z]{3}\d{3}", "US-CA"), (r"[A-Z]{2}\d{2}[A-Z]{2}\d{4}", "IN"), (r"[12][A-Z]{3}\d{3}", "BE"),
))
_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
           "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|"
           "Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|Ontario|Quebec|Québec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick")
_ON_PLATE = re.compile(rf"\b({_STATES})\b", re.IGNORECASE)
_MEANS = tuple((re.compile(rf"\W*(?:{pattern})\W*", re.IGNORECASE), means) for pattern, means in (
    (r"stop|alto|pare|arr[eê]t|dur|стоп|止まれ|停|ຢຸດ|หยุด|قف|עצור", "Come to a full stop, and give way"), (r"yield|give way|ceda el paso|c[ée]dez le passage|vorfahrt gew[äa]hren|dai precedenza", "Give way to the others"),
    (r"do not enter|no entry|wrong way|sens interdit|prohibido el paso", "Do not drive in here"), (r"one way|sens unique|sentido [uú]nico|einbahnstra(ß|ss)e|senso unico", "Traffic goes one way only"),
    (r"no parking.{0,20}|parken verboten|prohibido (estacionar|aparcar)|stationnement interdit|sosta vietata", "Do not park here"), (r"road closed|route barr[ée]e|gesperrt|strada chiusa", "The road is closed"),
    (r"detour|diversion|d[ée]viation|umleitung|desv[íi]o|deviazione", "Go round another way"), (r"(school|children)( crossing| zone)?|[ée]cole|schule", "Children may cross: slow down"),
    (r"(road ?works?|men at work|work zone|road work ahead)|travaux|baustelle|obras", "Work on the road: slow down"), (r"(ped(estrian)?|zebra) ?(xing|crossing)", "People cross here"),
    (r"(toll|p[ée]age|maut|peaje)( (road|plaza|ahead))?", "This road costs money"), (r"exit( only)?|sortie|ausfahrt|salida|uscita", "This is the way out"), (r"dead end|no through road|cul de sac|sackgasse", "The road ends"),
))
_LIMIT = re.compile(r"\W*(?:speed limit|limit|max(?:imum)?(?: speed)?)\W*(\d{2,3})\W*(mph|km/?h)?\W*", re.IGNORECASE)
_ROUTE = re.compile(r"\b(I-\d{1,3}|US[- ]?\d{1,3}|Interstate \d{1,3}|(?:Hwy|Highway|Route|Rte\.?|SR|CA)[- ]?\d{1,3}|[AMEB]\d{1,4}(?:\(M\))?)\b")
_EXIT = re.compile(r"\b(?:exit|ausfahrt|sortie|salida|uscita)\s*(\d{1,3}[A-Z]?)\b", re.IGNORECASE)
_FAR = re.compile(r"\b(\d{1,4}(?:[.,]\d)?)\s?(km|mi|miles?|m)\b", re.IGNORECASE)
_STREET = re.compile(r"(?:\d{1,4}(?:st|nd|rd|th)?\s+)?[\w'’.-]+(?:\s+[\w'’.-]+){0,3}\s+(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Way|Square|Sq|Place|Pl|Court|Crescent|Terrace|Parkway|Pkwy|Broadway)\.?(?:\s+[NSEW]{1,2}\d{0,2})?"
                     r"|(?:Rue|Avenue|Boulevard|Place|Quai|Via|Viale|Piazza|Corso|Calle|Avenida|Plaza|Paseo|Rua|Praça|Ulica|Ul\.)\s+[\w'’.-]+(?:\s+[\w'’.-]+){0,4}|[\w-]{3,}(?:stra(?:ß|ss)e|platz|allee|weg|gasse|gatan|gata|straat|plein)", re.IGNORECASE)
_COMMON = re.compile(r"\W*(open|closed|sale|entrance|exit only|push|pull|welcome|parking|p|wc|toilets?|menu|taxi|bus|ambulance|police|polizei|for rent|to let|no smoking|\d[\d\s:.,-]*)\W*", re.IGNORECASE)
_KIND = re.compile(r"\b(hotel|motel|inn|hostel|diner|grill|kitchen|bistro|barber|salon|laundry|florist|caf[eé]|coffee|restaurant|pizz\w+|bar|pub|bakery|bank|pharmacy|apotheke|museum|theat(?:re|er)|cinema|library|school|university|college|hospital|church|cathedral|station|airport|market|supermarket|store|shop|books?|hall|gallery|clinic|tower|garage|gym|deli|butcher|jewell?ers?|plaza|mall|theater|police|town hall|city hall|post office)\b", re.IGNORECASE)


#: Words of road signs that some small town far away has for a name too.
_NO_TOWN = re.compile(r"(?:\d+ )?(?:miles?|next|exits?|only|left|right|lanes?|hospital|airport|belt route|route|centre|center|city|town|beach|park|bus|cat|cars?|trucks?|ahead|to|jct|local|express|university|business|bypass|toll)(?: \d+)?", re.IGNORECASE)


@dataclass
class Sign:
    kind: str
    text: str
    rows: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)
    look_up: str = ""               # what may be looked up about it


def on_map(words: str) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(words)}"


def plate(text: str, around: str = "") -> Sign:
    """``around``: whatever else is written near it, such as the state."""
    number = re.sub(r"[^A-Z0-9]", "", text.upper())
    sign = Sign(PLATE, text.strip())
    if state := _ON_PLATE.search(around):
        sign.rows["Registered in"] = f"{state[1].title()}, it says so"
    else:
        for pattern, lands in _PLATES:
            if pattern.fullmatch(number):
                names = ["California" if land == "US-CA" else country_name(land) for land in lands.split("|")]
                sign.rows["Registered in"] = f"{' or '.join(names)}, by its pattern"
                if lands == "GB":
                    year = int(number[2:4])
                    if 2 <= year <= 49:
                        sign.rows["First registered"] = f"March to August 20{year:02}"
                    elif 51 <= year <= 99:
                        sign.rows["First registered"] = f"September 20{year - 50:02} to February 20{year - 49:02}"
                break
    sign.rows["Whose it is"] = "not looked up: that is private"
    return sign


def _towns(said: str) -> list[Place]:
    """The towns on a road sign, which are named there without any sentence around them."""
    rest = _FAR.sub("/", _EXIT.sub("/", _ROUTE.sub("/", said)))
    names = [part.strip(" .:-→←↑↗↖") for part in re.split(r"[/,|·\n]|\b(?:North|South|East|West)\b", rest)]
    return [place for name in names if len(name) > 2 and not _NO_TOWN.fullmatch(name) and (place := look_up(name.title() if name.isupper() else name)) is not None][:3]


def road(text: str) -> Optional[Sign]:
    """What a road sign asks, or where it leads."""
    said = " ".join(text.split())
    if limit := _LIMIT.fullmatch(said):
        return Sign(ROAD, said, {"Means": f"No faster than {limit[1]} {limit[2] or ''}".strip()})
    for pattern, means in _MEANS:
        if pattern.fullmatch(said):
            return Sign(ROAD, said, {"Means": means})
    rows, links = {}, []
    if way := _EXIT.search(said):
        rows["Exit"] = way[1]
    if route := _ROUTE.search(said):
        rows["Road"] = route[1]
        links.append((f"{route[1]} on a map", on_map(route[1])))
    distance = _FAR.search(said)
    towns = _towns(said) if rows or distance else []
    if towns:
        rows["Leads to"] = ", ".join(place.name for place in towns)
        if distance:
            rows["Still to go"] = distance.group()
        links.append((f"{towns[0].name} on a map", on_map(towns[0].full)))
    return Sign(ROAD, said, rows, links) if rows else None


#: What a figure by itself is, the most certain first.
_FIGURES = tuple((kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in (
    ("Price", r"(?:from\s)?(?:[A-Z]{0,2}[$€£¥₹]\s?\d[\d.,\s]*(?:k|m|bn)?|\d[\d.,]*\s?(?:[€£¥]|USD|EUR|GBP|JPY|CHF|AUD|CAD))"),
    ("Speed", r"\d{1,4}(?:[.,]\d)?\s?(?:km/?h|kph|mph|kn|knots?|m/s)"), ("Time", r"\d{1,2}:[0-5]\d(?::[0-5]\d)?\s?(?:[ap]\.?m\.?)?"),
    ("Score", r"\d{1,3}\s?[-–:]\s?\d{1,3}"), ("Share", r"[+-]?\d{1,3}(?:[.,]\d+)?\s?%"), ("Temperature", r"[+-]?\d{1,3}(?:[.,]\d)?\s?°\s?[CF]?"),
    ("Measure", r"\d[\d.,]*\s?(?:km|mi|miles|ft|mm|cm|m|kg|g|lbs?|oz|l|ml|kW|hp|GB|MB|TB)"), ("Number", r"[#№]?\s?[+-]?\d[\d.,]{0,11}")))
FIGURES = frozenset(kind for kind, _ in _FIGURES)


def figure(text: str) -> Optional[Sign]:
    """A price, a score, a time or any other number that stands by itself."""
    said = " ".join(text.split())
    kind = next((kind for kind, pattern in _FIGURES if pattern.fullmatch(said)), "")
    return Sign(kind, said) if kind else None


def read(text: str, *, on_road_sign: bool = False, outside: bool = True) -> Optional[Sign]:
    """What this lettering is, in a picture of a street, a building or a road."""
    said = " ".join(text.split())
    if len(re.sub(r"\W", "", said)) < 2:
        return None
    if sign := road(said):
        # "A5" by itself may as well be the name of a car.
        if on_road_sign or sign.rows.keys() & {"Means", "Exit", "Leads to"} or re.match(r"I-|US|Inter|H(wy|igh)|Route", sign.rows.get("Road", "")):
            return sign
    if on_road_sign and (limit := re.fullmatch(r"\W*(\d{2,3})\W*", said)) and int(limit[1]) % 5 == 0 and int(limit[1]) <= 140:
        return Sign(ROAD, said, {"Means": f"No faster than {limit[1]}"})
    if (street := _STREET.fullmatch(said)) and len(said) > 5:
        return Sign(STREET, said, {"Street": street.group()}, [("The street on a map", on_map(said))])
    if on_road_sign:
        towns = _towns(said)
        return Sign(ROAD, said, {"Leads to": ", ".join(p.name for p in towns)}, [(f"{towns[0].name} on a map", on_map(towns[0].full))]) if towns else Sign(ROAD, said)
    if re.fullmatch(r"[A-Z0-9 ·.-]{4,11}", said) and len(re.findall(r"\d", said)) >= 2:
        return None                                     # the number plate of whoever passes is no sign
    if outside and len(re.sub(r"[\W\d]", "", said)) >= 4 and not _COMMON.fullmatch(said):
        kind = _KIND.search(said)
        return Sign(BUILDING, said, {"It is a": kind[1].lower()} if kind else {}, [("Find it on a map", on_map(said))], said if len(said) < 50 else "")
    return None


#: Read without the gap: KNOLLDRIVE.
_GLUED = re.compile(r"\b(?!RAIL|OFF|CROSS|OVER|HARD|TEST|FLASH|DISK)([A-Z]{3,}?)(STREET|DRIVE|ROAD|AVENUE|LANE|SQUARE|CRESCENT|TERRACE)\b")


def sound(one: Any) -> bool:
    """Whether a piece of lettering was read well enough to belong to a sign. The number of an exit is a single digit at times."""
    return one.score > 0.8 and len(one.text) > 1 or one.score > 0.6 and one.text.isdigit()


def whole(written: list[Any]) -> list[list[list[Any]]]:
    """Lettering that stands on one sign, as rows from top to bottom: a town and how far it is are two pieces, and one message."""
    left = sorted((one for one in written if one.size[1] > 0), key=lambda one: one.middle[1])
    rows: list[list[Any]] = []
    for one in sorted(left, key=lambda one: one.middle[0]):
        x, y, w, h = one.box
        on = next((row for row in rows if abs(row[-1].middle[1] - one.middle[1]) < 0.45 * min(h, row[-1].box[3]) and 0.6 < h / max(1, row[-1].box[3]) < 1.7
                   and -h < x - row[-1].box[0] - row[-1].box[2] < 1.1 * h), None)
        on.append(one) if on is not None else rows.append([one])
    edges = lambda row: (min(o.box[0] for o in row), min(o.box[1] for o in row), max(o.box[0] + o.box[2] for o in row), max(o.box[1] + o.box[3] for o in row))
    boards: list[list[list[Any]]] = []
    for row in sorted(rows, key=lambda row: edges(row)[1]):
        a, top, b, bottom = edges(row)
        for board in boards:
            c, over, d, end = edges(board[-1])
            tall = max(bottom - top, end - over)
            if -0.5 * tall < top - end < 1.3 * tall and min(b, d) - max(a, c) > 0.5 * min(b - a, d - c) and max(b - a, d - c) < 9 * tall * 2:
                board.append(row)
                break
        else:
            boards.append([row])
    return [[scripts.along(row, lambda one: one.middle[0]) for row in board] for board in boards]        # a line in Arabic or Hebrew begins at the right


def read_whole(board: list[list[Any]], *, on_road_sign: bool = False) -> Optional[Sign]:
    """What one sign says with all its rows: the name of a street, or where a road leads and how far it is."""
    rows = [" ".join(one.text for one in row).strip(" '\"‘’“”") for row in board]
    rows = [_GLUED.sub(r"\1 \2", text) for text in rows if text]
    # "AVENUE", "DES", "CHAMPS ELYSEES" are three rows of one plaque, and one name
    spans = [" ".join(rows[a:a + long]) for long in (4, 3, 2, 1) for a in range(len(rows) - long + 1)]
    for text in spans:
        if _STREET.fullmatch(text) and len(text) > 5 and not re.match(r"\d+ (?:street|st|road|rd|way|place)\b", text, re.IGNORECASE):
            return Sign(STREET, text, {"Street": named(text)}, [("The street on a map", on_map(text))])
    if sign := next((s for s in map(road, rows) if s and "Means" in s.rows), None) if len(rows) < 3 else None:
        return sign
    sign = road(" / ".join(rows))
    if sign is None and on_road_sign and (towns := _towns(" / ".join(rows))):
        sign = Sign(ROAD, "", {"Leads to": ", ".join(p.name for p in towns)}, [(f"{towns[0].name} on a map", on_map(towns[0].full))])
    if sign is not None and (sign.rows.keys() & {"Exit", "Leads to"} or on_road_sign):
        sign.text = ", ".join(rows)[:70]
        return sign
    return None


_SMALL = re.compile(r"(?<=\s)(Des|De|Du|La|Le|Les|Del|Della|Di|Da|Do|Dos|Das|El|Los|Las|Van|Von|Der|Den|Of|The|And|Y|E)(?=\s)")


def named(text: str) -> str:
    """A name as one writes it: a plaque has it in capitals."""
    return _SMALL.sub(lambda m: m[1].lower(), text.title()) if text.isupper() else text


def plate_said(text: str, around: str = "") -> str:
    """In one sentence what a number plate tells, or nothing."""
    rows = plate(text, around).rows
    land, year = rows.get("Registered in", "").split(",")[0], rows.get("First registered", "")
    if not land and not year:
        return ""
    return f"The number plate{f' is from {_the(land)}' if land else ''}{' and' if land and year else ''}{f' says it was first registered in {year}' if year else ''}. Whose car it is stays private."


def said(read: list[Sign]) -> str:
    """In one sentence what the signs in a picture say, from top to bottom."""
    towns = list(dict.fromkeys(town for one in read if one.kind == ROAD for town in one.rows.get("Leads to", "").split(", ") if town))
    if towns:
        way = next((re.sub(r"\bMILE", "mile", re.sub(r"\bMILES\b", "miles", one.rows["Still to go"])) for one in read if one.rows.get("Still to go")), "")
        out = next((one.rows["Exit"] for one in read if one.rows.get("Leads to") and one.rows.get("Exit")), "")
        return f"{f'Exit {out}' if out else 'This way'} leads to {' and '.join(filter(None, [', '.join(towns[:3][:-1]), towns[:3][-1]]))}{f', {way} from here' if way else ''}."
    if out := next((one.rows["Exit"] for one in read if one.rows.get("Exit")), ""):
        return f"This is exit {out}."
    for kind, words in ((STREET, "The sign says {}. That is the name of the street."), (ROAD, "The sign says {}."), (BUILDING, "A sign says {}.")):
        one = next((s for s in read if s.kind == kind and (kind != BUILDING or {'It is a', 'Means'} & s.rows.keys())), None)       # lettering on a shirt, or who took the photo, is only shown
        if one is not None:
            means = one.rows.get("Means", "")
            return words.format(one.text.title() if one.text.isupper() and kind != ROAD else one.text) + (f" It means: {means[:1].lower()}{means[1:]}." if means else "")
    return ""


def straightened(picture: np.ndarray, spot: np.ndarray, grow: float = 0.75) -> Optional[np.ndarray]:
    """A board seen from the side, as from the front: its lettering climbs and grows towards one end, and its letters still stand upright.
    Turned level by its middle line alone, as for a reading, such letters lean and the ends are cut off. ``spot``: the points of the chart where the lettering stands, x and y."""
    import cv2
    if len(spot) < 8:
        return None
    left, right = float(spot[:, 0].min()), float(spot[:, 0].max())
    if right - left < 8:
        return None
    part = np.minimum(((spot[:, 0] - left) / (right - left) * 12).astype(int), 11)
    ends = [(left + (n + 0.5) * (right - left) / 12, spot[part == n, 1].min(), spot[part == n, 1].max()) for n in range(12) if (part == n).any()]
    if len(ends) < 3:
        return None
    x, over, under = np.array(ends).T
    top, bottom = np.polyfit(x, over, 1), np.polyfit(x, under, 1)
    tall = [float(np.polyval(bottom, at) - np.polyval(top, at)) for at in (left, right)]
    middle, wide = sum(tall) / 2, right - left
    if min(tall) < 3 or max(tall) > 4 * min(tall):
        return None
    room = grow * wide * middle / (wide + middle)           # the chart marks the middle of the letters: the strip is larger
    a, b = left - min(room, 0.6 * tall[0]), right + min(room, 0.6 * tall[1])         # no further beyond the low end, which would be drawn out the most
    near, far = (max(1.0, room * float(np.polyval(bottom, at) - np.polyval(top, at)) / middle) for at in (a, b))
    corners = np.array([[a, np.polyval(top, a) - near], [b, np.polyval(top, b) - far], [b, np.polyval(bottom, b) + far], [a, np.polyval(bottom, a) + near]], np.float32)
    high, long = max(8, round(max(tall) + 2 * max(near, far))), max(8, round(b - a))
    return cv2.warpPerspective(picture, cv2.getPerspectiveTransform(corners, np.array([[0, 0], [long, 0], [long, high], [0, high]], np.float32)), (long, high), borderMode=cv2.BORDER_REPLICATE)


def laid_out(column: np.ndarray, letters: int) -> np.ndarray:
    """Letters that stand below each other, side by side: a reader of lines reads them then."""
    import cv2
    tall, wide = column.shape[:2]
    side = max(8, round(max(wide, tall / letters)))
    return np.hstack([cv2.resize(column[round(n * tall / letters):max(round(n * tall / letters) + 1, round((n + 1) * tall / letters))], (side, side), interpolation=cv2.INTER_CUBIC) for n in range(letters)])


#: So sure must the second look be, and so much wider is a board drawn that is seen from the side: its letters stand close.
AGAIN, WIDER = 0.72, (1.5, 3.0)


def again(quick: Callable[[np.ndarray], tuple[str, float]], slow: Callable[[np.ndarray], tuple[str, float]], picture: np.ndarray, spot: np.ndarray) -> tuple[str, float]:
    """Lettering the level reading made nothing of: a column of letters is laid out as a line, and a board at the side of the street is turned to the front.
    ``quick`` and ``slow`` read one level strip. The quick reader says which way of laying it out is the right one, and the slow one reads that one alone:
    it takes a hundred times as long. ("", 0) when this gives nothing that is sure enough."""
    import cv2
    left, top, right, bottom = *spot.min(0), *spot.max(0)
    wide, tall = right - left, bottom - top
    ways: list[tuple[float, str, int, np.ndarray]] = []            # how sure, what it says, how many letters it has to have, and the strip
    if tall > 1.6 * wide:
        room = 0.75 * wide * tall / (wide + tall)
        column = picture[max(0, int(top - room)):int(bottom + room) + 1, max(0, int(left - room)):int(right + room) + 1]
        about = column.shape[0] / max(1, column.shape[1])
        for letters in sorted({max(2, round(about * much)) for much in (0.9, 1.15, 1.5)}):
            strip = laid_out(column, letters)
            text, score = quick(strip)
            ways.append((score - 0.3 * (len(text) != letters), text, letters, strip))
    elif (front := straightened(picture, spot)) is not None:
        for much in WIDER:
            strip = cv2.resize(front, (round(front.shape[1] * much), front.shape[0]), interpolation=cv2.INTER_CUBIC)
            text, score = quick(strip)
            ways.append((score, text, 0, strip))

    def fits(text: str, letters: int) -> bool:
        # As many letters as there are places, or it was cut in the wrong places. Only what is written in squares stands like that.
        return len(text) == letters and re.fullmatch(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+", text) is not None if letters else len(re.sub(r"\W", "", text)) > 1
    if not ways:
        return "", 0.0
    score, text, letters, strip = max(ways, key=lambda way: way[0])
    if score < 0.1:
        return "", 0.0                          # a railing, or the edge of a roof
    if score < AGAIN + 0.15 or not fits(text, letters):
        better, good = slow(strip)
        text, score = (better, good) if good > score or not fits(text, letters) else (text, score)
    return (text, score) if score >= AGAIN and fits(text, letters) else ("", 0.0)


def _the(land: str) -> str:
    return f"the {land}" if re.match(r"United|Netherlands|Czech|Philippines|Bahamas|Maldives|Dominican|Gambia|Comoros|Seychelles|Faroe|Cayman|Solomon|Marshall", land) else land
