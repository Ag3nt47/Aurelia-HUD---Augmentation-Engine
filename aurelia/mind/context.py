"""What kind of picture this is, and what stands around the thing looked at.

A yellow disc is a Sun, a Moon, a ball or a coin: what it is shows in what is around it. And a disc of one flat
colour in a sky of one flat colour is drawn, not photographed, so nobody is told about its craters. Worked out
from the picture's own numbers, with no model: how few colours it has, how flat they lie, how dark the sky is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import numpy as np


@dataclass(frozen=True)
class Context:
    drawn: bool = False                 # flat colours with hard edges: a drawing, a cartoon, a logo
    sky: str = ""                       # night or day, when the thing is a disc with sky around it
    name: str = ""                      # what the surroundings make of it: Moon, Sun
    why: str = ""                       # in words, for the box and the sentence

    @property
    def told(self) -> bool:
        return self.drawn or bool(self.name)


def _small(picture: Any, most: int = 160) -> np.ndarray:
    step = max(1, int(np.ceil(max(picture.shape[:2]) / most)))
    return np.ascontiguousarray(picture[::step, ::step, :3])


def drawn(picture: Any) -> bool:
    """Whether this is a drawing: few colours, and each lying flat, also away from the background."""
    if picture is None or picture.ndim != 3 or min(picture.shape[:2]) < 12:
        return False
    small = _small(picture).astype(np.int32)
    coarse = small >> 4
    keys = (coarse[:, :, 0] << 8) | (coarse[:, :, 1] << 4) | coarse[:, :, 2]
    values, counts = np.unique(keys, return_counts=True)
    order = np.argsort(counts)[::-1]
    cover = np.cumsum(counts[order]) / keys.size
    few = int(np.searchsorted(cover, 0.92)) + 1
    # Flat: a pixel whose neighbours to the right and below are all but the same colour, in full depth.
    same = (np.abs(small[:-1, :-1] - small[1:, :-1]).max(axis=2) <= 3) & (np.abs(small[:-1, :-1] - small[:-1, 1:]).max(axis=2) <= 3)
    ground = keys[:-1, :-1] == values[order[0]]
    rest = ~ground
    if rest.sum() < 0.04 * keys.size:           # one colour and nothing on it tells nothing
        return False
    return few <= 12 and float(same.mean()) >= 0.82 and float(same[rest].mean()) >= 0.66


def disc(picture: Any) -> bool:
    """Whether the cut-out is one round thing of one colour, filling its box as a circle does."""
    if picture is None or picture.ndim != 3:
        return False
    height, width = picture.shape[:2]
    if min(height, width) < 12 or not 0.8 <= width / height <= 1.25:
        return False
    small = _small(picture, 96).astype(np.int32)
    h, w = small.shape[:2]
    middle = small[h // 2 - 1:h // 2 + 2, w // 2 - 1:w // 2 + 2].reshape(-1, 3).mean(axis=0)
    like = np.abs(small - middle).max(axis=2) <= 28
    yy, xx = np.mgrid[0:h, 0:w]
    inside = ((yy - (h - 1) / 2) / (h / 2)) ** 2 + ((xx - (w - 1) / 2) / (w / 2)) ** 2 <= 0.86 ** 2
    corners = ((yy - (h - 1) / 2) / (h / 2)) ** 2 + ((xx - (w - 1) / 2) / (w / 2)) ** 2 >= 1.12 ** 2
    return float(like[inside].mean()) >= 0.85 and (corners.sum() == 0 or float(like[corners].mean()) <= 0.25)


def sky(wide: Any, box: tuple[int, int, int, int]) -> str:
    """Night or day, by the ring around the box in the wider picture: dark, or light and blue. Nothing where it is neither."""
    if wide is None or wide.ndim != 3:
        return ""
    x, y, w, h = (int(v) for v in box)
    height, width = wide.shape[:2]
    mask = np.ones((height, width), bool)
    mask[max(0, y - h // 8):y + h + h // 8, max(0, x - w // 8):x + w + w // 8] = False
    mask[: max(0, y - h), :] = mask[min(height, y + 2 * h):, :] = False
    mask[:, : max(0, x - w)] = mask[:, min(width, x + 2 * w):] = False
    ring = wide[mask][:, :3].astype(np.float32)
    if len(ring) < 50:
        return ""
    blue, green, red = ring.mean(axis=0)        # her pictures are blue, green, red
    light = 0.299 * red + 0.587 * green + 0.114 * blue
    even = float(ring.std(axis=0).mean())
    if even > 48:
        return ""                               # a busy picture around it is no sky
    if light < 95 and blue >= red - 6:
        return "night"
    if light > 140 and blue > red + 18:
        return "day"
    return ""


def read(picture: Any, wide: Optional[Any] = None, box: Optional[tuple[int, int, int, int]] = None) -> Context:
    """The picture of the thing itself; the wider picture and where the thing lies in it, when there is one."""
    is_drawn = drawn(wide if wide is not None else picture) if picture is not None else False
    if wide is None or box is None or not disc(picture):
        return Context(drawn=is_drawn, why="flat colours with hard edges: a drawing" if is_drawn else "")
    around = sky(wide, box)
    if not around:
        return Context(drawn=is_drawn, why="flat colours with hard edges: a drawing" if is_drawn else "")
    small = _small(picture, 48).astype(np.float32)
    bright = float((0.114 * small[:, :, 0] + 0.587 * small[:, :, 1] + 0.299 * small[:, :, 2]).mean())
    if bright < 110:
        return Context(drawn=is_drawn, sky=around)
    name = "Moon" if around == "night" else "Sun"
    return Context(drawn=is_drawn, sky=around, name=name, why=f"a bright disc in a {'night' if around == 'night' else 'daytime'} sky" + (", drawn in flat colours" if is_drawn else ""))
