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
from aurelia.mind.intel import Piece, Tools, look  # noqa: E402
from aurelia.mind.lookup import Lookup  # noqa: E402
from aurelia.mind.tongues import Translator  # noqa: E402

PRAGUE, TEHRAN, SHANGHAI, TAICHUNG, HELSINKI = (50.083, 14.434), (35.757, 51.410), (31.237, 121.478), (24.148, 120.674), (60.167, 24.955)
PIECES = [
    ("NESMIRIME SE", {"on": "tram", "country": "CZ", "town": "Prague", "spot": PRAGUE, "score": 0.94}),
    ("JUE COCKEX", {"on": "tram", "country": "CZ", "town": "Prague", "spot": PRAGUE, "score": 0.87}),
    ("Bageterie Boulevard", {"on": "tram", "country": "CZ", "town": "Prague", "spot": PRAGUE, "score": 0.95}),
    ("VIKING LINE", {"on": "boat", "country": "FI", "town": "Helsinki", "spot": HELSINKI, "score": 0.97, "title": "Viking XPRS leaving Helsinki"}),
    ("VINGLNE", {"on": "boat", "country": "FI", "town": "Helsinki", "spot": HELSINKI, "score": 0.8}),
    ("9N-AIY", {"on": "airplane", "country": "NP", "beside": ("Dornier 228", "Sita Air"), "score": 0.95}),
    ("9N-AFX", {"on": "airplane", "country": "NP", "beside": ("Twin Otter", "Tara Air (Yeti Airlines)"), "score": 0.95}),
    ("MOGIANA", {"on": "train", "country": "BR", "beside": ("761",), "score": 0.95}),
    ("rumo", {"on": "train", "country": "BR", "score": 0.95}),
    ("BALDWIN LOCOMOTIVE WORKS PHILADELPHIA 43211", {"on": "train", "country": "BR", "score": 0.95}),
    ("BR", {"on": "flag", "country": "BR", "score": 0.97}),
    ("كردستان Kordestan", {"lines": ("كردستان", "Kordestan"), "country": "IR", "town": "Tehran", "spot": TEHRAN, "score": 0.95}),
    ("تجریش Tajrish", {"lines": ("تجریش", "Tajrish"), "country": "IR", "town": "Tehran", "spot": TEHRAN, "score": 0.95}),
    ("四川中路", {"country": "CN", "town": "Shanghai", "spot": SHANGHAI, "score": 0.95}),
    ("上海特产超市", {"country": "CN", "town": "Shanghai", "spot": SHANGHAI, "score": 0.97}),
    ("司公羅惠", {"country": "CN", "town": "Shanghai", "spot": SHANGHAI, "score": 0.95}),
    ("健康不油膩", {"country": "TW", "town": "Taichung", "spot": TAICHUNG, "score": 0.95}),
    ("章魚燒", {"country": "TW", "town": "Taichung", "spot": TAICHUNG, "score": 0.95}),
    ("TICKETS INSIDE yellow bus", {"on": "tram", "country": "PT", "town": "Lisbon", "spot": (38.708, -9.137), "score": 0.95}),
    ("BIRLA TYRES", {"on": "car", "country": "IN", "score": 0.95}),
]
abilities = Abilities()
for key in ("translate_cs", "translate_zh"):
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
tools = Tools(web, lookup, Translator(abilities), None, True)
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
