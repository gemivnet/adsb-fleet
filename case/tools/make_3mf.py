#!/usr/bin/env python3
"""Pack the printable STLs into 3mf/node-case.3mf, laid out side by side."""
import pathlib

import trimesh

CASE = pathlib.Path(__file__).resolve().parent.parent
scene, y = trimesh.Scene(), 0
for name in ("body", "lid", "power_plate"):
    m = trimesh.load(CASE / "stl" / (name + ".stl"))
    m.apply_translation([-m.bounds[0][0], y - m.bounds[0][1], -m.bounds[0][2]])
    y = m.bounds[1][1] + 10
    scene.add_geometry(m, node_name=name, geom_name=name)
scene.export(CASE / "3mf" / "node-case.3mf")
