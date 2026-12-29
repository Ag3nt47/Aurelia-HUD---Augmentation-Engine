"""A trained eye for places: how much a picture looks like each of 100,000 spots on the earth.

This is GeoCLIP (Vicente Vivanco Cepeda and others, 2023, MIT) without the program it came with: the picture is read by
CLIP's larger model, and three small nets that know what the world looks like at a given latitude and longitude say how
well the two go together. Their numbers are read straight out of the package, as numbers: nothing in it is run.

It is a hunch and no knowledge. On 800 street views it had never seen, the country was right for 59 in 100 and among
the first three for 76, and one in three lay within 200 km. What stands on the signs always counts for more.
"""

from __future__ import annotations

import io
import logging
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from .places import _load, _place

SHARP = 40.0                    # how strongly the likeness is to be taken, fitted so that what is called 90 percent is right 9 times in 10
_MIDDLE, _SPREAD = np.array([.48145466, .4578275, .40821073], np.float32), np.array([.26862954, .26130258, .27577711], np.float32)
_PACKAGE, _LOOKS, _WORLD, _NEAREST = "geoclip.whl", "places.onnx", "world.npy", "towns.npy"
SPOTS = 100_000
KEEP_S = 90.0                   # the large model is let go of after so long without a picture
log = logging.getLogger("aurelia.mind")


def _numbers(package: zipfile.ZipFile, name: str) -> list[np.ndarray]:
    """The plain numbers in one of the package's files, in their order. The file is a zip of its own, with one entry of little-endian floats for each."""
    with zipfile.ZipFile(io.BytesIO(package.read(f"geoclip/model/weights/{name}_weights.pth"))) as held:
        entries = sorted((int(n.rsplit("/", 1)[1]), n) for n in held.namelist() if "/data/" in n)
        return [np.frombuffer(held.read(n), "<f4") for _, n in entries]


def flat(spots: np.ndarray) -> np.ndarray:
    """Latitude and longitude on a flat map that keeps areas equal, as the nets were taught."""
    a, b, c, d = 1.340264, -0.081106, 0.000893, 0.003796
    lat, lon = np.deg2rad(spots[:, 0]), np.deg2rad(spots[:, 1])
    t = np.arcsin(np.sqrt(3) / 2 * np.sin(lat))
    x = 2 * np.sqrt(3) * lon * np.cos(t) / (3 * (9 * d * t ** 8 + 7 * c * t ** 6 + 3 * b * t ** 2 + a))
    return np.stack([x, d * t ** 9 + c * t ** 7 + b * t ** 3 + a * t], 1) * 66.50336 / 180


def unit(spots: np.ndarray) -> np.ndarray:
    """Latitude and longitude as points on a ball, so that the nearest is the one with the largest product."""
    lat, lon = np.deg2rad(spots[:, 0]), np.deg2rad(spots[:, 1])
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], 1).astype(np.float32)


def km(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Between points on the ball."""
    return 12742 * np.arcsin(np.clip(np.linalg.norm(a - b, axis=-1) / 2, 0, 1))


class Nets:
    """The small nets: a picture's numbers, and a spot's, as the same kind of thing."""

    def __init__(self, package: Path) -> None:
        with zipfile.ZipFile(package) as held:
            image, spot = _numbers(held, "image_encoder_mlp"), _numbers(held, "location_encoder")
            lines = held.read("geoclip/model/gps_gallery/coordinates_100K.csv").decode("ascii").splitlines()[1:]
        self.spots = np.array([line.split(",") for line in lines], np.float64)
        self._image = [image[0].reshape(768, 768), image[1], image[2].reshape(512, 768), image[3]]
        self._layers = []
        for at in range(0, 27, 9):
            w = spot[at:at + 9]
            self._layers.append((w[0].reshape(256, 2), [(w[n].reshape(rows, -1), w[n + 1]) for n, rows in ((1, 1024), (3, 1024), (5, 1024), (7, 512))]))

    def picture(self, looks: np.ndarray) -> np.ndarray:
        a, b, c, d = self._image
        out = np.maximum(0, looks @ a.T + b) @ c.T + d
        return out / np.linalg.norm(out, axis=-1, keepdims=True)

    def places(self, spots: np.ndarray) -> np.ndarray:
        at, out = flat(spots), 0
        for waves, layers in self._layers:
            v = 2 * np.pi * at @ waves.T
            h = np.concatenate([np.cos(v), np.sin(v)], 1).astype(np.float32)
            for n, (weights, more) in enumerate(layers):
                h = h @ weights.T + more
                if n < 3:
                    np.maximum(h, 0, out=h)
            out = out + h
        return (out / np.linalg.norm(out, axis=1, keepdims=True)).astype(np.float32)


class World:
    """The spots, what each looks like, and the country each lies in."""

    def __init__(self, folder: Path) -> None:
        self.nets = Nets(folder / _PACKAGE)
        self.spots = self.nets.spots
        self.at = unit(self.spots)
        table = folder / _WORLD
        looks: Optional[np.ndarray] = None
        try:
            looks = np.load(table, mmap_mode="r")
        except (OSError, ValueError):
            pass
        if looks is None or looks.shape != (len(self.spots), 512):
            began = time.monotonic()
            made = np.concatenate([self.nets.places(self.spots[n:n + 2000]).astype(np.float16) for n in range(0, len(self.spots), 2000)])
            part = table.with_suffix(".part.npy")
            np.save(part, made)
            part.replace(table)
            log.info("Laid out the world in %.0f s", time.monotonic() - began)
            looks = np.load(table, mmap_mode="r")
        self.looks = looks
        towns = [_place(line) for held in _load().values() for line in held]
        near = self._nearest(towns, folder / _NEAREST)
        self.towns, self.town = towns, near
        self.country = np.array([t.country for t in towns])[near]
        self.state = np.array([t.state for t in towns])[near]
        self.lands, self.land = np.unique(self.country, return_inverse=True)
        self.states, self.of_state = np.unique(self.state, return_inverse=True)

    def _nearest(self, towns: list, kept: Path) -> np.ndarray:
        """The town each spot is nearest to. Some seconds of work, so it is kept, for this list of towns."""
        ball = unit(np.array([[t.lat, t.lon] for t in towns]))
        mark = np.array([len(towns), round(float(ball.sum()) * 100)], np.int64)
        try:
            held = np.load(kept)
            if len(held) == len(self.at) + 2 and (held[:2] == mark).all():
                return held[2:]
        except (OSError, ValueError):
            pass
        near = np.concatenate([(self.at[n:n + 2000] @ ball.T).argmax(1) for n in range(0, len(self.at), 2000)]).astype(np.int64)
        try:
            np.save(kept, np.concatenate([mark, near]))
        except OSError as error:
            log.info("The nearest towns are not kept: %s", error)
        return near

    def within(self, countries: Iterable[str]) -> np.ndarray:
        """Which spots lie in one of these."""
        return np.isin(self.lands, list(countries))[self.land]

    def likeness(self, picture: np.ndarray) -> np.ndarray:
        """How well the picture goes with every spot."""
        return np.concatenate([np.asarray(self.looks[n:n + 10000], np.float32) @ picture for n in range(0, len(self.looks), 10000)])


class Hunch:
    """Pictures in, a likelihood for every spot out."""

    def __init__(self, abilities: Any, threads: int = 2) -> None:
        self._abilities, self._threads = abilities, threads
        self._lock = threading.Lock()
        self._net: Any = None
        self._world: Optional[World] = None
        self._used = 0.0
        self._last: Optional[np.ndarray] = None

    def ready(self) -> bool:
        return self._abilities.has("places")

    def world(self) -> World:
        with self._lock:
            if self._world is None:
                self._world = World(self._abilities.folder("places"))
            return self._world

    def _looks(self, picture: np.ndarray) -> np.ndarray:
        """``picture`` has rows of blue, green, red. The model sees a square: of a wide picture, three, side by side."""
        import cv2
        import onnxruntime as ort
        with self._lock:
            if self._net is None:
                how = ort.SessionOptions()
                how.intra_op_num_threads = self._threads
                self._net = ort.InferenceSession(str(self._abilities.file("places", _LOOKS)), how, providers=["CPUExecutionProvider"])
            self._used = time.monotonic()
            height, width = picture.shape[:2]
            scale = 224 / min(height, width)
            small = cv2.resize(picture[..., :3], (max(224, round(width * scale)), max(224, round(height * scale))), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
            y, x = (small.shape[0] - 224) // 2, (small.shape[1] - 224) // 2
            given = ((small[y:y + 224, x:x + 224, ::-1].astype(np.float32) / 255 - _MIDDLE) / _SPREAD).transpose(2, 0, 1)[None]
            return self._net.run(["image_embeds"], {self._net.get_inputs()[0].name: given})[0][0].astype(np.float32)

    def look(self, pictures: Iterable[np.ndarray]) -> np.ndarray:
        """The logarithm of how likely each spot is. Several pictures of one place, such as frames of a video, are added up,
        but count for less than as many different photos would."""
        world, found = self.world(), []
        self._last = None
        for picture in pictures:
            seen = world.nets.picture(self._looks(picture))
            self._last = self._last if self._last is not None else seen
            found.append(world.likeness(seen))
        logs = SHARP * np.mean(found, axis=0) * len(found) ** 0.3
        logs -= logs.max()
        return logs - np.log(np.exp(logs).sum())

    def among(self, spots: Sequence[tuple[float, float]]) -> list[float]:
        """How well the picture looked at last goes with each of these, compared with one another. They add up to one."""
        if self._last is None or not len(spots):
            return [1 / max(1, len(spots))] * len(spots)
        logs = SHARP * (self.world().nets.places(np.asarray(spots, np.float64)) @ self._last)
        shares = np.exp(logs - logs.max())
        return [float(s) for s in shares / shares.sum()]

    def rest(self) -> None:
        """Lets go of the large model when it has not been wanted for a while."""
        if self._net is not None and time.monotonic() - self._used > KEEP_S:
            with self._lock:
                self._net = None
