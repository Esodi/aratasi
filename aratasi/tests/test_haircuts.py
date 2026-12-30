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
from ui_aratasi.assistant import haircuts, tools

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


for part in (every_cut, as_asked):
    common.section(part)
common.finish()
