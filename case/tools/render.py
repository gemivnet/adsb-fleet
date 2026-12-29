"""Render the assembled node. Run by build.sh:

    blender -b -P tools/render.py -- MESH_DIR OUT_DIR [shot ...]

MESH_DIR holds <group>@<colour>.stl files in assembly coordinates (mm).
"""
import math
import pathlib
import sys

import bpy
from mathutils import Vector

mesh_dir, out_dir, *wanted = sys.argv[sys.argv.index("--") + 1:]
METAL = {"c0c4c8": .35, "d4af37": .25, "b8bec4": .3, "8d949b": .3}
PRINT = {"body": "ece8df", "lid": "2f3b47", "power_plate": "2f3b47"}


def lin(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c < .04045 else ((c + .055) / 1.055) ** 2.4 for c in v] + [1]


def material(name, colour, rough=.5, metal=0.):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(colour)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
objs = {}
for f in sorted(pathlib.Path(mesh_dir).glob("*.stl")):
    group, _, colour = f.stem.partition("@")
    bpy.ops.wm.stl_import(filepath=str(f), global_scale=.01)
    o = bpy.context.object
    bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
    colour = PRINT.get(group, colour)
    colour = {"c0c4c8": "85898d", "b8bec4": "85898d"}.get(colour, colour)   # plated steel
    colour = colour if len(colour) == 6 else "".join(c * 2 for c in colour)
    o.data.materials.append(material(f.stem, colour, METAL.get(colour, .55), 1. if colour in METAL else 0.))
    objs.setdefault(group, []).append(o)

bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -.045))
floor = bpy.context.object
floor.data.materials.append(material("floor", "dfe3e6", .8))
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (.9, .95, 1, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = .55
centre = Vector((1.23, 0, .25))
for loc, power, size in (((-3, -4, 6), 330, 3), ((5, 3, 5), 190, 4), ((1.2, 0, 7), 120, 3)):
    light = bpy.data.lights.new("l", "AREA")
    light.energy, light.size = power, size
    o = bpy.data.objects.new("l", light)
    o.location = loc
    o.rotation_euler = (centre - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(o)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens = 60
scene.collection.objects.link(cam)
scene.camera = cam
scene.render.engine = "CYCLES"
scene.cycles.samples = 96
scene.cycles.use_denoising = True
scene.render.threads_mode, scene.render.threads = "FIXED", 8
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 88
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"

ALL = {"body", "lid", "power_plate", "guts", "fan", "hardware"}
#        camera            aim               size           visible groups                      lift per group (cm)
SHOTS = {
    "enclosure": ((-3.7, -4.2, 3.1), (1.2, 0, .18), (1600, 1000), ALL, {}),
    "inside": ((-2.5, -3.6, 5.2), (1.23, 0, .1), (1600, 1000), ALL - {"lid", "fan", "hardware"}, {}),
    "inside-top": ((1.23, -.01, 7.2), (1.23, 0, 0), (1600, 960), ALL - {"lid", "fan", "hardware"}, {}),
    "usb-end": ((5.9, -3.6, 3.0), (1.3, 0, .18), (1600, 1000), ALL, {}),
    "exploded": ((-4.9, -6.2, 4.6), (1.2, 0, 1.35), (1500, 1500), ALL - {"hardware"},
                 {"guts": .95, "fan": 1.75, "lid": 2.45, "power_plate": 0}),
}
for name, (loc, aim, size, show, lift) in SHOTS.items():
    if wanted and name not in wanted:
        continue
    for g, members in objs.items():
        for o in members:
            o.hide_render = g not in show
            o.location = (-.45 if g == "power_plate" and lift else 0, 0, lift.get(g, 0))
    cam.location = loc
    cam.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(pathlib.Path(out_dir) / (name + ".jpg"))
    bpy.ops.render.render(write_still=True)
