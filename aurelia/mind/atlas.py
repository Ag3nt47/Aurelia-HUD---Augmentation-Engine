"""The Moon and Mars by name: which crater, sea or mountain is where in a picture of the whole disc.

The disc in the picture is laid against a map seen from every side, until one side fits. From then on every named place
has its spot in the picture. The names, sizes and where a name comes from are those of the IAU, kept by the USGS.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from importlib import resources
from typing import Optional

import numpy as np

#: Those everyone who knows the Moon or Mars would point out first.
FAMOUS = {"Tycho", "Copernicus", "Kepler", "Aristarchus", "Plato", "Clavius", "Ptolemaeus", "Langrenus", "Grimaldi", "Theophilus", "Archimedes", "Gassendi", "Eratosthenes", "Petavius", "Proclus", "Posidonius",
          "Mare Tranquillitatis", "Mare Serenitatis", "Mare Imbrium", "Mare Crisium", "Mare Nubium", "Mare Humorum", "Mare Fecunditatis", "Mare Nectaris", "Oceanus Procellarum", "Mare Frigoris", "Sinus Iridum", "Montes Apenninus",
          "Olympus Mons", "Valles Marineris", "Hellas Planitia", "Argyre Planitia", "Syrtis Major Planum", "Arsia Mons", "Pavonis Mons", "Ascraeus Mons", "Elysium Mons", "Gale", "Jezero", "Tharsis Montes", "Utopia Planitia", "Isidis Planitia"}
GAZETTEER = "https://planetarynames.wr.usgs.gov/Feature/"
FITS = 0.55                     # from here on the map and the picture show the same side
SMALL = 72


@dataclass(frozen=True)
class Feature:
    name: str
    sort: str                   # crater, lava plain, mountain ...
    lat: float
    lon: float
    km: float
    origin: str
    number: str
    x: float = 0.0              # its middle and half its width in the picture
    y: float = 0.0
    r: float = 0.0

    @property
    def link(self) -> str:
        return f"{GAZETTEER}{self.number}"

    @property
    def rows(self) -> dict[str, str]:
        return {"What": self.sort, "Across": f"{self.km:,.0f} km", "Named after": self.origin.strip('"'), "At": f"{abs(self.lat):.1f}° {'north' if self.lat >= 0 else 'south'}, {abs(self.lon):.1f}° {'east' if self.lon >= 0 else 'west'}"}


@dataclass(frozen=True)
class Fit:
    world: str
    score: float
    middle: tuple[float, float]
    radius: float
    turn: np.ndarray            # from the picture's directions to the world's


def disc(picture: np.ndarray) -> Optional[tuple[float, float, float]]:
    """The middle and radius of a bright disc on dark ground."""
    import cv2
    grey = cv2.GaussianBlur(cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY), (0, 0), max(1.0, min(picture.shape[:2]) / 200))
    edge = np.concatenate([grey[0], grey[-1], grey[:, 0], grey[:, -1]])
    ground = float(np.median(edge))
    if ground > 70:
        return None
    mask = (grey > ground + max(12.0, 0.18 * (np.percentile(grey, 97) - ground))).astype(np.uint8)
    outlines = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    if not outlines:
        return None
    largest = max(outlines, key=cv2.contourArea)
    if cv2.contourArea(largest) < 0.03 * grey.size:
        return None
    (x, y), radius = cv2.minEnclosingCircle(cv2.convexHull(largest))
    full = cv2.contourArea(cv2.convexHull(largest)) / (math.pi * radius * radius)
    return (x, y, radius) if full > 0.8 and radius > 24 else None


def _turns(lat: float, lon: float, roll: float) -> np.ndarray:
    """The matrix from the picture (right, up, towards us) to the world (x at lon 0, y at lon 90, z north)."""
    a, b, r = math.radians(lat), math.radians(lon), math.radians(roll)
    towards = np.array([math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)])
    right = np.array([-math.sin(b), math.cos(b), 0.0])
    up = np.cross(towards, right)
    return np.stack([math.cos(r) * right + math.sin(r) * up, -math.sin(r) * right + math.cos(r) * up, towards], 1)


class Atlas:
    def __init__(self) -> None:
        self._maps: dict[str, np.ndarray] = {}
        self._names: dict[str, list[Feature]] = {}
        self._sides: dict[str, tuple] = {}

    def _open(self, world: str) -> None:
        if world in self._maps:
            return
        import cv2
        with resources.files("aurelia.data").joinpath("atlas.npz").open("rb") as file:
            held = np.load(file)
            picture, lines = held[world], [str(line).split("\t") for line in held[f"{world}_names"]]
        self._names[world] = [Feature(name, sort, float(lat), float(lon), float(km), origin, number) for name, sort, lat, lon, km, origin, number in lines]
        self._maps[world] = cv2.imdecode(picture, cv2.IMREAD_GRAYSCALE).astype(np.float32)

    def names(self, world: str) -> list[Feature]:
        self._open(world)
        return self._names[world]

    def find(self, name: str) -> Optional[tuple[str, Feature]]:
        for world in ("moon", "mars"):
            for one in self.names(world):
                if one.name.casefold() == name.casefold():
                    return world, one
        return None

    def _side(self, world: str, turn: np.ndarray, grid: np.ndarray) -> np.ndarray:
        import cv2
        at = grid @ turn.T
        chart = self._maps[world]
        tall, wide = chart.shape
        y = (90 - np.degrees(np.arcsin(np.clip(at[..., 2], -1, 1)))) / 180 * tall - 0.5
        x = (np.degrees(np.arctan2(at[..., 1], at[..., 0])) + 180) / 360 * wide - 0.5
        return cv2.remap(chart, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    @staticmethod
    def _grid(size: int) -> tuple[np.ndarray, np.ndarray]:
        line = (np.arange(size) + 0.5) / size * 2 - 1
        x, down = np.meshgrid(line, line)
        inside = x * x + down * down < 0.9
        return np.stack([x, -down, np.sqrt(np.clip(1 - x * x - down * down, 0, 1))], -1), inside

    @staticmethod
    def _flat(picture: np.ndarray, inside: np.ndarray) -> np.ndarray:
        """Without the shade towards the edge: only what is lighter or darker than around it."""
        import cv2
        size = picture.shape[0]
        weight = inside.astype(np.float32)
        wide = cv2.GaussianBlur(picture * weight, (0, 0), size / 5) / (cv2.GaussianBlur(weight, (0, 0), size / 5) + 1e-3)
        return cv2.GaussianBlur((picture - wide) * weight, (0, 0), size / 60)

    def _score(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        a, b = a - a.mean(-1, keepdims=True), b - b.mean()
        return a @ b / (np.linalg.norm(a, axis=-1) * np.linalg.norm(b) + 1e-6)

    def fit(self, picture: np.ndarray, world: str) -> Optional[Fit]:
        """Which side of it is seen, and how it is turned. None when nothing fits well."""
        import cv2
        self._open(world)
        found = disc(picture)
        if not found:
            return None
        x, y, radius = found
        move = np.array([[SMALL / 2 / radius, 0, SMALL / 2 - x * SMALL / 2 / radius], [0, SMALL / 2 / radius, SMALL / 2 - y * SMALL / 2 / radius]], np.float32)
        grey = cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
        small = cv2.warpAffine(cv2.GaussianBlur(grey, (0, 0), max(0.5, radius / SMALL)), move, (SMALL, SMALL))
        grid, inside = self._grid(SMALL)
        lit = inside & (small > 0.3 * np.percentile(small[inside], 80))         # what lies in shadow says nothing
        if lit.sum() < 0.35 * inside.sum():
            return None
        seen = self._flat(small, inside)[lit]
        if world not in self._sides:
            spots = [(lat, lon) for lat in ((-6, 0, 6) if world == "moon" else (-24, -12, 0, 12, 24)) for lon in ((-7, 0, 7) if world == "moon" else range(-180, 180, 12))]
            sides = [self._flat(self._side(world, _turns(lat, lon, 0), grid), inside) for lat, lon in spots]
            self._sides[world] = (spots, sides)
        spots, sides = self._sides[world]
        best = (-1.0, 0.0, 0.0, 0.0)
        step = 6 if world == "moon" else 10
        for roll in range(0, 360, step):
            turned = np.stack([cv2.warpAffine(side, cv2.getRotationMatrix2D((SMALL / 2 - 0.5, SMALL / 2 - 0.5), roll, 1), (SMALL, SMALL))[lit] for side in sides])
            scores = self._score(turned, seen)
            n = int(scores.argmax())
            if scores[n] > best[0]:
                best = (float(scores[n]), *spots[n], -float(roll))
        score, lat, lon, roll = best
        if score < FITS - 0.15:
            return None
        for wide in (4.0, 2.0, 1.0, 0.5):           # closer and closer
            for _ in range(3):
                tries = [(lat + a * wide, lon + b * wide, roll + c * wide) for a, b, c in ((0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
                scores = self._score(np.stack([self._flat(self._side(world, _turns(*t), grid), inside)[lit] for t in tries]), seen)
                n = int(scores.argmax())
                score, (lat, lon, roll) = float(scores[n]), tries[n]
                if n == 0:
                    break
        return Fit(world, score, (x, y), radius, _turns(lat, lon, roll)) if score >= FITS else None

    def places(self, fit: Fit, most: int = 40) -> list[Feature]:
        """The named places in the picture that are large enough to see, the best known first."""
        km_wide = {"moon": 1737.4, "mars": 3389.5}[fit.world]
        out = []
        for one in self.names(fit.world):
            a, b = math.radians(one.lat), math.radians(one.lon)
            right, up, near = fit.turn.T @ np.array([math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)])
            r = one.km / 2 / km_wide * fit.radius
            if near < 0.28 or r < max(3.5, fit.radius / 90):
                continue
            out.append(Feature(one.name, one.sort, one.lat, one.lon, one.km, one.origin, one.number, fit.middle[0] + right * fit.radius, fit.middle[1] - up * fit.radius, max(r, 5.0)))
        return sorted(out, key=lambda f: (f.name not in FAMOUS, -f.km))[:most]
