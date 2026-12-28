"""How long looking a thing up takes, with the real internet: the same questions asked of two copies of the code.

    python tests/speed/research.py <folder with an aurelia package> [more folders]

Each copy is asked in a process of its own, with nothing kept from before, and the copies take turns, so that
neither has the advantage of what the other's questions left in a cache on the way.
"""

import json
import statistics
import subprocess
import sys

THINGS = [("lion", "animal"), ("Boeing 747", "vehicle"), ("golden retriever", "dog"), ("ladybug", "bug"), ("Eiffel Tower", "place"), ("espresso machine", "thing"),
          ("Tycho (crater)", "sky"), ("Aston Martin DB5", "car"), ("monarch butterfly", "bug"), ("Matterhorn", "place"), ("bald eagle", "animal"), ("saxophone", "thing")]

ASK = r'''
import json, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from aurelia.mind import scholar, lookup
look = lookup.Lookup(folder=Path(tempfile.mkdtemp()))
name, sort = sys.argv[2], sys.argv[3]
began = time.perf_counter()
found = look.about(name, sort, news=False)
print(json.dumps({"s": time.perf_counter() - began, "title": found.title, "facts": len(found.facts), "picture": bool(found.picture), "related": len(found.related), "spots": len(found.spots),
                  "rest": scholar.REST_S, "dig": scholar.DIG_S}))
'''


def ask(folder: str, name: str, sort: str) -> dict:
    out = subprocess.run([sys.executable, "-c", ASK, folder, name, sort], capture_output=True, text=True, timeout=120)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"s": float("nan"), "title": f"failed: {out.stderr.strip()[-200:]}", "facts": 0, "picture": False, "related": 0, "spots": 0, "rest": 0, "dig": 0}


def main() -> None:
    folders = sys.argv[1:]
    took: dict[str, list[float]] = {folder: [] for folder in folders}
    waits: dict[str, tuple] = {}
    for turn, (name, sort) in enumerate(THINGS):
        order = folders if turn % 2 == 0 else folders[::-1]
        for folder in order:
            got = ask(folder, name, sort)
            waits[folder] = (got["rest"], got["dig"])
            if got["s"] == got["s"] and not got["title"].startswith("failed"):
                took[folder].append(got["s"])
            print(f"{folder[-12:]:12} {name:20} {got['s']:5.2f} s  [{got['title'][:30]}] facts {got['facts']} picture {got['picture']} related {got['related']} spots {got['spots']}", flush=True)
    for folder in folders:
        times = took[folder]
        if times:
            rest, dig = waits[folder]
            print(f"RESULT {folder[-12:]:12} looked up {len(times)}/{len(THINGS)}: median {statistics.median(times):.2f} s, mean {statistics.fmean(times):.2f} s, slowest {max(times):.2f} s; "
                  f"waits before researching {rest} s and before digging {dig} s; from rest to what she found: median {rest + statistics.median(times):.2f} s", flush=True)


if __name__ == "__main__":
    main()
