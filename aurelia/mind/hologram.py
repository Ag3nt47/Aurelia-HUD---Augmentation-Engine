"""A 3D model as light: a mesh is thinned out to what an eye can take in, once, and then drawn with numpy alone, fast
enough to be turned by hand (a few milliseconds a picture on one processor core, and nothing asked of the graphics card).

What is drawn is not solid. The edges of its shape are lines, brighter where it bends sharply and along its outline, and
its skin is a dust of points that glows at the rim, so that what lies behind shows through. The thinned model is all that
is kept: a file of half a million triangles costs as little to turn as one of ten thousand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from .mesh import Mesh

EDGES = 5_500                   # lines kept of a model
DUST = 7_500                    # points of its skin
SAMPLES = 45_000                # dots a picture's lines are made of; more than that and they are drawn dotted
SHARP = math.cos(math.radians(28))
FAR = 4.2                       # how far away the eye is, in radii of the model
FILL = 0.45                     # its radius in the shorter side of the picture, before it is zoomed


@dataclass
class Shape:
    """A model as it is drawn: about the middle, one unit in radius."""
    points: np.ndarray          # (n, 3) float32
    ends: np.ndarray            # (e, 2)
    sides: np.ndarray           # (e, 2, 3) the way the faces on either side of an edge look; the same twice at an open edge
    sharp: np.ndarray           # (e,) an edge the shape bends at, or that nothing closes
    owner: np.ndarray           # (e,) its part
    dust: np.ndarray            # (d, 3)
    looks: np.ndarray           # (d, 3) the way the skin looks there
    dusted: np.ndarray          # (d,) its part
    middles: np.ndarray         # (parts, 3)
    away: np.ndarray            # (parts, 3) where each goes when it is taken apart

    @property
    def parts(self) -> int:
        return len(self.middles)


@dataclass
class View:
    turn: float = -0.6          # radians about the upright axis
    tilt: float = 0.42          # and towards the eye
    zoom: float = 1.0
    apart: float = 0.0          # 0 together, 1 taken apart

    def matrix(self) -> np.ndarray:
        """Rows are across, up, and towards the eye. The model's z is up."""
        c, s, u, v = math.cos(self.turn), math.sin(self.turn), math.cos(self.tilt), math.sin(self.tilt)
        return np.array([[c, -s, 0], [v * s, v * c, u], [-u * s, -u * c, v]], dtype=np.float32)


def shape(mesh: Mesh) -> Shape:
    """The model thinned out. Takes up to a second for a large one: never on the window's thread."""
    points = np.stack([mesh.points[:, 0], -mesh.points[:, 2], mesh.points[:, 1]], 1) if mesh.metres is not None else mesh.points      # glTF has y up
    faces, of = mesh.faces, mesh.of
    used = points[faces.reshape(-1)]            # a point that no triangle has left does not move it off the middle
    middle = (used.min(0) + used.max(0)) / 2
    points = (points - middle) / (float(np.sqrt(((used - middle) ** 2).sum(1).max())) or 1.0)
    many = len(mesh.parts)
    corners = points[faces]
    low, high = np.full((many, 3), np.inf), np.full((many, 3), -np.inf)
    np.minimum.at(low, of, corners.min(1))
    np.maximum.at(high, of, corners.max(1))
    middles = (low + high) / 2
    dust, looks, dusted = _dust(corners, of)
    for cells in (72, 56, 44, 34, 26, 20, 15, 11, 8, 6, 4):
        if len(faces) * 1.5 <= EDGES:
            break
        points, faces, of = _coarser(points, faces, of, cells, many)
    ends, sides, sharp, owner = _edges(points, faces, of)
    if len(ends) > EDGES:                       # a soup of loose triangles: the longest of its edges
        long = np.sqrt(((points[ends[:, 0]] - points[ends[:, 1]]) ** 2).sum(1))
        kept = np.argsort(-long, kind="stable")[:EDGES]
        ends, sides, sharp, owner = ends[kept], sides[kept], sharp[kept], owner[kept]
    used, ends = np.unique(ends, return_inverse=True)
    light = lambda figures: figures.astype(np.float32)      # noqa: E731
    return Shape(light(points[used]), ends.reshape(-1, 2), light(sides), sharp, owner, light(dust), light(looks), dusted, light(middles), light(_away(middles, high - low)))


def _dust(corners: np.ndarray, of: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points strewn evenly over the skin, the same ones every time."""
    looks = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    area = np.sqrt((looks ** 2).sum(1))
    if area.sum() <= 0:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
    chance = np.random.default_rng(7)
    which = np.minimum(np.searchsorted(np.cumsum(area), chance.random(DUST) * area.sum()), len(area) - 1)
    a, b = np.sqrt(chance.random(DUST)), chance.random(DUST)
    spot = corners[which]
    dust = spot[:, 0] * (1 - a)[:, None] + spot[:, 1] * (a * (1 - b))[:, None] + spot[:, 2] * (a * b)[:, None]
    return dust, looks[which] / np.maximum(area[which], 1e-30)[:, None], of[which]


def _coarser(points: np.ndarray, faces: np.ndarray, of: np.ndarray, cells: int, many: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """All points of a part that fall into one cell become one. What has shrunk to a line or a point is gone."""
    cell = np.floor((points + 1.0) * (cells / 2.0)).astype(np.int64).clip(0, cells)
    key = ((cell[:, 0] * (cells + 1) + cell[:, 1]) * (cells + 1) + cell[:, 2])[faces] * many + of[:, None]
    _, at = np.unique(key.reshape(-1), return_inverse=True)
    at = at.reshape(-1)
    count = np.maximum(np.bincount(at), 1)
    joined = np.stack([np.bincount(at, weights=points[faces.reshape(-1), axis]) / count for axis in range(3)], 1)
    faces = at.reshape(-1, 3)
    good = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])
    if not good.any():                          # all of it lies in one cell: it is left as it was
        return points, np.arange(0), of[:0]
    faces, of = faces[good], of[good]
    ordered = np.sort(faces, 1)
    _, first = np.unique((ordered[:, 0] * len(joined) + ordered[:, 1]) * len(joined) + ordered[:, 2], return_index=True)
    return joined, faces[first], of[first]


def _edges(points: np.ndarray, faces: np.ndarray, of: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    looks = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    looks = looks / np.maximum(np.sqrt((looks ** 2).sum(1)), 1e-30)[:, None]
    ends = np.concatenate([faces[:, :2], faces[:, 1:], faces[:, ::2]])
    ends.sort(1)
    face = np.tile(np.arange(len(faces)), 3)
    key = ends[:, 0] * len(points) + ends[:, 1]
    order = np.argsort(key, kind="stable")
    key = key[order]
    first = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]]))
    last = np.concatenate([first[1:], [len(key)]]) - 1
    one, two = looks[face[order[first]]], looks[face[order[last]]]
    sharp = (first == last) | ((one * two).sum(1) < SHARP)
    return ends[order[first]], np.stack([one, two], 1), sharp, of[face[order[first]]]


def _away(middles: np.ndarray, sizes: np.ndarray) -> np.ndarray:
    """Where the parts go when it is taken apart: outwards from its middle, and then further, each along the shortest way,
    until none is inside another. What shares a middle, as a shaft in its ring, is pulled off along the upright axis."""
    many = len(middles)
    if many < 2:
        return np.zeros_like(middles)
    at = middles + (middles - middles.mean(0)) * 0.45
    for _ in range(60):
        gap = at[:, None] - at[None]
        deep = (sizes[:, None] + sizes[None]) / 2 + 0.07 - np.abs(gap)
        within = (deep > 1e-4).all(2) & ~np.eye(many, dtype=bool)
        if not within.any():
            break
        shared = np.abs(gap).max(2) < 0.05
        axis = np.where(shared, 2, np.argmin(deep, 2))
        one, two = np.nonzero(within)
        along = axis[one, two]
        side = np.sign(gap[one, two, along])
        side = np.where(np.abs(gap[one, two, along]) < 1e-6, np.where(one < two, -1.0, 1.0), side)
        push = np.zeros_like(at)
        np.add.at(push, (one, along), side * deep[one, two, along] * 0.55)
        at = at + push / np.maximum(np.bincount(one, minlength=many) ** 0.5, 1)[:, None]
    away = at - at.mean(0) - (middles - middles.mean(0))
    return away


# -- a picture of it --------------------------------------------------------------------------------------------------------
@dataclass
class Picture:
    pixels: np.ndarray          # (height, width) uint32, premultiplied ARGB
    middles: np.ndarray         # (parts, 3) where the middle of each part is: across, down, and how near
    dust: np.ndarray            # (d, 3) the same for the points of its skin, to tell what is under the pointer


def draw(shape: Shape, view: View, width: int, height: int, colours: np.ndarray, strength: Optional[np.ndarray] = None, detail: float = 1.0) -> Picture:
    """``colours``: one (3,) from 0 to 1, or one for each part. ``strength``: how bright each part is, 1 as usual.
    ``detail``: less than 1 draws fewer dots, for a picture that is gone in a moment."""
    turned = view.matrix()
    eye = turned[2] * FAR
    moved = shape.away * view.apart
    reach = 1.0 if view.apart <= 0 or shape.parts < 2 else max(1.0, float(np.sqrt(((shape.middles + moved) ** 2).sum(1)).max()) + 0.35 * view.apart)
    scale = min(width, height) * FILL * view.zoom * FAR * (1.0 if view.apart <= 0 else 1.0 / reach)

    def seen(spots: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        at = spots @ turned.T
        big = scale / np.maximum(FAR - at[:, 2] / reach, 0.5)
        return width / 2 + at[:, 0] * big, height / 2 - at[:, 1] * big, at[:, 2]

    fewer = max(1, int(len(shape.dust) * min(1.0, detail))) if len(shape.dust) else 0        # they are strewn at random: any first ones are even too
    dusted, looks = shape.dusted[:fewer], shape.looks[:fewer]
    dust = shape.dust[:fewer] if view.apart <= 0 else shape.dust[:fewer] + moved[dusted]
    if view.apart <= 0:
        x, y, near = seen(shape.points)
        x0, y0, z0, x1, y1 = x[shape.ends[:, 0]], y[shape.ends[:, 0]], near[shape.ends[:, 0]], x[shape.ends[:, 1]], y[shape.ends[:, 1]]
        begins = shape.points[shape.ends[:, 0]]
    else:                                       # an edge goes with its part, and a point may belong to two
        begins = shape.points[shape.ends[:, 0]] + moved[shape.owner]
        x0, y0, z0 = seen(begins)
        x1, y1, _ = seen(shape.points[shape.ends[:, 1]] + moved[shape.owner])
    towards = eye * reach - begins
    front = np.einsum("ij,ikj->ik", towards, shape.sides) > 0
    outline = front[:, 0] != front[:, 1]
    before = front[:, 0] | front[:, 1]
    bright = np.where(outline, 0.95, np.where(shape.sharp, np.where(before, 0.72, 0.24), np.where(before, 0.17, 0.0))).astype(np.float32)
    bright *= 0.72 + 0.28 * z0 / reach
    if strength is not None:
        bright *= strength[shape.owner]
    where, light, whose = _lines(x0, y0, x1, y1, bright, width, height, int(SAMPLES * min(1.0, detail)))

    x, y, near = seen(dust)
    towards = eye * reach - dust
    slant = np.abs(np.einsum("ij,ij->i", towards, looks)) / np.sqrt(np.einsum("ij,ij->i", towards, towards))
    glow = (1.0 - slant) ** 3 * 0.55 + 0.05
    if strength is not None:
        glow *= strength[dusted]
    inside = (x >= 0) & (x < width - 1) & (y >= 0) & (y < height - 1)
    spot = y[inside].astype(np.int64) * width + x[inside].astype(np.int64)
    glow = glow[inside].astype(np.float64)
    each = np.concatenate([spot, spot + 1, spot + width, spot + width + 1])
    where, light = np.concatenate([where, each]), np.concatenate([light, np.tile(glow, 4)])
    size = width * height
    colours = np.asarray(colours, dtype=np.float32)
    if colours.ndim == 1:
        pixels = _ramp(colours)[np.minimum(np.bincount(where, weights=light, minlength=size)[:size] * 255 / 2.4, 255).astype(np.uint8)]
    else:
        part = np.concatenate([shape.owner[whose], np.tile(dusted[inside], 4)])
        # Three sums at the price of one: each part's red, green and blue stand side by side in one whole number that a float64
        # holds exactly, 17 bits apiece. Light in 63 steps, colour in 31: some 67 full lines may cross at one pixel.
        packed = (np.round(np.clip(colours, 0, 1) * 31).astype(np.int64) << np.array([34, 17, 0])).sum(1).astype(np.float64)
        sums = np.bincount(where, weights=np.rint(np.minimum(light, 1.0) * 63) * packed[part], minlength=size)[:size].astype(np.int64)
        pixels = np.empty((size, 4), dtype=np.uint8)        # blue, green, red and how opaque, as a little-endian machine lays them out
        for c, shift in enumerate((0, 17, 34)):
            pixels[:, c] = _TONE[np.minimum((sums >> shift & 0x1FFFF) >> 4, 293)]
        pixels[:, 3] = np.maximum(np.maximum(pixels[:, 0], pixels[:, 1]), pixels[:, 2])
        pixels = pixels.view(np.uint32).reshape(-1)
    x2, y2, z2 = seen(shape.middles + moved)
    return Picture(pixels.reshape(height, width), np.stack([x2, y2, z2], 1), np.stack([x, y, near], 1))


def _pack(red: np.ndarray, green: np.ndarray, blue: np.ndarray) -> np.ndarray:
    red, green, blue = ((one * 255).astype(np.uint32) for one in (red, green, blue))
    return np.maximum(np.maximum(red, green), blue) << 24 | red << 16 | green << 8 | blue       # light alone: as clear as it is dark


_TONE = ((1.0 - np.exp(-1.7 * np.linspace(0, 2.4, 294))) * 255).astype(np.uint8)        # 63 * 31 / 16 steps to a full light
_ramps: dict[bytes, np.ndarray] = {}


def _ramp(colour: np.ndarray) -> np.ndarray:
    """From nothing through the colour to nearly white, in 256 steps."""
    key = colour.tobytes()
    if key not in _ramps:
        if len(_ramps) > 8:
            _ramps.clear()
        amount = np.linspace(0, 2.4, 256)
        full = 1.0 - np.exp(-1.7 * amount)
        white = np.clip(amount - 1.0, 0, 1.4) / 1.4 * 0.7
        _ramps[key] = _pack(*(full * (one + (1 - one) * white) for one in colour))
    return _ramps[key]


def _lines(x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, bright: np.ndarray, width: int, height: int, most: int = SAMPLES) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """All lines at once: the pixels they touch, how much light each gets, and from which line."""
    dx, dy = x1 - x0, y1 - y0
    begin, end = np.zeros_like(x0), np.ones_like(x0)
    with np.errstate(divide="ignore", invalid="ignore"):        # only what lies in the picture, however near the eye is
        for start, along, last in ((x0, dx, width - 2.0), (y0, dy, height - 2.0)):
            one, two = -start / along, (last - start) / along
            still = along == 0
            out = still & ((start < 0) | (start > last))
            begin = np.maximum(begin, np.where(still, np.where(out, 2.0, 0.0), np.minimum(one, two)))
            end = np.minimum(end, np.where(still, 1.0, np.maximum(one, two)))
    shown = np.flatnonzero((end > begin) & (bright > 0.01))
    if not len(shown):
        return np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0, dtype=np.int64)
    x0, y0, dx, dy, begin, end, bright = (one[shown] for one in (x0, y0, dx, dy, begin, end, bright))
    span = end - begin
    long = np.maximum(np.abs(dx), np.abs(dy)) * span
    dots = long.astype(np.int64) + 1
    if (total := int(dots.sum())) > most:
        dots = np.maximum((dots * (most / total)).astype(np.int64), 1)
    owner = np.repeat(np.arange(len(dots)), dots)
    step = (np.arange(len(owner)) - np.repeat(np.cumsum(dots) - dots, dots)).astype(np.float32)
    part = span / dots
    x = (x0 + dx * (begin + part / 2))[owner] + step * (dx * part)[owner]
    y = (y0 + dy * (begin + part / 2))[owner] + step * (dy * part)[owner]
    light = bright.astype(np.float64)[owner]
    column, row = x.astype(np.int64), y.astype(np.int64)          # and light as float64: bincount is three times as quick with both
    flat = (np.abs(dx) >= np.abs(dy))[owner]
    rest = np.where(flat, y - row, x - column)
    spot = row * width + column
    return np.concatenate([spot, spot + np.where(flat, width, 1)]), np.concatenate([light * (1 - rest), light * rest]), np.concatenate([shown[owner]] * 2)
