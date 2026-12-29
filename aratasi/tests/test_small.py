# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The small movements of living beings, and wind: what they look like in numbers.

    aratasi --background --factory-startup --python-exit-code 1 --python test_small.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402
from mathutils import Vector  # noqa: E402


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    return text


def fresh():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for action in list(bpy.data.actions):  # Else those of the part before are counted with this one's.
        bpy.data.actions.remove(action)
    scene = bpy.context.scene
    for key in [k for k in scene.keys() if k.startswith("aratasi_")]:
        del scene[key]
    scene.frame_start, scene.frame_end = 1, 250
    scene.frame_set(1)
    return scene


def somebody(*hair, length=None):
    """A man at the middle, with what hair is asked for. Returns the figure and its skeleton."""
    from ui_aratasi.assistant import skeleton
    fresh()
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    for kind in hair:
        run("add_hair", name="Tom", kind=kind, **({"length": length} if length and kind == "SCALP" else {}))
    return bpy.data.objects["Tom"], skeleton


def points(obj, frame):
    """The points of a shape as they are seen at a frame, in the world."""
    bpy.context.scene.frame_set(frame)
    seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = seen.to_mesh()
    places = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", places)
    seen.to_mesh_clear()
    into = np.array(obj.matrix_world)
    return places.reshape(-1, 3) @ into[:3, :3].T + into[:3, 3]


def strands(obj, frame):
    """The points of hair as they are seen at a frame, in the world, and with which one each strand begins."""
    bpy.context.scene.frame_set(frame)
    seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    whole = seen.evaluated_geometry()  # Kept, or its curves are gone.
    data = whole.curves
    places = np.empty(len(data.points) * 3, np.float32)
    data.points.foreach_get("position", places)
    first = np.empty(len(data.curves), np.int32)
    data.curves.foreach_get("first_point_index", first)
    into = np.array(seen.matrix_world)
    return places.reshape(-1, 3) @ into[:3, :3].T + into[:3, 3], first


def lengths(places, first):
    step = np.linalg.norm(np.diff(places, axis=0), axis=1)
    step[first[1:] - 1] = 0
    return np.add.reduceat(np.append(step, 0), first)


def looks(rig, side, frame):
    """Which way an eye looks at a frame, and where it is."""
    bpy.context.scene.frame_set(frame)
    bone = rig.pose.bones["eye." + side]
    turned = rig.matrix_world @ bone.matrix @ rig.data.bones["eye." + side].matrix_local.inverted()
    return (turned.to_3x3() @ Vector((0, -1, 0))).normalized(), rig.matrix_world @ bone.head


def faces():
    from ui_aratasi.assistant import face
    tom, skeleton = somebody("EYEBROWS", "LASHES")
    text = run("small_motion", kind="BLINK", name="Tom", first_frame=20)
    rig = skeleton.of(tom)
    closed = int(text.split("[")[1].split("]")[0])
    open_, shut, again = (face.uncovered(rig, f) for f in (10, closed, closed + 14))
    check("the eyes are open before it blinks", min(open_) > 0.95, open_)
    check("the lids close all of the eye", max(shut) < 0.04, shut)
    check("and open again", min(again) > 0.9, again)
    check("it says where a camera sees that", "set_camera with location" in text, text)
    text = run("small_motion", kind="BLINK", name="Tom", side="LEFT", first_frame=60)
    closed = int(text.split("[")[1].split("]")[0])
    left, right = face.uncovered(rig, closed)
    check("with one eye it winks", left < 0.04 and right > 0.9, (left, right))
    run("small_motion", kind="BLINK", name="Tom", times=5, first_frame=100, seconds=6)
    text = run("small_motion", kind="BLINK", name="Tom", times=60, first_frame=100, seconds=2, _fails=True)
    check("nobody blinks 30 times a second", "takes at least" in text, text)

    from ui_aratasi.assistant import mouth
    mouth.give(rig)  # Laughing and shouting need one.
    still = points(tom, 90)
    head = still[:, 2] > 1.5
    for expression in face.EXPRESSIONS:
        run("small_motion", kind="EXPRESSION", name="Tom", expression=expression, first_frame=70)
        moved = np.linalg.norm(points(tom, 90) - still, axis=1)
        if expression == 'NEUTRAL':
            check("a calm face is the face at rest", moved.max() < 1e-4, moved.max())
        else:
            check("{:s} is seen in the face, and only there".format(expression), 0.0025 < moved[head].max() < (0.034 if expression in {"LAUGHING", "SHOUTING"} else 0.02) and moved[~head].max() < 4e-4, (moved[head].max(), moved[~head].max()))
    half = [np.linalg.norm(points(tom, 90) - still, axis=1).max() for strength in (100, 50)
            if run("small_motion", kind="EXPRESSION", name="Tom", expression="SMILE", first_frame=70, strength=strength)]
    check("half as strong is half as far", abs(half[1] / half[0] - 0.5) < 0.12, half)
    run("small_motion", kind="EXPRESSION", name="Tom", expression="SURPRISED", first_frame=130, seconds=1.5)
    kept = np.linalg.norm(points(tom, 190) - points(tom, 90), axis=1).max()
    check("after a look of surprise the smile is back", kept < 4e-4, kept)
    text = run("small_motion", kind="EXPRESSION", name="Tom", _fails=True)
    check("it asks which expression", "SURPRISED" in text, text)

    aim = Vector((0.6, -3, 1.5))
    run("small_motion", kind="GAZE", name="Tom", at=list(aim), first_frame=200)
    for side in "LR":
        way, eye = looks(rig, side, 230)
        off = math.degrees(way.angle(aim - eye))
        check("eye {:s} looks at the place".format(side), off < 1.0, off)
    run("add_object", shape="SPHERE", name="Bee", size=[0.1, 0.1, 0.1], location=[-1, -3, 1.7])
    run("animate", name="Bee", poses=[{"frame": 200, "location": [-1, -3, 1.7]}, {"frame": 260, "location": [1, -3, 1.7]}])
    run("small_motion", kind="GAZE", name="Tom", thing="Bee", first_frame=200)
    off = []
    for frame in (215, 230, 245):
        way, eye = looks(rig, "L", frame)
        off.append(math.degrees(way.angle(bpy.data.objects["Bee"].matrix_world.translation - eye)))
    check("the eyes follow what moves", max(off) < 3.5, off)
    run("animate", name="Bee", poses=[{"frame": 200, "location": [0.8, -3, 1.2]}, {"frame": 260, "location": [0.8, -3, 2.2]}])
    way, eye = looks(rig, "L", 245)
    off = math.degrees(way.angle(bpy.data.objects["Bee"].matrix_world.translation - eye))
    check("also when its way is changed later", off < 3.5, off)
    run("set_camera", location=[0.4, -1.2, 1.7], look_at=[0, 0, 1.65])
    camera = bpy.context.scene.camera
    run("small_motion", kind="GAZE", name="Tom", thing=camera.name, first_frame=200)
    run("set_camera", location=[-0.5, -1.2, 1.6], look_at=[0, 0, 1.65])
    way, eye = looks(rig, "L", 245)
    off = math.degrees(way.angle(camera.matrix_world.translation - eye))
    check("somebody who looks into the camera still does when it is moved", off < 1.5, off)
    text = run("small_motion", kind="GAZE", name="Tom", at=[3, 0.5, 1.6], first_frame=200)
    check("eyes do not turn to the back of the head, and it says what helps", "NOTE" in text and "LOOK" in text, text)
    way, _eye = looks(rig, "L", 240)
    check("they turn as far as eyes do", 20 < math.degrees(way.angle(Vector((0, -1, 0)))) < 40, way)
    run("small_motion", kind="EXPRESSION", name="Tom", strength=0)
    run("small_motion", kind="GAZE", name="Tom", strength=0)
    check("all of it can be taken away", np.linalg.norm(points(tom, 90) - still, axis=1).max() < 1e-4)


def alive():
    from ui_aratasi.assistant import acting
    tom, skeleton = somebody()
    run("act", name="Tom", motion="WAVE")
    rig = skeleton.of(tom)
    plain, end = rig.animation_data.action, acting.last_frame(rig)
    before = {f: points(tom, f) for f in (30, end)}
    text = run("small_motion", kind="ALIVE", name="Tom", seconds=8)
    last = bpy.context.scene.frame_end
    check("it says what it does", "breathes" in text and "blinks" in text and "shifts its weight" in text, text)
    chest = np.linalg.norm(before[30] - (0, -0.106, 1.359), axis=1).argmin()
    ways = np.array([points(tom, f)[chest] for f in range(end + 5, last - 20, 4)])
    check("the chest moves with the breath, by millimetres", 0.002 < np.ptp(ways[:, 1]) < 0.06, np.ptp(ways, axis=0))
    feet = before[30][:, 2] < 0.05
    slid = max(np.linalg.norm(points(tom, f)[feet] - before[30][feet], axis=1).max() for f in range(20, last, 25))
    check("the feet stay where they stand", slid < 0.0025, slid)
    face = [np.linalg.norm(before[30] - at, axis=1).argmin() for at in ((0, -0.0945, 1.58), (0.033, -0.09, 1.71), (0.056, -0.02, 1.6), (0, 0.014, 1.8))]
    moved = np.linalg.norm(points(tom, 30) - before[30], axis=1).max()
    check("it still waves as before, but for a few centimetres", moved < 0.09, moved)
    blinks = len(__import__("json").loads(rig["aratasi_face"])["blinks"])
    again = points(tom, 100)
    run("small_motion", kind="ALIVE", name="Tom", seconds=8)
    check("telling it twice does not add it twice", np.linalg.norm(points(tom, 100) - again, axis=1).max() < 1e-4 and
          len(__import__("json").loads(rig["aratasi_face"])["blinks"]) == blinks)

    text = run("act", name="Tom", motion="WALK", to=[0, -1.5, 0])
    check("its story goes on where the waving ended", "from frame {:d}".format(end) in text, text)
    hips = {}
    for frame in range(1, bpy.context.scene.frame_end + 1):
        bpy.context.scene.frame_set(frame)
        hips[frame] = np.array(rig.matrix_world @ rig.pose.bones["hips"].head)
    steps = [np.linalg.norm(hips[f + 1] - hips[f]) for f in range(1, len(hips))]
    check("nothing jumps", max(steps) < 0.09, max(steps))
    check("it arrives", abs(hips[len(hips)][1] - hips[1][1] + 1.5) < 0.05, hips[len(hips)])
    check("while it goes it does not sway aside as when it stands", rig.animation_data.action != plain)
    slid = max(np.linalg.norm(points(tom, f)[feet] - before[30][feet], axis=1).max() for f in (5, 30, end - 1))
    check("a walk that comes later does not lift the feet before it begins", slid < 0.0025, slid)
    run("act", name="Tom", motion="LOOK", at=[-3, -3, 1.0])
    apart = [np.linalg.norm(p[a] - p[b]) for p in (before[30], points(tom, acting.last_frame(rig))) for a in face for b in face if a < b]
    half = len(apart) // 2
    check("chin, brow, ear and crown stay together when the head turns", max(abs(a - b) for a, b in zip(apart[:half], apart[half:])) < 0.002, apart)
    names = {a.name for a in bpy.data.actions}
    check("no worn-out movements are left behind", len(names) <= 3, names)
    run("small_motion", kind="ALIVE", name="Tom", strength=0)
    check("without it, the story alone is left", not rig.animation_data.action.name.endswith("alive") and "aratasi_idle" not in rig, rig.animation_data.action.name)
    check("and the waving is as it was", np.linalg.norm(points(tom, 30) - before[30], axis=1).max() < 1e-3)

    # Somebody changes the saved movement by hand: that is not lost.
    run("small_motion", kind="ALIVE", name="Tom")
    rig.pose.bones["forearm.L"].rotation_mode = 'QUATERNION'
    bpy.context.scene.frame_set(20)
    rig.pose.bones["forearm.L"].rotation_quaternion = (0.8, 0.6, 0, 0)
    rig.pose.bones["forearm.L"].keyframe_insert("rotation_quaternion", frame=20)
    run("act", name="Tom", motion="NOD")
    bpy.context.scene.frame_set(20)
    check("what a person changed by hand stays", abs(rig.pose.bones["forearm.L"].rotation_quaternion.w) < 0.86, rig.pose.bones["forearm.L"].rotation_quaternion[:])
    text = run("small_motion", kind="ALIVE", name="Nobody", _fails=True)
    check("a wrong name is told", "Tom" in text, text)
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[4, 0, 0.5])
    text = run("small_motion", kind="ALIVE", name="Box", _fails=True)
    check("a box does not come alive, and it says why", "add_person" in text, text)


def hair():
    from ui_aratasi.assistant import breeze
    tom, skeleton = somebody("SCALP", length=0.12)
    scalp = bpy.data.objects["Tom scalp"]
    run("act", name="Tom", motion="LOOK", at=[3, -1.5, 1.6])
    places, first = strands(scalp, 1)
    whole = lengths(places, first)
    text = run("small_motion", kind="HAIR", name="Tom", seconds=5)
    check("it says how far the hair leans", "leans up to" in text, text)
    rig, last = skeleton.of(tom), bpy.context.scene.frame_end
    ratio = np.concatenate([lengths(*strands(scalp, f)) / whole for f in (1, 14, 24, 60)])
    check("strands keep their length", abs(np.median(ratio) - 1) < 0.01 and np.percentile(ratio, 99) < 1.15 and np.percentile(ratio, 1) > 0.85, np.percentile(ratio, (1, 50, 99)))
    ends = np.append(first[1:], len(places)) - 1

    def tips(frame):
        now, _first = strands(scalp, frame)
        head = np.array((rig.matrix_world @ rig.pose.bones["head"].matrix @ rig.data.bones["head"].matrix_local.inverted()).inverted())
        return now[ends] @ head[:3, :3].T + head[:3, 3]
    rest, late = tips(1), [tips(f) for f in (last - 6, last)]
    swung = [np.linalg.norm(tips(f) - rest, axis=1).max() for f in (10, 16, 22)]
    check("the ends of the hair lag behind when the head turns", max(swung) > 0.006, swung)
    left = np.percentile(np.linalg.norm(late[1] - late[0], axis=1), 99.9)  # A handful of 60,000 may slip past the neck.
    check("and it comes to rest", left < 0.0003, left)
    calm = float(np.percentile(np.linalg.norm(late[1] - tips(last - 1), axis=1), 99))
    text = run("small_motion", kind="WIND", wind=[8, 0, 0])
    check("wind takes the hair along", "Tom scalp" in text, text)
    blown = tips(last)
    check("it blows the way the wind goes", (blown - late[1])[:, 0].mean() > 0.004 or np.abs(blown - late[1]).max() > 0.01, (blown - late[1]).mean(axis=0))
    check("and flutters", float(np.percentile(np.linalg.norm(blown - tips(last - 1), axis=1), 99)) > calm)
    run("small_motion", kind="HAIR", name="Tom", strength=0)
    check("the hair can be still again", breeze.swings(scalp) is None)

    # Hair that is added when the figure already moves goes along.
    run("add_hair", name="Tom", kind="EYEBROWS")
    brows = bpy.data.objects["Tom eyebrows"]
    skin = points(tom, last)
    places, first = strands(brows, last)
    near = [np.linalg.norm(skin - p, axis=1).min() for p in places[first][::40]]
    check("brows that are added later are on the skin of the turned head", max(near) < 0.002, max(near))
    for name in ("Tom scalp", "Tom eyebrows"):
        bpy.data.objects.remove(bpy.data.objects[name])
    run("add_hair", name="Tom", kind="SCALP", length=0.008)
    text = run("small_motion", kind="HAIR", name="Tom", _fails=True)
    check("cropped hair does not swing, and it says what would", "12 mm" in text, text)


def wet():
    from ui_aratasi.assistant import wet as water
    tom, skeleton = somebody()
    text = run("small_motion", kind="SWEAT", name="Tom", seconds=6, strength=80)
    check("a figure without skin gets some, and it says so", "no skin yet" in text, text)
    drops = bpy.data.objects["Tom sweat"]
    run("act", name="Tom", motion="NOD")
    run("small_motion", kind="EXPRESSION", name="Tom", expression="STRAINED", first_frame=20)
    seen = [water.measured(tom, drops, f) for f in (10, 30, 60, 100, 144)]
    check("more and more beads come out", [n for _off, n in seen] == sorted(n for _off, n in seen) and seen[0][1] < 0.35 * seen[-1][1] and seen[-1][1] > 200, seen)
    check("each stays on the skin, also while the head nods and the brows move", max(off for off, _n in seen) < 0.0006, seen)
    skin = tom.data.materials[0].node_tree

    def shine(frame, word="Wet now"):
        bpy.context.scene.frame_set(frame)
        return skin.nodes[word].outputs[0].default_value
    check("the skin gets shinier", shine(1) < 0.01 < 0.3 < shine(140), (shine(1), shine(140)))
    few = run("small_motion", kind="SWEAT", name="Tom", seconds=6, strength=10)
    many = run("small_motion", kind="SWEAT", name="Tom", seconds=6, strength=100)
    count = [int(t.split("sweats: ")[1].split(" beads")[0]) for t in (few, many)]
    check("strength says how many", count[1] > 2.5 * count[0], count)
    check("there is one sweat, not three", sum(o.name.startswith("Tom sweat") for o in bpy.data.objects) == 1)
    for where in ('NECK', 'CHEST', 'BACK', 'BODY'):
        text = run("small_motion", kind="SWEAT", name="Tom", seconds=4, strength=50, where=where)
        off = float(text.split("at most ")[1].split(" mm")[0])
        check("it sweats at {:s}".format(where), off < 0.6, text)

    text = run("small_motion", kind="TEARS", name="Tom", seconds=6)
    tears = bpy.data.objects["Tom tears"]
    ways = []
    for frame in (20, 60, 100, 144):
        bpy.context.scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        places = [i.matrix_world.translation.copy() for i in depsgraph.object_instances if i.is_instance and i.parent and i.parent.original == tears and i.matrix_world.median_scale < 0.02]
        ways.append(min(p.z for p in places) if places else 9.0)
    check("tears run down from the eyes over the cheeks", ways[0] > ways[-1] + 0.02 and 1.55 < ways[-1] < 1.67, ways)
    check("they are on the skin", water.measured(tom, tears, 120)[0] < 0.0006)

    run("small_motion", kind="BLUSH", name="Tom", first_frame=30, seconds=2)
    check("it blushes when it is told to, not before", shine(30, "Blush now") < 0.01 and shine(80, "Blush now") > 0.4, (shine(30, "Blush now"), shine(80, "Blush now")))
    run("add_skin", name="Tom", color="#8A5A3C")
    skin = tom.data.materials[0].node_tree
    check("another skin still sweats and blushes", {"Wet now", "Tears now", "Blush now"} <= {n.name for n in skin.nodes} and shine(140) > 0.2, [n.name for n in skin.nodes])
    red = tom.data.attributes["aratasi_blush"]
    values = np.empty(len(red.data), np.float32)
    red.data.foreach_get("value", values)
    rest = np.empty(len(values) * 3, np.float32)
    tom.data.vertices.foreach_get("co", rest)
    check("only cheeks, nose and ears redden", 0 < (values > 0.1).mean() < 0.2 and rest.reshape(-1, 3)[values > 0.1][:, 2].min() > 1.5)
    run("small_motion", kind="SWEAT", name="Tom", strength=0)
    check("it can be dried", "Tom sweat" not in bpy.data.objects and shine(140) == 0)


def wind():
    fresh()
    run("grow", kind="OAK", name="Oak", location=[0, 0, 0])
    oak = bpy.data.objects["Oak"]
    text = run("landscape", kind="PLAIN", size=40)
    from ui_aratasi.assistant import land
    ground = land.of(bpy.context.scene)
    level = land.height_at(ground, 1.0, 0.0)
    check("land that is made under a tree lies at its foot, not at the ends of its roots", abs(level) < 0.06, (level, text))
    text = run("grow", kind="GRASS", name="Meadow", count=500, radius=4)
    check("grass grows below its crown", "grew 500 grass" in text, text)
    still = points(oak, 1)

    def blades(frame):
        bpy.context.scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        found = np.array([np.array(i.matrix_world)[:3, 2] for i in depsgraph.object_instances if i.is_instance and i.parent and "Meadow" in i.parent.name])
        return found / np.linalg.norm(found, axis=1)[:, None]
    calm = blades(1)
    text = run("small_motion", kind="WIND", wind=[3, 0, 0], seconds=5)
    check("it says what sways", "sway" in text, text)
    breeze = max(np.linalg.norm(points(oak, f) - still, axis=1).max() for f in (10, 40, 70))
    run("small_motion", kind="WIND", wind=[16, 0, 0], seconds=5)
    ways = [points(oak, f) for f in (10, 40, 70)]
    storm = max(np.linalg.norm(w - still, axis=1).max() for w in ways)
    foot = (still[:, 2] < 0.2) & (np.abs(still[:, 0]) < 1) & (np.abs(still[:, 1]) < 1)
    check("a storm bends the tree more than a breeze", storm > 2 * breeze and 0.02 < breeze < 0.4 and storm < 3, (breeze, storm))
    check("away from the wind", all((w - still)[still[:, 2] > 5][:, 0].mean() > 0.05 for w in ways))
    check("its foot stays in the ground", max(np.linalg.norm((w - still)[foot], axis=1).max() for w in ways) < 0.03)
    check("it moves all the time", np.linalg.norm(ways[1] - ways[0], axis=1).max() > 0.05)
    lean = [blades(f) for f in (10, 40)]
    check("the grass lies over the way the wind goes", (lean[0] - calm)[:, 0].mean() > 0.2, (lean[0] - calm).mean(axis=0))
    check("in waves, not all alike", np.linalg.norm(lean[1] - lean[0], axis=1).max() > 0.05 and lean[0][:, 0].std() > 0.03)
    run("small_motion", kind="WIND", strength=0)
    check("when the wind ends, all is as it was", np.linalg.norm(points(oak, 40) - still, axis=1).max() < 1e-6 and np.abs(blades(40) - calm).max() < 1e-6)
    for arguments, word in (({}, "breeze"), ({"wind": [90, 0, 0]}, "60 m/s"), ({"wind": [3, 0, 0], "name": "Landscape"}, "grow")):
        text = run("small_motion", kind="WIND", _fails=True, **arguments)
        check("wind {!s} is refused with a reason".format(arguments), word in text, text)


def no_false_alarms():
    from ui_aratasi.assistant import tools, verify
    fresh()
    work = verify.Check("A close-up of a nervous man")
    steps = [("add_person", {"kind": "MAN", "name": "Tom", "height": 1.8, "location": [0, 0, 0]}), ("add_skin", {"name": "Tom", "color": "#B87A55"}),
             ("add_hair", {"name": "Tom", "kind": "SCALP"}), ("add_hair", {"name": "Tom", "kind": "EYEBROWS"}), ("add_hair", {"name": "Tom", "kind": "LASHES"}),
             ("small_motion", {"kind": "ALIVE", "name": "Tom", "seconds": 5}), ("small_motion", {"kind": "EXPRESSION", "name": "Tom", "expression": "AFRAID", "first_frame": 30}),
             ("small_motion", {"kind": "SWEAT", "name": "Tom"}), ("set_lighting", {"preset": "SOFT"}),
             ("set_camera", {"location": [0.1, -0.8, 1.7], "look_at": [0, -0.08, 1.67], "lens": 85})]
    for name, arguments in steps:
        work.starts()
        text, _image, failed = tools.run(name, arguments)
        work.saw(name, arguments, text, failed, changes=True)
        check("{:s} {!s} works".format(name, arguments.get("kind", "")), not failed and "DEVIATION" not in text and "WARNING" not in text, text)
    found = work.faults()
    check("the check at the end of a request finds nothing wrong with a living close-up", not found, found)


for part in (faces, alive, hair, wet, wind, no_false_alarms):
    if part.__name__ in os.environ.get("PARTS", part.__name__).split():
        common.section(part)
common.finish()
