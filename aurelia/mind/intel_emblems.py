"""Flags, builder's plates, railway initials and the numbers machines bear: whose they are, who built them, where and when.

A flag comes with ``on="flag"``: its code as the text ("BR"), or no text and its picture. A builder's plate gives itself away by what it
says: works, locomotives, a works number. Names and numbers on a locomotive or a carriage are railways' names and numbers.

What is told is either on the plate itself or stands in the encyclopedia, and there beside the same name or number. A works number that no
article names is shown as what it is, a number, and nothing is made of it.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import date
from difflib import SequenceMatcher
from typing import Any, Optional
from urllib.parse import quote

from . import flags
from .intel import Finding, Piece, Tools
from .lookup import sentences
from .places import country_name, find, heart_of, plain
from .premises import says_whose
from .tongues import SPOKEN

log = logging.getLogger(__name__)

#: Words of the trade as they stand on plates. A reader that gets a letter of them wrong is put right by them.
_TRADE = frozenset("""locomotive locomotives locomotiva lokomotivfabrik lokomotivbau lokomotiv locomotora works engine engineering engineers builders maschinenbau maschinenfabrik waggonfabrik wagenbauanstalt
            werke werk ateliers constructions mecaniques officine meccaniche costruzioni foundry manufacturing company limited brothers shipyard shipbuilding shipbuilders werft varv talleres oficinas
            fabrica usine strojirny fabryka zavod завод motors railway railroad""".split())
#: With one of these on it, it is a builder's plate wherever it is.
_BUILDER = re.compile(r"\b(?:locomotives? works?|engine works|engineering works|iron ?works|car works|carriage (?:and|&) wagon|lokomotiv\w*|locomotiv\w+|locomotora\w*|maschinenbau\w*|maschinenfabrik\w*|waggon\w+|waggonbau|ateliers (?:de )?construct\w*|"
                      r"officine meccaniche|ship ?build\w+|shipyards?|werft|schiffswerft|strojírny|strojirny|паровозостроительный|вагоностроительный)\b", re.IGNORECASE)
#: On a machine these are enough.
_MAYBE = re.compile(r"\b(?:works|werke?|ateliers|officine|foundry|builders?|built|gebaut|construct\w*|fabri\w+|manufact\w+|engineer\w+|motors|& (?:co|sons|söhne|cie|figli)|ltd|limited|gmbh)\b", re.IGNORECASE)
_NOISE = re.compile(r"\b(?:no|nr|nº|n°|number|works number|serial|fabr?\.? ?n\w?\.?|built(?: by)?|builders?|made (?:in|by)|year|baujahr|bj|gebaut|date|patent\w*|type|typ|class|tipo)\b\.?:?", re.IGNORECASE)
_RAIL = re.compile(r"\b(?:rail(?:way|road|ways|roads)?|railcar|tramway|locomotives?|trains?|rolling stock|ferrovi\w+|estrada de ferro|ferrocarril\w*|chemins? de fer|eisenbahn\w*|bahn|spoorweg\w*|järnväg\w*|rautati\w+|kolej\w*|železni\w+|logistics)\b", re.IGNORECASE)
_MADE = re.compile(r"\b(?:manufactur\w+|builders?|built|maker|company|works|factory|engineering|shipyard|shipbuild\w+|produc\w+|foundry|firm)\b", re.IGNORECASE)
_RAILBORNE = re.compile(r"\b(?:train|tram|locomotive|railcar|carriage|engine|wagon)\b", re.IGNORECASE)
_MACHINE = re.compile(r"\b(?:train|tram|locomotive|railcar|carriage|engine|wagon|boat|ship|truck|tractor|crane|bus)\b", re.IGNORECASE)
LIKE = 0.72                             # so like a page's title a misread name has to be


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if piece.plate:
        return None
    if piece.on == "flag":
        return _flag(piece, tools)
    text = " ".join((piece.text or " ".join(piece.lines)).split())
    if not text:
        return None
    mended = _mended(text)
    machine = bool(_MACHINE.search(f"{piece.on} {piece.carrier_is}"))
    if _BUILDER.search(mended) or machine and _MAYBE.search(mended):
        return _builder(piece, mended, tools)
    if not _RAILBORNE.search(f"{piece.on} {piece.carrier_is}"):
        return None
    if re.fullmatch(r"(?:[A-Z]{1,3}[ .-]?)?\d[\d ./-]{1,8}", text):
        return _number(piece, text, tools)
    if 2 < len(re.findall(r"[^\W\d_]", text)) and len(text.split()) <= 6:
        return _railway(piece, text, tools)
    return None


# -- flags
def _flag(piece: Piece, tools: Tools) -> Optional[Finding]:
    code = piece.text.strip().upper()
    if code and code not in flags.drawn():
        return None
    like: tuple[str, ...] = ()
    if not code:
        if piece.picture is None or not getattr(piece.picture, "size", 0):
            return None
        code, _, like = flags.name(piece.picture, getattr(tools, "eyes", None), piece.country)
    if not code:
        return Finding("Flag", "A flag", rows={"It may be": " or ".join(like)} if like else {}, line="Which one cannot be told from here.", sure=False)
    name = flags.name_of(code)
    found = Finding("Flag", name, rows={"Flag of": name})
    land = code[:2] if code != "EU" else ""
    here = piece.country.upper()
    if land and here:
        home = land == here
        found.rows["This video"] = f"is in {country_name(here)}"
        found.ties.append(f"flag of the country the video is in, {country_name(here)}" if home else f"not the flag of {country_name(here)}, where the video is")
    spot = heart_of(country_name(land)) if land else None
    if spot is not None:
        found.rows["Largest city"] = spot.name
        found.spots.append({"lat": spot.lat, "lon": spot.lon, "label": f"{spot.name}, {name}"})
    page = _page(tools, f"Flag of {flags._the(name)}", lambda p: plain(p["title"]).startswith("flag of") and plain(name).split()[-1] in plain(p["title"]))
    if page:
        _from(page, found)
    return found


# -- builder's plates
def _mended(text: str) -> str:
    """"BALDWIH LOCOM0TIVE WDRKS": the words of the trade are known, and the rest is left as it was read."""
    out = []
    for word in text.split():
        bare = re.sub(r"[^\w]", "", word)
        low = plain(bare).replace("0", "o").replace("1", "i").replace("5", "s")
        if len(low) >= 5 and plain(bare) not in _TRADE and re.search(r"[^\W\d]{2}", bare):
            best = low if low in _TRADE else max(sorted(_TRADE), key=lambda one: SequenceMatcher(None, low, one, autojunk=False).ratio())
            if SequenceMatcher(None, low, best, autojunk=False).ratio() >= 0.79 and abs(len(best) - len(low)) <= 2:
                word = word.replace(bare, best.upper() if bare.isupper() or not bare.islower() else best)
        out.append(word)
    return " ".join(out)


def plate(text: str) -> dict[str, str]:
    """What a builder's plate says: who, which works number, which year. Only what stands there."""
    numbers = re.findall(r"(?<![\w.,/])\d{2,6}(?![\w,/])", text)
    now = date.today().year
    years = [n for n in numbers if len(n) == 4 and 1825 <= int(n) <= now]
    # "1921" by itself may be either: with a word for it, or beside another number, it is the year.
    year = next((n for n in years if re.search(rf"\b(?:built|gebaut|year|baujahr|bj|anno|date)\b\.?:? ?(?:in )?{n}\b", text, re.IGNORECASE)), "") or (years[-1] if years and len(numbers) > 1 else "")
    rest = [n for n in numbers if n != year]
    labelled = re.search(r"\b(?:no|nr|nº|n°|number|serial|fabr)\.?:? ?(\d{2,6})\b", text, re.IGNORECASE)
    number = labelled[1] if labelled else max(rest, key=len, default="")
    either = number if number in years and not labelled else ""
    words = _NOISE.sub(" ", re.sub(r"\d[\d.,/]*", " | ", text))
    parts = [" ".join(part.split()).strip(" .,:;·-–|") for part in words.split("|")]
    parts = [part for part in parts if len(re.findall(r"[^\W\d_]", part)) > 2]
    who = next((part for part in parts if _BUILDER.search(part) or _MAYBE.search(part)), parts[0] if parts else "")
    return {key: value for key, value in (("who", re.sub(r"^(?:the|le|die) ", "", who, flags=re.IGNORECASE)), ("number", "" if either else number), ("either", either), ("year", year), ("rest", " ".join(part for part in parts if part != who))) if value}


def _builder(piece: Piece, text: str, tools: Tools) -> Optional[Finding]:
    said = plate(text)
    who = said.get("who", "")
    if not who or not says_whose(who):
        return None
    found = Finding("Builder's plate", _title(who), sure=False)
    found.rows.update({label: said[key] for key, label in (("number", "Works number"), ("year", "Year"), ("either", "Year or number")) if key in said})
    core = _core(who)
    page = _page(tools, who, lambda p: _MADE.search(f"{p.get('description', '')} {p.get('extract', '')[:400]}") and _like(core, _core(p["title"])))
    if page:
        found.name, found.sure = page["title"], True
        _from(page, found)
        place = next(iter(page.get("coordinates") or []), None)
        if place:
            found.spots.append({"lat": place["lat"], "lon": place["lon"], "label": page["title"]})
        else:
            # "located in Philadelphia, Pennsylvania": the first town its article names is where the works stood.
            town = next((one for one in find(f"{said.get('rest', '').title()}. {page.get('extract', '')[:700]}") if one.country and one.name != country_name(one.country)), None)
            if town is not None:
                found.rows["Works at"] = f"{town.name}, {country_name(town.country)}"
                found.spots.append({"lat": town.lat, "lon": town.lon, "label": f"{page['title']}, {town.name}"})
    _proof(found, tools, said.get("number", ""), _core(found.name), piece)
    if piece.carrier_is:
        found.ties.append(f"on the {piece.carrier_is}")
    found.ties += [f"same machine as {other}" for other in piece.beside[:2] if other and other not in text]
    return found if page or len(said) > 1 and {"number", "year", "either"} & set(said) else None


def _proof(found: Finding, tools: Tools, number: str, name: str, piece: Piece) -> None:
    """An article that has this number and this name side by side says which class the machine is of."""
    if len(re.sub(r"\D", "", number)) < 3 or not name:
        return
    for row in _search(tools, f'"{number}" {name} locomotive', 6):
        snippet = html.unescape(re.sub(r"<[^>]+>", "", str(row.get("snippet", ""))))
        if re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d.,]\d|\d)", snippet) and plain(name.split()[0]) in plain(f"{snippet} {row['title']}"):
            found.rows["Named in"] = str(row["title"])[:60]
            found.links.append(("Article", f"https://en.wikipedia.org/wiki/{quote(str(row['title']).replace(' ', '_'))}"))
            if "Wikipedia" not in found.sources:
                found.sources.append("Wikipedia")
            return


# -- railways, and the numbers of what they run
def _railway(piece: Piece, text: str, tools: Tools) -> Optional[Finding]:
    if not says_whose(text):
        return None
    land = country_name(piece.country) if piece.country else ""
    short = text.replace(".", "").replace(" ", "")
    initials = short.isupper() and len(short) <= 6
    name = short if initials else text

    def fits(page: dict) -> bool:
        words = f"{page['title']} {page.get('extract', '')[:900]}"
        if not _RAIL.search(f"{page['title']} {page.get('description', '')} {page.get('extract', '')[:900]}"):
            return False
        if land and land.lower() not in f"{words} {page.get('description', '')}".lower() and not page.get("tongue"):
            return False                        # ABC ran trains in three countries
        return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", words)) if initials else plain(name) in plain(page["title"])
    page = _page(tools, f"{name} railway {land}".strip(), fits)
    if page is None and piece.country:
        tongue = SPOKEN.get(piece.country.upper(), "").split(" ")[0]
        if tongue and tongue != "en":
            page = _page(tools, f"{name}", lambda p: fits({**p, "tongue": tongue}), tongue)
    if page is None:
        return None
    # Found in the encyclopedia of another language only, that it is a railway of this country goes unsaid there: of bare initials that is not certain.
    found = Finding("Railway", page["title"], rows={"On the side": text}, sure=not initials or page["tongue"] == "en")
    _from(page, found, tools, piece.country)
    spot = next(iter(page.get("coordinates") or []), None)
    if spot:
        found.spots.append({"lat": spot["lat"], "lon": spot["lon"], "label": page["title"]})
    if initials and plain(page["title"]) != plain(name):
        found.rows["Stands for"] = page["title"][:60]
    number = next((other for other in piece.beside if re.fullmatch(r"\d[\d ]{1,6}", other)), "")
    if number:
        found.ties.append(f"runs number {number}, beside it" if found.sure else f"number {number} beside it")
    if piece.carrier_is:
        found.ties.append(f"on the {piece.carrier_is}")
    return found


def _number(piece: Piece, text: str, tools: Tools) -> Optional[Finding]:
    """A number by itself is anybody's. With the railway's name beside it, it is that railway's locomotive."""
    steam = re.search(r"locomotive|engine", piece.carrier_is, re.IGNORECASE)
    beside = next((other for other in piece.beside if len(re.findall(r"[^\W\d_]", other)) > 2 and says_whose(other) and len(other) < 50), "")
    if not steam and not beside:
        return None
    found = Finding("Locomotive number" if steam else "Rolling stock number", text, sure=True)
    if beside:
        found.rows["Beside it"] = beside
        _proof(found, tools, re.sub(r"\D", "", text), _core(beside), piece)
        found.ties.append(f"{beside}, on the same side")
    if piece.carrier_is:
        found.rows["On"] = piece.carrier_is
    return found if beside or "Named in" in found.rows else None


# -- the encyclopedia
def _title(name: str) -> str:
    return name.title() if name.isupper() else name


def _core(name: str) -> str:
    """A maker's own name: without what all of them are called."""
    left = [word for word in re.findall(r"[^\W\d_]+", re.sub(r"\(.*?\)", "", name)) if plain(word) not in _TRADE and plain(word) not in ("the", "co", "ltd", "and", "of", "de", "gmbh", "ag", "inc", "sa", "sons")]
    return " ".join(left[:3]) or name


def _like(read: str, title: str) -> bool:
    a, b = re.sub(r"\W", "", plain(read)), re.sub(r"\W", "", plain(title))
    return bool(a and b) and (len(min(a, b, key=len)) >= 4 and (a in b or b in a) or SequenceMatcher(None, a, b, autojunk=False).ratio() >= LIKE)


def _search(tools: Tools, words: str, most: int = 6) -> list[dict]:
    if tools.web is None or not tools.online:
        return []
    try:
        got = tools.web("https://en.wikipedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "list": "search", "srsearch": words, "srlimit": most, "srprop": "snippet"}, pause=0.1)
        return [row for row in (got.get("query") or {}).get("search") or [] if row.get("title")]
    except (OSError, ValueError, AttributeError) as error:
        log.info("The encyclopedia was not reached: %s", error)
        return []


def _page(tools: Tools, words: str, fits: Any, tongue: str = "en") -> Optional[dict]:
    """The first article for these words that is about what was meant. None, rather than the nearest one."""
    if tools.web is None or not tools.online:
        return None
    ask = {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": words, "gsrlimit": 6, "prop": "extracts|info|coordinates|description|pageprops", "exintro": 1, "explaintext": 1, "exlimit": 6,
           "inprop": "url", "ppprop": "disambiguation", "redirects": 1}
    try:
        pages = (tools.web(f"https://{tongue}.wikipedia.org/w/api.php", ask, pause=0.1).get("query") or {}).get("pages") or []
    except (OSError, ValueError, AttributeError) as error:
        log.info("The encyclopedia was not reached: %s", error)
        return None
    for page in sorted(pages, key=lambda p: p.get("index", 99)):
        if page.get("title") and "disambiguation" not in (page.get("pageprops") or {}) and not page["title"].startswith("List of") and fits(page):
            return {**page, "tongue": tongue}
    return None


def _from(page: dict, found: Finding, tools: Optional[Tools] = None, land: str = "") -> None:
    line = sentences(page.get("extract", ""), 1, 260)
    if page.get("tongue", "en") != "en" and line:
        said = tools.translator.english(line, land) if tools is not None and tools.translator is not None else None
        line = said.english if said is not None else line
    found.line = line
    if str(page.get("fullurl", "")).startswith("https://"):
        found.links.append(("Encyclopedia", page["fullurl"]))
    found.sources.append("Wikipedia")


__all__ = ["look", "plate"]
