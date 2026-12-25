# Data

| | |
|---|---|
| `cities.tsv.gz` | Cities of 15,000 people and more: name, country, US state, position, people, time zone. From [GeoNames](https://www.geonames.org), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); cut down to these columns |
| `countries.tsv.gz` | Country codes and names, from the same source |
| `lines.bin.gz` | Coastlines and land borders at 1:50m, rounded to a hundredth of a degree. From [Natural Earth](https://www.naturalearthdata.com), public domain |
| `airports.tsv.gz` | Large airports with airline service: code, name, city, position, time zone. From [OurAirports](https://ourairports.com/data/), public domain |

`tools/build_places.py` makes all four.
