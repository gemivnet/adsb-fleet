"""Checks on the committed STLs: closed, flat on the bed, and small enough."""
import pathlib

import pytest

trimesh = pytest.importorskip("trimesh")
STL = pathlib.Path(__file__).resolve().parent.parent / "stl"
BED = 256   # Bambu A1, mm


@pytest.mark.parametrize("name", ["body", "lid", "power_plate"])
def test_printable(name):
    m = trimesh.load(STL / (name + ".stl"))
    assert m.is_watertight and m.volume > 0
    assert m.body_count == 1
    assert m.bounds[0][2] == pytest.approx(0, abs=0.01)
    assert max(m.extents[:2]) <= BED - 4
    down = (m.face_normals[:, 2] < -0.99) & (m.triangles_center[:, 2] < 0.01)
    assert m.area_faces[down].sum() > 0.4 * m.extents[0] * m.extents[1]


def solid(body, x, y, z, size=(3, 1, 0.5)):
    """Share of a small block of space, centred there, that is plastic."""
    probe = trimesh.creation.box(size)
    probe.apply_translation([x, y, z])
    hit = trimesh.boolean.intersection([body, probe], engine="manifold")
    return (abs(hit.volume) if len(hit.faces) else 0) / probe.volume


def test_ties_hold_the_sticks_to_the_floor():
    """Each tie runs down one slot, under a solid bridge of floor, and up the other."""
    body = trimesh.load(STL / "body.stl")
    for x, y in ((119, 48.4), (165, 48.4), (115, -50.4), (161, -50.4)):
        for z in (0.5, 2, 3.5):
            for side in (-7.35, 7.35):
                assert solid(body, x, y + side, z) < 0.01
        assert solid(body, x, y, 0.8) < 0.01
        assert solid(body, x, y, 3) > 0.99


def test_lid_matches_body():
    body, lid = (trimesh.load(STL / (n + ".stl")).extents for n in ("body", "lid"))
    assert body[:2] == pytest.approx(lid[:2], abs=0.05)
