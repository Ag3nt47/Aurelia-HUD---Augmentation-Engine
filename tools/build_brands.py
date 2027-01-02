"""Builds aurelia/data/brands.tsv.gz: names of shops, firms and makes, and in which countries they stand.

    python tools/build_brands.py nsi.min.json

nsi.min.json is the list of the name-suggestion-index (npm package "name-suggestion-index", dist/json), BSD-3-Clause.
"""

import gzip
import json
import re
import sys
from pathlib import Path

#: Groups in which a brand only stands beside what it is known for.
BESIDE = ("toilets", "surveillance", "playground", "parking", "atm", "vending_machine", "charging_station", "recycling", "monitoring_station", "post_box", "parcel_locker", "waste_basket", "drinking_water", "photo_booth")
#: What the map calls a thing, where that is no word for a person.
SAID = {"fast_food": "fast food", "fuel": "petrol station", "doityourself": "DIY store", "car": "car dealer", "car_repair": "garage", "charging_station": "charging station", "hairdresser": "hairdresser",
        "clothes": "clothes shop", "shoes": "shoe shop", "mobile_phone": "phone shop", "department_store": "department store", "convenience": "convenience store", "variety_store": "variety store",
        "yes": "", "company": "company", "estate_agent": "estate agent", "atm": "bank", "chemist": "chemist", "electronics": "electronics shop", "furniture": "furniture shop", "bakery": "bakery"}


def main() -> None:
    rows: dict[str, list] = {}
    groups = json.loads(Path(sys.argv[1]).read_text("utf-8"))["nsi"]
    for path, group in sorted(groups.items(), key=lambda one: one[0].split("/")[-1] in BESIDE):
        if not path.startswith("brands/"):
            continue                            # whose lamp posts and schools those are is not what stands over a shop
        value = path.split("/")[-1]
        for item in group.get("items", []):
            tags, where = item.get("tags", {}), item.get("locationSet", {})
            there = [str(one).lower() for one in where.get("include", ["001"])]
            lands = sorted({one[:2] for one in there if re.fullmatch(r"[a-z]{2}(-.*)?(\.geojson)?", one)})
            if "001" in there or not lands:             # everywhere, or a part of the world: no country is ruled out
                lands = []
            names = {tags.get("brand"), tags.get("name"), tags.get("brand:en"), tags.get("name:en")} - {None}
            for name in names:
                name = " ".join(name.split())
                if not 3 <= len(name) <= 40:
                    continue
                known = rows.setdefault(name, [set(lands), tags.get("brand:wikidata") or "", "" if value in BESIDE else SAID.get(value, value.replace("_", " ")), not lands])
                known[0] |= set(lands)
                known[3] |= not lands
    lines = [f"{name}\t{'' if anywhere else ','.join(sorted(lands)).upper()}\t{data}\t{kind}" for name, (lands, data, kind, anywhere) in sorted(rows.items())]
    target = Path(__file__).parents[1] / "aurelia" / "data" / "brands.tsv.gz"
    target.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), 9, mtime=0))
    print(len(lines), "names,", target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
