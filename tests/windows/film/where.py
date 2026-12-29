"""Do the last steps to a place work with the real map and real photos? Needs the internet.

    PYTHONPATH=. python tests/windows/film/where.py

1. Names that stand on signs, and where they are known to meet.
2. Street photos whose spot and direction are known are held back, and found again by photos of other people's drives.
"""

import logging
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from aurelia.mind import spot  # noqa: E402
from aurelia.mind.fetch import get, get_json  # noqa: E402

CORNERS = (("GB", ["Baker Street", "Marylebone Road"], 51.5225, -0.1571), ("US", ["Lombard Street", "Hyde Street"], 37.8021, -122.4194), ("ES", ["Calle Mayor", "Puerta del Sol"], 40.4166, -3.7046),
           ("DE", ["Friedrichstraße", "Unter den Linden"], 52.5170, 13.3888), ("FR", ["Rue de la République", "Place Bellecour"], 45.7583, 4.8345), ("PE", ["Avenida El Sol", "Mantas"], -13.5170, -71.9780))
STREETS = (("Toulouse", 43.6045, 1.4440), ("Lyon", 45.7640, 4.8357), ("Nantes", 47.2133, -1.5560), ("Strasbourg", 48.5820, 7.7480), ("Paris", 48.8566, 2.3522), ("Rennes", 48.1110, -1.6800), ("Lille", 50.6366, 3.0633),
           ("Bruxelles", 50.8467, 4.3525), ("Bordeaux", 44.8412, -0.5730), ("Grenoble", 45.1885, 5.7245), ("Montpellier", 43.6085, 3.8797), ("Dijon", 47.3215, 5.0415))


def apart(a, b):
    return 1000 * spot._apart(a, b)


def names():
    for land, said, lat, lon in CORNERS:
        began = time.monotonic()
        found = spot.candidates(said, land)
        met = spot.meet(found)
        if met is None:
            print("NAMES", said, "nothing", {k: len(v) for k, v in found.items()}, flush=True)
            continue
        near = spot.narrow(met, said)
        print(f"NAMES {said} first {apart((met.lat, met.lon), (lat, lon)):.0f} m off, then {apart((near.lat, near.lon), (lat, lon)):.0f} m off; {near.names} others {near.others} road {near.road!r} in {time.monotonic() - began:.1f} s", flush=True)


def cut(whole, heading, middle, wide=68.0, size=(1024, 768)):
    """What a plain camera would have taken, out of a picture that goes all the way round."""
    w, h = size
    f = w / 2 / math.tan(math.radians(wide / 2))
    x, y = np.meshgrid(np.arange(w) - w / 2, np.arange(h) - h / 2)
    side = (np.degrees(np.arctan2(x, f)) + heading - middle) % 360
    up = np.degrees(np.arctan2(y, np.hypot(x, f)))
    return cv2.remap(whole, (((side / 360 + 0.5) % 1) * whole.shape[1]).astype(np.float32), (whole.shape[0] / 2 + up * whole.shape[1] / 360).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def photos():
    rng, right, told, tried = random.Random(8), 0, 0, 0
    for town, lat, lon in STREETS:
        try:
            raw = get_json(spot.VIEWS, {"bbox": f"{lon - 0.002:.5f},{lat - 0.0014:.5f},{lon + 0.002:.5f},{lat + 0.0014:.5f}", "limit": 200})
        except (OSError, ValueError) as error:
            print("PHOTOS", town, "refused", error, flush=True)
            continue
        all_ = raw.get("features", [])
        if town == "Toulouse" and all_:
            print("FIRST", {k: str(v)[:160] for k, v in all_[0].get("properties", {}).items()}, list(all_[0].get("assets", {})), all_[0].get("collection"), flush=True)
        drives = {}
        for f in all_:
            drives.setdefault(f.get("collection"), []).append(f)
        print("PHOTOS", town, len(all_), "pictures of", len(drives), "drives", flush=True)
        if len(drives) < 2:
            continue
        usable = [f for f in all_ if f.get("properties", {}).get("view:azimuth") is not None]
        for ours in rng.sample(usable, min(2, len(usable))):
            tried += 1
            here = (ours["geometry"]["coordinates"][1], ours["geometry"]["coordinates"][0])
            wide = float((ours["properties"].get("pers:interior_orientation") or {}).get("field_of_view") or 70)
            looked = float(ours["properties"]["view:azimuth"])
            whole = cv2.imdecode(np.frombuffer(get((ours["assets"].get("sd") or ours["assets"]["hd"])["href"], most=8_000_000), np.uint8), 1)
            if wide > 180:
                heading = rng.uniform(0, 360)
                picture = cut(whole, heading, looked)
            else:
                heading, picture = looked, whole
            began = time.monotonic()
            start = (here[0] + rng.uniform(-3e-4, 3e-4), here[1] + rng.uniform(-3e-4, 3e-4))          # as near as a map gets one

            def ask(url, params, same=False, **more):
                got = get_json(url, params, **more)
                if url == spot.VIEWS:           # never a photo of the same drive
                    got["features"] = [f for f in got.get("features", []) if (f.get("collection") == ours.get("collection")) == same and f.get("id") != ours.get("id")]
                return got
            if wide > 180:                      # the photos before and after, by the same camera: does the angle come out right?
                near = [v for v in spot.views(*here, ask=lambda *a, **k: ask(*a, same=True, **k)) if v.source == "Panoramax"][1:9]
                turns = []
                for v in near:
                    held = cv2.imdecode(np.frombuffer(get(v.picture, most=8_000_000), np.uint8), 1)
                    m = spot.compare(spot._corners(picture, 1100), v, held)
                    turns.append(None if m.heading is None else round((m.heading - heading + 180) % 360 - 180))
                print(f"  {town}: same drive, metres away {[round(apart((v.lat, v.lon), here)) for v in near]}, degrees off {turns}", flush=True)
            others = spot.views(*start, ask=ask)
            match = spot.beside(picture, others)
            took = time.monotonic() - began
            if match is None:
                print(f"  {town}: {len(others)} photos, none alike, {took:.0f} s", flush=True)
                continue
            told += 1
            off = apart((match.view.lat, match.view.lon), here)
            turn = abs((match.heading - heading + 180) % 360 - 180) if match.heading is not None else None
            right += off < 60 and (turn is None or turn < 15)
            print(f"  {town}: {len(others)} photos, {1 + len(match.others)} alike, {match.shared} corners shared with one from {match.view.source}, {off:.0f} m off, direction {'unknown' if turn is None else f'{turn:.0f} degrees off'}, {took:.0f} s", flush=True)
    print(f"ALL {tried} photos: {told} answered, {right} of them right", flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="LOG %(message)s", stream=sys.stdout)
    names()
    photos()
