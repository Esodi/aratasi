# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Animals that walk, trot, run, turn, sit, lie, eat and look: measured on their bones and skin. No window needed."""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import animals, beasts, skeleton, sounds, tools


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None
    bpy.context.scene.render.fps = 24


def run(tool, **given):
    text, _image, failed = tools.run(tool, given)
    return text, failed


def beast(name):
    return beasts.of(bpy.data.objects[name])


def at(rig, frame, *bones):
    bpy.context.scene.frame_set(frame)
    return [np.array(rig.matrix_world @ rig.pose.bones[name + " bone"].head) for name in bones]


def skin(obj):
    """The skin as it is seen at this frame."""
    shown = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = shown.to_mesh()
    values = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", values)
    shown.to_mesh_clear()
    turned = np.array(obj.matrix_world)
    return values.reshape(-1, 3) @ turned[:3, :3].T + turned[:3, 3]


def make(kind, name=None, **more):
    text, failed = run("form_body", like=kind, name=name or kind.capitalize(), detail={"CAT": 0.006, "HORSE": 0.03, "TIGER": 0.022, "LION": 0.022}.get(kind, 0.012), **more)
    assert not failed, text
    return bpy.data.objects[name or kind.capitalize()]


def standing(rig):
    """How far the feet that stand move while they do, in metres, and how many of them were looked at."""
    steps, worst = json.loads(rig[beasts.STEPS]), 0.0
    lands = {}
    for frame, _hard, leg in steps:
        lands.setdefault(leg, []).append(frame)
    looked = 0
    for leg, frames in lands.items():
        bone = "{:s} toes {:s}".format(*leg.split())
        for frame in frames[:: max(len(frames) // 4, 1)]:
            a, b = at(rig, frame, bone)[0], at(rig, frame + 1, bone)[0]
            worst, looked = max(worst, float(np.linalg.norm(a - b))), looked + 1
    return worst, looked


def gaits():
    empty()
    dog = make("DOG")
    text, failed = run("act", name="Dog", motion="WALK", to=[1.0, -4.0, 0])
    rig = beast("Dog")
    check("a dog walks: it gets its skeleton by itself", not failed and rig is not None and "walks" in text and "WARNING" not in text, text)
    check("a walk of a dog has its real pace: 0.7 to 1.3 m/s", 0.7 < float(text.split("up to ")[1].split()[0]) < 1.3, text)
    last = bpy.context.scene.frame_end
    end = at(rig, last, "pelvis", "neck")
    middle = (end[0] + end[1]) / 2
    check("it arrives where it was sent", np.linalg.norm(middle[:2] - (1.0, -4.0)) < 0.12, middle.round(3))
    worst, looked = standing(rig)
    check("a paw that stands does not slide", worst < 0.004 and looked >= 12, (worst, looked))
    order = [row[2] for row in json.loads(rig[beasts.STEPS])][6:14]
    want = ["hind L", "front L", "hind R", "front R"]
    check("a walk has four beats: hind, front on the same side, then the other", all(want[(want.index(a) + 1) % 4] == b for a, b in zip(order, order[1:])), order)
    lows = []
    for frame in range(1, last, 9):
        bpy.context.scene.frame_set(frame)
        lows.append(float(skin(dog)[:, 2].min()))
    check("nothing of it goes through the ground, and it does not float", min(lows) > -0.012 and max(lows) < 0.006, (min(lows), max(lows)))
    text, failed = run("act", name="Dog", motion="TROT", to=[1.0, -12.0, 0])
    steps = [row for row in json.loads(rig[beasts.STEPS]) if row[0] > last + 12]
    together = sum(abs(a[0] - b[0]) <= 1 for a, b in zip(steps[::2], steps[1::2]))
    check("a trot has two beats: opposite feet land together", not failed and together >= len(steps[::2]) - 2, (text, steps[:8]))
    begin = bpy.context.scene.frame_end
    text, failed = run("act", name="Dog", motion="RUN", to=[1.0, -40.0, 0])
    speed = float(text.split("up to ")[1].split()[0])
    check("a run of a dog is fast: 4 to 8 m/s", not failed and 4 < speed < 8 and "WARNING" not in text, text)
    high = []
    for frame in range(begin + 40, begin + 40 + 10):
        bpy.context.scene.frame_set(frame)
        high.append(float(min(at(rig, frame, *(leg.split()[0] + " toes " + leg.split()[1] for leg in beasts.LEGS)), key=lambda p: p[2])[2]))
    check("in a gallop there is a moment with all four feet in the air", max(high) > 0.035, [round(v, 3) for v in high])
    bends = []
    for frame in range(begin + 40, begin + 50):
        bpy.context.scene.frame_set(frame)
        turn = lambda name: (rig.pose.bones[name].matrix.to_3x3() @ rig.data.bones[name].matrix_local.to_3x3().inverted()).to_euler().x
        bends.append(turn("pelvis bone") - turn("chest bone"))
    check("and its back bends and stretches", max(bends) - min(bends) > 0.5, (min(bends), max(bends)))


def sizes():
    """The same rule for a cat and a horse."""
    empty()
    make("CAT")
    make("HORSE", location=[5, 0, 0])
    cat, _ = run("act", name="Cat", motion="WALK", to=[0, -2.5, 0])
    horse, _ = run("act", name="Horse", motion="WALK", to=[5, -8, 0])
    speeds = [float(text.split("up to ")[1].split()[0]) for text in (cat, horse)]
    check("a cat walks slower than a horse, each as in life", 0.4 < speeds[0] < 0.85 and 1.2 < speeds[1] < 1.9, speeds)
    for name, most in (("Cat", 0.002), ("Horse", 0.012)):
        worst, _looked = standing(beast(name))
        check("feet of the {:s} stand still".format(name.lower()), worst < most, worst)
    check("even a small cat is tied to its bones everywhere", all(len(v.groups) > 0 for v in list(bpy.data.objects["Cat"].data.vertices)[::50]))
    text, failed = run("act", name="Horse", motion="SIT")
    check("a horse is not made to sit, and it says what it can do", failed and "EAT" in text, text)
    text, failed = run("act", name="Horse", motion="WALK", to=[5, -30, 0], seconds=3)
    check("nobody walks 22 metres in three seconds: it says so and takes its time", not failed and "NOTE" in text and "trot" in text, text)


def bends():
    empty()
    make("WOLF")
    text, failed = run("act", name="Wolf", motion="WALK", path=[[2.5, -2.0, 0]], to=[2.5, 2.0, 0])
    rig, last = beast("Wolf"), bpy.context.scene.frame_end
    worst, _looked = standing(rig)
    check("in a bend its feet stand still as well", not failed and worst < 0.005 and "WARNING" not in text, (text, worst))
    a, b = at(rig, last // 2, "pelvis", "neck")
    turned = []
    for frame in range(1, last, 4):
        a, b = at(rig, frame, "pelvis", "neck")
        turned.append(math.atan2(b[0] - a[0], -(b[1] - a[1])))
    jump = np.abs(np.diff(np.unwrap(turned))).max()
    check("it turns gradually: half round takes more than a second", jump < 0.5, jump)
    a, b = at(rig, last, "pelvis", "neck")
    check("and looks where it went", (b - a)[1] > 0.2, (b - a).round(3))
    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(2.5, 4.5, 0.3))
    bpy.context.object.name = "Box"
    text, failed = run("act", name="Wolf", motion="WALK", to=[2.5, 7.0, 0])
    check("it goes around what stands in its way", not failed and "goes around Box" in text, text)
    text, failed = run("act", name="Wolf", motion="TURN", at=[9, 7, 0])
    a, b = at(rig, bpy.context.scene.frame_end, "pelvis", "neck")
    check("it turns on the spot", not failed and (b - a)[0] > 0.2 and abs((b - a)[1]) < 0.12, (text, (b - a).round(3)))


def down():
    empty()
    dog = make("DOG")
    text, failed = run("act", name="Dog", motion="SIT")
    rig, last = beast("Dog"), bpy.context.scene.frame_end
    hips, neck, heel, toes = at(rig, last, "pelvis", "neck", "hind foot L", "hind toes L")
    low = float(skin(dog)[:, 2].min())
    check("a dog sits: hips near the ground, chest up, heels flat", not failed and hips[2] < 0.16 and neck[2] > 0.4 and heel[2] < 0.06 and low > -0.02, (text, hips.round(3), neck.round(3), heel.round(3), low))
    text, failed = run("act", name="Dog", motion="LIE")
    last = bpy.context.scene.frame_end
    neck, elbow = at(rig, last, "neck", "forearm L")
    low = float(skin(dog)[:, 2].min())
    check("it lies: the chest is down, elbows on the ground, nothing below it", not failed and "stands up" not in text and neck[2] < 0.32 and elbow[2] < 0.09 and low > -0.025, (text, neck.round(3), elbow.round(3), low))
    text, failed = run("act", name="Dog", motion="LIE")
    check("what lies already is said to lie already", failed and "already" in text, text)
    text, failed = run("act", name="Dog", motion="WALK", to=[0, -3, 0])
    check("before it walks it gets up", not failed and "stands up first" in text, text)
    before = bpy.context.scene.frame_end
    text, failed = run("act", name="Dog", motion="EAT", seconds=2)
    nose = np.array(rig.matrix_world @ rig.pose.bones["head bone"].tail) if bpy.context.scene.frame_set((before + bpy.context.scene.frame_end) // 2) is None else None
    check("it eats from the ground", not failed and nose[2] < 0.09, (text, nose))
    text, failed = run("act", name="Dog", motion="WALK", to=[0, 0, 0], first_frame=10)
    check("it cannot do two things with its legs at once", failed and "still is busy" in text, text)


def alive():
    empty()
    make("DOG")
    run("act", name="Dog", motion="WALK", to=[0, -2, 0])
    rig, walked = beast("Dog"), bpy.context.scene.frame_end
    feet = at(rig, walked // 2, "front toes L")[0]
    text, failed = run("act", name="Dog", motion="LOOK", at=[3, -2, 0.6], first_frame=walked, seconds=2)
    bpy.context.scene.frame_set(walked + 24)
    _spot, looks = skeleton.looks(rig)
    check("it looks at a place", not failed and looks.x > 0.75, (text, looks))
    text, failed = run("act", name="Dog", motion="ALIVE", seconds=8)
    check("it is alive over the whole film, and its feet stay where they were", not failed and "breathes" in text and np.linalg.norm(at(rig, walked // 2, "front toes L")[0] - feet) < 1e-3, text)
    tails = [at(rig, walked + 60 + i, "tail 4")[0][0] for i in range(0, 24, 2)]
    check("its tail wags", max(tails) - min(tails) > 0.03, (min(tails), max(tails)))
    check("one breath makes it wider and narrower", len({round(rig.pose.bones["chest bone"].scale.x, 4) for f in range(walked, walked + 60, 8) if bpy.context.scene.frame_set(f) is None}) > 3)


def together():
    """The coat, the camera, sounds, changes and deleting."""
    empty()
    dog = make("DOG")
    text, failed = run("add_hair", name="Dog", kind="FUR", count=3000)
    run("act", name="Dog", motion="WALK", to=[0, -3, 0])
    rig, last = beast("Dog"), bpy.context.scene.frame_end
    coat = bpy.data.objects["Dog fur"]
    bpy.context.scene.frame_set(last)

    def far(coat):
        """How far the roots of the hair are from the skin, but for one in twenty."""
        from mathutils.kdtree import KDTree
        points = skin(dog)
        tree = KDTree(len(points))
        for i, p in enumerate(points):
            tree.insert(p, i)
        tree.balance()
        shown = coat.evaluated_get(bpy.context.evaluated_depsgraph_get())
        roots = [shown.data.points[c.first_point_index].position for c in shown.data.curves][::20]
        return float(np.quantile([tree.find(shown.matrix_world @ Vector(p))[2] for p in roots], 0.95))
    check("its coat goes along with the skin", far(coat) < 0.02, far(coat))
    text, failed = run("form_body", name="Dog", forms=[{"part": "tail", "path": [[0, 0.29, 0.525, 0.03], [0, 0.36, 0.53, 0.02], [0, 0.40, 0.55, 0.01]], "color": "#B4844C", "fur": 0.03}])
    bpy.context.scene.frame_set(last)
    eyes = [o for o in bpy.data.objects if o.name.endswith(" eye")]
    now = skin(dog)
    check("its body can be changed after it walked, and it still walks", not failed and now[:, 1].min() < -3.2 and len(eyes) == 2, (text[:200], now[:, 1].min(), [o.name for o in eyes]))
    check("eyes and coat stay with it", far(bpy.data.objects["Dog fur"]) < 0.04 and all((o.matrix_world.translation - skeleton.looks(rig)[0]).length < 0.2 for o in eyes), far(bpy.data.objects["Dog fur"]))
    text, failed = run("form_body", name="Dog", height=0.8)
    check("another height is refused once it has a skeleton", failed and "skeleton" in text, text)
    check("its steps are known, for their sound", len(sounds.steps_of(rig)) > 12)
    text, failed = run("film", subject="Dog", move="ALONGSIDE", framing="WHOLE", first_frame=1, last_frame=last)
    camera = bpy.context.scene.camera
    ways = [at(rig, frame, "loin")[0] - np.array(camera.matrix_world.translation) for frame in (last // 3, last // 2, last)]
    check("a camera goes alongside", not failed and max(abs(a[1] - b[1]) for a, b in zip(ways, ways[1:])) < 0.35, (text[:300], [w.round(2) for w in ways]))
    text, failed = run("film", subject="Dog", move="STILL", framing="FACE", first_frame=1, last_frame=last)
    check("and another looks at its face", not failed, text[:300])
    text, failed = run("update_object", name="Dog", location=[5, 0, 0])
    x = at(rig, 1, "loin")[0][0]
    check("the whole animal can be put somewhere else", not failed and abs(x - 5) < 0.05, (text[:200], x))
    text, failed = run("delete_objects", names=["Dog"])
    check("deleting takes skeleton, eyes and coat along", not failed and not [o for o in bpy.context.scene.objects if o.name.startswith("Dog")], [o.name for o in bpy.context.scene.objects])


def invented():
    """An animal of one's own: its joints are told."""
    empty()
    forms = [{"part": "body", "path": [[0, -0.5, 1.0, 0.24], [0, 0.0, 1.02, 0.26], [0, 0.5, 1.0, 0.24]], "color": "#777766"},
             {"part": "neck", "path": [[0, -0.6, 1.1, 0.16], [0, -0.9, 1.4, 0.12]]}, {"part": "head", "path": [[0, -0.9, 1.45, 0.13], [0, -1.25, 1.35, 0.08]]},
             {"part": "front leg", "path": [[0.16, -0.5, 0.95, 0.12], [0.18, -0.46, 0.7, 0.08], [0.18, -0.48, 0.35, 0.06], [0.18, -0.5, 0.05, 0.07]], "mirror": True},
             {"part": "hind leg", "path": [[0.16, 0.5, 0.95, 0.14], [0.19, 0.38, 0.68, 0.09], [0.18, 0.56, 0.36, 0.06], [0.18, 0.5, 0.05, 0.07]], "mirror": True}]
    text, failed = run("form_body", name="Strange", forms=forms, detail=0.02)
    text, failed = run("act", name="Strange", motion="WALK", to=[0, -5, 0])
    check("for an animal of its own it asks for the joints", failed and "HIP" in text and "x above 0" in text, text)
    spots = {"LOIN": [0, 0.32, 1.12], "HIP": [0.14, 0.5, 0.95], "BACK": [0, 0, 1.15], "NECK": [0, -0.48, 1.08], "NAPE": [0, -0.72, 1.24], "POLL": [0, -0.9, 1.42], "NOSE": [0, -1.28, 1.35],
             "BLADE": [0.12, -0.36, 1.12], "SHOULDER": [0.16, -0.54, 0.9], "ELBOW": [0.18, -0.44, 0.7], "WRIST": [0.18, -0.47, 0.35], "FRONT_BALL": [0.18, -0.5, 0.05], "FRONT_TOE": [0.18, -0.56, 0.02],
             "KNEE": [0.19, 0.38, 0.68], "HEEL": [0.18, 0.56, 0.36], "HIND_BALL": [0.18, 0.5, 0.05], "HIND_TOE": [0.18, 0.44, 0.02]}
    text, failed = run("act", name="Strange", motion="WALK", to=[0, -5, 0], joints=[{"joint": key, "at": value} for key, value in spots.items()])
    worst, _looked = standing(beast("Strange")) if not failed else (9, 0)
    check("with them it walks like any other", not failed and worst < 0.01, (text, worst))
    text, failed = run("act", name="Strange", motion="WAVE")
    check("what only people do is refused", failed and "WALK" in text, text)


if __name__ == "__main__":
    # In parts, so that several can run at once: test_beasts.py -- gaits sizes
    chosen = [a for a in (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) if a in {"gaits", "sizes", "bends", "down", "alive", "together", "invented"}]
    for part in chosen or ("gaits", "sizes", "bends", "down", "alive", "together", "invented"):
        globals()[part]()
    common.finish()
