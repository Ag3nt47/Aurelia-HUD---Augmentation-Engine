# Data

| | |
|---|---|
| `cities.tsv.gz` | Towns and cities of 5,000 people and more: name, country, US state, position, people, time zone. From [GeoNames](https://www.geonames.org), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); cut down to these columns |
| `countries.tsv.gz` | Country codes and names, from the same source |
| `lines.bin.gz` | Coastlines and land borders at 1:50m, rounded to a hundredth of a degree. From [Natural Earth](https://www.naturalearthdata.com), public domain |
| `airports.tsv.gz` | Large airports with airline service: code, name, city, position, time zone. From [OurAirports](https://ourairports.com/data/), public domain |
| `sights.tsv` | Parks, mountains and landmarks: name, country, position, time zone, other names. Written for Aurelia |
| `things.npz` | Names of 2,327 things and how each reads to the recogniser, [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) (Apache-2.0). Names from ImageNet's simple labels, [Open Images](https://storage.googleapis.com/openimages/web/index.html) (CC BY 4.0) and the Oxford flowers list |
| `aspects.npz` | What there is to say about a picture as a whole, such as setting, weather, light and plants, and how each reads to the same recogniser. The words were written for Aurelia |
| `atlas.npz` | What the near side of the Moon and Mars look like, and the names of what is on them. Names from the [Gazetteer of Planetary Nomenclature](https://planetarynames.wr.usgs.gov) (USGS and IAU); the Moon from the camera of LRO (NASA/GSFC/Arizona State University), Mars from Viking (NASA/USGS). Public domain |

`english.txt.gz` (`tools/build_english.py`): 63,596 usual English words, to tell a word from a scrap of one. From
[SCOWL](http://wordlist.aspell.net) by Kevin Atkinson and others, by way of the npm package *wordlist-english*;
[its terms](../../third_party/scowl/COPYRIGHT).

`clothes.npz` (`tools/build_clothes.py`): how some 150 sorts of clothing, from a leather jacket to hoop earrings, read to the same
recogniser. The names were written for Aurelia.

`tools/build_places.py` makes the first four, `build_things.py`, `build_aspects.py` and `build_atlas.py` in the same folder the others.

`clues.npz` (`tools/build_clues.py`): how each of the clues in `mind/cluebook.py`, such as a birch wood or a kind of kerb,
reads to the recogniser. The words are written here. From where on each counts was measured on 400 street views of
*OpenStreetView-5M* (CC BY-SA 4.0), in the selection https://huggingface.co/datasets/giahuy4205/osv5m-im2gps3k-nearby-v1; no
picture is in the file. Those that said nothing about a country were left out.

`lands.npz` (`tools/build_lands.py`): how the streets and the land of 114 countries would be described to the recogniser.
The descriptions are written here. How sharply they are to be read was fitted on 324 street views with a known country from
the dataset *google-streetview-images-by-country* (MIT); no picture is in the file.

`made.npz` (`tools/build_made.py`): 769 numbers that set pictures made by an AI apart from others. Learned from 963 pictures
of the *Real vs AI Corpus*, Zitacron, 2026, https://huggingface.co/datasets/Zitacron/real-vs-ai-corpus, CC BY 4.0; what is
here was worked out from them and holds no picture. Tested on 140 pictures of another collection it told the two kinds apart
98 times in 100. At 80 percent and more it found 86 in 100 of the made ones and was wrong about 1 in 70 of the real ones,
and about none of 82 more photos. A second collection was left out: ordinary photos and charts were filed under "AI" in it.
Programs that are newer than these pictures may get past it.

`flags.npz` (`tools/build_flags.py`): the flags of 232 countries and territories, of England, Scotland and Wales, and of the European
Union, each as a chart of 48 by 32 fields in nine colours, and how its name reads to the same recogniser. The charts were worked out from the drawings of
[flag-icons](https://github.com/lipis/flag-icons) 7.10, Copyright (c) 2013 Panayiotis Lipiridis, MIT licence; none of the drawings is in the file.

`where8.onnx` (`tools/build_where8.py`): the network that finds lettering, PP-OCRv5 mobile detector by PaddlePaddle
(https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx, Apache License 2.0), changed: fifteen of its heaviest layers are in
8 bits. It is used on the processor only, where a short trial at the start shows it is the quicker one, and the whole one on a graphics card. In 48 looks at six videos that were not used to make it,
it took half the time and lost 4 of 451 boxes, none of them one the whole network was sure of. It also finds about a hundred more: some are
small lettering, others windows and number-less fronts of cars, which the reader then finds empty.

`brands.tsv.gz` (`tools/build_brands.py`): 18,477 names of shops and makes, the countries in which each stands, and its number in Wikidata. From the
[name-suggestion-index](https://github.com/osmlab/name-suggestion-index), BSD 3-Clause; [its terms](../../third_party/name-suggestion-index/LICENSE.md).

`outfit.npz` (`tools/build_clothes.py`): how eleven kinds of uniform, ordinary clothes, and some forty things that people carry would be
described to the recogniser. The descriptions are written here. From where on a uniform counts was measured on 92 people cut out of photos of
*Open Images* (CC BY 2.0) and of street films; no picture is in the file.
