"""What lettering out in the world is: a number plate, a road sign, the name of a street, a sign on a building.

A number plate tells where the car is registered and sometimes in which year. Whose car it is, it does not tell, and
that is never looked up. A road sign tells what it asks of a driver. A name on a building can be looked up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote_plus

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
_KIND = re.compile(r"\b(hotel|inn|hostel|caf[eé]|coffee|restaurant|pizz\w+|bar|pub|bakery|bank|pharmacy|apotheke|museum|theat(?:re|er)|cinema|library|school|university|college|hospital|church|cathedral|station|airport|market|supermarket|store|shop|books?|hall|gallery|clinic|tower|garage)\b", re.IGNORECASE)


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
    return [place for name in names if len(name) > 2 and (place := look_up(name.title() if name.isupper() else name)) is not None][:3]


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
