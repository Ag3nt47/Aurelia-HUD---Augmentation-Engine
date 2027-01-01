"""Where aircraft are now, from open networks of volunteers' receivers.

Asked one after the other until one knows: adsb.lol, adsb.fi, airplanes.live and OpenSky. All of them are free, need
no key, and hear what each aircraft calls out about itself.

What is told depends on whose it is. Airlines, air forces, police, rescue: everything, also where it is stationed and
where it was last seen. One that belongs to a person is named by its type and not followed. Neither is one that some
company holds, as that is how most people own a jet, nor one whose owner asked the American authority to be left out
(LADD, PIA). On a map of all that flies, these are dots without a name.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Optional
from urllib.parse import quote

from .places import Place, _airports, distance_km, heading, nearest

LEFT_OUT = 4 | 8            # privacy address, and the list of those who asked not to be shown
MILITARY = 1
AIRLINE = re.compile(r"[A-Z]{3}\d[A-Z0-9]{0,4}")
FLIGHT = re.compile(r"\b([A-Z]{3}|[A-Z]\d|\d[A-Z]|[A-Z]{2}) ?(\d{1,4}[A-Z]{0,2})\b")

_LOL, _FI, _LIVE = "https://api.adsb.lol/v2", "https://opendata.adsb.fi/api/v2", "https://api.airplanes.live/v2"
_WAYS = {
    "reg": (("adsb.lol", _LOL + "/reg/{0}"), ("adsb.fi", _FI + "/registration/{0}"), ("airplanes.live", _LIVE + "/reg/{0}")),
    "hex": (("adsb.lol", _LOL + "/hex/{0}"), ("adsb.fi", _FI + "/hex/{0}"), ("airplanes.live", _LIVE + "/hex/{0}")),
    "call": (("adsb.lol", _LOL + "/callsign/{0}"), ("adsb.fi", _FI + "/callsign/{0}"), ("airplanes.live", _LIVE + "/callsign/{0}")),
    "type": (("adsb.lol", _LOL + "/type/{0}"), ("airplanes.live", _LIVE + "/type/{0}")),
    "near": (("adsb.lol", _LOL + "/point/{0}/{1}/{2}"), ("adsb.fi", _FI + "/lat/{0}/lon/{1}/dist/{2}"), ("airplanes.live", _LIVE + "/point/{0}/{1}/{2}")),
}
#: The designators that aircraft call out, by how their type is named. The first that fits is taken.
_TYPES = tuple((re.compile(pattern, re.IGNORECASE), codes.split()) for pattern, codes in (
    (r"747-?8|747.8", "B748"), (r"\b747", "B744 B748"), (r"\b737.?max", "B38M B39M"), (r"\b737", "B738 B739 B737"), (r"\b757", "B752 B753"), (r"\b767", "B763 B764"), (r"\b777", "B77W B772"), (r"\b787|dreamliner", "B788 B789 B78X"), (r"\b717", "B712"), (r"\b727", "B722"),
    (r"\ba380", "A388"), (r"\ba350", "A359 A35K"), (r"\ba340", "A343 A346"), (r"\ba330", "A333 A332 A339"), (r"\ba321", "A321 A21N"), (r"\ba320", "A320 A20N"), (r"\ba319", "A319"), (r"\ba318", "A318"), (r"\ba310", "A310"), (r"\ba300", "A306"), (r"\ba220|bombardier cs", "BCS3 BCS1"), (r"beluga", "A3ST A337"),
    (r"embraer.{0,8}19[05]|\be19[05]", "E190 E195"), (r"embraer.{0,8}17[05]|\be17[05]", "E75L E170"), (r"\bcrj", "CRJ9 CRJ7"), (r"dash.?8|q400", "DH8D"), (r"\batr.?(42|72)", "AT76 AT75"), (r"\bmd.?11", "MD11"), (r"\bmd.?8\d", "MD83 MD82"), (r"\bdc.?3\b|\bc-47", "DC3"), (r"fokker 100", "F100"),
    (r"c-17|globemaster", "C17"), (r"c-130|hercules", "C130 C30J"), (r"c-5\b|galaxy", "C5M"), (r"a400m", "A400"), (r"kc-135|stratotanker", "K35R"), (r"kc-46|pegasus", "K46"), (r"p-8\b|poseidon", "P8"), (r"\bv-22|osprey", "V22"), (r"\bb-52|stratofortress", "B52"),
    (r"\bf-16|fighting falcon", "F16"), (r"\bf-15", "F15"), (r"\bf/?a?-18|hornet", "F18S F18"), (r"\bf-35|lightning ii", "F35"), (r"\bf-22|raptor", "F22"), (r"eurofighter|typhoon", "EUFI"), (r"rafale", "RFAL"), (r"\ba-10|thunderbolt ii|warthog", "A10"), (r"gripen", "SB39"),
    (r"black ?hawk|\buh-60|seahawk", "H60 S70"), (r"apache|ah-64", "H64"), (r"chinook|ch-47", "H47"), (r"\bh145|ec ?145|bk ?117", "EC45 B145"), (r"\bh135|ec ?135", "EC35"), (r"\bh125|as ?350|ecureuil|écureuil", "AS50"), (r"\bh160", "H160"), (r"aw ?139", "A139"), (r"aw ?109|a109", "A109"),
    (r"bell 407", "B407"), (r"bell 412", "B412"), (r"bell 429", "B429"), (r"bell 206|jetranger", "B06"), (r"robinson r44|\br44", "R44"), (r"robinson r22|\br22", "R22"), (r"robinson r66|\br66", "R66"), (r"sikorsky s-?76", "S76"), (r"sikorsky s-?92", "S92"), (r"super puma", "AS32"),
    (r"cessna.{0,10}(172|skyhawk)", "C172"), (r"cessna.{0,10}(182|skylane)", "C182"), (r"cessna.{0,10}152", "C152"), (r"cessna.{0,10}150", "C150"), (r"cessna.{0,10}208|caravan", "C208"), (r"cirrus.{0,6}sr2", "SR22 SR20"), (r"piper.{0,14}(cherokee|pa-28|archer|warrior)", "P28A"), (r"king ?air", "BE20 B350"), (r"pilatus.{0,6}pc-?12", "PC12"), (r"pilatus.{0,6}pc-?24", "PC24"), (r"diamond da40", "DA40"),
    (r"twin ?otter|dhc-?6", "DHC6"), (r"(?:do(?:rn|m)ier(?: ?do)?|\bdo)[ -]?228", "D228"), (r"(?:do(?:rn|m)ier(?: ?do)?|\bdo)[ -]?328", "D328 J328"), (r"(?:let|\bl)[ -]?410|turbolet", "L410"), (r"pc-?6\b|turbo[ -]?porter", "PC6T"), (r"beech(?:craft)? 1900", "B190"),
    (r"jetstream (?:31|32)", "JS31 JS32"), (r"jetstream 41", "JS41"), (r"saab[ -]?340", "SF34"), (r"saab[ -]?2000", "SB20"), (r"(?:britten.norman )?islander|\bbn-?2", "BN2P"), (r"trislander", "TRIS"), (r"dhc-?2|\bbeaver", "DHC2"), (r"dhc-?3\b", "DHC3"),
    (r"dhc-?7|dash.?7", "DHC7"), (r"antonov.{0,6}2[46]\b|\ban-?2[46]\b", "AN24 AN26"), (r"ilyushin.{0,6}76|\bil-?76", "IL76"), (r"casa.{0,4}212|\bc-?212", "C212"), (r"c-?295", "C295"), (r"embraer.{0,8}1[34][05]|\berj.?1[34][05]", "E135 E145"), (r"embraer.{0,8}120|brasilia", "E120"),
    (r"gulfstream.{0,6}(g?650|vi)", "GLF6"), (r"gulfstream.{0,6}(g?550|v\b)", "GLF5"), (r"citation", "C56X C680 C525"), (r"learjet", "LJ45 LJ60"), (r"antonov.{0,6}124", "A124"), (r"antonov.{0,6}(2|an-2)\b", "AN2"),
))


@dataclass
class Aloft:
    """One aircraft, as it was heard a moment ago."""

    hex: str = ""
    call: str = ""
    number: str = ""
    kind: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    feet: Optional[float] = None
    kmh: float = 0.0
    way: Optional[float] = None         # degrees, 0 is north
    climb: float = 0.0                  # feet a minute
    ground: bool = False
    flags: int = 0
    ago: float = 0.0                    # seconds
    who: str = ""                       # who heard it

    @property
    def shown(self) -> bool:
        return not self.flags & LEFT_OUT

    @property
    def public(self) -> bool:
        """An airline's or a state's: these may be told one by one."""
        return self.shown and bool(self.flags & MILITARY or AIRLINE.fullmatch(self.call))


#: What the most common ones are called. The trackers give a type by its code.
CALLED = {"A20N": "Airbus A320neo", "A21N": "Airbus A321neo", "BCS1": "Airbus A220", "BCS3": "Airbus A220", "A332": "Airbus A330", "A333": "Airbus A330", "A339": "Airbus A330neo", "A359": "Airbus A350",
          "A35K": "Airbus A350", "A388": "Airbus A380", "B38M": "Boeing 737 MAX 8", "B39M": "Boeing 737 MAX 9", "B77W": "Boeing 777", "B77L": "Boeing 777", "B772": "Boeing 777", "B744": "Boeing 747", "B748": "Boeing 747",
          "B752": "Boeing 757", "B763": "Boeing 767", "B788": "Boeing 787", "B789": "Boeing 787", "B78X": "Boeing 787", "AT76": "ATR 72", "DH8D": "Dash 8", "EC45": "Airbus helicopter", "C172": "Cessna 172", "DHC6": "Twin Otter", "D228": "Dornier 228",
          "D328": "Dornier 328", "L410": "Let L-410", "PC6T": "Pilatus Porter", "B190": "Beechcraft 1900", "JS41": "Jetstream 41", "SF34": "Saab 340", "AT75": "ATR 72", "AT72": "ATR 72", "AT43": "ATR 42", "AT45": "ATR 42", "AT46": "ATR 42",
          "AS50": "Airbus AS350", "C208": "Cessna Caravan"}


def called(code: str) -> str:
    """ "B738" is a Boeing 737-800."""
    if code in CALLED:
        return CALLED[code]
    if m := re.fullmatch(r"B73(\d)", code):
        return f"Boeing 737-{m[1]}00"
    if m := re.fullmatch(r"A3(18|19|20|21)", code):
        return f"Airbus A3{m[1]}"
    return f"Embraer {code[1:]}" if re.fullmatch(r"E1[79]\d", code) else code


def designators(name: str) -> list[str]:
    return list(_designators(name))


@lru_cache(maxsize=4000)
def _designators(name: str) -> tuple[str, ...]:
    return next((tuple(codes) for pattern, codes in _TYPES if pattern.search(name)), ())


def without_type(text: str) -> str:
    """Running text with the names of aircraft types taken out: "Boeing 737-800 Some Air" leaves " | Some Air"."""
    for pattern, _ in _TYPES:
        text = pattern.sub(" | ", text)
    return re.sub(r"\b(?:Airbus|Boeing|Embraer|Bombardier|Do(?:rn|m)ier|ATR|Cessna|Antonov|Pilatus|Britten.Norman|De Havilland|Beechcraft|Learjet|Gulfstream|McDonnell Douglas)\b", " | ", text, flags=re.IGNORECASE)


@dataclass
class Last:
    """Where an aircraft was heard last, of one that is not heard now."""

    at: float                           # seconds since 1970
    lat: Optional[float] = None
    lon: Optional[float] = None
    ground: bool = False
    port: str = ""                      # the airport it is thought to have landed at
    who: str = ""

    def words(self, now: Optional[float] = None) -> str:
        where_ = self.port
        if not where_ and self.lat is not None and self.lon is not None:
            here, town = Place("here", lat=self.lat, lon=self.lon), nearest(self.lat, self.lon)
            port = port_at(self.lat, self.lon) if self.ground else None
            km = distance_km(here, town) if town is not None else 0.0
            where_ = port.name if port is not None else "" if town is None else town.name if km < 12 else f"{km:,.0f} km {heading(town, here)} of {town.name}"
        return f"last heard {ago((time.time() if now is None else now) - self.at)}" + (f", at {where_}" if where_ and (self.ground or self.port) else f", over {where_}" if where_ and "km" not in where_ else f", {where_}" if where_ else "")


def _number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _read(row: dict, who: str) -> Aloft:
    last = row.get("lastPosition") or {}
    height = row.get("alt_baro", row.get("alt_geom"))
    lat, lon = _number(row.get("lat", last.get("lat"))), _number(row.get("lon", last.get("lon")))
    return Aloft(str(row.get("hex") or "").strip("~ ").lower(), str(row.get("flight") or "").strip(), str(row.get("r") or ""), str(row.get("t") or ""), lat, lon, _number(height),
                 (_number(row.get("gs")) or 0) * 1.852, _number(row.get("track")), _number(row.get("baro_rate")) or 0.0, height == "ground", int(_number(row.get("dbFlags")) or 0),
                 _number(row.get("seen_pos", last.get("seen_pos"))) or 0.0, who)


def compass(degrees: float) -> str:
    return ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[round(degrees / 45) % 8]


def port_at(lat: float, lon: float, km: float = 7.0) -> Optional[Place]:
    here = Place("here", lat=lat, lon=lon)
    best = min((p for p in _airports().values() if abs(p.lat - lat) < 0.2), key=lambda p: distance_km(here, p), default=None)
    return best if best and distance_km(here, best) <= km else None


def where(one: Aloft) -> str:
    """In words: "38,000 feet, 870 km/h, heading east, 40 km south of Lyon"."""
    if one.lat is None or one.lon is None:
        return "heard, but it does not say where it is"
    here = Place("here", lat=one.lat, lon=one.lon)
    if one.ground:
        port = port_at(one.lat, one.lon)
        return f"on the ground{f' at {port.name}' if port else ''}"
    parts = ["just above the ground" if one.feet is not None and one.feet < 150 else f"{one.feet:,.0f} feet" if one.feet is not None else "", f"{one.kmh:,.0f} km/h" if one.kmh else "",
             "climbing" if one.climb > 400 else "descending" if one.climb < -400 else "", f"heading {compass(one.way)}" if one.way is not None else ""]
    town = nearest(one.lat, one.lon)
    if town is not None:
        km = distance_km(here, town)
        parts.append(f"over {town.name}" if km < 12 else f"{km:,.0f} km {heading(town, here)} of {town.name}")
    return ", ".join(p for p in parts if p)


def ago(seconds: float) -> str:
    if seconds < 90:
        return "just now"
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = round(seconds / size)
            return f"{count} {name}{'s' if count > 1 else ''} ago"
    return "just now"


class Skies:
    """``web`` asks the internet, as in the look-up."""

    def __init__(self, web: Callable[..., Any]) -> None:
        self._web = web
        self._last: dict[str, tuple[float, Optional[Last]]] = {}        # what was said of where it was heard last, and when that was asked
        self._names: dict[str, str] = {}                                # airlines by what their flights call themselves: "DLH" -> "Lufthansa"

    def _ask(self, how: str, *what: Any) -> tuple[list[Aloft], bool]:
        """Everyone who may know, until one does. And whether anybody answered at all."""
        self.answered = answered = False
        for who, address in _WAYS[how]:
            try:
                said = self._web(address.format(*(quote(str(w)) for w in what)))
                rows = said.get("ac") or said.get("aircraft") or []
                self.answered = answered = True
                found = [_read(row, who) for row in rows if isinstance(row, dict)]
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            if found:
                return found, True
        return [], answered

    def one(self, number: str = "", hex: str = "") -> tuple[Optional[Aloft], bool]:
        """The aircraft with this tail number or address."""
        for how, what in (("reg", number), ("hex", hex.lower())):
            if what:
                found, answered = self._ask(how, what)
                if found or answered and not hex:
                    return (found[0] if found else None), True
        if hex:
            try:
                return self._opensky(hex.lower()), True
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                return None, answered if number or hex else False
        return None, False

    def _opensky(self, hex: str) -> Optional[Aloft]:
        rows = self._web(f"https://opensky-network.org/api/states/all?icao24={quote(hex)}").get("states") or []
        if not rows:
            return None
        s = rows[0]
        return Aloft(s[0], str(s[1] or "").strip(), "", "", _number(s[6]), _number(s[5]), (_number(s[7]) or 0) / 0.3048, (_number(s[9]) or 0) * 3.6, _number(s[10]), (_number(s[11]) or 0) * 196.85, bool(s[8]), 0,
                     max(0.0, time.time() - float(s[4] or time.time())), "OpenSky")

    def flight(self, call: str) -> Optional[Aloft]:
        return next(iter(self._ask("call", call)[0]), None)

    def of_type(self, name: str, most: int = 30) -> tuple[list[Aloft], int]:
        """Others of this type that are in the air now, and how many were heard."""
        out: list[Aloft] = []
        for code in designators(name)[:3]:
            out += [one for one in self._ask("type", code)[0] if one.shown and one.lat is not None and not one.ground]
        # From all over the world rather than thirty over one country.
        out.sort(key=lambda one: (round(one.lat / 12), round(one.lon / 12), one.hex))
        step = max(1, len(out) // most)
        return out[::step][:most], len(out)

    def near(self, lat: float, lon: float, km: float = 90) -> list[Aloft]:
        """What is in the air around a place, the nearest first."""
        here = Place("here", lat=lat, lon=lon)
        found = [one for one in self._ask("near", f"{lat:.4f}", f"{lon:.4f}", max(5, min(250, round(km / 1.852))))[0] if one.shown and one.lat is not None and not one.ground]
        return sorted(found, key=lambda one: distance_km(here, Place("it", lat=one.lat, lon=one.lon)))

    def last(self, hex: str) -> Optional[Last]:
        """Where an aircraft that is not heard now was heard last, in the last two days. Asked once in ten minutes at most."""
        hex = hex.lower()
        if not re.fullmatch(r"[0-9a-f]{6}", hex):
            return None
        held = self._last.get(hex)
        if held is not None and time.monotonic() - held[0] < 600:
            return held[1]
        found = None
        for ask in (self._track, self._landed):
            try:
                found = ask(hex)
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                continue
            if found is not None:
                break
        self._last[hex] = time.monotonic(), found
        return found

    def _track(self, hex: str) -> Optional[Last]:
        """The end of its track of today, from the network's own map."""
        said = self._web(f"https://globe.adsb.lol/data/traces/{hex[-2:]}/trace_full_{hex}.json")
        if int(_number(said.get("dbFlags")) or 0) & LEFT_OUT:
            return None
        row = next((row for row in reversed(said["trace"]) if _number(row[1]) is not None and _number(row[2]) is not None), None)
        return Last(float(said["timestamp"]) + float(row[0]), float(row[1]), float(row[2]), row[3] == "ground", "", "adsb.lol") if row is not None else None

    def _landed(self, hex: str) -> Optional[Last]:
        now = int(time.time())
        rows = self._web("https://opensky-network.org/api/flights/aircraft", {"icao24": hex, "begin": now - 2 * 86400 + 60, "end": now})
        row = max(rows, key=lambda one: one["lastSeen"], default=None)
        if row is None:
            return None
        code = str(row.get("estArrivalAirport") or "")
        return Last(float(row["lastSeen"]), ground=bool(code), port=f"the airport {code}" if code else "", who="OpenSky")

    def company(self, call: str) -> str:
        """The airline that flies under this call sign, or under these two letters: "DLH400" and "LH" are Lufthansa. "" when it is not known."""
        code = call[:3] if AIRLINE.fullmatch(call) else call
        if not re.fullmatch(r"[A-Z]{3}|[A-Z0-9]{2}", code):
            return ""
        if code not in self._names:
            try:
                rows = self._web(f"https://api.adsbdb.com/v0/airline/{quote(code)}")["response"]
                self._names[code] = next((str(row["name"]) for row in rows if row.get("name")), "") if isinstance(rows, list) else ""
            except (KeyError, TypeError, AttributeError, ValueError):
                self._names[code] = ""
            except OSError as error:
                if getattr(error, "code", 0) != 404:        # out of reach: it may be told the next time
                    return ""
                self._names[code] = ""
        return self._names[code]
