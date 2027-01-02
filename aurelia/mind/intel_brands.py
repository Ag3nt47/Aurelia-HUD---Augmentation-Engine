"""A shop or a make by its name, also where a letter or two were misread: "MARKSPENOR" in England is Marks & Spencer.

The names are on this computer (``brands``). The web is asked for one thing only: the website of the one it is.
"""

from __future__ import annotations

from typing import Optional

from . import brands
from .intel import Finding, Piece, Tools

DATA = "https://www.wikidata.org/w/api.php"
READ = 0.6


def _site(number: str, tools: Tools) -> str:
    if not number or tools.web is None or not tools.online:
        return ""
    try:
        said = tools.web(DATA, {"action": "wbgetclaims", "entity": number, "property": "P856", "format": "json"})
        sites = [one["mainsnak"]["datavalue"]["value"] for one in said["claims"]["P856"] if one.get("rank") != "deprecated"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    site = next((str(one) for one in sites if str(one).startswith(("https://", "http://"))), "")
    return site.replace("http://", "https://", 1)


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    text = " ".join(piece.text.split())
    if piece.plate or piece.score < READ or not text:
        return None
    brand = next((found for said in dict.fromkeys((text, *piece.lines)) if (found := brands.likely(said, piece.country))), None)
    if brand is None:
        return None
    rows = {"Kind": brand.kind} if brand.kind else {}
    if brand.alike < 1:
        rows["Read as"] = text[:40]             # what stands there was not read letter by letter, and she says so
    if piece.on:
        rows["Stands on"] = piece.on
    kind = f": {brand.kind}" if brand.kind else ""
    return Finding("Shop" if brand.kind and not piece.on else "Brand", brand.name, rows=rows, line=f"{brand.name}{kind}." if brand.alike == 1 else f"Most likely {brand.name}{kind}.",
                   site=_site(brand.data, tools), links=[("Its facts", f"https://www.wikidata.org/wiki/{brand.data}")] if brand.data else [], sources=["name-suggestion-index"], sure=brand.alike == 1)
