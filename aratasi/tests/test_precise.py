# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A place pointed at is the place changed, a crease is taken away and measured, and what changed is shown."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import healing, pointing, tools


def run(tool, /, **arguments):
    text, image, failed = tools.run(tool, arguments)
    return text, image, failed


def points(obj):
    found = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", found)
    return found.reshape(-1, 3).copy()


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def creased(size=0.2, cuts=200, deep=0.002, wide=0.004):
    """A flat square with a groove across it, from front to back."""
    import bmesh
    mesh = bpy.data.meshes.new("Plate")
    form = bmesh.new()
    bmesh.ops.create_grid(form, x_segments=cuts, y_segments=cuts, size=size / 2)
    for vert in form.verts:
        vert.co.z = -deep * np.exp(-(vert.co.x / wide) ** 2)
    form.to_mesh(mesh)
    form.free()
    obj = bpy.data.objects.new("Plate", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


empty()
plate = creased()
text, image, failed = run("look", view='TOP', style='SOLID', around=[0, 0, 0], width=0.2, rulers=True)
check("a picture has a number and rulers", not failed and "picture " in text and "rulers" in text, text)
number = int(text.split("picture ")[1].split(":")[0])
# Checked against the picture itself: a red cube shows where a place really is in it.
def red_middle(image):
    import base64
    from ui_aratasi.assistant import views
    path = os.path.join(bpy.app.tempdir, "test_seen.png")
    with open(path, "wb") as out:
        out.write(base64.b64decode(image))
    rows = views.pixels(path)
    red = (rows[:, :, 0] > 0.3) & (rows[:, :, 1] < 0.6 * rows[:, :, 0]) & (rows[:, :, 2] < 0.6 * rows[:, :, 0])
    y, x = np.nonzero(red)
    return (x.mean() / rows.shape[1], y.mean() / rows.shape[0]) if len(x) > 20 else None


for view, place in (('TOP', (0.05, 0.03, 0.02)), ('FRONT', (0.04, -0.06, 0.03)), ('CORNER', (0.03, 0.02, 0.04))):
    empty()
    creased()
    bpy.ops.mesh.primitive_cube_add(size=0.006, location=place)
    cube = bpy.context.object
    red = bpy.data.materials.new("Red")
    red.diffuse_color = (0.8, 0.02, 0.02, 1)
    cube.data.materials.append(red)
    text, image, failed = run("look", view=view, style='SOLID', around=[0, 0, 0], width=0.2)
    shot = pointing._shots[int(text.split("picture ")[1].split(":")[0])]
    said = pointing.shares(shot, np.array([place]))[0, :2]
    seen = red_middle(image)
    check("a place is where the {:s} picture shows it".format(view.lower()), seen is not None and np.allclose(said, seen, atol=0.01), "{} {}".format(said, seen))
    # And back: what is seen there is that thing.
    hit = pointing.hit(shot, float(said[0]), float(said[1]), None)
    check("and followed back from the {:s} picture it lands on it".format(view.lower()), hit is not None and hit[1] == cube, str(hit))

empty()
plate = creased()
text, image, failed = run("look", view='TOP', style='SOLID', around=[0, 0, 0], width=0.2, rulers=True)
number = int(text.split("picture ")[1].split(":")[0])
shot = pointing._shots[number]
text, image, failed = run("mark", picture=number, points=[[0.5, 0.25], [0.5, 0.75]], width=24)
check("a line on the picture becomes a part", not failed and "mark 1" in plate.vertex_groups, text)
check("and is shown", image is not None and image.startswith("iVBOR"))
inside = np.array([any(g.group == plate.vertex_groups["mark 1"].index for g in v.groups) for v in plate.data.vertices])
where = points(plate)[inside]
check("it lies along the groove", np.abs(where[:, 0]).max() < 0.0135 and 0.06 < where[:, 1].max() - where[:, 1].min() < 0.11,
      "x to {:.4f}, y over {:.4f}".format(np.abs(where[:, 0]).max(), where[:, 1].max() - where[:, 1].min()))
before_most, _ = healing.unevenness(plate, inside)
check("the groove is measured", 0.0012 < before_most < 0.0028, "{:.4f}".format(before_most))

before = points(plate)
text, image, failed = run("edit_part", name="Plate", do='HEAL', part="mark 1")
after = points(plate)
after_most, _ = healing.unevenness(plate, inside)
check("healing takes it away", not failed and after_most < 0.15 * before_most, "{} {:.5f} -> {:.5f}".format(text[:300], before_most, after_most))
check("the middle of the groove is level again", abs(after[np.argmin(np.abs(before[:, 0]) + np.abs(before[:, 1])), 2]) < 0.0004,
      str(after[np.argmin(np.abs(before[:, 0]) + np.abs(before[:, 1]))]))
check("nothing else moved", np.abs(after - before)[~inside].max() < 1e-7)
check("points went up and down only", np.abs(after - before)[:, :2].max() < 2e-4, str(np.abs(after - before)[:, :2].max()))
check("before and after are shown", image is not None and "before" in text and "after" in text, text[-300:])

# An outline takes what lies inside it.
empty()
plate = creased()
text, _image, failed = run("look", view='TOP', style='SOLID', around=[0, 0, 0], width=0.2)
text, _image, failed = run("mark", points=[[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]], shape='OUTLINE', **{"as": "middle"})
inside = np.array([bool(v.groups) for v in plate.data.vertices])
where = points(plate)[inside]
check("an outline takes its inside", not failed and "middle" in plate.vertex_groups and abs(where[:, 0].max() - 0.02) < 0.003 and abs(where[:, 1].max() - 0.015) < 0.003,
      "{} {}".format(text[:200], where.max(axis=0) if len(where) else None))
text, _image, failed = run("mark", points=[[0.999, 0.999]], name="Plate", width=2)
check("a miss says so", failed or "spot" in text, text[:200])

# A figure: places by name, and the lines drawn on its skin with them.
empty()
text, _image, failed = run("add_person", name="Eve", kind='WOMAN', age=70)
run("add_skin", name="Eve")
eve = bpy.data.objects["Eve"]
for place in pointing.places():
    text, image, failed = run("mark", name="Eve", place=place)
    check("the {:s} are found".format(place.lower().replace("_", " ")), not failed and image is not None, text[:300])
text, image, failed = run("mark", name="Eve", place='NOSE_FOLDS')
part = text.split("'")[1]
group = eve.vertex_groups[part].index
inside = np.array([any(g.group == group for g in v.groups) for v in eve.data.vertices])
where = points(eve)[inside]
check("both sides of the face", where[:, 0].min() < -0.015 and where[:, 0].max() > 0.015 and np.abs(where[:, 0]).min() > 0.004, str((where[:, 0].min(), where[:, 0].max())))
before_most, before_usual = healing.unevenness(eve, inside)
before = points(eve)
text, image, failed = run("edit_part", name="Eve", do='HEAL', part=part)
after_most, after_usual = healing.unevenness(eve, inside)
check("the folds of a face are evened", not failed and after_usual < 0.4 * before_usual,
      "{:.3f} -> {:.3f} mm; {}".format(before_usual * 1000, after_usual * 1000, text[:200]))
check("only there", np.abs(points(eve) - before)[~inside].max() < 1e-7)
material = eve.data.materials[0]
check("the drawn lines go there too", "aratasi_soften" in eve.data.attributes and material.node_tree.nodes.get("aratasi_soften") is not None, text[-400:])
check("shown before and after", image is not None and "PICTURE of what changed" in text, text[-300:])
text, image, failed = run("look", around=[0, -0.09, 1.52], width=0.2, view='FRONT', style='RENDERED')
if image:
    import base64
    with open(os.path.join(common.out_folder(), "healed_face.png"), "wb") as out:
        out.write(base64.b64decode(image))

# What is even already: healing it moves nothing, and says so without failing.
run("add_object", shape='PLANE', name="Flat", size=[1, 1, 0], location=[3, 0, 0])
text, _image, failed = run("edit_part", name="Flat", do='HEAL', all=True)
check("healing what is even already is no error", not failed and "went 0 m" in text, text[:300])

common.finish()
