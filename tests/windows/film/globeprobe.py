"""On a fresh machine: does she get God's Eye View by herself, does it start, and what does it answer about a place?

Run by the film workflow on Linux and Windows with "[globe]" in the commit message. Everything goes into a folder that
is thrown away. Nothing here is a test with a verdict: it prints what happened, for a person to read.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
home = Path(tempfile.mkdtemp(prefix="aurelia-globe-"))
os.environ["AURELIA_HOME"] = str(home)

from aurelia.mind import globe  # noqa: E402

SPOT = (36.72035, -118.99531, 275.0)            # where the road-sign photo was taken, and the way its camera looked

began = time.monotonic()
print("a Node.js that will do, before:", globe.node(), flush=True)
app = globe.install(lambda step: print(f"   {time.monotonic() - began:5.1f} s  getting {step}", flush=True))
print(f"installed in {time.monotonic() - began:.0f} s at {app}; {sum(f.stat().st_size for f in globe.folder().rglob('*') if f.is_file()) / 1e6:.0f} MB; Node.js {globe.node()}", flush=True)

mine = globe.Globe()
began = time.monotonic()
port = mine.start()
print(f"started on port {port} in {time.monotonic() - began:.1f} s", flush=True)
tools = mine.tools()
print(len(tools), "tools:", ", ".join(t["name"] for t in tools), flush=True)
began = time.monotonic()
print("AROUND", mine.around(*SPOT[:2]), f"{time.monotonic() - began:.1f} s", flush=True)
print("VIEW", mine.view(*SPOT, "Highway 180, near Orange Cove", 320.0, street=True), flush=True)
# Where an airliner is: one that flies now, asked for by its code, and two by the number on their tails.
try:
    _, up = mine.call("aircraft_in_area", {"area": {"place": "Germany"}, "airborne_only": True, "limit": 20})
    rows = next((v for v in up.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "callsign" in v[0]), [])
    one = next((r for r in rows if (r.get("callsign") or "")[:3] in ("DLH", "RYR", "EWG", "BAW", "KLM", "AFR", "UPS", "BCS", "FDX")), None)
    print("AIRCRAFT in the air over Germany:", len(rows), "| asked for", one and one["callsign"], flush=True)
    if one:
        print("AIRCRAFT", mine.aircraft(one["id"]), flush=True)
except globe.GlobeError as error:
    print("AIRCRAFT refused:", str(error)[:300], flush=True)
from aurelia.mind.lookup import Lookup
for number in ("G-ZBKA", "D-AIXA"):
    try:
        found = Lookup().aircraft(number)
        print("TAIL", number, found.facts, "code", found.code, found.spots, "| globe:", mine.aircraft(found.code, next(((s["lat"], s["lon"]) for s in found.spots if s.get("label") == number), None)) if found.code else "", flush=True)
    except Exception as error:
        print("TAIL", number, repr(error)[:300], flush=True)
for tool, given in (("get_terrain_height", {"points": [{"lat": SPOT[0], "lon": SPOT[1]}]}), ("get_map_features", {"location": {"lat": SPOT[0], "lon": SPOT[1]}, "kind": "administrative_areas"}),
                    ("get_earthquakes", {"min_magnitude": 5}), ("aircraft_in_area", {"area": {"lat": 51.47, "lon": -0.45, "radius_km": 40}}), ("satellites_overhead", {"location": {"lat": SPOT[0], "lon": SPOT[1]}}),
                    ("get_air_quality", {"location": {"lat": SPOT[0], "lon": SPOT[1]}}), ("get_weather_map", {"map": "radar", "area": {"lat": SPOT[0], "lon": SPOT[1], "radius_km": 200}})):
    began = time.monotonic()
    try:
        words, data = mine.call(tool, given)
        print(f"TOOL {tool}: {words[:200]} | {json.dumps(data, default=str)[:420]} | {time.monotonic() - began:.1f} s", flush=True)
    except globe.GlobeError as error:
        print(f"TOOL {tool}: REFUSED {str(error)[:300]}", flush=True)

# the same tools for Consilium, over standard input and output
entry = globe.consilium_entry()
print("CONSILIUM ENTRY", entry, flush=True)
asked = "".join(json.dumps(m) + "\n" for m in ({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "probe", "version": "1"}}},
                                                 {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
served = subprocess.Popen([entry["command"], *entry["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**os.environ, **entry.get("env", {})}, cwd=str(Path(__file__).resolve().parents[3]))
try:
    out, err = served.communicate(asked, timeout=60)
except subprocess.TimeoutExpired:
    served.kill()
    out, err = served.communicate()
answers = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
print("CONSILIUM SERVER answered", len(answers), "times;", "tools:", len((answers[-1].get("result") or {}).get("tools", [])) if answers else 0, "| stderr:", err.strip()[-300:], flush=True)
mine.stop()
print("stopped; still answering:", globe.answers(port), flush=True)
print("removed:", globe.remove(), flush=True)
