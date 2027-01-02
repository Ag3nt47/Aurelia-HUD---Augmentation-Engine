"""Which shop or make a sign names, also where it was read with a letter too few: "MARKSPENOR" in England is Marks & Spencer.

The names, and the countries in which each stands, are in data/brands.tsv.gz. No network is needed. A name that is only
near is taken for the brand when it is long enough, near enough, and no other brand of that country is about as near.
"""

from __future__ import annotations

import gzip
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from importlib.resources import files
from typing import Optional

from . import consensus

NEAR, LEAD = 0.8, 0.07          # how much alike, and how much more than the next one
LEAST = 7                       # letters: of a shorter one nearly every misreading is some brand's name


@dataclass(frozen=True)
class Brand:
    name: str
    lands: frozenset[str]           # two letters each; empty: anywhere
    data: str                       # its number in Wikidata
    kind: str                       # "supermarket"
    alike: float = 1.0              # 1: it was read letter by letter


def flat(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold().replace("&", "").replace("ß", "ss"))
    return "".join(c for c in plain if c.isalnum())


@lru_cache(maxsize=1)
def _held() -> tuple[dict[str, list[Brand]], dict[str, set[str]]]:
    by_name: dict[str, list[Brand]] = defaultdict(list)
    pairs: dict[str, set[str]] = defaultdict(set)
    with (files("aurelia") / "data" / "brands.tsv.gz").open("rb") as raw:
        for line in gzip.decompress(raw.read()).decode("utf-8").splitlines():
            name, lands, data, kind = line.split("\t")
            key = flat(name)
            if len(key) < 2:
                continue
            by_name[key].append(Brand(name, frozenset(filter(None, lands.split(","))), data, kind))
            for at in range(len(key) - 1):
                pairs[key[at:at + 2]].add(key)
    return by_name, pairs


def _there(key: str, country: str) -> Optional[Brand]:
    return next((one for one in sorted(_held()[0].get(key, ()), key=lambda b: not b.lands) if not one.lands or not country or country.upper() in one.lands), None)


def likely(text: str, country: str = "") -> Optional[Brand]:
    """The brand it names in that country, or None."""
    key = flat(text)
    if len(key) < 3 or key.isdigit():
        return None
    words = consensus.words(text)
    if (exact := _there(key, country)) is not None:
        # "Boots" is a chemist where there is one by that name. Elsewhere it is a word.
        return exact if len(words) > 1 or not consensus.known(words[0] if words else "") or country.upper() in exact.lands else None
    if len(key) < LEAST or not country or all(consensus.known(word) for word in words):
        return None                             # words that were read right name no shop that is spelt otherwise
    counts: Counter[str] = Counter()
    for at in range(len(key) - 1):
        counts.update(_held()[1].get(key[at:at + 2], ()))
    near: list[Brand] = []
    for other, shared in counts.most_common(120):
        if shared * 3 < len(key) or abs(len(other) - len(key)) > 3 or len(other) < LEAST or other[0] != key[0]:       # "andlines" has lost its beginning: of what, nobody knows
            continue
        alike = SequenceMatcher(None, key, other, autojunk=False).ratio()
        if alike >= NEAR - LEAD and (brand := _there(other, country)) is not None:
            near.append(Brand(brand.name, brand.lands, brand.data, brand.kind, alike))
    near.sort(key=lambda b: -b.alike)
    if not near or near[0].alike < NEAR:
        return None
    second = next((one for one in near[1:] if not one.data or one.data != near[0].data), None)
    return near[0] if second is None or near[0].alike - second.alike >= LEAD else None


def among(text: str, names: list[str]) -> str:
    """The one of these names that it is a misreading or the beginning of: what was found out in the same video, and its town.
    "BrightonHo", where Brighton & Hove Buses run."""
    key = flat(text)
    if len(key) < LEAST or all(consensus.known(word) for word in consensus.words(text)):
        return ""
    fits = {}
    for name in names:
        parts = name.split()
        for end in range(len(parts), 0, -1):            # "Brighton & Hove" of "Brighton & Hove Buses"
            part = " ".join(parts[:end])
            other = flat(part)
            if other == key:
                return ""                       # it was read right
            if len(other) < LEAST or other[0] != key[0] or not flat(parts[end - 1]):
                continue
            alike = 1.0 if other.startswith(key) and len(key) >= 0.7 * len(other) else SequenceMatcher(None, key, other, autojunk=False).ratio()
            if alike >= 0.85:
                fits[part] = max(alike, fits.get(part, 0.0))
    return max(fits, key=lambda part: (fits[part], -abs(len(flat(part)) - len(key))), default="")
