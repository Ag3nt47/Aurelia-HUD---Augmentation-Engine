"""Reads a 3D model from a file and works out what it is: its size, its triangles and parts, whether it is closed, and
how much it holds where it is.

Four kinds are read, with nothing but numpy: ``.obj``, ``.stl`` (as text and as bytes), ``.gltf`` and ``.glb``. A file is
data from anywhere: every count, offset and index in it is checked before it is used, nothing it names is fetched from the
network or from outside its own folder, and what is too large is refused with a sentence.
"""

from __future__ import annotations

import base64
import binascii
import csv
import io
import json
import math
import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote

import numpy as np

from ..sense.privacy import redact

ENDINGS = (".obj", ".stl", ".gltf", ".glb")
MOST_BYTES = 80 * 1024 * 1024
MOST_JSON = 16 * 1024 * 1024
MOST_TRIANGLES = 500_000
MOST_POINTS = 3 * MOST_TRIANGLES
MOST_NODES = 10_000             # of a scene, counted as often as they are used
MOST_PARTS = 64                 # what comes after the largest is shown as one
FARTHEST = 1e12                 # a coordinate beyond it is a mistake in the file
REST = "the rest"               # what an .obj puts before the first part it names
_WHERE = re.compile(r"^(?:[a-z][a-z0-9+.-]+:|[\\/]|[A-Za-z]:)", re.IGNORECASE)


class MeshError(ValueError):
    """Why a model is not shown, in a sentence for the person."""


@dataclass
class Part:
    name: str
    triangles: int
    size: tuple[float, float, float]
    centre: tuple[float, float, float]
    closed: bool
    turned: bool = False                    # no hole in it, but its faces do not agree on which side is out
    volume: Optional[float] = None          # where it is closed
    value: Optional[float] = None           # a figure put on it, as a temperature


@dataclass
class Mesh:
    name: str
    points: Optional[np.ndarray]            # (n, 3) float64
    faces: Optional[np.ndarray]             # (m, 3) int64
    of: Optional[np.ndarray]                # (m,) the part of each face
    parts: list[Part]
    size: tuple[float, float, float]
    metres: Optional[float] = None          # what one unit is, where the format says it
    shells: bool = False                    # its parts are the pieces that hang together, as the file names none
    notes: list[str] = field(default_factory=list)

    @property
    def triangles(self) -> int:
        return sum(part.triangles for part in self.parts)

    def lighter(self) -> "Mesh":
        """Without its points and faces: what it is stays known once it is made ready to be drawn."""
        self.points = self.faces = self.of = None
        return self

    @property
    def closed(self) -> bool:
        return all(part.closed for part in self.parts)

    @property
    def volume(self) -> Optional[float]:
        return sum(part.volume for part in self.parts) if self.closed else None

    def called(self, words: str) -> Optional[int]:
        """The part that goes by these words."""
        plain = lambda text: " ".join(re.findall(r"[^\W_]+", text.casefold()))      # noqa: E731
        asked = re.sub(r"^(?:the|its|my|part) ", "", plain(words))
        names = [plain(part.name) for part in self.parts]
        if asked in names:
            return names.index(asked)
        near = [n for n, name in enumerate(names) if asked and set(asked.split()) <= set(name.split())]
        return near[0] if len(near) == 1 else None

    # -- in words ---------------------------------------------------------------------------------------------
    def long(self, length: float) -> str:
        return _figure(length) if self.metres is None else _metric(length * self.metres)

    def across(self, size: tuple[float, float, float]) -> str:
        if self.metres is None:
            return " × ".join(_figure(side) for side in size)
        unit, times = _unit(max(size) * self.metres)
        return " × ".join(_figure(side * self.metres * times) for side in size) + f" {unit}"

    def holds(self, volume: float) -> str:
        if self.metres is None:
            return f"{_figure(volume)} cubic units"
        litres = volume * self.metres ** 3 * 1000
        return f"{_figure(litres / 1000)} m³" if litres >= 1000 else f"{_figure(litres)} l" if litres >= 1 else f"{_figure(litres * 1000)} cm³"

    def facts(self) -> list[tuple[str, str]]:
        rows = [("Size", self.across(self.size)), ("Triangles", f"{self.triangles:,}"), ("Pieces" if self.shells else "Parts", str(len(self.parts))), ("Closed", self._closed())]
        if self.volume is not None:
            rows.append(("Volume", self.holds(self.volume)))
        return rows

    def _closed(self) -> str:
        if self.closed:
            return "yes"
        if len(self.parts) == 1:
            return "no hole, but its faces disagree on which side is out" if self.parts[0].turned else "no, it has open edges"
        shut = sum(part.closed for part in self.parts)
        return f"{shut} of {len(self.parts)}" if shut else "no"

    def unit(self) -> str:
        return "" if self.metres is not None else "The file does not say its unit; most such files are in millimetres."

    def says(self) -> str:
        """What it is, to be said aloud."""
        size = self.across(self.size).replace(" × ", " by ")
        many = f"{len(self.parts)} {'pieces' if self.shells else 'parts'}, " if len(self.parts) > 1 else ""
        shut = f"closed, {self.holds(self.volume)}" if self.volume is not None else "not closed, so I give no volume"
        return f"{self.name}. {size}{'' if self.metres is not None else ', in the units of the file'}, {self.triangles:,} triangle{'' if self.triangles == 1 else 's'}, {many}{shut}."


def _figure(value: float) -> str:
    if value and (abs(value) >= 1e7 or abs(value) < 0.001):
        return f"{value:.2e}"
    return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:.3g}"


def _unit(metres: float) -> tuple[str, float]:
    return ("km", 0.001) if metres >= 2000 else ("m", 1.0) if metres >= 1 else ("cm", 100.0) if metres >= 0.1 else ("mm", 1000.0)


def _metric(metres: float) -> str:
    unit, times = _unit(metres)
    return f"{_figure(metres * times)} {unit}"


def plain(name: Any, instead: str = "part") -> str:
    """A name out of a file, fit to be shown."""
    text = "".join(c if c.isprintable() else " " for c in str(name or "")[:200])
    return redact(" ".join(text.split()))[:48] or instead


# -- a file -----------------------------------------------------------------------------------------------------
def load(path: Path) -> Mesh:
    """The model in a file. Raises ``MeshError``. Takes up to seconds: never on the window's thread."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in ENDINGS:
        raise MeshError(f"I read {', '.join(ENDINGS[:-1])} and {ENDINGS[-1]} models, and this is none of them.")
    data = _bytes(path, MOST_BYTES)
    if not data:
        raise MeshError("The file is empty.")
    try:
        if data[:4] == b"glTF" or kind in (".gltf", ".glb"):
            raw = _gltf(data, path.parent)
        elif kind == ".stl":
            raw = _stl(data)
        else:
            raw = _obj(data)
        return _finish(plain(path.stem, "Model"), raw)
    except MeshError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error, RecursionError, AttributeError, binascii.Error):
        raise MeshError("The file is damaged: what it says about itself does not fit together.") from None
    except MemoryError:
        raise MeshError("The model is too large for the memory there is.") from None


def _bytes(path: Path, most: int) -> bytes:
    if str(path).startswith(("\\\\", "//")):
        raise MeshError("That file is on another computer. I open models from this one only.")
    try:
        if not path.is_file():                  # a pipe or a device would never come to an end
            raise MeshError("There is no such file.")
        if path.stat().st_size > most:
            raise MeshError(f"The file is larger than {most // 1024 ** 2} MB. That is more than I draw.")
        with open(path, "rb") as file:
            data = file.read(most + 1)
    except OSError:
        raise MeshError("The file cannot be read.") from None
    if len(data) > most:
        raise MeshError(f"The file is larger than {most // 1024 ** 2} MB. That is more than I draw.")
    return data


@dataclass
class _Raw:
    points: np.ndarray
    faces: np.ndarray
    of: np.ndarray
    names: list[str]
    values: dict[int, float] = field(default_factory=dict)
    metres: Optional[float] = None
    notes: list[str] = field(default_factory=list)


def _enough(triangles: int) -> None:
    if triangles > MOST_TRIANGLES:
        raise MeshError(f"It has more than {MOST_TRIANGLES:,} triangles. That is more than I draw.")


# -- .obj ----------------------------------------------------------------------------------------------------------
def _obj(data: bytes) -> _Raw:
    points: list[str] = []
    corners: list[int] = []
    objects: dict[str, int] = {}
    groups: dict[str, int] = {}
    of_object: list[int] = []
    of_group: list[int] = []
    here = there = -1
    count = 0
    text = data.decode("utf-8", "replace").replace("\\\r\n", " ").replace("\\\n", " ")
    for line in io.StringIO(text):
        if line.startswith("v "):
            row = line.split(None, 4)[1:4]
            if len(row) < 3:
                raise MeshError("The file is damaged: a point in it has no three figures.")
            points += row
            count += 1
            if count > MOST_POINTS:
                raise MeshError("It has more points than I draw.")
        elif line.startswith("f "):
            if len(line) > 20_000:
                raise MeshError("The file is damaged: a face in it has thousands of corners.")
            face = [int(corner.split("/", 1)[0]) for corner in line.split("#", 1)[0].split()[1:]]
            face = [corner - 1 if corner > 0 else count + corner if corner else -1 for corner in face]      # a negative one counts back from here
            for n in range(1, len(face) - 1):
                corners += (face[0], face[n], face[n + 1])
                of_object.append(here)
                of_group.append(there)
            _enough(len(of_object))
        elif line.startswith(("o ", "g ")):
            known, name = (objects, line[2:].strip()[:200]) if line[0] == "o" else (groups, line[2:].strip()[:200])
            number = known.setdefault(name, len(known)) if len(known) < 100_000 or name in known else 0
            here, there = (number, there) if line[0] == "o" else (here, number)
    if not of_object:
        raise MeshError("There are no faces in it, only points or lines." if points else "There is no model in it.")
    named, of = (objects, of_object) if len(objects) > 1 or not groups else (groups, of_group)
    names = [*named, REST]
    return _Raw(np.array(list(map(float, points)), dtype=np.float64).reshape(-1, 3), np.array(corners, dtype=np.int64).reshape(-1, 3),
                np.where(np.array(of, dtype=np.int64) < 0, len(names) - 1, np.array(of, dtype=np.int64)), names)


# -- .stl ----------------------------------------------------------------------------------------------------------
def _stl(data: bytes) -> _Raw:
    told = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    if len(data) >= 84 and len(data) == 84 + 50 * told or not data.lstrip()[:5].lower() == b"solid":       # some programs begin their bytes with "solid" too: the length tells
        _enough(told)
        if not told:
            raise MeshError("There are no triangles in it.")
        if len(data) < 84 + 50 * told:
            raise MeshError("The file is cut short: it ends before its last triangle.")
        rows = np.frombuffer(data, dtype=np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("more", "<u2")]), count=told, offset=84)
        points = rows["points"].reshape(-1, 3).astype(np.float64)
        return _Raw(points, np.arange(len(points), dtype=np.int64).reshape(-1, 3), np.zeros(told, dtype=np.int64), [""])
    figures: list[str] = []
    of: list[int] = []
    names: list[str] = []
    inside = 0
    for line in io.StringIO(data.decode("utf-8", "replace")):
        words = line.split(None, 4)
        first = words[0].lower() if words else ""
        if first == "vertex":
            if len(words) < 4:
                raise MeshError("The file is damaged: a corner in it has no three figures.")
            figures += words[1:4]
            inside += 1
        elif first == "endfacet":
            if inside != 3:
                raise MeshError("The file is damaged: a triangle in it has no three corners.")
            inside = 0
            of.append(max(0, len(names) - 1))
            _enough(len(of))
        elif first == "solid" and len(names) < 100_000:
            names.append(line.strip()[5:].strip()[:200])
    if inside:
        raise MeshError("The file is cut short: it ends before its last triangle.")
    if not of:
        raise MeshError("There are no triangles in it.")
    points = np.array(list(map(float, figures)), dtype=np.float64).reshape(-1, 3)
    return _Raw(points, np.arange(len(points), dtype=np.int64).reshape(-1, 3), np.array(of, dtype=np.int64), names or [""])


# -- .gltf and .glb ----------------------------------------------------------------------------------------------------
_KINDS = {5120: np.dtype("<i1"), 5121: np.dtype("<u1"), 5122: np.dtype("<i2"), 5123: np.dtype("<u2"), 5125: np.dtype("<u4"), 5126: np.dtype("<f4")}
_PACKED = {"KHR_draco_mesh_compression": "Draco", "EXT_meshopt_compression": "meshopt"}


def _whole(value: Any, most: int, instead: Optional[int] = None) -> int:
    """A count or a place out of the file: a whole number from 0 up."""
    if value is None and instead is not None:
        return instead
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= most:
        raise MeshError("The file is damaged: a number in it is out of place.")
    return value


class _Gltf:
    def __init__(self, data: bytes, folder: Path) -> None:
        self.folder, self.bin = folder, b""
        if data[:4] == b"glTF":
            version, length = struct.unpack_from("<II", data, 4)
            if version != 2 or length > len(data):
                raise MeshError("It is an old kind of .glb. I read version 2." if version != 2 else "The file is cut short.")
            at, pieces = 12, []
            while at + 8 <= length and len(pieces) < 8:
                size, kind = struct.unpack_from("<II", data, at)
                if at + 8 + size > length:
                    raise MeshError("The file is cut short.")
                pieces.append((kind, data[at + 8:at + 8 + size]))
                at += 8 + size
            if not pieces or pieces[0][0] != 0x4E4F534A:
                raise MeshError("The file is damaged: its description is missing.")
            data = pieces[0][1]
            self.bin = next((piece for kind, piece in pieces[1:] if kind == 0x004E4942), b"")
        if len(data) > MOST_JSON:
            raise MeshError("Its description alone is larger than I read.")
        self.told = json.loads(data.decode("utf-8-sig"))
        if not isinstance(self.told, dict):
            raise MeshError("There is no model in it.")
        packed = [name for extension, name in _PACKED.items() if extension in self.list("extensionsRequired")]
        if packed:
            raise MeshError(f"It is packed with {packed[0]}, which I cannot unpack. Exported without compression, I can show it.")
        self._buffers: dict[int, bytes] = {}

    def list(self, name: str) -> list:
        got = self.told.get(name, [])
        if not isinstance(got, list):
            raise MeshError("The file is damaged: its description is not in order.")
        return got

    def buffer(self, number: int) -> bytes:
        if number not in self._buffers:
            one = self.list("buffers")[number]
            address, size = one.get("uri"), _whole(one.get("byteLength"), MOST_BYTES)
            if address is None:
                data = self.bin if number == 0 else b""
            elif not isinstance(address, str):
                raise MeshError("The file is damaged: a buffer in it has no address.")
            elif address.startswith("data:"):
                data = base64.b64decode(address.partition(",")[2], validate=True)
            else:
                data = self._beside(unquote(address))
            if len(data) < size:
                raise MeshError("The figures that belong to it are missing or cut short.")
            self._buffers[number] = data
            if sum(map(len, self._buffers.values())) > MOST_BYTES:
                raise MeshError(f"It is larger than {MOST_BYTES // 1024 ** 2} MB. That is more than I draw.")
        return self._buffers[number]

    def _beside(self, address: str) -> bytes:
        """A file that belongs to the model: from its own folder or below, never from elsewhere."""
        if _WHERE.match(address) or "\0" in address or "\\" in address:
            raise MeshError("It asks for a file from elsewhere. I read only what lies beside it.")
        folder, path = self.folder.resolve(), (self.folder / address).resolve()
        if not path.is_relative_to(folder):
            raise MeshError("It asks for a file from elsewhere. I read only what lies beside it.")
        if not path.is_file():
            raise MeshError(f"The file {plain(Path(address).name)} that belongs to it is not beside it.")
        return _bytes(path, MOST_BYTES)

    def accessor(self, number: Any, kind: str) -> np.ndarray:
        one = self.list("accessors")[_whole(number, 10 ** 6)]
        across = {"SCALAR": 1, "VEC3": 3}[kind]
        dtype = _KINDS.get(one.get("componentType"))
        if one.get("type") != kind or dtype is None:
            raise MeshError("The file is damaged: its figures are not of the kind it needs.")
        count = _whole(one.get("count"), 3 * MOST_TRIANGLES)
        if "sparse" in one:
            raise MeshError("Its figures are stored in a sparse way that I do not read.")
        if one.get("bufferView") is None:
            return np.zeros((count, across))
        view = self.list("bufferViews")[_whole(one["bufferView"], 10 ** 6)]
        data = self.buffer(_whole(view.get("buffer"), 10 ** 4))
        begin, long = _whole(view.get("byteOffset"), MOST_BYTES, 0), _whole(view.get("byteLength"), MOST_BYTES)
        inside, wide = _whole(one.get("byteOffset"), MOST_BYTES, 0), dtype.itemsize * across
        step = _whole(view.get("byteStride"), 252, 0) or wide
        if step < wide or begin + long > len(data) or count and inside + step * (count - 1) + wide > long:
            raise MeshError("The file is damaged: it points beyond its own figures.")
        if not count:
            return np.zeros((0, across))
        got = np.ndarray((count, across), dtype=dtype, buffer=data, offset=begin + inside, strides=(step, dtype.itemsize))
        if one.get("normalized") and dtype.kind in "iu":
            return np.maximum(got / float(np.iinfo(dtype).max), -1.0)
        return got.copy()


def _matrix(node: dict) -> np.ndarray:
    def row(name: str, instead: list[float]) -> list[float]:
        got = node.get(name, instead)
        if not isinstance(got, list) or len(got) != len(instead):
            raise MeshError("The file is damaged: a part in it has no proper place.")
        return [float(value) for value in got]
    if "matrix" in node:
        return np.array(row("matrix", [0.0] * 16)).reshape(4, 4).T
    x, y, z, w = row("rotation", [0, 0, 0, 1])
    size = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / size, y / size, z / size, w / size
    made = np.eye(4)
    made[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                             [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(row("scale", [1, 1, 1]))
    made[:3, 3] = row("translation", [0, 0, 0])
    return made


def _gltf(data: bytes, folder: Path) -> _Raw:
    file = _Gltf(data, folder)
    nodes, meshes = file.list("nodes"), file.list("meshes")
    scenes = file.list("scenes")
    if scenes:
        roots = scenes[_whole(file.told.get("scene"), len(scenes) - 1, 0)].get("nodes", [])
    else:
        below = {child for node in nodes for child in node.get("children", [])}
        roots = [n for n in range(len(nodes)) if n not in below]
    if not nodes and meshes:                    # allowed, though rare: meshes that no scene places
        nodes = [{"mesh": n} for n in range(len(meshes))]
        roots = list(range(len(nodes)))
    points, faces, of, names, values, notes = [], [], [], [], {}, []
    known: dict[int, list[tuple[np.ndarray, np.ndarray]]] = {}
    count = triangles = seen = 0
    if len(roots) > MOST_NODES:
        raise MeshError("It has more parts than I draw.")
    waiting = [(_whole(number, len(nodes) - 1), np.eye(4), ()) for number in reversed(roots)]
    while waiting:
        number, above, path = waiting.pop()
        seen += 1
        if number in path or len(path) > 200:
            raise MeshError("The file is damaged: a part of it is inside itself.")
        node = nodes[number]
        place = above @ _matrix(node)
        below = node.get("children", [])
        if seen + len(waiting) + len(below) > MOST_NODES:
            raise MeshError("It has more parts than I draw.")
        waiting += [(_whole(child, len(nodes) - 1), place, (*path, number)) for child in reversed(below)]
        if node.get("mesh") is None:
            continue
        which = _whole(node["mesh"], len(meshes) - 1)
        if which not in known:
            known[which] = _primitives(file, meshes[which], notes)
            triangles_known = sum(len(corners) for shapes in known.values() for _, corners in shapes)
            _enough(triangles_known)
        for spots, corners in known[which]:
            triangles += len(corners)
            _enough(triangles)
            if count + len(spots) > MOST_POINTS:
                raise MeshError("It has more points than I draw.")
            points.append(spots @ place[:3, :3].T + place[:3, 3])
            faces.append((corners[:, ::-1] if np.linalg.det(place[:3, :3]) < 0 else corners) + count)      # a mirrored part is turned inside out
            of.append(np.full(len(corners), len(names), dtype=np.int64))
            count += len(spots)
        extras = node.get("extras")
        for name in ("temperature", "value"):
            if isinstance(extras, dict) and isinstance(extras.get(name), (int, float)) and not isinstance(extras[name], bool) and math.isfinite(extras[name]):
                values.setdefault(len(names), float(extras[name]))
        names.append(str(node.get("name") or meshes[which].get("name") or "")[:200])
    if not triangles:
        raise MeshError("There are no triangles in it." + (f" {notes[0]}" if notes else ""))
    return _Raw(np.concatenate(points), np.concatenate(faces), np.concatenate(of), names, values, 1.0, list(dict.fromkeys(notes)))


def _primitives(file: _Gltf, mesh: dict, notes: list[str]) -> list[tuple[np.ndarray, np.ndarray]]:
    out = []
    for one in mesh.get("primitives", []):
        mode = one.get("mode", 4)
        if mode not in (4, 5, 6):
            notes.append("Its loose points and lines are left out.")
            continue
        where = one.get("attributes", {}).get("POSITION")
        if where is None:
            continue
        spots = file.accessor(where, "VEC3").astype(np.float64)
        order = file.accessor(one["indices"], "SCALAR").reshape(-1).astype(np.int64) if one.get("indices") is not None else np.arange(len(spots), dtype=np.int64)
        if mode == 4:
            corners = order[:len(order) // 3 * 3].reshape(-1, 3)
        elif len(order) < 3:
            continue
        elif mode == 5:                         # a strip: each corner makes a triangle with the two before it, every second one the other way round
            corners = np.stack([order[:-2], order[1:-1], order[2:]], 1)
            corners[1::2] = corners[1::2][:, [1, 0, 2]]
        else:
            corners = np.stack([np.full(len(order) - 2, order[0]), order[1:-1], order[2:]], 1)
        if len(corners) and corners.max() >= len(spots):
            raise MeshError("The file is damaged: a triangle in it has a corner that is not there.")
        out.append((spots, corners))
    return out


# -- what it is ----------------------------------------------------------------------------------------------------------
def _finish(name: str, raw: _Raw) -> Mesh:
    points, faces, of, notes = raw.points, raw.faces, raw.of, raw.notes
    fine = np.isfinite(points).all(1) & (np.abs(points) < FARTHEST).all(1) if len(points) else np.zeros(0, dtype=bool)
    good = ((faces >= 0) & (faces < len(points))).all(1)
    good[good] = fine[faces[good]].all(1)
    if not good.any():
        raise MeshError("None of its triangles has three proper corners.")
    if not good.all():
        lost = int((~good).sum())
        notes.append(f"{lost:,} broken triangle{'' if lost == 1 else 's'} left out.")
        faces, of = faces[good], of[good]
    points, faces = _welded(points, faces)
    flat = (faces[:, 0] == faces[:, 1]) | (faces[:, 1] == faces[:, 2]) | (faces[:, 2] == faces[:, 0])
    faces, of = faces[~flat], of[~flat]         # they cover nothing
    if not len(faces):
        raise MeshError("Its triangles are all flat: there is nothing to show.")
    names, shells = raw.names, False
    used, of = np.unique(of, return_inverse=True)
    values = {n: raw.values[int(old)] for n, old in enumerate(used) if int(old) in raw.values}
    names = [plain(names[int(old)], "") if int(old) < len(names) else "" for old in used]
    if len(names) == 1 and names[0] == REST:
        names = [""]
    if len(used) == 1 and not values:
        pieces = _pieces(len(points), faces)
        if pieces.max() > 0:
            of, names, shells = pieces, ["" for _ in range(int(pieces.max()) + 1)], True
    counts = np.bincount(of)
    if len(counts) > MOST_PARTS:
        order = np.argsort(-counts, kind="stable")
        rank = np.empty(len(counts), dtype=np.int64)
        rank[order] = np.minimum(np.arange(len(counts)), MOST_PARTS - 1)
        of, names, values = rank[of], [*(names[int(n)] for n in order[:MOST_PARTS - 1]), "the small rest"], {int(rank[n]): value for n, value in values.items() if rank[n] < MOST_PARTS - 1}
        notes.append(f"It has {len(counts):,} parts; the smallest {len(counts) - MOST_PARTS + 1:,} are taken as one.")
    taken: dict[str, int] = {}
    for n, one in enumerate(names):
        one = one or (f"piece {n + 1}" if shells else name if len(names) == 1 else f"part {n + 1}")
        taken[one.casefold()] = again = taken.get(one.casefold(), 0) + 1
        names[n] = one if again == 1 else f"{one} {again}"
    parts = _measured(points, faces, of, names)
    for n, value in values.items():
        parts[n].value = value
    used = points[faces.reshape(-1)]
    return Mesh(name, points, faces, of, parts, tuple((used.max(0) - used.min(0)).tolist()), raw.metres, shells, notes)


def _welded(points: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Corners in the same place are one point, as an .stl writes each of them anew. Points that no triangle uses are gone."""
    used, faces = np.unique(faces, return_inverse=True)
    points, faces = points[used], faces.reshape(-1, 3)
    low = points.min(0)
    step = max(float((points.max(0) - low).max()), 1e-30) / (1 << 20)
    cell = np.round((points - low) / step).astype(np.int64)
    _, first, same = np.unique((cell[:, 0] << 42) | (cell[:, 1] << 21) | cell[:, 2], return_index=True, return_inverse=True)
    return points[first], same.reshape(-1)[faces]


def _pieces(count: int, faces: np.ndarray) -> np.ndarray:
    """For each face the number of the piece it hangs together with, the largest first."""
    label = np.arange(count)
    ends = np.concatenate([faces[:, :2], faces[:, 1:]])
    while True:
        low = np.minimum(label[ends[:, 0]], label[ends[:, 1]])
        fresh = label.copy()
        np.minimum.at(fresh, label[ends[:, 0]], low)
        np.minimum.at(fresh, label[ends[:, 1]], low)
        while True:                             # straight to the lowest of the piece, not step by step
            further = fresh[fresh]
            if (further == fresh).all():
                break
            fresh = further
        if (fresh == label).all():
            break
        label = fresh
    _, of = np.unique(label[faces[:, 0]], return_inverse=True)
    rank = np.empty(int(of.max()) + 1, dtype=np.int64)
    rank[np.argsort(-np.bincount(of), kind="stable")] = np.arange(len(rank))
    return rank[of]


def _measured(points: np.ndarray, faces: np.ndarray, of: np.ndarray, names: list[str]) -> list[Part]:
    many = len(names)
    # Every edge as it is walked round its triangle. In a closed skin each is walked as often one way as the other.
    begin, end = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]]), np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
    whose = np.tile(of, 3)
    key = np.minimum(begin, end) * len(points) + np.maximum(begin, end)
    edges, at = np.unique(key, return_inverse=True)
    pair = whose * len(edges) + at.reshape(-1)          # an edge that two parts share is one for each
    pair, at = np.unique(pair, return_inverse=True)
    at = at.reshape(-1)
    owner = pair // len(edges)
    ways, walked = np.bincount(at, weights=np.where(begin < end, 1.0, -1.0)), np.bincount(at)
    open_ = np.bincount(owner, weights=walked % 2 == 1, minlength=many) > 0
    turned = np.bincount(owner, weights=ways != 0, minlength=many) > 0
    parts, boxes, signed = [], [], []
    order = np.argsort(of, kind="stable")
    cuts = np.searchsorted(of[order], np.arange(many + 1))
    for n, name in enumerate(names):
        mine = points[faces[order[cuts[n]:cuts[n + 1]]]]
        low, high = mine.min((0, 1)), mine.max((0, 1))
        about = mine - (low + high) / 2         # near nought, so that a part far from it keeps its figures
        signed.append(float(np.einsum("ij,ij->i", about[:, 0], np.cross(about[:, 1], about[:, 2])).sum() / 6))
        boxes.append((low, high))
        parts.append(Part(name, len(mine), tuple((high - low).tolist()), tuple(((low + high) / 2).tolist()), not open_[n] and not turned[n], not open_[n] and bool(turned[n])))
    for n, part in enumerate(parts):
        if part.closed:
            low, high = boxes[n]
            hollow = signed[n] < 0 and any(m != n and (boxes[m][0] <= low).all() and (boxes[m][1] >= high).all() for m in range(many))
            part.volume = -abs(signed[n]) if hollow else abs(signed[n])         # a skin turned inwards inside another is a hollow in it
    return parts


# -- figures for its parts ------------------------------------------------------------------------------------------------
def values_beside(path: Path, mesh: Mesh, what: str = "") -> tuple[dict[int, float], str]:
    """A figure for each part, from a small table beside the model: ``gear.csv``, or ``gear-temperatures.csv``, a part and a
    figure on each line. The table's name comes with them; empty when there is none that fits."""
    folder, stem = path.parent, path.stem.casefold()
    what = re.sub(r"s$", "", what.casefold())
    found = []
    try:
        with os.scandir(folder) as entries:
            for n, entry in enumerate(entries):
                name, ending = os.path.splitext(entry.name.casefold())
                if n > 5000:
                    break
                if ending in (".csv", ".tsv") and name.startswith(stem) and entry.is_file() and entry.stat().st_size < 200_000:
                    if re.fullmatch(r"[\s_.-]*(?:values|temperatures?|temps?|figures|" + re.escape(what or "values") + r"s?)?", name[len(stem):]):
                        found.append((not (what and what in name), name, Path(entry.path)))
    except OSError:
        return {}, ""
    for _, _, table in sorted(found):
        try:
            text = table.read_text(encoding="utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(text), csv.Sniffer().sniff(text[:2000], ",;\t") if text.strip() else "excel"))
        except (OSError, csv.Error):
            rows = [re.split(r"[,;\t]", line) for line in text.splitlines()]
        got = {}
        for row in rows[:5000]:
            if len(row) >= 2 and (part := mesh.called(row[0])) is not None and (value := figure(row[1])) is not None:
                got[part] = value
        if got:
            return got, table.name
    return {}, ""


def figure(text: Any) -> Optional[float]:
    """The number at the head of a text, as "63.5 °C"."""
    if isinstance(text, bool):
        return None
    found = re.match(r"\s*(-?\d{1,12}(?:[.,]\d{1,12})?(?:[eE][+-]?\d{1,3})?)(?![\d.,])", str(text))
    value = float(found[1].replace(",", ".")) if found else math.nan
    return value if abs(value) < 1e15 else None
