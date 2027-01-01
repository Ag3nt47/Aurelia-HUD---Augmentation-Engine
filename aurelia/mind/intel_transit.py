"""What stands on a tram, a bus or a train, and the names of stations: which line it is, where it runs, and who runs it.

The line's number is looked for near the place of the video on the open map, with the destination beside it, so that it is the right
one of the two directions. What is not on the map is told as it was read, and marked as not sure. A number of the vehicle itself is
told as that: no open register says more of it, so who runs the lines of that kind there is all that is added.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import quote_plus, urlsplit

from . import lines
from .fetch import get_json
from .intel import Finding, Piece, Tools
from .lettering import flat, is_plate
from .spot import NEAR

#: What it may be on the open map. The finder takes a tram for a train as often as not.
KINDS = {"tram": ("tram",), "streetcar": ("tram",), "bus": ("bus",), "train": ("train", "tram")}
ROWS = 4
MOST_SPOTS = 12
STATION_M = 15_000
WIKIDATA = "https://www.wikidata.org/w/api.php"

_REF = r"(?:[A-Z]{1,3}[ -]?\d{1,3}|[1-9]\d{0,2}[A-Z]?)"
_LINE = re.compile(rf"(?:(?:line|linie|linia|linka|ligne|linea|línea|linha|linje|lijn|route)\s+)?({_REF})(?:[\s:>→·-]+(\D.*))?", re.IGNORECASE)
_NUMBER = re.compile(r"\d{4,7}|\d{3}[ -]\d{3}(?:[ -]\d)?")
#: A name with one of these is a station's or a stop's, in whatever town.
_STATION = re.compile(r"(?<!\w)(?:S\+U|U\+S|[\w-]*(?:hauptbahnhof|bahnhof)|hbf\.?|bhf\.?|station|gare|estaci[oó]n|esta[cç][aã]o|stazione|n[aá]dra[zž][ií]|dworzec|stacja|stasjon|metro|subway|underground|haltestelle|"
                      r"tram ?stop|bus ?stop|halte|zast[aá]vka|przystanek|rautatieasema|asema|terminal|terminus)(?!\w)|[\u4e00-\u9fff]{2,}[駅站]$", re.IGNORECASE)
_NO_STATION = re.compile(r"\b(?:police|fire|petrol|gas|filling|power|service|radio|play ?station|space|weather|charging|work|bus ticket|air ?port|cargo|ferry|passenger)\b", re.IGNORECASE)
_MARK = re.compile(r"S\+U|U\+S|[SUMHT]|metro|tram|bhf\.?|bahnhof|station|haltestelle", re.IGNORECASE)
_BY_ITSELF = re.compile(r"(?:[SUMT]|RE|RB|RER|IC|ICE)[ -]?\d{1,2}")          # a line's name that is one without a vehicle under it


@dataclass(frozen=True)
class Station:
    name: str
    lat: float
    lon: float
    kind: str = "station"
    operator: str = ""
    site: str = ""
    calls: tuple[str, ...] = ()                 # the lines that stop there


_held: dict[tuple, Any] = {}                    # what the map said, also that it knew nothing; no answer is not kept
_routes: dict[str, Any] = {}
_lock = threading.Lock()
_MOST_HELD = 200


def _once(key: tuple, work: Callable[[], Any]) -> tuple[Any, bool]:
    """What came of it, and whether it was answered at all."""
    with _lock:
        if key in _held:
            return _held[key], True
    try:
        found = work()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, False
    with _lock:
        if len(_held) >= _MOST_HELD:
            _held.clear()
        _held[key] = found
    return found, True


def _web(tools: Tools) -> Callable[..., Any]:
    return tools.web or get_json


def _https(address: Any) -> str:
    address = re.sub(r"^http://", "https://", str(address or "").strip())
    parts = urlsplit(address) if address.startswith("https://") and not re.search(r"\s", address) else None
    return address[:200] if parts and "." in (parts.hostname or "") and not parts.username else ""


# -- the map
def line_near(ref: str, kinds: tuple[str, ...], spot: tuple[float, float], towards: str, tools: Tools) -> tuple[Optional[lines.Line], str, bool]:
    """The line, which of the kinds it is, and whether the map answered."""
    web = _web(tools)

    def ask(address: str, params: dict) -> Any:         # both directions are in one answer: it is asked for once
        with _lock:
            if params["data"] in _routes:
                return _routes[params["data"]]
        said = web(address, params)
        with _lock:
            if len(_routes) >= 24:
                _routes.clear()
            _routes[params["data"]] = said
        return said
    for kind in kinds:
        for said in dict.fromkeys((ref, re.sub(r"[ -]", "", ref), re.sub(r"^([A-Z]+)[ -]?(\d)", r"\1 \2", ref))):
            try:
                found = lines.find(said, kind, spot, ask, towards)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return None, "", False
            if found is not None:
                return found, kind, True
    return None, "", True


def runs_here(kind: str, spot: tuple[float, float], tools: Tools) -> tuple[str, str]:
    """Who runs every line of this kind there, and their number in Wikidata. Nothing where it is several, or nobody knows."""
    def ask() -> tuple[str, str]:
        query = f'[out:json][timeout:20];relation["type"="route"]["route"~"^({lines.ROUTES[kind]})$"](around:4000,{spot[0]:.4f},{spot[1]:.4f});out tags 80;'
        tags = [row.get("tags") or {} for row in _web(tools)(NEAR, {"data": query}).get("elements") or []]
        firms = {str(one.get("operator") or "").strip()[:80] for one in tags if one.get("operator")}
        named = sum(bool(one.get("operator")) for one in tags)
        if len(firms) != 1 or 2 * named < len(tags):
            return "", ""
        return firms.pop(), next((item for one in tags if re.fullmatch(r"Q\d+", item := str(one.get("operator:wikidata", "")))), "")
    return _once(("firm", kind, round(spot[0], 2), round(spot[1], 2)), ask)[0] or ("", "")


def station_near(name: str, spot: tuple[float, float], tools: Tools) -> tuple[Optional[Station], bool]:
    """The station or stop of that name there, with the lines that stop at it."""
    words = re.findall(r"[^\W_]{2,}", re.sub(r"(?i)\b(?:S\+U|U\+S|station|haltestelle|tram ?stop|bus ?stop|metro|hbf|bhf|str|straße|strasse)\b\.?", " ", name)) or re.findall(r"[^\W_]{2,}", name)
    if not words:
        return None, True
    longest = max(words, key=len)[:40]          # letters only: nothing of it can end the quotation it is put into
    at = f"(around:{STATION_M},{spot[0]:.4f},{spot[1]:.4f})"

    def ask() -> Optional[Station]:
        said = _web(tools)(NEAR, {"data": f'[out:json][timeout:20];(nwr["railway"~"^(station|halt|tram_stop)$"]["name"~"{longest}",i]{at};nwr["amenity"="bus_station"]["name"~"{longest}",i]{at};)->.s;'
                                          f'.s out center tags 30;nwr(around.s:200)["public_transport"="stop_position"]->.p;rel(bn.p)["type"="route"]["route"~"^(train|subway|light_rail|tram)$"];out tags 60;'})
        there, calls = [], []
        for row in said.get("elements") or []:
            tags, middle = row.get("tags") or {}, row.get("center") or row
            if tags.get("type") == "route":
                calls.append(str(tags.get("ref") or "")[:8])
            elif lines.alike(name, str(tags.get("name") or "")) and isinstance(middle.get("lat"), (int, float)) and isinstance(middle.get("lon"), (int, float)):
                there.append((tags, float(middle["lat"]), float(middle["lon"])))
        if not there:
            return None
        rank = {"station": 0, "halt": 1, "tram_stop": 3}
        tags, lat, lon = min(there, key=lambda one: rank.get(one[0].get("railway", ""), 2))
        if any(abs(other[1] - lat) > 0.02 or abs(other[2] - lon) > 0.03 for other in there):
            return None                         # two of that name in one town: nothing says which
        kind = {"tram_stop": "tram stop", "halt": "halt"}.get(str(tags.get("railway")), "underground station" if tags.get("station") == "subway" else "bus station" if tags.get("amenity") else "station")
        alone = len({str(one[0].get("name")) for one in there}) == 1
        return Station(str(tags["name"])[:80], lat, lon, kind, str(tags.get("operator") or "")[:80], _https(tags.get("website") or tags.get("contact:website")),
                       tuple(sorted({ref for ref in calls if ref}, key=lambda ref: (not ref[0].isalpha(), len(ref), ref))) if alone else ())
    return _once(("station", name.casefold(), round(spot[0], 2), round(spot[1], 2)), ask)


# -- who runs it
def site_of(firm: str, item: str, tools: Tools) -> str:
    """The firm's own website, as the open register of facts has it."""
    def ask() -> str:
        web, items = _web(tools), [item] if item else []
        if not items:
            rows = web(WIKIDATA, {"action": "wbsearchentities", "search": firm, "language": "en", "uselang": "en", "type": "item", "limit": 4, "format": "json"}, pause=0.1).get("search") or []
            plain = flat(firm)
            items = [str(row["id"]) for row in rows if plain in (flat(str(row.get("label", ""))), flat(str((row.get("match") or {}).get("text", ""))))][:3]
        if not items:
            return ""
        said = web(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(items), "props": "claims", "format": "json"}, pause=0.1).get("entities") or {}
        sites = [_https(((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")) for one in items for claim in ((said.get(one) or {}).get("claims") or {}).get("P856") or []]
        return next(filter(None, sites), "")
    return _once(("site", firm.casefold(), item), ask)[0] or "" if firm else ""


def _told_of(firm: str, tools: Tools) -> tuple[str, list[str]]:
    """One sentence on the firm."""
    if not firm or tools.lookup is None:
        return "", []
    try:
        found = tools.lookup.about(firm, "", news=False)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", []
    line = str(getattr(found, "line", "") or "").strip().rstrip(".")
    if not re.search(r"\b(?:rail\w*|transport\w*|tram\w*|bus(?:es)?|operator|compan\w+|transit|metro|undertaking)\b", line, re.IGNORECASE):
        return "", []                           # of somebody else of that name
    return f"{firm}: {line}.", list(getattr(found, "sources", None) or [])[:2]


def _firm(piece: Piece) -> str:
    """Whose badge stands on the same vehicle."""
    return next((lines.BADGES[word] for text in (piece.text, *piece.beside) for word in re.split(r"[\s,/·|]+", text) if word in lines.BADGES), "")


def _run_by(out: Finding, firm: str, item: str, tools: Tools) -> Finding:
    """Who runs it, their website and a sentence on them."""
    if firm:
        out.rows["Run by"] = firm
        if tools.online:
            out.site = out.site or site_of(firm, item, tools)
            said, sources = _told_of(firm, tools)
            out.line = out.line or said
            out.sources += [one for one in ("Wikidata" if out.site else "", *sources) if one and one not in out.sources]
    return out


# -- each sort of lettering
def _a_line(piece: Piece, ref: str, towards: str, kinds: tuple[str, ...], tools: Tools) -> Optional[Finding]:
    """A line's number, with or without where it goes."""
    on, online = kinds[0] if kinds != KINDS["train"] else piece.on.lower().split()[-1] if piece.on else "", tools.online and piece.spot is not None
    found, kind, answered = line_near(ref, kinds, piece.spot, towards, tools) if online else (None, "", False)
    if found is not None and not towards:      # its end may stand beside it, as a piece of its own
        towards = next((text for text in piece.beside if _where_to(text) and any(lines.alike(text, stop.name) for stop in found.stops)), "")
        found, kind, answered = line_near(ref, kinds, piece.spot, towards, tools) if towards else (found, kind, answered)
    if found is None and not piece.on:
        return None                             # "M10" on a wall is a line's only if the map has such a line there
    if found is None and re.fullmatch(r"\d{3}", ref) and kinds != KINDS["bus"] and not towards:
        return Finding("Vehicle or line number", ref, rows={"On": f"a {on}"}, sure=False)
    kind = kind or on or "tram"
    out = Finding(f"{kind.capitalize()} line", f"{found.ref if found else ref}" + (f" to {towards}" if towards else ""), sure=found is not None)
    if found is None:
        if towards:
            out.rows["Towards"] = towards
        out.rows["On the map"] = "no such line near there" if online and answered else "the map did not answer" if online else "not looked up: the place is not known" if tools.online else "not looked up: offline"
        out.links = _links(ref, kind, piece.town, None)
        return _run_by(out, _firm(piece), "", tools)
    headed = not towards or lines.alike(towards, found.end) or bool(found.stops) and lines.alike(towards, found.stops[-1].name)
    way = next((n for n, stop in enumerate(found.stops) if towards and lines.alike(towards, stop.name)), None)
    if found.said:
        out.rows["Runs"] = f"{found.start} to {found.end}" if found.start and found.end else found.said
    if len(found.stops) > 2:
        out.rows["Stops"] = str(len(found.stops))
        if towards and headed:
            out.rows["Last stops"] = ", ".join(stop.name for stop in found.stops[-4:-1])
    if towards and not headed:                  # it ends on the way today, or the map has another end than what was read
        out.rows["This one"] = f"ends at {found.stops[way].name}, on the way" if way is not None else f"shows {towards}, which is not its end on the map"
        out.sure = way is not None
    out.spots = _along(found.stops)
    out.links = _links(found.ref, kind, piece.town, found)
    out.sources.append("OpenStreetMap")
    out = _run_by(out, found.operator or _firm(piece), found.item, tools)
    if found.start and found.end:
        out.line = f"{kind.capitalize()} line {found.ref} runs from {found.start} to {found.end}" + (f", run by {found.operator}." if found.operator else ".")
    return out


def _along(stops: tuple[lines.Stop, ...]) -> list[dict]:
    """Both ends, and as many stops between as the small map takes, evenly."""
    if len(stops) > MOST_SPOTS:
        stops = tuple(stops[round(n * (len(stops) - 1) / (MOST_SPOTS - 1))] for n in range(MOST_SPOTS))
    return [{"lat": stop.lat, "lon": stop.lon, "label": stop.name[:40]} for stop in stops]


def _links(ref: str, kind: str, town: str, found: Optional[lines.Line]) -> list[tuple[str, str]]:
    out = [("Timetable", f"https://www.google.com/search?q={quote_plus(f'{ref} {kind} {town} timetable')}")] if town else []
    return out + ([("The route on the map", f"https://www.openstreetmap.org/relation/{found.number}")] if found is not None and found.number else [])


def _a_number(piece: Piece, number: str, kinds: tuple[str, ...], tools: Tools) -> Finding:
    """The number of the vehicle itself. Nobody is told what is only known of its firm as if it were known of this one."""
    on = piece.on.lower().split()[-1]
    out = Finding("Vehicle number", number, rows={"On": piece.carrier_is or f"a {on}"})
    line = next((match[1].upper() for text in piece.beside if (match := _LINE.fullmatch(text.strip())) and not match[1].isdigit() or match and len(match[1]) < 3), "")
    if line:
        out.rows["Line"] = line
    firm, item = _firm(piece), ""
    if not firm and tools.online and piece.spot is not None and on != "train":      # "train" is often a tram, and trains of many firms share the rails
        firm, item = runs_here(kinds[0], piece.spot, tools)
        if firm:
            out.sources.append("OpenStreetMap")
    if firm or piece.town:
        out.links.append(("Pictures", f"https://commons.wikimedia.org/w/index.php?search={quote_plus(' '.join(filter(None, (firm or piece.town, on, number))))}&ns6=1"))
    return _run_by(out, firm, item, tools)


def _a_station(piece: Piece, name: str, tools: Tools) -> Optional[Finding]:
    marked = bool(_STATION.search(name)) and not _NO_STATION.search(name)
    beside = any(_MARK.fullmatch(text.strip()) for text in piece.beside)
    if not marked and not beside or len(flat(name)) < 4 or len(name) > 50 or _STATION.fullmatch(name.strip()) and not re.search(r"hauptbahnhof", name, re.IGNORECASE):
        return None                             # "Station" alone names none
    found, _ = station_near(name, piece.spot, tools) if tools.online and piece.spot is not None else (None, False)
    if found is None:
        return Finding("Station", name, rows={"In": piece.town} if piece.town else {}, sure=False) if marked else None
    out = Finding(found.kind.capitalize(), found.name, spots=[{"lat": found.lat, "lon": found.lon, "label": found.name[:40]}], site=found.site, sources=["OpenStreetMap"])
    if piece.town:
        out.rows["In"] = piece.town
    if found.calls:
        out.rows["Lines"] = ", ".join(found.calls[:10]) + (" and more" if len(found.calls) > 10 else "")
    out.links.append(("On the map", f"https://www.openstreetmap.org/?mlat={found.lat:.5f}&mlon={found.lon:.5f}#map=17/{found.lat:.5f}/{found.lon:.5f}"))
    return _run_by(out, found.operator, "", tools)


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    """None for what is no line, destination, vehicle number or station: an advertisement on a tram is somebody else's."""
    text = " ".join(piece.text.split()).strip(" ,:;-_|'\"")
    on = (piece.on.lower().split() or [""])[-1]
    if piece.plate or not text:
        return None
    if on not in KINDS:
        if piece.on:
            return None
        if _BY_ITSELF.fullmatch(text):
            return _a_line(piece, text, "", ("tram",) if text[0] in "MT" else ("train",), tools)
        return _a_station(piece, text, tools)
    if on == "bus" and is_plate(text):
        return None
    kinds = KINDS[on]
    if _NUMBER.fullmatch(text):
        return _a_number(piece, text, kinds, tools)
    if (match := _LINE.fullmatch(text)) and (len(match[1]) > 1 or match[2] or on != "train"):
        return _a_line(piece, match[1].upper(), _where_to(match[2] or _beside(piece)), kinds, tools)
    if text in lines.BADGES:
        return _run_by(Finding("Operator", text), lines.BADGES[text], "", tools)
    line = next((match[1].upper() for said in piece.beside if (match := _LINE.fullmatch(said.strip())) and not match[2]), "")
    if line and piece.spot is not None and tools.online:
        found, _, _ = line_near(line, kinds, piece.spot, text, tools)
        if found is not None and any(lines.alike(text, name) for name in (found.end, found.start, *(stop.name for stop in found.stops))):
            return _a_line(piece, line, text, kinds, tools)
    if _STATION.search(text) and not _NO_STATION.search(text) and len(text) <= 50:
        if line:
            return _a_line(piece, line, text, kinds, tools)
        out = _a_station(piece, text, tools)
        if out is not None:                     # it stands on a vehicle: that is where it goes, and not where the camera is
            out.what = "Destination"
        return out
    return None


def _where_to(text: str) -> str:
    text = " ".join(text.split()).strip(" ,:;>-_")
    return text if len(flat(text)) >= 4 and sum(c.isalpha() for c in text) >= 0.6 * len(text.replace(" ", "")) else ""


def _beside(piece: Piece) -> str:
    """The destination, where it was read as a piece of its own. Only what is plainly a stop's name: an advertisement stands beside the line too."""
    return next((text for text in piece.beside if _STATION.search(text) and not _NO_STATION.search(text) and len(text) <= 50), "")


__all__ = ["look", "line_near", "runs_here", "site_of", "station_near"]
