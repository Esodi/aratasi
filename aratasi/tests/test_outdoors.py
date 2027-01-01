# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Land, plants and sky: whether houses stand on the ground, roads can be driven, plants grow where plants grow, and all of it
keeps together when one part is changed. Measured from outside.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import copies, lighting, motion, sky
from ui_aratasi.assistant import land, tools

scene = bpy.context.scene


def run(tool, /, **arguments):
    text, _picture, bad = tools.run(tool, arguments)
    if bad:
        raise AssertionError("{:s}: {:s}".format(tool, text))
    return text


def refused(tool, /, **arguments):
    text, _picture, bad = tools.run(tool, arguments)
    return text if bad else ""


def empty():
    global scene
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.context.scene


def ground(x, y):
    bpy.context.view_layer.update()
    return land.height_at(land.of(scene), x, y)


def spots(name):
    """Where every plant of a kind stands."""
    found = []
    for obj in scene.objects:
        if obj.name.startswith(name) and obj.get("aratasi_plant"):
            found += [obj.matrix_world @ v.co for v in obj.data.vertices] if copies.TAG in obj else [obj.matrix_world.translation.copy()]
    return found


def every_kind():
    empty()
    for kind in land.KINDS:
        text = run("landscape", kind=kind, size=120, detail=1)
        here = land.of(scene)
        low, high = motion._bounds(here)
        check("{:s} is as wide as asked".format(kind.lower()), abs(high.x - low.x - 120) < 0.01 and abs(high.y - low.y - 120) < 0.01, text)
        check("{:s} is there once".format(kind.lower()), sum(o.get(lighting.AROUND) == "LAND" for o in scene.objects) == 1)
        far = next(o for o in scene.objects if o.get(lighting.AROUND) == "FAR LAND")
        edge = [far.matrix_world @ far.data.vertices[i].co for i in range(0, 600, 37)]
        inner = {(round(v.co.x, 3), round(v.co.y, 3)): v.co.z for v in here.data.vertices}
        gaps = [abs(inner.get((round(p.x - here.location.x, 3), round(p.y - here.location.y, 3)), 1e9) - p.z) for p in edge]
        check("{:s} goes on without a gap".format(kind.lower()), max(gaps) < 1e-3, max(gaps))
    check("a size nobody can use is refused", "50000" in refused("landscape", kind='HILLS', size=1e7))
    check("the same seed gives the same land", [ground(10, 5) for _ in range(2) if run("landscape", kind='HILLS', size=100, seed=3)][0] == ground(10, 5))


def hints():
    empty()
    text = run("landscape", kind='PLAIN', size=1000, water=0, detail=1)
    if "more water than land" in text:
        check("and which kind has one lake", "kind LAKE" in text, text)
        level = float(text.split("or with water ")[1].split(",")[0])
        text = run("landscape", kind='PLAIN', size=1000, water=level, detail=1)
    share = float(text.split(" covers ")[1].split(" %")[0])
    check("a lake that covers nearly everything is told, with a level that makes it a lake", 15 < share < 35, text)
    text = run("film", move='FLY', path=[[0, -400, 30], [0, 400, 30]], seconds=8, subject="Landscape")
    check("a flight as fast as an airplane is told", "100 m a second" in text and "24 to 80 m" in text, text)
    check("and nothing hides a landscape", "hides it" not in text, text)
    check("over a land the camera looks ahead", "It looks ahead" in text and "turns" not in text, text)
    for seed in (1, 2, 3):
        text = run("landscape", kind='LAKE', size=300, water=0, detail=1, seed=seed)
        here, sea = land.of(scene), next(o for o in scene.objects if o.get(lighting.AROUND) == "SEA")
        level = sea.matrix_world.translation.z
        many = round(len(here.data.vertices) ** 0.5)
        cells = {divmod(i, many) for i, p in enumerate(here.data.vertices) if p.co.z < level}
        share, seen, front = len(cells) / many ** 2, set(), [next(iter(cells))]
        while front:
            one = front.pop()
            if one in cells and one not in seen:
                seen.add(one)
                front += [(one[0] + a, one[1] + b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        check("LAKE {:d} is one lake in a meadow".format(seed), 0.05 < share < 0.2 and len(seen) == len(cells) and level < 0 and abs(ground(0, 0)) < 0.05, (share, len(seen), len(cells), level, text))
    text = run("film", move='FLY', path=[[0, -100, 2], [0, 0, -3], [0, 100, 2]], seconds=20)
    check("a flight through the ground is told", "flies through the ground" in text, text)
    text = run("film", move='FLY', path=[[0, -100, 12], [0, 100, 12]], seconds=25)
    check("one over it is fine", "WARNING" not in text and "NOTE" not in text, text)
    text = run("set_lighting", preset='EVENING', fog=0.2)
    check("an evening outdoors has a sky", "SUNSET" in text and scene.aratasi.light_preset != 'EVENING', text)


def standing():
    empty()
    run("add_object", shape='CUBE', name="House", size=[8, 6, 4], location=[20, 10, 2])
    run("add_object", shape='CUBE', name="Lantern", size=[0.3, 0.3, 0.3], location=[20, 0, 9])
    text = run("landscape", kind='HILLS', size=200, height=30, flat=[{"at": [-40, -30, 0], "radius": 12}, {"at": [50, -50, 5], "radius": 6}])
    foot = [ground(20 + x, 10 + y) for x in (-4, 0, 4) for y in (-3, 0, 3)]
    check("the ground is flat under a house that stood there", max(map(abs, foot)) < 0.02, foot)
    level = [ground(-40 + 10 * math.cos(a), -30 + 10 * math.sin(a)) for a in np.linspace(0, math.tau, 9)]
    check("a level place is level", max(level) - min(level) < 0.02, level)
    check("and its height is told", "z {:.4g}".format(level[0])[:6] in text, (text, level[0]))
    check("a height that was asked for is kept", abs(ground(50, -50) - 5) < 0.02, ground(50, -50))
    run("landscape", kind='HILLS', size=200, height=30, seed=8)
    foot = [ground(20 + x, 10 + y) for x in (-4, 0, 4) for y in (-3, 0, 3)]
    check("on other land it still stands", max(map(abs, foot)) < 0.02, foot)
    text = run("landscape", kind='HILLS', size=200, height=30, water=1.5)
    check("a house in the water is told", "WARNING: House" in text, text)
    check("water that nobody would see is told", "WARNING: none" in run("landscape", kind='PLAIN', size=50, height=1, water=-20))
    check("land smaller than what stands on it is refused", "larger" in refused("landscape", kind='PLAIN', size=9))


def roads():
    empty()
    way = [[-80, -60, 0], [-20, -10, 0], [30, -20, 0], [80, 50, 0]]
    run("landscape", kind='HILLS', size=200, height=40, paths=[{"points": way, "width": 5}])
    line = land.travel.smooth_line([Vector((*p[:2], 0)) for p in way], False)
    line = np.asarray(line)
    heights = np.array([ground(x, y) for x, y in line[:, :2]])
    far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line[:, :2], axis=0), axis=1))])
    even = np.interp(np.arange(0, far[-1], 4.0), far, heights)
    check("a road can be driven", np.abs(np.diff(even)).max() / 4 < 0.25, np.abs(np.diff(even)).max() / 4)
    across = [abs(ground(x + 1.5 * dx, y + 1.5 * dy) - ground(x, y)) for x, y, dx, dy in ((*line[i, :2], *(lambda d: (-d[1], d[0]))((line[i + 1] - line[i - 1])[:2] / np.linalg.norm((line[i + 1] - line[i - 1])[:2])))
                                                                                   for i in range(5, len(line) - 5, max(len(line) // 12, 1)))]
    check("and is level from side to side", max(across) < 0.25, max(across))
    run("add_object", shape='CUBE', name="Car", size=[4, 1.8, 1.4], location=[-80, -60, ground(-80, -60) + 0.7])
    run("grow", kind='GRASS', count=3000, radius=60, location=[0, 0, 0])
    text = run("travel", name="Car", path=way[1:], seconds=8)
    check("a car takes no grass for a cliff", "WARNING" not in text, text)
    off = []
    for frame in range(1, 190, 21):
        scene.frame_set(frame)
        at = bpy.data.objects["Car"].matrix_world.translation
        off.append(at.z - ground(at.x, at.y))
    check("and stays on the road", max(abs(v - 0.7) for v in off) < 0.12, off)


def plants():
    empty()
    run("add_object", shape='CUBE', name="House", size=[10, 8, 5], location=[0, 0, 2.5])
    way = [[0, -8, 0], [10, -40, 0], [0, -95, 0]]
    run("landscape", kind='HILLS', size=200, height=25, water=-6, paths=[{"points": way, "width": 5}])
    run("grow", kind='PINE', count=150)
    run("grow", kind='GRASS', count=4000, radius=30, location=[0, -20, 0])
    pines, grass = spots("Pine"), spots("Grass")
    check("as many as asked", len(pines) == 150 and len(grass) == 4000, (len(pines), len(grass)))
    check("all stand on the ground", max(abs(p.z - ground(p.x, p.y)) for p in pines) < 0.02, max(abs(p.z - ground(p.x, p.y)) for p in pines))
    near = min(max(abs(p.x) - 5, abs(p.y) - 4) for p in pines)
    check("no branch goes through the house", near > 3.5, near)
    check("no grass in the house", all(max(abs(p.x) - 5, abs(p.y) - 4) > 0 for p in grass))
    check("nothing in the water", min(p.z for p in pines + grass) > -6)
    line = np.asarray(land.travel.smooth_line([Vector((*p[:2], 0)) for p in way], False))[:, :2]
    line = np.concatenate([line[:-1] + (line[1:] - line[:-1]) * t for t in np.linspace(0, 1, 9)])
    road = min(np.linalg.norm(line - np.array(p.xy), axis=1).min() for p in pines + grass)
    check("nothing on the road", road > 2.0, road)
    apart = np.array([p.xy for p in pines])
    gaps = np.linalg.norm(apart[:, None] - apart[None], axis=2) + np.eye(len(apart)) * 1e9
    check("trees have room", gaps.min() > 0.33 * 14 - 0.01, gaps.min())
    check("they differ", len({tuple(np.round(bpy.data.objects["Pine {:d}".format(i)].dimensions, 3)) for i in (1, 2, 3)}) == 3)
    before = len(spots("Pine"))
    text = run("landscape", kind='HILLS', size=200, height=25, water=-6, seed=5, paths=[{"points": way, "width": 5}])
    pines = spots("Pine")
    check("they stand on the new land too", max(abs(p.z - ground(p.x, p.y)) for p in pines) < 0.08 and 0 < len(pines) <= before,
          (max(abs(p.z - ground(p.x, p.y)) for p in pines), len(pines), before))
    check("and what had to go is told", "new ground" in text, text)
    center, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
    check("a picture is of the house and not of the wood", radius < 8 and center.length < 5, (center, radius))
    run("set_camera")
    check("the checks find nothing wrong", "nothing" in run("check_scene"), run("check_scene"))

    empty()
    for kind, high in (('OAK', 9), ('PALM', 7), ('CACTUS', 3.5), ('ROCK', 0.9), ('BUSH', 2), ('FLOWERS', 0.4), ('BIRCH', 12)):
        run("grow", kind=kind, name=kind, height=high, location=[3, 4, 0])
        obj = bpy.data.objects[kind]
        check("one {:s} is as high as asked".format(kind.lower()), abs(motion._bounds(obj)[1].z - high) < 0.01 * high, motion._bounds(obj)[1].z)
        check("and stands where asked, {:s}".format(kind.lower()), (obj.location - Vector((3, 4, 0))).length < 1e-5 and motion._bounds(obj)[0].z < 0)
    check("many need ground", "landscape" in refused("grow", kind='OAK', count=20))
    run("add_object", shape='PLANE', name="Lawn", size=[10, 10, 0], location=[30, 0, 0])
    run("grow", kind='GRASS', on="Lawn", count=500)
    check("they grow on any mesh", len(spots("Grass")) == 500 and all(25 <= p.x <= 35 and abs(p.y) <= 5 for p in spots("Grass")))
    run("add_object", shape='CUBE', name="Wall", size=[4, 0.2, 4], location=[60, 0, 2])
    run("delete_objects", names=["Wall"])


def skies():
    empty()
    run("add_object", shape='CUBE', name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("landscape", kind='PLAIN', size=100)
    for preset in sky.PRESETS:
        run("set_lighting", preset=preset, sun_height=30, sun_from=90, fog=0.2 if preset == 'NIGHT' else 0)
        suns = [o for o in scene.objects if o.type == 'LIGHT']
        way = suns[0].matrix_world.to_3x3() @ Vector((0, 0, 1))
        check("{:s}: one light, where it was asked for".format(preset.lower()),
              len(suns) == 1 and (way - Vector((math.cos(math.radians(30)), 0, 0.5))).length < 1e-3, (len(suns), way))
        check("{:s}: one sky".format(preset.lower()), scene.world.get(sky.TAG) == preset and sum(sky.TAG in w for w in bpy.data.worlds) == 1)
    haze = land.of(scene).data.materials[0].node_tree.nodes["Haze reach"].outputs[0]
    check("the land fades into the sky", haze.default_value < 1e6)
    fog = [o for o in scene.objects if o.get(lighting.AROUND) == "FOG"]
    run("set_lighting", preset='NIGHT', fog=0.5)
    check("fog is there once", len(fog) == 0 and sum(o.get(lighting.AROUND) == "FOG" for o in scene.objects) == 1)
    hit = scene.ray_cast(bpy.context.evaluated_depsgraph_get(), Vector((20, 20, 500)), Vector((0, 0, -1)))
    check("nobody stands on fog", hit[0] and hit[4].name == "Landscape", hit)
    run("set_lighting", preset='SOFT')
    check("studio light takes the sky away", sky.TAG not in scene.world and not any(o.get(lighting.AROUND) == "FOG" for o in scene.objects) and
          haze.default_value > 1e6)
    color = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND').inputs["Color"]
    check("and its own colour is seen", not color.is_linked)
    check("a sun over a studio is told", "NOTE" in run("set_lighting", preset='SOFT', sun_height=20))


def figures():
    empty()
    run("add_person", kind='MAN', name="Man", height=1.8)
    man = bpy.data.objects["Man"]
    check("a person is not squashed", "proportions" in refused("update_object", name="Man", scale_by=[0.1, 1, 1]) and max(man.scale) - min(man.scale) < 1e-6)
    check("nor by a size", "proportions" in refused("update_object", name="Man", size=[0.1, 0.3, 1.8]) and max(man.scale) - min(man.scale) < 1e-6)
    check("a person is not made the size of a child", "child" in refused("update_object", name="Man", size=[0, 0, 0.9]) and man.dimensions.z > 1.7, man.dimensions)
    run("update_object", name="Man", size=[0, 0, 1.5])
    check("a height alone makes it smaller as a whole", abs(man.dimensions.z - 1.5) < 1e-3 and max(man.scale) - min(man.scale) < 1e-6, man.dimensions)
    run("update_object", name="Man", scale_by=[1.2, 1.2, 1.2])
    text = run("update_object", name="Man", location=[0, 0, 0.9])
    check("feet in the air are told", "0.9 m above the ground" in text, text)
    check("feet on the ground are not", "NOTE" not in run("update_object", name="Man", location=[1, 0, 0]))
    run("plan", goal="a man", parts=[{"name": "Man", "size": [0.08, 0.3, 1.8]}])
    text = run("update_object", name="Man", location=[2, 0, 0])
    check("a wrong guess at its width is no fault of the figure", "width" not in text and "as planned" in text, text)


for part in (every_kind, hints, standing, roads, plants, skies, figures):
    common.section(part)
common.finish()
