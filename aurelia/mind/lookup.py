"""Finding things out: an encyclopedia, where an animal lives, an aircraft by its number, the news.

Only the general name of a thing leaves this computer ("lion", "Bell UH-1", "N628TS"): never a picture,
never what else is on the screen. Everything found is kept, so the same thing is asked for once.

People are left out on purpose. An aircraft that belongs to an airline, a company or a state is shown with
its owner and place. One that belongs to a private person is "privately owned", and is not followed. Neither is one held
by a company that flies nobody: behind such a name there is often one person.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, quote_plus

from ..spatial.paths import store_dir
from .fetch import get, get_json
from .places import country_name

WIKI = "https://en.wikipedia.org/w/api.php"
DAY = 86400.0
#: What is added to a name so that a jaguar on the road is not looked up as the cat.
HINT = {"car": "car", "dog": "dog breed", "cat": "cat breed", "bug": "insect", "butterfly": "butterfly", "sky": "astronomy", "screen": "software", "vehicle": "vehicle", "food": "food", "plant": "plant", "game": "video game"}
NEWS = {"animal": "(wildlife OR zoo OR conservation OR species)", "bird": "(birds OR wildlife)", "bug": "(insect OR insects)", "plant": "(plant OR garden OR species)", "dog": "dog", "cat": "cat", "game": "game", "car": "car",
        "sky": "(astronomy OR space OR NASA)"}
#: Pages of these are no answer to what a thing is: Tyre is a city in Lebanon.
_NO_THING = re.compile(r"\b(?:city|town|village|municipality|commune|county|district|surname|given name|family name|album|song|single|film|band|rapper|singer|footballer|politician|disambiguation)\b", re.IGNORECASE)
#: Where the word she says is not the one the encyclopedia uses.
CALLED = {"tyre": "tire", "number plate": "vehicle registration plate", "grille": "car grille", "badge": "car badge"}
#: What is never put on somebody's screen unasked, whatever name led there.
_NOT_SHOWN = re.compile(r"\b(?:porn\w*|erotic\w*|hentai|sex (?:act|position|toy|worker)s?|adult (?:film|website|video)s?|fetish)\b", re.IGNORECASE)
LIVING = {"animal", "bug", "plant", "bird"}
log = logging.getLogger("aurelia.mind")
TAIL = re.compile(r"\b(N[1-9]\d{0,4}[A-HJ-NP-Z]{0,2}|(?:G|D|F|I)-[A-Z]{4}|(?:C-[FG][A-Z]{3})|(?:VH|EC|EI|PH|OO|OE|HB|LN|SE|OY|OH|TC|SU|9V|HS|VT|JA|HL|A6|A7|HZ|ZK|ZS|XA|PP|PR|PT|LV|CC)(?:-[A-Z0-9]{3,5}|(?=[A-Z]*\d)[A-Z0-9]{3,5})|B-(?:[A-Z]{3}|\d{4}|\d{3}[A-Z]))\b")
_PUBLIC = re.compile(r"\b(air ?lines?|airways|air force|air ambulance|cargo|university|college|police|sheriff|coast guard|coastguard|navy|army|marine corps|government|ministry|state of|county of|city of|department of|nasa|federal|hospital|red cross|fire service|forest service|museum|foundation|air methods|lufthansa|klm)\b", re.IGNORECASE)
_COMPANY = re.compile(r"\b(llc|inc|ltd|limited|corp(?:oration)?|company|gmbh|ag|sa|plc|bank|trust(?:ee)?|leasing|holdings?|group|partners|lp|llp)\b", re.IGNORECASE)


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
    origins: dict[str, Any] = field(default_factory=dict)       # fact -> who says so, and when that was asked

    def says(self, who: str, at: float = 0.0) -> None:
        """The facts that came just now are from there."""
        for label in self.facts:
            self.origins.setdefault(label, [who, at or time.time()])

    @property
    def empty(self) -> bool:
        return not (self.text or self.facts or self.news or self.spots)


def sentences(text: str, most: int = 2, chars: int = 300) -> str:
    """The first sentences, without what stands in brackets."""
    text = re.sub("[\u200b-\u200f\u2060\ufeff]", "", text)
    plain = re.sub(r"\s*\((?:[^()]|\([^()]*\))*\)", "", text)
    plain = " ".join(plain.split())
    parts = re.split(r"(?<=[a-z0-9\]%)\"'”][.!?])\s+(?=[A-Z0-9“\"])", plain)
    out = ""
    for part in parts[:most]:
        if out and len(out) + len(part) > chars:
            break
        out = f"{out} {part}".strip()
    return out if len(out) <= chars * 1.6 else out[:chars].rsplit(" ", 1)[0] + "…"


def spoken(text: str, most: int = 150) -> str:
    """One sentence as one would say it: a long one ends where its first thought does."""
    said = sentences(text, 1, 400)
    if len(said) <= most:
        return said
    ends = [m.start() for m in re.finditer(r",? (?:such as|while|including|although|whereas) ", said) if 60 <= m.start() <= most][:1] or [m.start() for m in re.finditer(", ", said) if 60 <= m.start() <= most]
    return said[:ends[-1]].rstrip(" ,;") + "." if ends else said


def brief(title: str, most: int = 70) -> str:
    """A page's or a paper's name without all it says about itself: "BBC News - Breaking news, video …" is BBC News."""
    first = re.split(r"\s+[-–—|·:]\s+", title.strip())[0]
    return (first if len(first) > 2 else title.strip())[:most]


class Lookup:
    """``web`` is what asks the internet, so that tests need none."""

    def __init__(self, web: Callable[..., Any] = get_json, raw: Callable[..., bytes] = get, folder: Optional[Path] = None) -> None:
        self._web, self._raw, self._folder = web, raw, folder
        self.raw = raw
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
        if not like and (" " in name or sort not in ("car", "screen", "game")):          # the page of that very name, or where it leads: "ladybug" is a beetle first
            try:
                page = self._web(f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote((name[:1].upper() + name[1:]).replace(' ', '_'), safe='')}", pause=0.2)
                if page.get("type") == "standard" and page.get("extract") and not (name.islower() and sort not in ("place", "scene", "game", "") and _NO_THING.search(page.get("description", ""))):
                    spot = page.get("coordinates")
                    return {"title": page["title"], "description": page.get("description", ""), "extract": page["extract"], "fullurl": page["content_urls"]["desktop"]["page"],
                            "thumbnail": page.get("thumbnail") or {}, "coordinates": [spot] if spot else [], "pageprops": {"wikibase_item": page.get("wikibase_item", "")}}
            except (OSError, ValueError, KeyError, TypeError) as error:
                if getattr(error, "code", 0) != 404:
                    raise
        pages = sorted((self._web(WIKI, ask, pause=0.2).get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))
        pages = [p for p in pages if "disambiguation" not in (p.get("pageprops") or {}) and not p.get("title", "").startswith("List of")]
        if name.islower() and sort not in ("place", "scene", "game", ""):
            pages = [p for p in pages if not _NO_THING.search(p.get("description", ""))]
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
            if not held.text:
                self._try(lambda: self._second_into(held))
            if sort in LIVING or sort not in ("car", "scene", "screen", "sky", "place", "vehicle", "food", "own", "game"):
                self._try(lambda: self._range_into(held))
            if "Wikipedia" in held.sources:         # the shorter answer of the second source is not kept: next time it is asked again
                self.keep(key, held)
        if _NOT_SHOWN.search(f"{held.line} {held.text[:300]}"):
            held = Found(name, sort, name)
        if news:
            held.news = self.news_of(name, sort)
        return held

    @staticmethod
    def _try(work: Callable[[], None]) -> None:
        try:
            work()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, ET.ParseError):
            pass

    def around(self, lat: float, lon: float, most: int = 4) -> list[str]:
        """What the encyclopedia knows within ten kilometres of a point, nearest first."""
        try:
            said = self._web(WIKI, {"action": "query", "list": "geosearch", "gscoord": f"{lat:.4f}|{lon:.4f}", "gsradius": 10000, "gslimit": most, "format": "json"}, pause=0.2)
            return [_short(str(row["title"])) for row in (said.get("query") or {}).get("geosearch") or []]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _second_into(self, found: Found) -> None:
        """What the encyclopedia says, by way of DuckDuckGo, for when the encyclopedia itself is not to be had."""
        said = self._web("https://api.duckduckgo.com/", {"q": f"{CALLED.get(found.name, found.name)} {HINT.get(found.sort, '') if found.sort in ('car', 'game') else ''}".strip(), "format": "json", "skip_disambig": 1, "no_html": 1})
        if not said.get("AbstractText") or said.get("Type") not in ("A", "") or found.name.islower() and found.sort not in ("place", "scene", "game", "") and _NO_THING.search(sentences(said["AbstractText"], 1, 160)):
            return
        found.title, found.text, found.page = str(said.get("Heading") or found.name)[:120], said["AbstractText"][:4000], str(said.get("AbstractURL") or "")
        box = said.get("Infobox")
        for row in (box.get("content") or [] if isinstance(box, dict) else [])[:14]:
            if row.get("data_type") == "string" and isinstance(row.get("value"), str) and len(found.facts) < 6 and row.get("label"):
                found.facts[str(row["label"])[:30]] = row["value"][:90]
        found.says(str(said.get("AbstractSource") or "the web")[:30])
        if str(said.get("Image") or "").startswith("/"):
            found.picture = self.picture(f"https://duckduckgo.com{said['Image']}")
        found.sources.append(f"{str(said.get('AbstractSource') or 'the web')[:30]}, by DuckDuckGo")
        if found.page.startswith("https://"):
            found.links.append(("Encyclopedia", found.page))
        found.links.append(("Pictures", f"https://commons.wikimedia.org/w/index.php?search={quote_plus(found.title)}&ns6=1"))
        found.related = [str(t.get("Text", "")).split(" - ")[0][:60] for t in said.get("RelatedTopics") or [] if t.get("Text")][:5]

    def _article_into(self, found: Found) -> None:
        page = self.article(CALLED.get(found.name, found.name), found.sort)
        if not page or page["title"].startswith("List of "):        # where a name leads that has no page of its own
            return
        if found.name.islower() and " " in found.name and page["title"][:1].isupper() and all(w[:1].isupper() for w in page["title"].split(" (")[0].split()) and page["title"].lower() != found.name:
            return                          # a snowy mountain is not the Snowy Mountains in Australia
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
              ("P495", "From"), ("P17", "Country"), ("P1092", "Number made"), ("P2043", "Length"), ("P2048", "Height"), ("P2067", "Mass"), ("P2052", "Top speed"), ("P2250", "Lives"), ("P404", "Game mode"), ("P136", "Genre"))

    def _facts_into(self, found: Found, item: str) -> None:
        said = self._web("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": item, "props": "claims", "format": "json"}, pause=0.2)
        claims, names, wanted = said["entities"][item]["claims"], [], {}
        for prop, label in self._FACTS:
            if label in ("Mass", "Length", "Height", "Since") and found.sort in LIVING | {"sky"}:
                continue                    # often of a newborn, or in units nobody says
            for claim in claims.get(prop, [])[:1]:
                value = (claim.get("mainsnak", {}).get("datavalue") or {}).get("value")
                if isinstance(value, dict) and "id" in value:
                    names.append(value["id"])
                    wanted[label] = ("item", value["id"])
                elif isinstance(value, dict) and "time" in value and value["time"][:1] == "-":
                    continue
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
            found.says("Wikidata")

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
        ask = {"taxonKey": kind["usageKey"], "hasCoordinate": "true", "hasGeospatialIssue": "false", "basisOfRecord": "HUMAN_OBSERVATION", "occurrenceStatus": "PRESENT", "limit": 100}

        def some(more: dict) -> tuple[int, list[dict]]:
            try:
                got = self._web("https://api.gbif.org/v1/occurrence/search", {**ask, **more}, timeout=8.0)
                return int(got.get("count") or len(got.get("results", []))), got.get("results", [])
            except (OSError, ValueError):
                return 0, []
        # Each part of the world is asked for itself: the first hundred of all would come from one country.
        lands = ("AFRICA", "ASIA", "EUROPE", "NORTH_AMERICA", "SOUTH_AMERICA", "OCEANIA")
        with ThreadPoolExecutor(len(lands)) as pool:
            by_land = list(pool.map(lambda land: some({"continent": land}), lands))
            everywhere = sum(count for count, _ in by_land)
            for count, rows in by_land:
                if len(rows) < 5 or count < 500 and count < everywhere / 50:
                    continue                # a few in a zoo are not where it lives
                for row in rows:
                    lat, lon = row.get("decimalLatitude"), row.get("decimalLongitude")
                    if lat is not None and lon is not None:
                        cells.setdefault((round(lat / 6), round(lon / 6)), {"lat": round(lat, 2), "lon": round(lon, 2), "label": (country_name(row.get("countryCode") or "") or row.get("country") or found.name).split(",")[0][:60]})
        found.spots = list(cells.values())[:36]
        if found.spots:
            found.facts["Seen in"] = ", ".join(list(dict.fromkeys(s["label"] for s in found.spots))[:6])
            found.says("GBIF")
            found.sources.append("GBIF")
            found.links.append(("All sightings", f"https://www.gbif.org/species/{kind['usageKey']}"))

    # -- the news
    def news(self, about: str, most: int = 5, only: str = "") -> list[dict[str, str]]:
        """What was written lately. Kept for two hours."""
        key = f"news|{about.lower()}"
        held = self.kept(key, 2 / 24)
        if held:
            return held.news
        found = Found(about)
        self._try(lambda: self._news_into(found, about, most, only))
        if found.news:
            self.keep(key, found)
        return found.news

    def news_of(self, name: str, sort: str = "") -> list[dict[str, str]]:
        """What has the thing's own name in its headline."""
        return self.news(f'"{name}" {NEWS.get(sort, "")}'.strip(), only=name)

    def _news_into(self, found: Found, about: str, most: int, only: str = "") -> None:
        body = self._raw(f"https://news.google.com/rss/search?q={quote(about)}&hl=en-US&gl=US&ceid=US:en")
        if b"<!DOCTYPE" in body[:2000] or b"<!ENTITY" in body[:2000]:
            return
        seen: set[str] = set()
        for item in ET.fromstring(body).iter("item"):
            source, title = (item.findtext("source") or "").strip(), html.unescape(item.findtext("title") or "").strip()
            title = title.removesuffix(f" - {source}").strip()
            # "lion" is not the mountain lion, nor the one in a team's name.
            if only and not re.search(rf"(?<!mountain )(?<!sea )\b{re.escape(only)}(?:e?s)?\b", title, re.IGNORECASE):
                continue
            slot = re.sub(r"[^a-z]", "", title.lower())[:40]
            if title and slot not in seen:
                seen.add(slot)
                found.news.append({"title": title[:200], "link": (item.findtext("link") or "")[:600], "source": brief(source), "at": (item.findtext("pubDate") or "")[5:16].strip()})
            if len(found.news) >= most:
                break

    # -- for a deeper look
    def _once(self, key: str, days: float, work: Callable[[Found], None]) -> Found:
        found = self.kept(key, days)
        if found is None:
            found = Found(key)
            self._try(lambda: work(found))
            if found.facts:
                self.keep(key, found)
        return found

    def weather_on(self, lat: float, lon: float, day: Any) -> str:
        """What the weather was at a place on a day gone by, from measurements."""
        def work(found: Found) -> None:
            daily = self._web("https://archive-api.open-meteo.com/v1/archive", {"latitude": round(lat, 2), "longitude": round(lon, 2), "start_date": f"{day}", "end_date": f"{day}", "timezone": "auto",
                                                                                 "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max"})["daily"]
            code, warm, cold, wet, wind = (daily[k][0] for k in ("weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "wind_speed_10m_max"))
            if warm is None:
                return
            sky = next(said for least, said in ((95, "thunderstorms"), (85, "snow showers"), (80, "showers"), (71, "snow"), (61, "rain"), (51, "drizzle"), (45, "fog"), (3, "overcast"), (2, "partly cloudy"), (0, "clear")) if (code or 0) >= least)
            found.facts = {"said": f"{sky}, {cold:.0f} to {warm:.0f} °C" + (f", {wet:.0f} mm of rain" if (wet or 0) >= 1 else "") + (f", wind up to {wind:.0f} km/h" if (wind or 0) >= 35 else "")}
        return self._once(f"weather|{lat:.1f},{lon:.1f}|{day}", 3650, work).facts.get("said", "")

    def car_safety(self, make: str, model: str, year: int) -> dict[str, str]:
        """Recalls and crash-test stars of one model year, from the American road safety office."""
        def work(found: Found) -> None:
            recalls = self._web("https://api.nhtsa.gov/recalls/recallsByVehicle", {"make": make, "model": model, "modelYear": year})
            rows = recalls.get("results") or []
            found.facts["Recalls"] = f"{len(rows)} for the {year} model" + (f", the last about {rows[0].get('Component', '').lower().split(':')[0]}" if rows and rows[0].get("Component") else "") if rows else f"none on file for the {year} model"
            tested = self._web(f"https://api.nhtsa.gov/SafetyRatings/modelyear/{year}/make/{quote(make)}/model/{quote(model)}").get("Results") or []
            if tested:
                stars = (self._web(f"https://api.nhtsa.gov/SafetyRatings/VehicleId/{int(tested[0]['VehicleId'])}").get("Results") or [{}])[0].get("OverallRating", "")
                if str(stars).isdigit():
                    found.facts["Crash test"] = f"{stars} of 5 stars"
        return self._once(f"safety|{make}|{model}|{year}".lower(), 30, work).facts

    def open_pictures(self, name: str, sort: str = "", most: int = 30) -> list[dict]:
        """Openly licensed pictures of that name, with who made them and when: for finding out whether one is a copy of another."""
        import cv2
        import numpy
        hint = "" if name[:1].isupper() and " " in name else HINT.get(sort, "")
        plain = lambda value: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str((value or {}).get("value", "")))).split())       # noqa: E731
        rows: list[dict] = []

        def get(page: dict) -> Optional[dict]:
            info = page["imageinfo"][0]
            try:
                picture = cv2.imdecode(numpy.frombuffer(self._raw(info["thumburl"]), numpy.uint8), cv2.IMREAD_COLOR)
            except Exception as error:          # one that cannot be had does not cost the others
                log.debug("A picture could not be fetched: %s", error)
                return None
            if picture is None or min(picture.shape[:2]) < 80:
                return None
            more = info.get("extmetadata") or {}
            return {"title": re.sub(r"^File:|\.\w{3,4}$", "", page.get("title", ""))[:140], "picture": picture, "page": info.get("descriptionurl", ""), "by": plain(more.get("Artist"))[:80],
                    "when": plain(more.get("DateTimeOriginal"))[:40], "licence": plain(more.get("LicenseShortName"))[:40]}

        def work() -> None:
            pages = self._web("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": min(50, most), "gsrsearch": f'"{name}" {hint} filetype:bitmap'.replace("  ", " "),
                                                                           "prop": "imageinfo", "iiprop": "url|extmetadata", "iiextmetadatafilter": "Artist|DateTimeOriginal|LicenseShortName", "iiurlwidth": 320})["query"]["pages"].values()
            with ThreadPoolExecutor(3) as pool:
                rows.extend(row for row in pool.map(get, sorted(pages, key=lambda p: p.get("index", 99))[:most]) if row)
        self._try(work)
        return rows

    def pictures(self, name: str, sort: str = "", most: int = 4) -> list[Any]:
        """Other pictures of it, small, for comparing."""
        import cv2
        import numpy
        out: list[Any] = []

        # "Aston Martin DB5" says it all, and a word like "vehicle" beside it finds nothing; "jaguar" does need its hint.
        hint = "" if name[:1].isupper() and " " in name else HINT.get(sort, "")

        def add(page: dict) -> None:
            picture = cv2.imdecode(numpy.frombuffer(self._raw(page["imageinfo"][0]["thumburl"]), numpy.uint8), cv2.IMREAD_COLOR)
            if picture is not None and min(picture.shape[:2]) >= 80:
                out.append(picture)

        def work() -> None:
            pages = self._web("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": most + 3, "gsrsearch": f'"{name}" {hint} filetype:bitmap'.replace("  ", " "),
                                                                           "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 320})["query"]["pages"].values()
            for page in sorted(pages, key=lambda p: p.get("index", 99)):
                if len(out) < most:
                    self._try(lambda: add(page))        # one that cannot be had does not cost the others
        self._try(work)
        return out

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
        if found.facts.get("Owner") and found.facts["Owner"] not in ("privately owned", "held by a company"):
            self._try(lambda: self._flight_into(found, number))
        return found

    def _airframe_into(self, found: Found, number: str) -> None:
        plane = self._web(f"https://api.adsbdb.com/v0/aircraft/{quote(number)}")["response"]["aircraft"]
        owner = str(plane.get("registered_owner") or "")
        known = bool(re.fullmatch(r"[A-Z]{3}", str(plane.get("registered_owner_operator_flag_code") or ""))) or bool(_PUBLIC.search(owner))
        kind = f"{plane.get('manufacturer', '')} {plane.get('type', '')}".strip()
        found.title, found.line = f"{kind} {number}".strip(), kind
        held = "held by a company" if _COMPANY.search(owner) else "privately owned"
        found.facts = {"Number": number, "Type": kind, "Owner": owner if known else held, "Registered in": str(plane.get("registered_owner_country_name") or "")}
        found.facts = {k: v for k, v in found.facts.items() if v}
        found.text = f"This is a {kind}, registered as {number}. It belongs to {owner}." if known else f"This is a {kind}, registered as {number}. It is {held}."
        found.sources.append("adsbdb")
        found.says("adsbdb")
        page: dict = {}
        self._try(lambda: page.update(self.article(re.sub(r"[ -]\d{3,4}[A-Z]*$", "", kind), "vehicle") or {}))
        found.picture = self.picture((page.get("thumbnail") or {}).get("source", ""))           # one of its type, not this very one
        if page.get("description"):
            found.line = f"{kind}: {page['description']}"[:200]
            found.links.append((f"About the {page['title']}"[:40], page.get("fullurl", "")))
        if known:
            found.links.append(("Follow it", f"https://globe.adsb.lol/?icao={plane['mode_s'].lower()}"))

    def _flight_into(self, found: Found, number: str) -> None:
        planes = self._web(f"https://api.adsb.lol/v2/reg/{quote(number)}").get("ac") or []
        found.spots = []
        for label in ("Now", "Flight", "From", "To"):       # of a moment ago, or of nothing
            found.facts.pop(label, None)
            found.origins.pop(label, None)
        if not planes:
            found.facts["Now"] = "not in the air, or out of reach of the receivers"
            found.says("adsb.lol")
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
        found.says("adsb.lol")
        if "adsb.lol" not in found.sources:
            found.sources.append("adsb.lol")

    # -- every kind of one thing
    def kinds(self, name: str, sort: str = "", most: int = 400) -> list[str]:
        """The names of all known kinds of helicopter, beetle or whatever it is, the best known first."""
        out: list[str] = []
        for way in ((self._kinds_alive, self._kinds_made) if sort in LIVING else (self._kinds_known, self._kinds_made, *((self._kinds_alive,) if not sort else ()))):
            try:
                out = way(name, most)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if len(out) >= 8:
                break
        bad = re.compile(r"^(list of|type of|category|index of|history of)|\b(accident|crash|incident|squadron|museum|disaster|shootdown)\b", re.IGNORECASE)
        return [n for n in dict.fromkeys(out) if n.lower() != name.lower() and not bad.search(n)][:most]

    def _kinds_alive(self, name: str, most: int) -> list[str]:
        """Species under this group, those seen most often first, from iNaturalist."""
        groups = self._web("https://api.inaturalist.org/v1/taxa", {"q": name, "per_page": 5, "is_active": "true"}, pause=0.5)["results"]
        group = next((g for g in groups if g.get("observations_count", 0) > 500 and g.get("rank_level", 0) > 10), None)
        if group is None:
            return []
        rows = self._web("https://api.inaturalist.org/v1/observations/species_counts", {"taxon_id": group["id"], "per_page": min(500, most), "verifiable": "true"}, pause=0.5, timeout=20.0)["results"]
        names = [row["taxon"].get("preferred_common_name") or row["taxon"].get("name", "") for row in rows]
        return [n[:1].upper() + n[1:] for n in names if n]

    def _kinds_known(self, name: str, most: int) -> list[str]:
        """Everything Wikidata files under this class, what most languages write about first."""
        if not re.fullmatch(r"[\w '-]{2,60}", name):
            return []
        def asked(query: str) -> list[dict]:
            return self._web("https://query.wikidata.org/sparql", {"query": query, "format": "json"}, pause=1.0, timeout=20.0)["results"]["bindings"]
        found = asked(f'''SELECT ?class WHERE {{ ?class rdfs:label "{name.lower()}"@en ; wikibase:sitelinks ?m . FILTER EXISTS {{ ?class wdt:P279 [] }} }} ORDER BY DESC(?m) LIMIT 1''')
        if not found:
            return []
        of = "wd:" + found[0]["class"]["value"].rsplit("/", 1)[-1]
        out: dict[str, int] = {}
        # First what is filed under it as a kind, then single ones, such as each famous bridge. Together they take too long.
        for path, least in (("wdt:P279|wdt:P279/wdt:P279|wdt:P279/wdt:P279/wdt:P279", 4), ("wdt:P31", 14)):
            try:
                rows = asked(f"""SELECT ?label (MAX(?s) AS ?n) WHERE {{ ?x {path} {of} ; wikibase:sitelinks ?s . FILTER(?s > {least}) MINUS {{ ?x wdt:P31 wd:Q5 }}
                             ?x rdfs:label ?label . FILTER(LANG(?label) = "en") }} GROUP BY ?label ORDER BY DESC(?n) LIMIT {int(most)}""")
            except (OSError, ValueError, KeyError) as error:
                log.info("Wikidata on %s: %s", name, error)
                continue
            for row in rows:
                out.setdefault(row["label"]["value"], int(float(row["n"]["value"])))
            if len(out) >= 60:
                break
        return sorted(out, key=lambda label: -out[label])[:most]

    def _kinds_made(self, name: str, most: int) -> list[str]:
        """Pages of the encyclopedia whose short description says that they are one, the most linked to first."""
        out, more = [], {}
        ask = {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": f'"{name}" -intitle:"list of" -intitle:{name.split()[-1]}s', "gsrsort": "incoming_links_desc", "gsrlimit": 500, "prop": "description"}
        is_one = re.compile(rf"\b{re.escape(name)}s?\b(?! (?:pilot|manufacturer|company|component|part|operator|unit|base|squadron|museum|designer|maker|player|type|rotor|crash|in|at))", re.IGNORECASE)
        for _ in range(3):
            got = self._web(WIKI, {**ask, **more}, pause=0.3, timeout=20.0)
            pages = sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 9999))
            out += [re.sub(r"\s*\(.*?\)$", "", p["title"]) for p in pages if is_one.search(p.get("description", "")) and not re.search(r"\b(racer|rider|driver|engineer|brand|born|\d{4}\s*[–-]\s*\d{4}\))", p.get("description", "")) and re.search(r"[A-Z0-9]", p["title"][1:])]
            more = got.get("continue") or {}
            if not more or len(out) >= most:
                break
        return out


def shop_links(thing: str) -> list[tuple[str, str]]:
    """Where to look for one to buy, and what others say about it. Opened only when pressed."""
    return [("Where to buy", f"https://www.google.com/search?udm=28&q={quote_plus(thing)}"), ("Reviews", f"https://www.google.com/search?q={quote_plus(thing + ' review rating')}")]


_ADDRESS = re.compile(r"[@/](-?\d{1,2}\.\d{2,}),(-?\d{1,3}\.\d{2,})(?:,([\d.]+)([azm]))?|#map=(\d+)/(-?\d{1,2}\.\d+)/(-?\d{1,3}\.\d+)")


def _short(title: str) -> str:
    return title.split(" (")[0][:40]


def spot_in_address(address: str) -> Optional[tuple[float, float]]:
    """Where a map in the browser is looking: Google Earth, Google Maps and OpenStreetMap write it in the address."""
    if not re.search(r"(?:earth\.google|google\.[a-z.]+/maps|maps\.google|openstreetmap\.org|bing\.com/maps)", address):
        return None
    hit = _ADDRESS.search(address)
    if not hit:
        return None
    lat, lon = (hit[1], hit[2]) if hit[1] else (hit[6], hit[7])
    return (float(lat), float(lon)) if abs(float(lat)) <= 90 and abs(float(lon)) <= 180 else None
