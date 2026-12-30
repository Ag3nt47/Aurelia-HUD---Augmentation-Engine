"""How far does she get with the photos of the film? Needs the internet for the map; ``--offline`` goes by the picture alone.

The photos are from Mapillary (by way of OSV-5M), which she does not ask: she cannot just find the same photo again."""

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import cv2  # noqa: E402

from aurelia.hud.whereabouts import Whereabouts  # noqa: E402
from aurelia.mind.abilities import Abilities  # noqa: E402
from aurelia.mind.eyes import Eyes, fetch_eyes  # noqa: E402
from aurelia.mind.nets import Nets  # noqa: E402
from aurelia.mind.places import Place, distance_km  # noqa: E402

HERE = Path(__file__).parent / "places"
offline = "--offline" in sys.argv
abilities = Abilities()
if not offline:
    fetch_eyes()
for one in ("reader", "places", "finder"):
    print(one, abilities.want(one, wait=True), flush=True)
said = lambda text: print("   SAYS", text, flush=True)  # noqa: E731
notes = SimpleNamespace(add=lambda kind, **more: print("   KEPT", json.dumps(more.get("steps"), ensure_ascii=False), more.get("seconds"), "s", flush=True))
research = SimpleNamespace(abilities=abilities, nets=Nets(abilities, 4), eyes=Eyes(), scholar=SimpleNamespace(online=not offline), _say=SimpleNamespace(emit=said), record=notes)
host = SimpleNamespace(_sounding=SimpleNamespace(emit=lambda name: None))
shown = []
marked = lambda marks: print("   MARKS", len(marks), flush=True)  # noqa: E731
proof = SimpleNamespace(research=research, host=host, _show=lambda story: shown.append(story), _read_of=lambda land: "", _evidence=SimpleNamespace(emit=marked), earth=SimpleNamespace(check=lambda found: "", warm=lambda: None))
for name, truth in json.loads((HERE / "truth.json").read_text(encoding="utf-8")).items():
    if [a for a in sys.argv[1:] if not a.startswith("-")] and name not in sys.argv[1:]:
        continue
    picture = cv2.imread(str(HERE / f"{name}.jpg"))
    where = Whereabouts(proof)
    kept = []
    where._pins = lambda found, own=where._pins: kept.append(found) or own(found)
    began = time.monotonic()
    print(f"\n{name}: {truth['told']}", flush=True)
    where.tell(SimpleNamespace(look=None, name=name, picture=picture), [picture], name, "")
    last = kept[-1] if kept else None
    off = f"{distance_km(last.spot, Place('', '', lat=truth['lat'], lon=truth['lon'])):.2f} km off" if last is not None and last.spot is not None else "no spot"
    print(f"   {off}, {time.monotonic() - began:.0f} s", flush=True)
