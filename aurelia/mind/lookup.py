"""Finding things out: an encyclopedia, where an animal lives, an aircraft by its number, the news.

Only the general name of a thing leaves this computer ("lion", "Bell UH-1", "N628TS"): never a picture,
never what else is on the screen. Everything found is kept, so the same thing is asked for once.

People are left out on purpose. An aircraft that belongs to an airline, a company or a state is shown with
its owner and place. One that belongs to a private person is "privately owned", and is not followed.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, quote_plus

from ..spatial.paths import store_dir
from .fetch import get, get_json

WIKI = "https://en.wikipedia.org/w/api.php"
DAY = 86400.0
#: What is added to a name so that a jaguar on the road is not looked up as the cat.
HINT = {"car": "car", "dog": "dog breed", "cat": "cat breed", "bug": "insect", "sky": "astronomy", "screen": "software", "vehicle": "vehicle", "food": "food", "plant": "plant"}
LIVING = {"animal", "bug", "plant", "bird"}
TAIL = re.compile(r"\b(N[1-9]\d{0,4}[A-HJ-NP-Z]{0,2}|(?:G|D|F|I)-[A-Z]{4}|(?:C-[FG][A-Z]{3})|(?:VH|EC|EI|PH|OO|OE|HB|LN|SE|OY|OH|TC|SU|9V|HS|VT|JA|HL|B|A6|A7|HZ|ZK|ZS|XA|PP|PR|PT|LV|CC)-?[A-Z0-9]{3,5})\b")
_COMPANY = re.compile(r"\b(llc|inc|ltd|corp|co|company|gmbh|ag|sa|plc|air|airlines?|airways|aviation|aero|jet|jets|cargo|express|leasing|lease|bank|trust(?:ee)?|university|college|school|club|police|sheriff|coast guard|navy|army|air force|marine|government|ministry|state of|county|city of|department|nasa|federal|hospital|medical|services?|group|holdings?|foundation|museum|systems|industries|international)\b", re.IGNORECASE)


@dataclass
class Found:
    """What was found out about one thing."""

    name: str
    sort: str = ""
    title: str = ""
    line: str = ""                                              # in a few words
    text: str = ""                                              # the first paragraphs
    page: str = ""
    picture: str = ""                                           # a data URI
    facts: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)  # label, address
    related: list[str] = field(default_factory=list)
    news: list[dict[str, str]] = field(default_factory=list)    # title, link, source, at
    spots: list[dict[str, Any]] = field(default_factory=list)   # lat, lon, label
    sources: list[str] = field(default_factory=list)
    at: float = 0.0

    @property
    def empty(self) -> bool:
        return not (self.text or self.facts or self.news or self.spots)


def sentences(text: str, most: int = 2, chars: int = 300) -> str:
    """The first sentences, without what stands in brackets."""
    plain = re.sub(r"\s*\((?:[^()]|\([^()]*\))*\)", "", text)
    plain = " ".join(plain.split())
    parts = re.split(r"(?<=[a-z0-9\]%)\"'”][.!?])\s+(?=[A-Z0-9“\"])", plain)
    out = ""
    for part in parts[:most]:
        if out and len(out) + len(part) > chars:
            break
        out = f"{out} {part}".strip()
    return out if len(out) <= chars * 1.6 else out[:chars].rsplit(" ", 1)[0] + "…"


class Lookup:
    """``web`` is what asks the internet, so that tests need none."""

    def __init__(self, web: Callable[..., Any] = get_json, raw: Callable[..., bytes] = get, folder: Optional[Path] = None) -> None:
        self._web, self._raw, self._folder = web, raw, folder
        self._lock = threading.Lock()

    # -- kept answers
    def _path(self, key: str) -> Path:
        name = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:50]
        return (self._folder or store_dir() / "knowledge") / "found" / f"{name}-{hashlib.sha256(key.encode()).hexdigest()[:8]}.json"

    def kept(self, key: str, days: float) -> Optional[Found]:
        try:
            held = json.loads(self._path(key).read_text(encoding="utf-8"))
            found = Found(**held)
            found.links = [tuple(link) for link in found.links]
        except (OSError, ValueError, TypeError):
            return None
        return found if time.time() - found.at < days * DAY else None

    def keep(self, key: str, found: Found) -> None:
        found.at = found.at or time.time()
        path = self._path(key)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_text(json.dumps(asdict(found), ensure_ascii=False), encoding="utf-8")
            part.replace(path)

    def picture(self, url: str) -> str:
        """A picture to show, as a data URI. Empty when there is none."""
        if not url.startswith("https://"):
            return ""
        try:
            body = self._raw(url, most=1_400_000)
        except (OSError, ValueError):
            return ""
        kind = "jpeg" if body[:2] == b"\xff\xd8" else "png" if body[:4] == b"\x89PNG" else "webp" if body[8:12] == b"WEBP" else ""
        return f"data:image/{kind};base64,{base64.b64encode(body).decode()}" if kind else ""

    # -- the encyclopedia
    def article(self, name: str, sort: str = "", like: str = "") -> Optional[dict]:
        ask = {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": like or f"{name} {HINT.get(sort, '')}".strip(),
               "gsrlimit": 5, "prop": "extracts|pageimages|info|coordinates|description|pageprops", "exintro": 1, "explaintext": 1, "exlimit": 5, "piprop": "thumbnail", "pithumbsize": 640,
               "pilimit": 5, "inprop": "url", "ppprop": "wikibase_item|disambiguation", "redirects": 1}
        pages = sorted((self._web(WIKI, ask, pause=0.2).get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))
        pages = [p for p in pages if "disambiguation" not in (p.get("pageprops") or {}) and not p.get("title", "").startswith("List of")]
        plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        # The page of that very name, wherever the search put it, else the first.
        return next((p for p in pages if plain(p["title"]) == plain(name)), None) or next((p for p in pages if plain(re.sub(r"\(.*", "", p["title"])) == plain(name)), None) or (pages[0] if pages else None)

    def about(self, name: str, sort: str = "", *, news: bool = True) -> Found:
        """Everything about one kind of thing. Parts that cannot be had are left out."""
        key = f"about|{sort}|{name.lower()}"
        held = self.kept(key, 30)
        if held is None:
            held = Found(name, sort, name)
            self._try(lambda: self._article_into(held))
            if sort in LIVING or sort not in ("car", "screen", "sky", "place", "vehicle", "food", "own"):
                self._try(lambda: self._range_into(held))
            if sort == "place" and not held.spots:
                pass
            if not held.empty:
                self.keep(key, held)
        if news:
            held.news = self.news(f"{name} {HINT.get(sort, '') if sort == 'car' else ''}".strip())
        return held

    @staticmethod
    def _try(work: Callable[[], None]) -> None:
        try:
            work()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, ET.ParseError):
            pass

    def _article_into(self, found: Found) -> None:
        page = self.article(found.name, found.sort)
        if not page:
            return
        found.title, found.line, found.text = page["title"], page.get("description", "")[:200], page.get("extract", "")[:4000]
        found.page = page.get("fullurl", "")
        found.picture = self.picture((page.get("thumbnail") or {}).get("source", ""))
        found.sources.append("Wikipedia")
        if found.page:
            found.links.append(("Encyclopedia", found.page))
        found.links.append(("Pictures", f"https://commons.wikimedia.org/w/index.php?search={quote_plus(found.title)}&ns6=1"))
        if page.get("coordinates"):
            spot = page["coordinates"][0]
            found.spots.append({"lat": spot["lat"], "lon": spot["lon"], "label": found.title})
        item = (page.get("pageprops") or {}).get("wikibase_item")
        if item:
            self._try(lambda: self._facts_into(found, item))
        self._try(lambda: self._related_into(found))

    _FACTS = (("P225", "Scientific name"), ("P141", "Status"), ("P176", "Made by"), ("P178", "Developer"), ("P287", "Designer"), ("P571", "Since"), ("P577", "Released"), ("P606", "First flight"),
              ("P495", "From"), ("P17", "Country"), ("P1092", "Built"), ("P2043", "Length"), ("P2048", "Height"), ("P2067", "Mass"), ("P2052", "Top speed"), ("P2250", "Lives"), ("P404", "Game mode"), ("P136", "Genre"))

    def _facts_into(self, found: Found, item: str) -> None:
        said = self._web("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": item, "props": "claims", "format": "json"}, pause=0.2)
        claims, names, wanted = said["entities"][item]["claims"], [], {}
        for prop, label in self._FACTS:
            for claim in claims.get(prop, [])[:1]:
                value = (claim.get("mainsnak", {}).get("datavalue") or {}).get("value")
                if isinstance(value, dict) and "id" in value:
                    names.append(value["id"])
                    wanted[label] = ("item", value["id"])
                elif isinstance(value, dict) and "time" in value:
                    wanted[label] = ("text", value["time"][1:5])
                elif isinstance(value, dict) and "amount" in value:
                    unit = value.get("unit", "1").rsplit("/", 1)[-1]
                    if unit.startswith("Q"):
                        names.append(unit)
                    wanted[label] = ("amount", value["amount"].lstrip("+"), unit)
                elif isinstance(value, str):
                    wanted[label] = ("text", value)
        labels = {}
        if names:
            got = self._web("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": "|".join(dict.fromkeys(names)), "props": "labels", "languages": "en", "format": "json"}, pause=0.2)
            labels = {key: ((value.get("labels") or {}).get("en") or {}).get("value", "") for key, value in got["entities"].items()}
        for label, value in wanted.items():
            text = labels.get(value[1], "") if value[0] == "item" else f"{value[1]} {labels.get(value[2], '')}".strip() if value[0] == "amount" else value[1]
            if text:
                found.facts[label] = text[:120]
        if found.facts:
            found.sources.append("Wikidata")

    def _related_into(self, found: Found) -> None:
        got = self._web(WIKI, {"action": "query", "format": "json", "formatversion": 2, "list": "search", "srsearch": f"morelike:{found.title}", "srlimit": 6, "srprop": ""}, pause=0.2)
        found.related = [row["title"] for row in got["query"]["search"] if not row["title"].startswith("List of")][:5]

    # -- where it lives
    def _range_into(self, found: Found) -> None:
        """Where it was seen in the wild: at most one spot for each part of the world, from GBIF."""
        name = found.facts.get("Scientific name", "")
        if not name:
            return
        kind = self._web("https://api.gbif.org/v1/species/match", {"name": name})
        if not kind.get("usageKey") or kind.get("matchType") == "NONE":
            return
        cells: dict[tuple[int, int], dict] = {}
        for offset in (0, 300, 5000):
            got = self._web("https://api.gbif.org/v1/occurrence/search", {"taxonKey": kind["usageKey"], "hasCoordinate": "true", "hasGeospatialIssue": "false", "basisOfRecord": "HUMAN_OBSERVATION",
                                                                          "occurrenceStatus": "PRESENT", "limit": 300, "offset": offset})
            for row in got.get("results", []):
                lat, lon = row.get("decimalLatitude"), row.get("decimalLongitude")
                if lat is not None and lon is not None:
                    cells.setdefault((round(lat / 6), round(lon / 6)), {"lat": round(lat, 2), "lon": round(lon, 2), "label": (row.get("country") or found.name)[:60]})
            if got.get("endOfRecords", True):
                break
        found.spots = list(cells.values())[:36]
        if found.spots:
            found.facts["Seen in"] = ", ".join(list(dict.fromkeys(s["label"] for s in found.spots))[:6])
            found.sources.append("GBIF")
            found.links.append(("All sightings", f"https://www.gbif.org/species/{kind['usageKey']}"))

    # -- the news
    def news(self, about: str, most: int = 5) -> list[dict[str, str]]:
        """What was written lately. Kept for two hours."""
        key = f"news|{about.lower()}"
        held = self.kept(key, 2 / 24)
        if held:
            return held.news
        found = Found(about)
        self._try(lambda: self._news_into(found, about, most))
        if found.news:
            self.keep(key, found)
        return found.news

    def _news_into(self, found: Found, about: str, most: int) -> None:
        body = self._raw(f"https://news.google.com/rss/search?q={quote(about)}&hl=en-US&gl=US&ceid=US:en")
        if b"<!DOCTYPE" in body[:2000] or b"<!ENTITY" in body[:2000]:
            return
        seen: set[str] = set()
        for item in ET.fromstring(body).iter("item"):
            source, title = (item.findtext("source") or "").strip(), html.unescape(item.findtext("title") or "").strip()
            title = title.removesuffix(f" - {source}").strip()
            slot = re.sub(r"[^a-z]", "", title.lower())[:40]
            if title and slot not in seen:
                seen.add(slot)
                found.news.append({"title": title[:200], "link": (item.findtext("link") or "")[:600], "source": source[:60], "at": (item.findtext("pubDate") or "")[5:16].strip()})
            if len(found.news) >= most:
                break

    # -- aircraft
    def aircraft(self, number: str) -> Found:
        """By the number painted on it: what it is, whose it is, and where it is now."""
        number = number.upper()
        key = f"aircraft|{number}"
        found = self.kept(key, 14)
        if found is None:
            found = Found(number, "aircraft", number)
            self._try(lambda: self._airframe_into(found, number))
            if not found.empty:
                self.keep(key, found)
        if found.facts.get("Owner") and found.facts["Owner"] != "privately owned":
            self._try(lambda: self._flight_into(found, number))
        return found

    def _airframe_into(self, found: Found, number: str) -> None:
        plane = self._web(f"https://api.adsbdb.com/v0/aircraft/{quote(number)}")["response"]["aircraft"]
        owner = str(plane.get("registered_owner") or "")
        known = bool(plane.get("registered_owner_operator_flag_code")) or bool(_COMPANY.search(owner))
        kind = f"{plane.get('manufacturer', '')} {plane.get('type', '')}".strip()
        found.title, found.line = f"{kind} {number}".strip(), kind
        found.facts = {"Number": number, "Type": kind, "Owner": owner if known else "privately owned", "Registered in": str(plane.get("registered_owner_country_name") or "")}
        found.facts = {k: v for k, v in found.facts.items() if v}
        found.text = f"This is a {kind}, registered as {number}. It belongs to {owner}." if known else f"This is a {kind}, registered as {number}. It is privately owned."
        found.sources.append("adsbdb")
        if known:
            found.picture = self.picture(str(plane.get("url_photo_thumbnail") or ""))
            found.links.append(("Follow it", f"https://globe.adsb.lol/?icao={plane['mode_s'].lower()}"))

    def _flight_into(self, found: Found, number: str) -> None:
        planes = self._web(f"https://api.adsb.lol/v2/reg/{quote(number)}").get("ac") or []
        found.spots = []
        if not planes:
            found.facts["Now"] = "not in the air, or out of reach of the receivers"
            return
        now = planes[0]
        if now.get("lat") is not None:
            height = now.get("alt_baro")
            found.facts["Now"] = "on the ground" if height == "ground" else f"{height:,} feet, {round(now.get('gs', 0) * 1.852)} km/h"
            found.spots.append({"lat": now["lat"], "lon": now["lon"], "label": number})
        call = str(now.get("flight") or "").strip()
        if re.fullmatch(r"[A-Z]{3}\d[A-Z0-9]{0,4}", call):          # an airline's flight, not somebody's own
            found.facts["Flight"] = call
            route = self._web(f"https://api.adsbdb.com/v0/callsign/{quote(call)}")["response"]["flightroute"]
            for end, label in (("origin", "From"), ("destination", "To")):
                port = route[end]
                found.facts[label] = f"{port['municipality']} ({port['iata_code']})"
                found.spots.append({"lat": port["latitude"], "lon": port["longitude"], "label": port["iata_code"]})
        if "adsb.lol" not in found.sources:
            found.sources.append("adsb.lol")

    # -- every kind of one thing
    def kinds(self, name: str, most: int = 400) -> list[str]:
        """The names of all known kinds of helicopter, beetle or whatever it is, the best known first."""
        page = self.article(name)
        item = ((page or {}).get("pageprops") or {}).get("wikibase_item")
        if not item:
            return []
        out: list[str] = []
        ways = (f"?i (wdt:P31|wdt:P279)/wdt:P279* wd:{item}.", f"?i wdt:P171+ wd:{item}. ?i wdt:P105 wd:Q7432.")
        for way in ways:
            query = (f"SELECT ?l ?n WHERE {{ {{ SELECT DISTINCT ?i ?n WHERE {{ {way} ?i wikibase:sitelinks ?n. FILTER(?n > 9) }} ORDER BY DESC(?n) LIMIT {most} }} "
                     "?i rdfs:label ?l. FILTER(LANG(?l) = 'en') } ORDER BY DESC(?n)")
            try:
                got = self._web("https://query.wikidata.org/sparql", {"query": query, "format": "json"}, timeout=45.0)
                out += [row["l"]["value"] for row in got["results"]["bindings"]]
            except (OSError, ValueError, KeyError):
                continue
            if len(out) > 30:
                break
        bad = re.compile(r"^(Q\d+|list of|type of|category)|\b(accident|crash|incident|squadron|museum)\b", re.IGNORECASE)
        return [n for n in dict.fromkeys(out) if not bad.search(n)][:most]


def shop_links(thing: str) -> list[tuple[str, str]]:
    """Where to look for one to buy, and what others say about it. Opened only when pressed."""
    return [("Where to buy", f"https://www.google.com/search?udm=28&q={quote_plus(thing)}"), ("Reviews", f"https://www.google.com/search?q={quote_plus(thing + ' review rating')}")]


_ADDRESS = re.compile(r"[@/](-?\d{1,2}\.\d{2,}),(-?\d{1,3}\.\d{2,})(?:,([\d.]+)([azm]))?|#map=(\d+)/(-?\d{1,2}\.\d+)/(-?\d{1,3}\.\d+)")


def spot_in_address(address: str) -> Optional[tuple[float, float]]:
    """Where a map in the browser is looking: Google Earth, Google Maps and OpenStreetMap write it in the address."""
    if not re.search(r"(?:earth\.google|google\.[a-z.]+/maps|maps\.google|openstreetmap\.org|bing\.com/maps)", address):
        return None
    hit = _ADDRESS.search(address)
    if not hit:
        return None
    lat, lon = (hit[1], hit[2]) if hit[1] else (hit[6], hit[7])
    return (float(lat), float(lon)) if abs(float(lat)) <= 90 and abs(float(lon)) <= 180 else None
