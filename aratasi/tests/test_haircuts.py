# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The ready haircuts of add_hair. No window needed."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import haircuts, tools, views

SHORT = ('BUZZ', 'CROP', 'BALDING')


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def run(tool, /, **arguments):
    text, _image, failed = tools.run(tool, arguments)
    return text, failed


def strands(name):
    data = bpy.data.objects[name].data
    flat = np.empty(len(data.points) * 3, dtype=np.float32)
    data.points.foreach_get("position", flat)
    return flat.reshape(len(data.curves), -1, 3)


def skin_of(obj):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromObject(obj, bpy.context.evaluated_depsgraph_get())

    def deep(points):
        """How far each point is under the skin, in metres; negative outside."""
        out = np.empty(len(points))
        for i, point in enumerate(points):
            near, normal, _face, _away = tree.find_nearest(Vector(point))
            out[i] = -(Vector(point) - near).dot(normal)
        return out
    return deep


def every_cut():
    empty()
    text, failed = run("add_person", kind='WOMAN', name="P")
    check("somebody to cut the hair of", not failed, text[-300:])
    deep = skin_of(bpy.data.objects["P"])
    eye = np.array(list(bpy.data.objects["P"]["aratasi_landmarks"]["eye"]))
    random = np.random.default_rng(3)
    longest = {}
    for style in haircuts.STYLES:
        began = time.monotonic()
        text, failed = run("add_hair", name="P", kind='SCALP', style=style)
        took = time.monotonic() - began
        if failed:
            check("{:s} can be cut".format(style), False, text[-400:])
            continue
        hair = strands("P scalp")
        print("     {:s}: {:.1f} s, {:d} strands".format(style, took, len(hair)))
        check("{:s}: as many strands as it takes, and no more points than a card holds".format(style),
              len(hair) >= 25000 and hair.shape[0] * hair.shape[1] <= haircuts.MOST_POINTS and np.isfinite(hair).all(), hair.shape)
        longest[style] = float(np.quantile(np.linalg.norm(np.diff(hair, axis=1), axis=2).sum(axis=1), 0.9))
        some = hair[random.choice(len(hair), 500, replace=False)][:, 2:].reshape(-1, 3)
        under = deep(some[random.permutation(len(some))[:2500]])
        check("{:s}: no strand goes through the skin".format(style), np.mean(under > 0.002) < 0.01, (float(np.mean(under > 0.002)), float(under.max())))
        # Eyes, nose and mouth. In front of them hangs nothing, whatever the cut.
        points = hair.reshape(-1, 3)
        face = (np.abs(points[:, 0]) < 0.03) & (points[:, 1] < eye[1] + 0.01) & (points[:, 2] > eye[2] - 0.1) & (points[:, 2] < eye[2] + 0.012)
        check("{:s}: the face is free".format(style), np.mean(face.reshape(hair.shape[:2]).any(axis=1)) < 0.002, float(np.mean(face.reshape(hair.shape[:2]).any(axis=1))))
        if style in {'BOB', 'SHOULDER', 'LONG', 'CURLS'}:  # Long hair goes round the forehead.
            points = points / float(bpy.data.objects["P"].get("aratasi_scale", 1.0))
            across = (np.abs(points[:, 0]) < 0.045) & (points[:, 1] < -0.055) & (points[:, 2] > 1.6) & (points[:, 2] < 1.695)
            share = float(np.mean(across.reshape(hair.shape[:2]).any(axis=1)))
            check("{:s}: no loose strands cross the forehead".format(style), share < (0.006 if style == 'CURLS' else 0.003), share)  # A ringlet may touch its edge.
    check("a buzz cut is short, long hair is long", longest['BUZZ'] < 0.012 and longest['CROP'] < 0.08 and longest['LONG'] > 0.45, longest)
    check("in the order one expects", longest['CROP'] < longest['BOB'] < longest['SHOULDER'] < longest['LONG'], longest)


def as_asked():
    empty()
    run("add_person", kind='MAN', name="M", age=60)
    text, failed = run("add_hair", name="M", kind='SCALP', style='CROP', length=0.03)
    longest = np.linalg.norm(np.diff(strands("M scalp"), axis=1), axis=2).sum(axis=1).max()
    check("with another length", not failed and 0.02 < longest < 0.045, (float(longest), text[-200:]))
    text, failed = run("add_hair", name="M", kind='SCALP', style='CROP', count=30000)
    check("with fewer strands", not failed and len(strands("M scalp")) == 30000, text[-200:])
    text, failed = run("add_hair", name="M", kind='SCALP', style='BOB')
    without = strands("M scalp")
    text, failed = run("add_hair", name="M", kind='SCALP', style='BOB', fringe=True)
    fringed = strands("M scalp")

    def before_forehead(hair):
        points = hair.reshape(-1, 3)
        top = points[:, 2].max()
        return int(((np.abs(points[:, 0]) < 0.03) & (points[:, 1] < -0.05) & (points[:, 2] < top - 0.075) & (points[:, 2] > top - 0.12)).sum())

    check("a fringe hangs before the forehead", not failed and before_forehead(fringed) > 5 * max(before_forehead(without), 100), (before_forehead(fringed), before_forehead(without)))
    material = bpy.data.objects["M scalp"].data.materials[0]
    ends = {node.target: node.inputs["Surface"].links[0].from_node.type for node in material.node_tree.nodes if node.type == 'OUTPUT_MATERIAL'}
    check("light goes through the strands in the finished picture, and the quick view has its own", ends.get('CYCLES') == 'BSDF_HAIR_PRINCIPLED' and ends.get('EEVEE') not in {None, 'BSDF_HAIR_PRINCIPLED'}, ends)
    text, failed = run("add_hair", name="M", kind='BEARD', style='BOB')
    check("a beard has no haircut", failed and "SCALP" in text, text)
    run("add_object", shape='SPHERE', name="Ball", size=[0.2, 0.2, 0.2])
    text, failed = run("add_hair", name="Ball", kind='SCALP', style='BOB')
    check("nor has a ball", failed and "add_person" in text, text)


def covered():
    """A crop seen from the front and from above: hair, and no skin between it."""
    empty()
    run("add_person", kind='MAN', name="M", age=38, height=1.79)
    run("add_skin", name="M")
    text, failed = run("add_hair", name="M", kind='SCALP', style='CROP', color="#2E1D10")
    for name, eye, box, most in (("from the front", [0, -1.6, 1.82], (0.29, 0.46, 0.36, 0.64), 0.01), ("from above", [0, -0.96, 3.02], (0.14, 0.68, 0.3, 0.7), 0.02)):
        views.look({"around": [0, 0, 1.74], "from": eye, "width": 0.3, "style": 'RENDERED'})
        shot = views.pixels(os.path.join(bpy.app.tempdir, "assistant_look.png"))[..., 0]
        high, wide = shot.shape
        part = shot[int(high * box[0]):int(high * box[1]), int(wide * box[2]):int(wide * box[3])]
        check("a crop covers the head " + name, not failed and float((part > 0.42).mean()) < most, float((part > 0.42).mean()))


def as_thin_as_it_is():
    """Fine hair on a pale ball, seen small: the quick picture must not make it darker than it is."""
    empty()
    run("add_object", shape='SPHERE', name="Ball", size=[1.0, 1.0, 1.0], at=[0, 0, 0.5])
    run("set_material", name="Ball", color="#E8E0D8", roughness=0.9)
    look = {"view": 'FRONT', "around": [0, 0, 0.5], "width": 2.0, "style": 'RENDERED'}

    def middle():
        views.look(look)
        shot = views.pixels(os.path.join(bpy.app.tempdir, "assistant_look.png"))
        high, wide = shot.shape[:2]
        return float(shot[high // 2 - 60:high // 2 + 60, wide // 2 - 60:wide // 2 + 60, :3].mean())

    before = middle()
    scene = bpy.context.scene
    scene.render.hair_type = 'STRAND'
    text, failed = run("add_hair", name="Ball", kind='BODY', color="#100C08", above=-1, count=80000, length=0.012, thickness=0.00006)
    check("hair as thin as it is, in the window and in films too", not failed and scene.render.hair_type == 'STRIP', (scene.render.hair_type, text[:200]))
    # 80,000 strands of 12 mm by 0.06 mm cover less than two hundredths of a ball of 3.1 square metres.
    after = middle()
    check("80,000 fine hairs do not make a pale ball dark", after > before * 0.975, (before, after))
    scene.render.hair_type = 'STRAND'  # A file from elsewhere, or from an older version.
    again = middle()
    check("nor in a file that draws them thicker, which stays as it is", again > before * 0.975 and scene.render.hair_type == 'STRAND', (before, again, scene.render.hair_type))


for part in (every_cut, as_asked, covered, as_thin_as_it_is):
    common.section(part)
common.finish()
