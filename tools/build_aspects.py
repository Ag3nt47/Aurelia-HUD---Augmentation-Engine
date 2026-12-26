"""Writes aurelia/data/aspects.npz: what can be noticed about a picture besides what is in it.

    PYTHONPATH=. python tools/build_aspects.py FOLDER PHOTOS.npz

FOLDER holds the naming files of aurelia.mind.eyes; PHOTOS.npz has V, how some hundred photos of all kinds read to the
recogniser. "Indoors" fits nearly any photo a little: what counts is how much better it fits this one.
"""

import sys
from pathlib import Path

import numpy as np

from aurelia.mind.eyes import Eyes

#: aspect: what is said | how it would be described, one or more ways parted by ";"
ASPECTS = {
    "setting": """savanna|a photo taken in the savanna;an african grassland
forest|a photo taken in a forest;woodland in the background
jungle|a photo taken in a tropical jungle
desert|a photo taken in a desert;sand dunes in the background
beach|a photo taken on a beach by the sea
mountains|a photo taken in the mountains;mountains in the background
a meadow or lawn|a photo taken on a lawn;a grassy meadow
a garden or park|a photo taken in a garden;a photo taken in a park
a zoo enclosure|an animal in a zoo enclosure
a city street|a photo taken on a city street
a country road|a photo taken on a country road
a museum or showroom|a car on display in a museum;an exhibition hall with spotlights
a garage or workshop|a photo taken in a garage;a workshop
a car park|a photo taken in a parking lot
a race track|a photo taken at a race track;a sports event with spectators
an airfield|a photo taken at an airport;an aircraft on the runway
in the air|flying in the sky;an aircraft in flight against the sky
open water|a photo taken on open water;the sea
under water|an underwater photo
a snowy place|a snowy landscape in winter
a farm|a photo taken on a farm
a kitchen|a photo taken in a kitchen
a living room|a photo taken in a living room
an office|a photo taken in an office
a shop|a photo taken inside a shop
a restaurant table|a photo taken on a restaurant table
a studio with a plain background|a product photo on a plain white background;a studio photo
space|an astronomy photo of space""",
    "weather": """sunny|a photo taken in bright sunshine;a clear blue sky on a sunny day
overcast|a photo taken on an overcast day;a grey cloudy sky
foggy|a photo taken in thick fog
raining|a photo taken in the rain;wet from the rain
snowing|a photo taken while it is snowing
stormy|dark storm clouds in the sky
indoors|a photo taken indoors""",
    "light": """daylight|a photo taken in daylight
low sun, early or late in the day|a photo taken at golden hour;warm low sunlight at sunset
dusk|a photo taken at dusk;the blue hour after sunset
night|a photo taken at night
lamps or spotlights|a photo lit by spotlights;artificial light indoors""",
    "plants": """green grass|green grass
dry grass|dry yellow grass
reeds or bamboo|bamboo;tall reeds
conifers|pine trees;conifer trees
broad-leaved trees|broadleaf trees with green leaves
palm trees|palm trees
cactus|cactus plants
flowers|flowers in bloom
ferns|fern leaves
autumn leaves|trees with autumn leaves
none|no plants at all;bare ground and buildings""",
    "wheels": """wire-spoke wheels|a car with wire spoke wheels
alloy wheels|a car with alloy wheels
steel wheels with hubcaps|a car with steel wheels and chrome hubcaps
off-road tyres|a car with chunky off-road tyres
racing slicks|a race car with wide slick tyres""",
    "condition": """well kept|a shiny car in excellent condition
restored classic|a beautifully restored classic car
rusty|a rusty old car
damaged|a car with crash damage;a dented wrecked car
dirty|a very dirty muddy car""",
    "doing": """resting|an animal lying down and resting
sleeping|an animal sleeping with closed eyes
standing|an animal standing still
walking|an animal walking
running|an animal running fast
eating|an animal eating
drinking|an animal drinking water
swimming|an animal swimming
flying|a bird or insect flying in the air
roaring or yawning|an animal with its mouth wide open, showing its teeth
playing|animals playing with each other""",
    "made": """photograph|a photograph
painting|a painting on canvas
drawing|a pencil drawing
cartoon|a cartoon illustration
computer picture|a 3d computer render;a screenshot of a video game
statue or model|a statue;a small toy model""",
}


def main(folder: Path, photos: Path) -> None:
    eyes = Eyes(4, folder)
    rows, table = [], []
    given = [(aspect, *line.split("|")) for aspect, lines in ASPECTS.items() for line in lines.splitlines()]
    found = iter(eyes._embed([f"{way}." for _, _, ways in given for way in ways.split(";")]))      # all at once: the model is large to load
    for aspect, said, ways in given:
        row = sum(next(found) for _ in ways.split(";"))
        rows.append(f"{aspect}\t{said}")
        table.append(row / np.linalg.norm(row))
    table = np.array(table)
    target = Path(__file__).resolve().parent.parent / "aurelia" / "data" / "aspects.npz"
    seen = np.load(photos)["V"].astype(np.float32)
    seen = seen / np.linalg.norm(seen, axis=1, keepdims=True) @ table.T
    np.savez_compressed(target, names=np.array(rows), usual=seen.mean(0).astype(np.float32), spread=seen.std(0).astype(np.float32), table=np.round(table * 127 / np.abs(table).max()).astype(np.int8))
    print(len(rows), "aspects,", round(target.stat().st_size / 1e3), "kB")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
