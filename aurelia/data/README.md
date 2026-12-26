# Data

| | |
|---|---|
| `cities.tsv.gz` | Cities of 15,000 people and more: name, country, US state, position, people, time zone. From [GeoNames](https://www.geonames.org), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); cut down to these columns |
| `countries.tsv.gz` | Country codes and names, from the same source |
| `lines.bin.gz` | Coastlines and land borders at 1:50m, rounded to a hundredth of a degree. From [Natural Earth](https://www.naturalearthdata.com), public domain |
| `airports.tsv.gz` | Large airports with airline service: code, name, city, position, time zone. From [OurAirports](https://ourairports.com/data/), public domain |
| `sights.tsv` | Parks, mountains and landmarks: name, country, position, time zone, other names. Written for Aurelia |
| `things.npz` | Names of 2,327 things and how each reads to the recogniser, [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) (Apache-2.0). Names from ImageNet's simple labels, [Open Images](https://storage.googleapis.com/openimages/web/index.html) (CC BY 4.0) and the Oxford flowers list |
| `aspects.npz` | What there is to say about a picture as a whole, such as setting, weather, light and plants, and how each reads to the same recogniser. The words were written for Aurelia |
| `atlas.npz` | What the near side of the Moon and Mars look like, and the names of what is on them. Names from the [Gazetteer of Planetary Nomenclature](https://planetarynames.wr.usgs.gov) (USGS and IAU); the Moon from the camera of LRO (NASA/GSFC/Arizona State University), Mars from Viking (NASA/USGS). Public domain |

`tools/build_places.py` makes the first four, `build_things.py`, `build_aspects.py` and `build_atlas.py` in the same folder the others.
