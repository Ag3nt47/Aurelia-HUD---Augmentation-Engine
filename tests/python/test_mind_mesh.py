"""3D models read from files of four kinds, hostile ones too, and drawn as light."""

import base64
import json
import struct
import time

import numpy as np
import pytest

from aurelia.mind import hologram, mesh
from aurelia.mind.mesh import MeshError

CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
SIDES = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])


def box(size=(1, 1, 1), at=(0, 0, 0)):
    return CORNERS * size + at, SIDES


def ball(round_, high, radius=1.0):
    """So many triangles: 2 * round_ * (high - 1)."""
    turn, tilt = np.meshgrid(np.arange(round_) * 2 * np.pi / round_, np.linspace(0, np.pi, high + 1))
    points = np.stack([np.sin(tilt) * np.cos(turn), np.sin(tilt) * np.sin(turn), np.cos(tilt)], 2).reshape(-1, 3) * radius
    row, column = (one.reshape(-1) for one in np.meshgrid(np.arange(high), np.arange(round_), indexing="ij"))
    a, b = row * round_ + column, row * round_ + (column + 1) % round_
    return points, np.concatenate([np.stack([a, a + round_, b], 1), np.stack([b, a + round_, b + round_], 1)])


def obj(path, **parts):
    lines, count = [], 1
    for name, (points, faces) in parts.items():
        lines += [f"o {name}", *("v %f %f %f" % tuple(point) for point in points), *("f %d//1 %d//1 %d//1" % tuple(face + count) for face in faces)]
        count += len(points)
    path.write_text("\n".join(lines))
    return path


def stl(path, *parts):
    corners = np.concatenate([points[faces] for points, faces in parts]).astype("<f4")
    rows = np.zeros(len(corners), dtype=[("n", "<f4", 3), ("p", "<f4", (3, 3)), ("m", "<u2")])
    rows["p"] = corners
    path.write_bytes(b"solid but not text".ljust(80, b" ") + struct.pack("<I", len(corners)) + rows.tobytes())
    return path


def gltf(nodes, meshes=1, **more):
    points, faces = box()
    data = points.astype("<f4").tobytes() + faces.astype("<u2").tobytes()
    told = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "meshes": [{"name": "Cube", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}] * meshes,
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3"}, {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 96}, {"buffer": 0, "byteOffset": 96, "byteLength": 72}], "buffers": [{"byteLength": len(data)}]}
    return {**told, **more}, data


def glb(path, told, data):
    text = json.dumps(told).encode()
    text += b" " * (-len(text) % 4)
    whole = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(data), 0x004E4942) + data
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(whole)) + whole)
    return path


# -- what it is ----------------------------------------------------------------------------------------------------
def test_an_obj_says_what_it_is(tmp_path):
    found = mesh.load(obj(tmp_path / "rig.obj", Lid=box((4, 2, 1), (0, 0, 5)), Base=box((4, 2, 3))))
    assert [part.name for part in found.parts] == ["Lid", "Base"] and found.triangles == 24 and found.closed
    assert found.size == pytest.approx((4, 2, 6)) and found.volume == pytest.approx(8 + 24)
    words = found.says()
    assert "4 by 2 by 6" in words and "24 triangles" in words and "2 parts" in words and "32 cubic units" in words and "in the units of the file" in words


def test_an_open_model_has_no_volume(tmp_path):
    points, faces = box()
    found = mesh.load(obj(tmp_path / "open.obj", Tray=(points, faces[:-2])))
    assert not found.closed and found.volume is None and "not closed" in found.says() and "cubic" not in found.says()
    assert dict(found.facts())["Closed"] == "no, it has open edges" and "Volume" not in dict(found.facts())


def test_faces_that_disagree_give_no_volume(tmp_path):
    points, faces = box()
    faces = faces.copy()
    faces[0] = faces[0][::-1]
    part = mesh.load(obj(tmp_path / "turned.obj", Box=(points, faces))).parts[0]
    assert not part.closed and part.turned and part.volume is None


def test_both_kinds_of_stl(tmp_path):
    found = mesh.load(stl(tmp_path / "two.stl", box((10, 10, 10)), box((2, 2, 2), (20, 0, 0))))        # its bytes begin with "solid", as some programs write them
    assert found.shells and [part.name for part in found.parts] == ["piece 1", "piece 2"] and found.volume == pytest.approx(1008) and "2 pieces" in found.says()
    points, faces = box((3, 3, 3))
    text = "solid cube\n" + "".join("facet normal 0 0 0\n outer loop\n" + "".join("  vertex %e %e %e\n" % tuple(point) for point in points[face]) + " endloop\nendfacet\n" for face in faces) + "endsolid cube\n"
    (tmp_path / "text.stl").write_text(text)
    found = mesh.load(tmp_path / "text.stl")
    assert found.volume == pytest.approx(27) and found.triangles == 12 and found.parts[0].name == "cube"


def test_a_hollow_is_taken_off(tmp_path):
    points, faces = box((2, 2, 2), (1, 1, 1))
    found = mesh.load(stl(tmp_path / "hollow.stl", box((4, 4, 4)), (points, faces[:, ::-1])))
    assert found.volume == pytest.approx(64 - 8) and found.parts[1].volume == pytest.approx(-8)


def test_a_ball_holds_what_a_ball_holds(tmp_path):
    assert mesh.load(stl(tmp_path / "ball.stl", ball(200, 100, 10))).volume == pytest.approx(4 / 3 * np.pi * 1000, rel=0.002)


def test_a_glb_places_its_parts(tmp_path):
    told, data = gltf([{"children": [1, 2], "scale": [2, 2, 2]}, {"name": "Lid", "mesh": 0, "translation": [0, 1, 0], "extras": {"temperature": 71.5}}, {"name": "Mirror", "mesh": 0, "matrix": [-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]}])
    found = mesh.load(glb(tmp_path / "rig.glb", told, data))
    assert [part.name for part in found.parts] == ["Lid", "Mirror"] and found.size == pytest.approx((4, 4, 2))
    assert found.volume == pytest.approx(16) and found.metres == 1.0 and "16 m³" in found.says()          # a mirrored part is not inside out
    assert found.parts[0].value == 71.5 and found.parts[1].value is None


def test_a_gltf_reads_only_what_lies_beside_it(tmp_path):
    folder = tmp_path / "inside"
    folder.mkdir()
    told, data = gltf([{"mesh": 0}])
    (tmp_path / "secret.bin").write_bytes(data)
    path = folder / "cube.gltf"

    def with_(address):
        path.write_text(json.dumps({**told, "buffers": [{"byteLength": len(data), "uri": address}]}))
        return mesh.load(path)
    for address in ("../secret.bin", str(tmp_path / "secret.bin"), "%2e%2e/secret.bin", "http://example.com/x.bin", "file:///etc/passwd", "\\\\server\\x.bin", "//server/x.bin"):
        with pytest.raises(MeshError, match="elsewhere"):
            with_(address)
    with pytest.raises(MeshError, match="not beside it"):
        with_("lost.bin")
    (folder / "link.bin").symlink_to(tmp_path / "secret.bin")
    with pytest.raises(MeshError, match="elsewhere"):
        with_("link.bin")
    (folder / "own.bin").write_bytes(data)
    assert with_("own.bin").volume == pytest.approx(1)
    assert with_("data:application/octet-stream;base64," + base64.b64encode(data).decode()).triangles == 12


# -- files that mean harm, or are broken -----------------------------------------------------------------------------
def test_hostile_gltf_is_refused_with_a_sentence(tmp_path):
    told, data = gltf([{"mesh": 0}])
    change = lambda key, n, **more: {key: [{**one, **more} if m == n else one for m, one in enumerate(told[key])]}      # noqa: E731
    circle = {"nodes": [{"children": [1]}, {"children": [0], "mesh": 0}]}
    many = {"nodes": [{"children": [1] * 5000}, {"children": [2] * 5000}, {"mesh": 0}]}
    for wrong in (circle, many, change("accessors", 0, count=10 ** 9), change("accessors", 0, count=9), change("accessors", 0, byteOffset=10 ** 6), change("accessors", 0, count=-1), change("accessors", 0, componentType=7), change("accessors", 1, count=True),
                  change("bufferViews", 0, byteOffset=10 ** 7), change("bufferViews", 0, byteStride=2), change("bufferViews", 0, buffer=5), {"buffers": [{"byteLength": 10 ** 9}]}, {"nodes": [{"mesh": 3}]}, {"nodes": 5}, {"nodes": [None]}, {"scenes": [{"nodes": [-1]}]},
                  {"nodes": [{"mesh": 0, "matrix": [1, 2]}]}, {"nodes": [{"mesh": 0, "scale": ["x", 1, 1]}]}, {"nodes": [{"mesh": 0, "translation": [float("nan"), 0, 0]}]},
                  {"extensionsRequired": ["KHR_draco_mesh_compression"]}):
        with pytest.raises(MeshError) as told_:
            mesh.load(glb(tmp_path / "x.glb", {**told, **wrong}, data))
        assert str(told_.value).endswith(".") and "Error" not in str(told_.value)
    huge = mesh.load(glb(tmp_path / "x.glb", {**told, "nodes": [{"mesh": 0, "scale": [1e300, 1, 1]}]}, data))
    assert max(huge.size) <= 1 and "broken triangles left out" in huge.notes[0]
    beyond = data[:96] + np.full(36, 60000, dtype="<u2").tobytes()
    with pytest.raises(MeshError, match="corner that is not there"):
        mesh.load(glb(tmp_path / "x.glb", told, beyond))
    whole = glb(tmp_path / "x.glb", told, data).read_bytes()
    for cut in (0, 3, 8, 15, 40, len(whole) - 30):
        (tmp_path / "cut.glb").write_bytes(whole[:cut])
        with pytest.raises(MeshError):
            mesh.load(tmp_path / "cut.glb")
    (tmp_path / "deep.gltf").write_text("[" * 200_000)
    with pytest.raises(MeshError):
        mesh.load(tmp_path / "deep.gltf")


def test_hostile_stl_and_obj_are_refused(tmp_path, monkeypatch):
    cases = {"none.stl": b"", "lies.stl": b"\0" * 80 + struct.pack("<I", 4_000_000_000) + b"\0" * 50, "cut.stl": b"\0" * 80 + struct.pack("<I", 100) + b"\0" * 500, "empty.stl": b"\0" * 80 + struct.pack("<I", 0), "text.stl": b"solid x\nfacet\nouter loop\nvertex 1 2\n",
             "short.stl": b"solid x\nfacet\nvertex 1 2 3\nvertex 1 2 3\nendfacet\n", "words.stl": b"solid x\nvertex a b c\nvertex a b c\nvertex a b c\nendfacet\n", "point.obj": b"v 1 2 3\n", "far.obj": b"v 0 0 0\nv 1 0 0\nf 1 2 9\n", "back.obj": b"v 0 0 0\nf -5 -6 -7\n",
             "nan.obj": b"v nan 0 0\nv inf 0 0\nv 0 0 1e40\nf 1 2 3\n", "flat.obj": b"v 0 0 0\nf 1 1 1\n", "words.obj": b"v a b c\nf 1 2 3\n", "long.obj": b"v 0 0 0\nf " + b"1 " * 50_000, "zero.obj": b"\0" * 1000, "deep.obj": b"v 1\nf 1 2 3"}
    for name, data in cases.items():
        (tmp_path / name).write_bytes(data)
        with pytest.raises(MeshError):
            mesh.load(tmp_path / name)
    monkeypatch.setattr(mesh, "MOST_TRIANGLES", 100)
    with pytest.raises(MeshError, match="more than 100 triangles"):
        mesh.load(stl(tmp_path / "ball.stl", ball(20, 10)))
    monkeypatch.setattr(mesh, "MOST_BYTES", 1000)
    with pytest.raises(MeshError, match="larger"):
        mesh.load(tmp_path / "ball.stl")
    for name in ("x.exe", "lost.obj", "."):
        with pytest.raises(MeshError):
            mesh.load(tmp_path / name)
    with pytest.raises(MeshError, match="another computer"):
        mesh._bytes(__import__("pathlib").PureWindowsPath(r"\\server\share\x.stl"), 10)


def test_random_damage_never_ends_in_anything_but_a_sentence(tmp_path):
    chance = np.random.default_rng(3)
    told, data = gltf([{"mesh": 0}])
    for path in (glb(tmp_path / "x.glb", told, data), stl(tmp_path / "x.stl", box()), obj(tmp_path / "x.obj", A=box(), B=box(at=(3, 0, 0)))):
        whole = bytearray(path.read_bytes())
        for _ in range(250):
            broken = bytearray(whole)
            for at in chance.integers(0, len(whole), 4):
                broken[at] = int(chance.integers(0, 256))
            path.write_bytes(broken)
            try:
                hologram.shape(mesh.load(path))
            except MeshError as error:
                assert str(error).endswith(".")


def test_a_broken_triangle_is_left_out_and_told(tmp_path):
    points, faces = box()
    path = obj(tmp_path / "x.obj", Box=(points, faces))
    path.write_text(path.read_text() + "\nf 1 2 99\n")
    found = mesh.load(path)
    assert found.triangles == 12 and found.notes == ["1 broken triangle left out."]


def test_names_out_of_a_file_are_tamed(tmp_path):
    points, faces = box()
    path = obj(tmp_path / "x.obj", A=(points, faces), B=(points + 3, faces))
    path.write_text(path.read_text().replace("o A", "o password: hunter2\x07\x1b[31m").replace("o B", "o " + "b" * 5000))
    names = [part.name for part in mesh.load(path).parts]
    assert "hunter2" not in names[0] and names[0].isprintable() and len(names[1]) <= 48


def test_very_many_parts_are_gathered(tmp_path):
    found = mesh.load(stl(tmp_path / "x.stl", *(box((1 + n % 3, 1, 1), (n * 5, 0, 0)) for n in range(150))))
    assert len(found.parts) == mesh.MOST_PARTS and found.parts[-1].name == "the small rest" and found.triangles == 1800 and "150 parts" in found.notes[0]


# -- figures for its parts ------------------------------------------------------------------------------------------------
def test_figures_come_from_a_table_beside_it(tmp_path):
    path = obj(tmp_path / "gear.obj", Housing=box(), Shaft=box(at=(3, 0, 0)), Lid=box(at=(6, 0, 0)))
    found = mesh.load(path)
    assert mesh.values_beside(path, found, "temperatures") == ({}, "")
    (tmp_path / "other.csv").write_text("Housing,99")
    (tmp_path / "gear_of_war.csv").write_text("Housing,98")
    assert mesh.values_beside(path, found, "temperatures") == ({}, "")
    (tmp_path / "gear.csv").write_text("part,value\nHousing,1\n")
    (tmp_path / "gear-temperatures.csv").write_text("part;temp\nhousing;61,5 °C\nThe shaft;88\nnobody;4\nLid;warm\n")
    assert mesh.values_beside(path, found, "temperatures") == ({0: 61.5, 1: 88.0}, "gear-temperatures.csv")
    assert mesh.figure("63.5 °C") == 63.5 and mesh.figure("-4") == -4 and mesh.figure(True) is None and mesh.figure("nan") is None and mesh.figure("1e999") is None and mesh.figure("1.5e3") == 1500 and mesh.figure("1,234.5") is None


# -- drawn ---------------------------------------------------------------------------------------------------------------
def test_a_large_model_is_thinned_out(tmp_path):
    shape = hologram.shape(mesh.load(stl(tmp_path / "ball.stl", ball(400, 100))))
    assert 1500 < len(shape.ends) <= hologram.EDGES and len(shape.dust) == hologram.DUST and np.sqrt((shape.points ** 2).sum(1)).max() < 1.02


def test_a_box_keeps_its_twelve_edges(tmp_path):
    shape = hologram.shape(mesh.load(obj(tmp_path / "x.obj", Box=box())))
    assert len(shape.ends) == 18 and shape.sharp.sum() == 12        # and six across its sides


def test_what_is_drawn_and_where(tmp_path):
    shape = hologram.shape(mesh.load(obj(tmp_path / "x.obj", Low=box((2, 2, 1)), High=box((2, 2, 1), (0, 0, 9)))))
    blue = hologram.draw(shape, hologram.View(tilt=0.0), 200, 200, np.array([0.0, 0.9, 1.0]))
    assert blue.pixels.shape == (200, 200) and blue.pixels.dtype == np.uint32 and (blue.pixels > 0).mean() > 0.02 and not blue.pixels[95:105].any()       # nothing between the two
    assert blue.middles[1][1] < 100 < blue.middles[0][1]            # z is up
    parts = hologram.draw(shape, hologram.View(tilt=0.0), 200, 200, np.array([[1.0, 0, 0], [0, 1.0, 0]])).pixels
    red, green, alpha = parts >> 16 & 255, parts >> 8 & 255, parts >> 24
    assert red[110:].max() > 150 and not red[:90].any() and green[:90].max() > 150 and not green[110:].any() and (alpha >= np.maximum(red, green)).all()


def test_every_pose_can_be_drawn(tmp_path):
    shape = hologram.shape(mesh.load(obj(tmp_path / "x.obj", A=box(), B=box(at=(2, 0, 0)))))
    for turn in np.linspace(0, 6.3, 7):
        for tilt in (-1.45, 0, 1.45):
            for zoom in (0.5, 8.0):
                assert hologram.draw(shape, hologram.View(turn, tilt, zoom, 0.5), 61, 47, np.array([1.0, 1, 1]), np.array([0.3, 1.2]), 0.3).pixels.shape == (47, 61)


def test_taken_apart_nothing_is_inside_another(tmp_path):
    found = mesh.load(obj(tmp_path / "x.obj", Ring=box((6, 6, 2), (-3, -3, -1)), Shaft=box((1, 1, 8), (-0.5, -0.5, -4)), Cap=box((2, 2, 1), (-1, -1, -0.5)), Foot=box((6, 6, 1), (-3, -3, -4))))
    shape = hologram.shape(found)
    sizes, middles = np.array([part.size for part in found.parts]) / (np.linalg.norm(found.size) / 2), shape.middles + shape.away
    for one in range(4):
        for two in range(one):
            assert (np.abs(middles[one] - middles[two]) >= (sizes[one] + sizes[two]) / 2 - 1e-3).any()


def test_twenty_thousand_triangles_are_drawn_in_time(tmp_path):
    shape = hologram.shape(mesh.load(stl(tmp_path / "ball.stl", ball(200, 51))))
    took = []
    for n in range(40):
        begun = time.perf_counter()
        hologram.draw(shape, hologram.View(n / 10), 430, 320, np.array([0.0, 0.94, 1.0]))
        took.append(time.perf_counter() - begun)
    # A shared test computer is three times as slow on one day as another, so the picture is measured against a sum that the same
    # computer does in between: laying as many dots down once. It takes six to nine of those, by the processor; twelve would mean it got slower. And never may it cost a frame.
    where, light, yard = np.random.default_rng(1).integers(0, 430 * 320, 120_000), np.ones(120_000), []
    for _ in range(40):
        begun = time.perf_counter()
        np.bincount(where, weights=light, minlength=430 * 320)
        yard.append(time.perf_counter() - begun)
    print("a picture", min(took), "a sum", min(yard))
    assert min(took) < 12 * min(yard) and min(took) < 0.008 and sorted(took)[20] < 0.02            # the usual one is allowed more: other tests may share the processor
