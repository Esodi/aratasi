# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Working after a 3D model the person attached: reading it, measuring against it all around, drawing a surface onto it.

Run with run.ps1 (no window needed).
"""

import math
import os
import re
import sys

import bpy
import numpy as np
from mathutils import Matrix

sys.path.append(os.path.dirname(__file__))
import common  # noqa: E402
from common import check  # noqa: E402

common.new_file()


def run(name, /, _fails=False, _picture=False, **args):
    from ui_aratasi.assistant import tools
    text, image, failed = tools.run(name, args)
    if failed != _fails:
        check("{:s} {!s}".format(name, args)[:160], False, text)
    return (text, image) if _picture else text


def fresh(attached=False):
    """An empty scene. ``attached`` keeps the files of the conversation."""
    from ui_aratasi import desk
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    if not attached:
        desk.now().references.clear()
        desk.now().given.clear()
    return bpy.context.scene


def material(name, colour, picture=None):
    made = bpy.data.materials.new(name)
    made.use_nodes = True
    main = next(n for n in made.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    main.inputs["Base Color"].default_value = (*colour, 1)
    if picture is not None:
        node = made.node_tree.nodes.new('ShaderNodeTexImage')
        node.image = picture
        made.node_tree.links.new(node.outputs["Color"], main.inputs["Base Color"])
    return made


def vase(name="Vase", rings=60, around=72, bulge=None):
    """A vase with a foot, a belly and a lip, 0.4 m high, with a handle on its right side. ``bulge`` is (place, by, how wide)."""
    outline = [(0.0, 0.0), (0.075, 0.0), (0.08, 0.012), (0.05, 0.035), (0.055, 0.06), (0.105, 0.13), (0.12, 0.19), (0.1, 0.26), (0.055, 0.32), (0.05, 0.35), (0.075, 0.395), (0.07, 0.4), (0.0, 0.4)]
    along = np.cumsum([0] + [math.dist(a, b) for a, b in zip(outline, outline[1:])])
    steps = np.linspace(0, along[-1], rings)
    radius, height = np.interp(steps, along, [r for r, _z in outline]), np.interp(steps, along, [z for _r, z in outline])
    turn = np.arange(around) / around * 2 * math.pi
    points = np.stack((radius[1:-1, None] * np.cos(turn), radius[1:-1, None] * np.sin(turn), np.repeat(height[1:-1, None], around, axis=1)), axis=-1).reshape(-1, 3)
    points = np.vstack((points, (0, 0, 0), (0, 0, 0.4)))
    if bulge is not None:
        place, by, wide = bulge
        away = points - place
        points = points + by * np.exp(-(away * away).sum(axis=1) / (2 * wide * wide))[:, None] * (points * (1, 1, 0) / np.maximum(np.linalg.norm(points[:, :2], axis=1), 1e-6)[:, None])
    n, bottom = rings - 2, (rings - 2) * around
    faces = [(i * around + j, i * around + (j + 1) % around, (i + 1) * around + (j + 1) % around, (i + 1) * around + j) for i in range(n - 1) for j in range(around)]
    faces += [(bottom, (j + 1) % around, j) for j in range(around)] + [(bottom + 1, (n - 1) * around + j, (n - 1) * around + (j + 1) % around) for j in range(around)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def handle(name="Handle", at=(0.15, 0, 0.2)):
    bpy.ops.mesh.primitive_torus_add(major_radius=0.07, minor_radius=0.012, location=at, rotation=(math.pi / 2, 0, 0), major_segments=48, minor_segments=16)
    obj = bpy.context.object
    obj.name = obj.data.name = name
    return obj


def saved(name, writer=None, **options):
    """The scene as a file, attached; the scene is empty after."""
    from ui_aratasi.assistant import attach
    path = os.path.join(common.out_folder(), name)
    if name.endswith(".blend"):
        bpy.data.libraries.write(path, set(bpy.context.scene.objects))
    else:
        ending = name.rpartition(".")[2]
        (writer or {"glb": bpy.ops.export_scene.gltf, "obj": bpy.ops.wm.obj_export, "stl": bpy.ops.wm.stl_export, "ply": bpy.ops.wm.ply_export}[ending])(filepath=path, **options)
    fresh()
    attach.add([path])
    return path


def left():
    return len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials), len(bpy.data.images), bpy.context.scene.frame_end, bpy.context.scene.render.engine, len(bpy.data.scenes)


def reading():
    from ui_aratasi import desk
    from ui_aratasi.assistant import attach, originals
    fresh()
    image = bpy.data.images.new("Stripes", 64, 64)
    rows = np.ones((64, 64, 4), dtype=np.float32)
    rows[:, 32:, :3] = (0.0, 0.0, 1.0)
    rows[:, :32, :3] = (1.0, 0.0, 0.0)
    image.pixels.foreach_set(rows.ravel())
    image.pack()
    vase().data.materials.append(material("Clay", (0.6, 0.2, 0.1)))
    handle().data.materials.append(material("Gold", (0.9, 0.6, 0.1)))
    bpy.ops.mesh.primitive_plane_add(size=0.3, location=(0, 0.3, 0.15), rotation=(math.pi / 2, 0, 0))
    bpy.context.object.name = "Card"
    bpy.context.object.data.materials.append(material("Printed", (1, 1, 1), image))
    path = saved("things.glb")
    before = left()
    found = originals.read(path)
    check("nothing of it gets into the scene", left() == before, (before, left()))
    check("its parts have their names", set(found.names) == {"Vase", "Handle", "Card"}, found.names)
    own = {name: found.points[np.unique(found.triangles[found.owner == i])] for i, name in enumerate(found.names)}
    check("it is as large as it was", np.allclose(np.ptp(own["Vase"], axis=0), (0.24, 0.24, 0.4), atol=2e-3) and np.allclose(own["Vase"].min(axis=0)[2], 0, atol=1e-6), np.ptp(own["Vase"], axis=0))
    tint = {name: found.colours[found.owner == i] for i, name in enumerate(found.names)}
    check("with its colours", np.allclose(tint["Vase"], (0.6, 0.2, 0.1), atol=0.01) and np.allclose(tint["Handle"], (0.9, 0.6, 0.1), atol=0.01), (tint["Vase"][0], tint["Handle"][0]))
    check("and those of its pictures", all(any(np.allclose(row, colour, atol=0.05) for row in tint["Card"]) for colour in ((1, 0, 0), (0, 0, 1))) or len(tint["Card"]) == 2, tint["Card"])
    check("the second time it is there at once", originals.read(path) is found)
    note = attach.note(desk.now())
    check("a model is told what to do with it", "compare_model" in note and "follow_model" in note and "3D model" in note, note)
    given = attach.pictures(desk.now())
    check("and is given a picture of it", len(given) == 1 and given[0][1].startswith("iVBOR"), len(given))
    text = run("read_reference", reference="1")
    check("its measures can be read", "Handle: 0.164 by 0.024 by 0.164 m" in text and "20 heights" in text, text)
    text, picture = run("look", view="REFERENCE", _picture=True)
    check("it can be looked at", picture and "FRONT" in text and "BACK" in text, text)
    text, picture = run("look", view="REFERENCE", around=[0.15, 0, 0.2], width=0.1, _picture=True)
    check("also closely", picture and "0.1 m across" in text, text)
    check("and nothing is left", left() == before, (before, left()))
    for name in ("one.obj", "one.stl", "one.ply", "one.blend"):
        fresh()
        vase()
        path = saved(name, **({"forward_axis": 'Y', "up_axis": 'Z'} if name.endswith((".obj", ".stl", ".ply")) else {}))
        size = np.sort(originals.read(path).size)
        check(name + " is read", np.allclose(size, (0.24, 0.24, 0.4), atol=2e-3), size)
    broken = os.path.join(common.out_folder(), "broken.glb")
    with open(broken, "wb") as handle_:
        handle_.write(b"glTF" + b"\0" * 40)
    fresh()
    attach.add([broken])
    text = run("compare_model", _fails=True)
    check("without work there is nothing to compare", "nothing in the scene" in text, text)
    vase()
    text = run("compare_model", _fails=True)
    check("a broken file is said to be one", "broken.glb could not be read" in text and os.path.dirname(broken) not in text, text)
    fresh()
    vase()
    text = run("compare_model", _fails=True)
    check("without a file it says so", "has not attached a 3D model" in text, text)


def compared():
    from ui_aratasi.assistant import originals
    fresh()
    vase()
    handle()
    path = saved("vase.glb")
    vase("Mine")
    handle("Grip")
    before = left()
    text, picture = run("compare_model", _picture=True)
    check("the same thing agrees", "DEVIATION" not in text and int(text.split(" %")[0]) >= 99, text)
    check("with a picture", picture and "left the reference" in text)
    check("nothing is left of it", left() == before, (before, left()))
    fresh(attached=True)
    for obj in (vase("Mine"), handle("Grip")):
        obj.matrix_world = Matrix.Translation((40, -7, 3)) @ Matrix.Rotation(math.radians(90), 4, 'Z') @ Matrix.Scale(2.5, 4) @ obj.matrix_world
    text = run("compare_model")
    check("and nobody is told of what cannot be seen", len(originals._in_sight(originals.read(path), 7000)[0]) > 6000)
    check("also when it stands elsewhere, turned and larger", int(text.split(" %")[0]) >= 98 and "turned by 90" in text and "2.5 times" in text and "DEVIATION" not in text, text)
    fresh(attached=True)
    place = np.array((0, -0.12, 0.19))
    vase("Mine", bulge=(place, 0.012, 0.03))
    handle("Grip")
    text = run("compare_model")
    line = next((l for l in text.splitlines() if l.startswith("- ") and "too thick" in l), "")
    at = [float(v) for v in line.partition("[")[2].partition("]")[0].split(",")] if line else [9, 9, 9]
    check("a dent or bump is found where it is", line and np.linalg.norm(np.array(at) - place) < 0.05 and 0.003 < float(line[2:].split()[0]) <= 0.013 and "front" in line, text)
    check("and nothing else", all("too thick" in l for l in text.splitlines() if l.startswith("- ") and " at [" in l), text)
    fresh(attached=True)
    vase("Mine", bulge=(place, -0.012, 0.03))
    handle("Grip")
    text = run("compare_model")
    check("a hollow is one", "too thin" in text and "too thick" not in text.partition("PICTURE")[0], text)
    fresh(attached=True)
    vase("Mine")
    text = run("compare_model")
    check("what is missing is named", "MISSING" in text and "(Handle)" in text, text)
    fresh(attached=True)
    vase("Mine")
    handle("Grip")
    handle("Other grip", (-0.15, 0, 0.2))
    text = run("compare_model")
    check("what is too much as well", "TOO MUCH" in text and "(Other grip)" in text and "MISSING" not in text, text)
    text = run("compare_model", names=["Mine", "Grip"])
    check("names limits it", "TOO MUCH" not in text, text)
    text = run("compare_model", names=["Mine"], reference="Other grip", _fails=False)
    check("something in the scene can be the reference too", "agrees with Other grip" in text, text)
    fresh(attached=True)
    obj = vase("Mine")
    handle("Grip")
    obj.scale = (1.2, 1.0, 1.0)
    text = run("compare_model")
    check("a wrong width is told in metres", "Width and depth" in text and "DEVIATION" in text, text)
    check("the file is asked for once", len(originals._known) >= 1 and os.path.isfile(path))


def reminded():
    """Who never measures against the model is told once, before it counts as finished."""
    from ui_aratasi.assistant import originals, verify
    fresh()
    vase()
    saved("vase.glb")
    originals._stood.clear()
    originals.brought.clear()

    def work():
        request = verify.Check("make this vase")
        request.starts()
        arguments = {"shape": "CYLINDER", "name": "Mine", "size": [0.24, 0.24, 0.4], "location": [0, 0, 0.2]}
        request.saw("add_object", arguments, run("add_object", **arguments), False, changes=True)
        return request
    request = work()
    check("a forgotten model is spoken of", any(key[0] == "reference" for key in request.faults()), request.faults())
    run("compare_model")
    check("not after it was measured", not any(key[0] == "reference" for key in request.faults()), request.faults())
    fresh()
    originals._stood.clear()
    request = work()
    check("nor without one", not any(key[0] == "reference" for key in request.faults()), request.faults())


def ball(name, size, at, cut=4):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=cut, radius=0.5, location=at)
    obj = bpy.context.object
    obj.name, obj.scale = name, size
    bpy.context.view_layer.update()
    return obj


def percent(text, word="now: "):
    return int(text.partition(word)[2].partition(" %")[0])


def follows():
    from ui_aratasi.assistant import meshes
    fresh()
    vase()
    saved("vase.glb")
    obj = ball("Lump", (0.22, 0.22, 0.42), (0, 0, 0.2))
    text = run("follow_model", name="Lump", detail=0.006)
    check("a lump becomes the vase", percent(text) >= 90, text)
    faults = meshes.analyse(obj)
    check("it is still a closed skin", "(holes or borders): 0" in faults and "through each other: 0" in faults, faults)
    text = run("compare_model")
    check("compare_model says the same", int(text.split(" %")[0]) >= 88 and "MISSING" not in text, text)
    again = run("follow_model", name="Lump")
    check("it stays there", percent(again) >= 90, again)
    fresh_points = np.array([v.co for v in obj.data.vertices])
    text = run("follow_model", name="Lump", strength=0)
    check("with no strength nothing moves", np.abs(np.array([v.co for v in obj.data.vertices]) - fresh_points).max() < 1e-6, text)
    bpy.data.objects.remove(obj)
    obj = ball("Lump", (0.22, 0.22, 0.42), (0, 0, 0.2), 5)
    before = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    text = run("follow_model", name="Lump", around=[0, 0, 0.4], radius=0.1)
    after = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    went, off = np.linalg.norm(after - before, axis=1), np.linalg.norm(before - (0, 0, 0.4), axis=1)
    check("around limits it to one place", went[off < 0.05].max() > 0.002 and went[off > 0.101].max() < 1e-6, (went[off < 0.05].max(), went[off > 0.101].max()))
    fresh()
    bpy.ops.mesh.primitive_monkey_add(size=0.3, location=(0, 0, 0.15))
    bpy.context.object.modifiers.new("Smooth", 'SUBSURF').levels = 2
    bpy.ops.object.convert(target='MESH')
    saved("monkey.glb")
    ball("Head", (0.26, 0.24, 0.29), (0, 0.01, 0.15))
    for side in (-1, 1):
        ball("Ear", (0.12, 0.05, 0.12), (side * 0.155, 0.02, 0.17))
        run("combine", name="Head", other="Ear", how="JOIN")
    first = run("compare_model")
    check("a rough shape is not turned round for it", "turned" not in first.partition("DEVIATION")[0], first)
    text = run("follow_model", name="Head", detail=0.004)
    check("what is missing grows out, and thin parts stay whole", percent(text) >= 95 and "What cannot" not in text, text)
    fresh_ = ball("Far off", (0.05, 0.6, 0.05), (2, 0, 0.2))
    text = run("follow_model", name="Far off", _fails=True)
    check("what is too unlike is not drawn onto it", "large forms" in text, text)
    bpy.data.objects.remove(fresh_)


def figures():
    """A figure takes the build of a body that was scanned; what is made from its landmarks still fits."""
    from ui_aratasi.assistant import originals, skeleton
    fresh()
    run("add_person", kind="MAN", name="Other", height=1.8, location=[0, 0, 0])
    other = bpy.data.objects["Other"]
    points = np.array([v.co for v in other.data.vertices])
    stout = np.exp(-((points[:, 2] - 1.05) / 0.16) ** 2) * (np.abs(points[:, 0]) < 0.21)
    points[:, :2] *= (1 + 0.22 * stout)[:, None]
    other.data.vertices.foreach_set("co", points.astype(np.float32).ravel())
    other.data.update()
    from ui_aratasi.assistant import wardrobe
    for obj in list(bpy.data.objects):  # A scan of the body itself, without the plain clothes it comes in.
        if wardrobe.TAG in obj:
            bpy.data.objects.remove(obj)
    saved("scan.obj")
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    tom = bpy.data.objects["Tom"]
    was, marks = np.array([v.co for v in tom.data.vertices]), {k: np.array(v) for k, v in tom[skeleton.LANDMARKS].items()}
    first = run("compare_model", names=["Tom"])
    check("it is seen that he is too thin", "too thin" in first and "too thick" not in first.partition("Width")[0], first)
    text = run("follow_model", name="Tom")
    now = np.array([v.co for v in tom.data.vertices])
    check("he takes the build of the other", percent(text) >= 97 and "shape_face" in text, text)
    edges = np.array([e.vertices[:] for e in tom.data.edges])
    fingers = was[edges[:, 0], 2] < marks["wrist"][2] - 0.03
    fingers &= np.abs(was[edges[:, 0], 0]) > 0.3
    long_ = [np.linalg.norm(p[edges[fingers, 0]] - p[edges[fingers, 1]], axis=1) for p in (was, now)]
    check("his fingers keep their form", fingers.sum() > 1000 and np.quantile(long_[1] / np.maximum(long_[0], 1e-9), 0.999) < 1.35, np.quantile(long_[1] / np.maximum(long_[0], 1e-9), (0.5, 0.99, 0.999)))
    head = was[:, 2] > 1.48 * float(tom["aratasi_scale"])
    check("his head stays as it was", np.abs(now - was)[head].max() < 1e-6, np.abs(now - was)[head].max())
    marked = {k: np.linalg.norm(np.array(v) - marks[k]) for k, v in tom[skeleton.LANDMARKS].items()}
    check("the places on his body go along", 0.004 < max(marked.values()) < 0.06, marked)
    text = run("act", name="Tom", motion="WAVE")
    check("he can still move", skeleton.of(tom) is not None, text)
    text = run("follow_model", name="Tom", _fails=True)
    check("later it is refused", "right after add_person" in text, text)
    check("and compared all the same", "%" in run("compare_model", names=["Tom"]))
    originals._known.clear()


def stances():
    """A scanned body with its arms straight out and its legs apart: the figure takes its build, not its stance."""
    from ui_aratasi.assistant import skeleton
    fresh()
    run("add_person", kind="WOMAN", name="Other", height=1.7, location=[0, 0, 0])
    other = bpy.data.objects["Other"]
    rig = skeleton.give(other) if skeleton.of(other) is None else skeleton.of(other)
    rig = rig if getattr(rig, "type", "") == 'ARMATURE' else skeleton.of(other)
    scene = bpy.context.scene
    for side, sign in (("L", 1), ("R", -1)):
        bone = rig.pose.bones["upper arm." + side]
        spread = Matrix.Translation(bone.head) @ Matrix.Rotation(-sign * math.radians(60), 4, 'Y') @ Matrix.Translation(-bone.head)
        bone.matrix = spread @ bone.matrix
        scene.view_layers[0].update()
    shown = other.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(shown)
    scan = bpy.data.objects.new("Scan", mesh)
    scan.matrix_world = other.matrix_world.copy()
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj)
    scene.collection.objects.link(scan)
    scene.view_layers[0].update()
    wide = scan.dimensions.x
    check("the practice body has its arms straight out", wide > 1.4, wide)
    saved("wide.obj")
    run("add_person", kind="MAN", name="Tom", height=1.75, location=[0, 0, 0])
    tom = bpy.data.objects["Tom"]
    was, marks = np.array([v.co for v in tom.data.vertices]), {k: np.array(v) for k, v in tom[skeleton.LANDMARKS].items()}
    text, picture = run("compare_model", names=["Tom"], _picture=True)
    # He is not her: a finger may lie elsewhere. An arm that was not lowered would be a part of half a metre.
    extra = [float(size) for row in re.findall(r"TOO MUCH.*?about ([\d.]+) by ([\d.]+) by ([\d.]+) m", text) for size in row]
    check("the arms of the reference are lowered to compare", "its arms were moved by" in text and max(extra, default=0.0) < 0.12, text)
    if picture:
        import base64
        with open(os.path.join(common.out_folder(), "stances.png"), "wb") as handle_:
            handle_.write(base64.b64decode(picture))
    text = run("follow_model", name="Tom")
    now = np.array([v.co for v in tom.data.vertices])
    check("he takes its build", percent(text) >= 93, text)
    check("but not its stance", abs(np.ptp(now[:, 0]) - np.ptp(was[:, 0])) < 0.08, (np.ptp(now[:, 0]), np.ptp(was[:, 0])))
    edges = np.array([e.vertices[:] for e in tom.data.edges])
    fingers = (was[edges[:, 0], 2] < marks["wrist"][2] - 0.03) & (np.abs(was[edges[:, 0], 0]) > 0.3)
    long_ = [np.linalg.norm(p[edges[fingers, 0]] - p[edges[fingers, 1]], axis=1) for p in (was, now)]
    check("and keeps his fingers", np.quantile(long_[1] / np.maximum(long_[0], 1e-9), 0.999) < 1.4, np.quantile(long_[1] / np.maximum(long_[0], 1e-9), (0.5, 0.99, 0.999)))
    ratio = np.linalg.norm(now[edges[:, 0]] - now[edges[:, 1]], axis=1) / np.maximum(np.linalg.norm(was[edges[:, 0]] - was[edges[:, 1]], axis=1), 1e-9)
    hip = (np.abs(was[edges[:, 0], 0]) < 0.25) & (was[edges[:, 0], 2] > 0.7) & (was[edges[:, 0], 2] < 1.05)
    check("his skin stays smooth beside the hands", np.quantile(ratio[hip], 0.9995) < 2.3 and np.quantile(ratio[hip], 0.0005) > 0.5, np.quantile(ratio[hip], (0.0005, 0.5, 0.9995)))
    text, picture = run("compare_model", names=["Tom"], _picture=True)
    if picture:
        with open(os.path.join(common.out_folder(), "stances_after.png"), "wb") as handle_:
            handle_.write(base64.b64decode(picture))


PARTS = {"reading": reading, "compared": compared, "reminded": reminded, "follows": follows, "figures": figures, "stances": stances}

if __name__ == "__main__":
    for part in os.environ.get("PARTS", "").split() or PARTS:
        common.section(PARTS[part])
    common.finish()
