"""What is painted on an aircraft: its number, the number of a flight, the name of an airline.

A number is read small, and a reader takes an O for a nought. So it is held against the patterns the states use: "G-B0AC" can only be
G-BOAC, as there is no figure in a British one, while "RA-85O43" can only be RA-85043. A letter is changed only where the pattern
leaves no choice, and two at most. What fits no pattern is no number: she had rather say nothing.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any, Iterable, Optional, Sequence

#: The states' marks and what follows them: "L" a letter, "9" a figure.
_STATES: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(("G", "D", "F", "I"), ("LLLL",)),
    "C": ("FLLL", "GLLL", "ILLL"), "B": ("9999", "999L", "99LL", "LLL", "99999"), "M": ("LLLL",), "2": ("LLLL",),
    **dict.fromkeys(("EC", "EI", "EJ", "PH", "OO", "OY", "SE", "LN", "OH", "HB", "OE", "SP", "OK", "OM", "HA", "YR", "LZ", "SX", "TC", "4X", "A6", "A7", "9V", "9M", "VT", "VH", "ZK", "ZS", "ZU", "PK", "HS", "CS",
                     "CN", "TS", "ET", "5Y", "5B", "9H", "T7", "9A", "S5", "E7", "Z3", "3A", "YU", "TF", "ES", "YL", "LY", "LX", "ER", "EK", "4K", "4L", "4R", "5N", "5H", "9G", "9K", "9Y", "A4O", "AP", "OD",
                     "A2", "A5", "A8", "C2", "C3", "C5", "C6", "C9", "D4", "D6", "DQ", "E3", "EX", "EY", "EZ", "H4", "HH", "HV", "J2", "J3", "J5", "J6", "J7", "J8", "MT", "P2", "P4", "PJ", "PZ", "S9", "TJ", "TL",
                     "TN", "TR", "TT", "TY", "TZ", "V2", "V3", "V4", "V7", "VP", "VQ", "XT", "YA", "YI", "YJ", "YK", "YS", "ZA", "Z6", "3B", "3C", "3D", "3X", "4O", "4W", "5A", "5R", "5T", "5U", "5V", "5W", "6O", "6Y",
                     "7O", "7P", "7Q", "8R", "9J", "9L", "9Q", "9S", "9U", "9X",
                     "JY", "SU", "ST", "D2", "V5", "V8", "XA", "XB", "XC", "PP", "PR", "PS", "PT", "PU", "LV", "CC", "CP", "TG", "TI", "HI", "8P", "8Q", "S2", "S7", "XU", "XY", "ZP"), ("LLL",)),
    "HB": ("LLL", "9999"), "OE": ("LLL", "LLLL"), "D-": ("9999",), "SP": ("LLL", "LLLL"), "VN": ("A999",), "RP": ("C9999", "C999"), "RA": ("99999",), "UP": ("LL999",), "UK": ("99999",), "UR": ("LLL", "LLLL"), "EW": ("999LL",),
    "HZ": ("LLL", "LL99", "LLL9", "LL9"), "7T": ("LLL",), "EP": ("LLL",), "HK": ("9999", "9999L"), "HC": ("LLL",), "OB": ("9999", "9999L"), "YV": ("9999", "999L"), "A9C": ("LL", "LLL"), "9N": ("LLL",), "5X": ("LLL",), "6V": ("LLL",), "TU": ("LLL",), "CU": ("T9999",), "HP": ("9999LLL", "999LLL"), "HR": ("LLL",), "YN": ("LLL",),
}
#: These are painted without a dash.
_PLAIN = {"JA": ("999L", "99LL", "9999"), "HL": ("9999",), "N": ("999", "9999", "99999", "9L", "99L", "999L", "9999L", "9LL", "99LL", "999LL")}
_LANDS = {"N": "the United States", "G": "the United Kingdom", "D": "Germany", "F": "France", "I": "Italy", "C": "Canada", "JA": "Japan", "HL": "South Korea", "PH": "the Netherlands", "EC": "Spain", "EI": "Ireland", "EJ": "Ireland",
          "OO": "Belgium", "OY": "Denmark", "SE": "Sweden", "LN": "Norway", "OH": "Finland", "HB": "Switzerland", "OE": "Austria", "SP": "Poland", "OK": "Czechia", "OM": "Slovakia", "HA": "Hungary", "YR": "Romania", "LZ": "Bulgaria",
          "SX": "Greece", "TC": "Turkey", "4X": "Israel", "A6": "the United Arab Emirates", "A7": "Qatar", "9V": "Singapore", "9M": "Malaysia", "VT": "India", "VH": "Australia", "ZK": "New Zealand", "ZS": "South Africa", "PK": "Indonesia",
          "HS": "Thailand", "CS": "Portugal", "CN": "Morocco", "TS": "Tunisia", "ET": "Ethiopia", "5Y": "Kenya", "5B": "Cyprus", "9H": "Malta", "T7": "San Marino", "9A": "Croatia", "S5": "Slovenia", "YU": "Serbia", "TF": "Iceland",
          "ES": "Estonia", "YL": "Latvia", "LY": "Lithuania", "LX": "Luxembourg", "UR": "Ukraine", "RA": "Russia", "SU": "Egypt", "HZ": "Saudi Arabia", "PP": "Brazil", "PR": "Brazil", "PS": "Brazil", "PT": "Brazil", "PU": "Brazil",
          "LV": "Argentina", "CC": "Chile", "HK": "Colombia", "XA": "Mexico", "XB": "Mexico", "XC": "Mexico", "RP": "the Philippines", "VN": "Vietnam",
          "9N": "Nepal", "4K": "Azerbaijan", "4L": "Georgia", "4R": "Sri Lanka", "5N": "Nigeria", "5H": "Tanzania", "9G": "Ghana", "9K": "Kuwait", "9Y": "Trinidad and Tobago", "A4O": "Oman", "AP": "Pakistan", "OD": "Lebanon",
          "JY": "Jordan", "ST": "Sudan", "D2": "Angola", "V5": "Namibia", "V8": "Brunei", "CP": "Bolivia", "TG": "Guatemala", "TI": "Costa Rica", "HI": "the Dominican Republic", "8P": "Barbados", "8Q": "the Maldives",
          "S2": "Bangladesh", "S7": "the Seychelles", "XU": "Cambodia", "XY": "Myanmar", "ZP": "Paraguay", "ZU": "South Africa", "ER": "Moldova", "EK": "Armenia", "E7": "Bosnia and Herzegovina", "Z3": "North Macedonia",
          "3A": "Monaco", "UP": "Kazakhstan", "UK": "Uzbekistan", "EW": "Belarus", "7T": "Algeria", "EP": "Iran", "HC": "Ecuador", "OB": "Peru", "YV": "Venezuela", "A9C": "Bahrain", "5X": "Uganda", "6V": "Senegal", "TU": "Ivory Coast",
          "A2": "Botswana", "A5": "Bhutan", "A8": "Liberia", "C2": "Nauru", "C3": "Andorra", "C5": "the Gambia", "C6": "the Bahamas", "C9": "Mozambique", "CU": "Cuba", "D4": "Cape Verde", "D6": "the Comoros", "DQ": "Fiji",
          "E3": "Eritrea", "EX": "Kyrgyzstan", "EY": "Tajikistan", "EZ": "Turkmenistan", "H4": "the Solomon Islands", "HH": "Haiti", "HP": "Panama", "HR": "Honduras", "HV": "the Vatican", "J2": "Djibouti", "J3": "Grenada",
          "J5": "Guinea-Bissau", "J6": "Saint Lucia", "J7": "Dominica", "J8": "Saint Vincent and the Grenadines", "M": "the Isle of Man", "2": "Guernsey", "MT": "Mongolia", "P2": "Papua New Guinea", "P4": "Aruba", "PJ": "the Dutch Caribbean",
          "PZ": "Suriname", "S9": "São Tomé and Príncipe", "TJ": "Cameroon", "TL": "the Central African Republic", "TN": "the Republic of the Congo", "TR": "Gabon", "TT": "Chad", "TY": "Benin", "TZ": "Mali", "V2": "Antigua and Barbuda",
          "V3": "Belize", "V4": "Saint Kitts and Nevis", "V7": "the Marshall Islands", "VP": "a British overseas territory", "VQ": "a British overseas territory", "XT": "Burkina Faso", "YA": "Afghanistan", "YI": "Iraq", "YJ": "Vanuatu",
          "YK": "Syria", "YN": "Nicaragua", "YS": "El Salvador", "ZA": "Albania", "Z6": "Kosovo", "3B": "Mauritius", "3C": "Equatorial Guinea", "3D": "Eswatini", "3X": "Guinea", "4O": "Montenegro", "4W": "Timor-Leste", "5A": "Libya",
          "5R": "Madagascar", "5T": "Mauritania", "5U": "Niger", "5V": "Togo", "5W": "Samoa", "6O": "Somalia", "6Y": "Jamaica", "7O": "Yemen", "7P": "Lesotho", "7Q": "Malawi", "8R": "Guyana", "9J": "Zambia", "9L": "Sierra Leone",
          "9Q": "the Democratic Republic of the Congo", "9S": "the Democratic Republic of the Congo", "9U": "Burundi", "9X": "Rwanda"}
#: The first letter after these marks tells more than the marks do.
_PARTS = {"VP-A": "Anguilla", "VP-B": "Bermuda", "VQ-B": "Bermuda", "VP-C": "the Cayman Islands", "VP-F": "the Falkland Islands", "VP-G": "Gibraltar", "VP-L": "the British Virgin Islands", "VP-M": "Montserrat",
          "VQ-H": "Saint Helena", "VQ-T": "the Turks and Caicos Islands", "B-H": "Hong Kong", "B-K": "Hong Kong", "B-L": "Hong Kong", "B-M": "Macau"}
_FIGURE = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "T": "7", "Z": "2", "S": "5", "G": "6", "B": "8", "A": "4"}
_LETTER = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G", "4": "A"}
_DASH = re.compile(r"[‐-―−_~·•.:=]")
MOST_CHANGED = 2
#: Of the ways a number is read, the best must be this sure. On photos of 13 aircraft with a number that can be read, shown 1600, 800, 640 and
#: 400 pixels wide, this gave 11, 10, 8 and 2 right numbers and no wrong one. At 0.8 there were two wrong ones, one letter off each.
READ_WELL = 0.92

#: Airlines by the name on the side of their planes, with the two letters of their flights.
AIRLINES = {
    "Aer Lingus": "EI", "Aeroflot": "SU", "Aegean": "A3", "Aeroméxico": "AM", "Air Arabia": "G9", "Air Algérie": "AH", "Air Canada": "AC", "Air China": "CA", "Air Europa": "UX", "Air France": "AF", "Air India": "AI", "Air Malta": "KM",
    "Air New Zealand": "NZ", "Air Serbia": "JU", "Air Transat": "TS", "airBaltic": "BT", "AirAsia": "AK", "Alaska": "AS", "Alitalia": "AZ", "Allegiant": "G4", "American": "AA", "American Airlines": "AA", "ANA": "NH", "Asiana": "OZ",
    "Austrian": "OS", "Avianca": "AV", "Azul": "AD", "British Airways": "BA", "Brussels Airlines": "SN", "Buddha Air": "U4", "Tara Air": "TB", "Yeti Airlines": "YT", "Cathay Pacific": "CX", "Cebu Pacific": "5J", "China Airlines": "CI", "China Eastern": "MU", "China Southern": "CZ", "Condor": "DE",
    "Copa": "CM", "Croatia Airlines": "OU", "Delta": "DL", "easyJet": "U2", "Edelweiss": "WK", "EgyptAir": "MS", "El Al": "LY", "Emirates": "EK", "Ethiopian": "ET", "Etihad": "EY", "Eurowings": "EW", "EVA Air": "BR", "FedEx": "FX",
    "Finnair": "AY", "Frontier": "F9", "Garuda Indonesia": "GA", "Gulf Air": "GF", "Hainan Airlines": "HU", "Hawaiian": "HA", "Iberia": "IB", "Icelandair": "FI", "IndiGo": "6E", "ITA Airways": "AZ", "Japan Airlines": "JL", "JetBlue": "B6",
    "Jet2": "LS", "Jetstar": "JQ", "Kenya Airways": "KQ", "KLM": "KL", "Korean Air": "KE", "Kuwait Airways": "KU", "LATAM": "LA", "LOT": "LO", "Lufthansa": "LH", "Luxair": "LG", "Malaysia": "MH", "Norwegian": "DY", "Oman Air": "WY",
    "Pegasus": "PC", "Philippine Airlines": "PR", "Qantas": "QF", "Qatar": "QR", "Qatar Airways": "QR", "Royal Air Maroc": "AT", "Royal Jordanian": "RJ", "Ryanair": "FR", "S7": "S7", "SAS": "SK", "Saudia": "SV", "Scandinavian": "SK",
    "Singapore Airlines": "SQ", "South African": "SA", "Southwest": "WN", "Spirit": "NK", "SriLankan": "UL", "SunExpress": "XQ", "Swiss": "LX", "TAP Air Portugal": "TP", "TAP Portugal": "TP", "TAROM": "RO", "Thai": "TG", "Transavia": "HV",
    "TUI": "BY", "Tunisair": "TU", "Turkish Airlines": "TK", "Ukraine International": "PS", "United": "UA", "UPS": "5X", "Vietnam Airlines": "VN", "Virgin Atlantic": "VS", "Virgin Australia": "VA", "Volotea": "V7", "Vueling": "VY",
    "WestJet": "WS", "Wizz Air": "W6", "Xiamen Air": "MF",
}
#: Without Aegean's A3: an Airbus says A320 on its side.
_FLIGHT = re.compile(rf"\b({'|'.join(sorted(set(AIRLINES.values()) - {'A3'}))}) ?([1-9]\d{{1,3}})\b")


def _fit(said: str, pattern: str) -> Optional[tuple[str, int]]:
    """The reading as this pattern has it, and how many of its signs had to be changed for that."""
    if len(said) != len(pattern):
        return None
    out, changed = "", 0
    for sign, wanted in zip(said, pattern):
        right = sign if sign == wanted or wanted == "L" and sign.isalpha() or wanted == "9" and sign.isdigit() else None
        if right is None:
            right = _FIGURE.get(sign) if wanted == "9" else _LETTER.get(sign) if wanted == "L" or sign == {"F": "", "G": "6", "I": "1", "C": "", "A": "4"}.get(wanted) else None
            changed += 1
        if right is None:
            return None
        out += right
    return out, changed


def _candidates(text: str) -> Iterable[str]:
    words = _DASH.sub("-", text.upper()).replace("—", "-").split()
    for size in (1, 2, 3):
        for at in range(len(words) - size + 1):
            yield re.sub(r"[^A-Z0-9-]", "", "".join(words[at:at + size]))


def number(text: str) -> str:
    """The aircraft's number in a piece of lettering, as it is registered: "PH-BXA". "" when there is none."""
    best: Optional[tuple[int, int, str]] = None
    for said in _candidates(text):
        if not 4 <= len(said.replace("-", "")) <= 8:
            continue
        for fits in _readings(said):
            if best is None or (*fits[:2], -len(fits[2])) < (*best[:2], -len(best[2])):       # "N 123 AB" is all of it, and not N123
                best = fits
    return best[2] if best else ""


def _readings(said: str) -> Iterable[tuple[int, int, str]]:
    """(how many signs were changed, whether a dash is missing, the number)."""
    flat = said.replace("-", "")
    if said.count("-") == 1:
        mark, rest = said.split("-")
        for state, patterns in _STATES.items():
            state = state.strip("-")
            swapped = 0 if mark == state else 1 if len(mark) == len(state) and all(a == b or _LETTER.get(a) == b or _FIGURE.get(a) == b for a, b in zip(mark, state)) else None
            if swapped is None:
                continue
            for pattern in patterns:
                if (fit := _fit(rest, pattern)) and swapped + fit[1] <= MOST_CHANGED:
                    yield swapped + fit[1], 0, f"{state}-{fit[0]}"
    for state, patterns in _PLAIN.items():
        if not flat.startswith(state) or "-" in said.strip("-"):
            continue
        rest = flat[len(state):]
        for pattern in patterns:
            fit = _fit(rest, pattern)
            # "NOSE" and "NIKE" are words: enough of the figures must have been read as figures, and N0123 there is none.
            if fit and fit[1] <= 1 and sum(sign.isdigit() for sign in rest) >= 2 and fit[0][0] != "0" and not (state == "N" and re.search(r"[IO]", fit[0])):
                yield fit[1], 0, state + fit[0]
    # A lost dash is not filled in: "DELTA" is no D-ELTA, and a bank's "HSBC T" no HS-BCT. A Russian number is all figures.
    if re.fullmatch(r"RA\d{5}", flat):
        yield 0, 1, f"RA-{flat[2:]}"


def one_misread(a: str, b: str) -> bool:
    """Whether two numbers differ in one sign of the state's mark only: 5N-AIY and 9N-AIY, in one video, are one aircraft."""
    if "-" not in a or "-" not in b:
        return False
    (mark, rest), (other, same) = a.split("-", 1), b.split("-", 1)
    return rest == same and len(mark) == len(other) and sum(x != y for x, y in zip(mark, other)) == 1


def piece_of(text: str, number: str) -> bool:
    """Whether a "sign" is an aircraft's known number read badly: "AIY-NG" and "ON-AIY" for 9N-AIY."""
    said, (mark, _, rest) = re.sub(r"[^A-Z0-9]", "", text.upper()), number.partition("-")
    return len(rest) >= 3 and rest in said and len(said) <= len(mark) + len(rest)


def may_be(text: str) -> bool:
    """Whether this looks like an aircraft's number, read right or not: "9N-AIY", and also "GN-AIV" and the "AIN-N6" of one that
    stands on its head under a wing. Where aircraft are about, that is no sign."""
    said = _DASH.sub("-", text.strip().replace("一", "-"))
    return bool(re.fullmatch(r"[A-Z0-9]{0,3}-[A-Z0-9]{2,5}", said)) and len(said) >= 4


def alone(text: str) -> str:
    """What looks like an aircraft's number, without the edge of a door behind it or a gap at the dash: "9N-AIY L" is 9N-AIY.
    "" when this is something else."""
    said = re.sub(r"\s*([-–—])\s*", r"\1", " ".join(text.replace("一", "-").split()))
    said = re.sub(r"^[A-Z0-9|] | [A-Z0-9|]$", "", said) if len(said.split()) > 1 else said
    return _DASH.sub("-", said) if may_be(said) else ""


def agreed(readings: Iterable[tuple[str, int, float]]) -> str:
    """The number several hazy readings of one aircraft have between them: each with how often and how well it was read.
    "9N-AFXE", "ON-AFXE" and "BN-AFXE" are 9N-AFX with the edge of a door behind it. What stands after the dash must have been read
    alike three times, and the state's marks plainly at least once. Two numbers with as much for them: then it is not known."""
    votes: Counter = Counter()
    plainly: set[str] = set()
    for text, times, good in readings:
        said = re.sub(r"[^A-Z0-9-]", "", _DASH.sub("-", text.upper()))
        if said.count("-") != 1 or good < 0.7:
            continue
        mark, rest = said.split("-")
        for state_, patterns in _STATES.items():
            name = state_.strip("-")
            if len(mark) != len(name) or len(name) < 2 or sum(a != b for a, b in zip(mark, name)) > 1 or len({len(p) for p in patterns}) > 1:
                continue
            for pattern in patterns:
                fit = _fit(rest[:len(pattern)], pattern) if 0 <= len(rest) - len(pattern) <= 1 else None
                if fit is not None and fit[1] == 0:
                    votes[f"{name}-{fit[0]}"] += times
                    if mark == name and good >= 0.85:
                        plainly.add(f"{name}-{fit[0]}")
    known = [(number_, many) for number_, many in votes.most_common() if number_ in plainly]
    if not known or known[0][1] < 3 or len(known) > 1 and known[1][1] * 2 > known[0][1]:
        return ""
    return known[0][0]


def state(number_: str) -> str:
    """The state an aircraft is registered in, by the marks its number begins with. Needs no net. B is China or Taiwan, and where
    no letter tells Hong Kong or Macau, that is left open."""
    if re.fullmatch(r"B-\d{5}", number_):
        return "Taiwan"
    if part := _PARTS.get(number_[:4] if number_[:2] in ("VP", "VQ") else number_[:3]):
        return part
    marks = number_.split("-")[0] if "-" in number_ else re.match(r"N(?=\d)|JA|HL|", number_)[0]
    return _LANDS.get(marks, "")


def flight(text: str) -> str:
    """The number of an airline's flight: "KL 1234"."""
    found = _FLIGHT.search(" ".join(text.upper().split()))
    return f"{found[1]}{found[2]}" if found else ""


@lru_cache(maxsize=4000)
def airline(text: str) -> str:
    """The airline whose name this is, also where a letter of it was read wrong or it runs on: "QANTA5", "Lufthansa Cargo"."""
    plain = lambda name: re.sub(r"[^a-z0-9]", "", name.lower().replace("é", "e"))      # noqa: E731
    said = plain(text)
    if len(said) < 3:
        return ""
    best, close = "", 0.0
    for name in AIRLINES:
        known = plain(name)
        if said == known:
            return name
        if len(known) >= 6:                     # a short name is easily a part of something else
            share = 1.0 if known in said and len(known) >= 0.45 * len(said) else SequenceMatcher(None, said, known, autojunk=False).ratio()
            if share > max(close, 0.83):
                best, close = name, share
    return best


#: An airline by how such names are made: "Somewhere Airlines", "Some Air", "Air Somewhere". A firm that says "Aviation" may fly one person.
_MADE = re.compile(r"(?<![\w'’-])((?:[A-Z][\w'’&-]*\s+){1,2}?)((?i:air ?lines?|airways|air))\b(?!\s+(?i:force|show|base|traffic|port|field|mail|race|ambulance|control|conditioning|crash|rescue|cadets|museum|india|canada|france|maroc))")
_AIR = re.compile(r"\b(?i:air)\s+([A-Z][\w'’-]{2,})")
_NO_AIRLINE = frozenset("""open fresh hot cold clean mid thin the on by in at of and a an nike max free night big private general military naval royal low from to into for with my our your his her this that flying landing takeoff take-off
    off approach show force base traffic port field mail race racing ambulance control conditioning crash rescue cadets museum sea land disaster raid strike quality pressure bag fryer bnb jordan max zoom day new old best
    airport international terminal domestic""".split())
#: These are words or places too: in running text they are an airline only with "Airlines" after them.
_ORDINARY = frozenset({"Aegean", "Alaska", "Allegiant", "American", "ANA", "Azul", "Condor", "Copa", "Delta", "Frontier", "Hawaiian", "LOT", "Malaysia", "Norwegian", "Pegasus", "Qatar", "S7", "SAS", "Scandinavian", "South African", "Southwest",
                       "Spirit", "Swiss", "Thai", "TUI", "United", "UPS", "Austrian", "Ethiopian", "Iberia", "Emirates", "Saudia", "Edelweiss", "IndiGo", "LATAM"})


def airlines_in(text: str) -> list[str]:
    """The airlines that running text names, such as a caption or a page's title, in the order they stand there. The type of an aircraft is
    taken out first: in "Boeing 737 Some Air" the airline is Some Air."""
    return list(_airlines_in(text))


@lru_cache(maxsize=4000)
def _airlines_in(text: str) -> tuple[str, ...]:
    from .skies import without_type
    found: list[tuple[int, int, str]] = []             # where it stands, whether it is one of those known by name, the name
    whole = without_type(text)
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", whole)          # a reader runs them together: "SomeAir"
    for name in AIRLINES:
        if name not in _ORDINARY and (at := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", whole, re.IGNORECASE)):
            found.append((at.start(), 0, name))
    for m in _MADE.finditer(spaced):
        words = m[1].split()
        while words and words[0].lower() in _NO_AIRLINE:
            words.pop(0)
        if words and not any(word.lower() in _NO_AIRLINE or any(sign.isdigit() for sign in word) for word in words):
            name = " ".join([*words, m[2]])
            found.append((m.start(), 1, name.title() if name.isupper() and len(words[0]) > 3 else name))
    for m in _AIR.finditer(spaced):
        before = re.search(r"([\w'’-]+)\s*$", spaced[:m.start()])
        if m[1].lower() not in _NO_AIRLINE and not (before and before[1].lower() in {"open", "hot", "fresh", "on", "the", "clean"}) and not re.fullmatch(r"(?i)air|airlines?|airways", m[1]):
            found.append((m.start(), 1, f"Air {m[1].title() if m[1].isupper() else m[1]}"))
    out: list[str] = []
    for _, _, name in sorted(found, key=lambda one: (one[0], one[1], -len(one[2]))):
        if not any(same_airline(name, other) or name.lower() in other.lower() for other in out):
            out.append(name)
    return tuple(out)


def same_airline(a: str, b: str) -> bool:
    """Whether two names are of one airline: "Delta" and "Delta Air Lines", "QANTAS" and "Qantas Airways Ltd"."""
    def core(name: str) -> str:
        said = re.sub(r"\([^)]*\)", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower().replace("é", "e"))
        words = [word for word in re.findall(r"[a-z0-9]+", said) if word not in ("the", "ltd", "limited", "inc", "plc", "pvt", "co", "sa", "ag", "gmbh", "corp", "airlines", "airline", "airways", "airway", "lines", "line", "air")]
        return "".join(words)
    return bool(core(a)) and core(a) == core(b)


@dataclass
class Painted:
    """What was read on one aircraft."""

    number: str = ""
    flight: str = ""
    airline: str = ""
    strip: Any = None                   # the piece of its best view the number stands on


def read(nets: Any, views: Sequence[Any], sharpener: bool = False) -> Painted:
    """What is painted on an aircraft, from its best views, blue-green-red. What may be its number is cut out and read again in several
    ways, larger and clearer, and is believed when most of those that make a number of it make the same one."""
    from .clearing import _contrast, _large, _unblur
    from .nets import _cut
    out, votes, best, firm = Painted(), Counter(), {}, Counter()
    for view in views:
        for piece in nets.writing(view, 0.4, longest=1600):
            out.airline = out.airline or (airline(piece.text) or next(iter(airlines_in(piece.text)), "") if piece.score >= 0.75 else "")
            out.flight = out.flight or (flight(piece.text) if piece.score >= 0.9 else "")
            said = re.sub(r"[^A-Z0-9-]", "", _DASH.sub("-", piece.text.upper()))
            if not (number(piece.text) or 4 <= len(said) <= 9 and re.search(r"\w-\w", said)):
                continue
            strip = _cut(view, piece.middle, (piece.size[0] * 1.06, piece.size[1] * 1.1), piece.tilt)
            if min(strip.shape[:2]) < 5:
                continue
            ways = [lambda s: s, _large, lambda s: _contrast(_large(s)), lambda s: _unblur(_large(s), 2.0), *([nets.sharpen] if sharpener else [])]
            for text, score in [(piece.text, piece.score), *(nets.line(way(strip), turned=False) for way in ways)]:
                found = number(text)
                if found and score >= 0.5:
                    votes[found] += score
                    firm[found] += 1
                    if score > best.get(found, (0.0, None))[0]:
                        best[found] = score, strip
    if votes:
        first, weight = votes.most_common(1)[0]
        if firm[first] >= 3 and best[first][0] >= READ_WELL and weight >= 0.75 * sum(votes.values()):
            out.number, out.strip = first, best[first][1]
    return out
