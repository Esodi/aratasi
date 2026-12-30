"""
One exact change to one region of a shape, and nothing else.

    aratasi --background --factory-startup --python test_surgery.py -- OUTPUT_FOLDER
"""

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import common
import numpy as np
from common import check, section
from mathutils import Vector

from ui_aratasi.assistant import meshes, tools


def clear():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def points(obj):
    bpy.context.view_layer.update()
    return np.array([obj.matrix_world @ v.co for v in obj.data.vertices])


def edit(name, do, **how):
    text, _image, failed, _partial = tools.execute("edit_part", {"name": name, "do": do, **how})
    return text, failed


def table():
    """A table of one piece: a top and four legs with rounded edges."""
    clear()
    made = []
    for title, size, place in (("Top", (1.2, 0.7, 0.03), (0, 0, 0.735)), *(("Leg", (0.05, 0.05, 0.72), (x * 0.55, y * 0.3, 0.36)) for x in (-1, 1) for y in (-1, 1))):
        bpy.ops.mesh.primitive_cube_add(size=1, location=place)
        obj = bpy.context.object
        obj.name, obj.scale = title, size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bevel = obj.modifiers.new("Round", 'BEVEL')
        bevel.width, bevel.segments = 0.004, 3
        bpy.ops.object.convert(target='MESH')
        made.append(obj)
    for obj in made:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = made[0]
    bpy.ops.object.join()
    bpy.context.object.name = "Table"
    return bpy.context.object


def stretching():
    obj = table()
    before = points(obj)
    text, failed = edit("Table", 'STRETCH', axis='Z', at=0.4, amount=0.05)
    now = points(obj)
    low = before[:, 2] < 0.4
    check("legs get longer", not failed and abs(np.ptp(now[:, 2]) - 0.8) < 1e-5, text)
    check("their feet stay, the top goes up whole", np.abs(now[low] - before[low]).max() < 1e-7 and np.abs(now[~low] - before[~low] - (0, 0, 0.05)).max() < 1e-6)
    check("it says that all else is where it was", "exactly where they were" in text, text)
    text, failed = edit("Table", 'STRETCH', axis='X', at=0.0, size=[1.5, 0, 0])
    now = points(obj)
    check("made as wide as was asked", not failed and abs(np.ptp(now[:, 0]) - 1.5) < 1e-5, text)
    leg = now[(now[:, 0] > 0.3) & (now[:, 2] < 0.5)]
    check("with legs as thick as they were", abs(np.ptp(leg[:, 0]) - 0.05) < 1e-5, np.ptp(leg[:, 0]))
    text, failed = edit("Table", 'STRETCH', axis='Z', at=0.4, amount=-0.9)
    check("more than there is cannot be taken away", failed and np.array_equal(points(obj), now), text)


def one_piece():
    obj = table()
    before = points(obj)
    text, failed = edit("Table", 'MOVE', piece=True, near=[0.55, 0.3, 0.1], by=[-0.1, 0, 0])
    now = points(obj)
    changed = np.abs(now - before).max(axis=1) > 1e-7
    check("one leg of a joined table moves", not failed and changed.sum() == len(before) // 5 and np.allclose((now - before)[changed], (-0.1, 0, 0), atol=1e-6), text)
    check("and is the one that was meant", before[changed][:, 0].min() > 0.5 and before[changed][:, 1].min() > 0.2)
    text, failed = edit("Table", 'DETACH', piece=True, near=[-0.55, 0.3, 0.1], new_name="Loose leg")
    leg = bpy.data.objects.get("Loose leg")
    check("a piece becomes a thing of its own", not failed and leg is not None and len(leg.data.vertices) == len(before) // 5 and len(obj.data.vertices) == len(before) // 5 * 4, text)
    check("at the same place", leg is not None and abs(points(leg)[:, 0].mean() + 0.55) < 1e-5)


def soft_and_mirrored():
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=64, radius=0.1, location=(1, 0, 1))
    obj = bpy.context.object
    obj.name = "Head"
    before = points(obj)
    text, failed = edit("Head", 'MOVE', near=[1.05, -0.0866, 1], radius=0.01, by=[0.002, -0.004, 0.001], soft=0.02, mirror=True)
    way = points(obj) - before
    far = np.linalg.norm(way, axis=1)
    check("a cheek goes out by what was said", not failed and abs(far.max() - np.linalg.norm((0.002, 0.004, 0.001))) < 1e-6, (text, far.max()))
    right, left = before[:, 0] > 1.0001, before[:, 0] < 0.9999
    check("the other too, the other way in x", abs(way[right, 0].max() - 0.002) < 1e-6 and abs(way[left, 0].min() + 0.002) < 1e-6 and abs(way[left, 1].min() + 0.004) < 1e-6)
    beyond = np.minimum(np.linalg.norm(before - (1.05, -0.0866, 1), axis=1), np.linalg.norm(before - (0.95, -0.0866, 1), axis=1)) > 0.032
    check("what is farther stays to the last digit", far[beyond].max() == 0, far[beyond].max())
    # Two lips near each other: through the air it is 1 mm, along the surface much more.
    clear()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=40, y_subdivisions=80, size=0.2)
    obj = bpy.context.object
    obj.name = "Lips"
    for vert in obj.data.vertices:
        if vert.co.y > 0:
            vert.co = (vert.co.x, -vert.co.y + 0.0, 0.001 + 0.0 * vert.co.y)
    before = points(obj)
    text, failed = edit("Lips", 'MOVE', near=[0, -0.08, 0], radius=0.0009, by=[0, 0, -0.003], soft=0.02)
    way = points(obj) - before
    check("the other lip stays", not failed and np.abs(way[before[:, 2] > 0.0005]).max() == 0 and np.abs(way).max() > 0.0029, (text, np.abs(way[before[:, 2] > 0.0005]).max()))


def forms():
    obj = table()
    text, failed = edit("Table", 'RESIZE', box_min=[-0.7, -0.5, 0.7], box_max=[0.7, 0.5, 0.8], size=[1.3, 0, 0.04])
    top = points(obj)
    top = top[top[:, 2] > 0.71]
    check("a region gets the size that was asked", not failed and abs(np.ptp(top[:, 0]) - 1.3) < 1e-5, text)
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1)
    obj = bpy.context.object
    obj.name = "Stone"
    text, failed = edit("Stone", 'FLATTEN', box_max=[2, 2, -0.8], axis='Z', at=-0.85)
    check("a stone gets a foot to stand on", not failed and abs(points(obj)[:, 2].min() + 0.85) < 1e-6, text)
    text, failed = edit("Stone", 'PUSH', near=[1, 0, 0], radius=0.3, amount=0.1, soft=0.3)
    check("a swelling grows by its amount", not failed and abs(points(obj)[:, 0].max() - 1.1) < 1e-3, (text, points(obj)[:, 0].max()))
    rng = np.random.default_rng(1)
    for vert in obj.data.vertices:
        vert.co *= 1 + float(rng.normal(0, 0.01))
    rough = points(obj)

    def lumps(where):
        return float(np.std(np.linalg.norm(where[(where[:, 2] > 0.5)], axis=1)))
    text, failed = edit("Stone", 'SMOOTH', facing="+Z", angle=50, strength=0.7, times=10)
    smooth = points(obj)
    check("smoothing takes lumps", not failed and lumps(smooth) < lumps(rough) * 0.55, (lumps(rough), lumps(smooth)))
    check("and leaves the form", abs(np.linalg.norm(smooth[smooth[:, 2] > 0.7], axis=1).mean() - 1) < 0.012)
    text, failed = edit("Stone", 'MOVE', near=[0, 0, 1], radius=0.2, by=[0, 0, -3])
    check("what would turn the shape over is refused", failed and np.array_equal(points(obj), smooth), text)


def straight_out():
    """The sides of something with sharp edges, whose corners look askew themselves."""
    clear()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    obj = bpy.context.object
    obj.name = "Box"
    text, failed = edit("Box", 'PUSH', facing="+Z", amount=0.01)
    check("the top of a box goes up by just that", not failed and np.allclose(np.ptp(points(obj), axis=0), (1, 1, 1.01), atol=1e-6), (text, np.ptp(points(obj), axis=0)))
    text, failed = edit("Box", 'PUSH', all=True, amount=0.02)
    check("all of it grows by as much on every side", not failed and np.allclose(np.ptp(points(obj), axis=0), (1.04, 1.04, 1.05), atol=1e-6), (text, np.ptp(points(obj), axis=0)))
    text, failed = edit("Box", 'MOVE', facing="-X", by=[-0.1, 0, 0])
    check("one side moves out", not failed and np.allclose(np.ptp(points(obj), axis=0), (1.14, 1.04, 1.05), atol=1e-6), (text, np.ptp(points(obj), axis=0)))


def faces():
    clear()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    obj = bpy.context.object
    obj.name = "Block"
    text, failed = edit("Block", 'LINE', axis='Z', at=0.7)
    check("a line goes round, the form stays", not failed and len(obj.data.vertices) == 12 and np.allclose(np.ptp(points(obj), axis=0), 1), text)
    text, failed = edit("Block", 'EXTRUDE', facing="-Y", box_min=[-1, -1, 0.7], amount=0.2)
    check("a step is drawn out of the upper part", not failed and abs(points(obj)[:, 1].min() + 0.7) < 1e-6, text)
    state = meshes.counted(obj)
    check("the shape stays closed", state["holes"] == 0 and state["tangled"] == 0, state)
    text, failed = edit("Block", 'INSET', facing="+Z", amount=0.1, depth=-0.05)
    check("a tray in its top", not failed and any(abs(p[2] - 0.95) < 1e-6 for p in points(obj)) and meshes.counted(obj)["holes"] == 0, text)
    count = len(obj.data.polygons)
    text, failed = edit("Block", 'ROUND', facing="+X", angle=10, amount=0.01, segments=3)
    check("the edges of one side are rounded", not failed and len(obj.data.polygons) > count and meshes.counted(obj)["tangled"] == 0, text)
    text, failed = edit("Block", 'DELETE', facing="-Z", angle=5, box_max=[2, 2, 0.01])
    check("the bottom is taken off", not failed and meshes.counted(obj)["holes"] > 0, text)
    text, failed = edit("Block", 'FILL', boundary=True, all=True)
    check("and closed again", not failed and meshes.counted(obj)["holes"] == 0, text)


def in_place():
    """A thing that is turned and scaled, copies of one shape, and one with expressions."""
    clear()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(2, 1, 1), rotation=(0, 0, math.radians(30)))
    obj = bpy.context.object
    obj.name, obj.scale = "Askew", (2, 1, 0.5)
    copy = obj.copy()
    copy.name = "Copy"
    bpy.context.collection.objects.link(copy)
    beside = points(copy)
    text, failed = edit("Askew", 'MOVE', facing="+Z", by=[0, 0, 0.1])
    check("the upper side goes up by metres of the scene", not failed and abs(np.ptp(points(obj)[:, 2]) - 0.6) < 1e-6, text)
    check("a copy that was not named stays", np.array_equal(points(copy), beside))
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.1)
    obj = bpy.context.object
    obj.name = "Face"
    obj.shape_key_add(name="Basis")
    smile = obj.shape_key_add(name="Smile")
    smile.data[5].co.z += 0.02
    before = np.array([k.co[:] for k in smile.data])
    text, failed = edit("Face", 'MOVE', near=[0, -0.1, 0], radius=0.03, by=[0, -0.01, 0])
    after = np.array([k.co[:] for k in obj.data.shape_keys.key_blocks["Smile"].data])
    moved = np.abs(after - before).max(axis=1) > 1e-6
    basis = np.array([k.co[:] for k in obj.data.shape_keys.key_blocks["Basis"].data])
    check("expressions go along with a nose", not failed and moved.sum() > 3 and np.allclose((after - before)[moved], (0, -0.01, 0), atol=1e-6) and np.allclose(basis[moved], after[moved], atol=1e-6), text)
    text, failed = edit("Face", 'EXTRUDE', near=[0, -0.1, 0], radius=0.03, amount=0.01)
    check("faces of such a one are left alone", failed and "expressions" in text, text)
    text, failed = edit("Face", 'MOVE', part="Nothing", by=[0, 0, 1])
    check("an unknown part is said to be one", failed and "no part called" in text, text)


def taken_along():
    """Eyes stay in a head that turns."""
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=48, radius=0.1, location=(0, 0, 1))
    head = bpy.context.object
    head.name = "Head"
    eyes = []
    for x, y in ((0.03, -0.09), (0, 0.4)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.015, location=(x, y, 1))
        bpy.context.object.parent = head
        bpy.context.object.matrix_parent_inverse = head.matrix_world.inverted()
        eyes.append(bpy.context.object)
    bpy.context.view_layer.update()
    text, failed = edit("Head", 'TURN', all=True, rotate=[0, 0, 90], pivot=[0, 0, 1])
    bpy.context.view_layer.update()
    check("an eye goes along with a head that turns", not failed and (eyes[0].matrix_world.translation - Vector((0.09, 0.03, 1))).length < 1e-4 and eyes[0].name + " went along" in text, (text, eyes[0].matrix_world.translation[:]))
    check("and turns as well", abs(eyes[0].matrix_world.to_euler().z - math.pi / 2) < 1e-3, eyes[0].matrix_world.to_euler()[:])
    check("what is not at the surface stays", (eyes[1].matrix_world.translation - Vector((0, 0.4, 1))).length < 1e-6)
    text, failed = edit("Head", 'MOVE', near=[0, 0.1, 1], radius=0.02, by=[0, 0.01, 0])
    check("a change elsewhere leaves it", not failed and "went along" not in text, text)


def in_time():
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=512, ring_count=400, radius=0.3)
    bpy.context.object.name = "Fine"
    began = time.monotonic()
    text, failed = edit("Fine", 'MOVE', near=[0, -0.3, 0], radius=0.02, by=[0, -0.005, 0], soft=0.04)
    took = time.monotonic() - began
    check("200,000 points in good time", not failed and took < 12, (text, took))
    print("     one exact change on {:d} points: {:.1f} s".format(len(bpy.context.object.data.vertices), took))


for function in (stretching, one_piece, soft_and_mirrored, forms, straight_out, faces, in_place, taken_along, in_time):
    section(function)
common.finish()
