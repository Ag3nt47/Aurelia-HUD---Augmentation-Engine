"""What the readers of lettering bring up from the real encyclopedia, map, registers and dictionaries, for pieces that stood in the
filmed videos. Run by the film workflow with "[intel]" in the commit message: none of these services can be reached where she is built."""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["AURELIA_HOME"] = tempfile.mkdtemp(prefix="aurelia-intel-")
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aurelia.mind.abilities import Abilities  # noqa: E402
from aurelia.mind.intel import Answers, Piece, Tools, look  # noqa: E402
from aurelia.mind.lookup import Lookup  # noqa: E402
from aurelia.mind.tongues import Translator  # noqa: E402

BRIGHTON, BRNO, LJUBLJANA, HELSINGBORG, MADRID = (50.824, -0.146), (49.195, 16.608), (46.051, 14.506), (56.046, 12.694), (40.419, -3.705)
UK = {"country": "GB", "town": "Brighton", "spot": BRIGHTON, "score": 0.96}
SI = {"country": "SI", "town": "Ljubljana", "spot": LJUBLJANA, "score": 0.96}
SE = {"on": "boat", "country": "SE", "town": "Helsingborg", "spot": HELSINGBORG, "score": 0.96, "title": "Ferry at Helsingborg, Sweden"}
PIECES = [
    ("VICTORIA LIDIARD", {"on": "bus", "beside": ("Brighton & Hove",), **UK}), ("Brighton&Hove", {"on": "bus", **UK}), ("HAROLD WILLIAMS", {"on": "bus", **UK}),
    ("www.shw.co.uk", UK), ("01273 876200", {"beside": ("SHOP TO LET", "www.shw.co.uk"), **UK}), ("SHOP TO LET", UK), ("whats Lewes got?", {"on": "bus", **UK}), ("THE GAP", UK), ("MAPS", UK),
    ("British Bookshops & Stationers", UK), ("CurrysDIGITAL", UK), ("MARKS & SPENCER", UK),
    ("COAST GUARD", {"on": "helicopter", "country": "PH", "score": 0.97}), ("PCG-1636", {"on": "helicopter", "country": "PH", "beside": ("COAST GUARD",), "score": 0.97}),
    ("1217", {"on": "tram", "country": "CZ", "town": "Brno", "spot": BRNO, "score": 0.97}),
    ("Scandlines", SE), ("Aurora af Helsingborg", {"beside": ("Scandlines",), **SE}),
    ("KER LAHKO.", {"on": "bus", **SI}), ("HISA SPORTA", SI), ("SPORT LJUBLJANA", SI), ("PARK TIVOLI", SI), ("irisbus", {"on": "bus", **SI}), ("arriva", {"on": "bus", **SI}), ("mestni avtobus Za čisto Ljubljano", {"on": "bus", **SI}),
    ("LJUBLJANA Zate", {"on": "bus", **SI}), ("Transspotter Kanal", SI), ("Desigual", {"country": "ES", "town": "Madrid", "spot": MADRID, "score": 0.96}), ("rebajas", {"country": "ES", "town": "Madrid", "spot": MADRID, "score": 0.9}),
]
abilities = Abilities()
for key in ("translate_cs", "translate_romance", "translate_sla"):
    try:
        print("translator", key, abilities.want(key, wait=True), flush=True)
    except KeyError:
        print("no ability named", key, flush=True)
lookup = Lookup()
asked = []


def web(address, *rest, **more):
    began = time.time()
    try:
        answer = lookup_web(address, *rest, **more)
        asked.append(f"{address.split('/')[2]} {time.time() - began:.1f}s")
        return answer
    except Exception as wrong:
        asked.append(f"{address.split('/')[2]} FAILED {type(wrong).__name__}: {str(wrong)[:70]}")
        raise


lookup_web, lookup._web = lookup._web, web
tools = Tools(Answers().of(web), lookup, Translator(abilities), None, True)
told, START = 0, time.time()
from aurelia.mind import fetch  # noqa: E402

for text, more in PIECES:
    began = time.time()
    for _ in range(4):
        asked.clear()
        found = look(Piece("t1", text, **more), tools)
        shut = max(fetch._shut.values(), default=0.0) - time.monotonic()
        quiet = any("quiet" in one or "429" in one for one in asked)
        if not quiet or found is not None and (found.site or found.line) or time.time() - START > 640:
            break
        time.sleep(max(6.0, shut + 1.0))                # as she does it: once more when the pause is over
    print(f"\nINTEL {text!r} in {time.time() - began:.1f} s", flush=True)
    if found is None:
        print("   nothing")
    else:
        told += bool(found.site or found.spots or found.line)
        print(f"   {found.what} | {found.name} | English: {found.english} | sure: {found.sure}\n   {found.line[:160]}\n   rows {found.rows}\n   site {found.site} | {[(s.get('name') or s.get('label'), round(s.get('lat', 0), 3), round(s.get('lon', 0), 3)) for s in found.spots][:4]}")
    print("   asked:", "; ".join(asked[:14]))
print(f"\nINTEL {told} of {len(PIECES)} brought more than a name")
