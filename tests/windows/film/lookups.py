"""Asks the real internet the things Aurelia asks, and prints what came back. Checks the sources, not the code."""

import tempfile
import time
import logging
from pathlib import Path

from aurelia.mind.lookup import Lookup, sentences

logging.basicConfig(level=logging.INFO)
look = Lookup(folder=Path(tempfile.mkdtemp()))
for name, sort in (("lion", "animal"), ("2048", "game"), ("Border Collie", "dog")):
    began = time.time()
    f = look.about(name, sort)
    print(f"ABOUT {name}: [{f.title}] {f.line} | {sentences(f.text, 1)[:160]} | facts {f.facts} | picture {len(f.picture)} | spots {len(f.spots)} | news {[(n['title'][:60], n['source']) for n in f.news[:2]]} | related {f.related[:3]} | {f.sources} {time.time() - began:.1f}s", flush=True)
for name, sort in (("ladybug", "bug"), ("Bell UH-1 Iroquois", "vehicle"), ("lion", "animal"), ("golden retriever", "dog")):
    f = look.about(name, sort, news=False)
    print("AGAIN", name, f.title, f.facts, len(f.spots), [n["title"] for n in look.about(name, sort).news], flush=True)
for number in ("G-XWBA", "N628TS", "N102UW", "JA873A"):
    f = look.aircraft(number)
    print("AIRCRAFT", number, f.title, f.facts, f.spots, len(f.picture), f.sources, flush=True)
for kind, sort in (("helicopter", "vehicle"), ("beetle", "bug"), ("airliner", "vehicle"), ("fighter aircraft", "vehicle"), ("mushroom", "plant"), ("motorcycle", "vehicle"), ("camera", "thing"), ("bridge", "place")):
    began = time.time()
    names = look.kinds(kind, sort)
    print("KINDS", kind, len(names), names[:25], f"{time.time() - began:.1f}s", flush=True)
from datetime import date

print("WEATHER", look.weather_on(-1.29, 36.82, date(2025, 3, 14)), "|", look.weather_on(47.6, -122.3, date(2024, 1, 13)), flush=True)
for car in (("Honda", "Civic", 2016), ("Tesla", "Model 3", 2020), ("Aston Martin", "DB5", 1964)):
    print("SAFETY", car, look.car_safety(*car), flush=True)
for name, sort in (("Tycho crater", "sky"), ("Aston Martin DB5", "vehicle"), ("lion", "animal")):
    print("PICTURES", name, [picture.shape for picture in look.pictures(name, sort)], flush=True)
for name in ("Tycho (crater)", "Mare Crisium", "Copernicus (crater)"):
    f = look.about(name, "sky", news=False)
    print("PLACE", name, f.title, "|", f.line, "|", sentences(f.text, 1)[:160], flush=True)

from aurelia.mind.pages import read_page

for address in ("https://www.bbc.com/news", "https://www.theguardian.com/international", "https://gabrielecirulli.github.io/2048/", "https://en.wikipedia.org/wiki/Lion", "https://www.nasa.gov/"):
    try:
        p = read_page(address, look.raw)
        print("PAGE", address, p and (p.title, p.kind, p.site, p.at, p.about[:120], p.topic, p.headings[:3]))
    except Exception as error:
        print("PAGE", address, type(error).__name__, error)
# checked with every change of the film
from aurelia.mind.skies import AIRLINE, where

for how, what in (("near", ("51.4700", "-0.4500", 40)), ("type", ("H64",)), ("type", ("A388",)), ("reg", ("G-XWBA",))):
    from aurelia.mind.skies import _WAYS
    for who, address in _WAYS[how]:                 # each of them, not only the first that answers
        try:
            rows = look._web(address.format(*what))
            rows = rows.get("ac") or rows.get("aircraft") or []
            print("TRACKER", who, how, what, len(rows), str(rows[:1])[:200], flush=True)
        except Exception as error:
            print("TRACKER", who, how, what, type(error).__name__, error, flush=True)
near = look.skies.near(51.47, -0.45)
print("NEAR", len(near), [(one.call, one.kind, where(one)) for one in near[:5]], flush=True)
for one in [one for one in near if AIRLINE.fullmatch(one.call)][:3]:
    f = look.flight(one.call)
    print("FLIGHT", one.call, f.facts, len(f.spots), f.links, f.sources, flush=True)
    if one.number:
        f = look.aircraft(one.number)
        print("ITS AIRCRAFT", one.number, f.facts, len(f.spots), f.sources, flush=True)
for name in ("Boeing 747", "Boeing AH-64 Apache", "bench"):
    f = look.about(name, "vehicle" if "Boeing" in name else "thing", news=False)
    print("ALOFT", name, "|", f.title, "|", f.facts.get("In the air now"), len(f.spots), flush=True)
