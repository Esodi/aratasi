# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Figures are dressed and stay so, and a figure is not made into a child."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import tools, wardrobe


def run(tool, /, **arguments):
    text, _image, failed = tools.run(tool, arguments)
    return text, failed


def covered(name):
    return sorted(slot for obj in wardrobe.garments(bpy.data.objects[name]) for slot in wardrobe.ITEMS[obj[wardrobe.TAG]][0])


common.new_file()
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj)
desk.now().clear()
desk.now().plan = None

for name, args in (("Ann", {"kind": 'WOMAN'}), ("Bo", {"kind": 'MAN', "build": 'HEAVY', "height": 2.0, "location": [2, 0, 0]})):
    text, failed = run("add_person", name=name, **args)
    check("{:s} is made".format(name), not failed, text)
    check("{:s} is dressed from the start".format(name), covered(name) == ["bottom", "top"], str(covered(name)))

ann = bpy.data.objects["Ann"]
top, bottom = (next(o for o in wardrobe.garments(ann) if slot in wardrobe.ITEMS[o[wardrobe.TAG]][0]) for slot in ("top", "bottom"))
height = ann["aratasi_landmarks"]["top of the head"][2]
zs = [v.co.z / height for v in top.data.vertices]
check("the top covers chest to hips", min(zs) < 0.56 and 0.8 < max(zs) < 0.86, "{:.2f} to {:.2f}".format(min(zs), max(zs)))
zs = [v.co.z / height for v in bottom.data.vertices]
check("the trousers reach from the waist to the ankles", min(zs) < 0.08 and 0.56 < max(zs) < 0.64, "{:.2f} to {:.2f}".format(min(zs), max(zs)))

skin = BVHTree.FromPolygons([v.co[:] for v in ann.data.vertices], [p.vertices[:] for p in ann.data.polygons])
for cloth in (top, bottom):
    inside = 0
    for vert in cloth.data.vertices:
        near, normal, _i, _d = skin.find_nearest(vert.co)
        inside += (vert.co - near).dot(normal) < 0
    check("{:s} lies over the skin".format(cloth.name), inside < 0.01 * len(cloth.data.vertices), "{:d} of {:d} inside".format(inside, len(cloth.data.vertices)))

text, failed = run("delete_objects", names=[top.name, bottom.name])
check("taken away, they are on again", covered("Ann") == ["bottom", "top"] and "put on" in text, text[:200])

for obj in wardrobe.garments(ann):
    obj.hide_render = True
text, failed = run("get_scene")
check("hidden from the picture, they are replaced before anything is seen", covered("Ann") == ["bottom", "top"], str(covered("Ann")))

text, failed = run("run_python", code="import bpy\nfor o in list(bpy.data.objects):\n    if 'aratasi_garment' in o:\n        bpy.data.objects.remove(o)\n")
check("a script cannot leave them bare", covered("Ann") == ["bottom", "top"] and covered("Bo") == ["bottom", "top"], text[:200])

for obj in wardrobe.garments(ann):
    obj.scale = (0.01, 0.01, 0.01)
run("get_scene")
check("shrunk away, they are replaced", covered("Ann") == ["bottom", "top"] and all(min(o.scale) > 0.9 for o in wardrobe.garments(ann)))

text, failed = run("dress", name="Ann", wear=[{"item": 'LONG_SLEEVES', "color": "#802020"}, {"item": 'SHORTS'}])
worn = sorted(o[wardrobe.TAG] for o in wardrobe.garments(ann))
check("other clothes can be given", not failed and worn == ['LONG_SLEEVES', 'SHORTS'], text[:200])
text, failed = run("dress", name="Ann", wear=[{"item": 'T_SHIRT'}, {"item": 'LONG_SLEEVES'}])
check("not two in one place", failed and covered("Ann") == ["bottom", "top"], text[:200])

before = tuple(ann.scale)
text, failed = run("update_object", name="Ann", scale_by=[0.75, 0.75, 0.75])
check("a figure is not made the size of a child", failed and "child" in text and tuple(ann.scale) == before, text[:200])
text, failed = run("update_object", name="Ann", size=[0, 0, 1.8])
check("another adult height is fine", not failed, text[:200])

text, failed = run("act", name="Ann", motion="WALK", to=[0, -2, 0])
check("the figure walks", not failed, text[:300])
worn = wardrobe.garments(ann)
check("the clothes come with the skeleton", covered("Ann") == ["bottom", "top"] and all(any(m.type == 'ARMATURE' for m in o.modifiers) for o in worn),
      str([(o.name, [m.type for m in o.modifiers]) for o in worn]))


def middle(obj):
    shown = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = shown.to_mesh()
    found = sum((shown.matrix_world @ v.co for v in mesh.vertices), Vector()) / len(mesh.vertices)
    shown.to_mesh_clear()
    return found


bpy.context.scene.frame_set(bpy.context.scene.frame_start)
here = middle(worn[0])
bpy.context.scene.frame_set(bpy.context.scene.frame_end)
check("and walk with it", (middle(worn[0]) - here).length > 1.0, "{:.2f} m".format((middle(worn[0]) - here).length))
bpy.context.scene.frame_set(bpy.context.scene.frame_start)
text, failed = run("dress", name="Ann", wear=[{"item": 'SHORTS'}])
check("dressed anew with a skeleton, it bends too", not failed and all(any(m.type == 'ARMATURE' for m in o.modifiers) for o in wardrobe.garments(ann)), text[:300])

gone = [o.name for o in wardrobe.garments(bpy.data.objects["Bo"])]
text, failed = run("delete_objects", names=["Bo"])
check("they go with the figure", not failed and not [n for n in gone if bpy.data.objects.get(n)], text[:200])


# The clothes are cut anew after the body changes, in the cloth they had.
common.new_file()
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj)
for material in list(bpy.data.materials):
    bpy.data.materials.remove(material)
desk.now().clear()
desk.now().plan = None
run("add_person", kind='MAN', name="Ben", height=1.8)
ben = bpy.data.objects["Ben"]
run("dress", name="Ben", wear=[{"item": "SHORTS", "color": [0.4, 0.05, 0.05]}])
cloths = {obj[wardrobe.TAG]: obj.data.materials[0].name for obj in wardrobe.garments(ben)}
wardrobe.refit(ben)
after = {obj[wardrobe.TAG]: obj.data.materials[0].name for obj in wardrobe.garments(ben)}
check("clothes cut anew keep their cloth", after == cloths and len(after) == 2, (cloths, after))
check("and nothing is left over", not [m.name for m in bpy.data.materials if m.name.endswith(".001")], [m.name for m in bpy.data.materials])

common.finish()
