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


def test_lid_matches_body():
    body, lid = (trimesh.load(STL / (n + ".stl")).extents for n in ("body", "lid"))
    assert body[:2] == pytest.approx(lid[:2], abs=0.05)
