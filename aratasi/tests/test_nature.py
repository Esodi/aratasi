# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Whether things that travel and things that fall, hang, flow and burn do what they do in nature. Every result is measured
from outside, for a tool that judges itself can be wrong twice.
"""

import math
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import lighting
from ui_aratasi.assistant import physics, tools

scene = bpy.context.scene
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def run(tool, /, **arguments):
    text, _picture, bad = tools.run(tool, arguments)
    if bad:
        raise AssertionError("{:s}: {:s}".format(tool, text))
    return text


def refused(tool, /, **arguments):
    text, _picture, bad = tools.run(tool, arguments)
    return text if bad else ""


def empty():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    if scene.rigidbody_world:
        bpy.ops.rigidbody.world_remove()
    scene.frame_set(1)


def thing(name):
    return bpy.data.objects[name]


def make(name, size, at, shape="CUBE", **more):
    run("add_object", shape=shape, name=name, size=size, location=at, **more)


def at(name, frame):
    scene.frame_set(int(frame))
    return thing(name).matrix_world.copy()


def points(name, frame):
    scene.frame_set(int(frame))
    return physics._points(thing(name))


def _ride(name, nose, up):
    """How well a thing looks where it goes, how upright it is, and in how many moments it leans into the bend."""
    ahead, upright, leans = 1.0, 1.0, []
    for frame in range(4, scene.frame_end - 3, 4):
        a, b, now = at(name, frame - 2).translation, at(name, frame + 2).translation, at(name, frame)
        if (b - a).length < 1e-4:
            continue
        way, turn = (b - a).normalized(), now.to_3x3().normalized()
        ahead, upright = min(ahead, (turn @ nose).dot(way)), min(upright, (turn @ up).z)
        bend = way.cross((b - now.translation) - (now.translation - a)).z
        leans.append(bend * (turn @ up).dot(Z.cross(way)) > 0)
    return ahead, upright, sum(leans) / max(len(leans), 1)


def travelling():
    way = [[20, 0, 0], [30, 15, 0], [10, 30, 0]]
    for name, size, front, nose, turn in (("Long", [4, 2, 1], None, X, 0), ("Deep", [2, 4, 1], "-Y", -Y, 0), ("Turned", [4, 2, 1], None, X, 40)):
        empty()
        make(name, size, [0, 0, 0.5], rotation=[0, 0, turn])
        text = run("travel", name=name, path=way, **({"front": front} if front else {}))
        ahead, upright, _leans = _ride(name, nose, Z)
        check("{:s} looks where it goes, upright".format(name), ahead > 0.995 and upright > 0.999, (ahead, upright))
        check("and arrives", (at(name, scene.frame_end).translation - Vector((10, 30, 0.5))).length < 0.01, text[:200])
    empty()
    make("Rocket", [2, 2, 9], [0, 0, 20], "CONE", rotation=[90, 0, 0])
    run("travel", name="Rocket", path=[[30, 0, 25], [30, 30, 30], [0, 30, 25], [0, 0, 20]], loop=True, seconds=8, front="-Y")
    check("a thing that lies on its side stays so", _ride("Rocket", Z, Y)[0] > 0.995)
    empty()
    make("Bird", [1, 2, 0.2], [0, 0, 20])
    run("travel", name="Bird", path=[[30, 0, 20], [30, 30, 20], [0, 30, 20], [0, 0, 20]], loop=True, lean=35, seconds=8, front="-Y")
    ahead, upright, leans = _ride("Bird", -Y, Z)
    check("a bird leans into every bend, as far as was asked for", ahead > 0.995 and leans == 1 and abs(math.degrees(math.acos(upright)) - 35) < 3, (ahead, upright, leans))


def _car(name, x, y, z):
    make(name, [4, 1.7, 0.8], [x, y, z + 0.75])
    wheels = []
    for i, (dx, dy) in enumerate(((1.3, 0.8), (1.3, -0.8), (-1.3, 0.8), (-1.3, -0.8))):
        wheels.append("{:s} wheel {:d}".format(name, i))
        make(wheels[-1], [0.7, 0.7, 0.2], [x + dx, y + dy, z + 0.35], "CYLINDER", rotation=[90, 0, 0])
    return wheels


def wheels_roll():
    empty()
    make("Road", [80, 80, 0.1], [0, 0, -0.05])
    wheels = _car("Car", -20, 0, 0)
    run("travel", name="Car", path=[[-10, 0, 0], [0, 10, 0], [15, 10, 0]], seconds=5, wheels=wheels)
    off, low = 0.0, []

    def spoke():
        return (thing(wheels[0]).matrix_world.to_3x3() @ X).normalized()
    for frame in range(1, scene.frame_end, 3):
        body = at("Car", frame)
        a = body.to_3x3().normalized().inverted() @ spoke()
        low.append(min((thing(w).matrix_world @ v.co).z for w in wheels for v in thing(w).data.vertices))
        after = at("Car", frame + 1)
        b = after.to_3x3().normalized().inverted() @ spoke()
        off = max(off, abs(a.angle(b) - (after.translation - body.translation).length / 0.35))
    check("wheels turn exactly as far as they roll", off < 0.003, off)
    check("and stay on the road", -0.01 < min(low) and max(low) < 0.01, (min(low), max(low)))
    text = refused("travel", name="Car", path=[[0, 0, 0]], wheels=["Road"])
    check("a road is no wheel, and nothing is changed by the try", "wheel" in text and "nothing was changed" in text, text)
    empty()
    n, length = 60, 80.0
    spots = [(x * length / n - 40, y * length / n - 40, 1.5 * math.sin(x * 0.25) * math.cos(y * 0.2)) for y in range(n + 1) for x in range(n + 1)]
    mesh = bpy.data.meshes.new("Hills")
    mesh.from_pydata(spots, [], [(y * (n + 1) + x, y * (n + 1) + x + 1, (y + 1) * (n + 1) + x + 1, (y + 1) * (n + 1) + x) for y in range(n) for x in range(n)])
    hills = bpy.data.objects.new("Hills", mesh)
    scene.collection.objects.link(hills)
    bpy.context.view_layer.update()
    start = hills.ray_cast((-10, 0, 50), (0, 0, -1))[1]
    wheels = _car("Jeep", -10, 0, start.z)
    run("travel", name="Jeep", path=[[0, 5, 0], [10, 0, 0], [20, -10, 0]], wheels=wheels, ground=True)
    gaps = []
    for frame in range(1, scene.frame_end, 6):
        at("Jeep", frame)
        for wheel in wheels:
            middle = thing(wheel).matrix_world.translation
            gaps.append(middle.z - hills.ray_cast((middle.x, middle.y, 50), (0, 0, -1))[1].z - 0.35)
    check("over hills every wheel stays near the ground", max(map(abs, gaps)) < 0.3 and abs(sum(gaps) / len(gaps)) < 0.1, (min(gaps), max(gaps)))


def falling():
    empty()
    make("Ground", [40, 40, 0.2], [0, 0, -0.1])
    for i in range(24):
        make("Brick {:d}".format(i), [0.4, 0.2, 0.2], [(i % 4) * 0.42, 0, 0.1 + 0.205 * (i // 4)])
    make("Ball", [0.5, 0.5, 0.5], [0.6, -3, 0.8], "SPHERE")
    names = ["Ball"] + ["Brick {:d}".format(i) for i in range(24)]
    text = run("simulate", kind="FALL", names=names, push=[0, 9, 1], pushed=["Ball"], weight=8, seconds=3)
    speed = (at("Ball", 7).translation - at("Ball", 5).translation).length * 24 / 2
    check("a thrown ball flies as fast as was asked for", abs(speed - 9) < 0.6, speed)
    moved = sum((at(n, scene.frame_end).translation - at(n, 1).translation).length > 0.3 for n in names[1:])
    check("and knocks the wall over", moved >= 4, moved)
    bottoms = [points(n, scene.frame_end)[:, 2].min() for n in names]
    check("nothing sinks into the ground", min(bottoms) > -0.005, min(bottoms))
    check("it tells when things came to rest", "rest" in text, text[:200])
    empty()
    make("Floor", [4, 4, 0.1], [0, 0, -0.05])
    make("Ball", [0.1] * 3, [0, 0, 0.3], "SPHERE")
    make("Block", [0.1] * 3, [0.5, 0, 0.3])
    make("Weight", [0.1] * 3, [-0.5, 0, 0.3])
    run("set_material", names=["Ball"], color="#C8CACC", metallic=1)
    run("set_material", names=["Block"], preset="OAK")
    text = run("simulate", kind="FALL", names=["Ball", "Block", "Weight"], weights=[{"name": "Weight", "kg": 20}], seconds=1)
    check("things weigh what they are made of, or what was asked for", "Ball weighs 4.06 kg, as metal does" in text and "Block weighs 0.6 kg, as wood does" in text and "Weight weighs 20 kg" in text, text)
    check("a weight for something that does not fall is refused", "does not fall" in refused("simulate", kind="FALL", names=["Ball"], weights=[{"name": "Floor", "kg": 2}]) or
          "not among" in refused("simulate", kind="FALL", names=["Ball"], weights=[{"name": "Floor", "kg": 2}]))
    empty()
    make("Dice", [0.016] * 3, [0, 0, 0.3], rotation=[20, 35, 10])
    text = run("simulate", kind="FALL", names=["Dice"], bounce=0.4)
    check("a ground is made if there is none", "ground" in text and "Ground" in bpy.data.objects, text[:300])
    low = points("Dice", scene.frame_end)[:, 2].min()
    check("a small thing lies on it and does not float", abs(low) < 0.0008, low)
    empty()
    make("Shelf", [1, 1, 0.1], [0, 0, 1])
    make("Stone", [0.2] * 3, [5, 0, 2])
    text = run("simulate", kind="FALL", names=["Stone"], against=["Shelf"], seconds=1)
    check("nothing falls for ever", "ground" in text and points("Stone", scene.frame_end)[:, 2].min() > -0.01, text[:300])


def cloth_hangs():
    empty()
    make("Table", [1, 1, 0.05], [0, 0, 0.75])
    make("Cloth", [1.6, 1.6, 0], [0, 0, 0.85], "PLANE")
    run("simulate", kind="CLOTH", names=["Cloth"], against=["Table"], seconds=2)
    end = points("Cloth", scene.frame_end)
    on_top = end[(np.abs(end[:, 0]) < 0.4) & (np.abs(end[:, 1]) < 0.4)]
    check("a cloth lies on the table", 0.77 < on_top[:, 2].min() and on_top[:, 2].max() < 0.81, (on_top[:, 2].min(), on_top[:, 2].max()))
    check("and hangs down around it", end[:, 2].min() < 0.6 and np.ptp(end[:, 0]) < 1.5, (end[:, 2].min(), np.ptp(end[:, 0])))
    empty()
    make("Flag", [1.5, 1, 0], [0.75, 0, 2.5], "PLANE", rotation=[90, 0, 0])
    run("simulate", kind="CLOTH", names=["Flag"], pin="LEFT", wind=[7, 1, 0], fabric="SILK")
    begin, end = points("Flag", 1), points("Flag", scene.frame_end)
    pole = begin[:, 0] < 0.01
    check("a flag stays at its pole", np.linalg.norm(end[pole] - begin[pole], axis=1).max() < 0.02)
    check("and the wind carries it", end[:, 0].max() > 0.9 and np.abs(end[:, 1]).max() > 0.05, (end[:, 0].max(), np.abs(end[:, 1]).max()))


def jelly_wobbles():
    empty()
    make("Jelly", [0.1, 0.1, 0.08], [0, 0, 0.12])
    make("Plate", [0.4, 0.4, 0.02], [0, 0, 0.01])
    run("simulate", kind="JELLY", names=["Jelly"], against=["Plate"], seconds=1.5)
    heights = [np.ptp(points("Jelly", f)[:, 2]) / 0.08 for f in range(1, scene.frame_end + 1, 2)]
    check("jelly gives way, but does not collapse", 0.6 < min(heights) < 0.97 and heights[-1] > 0.75, (min(heights), heights[-1]))


def water_runs():
    global scene
    empty()
    make("Block", [0.5] * 3, [0, 0, 0.45])
    make("Floor", [2.2, 2.2, 0.1], [0, 0, -0.05])
    run("simulate", kind="WATER", names=["Block"], against=["Floor"], seconds=1, detail=1)
    begin, end = points("Water", 2), points("Water", scene.frame_end)
    check("water falls and spreads over the floor", np.ptp(end[:, 0]) > 2.5 * np.ptp(begin[:, 0]) and np.median(end[:, 2]) < 0.12, (np.ptp(end[:, 0]), np.median(end[:, 2])))
    check("on it, not above or below it", -0.06 < end[:, 2].min() < 0.03, end[:, 2].min())
    where = os.path.join(common.out_folder(), "kept")
    shutil.rmtree(where, ignore_errors=True)
    os.makedirs(where)
    count, path = len(end), os.path.join(where, "sea.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    check("the water is still there when the project is opened again", len(points("Water", scene.frame_end)) == count, len(points("Water", scene.frame_end)))
    check("kept beside the project", os.path.isdir(os.path.join(where, "simulation", "sea_Water")))


def smoke_and_fire():
    empty()
    make("Log", [1, 0.25, 0.25], [0, 0, 0.125])
    run("simulate", kind="FIRE", names=["Log"], seconds=1, detail=1)
    scene.frame_set(scene.frame_end)
    seen = thing("Fire").evaluated_get(bpy.context.evaluated_depsgraph_get())
    domain = next(m for m in seen.modifiers if m.type == 'FLUID').domain_settings
    flames = np.array(domain.flame_grid[:]).reshape(tuple(domain.domain_resolution)[::-1])
    high = np.nonzero(flames.max(axis=(1, 2)) > 0.1)[0]
    check("flames rise above the wood", len(high) and high.max() / flames.shape[0] * thing("Fire").dimensions.z > 0.5, high)


def rain_and_snow():
    empty()
    make("House", [6, 6, 5], [0, 0, 2.5])
    make("Lawn", [30, 30, 0.1], [0, 0, -0.05])
    before = lighting.scene_bounds(scene, bpy.context.view_layer)
    run("simulate", kind="SNOW", wind=[2, 0, 0])
    after = lighting.scene_bounds(scene, bpy.context.view_layer)
    check("weather does not count as part of the scene's size", abs(before[1] - after[1]) < 1e-6, (before, after))
    counts = []
    for frame in (1, 100, 7):
        scene.frame_set(frame)
        flakes = np.array([i.matrix_world.translation[:] for i in bpy.context.evaluated_depsgraph_get().object_instances
                           if i.is_instance and i.parent and i.parent.original == thing("Snow")])
        counts.append(len(flakes))
        inside = (np.abs(flakes[:, :2]) < 2.6).all(axis=1) & (flakes[:, 2] < 4.7)
        if frame == 1:
            check("no snow falls in the house", not inside.any(), int(inside.sum()))
            check("none under the ground", flakes[:, 2].min() > -0.2, flakes[:, 2].min())
            low = flakes[flakes[:, 2] < 3]
            quarters = [((low[:, 0] > 0) == a) & ((low[:, 1] > 0) == b) for a in (True, False) for b in (True, False)]
            check("it falls everywhere, also in the wind", min(q.sum() for q in quarters) > 0.12 * len(low), [int(q.sum()) for q in quarters])
    check("every frame is right at once", min(counts) > 0.95 * max(counts), counts)
    run("simulate", kind="SNOW", strength=100)
    check("more snow takes the place of the old", sum(o.get(physics.TAG) == 'SNOW' for o in scene.objects) == 1)
    check("asked for nothing, it says what is missing", "names" in refused("simulate", kind="FALL"))


parts = (travelling, wheels_roll, falling, cloth_hangs, jelly_wobbles, water_runs, smoke_and_fire, rain_and_snow)
for part in parts:
    common.section(part)
common.finish()
