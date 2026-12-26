"""Writes aurelia/data/atlas.npz: what the Moon and Mars look like, and the names of what is on them.

    python tools/build_atlas.py FOLDER

FOLDER holds MOON.dbf and MARS.dbf from the Gazetteer of Planetary Nomenclature (USGS and IAU, public domain) and
moon.npy and mars.npy: the global mosaics of LRO's wide-angle camera (NASA/GSFC/Arizona State University) and of
Viking (USGS), brought down in size, longitude 180 West to 180 East.
"""

import re
import struct
import sys
from pathlib import Path

import cv2
import numpy as np

SORTS = {"Crater, craters": "crater", "Mons, montes": "mountain", "Mare, maria": "lava plain", "Lacus": "lava plain", "Sinus": "bay", "Oceanus": "lava plain", "Palus": "lava plain", "Vallis, valles": "valley",
         "Rima": "rille", "Rupes": "cliff", "Patera": "crater", "Planitia": "plain", "Planum": "high plain", "Terra": "highland", "Chasma": "canyon", "Labyrinthus": "canyon", "Tholus": "hill", "Promontorium": "cape", "Dorsum": "ridge",
         "Catena": "chain of craters", "Fossa": "trench", "Vastitas": "plain", "Chaos": "broken ground"}
LEAST = {"moon": 18.0, "mars": 60.0}        # kilometres: smaller ones cannot be told in a picture of the whole


def rows(path: Path):
    """A dBase file, row by row."""
    held = path.read_bytes()
    count, head, long = struct.unpack("<IHH", held[4:12])
    fields, at = [], 32
    while held[at] != 13:
        fields.append((held[at:at + 11].split(b"\0")[0].decode(), held[at + 16]))
        at += 32
    for n in range(count):
        row, at, out = held[head + n * long:head + (n + 1) * long], 1, {}
        for name, size in fields:
            out[name] = row[at:at + size].decode("utf-8", "replace").strip()
            at += size
        yield out


def main(folder: Path) -> None:
    out = {}
    for world in ("moon", "mars"):
        lines = []
        for row in rows(folder / f"{world.upper()}.dbf"):
            sort = next((said for key, said in SORTS.items() if row["type"].startswith(key)), "")
            size = float(row["diameter"] or 0)
            if not sort or size < LEAST[world]:
                continue
            east = float(row["center_lon"])
            origin = re.sub(r"\s+", " ", row["origin"]).strip().rstrip(".")
            lines.append(f"{row['name']}\t{sort}\t{float(row['center_lat']):.3f}\t{east - 360 if east > 180 else east:.3f}\t{size:.1f}\t{origin[:140]}\t{row['link'].rsplit('/', 1)[-1]}")
        picture = np.load(folder / f"{world}.npy")
        if picture.ndim == 3:               # colours first
            picture = picture.transpose(1, 2, 0)[..., :3].astype(np.float32).mean(2)
        picture = cv2.resize(np.clip(picture, 0, 255).astype(np.uint8), (2048, 1024) if world == "moon" else (1024, 512), interpolation=cv2.INTER_AREA)
        out[world] = np.frombuffer(cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes(), np.uint8)
        out[f"{world}_names"] = np.array(sorted(lines, key=lambda line: -float(line.split("\t")[4])))
        print(world, len(lines), "names,", round(len(out[world]) / 1000), "kB of picture")
    target = Path(__file__).resolve().parent.parent / "aurelia" / "data" / "atlas.npz"
    np.savez_compressed(target, **out)
    print(round(target.stat().st_size / 1000), "kB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
