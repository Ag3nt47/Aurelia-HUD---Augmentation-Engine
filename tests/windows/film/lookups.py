"""Asks the real internet the things Aurelia asks, and prints what came back. Checks the sources, not the code."""

import tempfile
import time
from pathlib import Path

from aurelia.mind.lookup import Lookup, sentences

look = Lookup(folder=Path(tempfile.mkdtemp()))
for name, sort in (("lion", "animal"), ("Moon", "sky"), ("torii gate", "place"), ("Ferrari F40", "car"), ("Golden Retriever", "dog"), ("ladybug", "bug"), ("jaguar animal", "animal"), ("bicycle helmet", "thing"), ("2048 video game", "thing"), ("Bell UH-1 Iroquois", "vehicle")):
    began = time.time()
    f = look.about(name, sort)
    print(f"ABOUT {name}: [{f.title}] {f.line} | {sentences(f.text, 1)[:160]} | facts {f.facts} | picture {len(f.picture)} | spots {len(f.spots)} | news {[(n['title'][:60], n['source']) for n in f.news[:2]]} | related {f.related[:3]} | {f.sources} {time.time() - began:.1f}s", flush=True)
for number in ("G-XWBA", "N628TS", "N102UW", "JA873A"):
    f = look.aircraft(number)
    print("AIRCRAFT", number, f.title, f.facts, f.spots, len(f.picture), f.sources, flush=True)
for kind in ("helicopter", "beetle", "fighter aircraft", "mushroom", "butterfly"):
    began = time.time()
    names = look.kinds(kind)
    print("KINDS", kind, len(names), names[:25], f"{time.time() - began:.1f}s", flush=True)
