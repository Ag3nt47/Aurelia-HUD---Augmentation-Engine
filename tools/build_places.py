"""Makes the four files in aurelia/data. Run it again only to renew them.

    python tools/build_places.py CITIES15000.json COUNTRIES.json COASTLINE.geojson BORDERS.geojson
    python tools/build_places.py --airports AIRPORTS.csv

The cities are GeoNames' (https://www.geonames.org, CC BY 4.0), in the JSON form the geonamescache
package ships as data/cities15000.json and data/countries.json. The lines are Natural Earth's 1:50m coastline and land
borders (https://www.naturalearthdata.com, public domain). The airports are OurAirports' airports.csv
(https://ourairports.com/data, public domain).
"""

import csv
import gzip
import json
import math
import re
import struct
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "aurelia" / "data"


def cities(source: Path) -> bytes:
    found = sorted(json.loads(source.read_text(encoding="utf-8")).values(), key=lambda c: -c["population"])
    lines = []
    for city in found:
        state = city["admin1code"] if city["countrycode"] == "US" else ""
        if re.match(r"Paris \d", city["name"]):
            continue  # Paris by its districts
        lines.append("\t".join([city["name"], city["countrycode"], state, f"{city['latitude']:.4f}", f"{city['longitude']:.4f}",
                                str(city["population"]), city["timezone"]]))
    return "\n".join(lines).encode("utf-8")


def lines(source: Path) -> bytes:
    """Each line: how many points, then longitude and latitude in hundredths of a degree."""
    out = []
    for feature in json.loads(source.read_text(encoding="utf-8"))["features"]:
        shape = feature["geometry"]
        for part in [shape["coordinates"]] if shape["type"] == "LineString" else shape["coordinates"]:
            points = []
            for lon, lat, *_ in part:
                point = round(lon * 100), round(lat * 100)
                if not points or point != points[-1]:
                    points.append(point)
            if len(points) > 1:
                out.append(struct.pack("<H", len(points)) + b"".join(struct.pack("<hh", *point) for point in points))
    return struct.pack("<I", len(out)) + b"".join(out)


def countries(source: Path) -> bytes:
    found = json.loads(source.read_text(encoding="utf-8")).values()
    return "\n".join(f"{c['iso']}\t{c['name']}" for c in sorted(found, key=lambda c: c["iso"])).encode("utf-8")


def airports(source: Path) -> bytes:
    """The large ones that airlines fly to: code, name, city, country, US state, position, time zone of the nearest city."""
    with gzip.open(OUT / "cities.tsv.gz", "rt", encoding="utf-8") as text:
        towns = [(float(f[3]), float(f[4]), f[6], f[1]) for f in (line.rstrip("\n").split("\t") for line in text)]
    out = []
    with source.open(encoding="utf-8", newline="") as text:
        for row in csv.DictReader(text):
            if row["type"] != "large_airport" or row["scheduled_service"] != "yes" or not re.fullmatch(r"[A-Z]{3}", row["iata_code"]):
                continue
            lat, lon = float(row["latitude_deg"]), float(row["longitude_deg"])
            near = min((t for t in towns if t[3] == row["iso_country"]), key=lambda t: (t[0] - lat) ** 2 + ((t[1] - lon) * math.cos(math.radians(lat))) ** 2, default=None)
            city = re.split(r"[,(/]", row["municipality"])[0].strip()
            out.append("\t".join([row["iata_code"], " ".join(row["name"].split()), city, row["iso_country"], row["iso_region"][3:] if row["iso_country"] == "US" else "",
                                  f"{lat:.4f}", f"{lon:.4f}", near[2] if near else ""]))
    return "\n".join(sorted(out)).encode("utf-8")


if __name__ == "__main__" and sys.argv[1] == "--airports":
    body = airports(Path(sys.argv[2]))
    (OUT / "airports.tsv.gz").write_bytes(gzip.compress(body, 9, mtime=0))
    print("airports.tsv.gz", len(body), "->", (OUT / "airports.tsv.gz").stat().st_size)
elif __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    made = {"cities.tsv.gz": cities(Path(sys.argv[1])), "countries.tsv.gz": countries(Path(sys.argv[2])),
            "lines.bin.gz": lines(Path(sys.argv[3])) + lines(Path(sys.argv[4]))}
    for name, body in made.items():
        (OUT / name).write_bytes(gzip.compress(body, 9, mtime=0))
        print(name, len(body), "->", (OUT / name).stat().st_size)
